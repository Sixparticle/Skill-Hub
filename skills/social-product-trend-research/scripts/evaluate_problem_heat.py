#!/usr/bin/env python3
"""Rate discussion heat from verified, timestamped problem evidence."""

import argparse
from collections import defaultdict
from datetime import datetime, timedelta
from fractions import Fraction
import json
from pathlib import Path
from statistics import median


SPREAD = ((8, 4, 90), (20, 8, 95))
RESONANCE = ((10, 90), (25, 95))
LEVELS = ("below_threshold", "hot", "very_hot")
ACTION_TYPES = ("purchase_attempt", "paid_solution", "replaced_solution", "diy", "repeated_workaround")
ACTION_AUTHORS = 3
ACTION_THREADS = 2


def timestamp(value):
    at = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if at.utcoffset() is None:
        raise ValueError("timestamps must include a time zone")
    return at


def key(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("evidence keys must be nonempty strings")
    return value.strip()


def count(value, upper=None):
    if type(value) is not int or value < 0 or (upper is not None and value > upper):
        raise ValueError("counts must be nonnegative integers within the sample size")
    return value


def percentile(value, peers):
    # Strictly lower controls: a pile of ties must not make a topic look hot.
    if len(peers) < 20:
        return None
    return Fraction(100 * sum(peer < value for peer in peers), len(peers))


def independent_threads(threads):
    """Maximum number of threads with distinct representative firsthand authors."""
    assigned = {}

    def find_author(thread, visited):
        for author in sorted(threads[thread]):
            if author in visited:
                continue
            visited.add(author)
            if author not in assigned or find_author(assigned[author], visited):
                assigned[author] = thread
                return True
        return False

    return sum(find_author(thread, set()) for thread in sorted(threads))


def proportions(window):
    sample = count(window["eligible_threads"])
    if not sample:
        raise ValueError("an eligible fixed sample must have a positive denominator")
    matched = count(window["matching_threads"], sample)
    return matched, Fraction(1000 * matched, sample)


def trend(weeks):
    if not isinstance(weeks, list) or len(weeks) != 5:
        raise ValueError("weekly_panel must have current week and four prior weekly slots")
    current, *history = [None if week is None else proportions(week) for week in weeks]
    result = {"current_per_1000": None, "prior_median_per_1000": None, "rising": None,
              "sustained": None, "new_appearance": None}
    if current is None:
        return result
    result["current_per_1000"] = float(current[1])
    recent = [current, *history[:3]]
    if all(week is not None for week in recent):
        result["sustained"] = sum(matched >= 2 for matched, _ in recent) >= 3
    if all(week is not None for week in history):
        previous = median(rate for _, rate in history)
        result["prior_median_per_1000"] = float(previous)
        result["new_appearance"] = all(matched == 0 for matched, _ in history) and current[0] >= 2
        if previous:
            result["rising"] = current[1] >= 2 * previous and current[0] >= 2
    return result


def compare(count_gates, rank, peer_count, covered, thresholds):
    if covered is not True:
        return "pending"
    if rank is not None and count_gates[1] and peer_count >= 40 and rank >= thresholds[1]:
        return LEVELS[2]
    if rank is not None and count_gates[0] and rank >= thresholds[0]:
        return LEVELS[1]
    if not count_gates[0]:
        return LEVELS[0]
    if rank is None:
        return "pending"
    return LEVELS[0]


def evaluate_platform(sample, as_of, days=28):
    authors = set()
    threads = defaultdict(set)
    comments = defaultdict(set)
    originators = defaultdict(set)
    action_authors = defaultdict(set)
    action_threads = defaultdict(set)
    for thread, author in sample.get("thread_owners", {}).items():
        originators[key(thread)].add(key(author).casefold())
    for record in sample["evidence"]:
        if record.get("type", "text") not in ("text", "comment", "caption", "speech", "subtitle"):
            raise ValueError("visual observations and inferences cannot enter the text heat panel")
        at = timestamp(record["published_at"])
        author, thread = key(record["author"]).casefold(), key(record["thread"])
        kind = record["kind"]
        if kind == "post":
            originators[thread].add(author)
        elif kind != "comment":
            raise ValueError("evidence kind must be post or comment")
        if not as_of - timedelta(days=days) < at <= as_of:
            continue
        authors.add(author)
        threads[thread].add(author)
        if kind == "comment":
            comments[thread].add(author)
        actions = record.get("actions", [])
        if not isinstance(actions, list) or any(action not in ACTION_TYPES for action in actions):
            raise ValueError("actions must be a list of supported firsthand actions")
        if actions:
            key(record.get("id"))
            key(record.get("action_quote"))
            for action in actions:
                action_authors[action].add(author)
            action_threads[thread].add(author)
    for thread in comments:
        comments[thread].difference_update(originators[thread])

    spread_threads = independent_threads(threads)
    spread_gates = [len(authors) >= people and spread_threads >= needed
                    for people, needed, _ in SPREAD]
    actors = len(set().union(*action_authors.values()))
    action_thread_count = independent_threads(action_threads)
    strength_met = actors >= ACTION_AUTHORS and action_thread_count >= ACTION_THREADS
    panel = sample.get("density_panel")
    density = rank = None
    peers = []
    if panel is not None:
        matched, density = proportions(panel)
        peers = [count(value, panel["eligible_threads"])
                 for value in panel["peer_matching_threads"]]
        rank = percentile(matched, peers)
    spread = compare(spread_gates, rank, len(peers), sample.get("spread_covered", False),
                     [marks for _, _, marks in SPREAD])

    peak = max(map(len, comments.values()), default=0)
    resonance_gates = [peak >= needed for needed, _ in RESONANCE]
    panel = sample.get("resonance_panel")
    comparable_peak = resonance_rank = None
    resonance_peers = []
    if panel is not None:
        selected = {key(thread) for thread in panel["sampled_threads"]}
        if not selected:
            raise ValueError("resonance_panel must name the sampled discussion threads")
        comparable_peak = max(len(comments[thread]) for thread in selected)
        resonance_peers = [count(value) for value in panel["peer_peak_commenters"]]
        resonance_rank = percentile(comparable_peak, resonance_peers)
    tested_gates = resonance_gates if comparable_peak is None else [
        comparable_peak >= needed for needed, _ in RESONANCE
    ]
    resonance = compare(tested_gates, resonance_rank, len(resonance_peers),
                        sample.get("resonance_covered", False),
                        [marks for _, marks in RESONANCE])

    return {
        "authors": len(authors),
        "threads": len(threads),
        "independent_threads": spread_threads,
        "discussion_base": ("met" if spread_gates[0] else
                            "below_threshold" if sample.get("spread_covered") is True else "pending"),
        "demand_strength": {
            "status": ("met" if strength_met else
                       "below_threshold" if sample.get("actions_covered") is True else "pending"),
            "action_authors": actors,
            "action_threads": action_thread_count,
            "authors_by_action": {action: len(ids) for action, ids in sorted(action_authors.items())},
        },
        "gaps": {
            "spread_coverage_missing": sample.get("spread_covered") is not True,
            "resonance_coverage_missing": sample.get("resonance_covered") is not True,
            "spread_authors_to_hot": max(0, SPREAD[0][0] - len(authors)),
            "independent_threads_to_hot": max(0, SPREAD[0][1] - spread_threads),
            "peak_commenters_to_hot": max(0, RESONANCE[0][0] -
                                          (peak if comparable_peak is None else comparable_peak)),
            "spread_peers_p90_p95": [max(0, n-len(peers)) for n in (20, 40)],
            "resonance_peers_p90_p95": [max(0, n-len(resonance_peers)) for n in (20, 40)],
            "missing_week_slots": sum(w is None for w in sample.get("weekly_panel", [None]*5)),
        },
        "spread": {
            "level": spread,
            "count_gate": spread_gates[0],
            "very_hot_count_gate": spread_gates[1],
            "per_1000": None if density is None else float(density),
            "percentile": None if rank is None else float(rank),
            "peer_count": len(peers),
        },
        "resonance": {
            "level": resonance,
            "count_gate": resonance_gates[0],
            "very_hot_count_gate": resonance_gates[1],
            "peak_commenters": peak,
            "comparable_peak_commenters": comparable_peak,
            "percentile": None if resonance_rank is None else float(resonance_rank),
            "peer_count": len(resonance_peers),
        },
        "trend": trend(sample.get("weekly_panel", [None] * 5)),
    }


def evaluate_problem(platforms, as_of, days=28):
    results = {name: evaluate_platform(sample, as_of, days)
               for name, sample in platforms.items()}
    statuses = {result[route]["level"] for result in results.values()
                for route in ("spread", "resonance")}
    level = ("very_hot" if "very_hot" in statuses else "hot" if "hot" in statuses else
             "pending" if not statuses or "pending" in statuses else "below_threshold")
    eligible_platforms = [name for name, result in results.items()
                          if result["discussion_base"] == "met" and
                          result["demand_strength"]["status"] == "met"]
    return {"level": level, "platforms": results,
            "product_evidence_platforms": sorted(eligible_platforms)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    try:
        source = json.loads(args.input.read_text(encoding="utf-8-sig"))
        as_of = timestamp(source["as_of"])
        days = count(source.get("days", 28))
        if not days:
            raise ValueError("days must be positive")
        results = {problem: evaluate_problem(platforms, as_of, days)
                   for problem, platforms in source["problems"].items()}
    except (AttributeError, KeyError, OSError, TypeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
