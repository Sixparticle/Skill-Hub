#!/usr/bin/env python3
"""Build a layered reading plan for one offline re-screen arm.

Reads a frozen snapshot (prepare_rescreen.py output) and writes, for one variant:
a reading queue with a fixed character budget, blind reading chunks, a persistent read
log, the stratified audit sample and the excluded material list. The script only
schedules reading; it never decides whether a post states a real problem.

Arm A replays the archived screening order. Arm B keeps the same scoring function
but reallocates the reading budget over score order, platform/date/source rotation
and low-score exploration. Both arms share the scoring rule, the seed, the budget
unit and the comment reserve.
"""
import argparse
from collections import deque
from material_trace import snapshot_window, root
import hashlib
import json
import random
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from review_queue import priority, stratified

CODE_VERSION = "reading_plan/1.0"
PLATFORMS = ("Reddit", "TikTok", "YouTube", "Facebook")
SCORE_PATTERNS = [
    ("fail", r"\b(broke(n)?|breaks|broken it|ripped|torn|snapped|cracked|leak(s|ing|ed)?|fell apart|falling apart|stopped working|doesn'?t work|didn'?t work|won'?t work|failed|failure|malfunction)\b", 3),
    ("repair", r"\b(repair|fix(ed|ing)?|mend(ed)?|patch(ed|ing)?|glue(d)?|solder|weld)\b", 2),
    ("friction", r"\b(annoying|frustrat\w+|so hard|too hard|difficult|struggle|struggling|pain in|hassle|tedious|tired of|sick of|drives me (crazy|nuts)|can'?t stand|hate (that|how|when))\b", 3),
    ("ask", r"\b(how (do|can) i|how to|what'?s the best way|any (way|tips|advice|suggestions?|recommendations?|ideas?)|is there a (way|tool|product|thing))\b", 3),
    ("wish", r"\b(i wish|wish (there|they|someone)|why (isn'?t|doesn'?t|can'?t) (there|anyone)|if only)\b", 4),
    ("buy", r"\b(returned|return it|refund|bought a new|buying a new|replacement|replace (it|the|my)|sent it back|went through \d+)\b", 2),
    ("diy", r"\b(diy|made my own|homemade|improvised|macgyver|jerry.?rig|rigged up|3d printed|workaround|hack)\b", 3),
    ("wear", r"\b(wear(s|ing)? out|worn out|wearing out|rust(ed|y)?|corrod\w+|degraded|deteriorat\w+|keeps? (breaking|falling|slipping|coming) )\b", 3),
    ("repeat", r"\b(again and again|every (time|few|couple)|twice a|three times|constant(ly)?|keeps? happening|same problem)\b", 2),
    ("tried", r"\b(tried|i'?ve tried|already tried|nothing (works|has worked)|no luck)\b", 2),
    ("solution", r"\b(solution|looking for|need (a|something)|alternatives?|alternative to|instead of)\b", 1),
    ("help", r"\b(please help|any help|help me|stuck|can'?t figure)\b", 2),
]
COMPILED = [(name, re.compile(pat, re.I), weight) for name, pat, weight in SCORE_PATTERNS]


def screener_score(row):
    """Same rule set as the archived run's screener.py, kept in the Skill for reuse."""
    text = ((row.get("title") or "") + " " + (row.get("body") or "")).strip()
    lowered = text.lower()
    if len(lowered) < 25:
        return 0, []
    hits = []
    total = 0
    for name, pattern, weight in COMPILED:
        if pattern.search(lowered):
            hits.append(name)
            total += weight
    if "?" in text:
        total += 1
        hits.append("question")
    if re.search(r"\b(i|my|we|our)\b", lowered):
        total += 1
    if len(lowered) > 300:
        total += 1
    return total, hits


def band_of(score):
    if score >= 8:
        return "s>=8"
    if score >= 5:
        return "s>=5"
    if score >= 3:
        return "s>=3"
    return "s<3"


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_jsonl(path):
    rows = []
    with Path(path).open(encoding="utf-8-sig") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def write_jsonl(path, rows):
    with Path(path).open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def text_of(row):
    return (row.get("text") or ((row.get("title") or "") + "\n" + (row.get("body") or ""))).strip()


def date_segment(stamp, window, days=7):
    if not stamp:
        return "unknown"
    start = window[0]
    index = int((stamp - start).total_seconds() // (days * 86400))
    return f"seg{index}"


def build_streams(posts, window, seed):
    """Return the three allocation streams for arm B plus the score order for arm A."""
    order = sorted(posts, key=lambda r: (-r["score"], r["order"]))
    by_platform_date = defaultdict(list)
    for row in order:
        by_platform_date[(row["platform"], row["date_segment"])].append(row)

    rotation = []
    platforms = [p for p in PLATFORMS if any(r["platform"] == p for r in order)]
    segments = sorted({r["date_segment"] for r in order})
    tree = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for row in order:
        tree[row["platform"]][row["date_segment"]][row["source"]].append(row)
    segment_cursor = {p: 0 for p in platforms}
    source_cursor = defaultdict(lambda: defaultdict(int))
    platform_cursor = 0
    while True:
        progressed = False
        for offset in range(len(platforms)):
            platform = platforms[(platform_cursor + offset) % len(platforms)]
            rows_by_segment = tree[platform]
            if not rows_by_segment:
                continue
            segment_list = sorted(rows_by_segment)
            start = segment_cursor[platform]
            for segment_offset in range(len(segment_list)):
                segment = segment_list[(start + segment_offset) % len(segment_list)]
                by_source = rows_by_segment[segment]
                if not by_source:
                    continue
                source_list = sorted(by_source)
                source_start = source_cursor[platform][segment]
                for source_offset in range(len(source_list)):
                    source = source_list[(source_start + source_offset) % len(source_list)]
                    bucket = by_source[source]
                    if bucket:
                        rotation.append(bucket.pop(0))
                        source_cursor[platform][segment] = (source_start + source_offset + 1) % len(source_list)
                        progressed = True
                        break
                if progressed:
                    segment_cursor[platform] = (start + segment_offset + 1) % len(segment_list)
                    break
            if progressed:
                platform_cursor = (platform_cursor + offset + 1) % len(platforms)
                break
        if not progressed:
            break
    seen = set()
    rotation_unique = []
    for row in rotation:
        key = (row["platform"], row["id"])
        if key not in seen:
            seen.add(key)
            rotation_unique.append(row)

    rng = random.Random(seed)
    lower_half = []
    rest = []
    for platform in platforms:
        pool = [r for r in order if r["platform"] == platform]
        if not pool:
            continue
        cut = pool[len(pool) // 2:]
        lower_half.extend(cut)
        rest.extend(pool[:len(pool) // 2])
    # The two half-slices above are disjoint.
    rng.shuffle(rest)
    explore = lower_half + rest
    seen = set()
    explore_unique = []
    for row in explore:
        key = (row["platform"], row["id"])
        if key not in seen:
            seen.add(key)
            explore_unique.append(row)
    return order, rotation_unique, explore_unique


def merge_streams(streams, weights, budget, targets=None):
    """Interleave streams by their character share; transfer the share of exhausted streams.

    `targets` optionally overrides the per-stream character targets (weights * budget
    by default). The discovery arm passes the remaining targets after its reach round.
    """
    transfers = []
    active = {name: deque(items) for name, items in streams.items()}
    weights = dict(weights)
    spent = {name: 0 for name in streams}
    target = {name: (targets[name] if targets else weights[name] * budget)
              for name in streams}
    order = []
    used = set()
    while active:
        if not any(active.values()):
            break
        best = None
        for name, items in active.items():
            if not items:
                continue
            if target[name] <= 0:
                continue
            ratio = (spent[name] + len(items[0]["text"])) / target[name]
            if best is None or ratio < best[1]:
                best = (name, ratio)
        if best is None:
            for name, items in active.items():
                if items:
                    best = (name, 0)
                    break
        name = best[0]
        row = active[name].popleft()
        key = (row["platform"], row["id"])
        if key in used:
            continue
        used.add(key)
        spent[name] += len(row["text"])
        order.append(dict(row, stream=name))
        if not active[name]:
            share = target[name] - spent[name]
            if share > 0:
                for other in active:
                    if active[other]:
                        target[other] += share * (weights[other] / max(1e-9, sum(
                            weights[k] for k in active if active[k])))
                transfers.append(dict(stream=name, chars=share))
    return order, transfers


# Discovery-mode entrance shares (first experiment plan; the production
# baseline stays on arm A/B). Explicit asks/failures, taken action, paid but
# still struggling, low-rank and new-source exploration.
DISCOVERY_WEIGHTS = {"explicit": 0.40, "action": 0.20, "paid_failure": 0.20, "explore": 0.20}


def merge_streams_reach(streams, weights, budget, stats_out=None):
    """Reach every entrance once, then split the remaining budget by share.

    Each entrance with readable inventory first gets one fitting item so no
    entrance is missed before margins are split. Items larger than an
    entrance's target are deferred to the tail with a recorded reason instead
    of being silently truncated. A row hitting several entrances is read once
    and keeps its first selecting entrance as `stream`. When `stats_out` is a
    dict it receives per-entrance reach accounting: inventory, queued chars,
    target, shortfall, deferred ids, untouched flag and transfers. Untouched
    entrances mean the entrance was untested this run.
    """
    active = {name: deque(items) for name, items in streams.items()}
    targets = {name: weights[name] * budget for name in streams}
    used = set()
    order = []
    deferred_rows = []
    for name in streams:
        items = active[name]
        picked = False
        deferred = []
        while items and not picked:
            row = items.popleft()
            key = (row["platform"], row["id"])
            if key in used:
                continue
            if targets[name] > 0 and len(row["text"]) <= targets[name]:
                used.add(key)
                order.append(dict(row, stream=name))
                picked = True
            else:
                deferred.append(dict(row, stream=name, deferred="oversize_for_share"))
        deferred_rows.extend(deferred)
    spent = Counter()
    for row in order:
        spent[row["stream"]] += len(row["text"])
    remaining = {name: max(0, targets[name] - spent[name]) for name in streams}
    rest = {name: [r for r in items if (r["platform"], r["id"]) not in used]
            for name, items in active.items()}
    body, transfers = merge_streams(rest, weights, budget, targets=remaining)
    order.extend(body)
    seen = set((r["platform"], r["id"]) for r in order)
    for row in deferred_rows:
        key = (row["platform"], row["id"])
        if key in used or key in seen:
            continue
        seen.add(key)
        order.append(row)
    if stats_out is not None:
        queued = Counter()
        chars = Counter()
        for row in order:
            if row.get("deferred"):
                continue
            queued[row["stream"]] += 1
            chars[row["stream"]] += len(row["text"])
        for name in streams:
            stats_out[name] = dict(
                inventory=len(streams[name]),
                inventory_chars=sum(len(r["text"]) for r in streams[name]),
                target_chars=round(targets[name]),
                queued_items=queued[name],
                queued_chars=chars[name],
                shortfall_chars=max(0, round(targets[name]) - chars[name]),
                deferred=sorted({f"{r['platform']}:{r['id']}" for r in deferred_rows
                                 if r["stream"] == name}),
                untouched=queued[name] == 0)
        stats_out["transfers"] = transfers
    return order




def build_queue(posts, comments_by_parent, budget, comment_share, variant, window, seed):
    """Walk the post queue and attach first round comments, capped by the comment reserve."""
    comment_cap = round(budget * comment_share)
    spent_posts = 0
    spent_comments = 0
    read_posts = []
    read_comments = []
    queue = []
    transfers = []
    if variant == "a":
        order = [dict(p, stream="score") for p in sorted(posts, key=lambda r: (-r["score"], r["order"]))]
        weights = {"score": 1.0}
    else:
        score_order, rotation, explore = build_streams(posts, window, seed)
        merged, transfers = merge_streams({"score": score_order, "rotation": rotation,
                                           "explore": explore},
                                          {"score": 0.70, "rotation": 0.20, "explore": 0.10}, budget)
        order = merged
    for row in order:
        if spent_posts + spent_comments >= budget:
            break
        text = row["text"]
        if spent_posts + len(text) + spent_comments > budget:
            continue
        spent_posts += len(text)
        read_posts.append(row)
        queue.append(dict(material_id=f"{row['platform']}:{row['id']}", kind="post",
                          platform=row["platform"], id=row["id"], stream=row.get("stream", "score"),
                          score=row["score"], chars=len(text), title=row.get("title"),
                          body=row.get("body"), text=text, source=row.get("source"),
                          published_at=row.get("published_at"), request=row.get("request"),
                          date_segment=row.get("date_segment")))
        for comment in comments_by_parent.get((row["platform"], row["id"]), []):
            if spent_comments >= comment_cap:
                break
            if not comment["text"] or spent_comments + len(comment["text"]) > comment_cap:
                continue
            if spent_posts + spent_comments + len(comment["text"]) > budget:
                continue
            spent_comments += len(comment["text"])
            read_comments.append(comment)
            queue.append(dict(material_id=f"{row['platform']}:{comment['id']}", kind="comment",
                              platform=comment["platform"], id=comment["id"], stream="comments",
                              chars=len(comment["text"]), text=comment["text"],
                              parent_id=comment.get("parent_id"), thread_id=root(comment)[0],
                              published_at=comment.get("published_at"),
                              request=comment.get("request")))
    return dict(queue=queue, read_posts=read_posts, read_comments=read_comments,
                spent_posts=spent_posts, spent_comments=spent_comments,
                comment_cap=comment_cap, tail=budget - spent_posts - spent_comments,
                transfers=transfers)


def build_batches(posts, budget_each, batches, seed, exclude_ids):
    """Split the remaining pool into batches that rotate platform, date, source and band.

    The plan is to read a fixed character budget per batch and to let every batch reach
    a different platform and date segment, so a batch never repeats the coverage of the
    previous one. Exhausted layers are recorded instead of silently skipped.
    """
    pool = [p for p in posts if f"{p['platform']}:{p['id']}" not in exclude_ids]
    groups = defaultdict(list)
    for row in pool:
        groups[(row["platform"], row["date_segment"], row["source"])].append(row)
    for key in groups:
        groups[key].sort(key=lambda r: (-r["score"], r["order"]))
    keys = sorted(groups)
    random.Random(seed).shuffle(keys)
    cursors = {key: 0 for key in keys}
    sequence = []
    while True:
        progressed = False
        for key in keys:
            bucket = groups[key]
            if cursors[key] < len(bucket):
                sequence.append(bucket[cursors[key]])
                cursors[key] += 1
                progressed = True
                break
        if not progressed:
            break
    result = []
    index = 0
    for number in range(1, batches + 1):
        items = []
        spent = 0
        while index < len(sequence) and spent < budget_each:
            row = sequence[index]
            index += 1
            if spent + len(row["text"]) > budget_each:
                continue
            spent += len(row["text"])
            items.append(row)
        platforms = Counter(r["platform"] for r in items)
        segments = Counter(r["date_segment"] for r in items)
        result.append(dict(batch=number, items=items, chars=spent, budget=budget_each,
                           posts=len(items), platforms=dict(platforms), segments=dict(segments),
                           remaining_after=len(sequence) - index))
    return result, len(sequence)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot-dir", type=Path, required=True)
    parser.add_argument("--variant", choices=("a", "b"), required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--budget-chars", type=int)
    parser.add_argument("--comment-share", type=float, default=0.10)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--chunk-chars", type=int, default=300000)
    parser.add_argument("--holdout-share", type=float, default=0.20)
    parser.add_argument("--audit-per-platform", type=int, default=40)
    parser.add_argument("--targeted-per-platform", type=int, default=5)
    parser.add_argument("--calibration", type=Path, help="newline separated material ids used for calibration")
    parser.add_argument("--targeted", type=Path, help="newline separated material ids for targeted audit")
    parser.add_argument("--scores", type=Path, help="archived ranked screen used to verify the score rule")
    parser.add_argument("--stage", choices=("one", "two"), default="one",
                        help="one builds an arm queue, two builds the staged re-read batches")
    parser.add_argument("--batches", type=int, default=4, help="number of stage two batches")
    parser.add_argument("--exclude-read", action="append", type=Path, default=[],
                        help="completed reading receipts from the same frozen snapshot")
    parser.add_argument("--exclude-audit", type=Path, help="audit sample already reviewed")
    args = parser.parse_args()
    try:
        snapshot = args.snapshot_dir
        manifest = json.loads((snapshot / "manifest.json").read_text(encoding="utf-8-sig"))
        budget = args.budget_chars if args.budget_chars else manifest.get("budget_chars")
        if not budget:
            raise ValueError("supply --budget-chars or a frozen budget in the manifest")
        seed = args.seed if args.seed is not None else manifest.get("random_seed", 0)
        share = args.comment_share
        window = snapshot_window(manifest)

        if args.stage == "two":
            exclude = set()
            for path in args.exclude_read:
                if path.exists():
                    for row in read_jsonl(path):
                        if row.get("platform") and row.get("id"):
                            exclude.add(f"{row['platform']}:{row['id']}")
            if args.exclude_audit and args.exclude_audit.exists():
                for row in read_jsonl(args.exclude_audit):
                    key = row.get("key") or (f"{row.get('platform')}:{row.get('id')}")
                    if key:
                        exclude.add(key)
            holdout_ids = set()
            for row in read_jsonl(Path(args.output_dir).parent / "arm-a" / "excluded.jsonl"):
                if row.get("reason") == "holdout":
                    holdout_ids.add(row["material_id"])
            exclude |= holdout_ids
            if args.calibration and args.calibration.exists():
                exclude |= {l.strip() for l in args.calibration.read_text(encoding="utf-8-sig").splitlines()
                            if l.strip()}
            ready = [r for r in read_jsonl(snapshot / "ready.jsonl") if text_of(r)]
            posts = []
            for index, row in enumerate(ready):
                text = text_of(row)
                score, hits = screener_score(dict(row, title=row.get("title"), body=row.get("body")))
                posts.append(dict(row, text=text, score=score, signals=hits, order=index,
                                  band=band_of(score),
                                  date_segment=date_segment(
                                      datetime.fromisoformat(row["published_at"]) if row.get("published_at") else None,
                                      window)))
            batches, remaining = build_batches(posts, budget // args.batches, args.batches, seed, exclude)
            out = args.output_dir
            (out / "materials").mkdir(parents=True, exist_ok=True)
            for entry in batches:
                write_jsonl(out / "materials" / f"batch-{entry['batch']:02d}.jsonl",
                            [dict(material_id=f"{r['platform']}:{r['id']}", kind="post",
                                  platform=r["platform"], id=r["id"], score=r["score"],
                                  chars=len(r["text"]), text=r["text"], title=r.get("title"), body=r.get("body"),
                                  source=r.get("source"), published_at=r.get("published_at"),
                                  date_segment=r.get("date_segment"), band=r.get("band"))
                             for r in entry["items"]])
            plan = dict(code_version=CODE_VERSION, stage="two", experiment=manifest.get("experiment"),
                        seed=seed, budget_chars=budget, batches=args.batches,
                        budget_per_batch=budget // args.batches, pool_remaining=remaining,
                        excluded=len(exclude),
                        per_batch=[dict(batch=e["batch"], posts=e["posts"], chars=e["chars"],
                                        budget=e["budget"], platforms=e["platforms"],
                                        segments=e["segments"], remaining_after=e["remaining_after"])
                                   for e in batches])
            (out / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n",
                                           encoding="utf-8")
            print(json.dumps(plan, ensure_ascii=False, indent=2))
            return

        ready = [r for r in read_jsonl(snapshot / "ready.jsonl") if text_of(r)]
        comments = read_jsonl(snapshot / "comments.jsonl")
        by_parent = defaultdict(list)
        for comment in comments:
            parent = root(comment)[0]
            if not parent:
                continue
            by_parent[(comment["platform"], parent)].append(comment)
        for key in by_parent:
            by_parent[key].sort(key=lambda c: (str(c.get("published_at") or ""), str(c["id"])))

        posts = []
        for index, row in enumerate(ready):
            text = text_of(row)
            score, hits = screener_score(dict(row, title=row.get("title"), body=row.get("body")))
            posts.append(dict(row, text=text, score=score, signals=hits, order=index,
                              band=band_of(score),
                              date_segment=date_segment(
                                  datetime.fromisoformat(row["published_at"]) if row.get("published_at") else None,
                                  window)))
        for index, comment in enumerate(comments):
            comment["text"] = comment.get("text") or ""

        calibration = set()
        if args.calibration and args.calibration.exists():
            calibration = {l.strip() for l in args.calibration.read_text(encoding="utf-8-sig").splitlines() if l.strip()}
        eligible_posts = [p for p in posts
                          if f"{p['platform']}:{p['id']}" not in calibration]

        holdout_groups = defaultdict(list)
        for post in eligible_posts:
            holdout_groups[(post["platform"], post["source"], post["date_segment"])].append(post)
        rng = random.Random(seed)
        group_keys = sorted(holdout_groups)
        rng.shuffle(group_keys)
        holdout, holdout_ids = [], set()
        total = len(eligible_posts)
        target = total * args.holdout_share
        for key in group_keys:
            if len(holdout) >= target:
                break
            holdout.extend(holdout_groups[key])
            for post in holdout_groups[key]:
                holdout_ids.add(f"{post['platform']}:{post['id']}")
        reading_posts = [p for p in eligible_posts if f"{p['platform']}:{p['id']}" not in holdout_ids]

        comments_by_parent = {}
        for key, group in by_parent.items():
            kept = [c for c in group
                    if f"{c['platform']}:{c['id']}" not in holdout_ids
                    and f"{c['platform']}:{c['id']}" not in calibration]
            if kept:
                comments_by_parent[key] = kept

        built = build_queue(reading_posts, comments_by_parent, budget, share,
                            args.variant, window, seed)
        out = args.output_dir
        (out / "materials").mkdir(parents=True, exist_ok=True)
        write_jsonl(out / "queue.jsonl", built["queue"])
        (out / "reads.jsonl").touch(exist_ok=True)

        chunks = []
        current = []
        size = 0
        for item in built["queue"]:
            if size + item["chars"] > args.chunk_chars and current:
                chunks.append(current)
                current, size = [], 0
            current.append(item)
            size += item["chars"]
        if current:
            chunks.append(current)
        for number, chunk in enumerate(chunks, 1):
            write_jsonl(out / "materials" / f"chunk-{number:03d}.jsonl", chunk)

        queued_ids = {f"{r['platform']}:{r['id']}" for r in built["read_posts"]}
        population = []
        for post in posts:
            key = f"{post['platform']}:{post['id']}"
            state = "queued" if key in queued_ids else ("holdout" if key in holdout_ids else "unread")
            population.append(dict(platform=post["platform"], id=post["id"], state=state,
                                   band=post["band"], score=post["score"], key=key))
        audit = []
        try:
            audit = stratified([p for p in population if p["state"] != "queued"], args.audit_per_platform, seed)
        except ValueError as error:
            audit = []
            audit_error = str(error)
        else:
            audit_error = None
        targeted = []
        if args.targeted and args.targeted.exists():
            wanted = {l.strip() for l in args.targeted.read_text(encoding="utf-8-sig").splitlines() if l.strip()}
            targeted = [p for p in population if p["key"] in wanted]
        else:
            for platform in PLATFORMS:
                pool = [p for p in population if p["platform"] == platform and p["state"] != "queued"]
                scored = []
                for post in posts:
                    if post["platform"] != platform:
                        continue
                    key = f"{post['platform']}:{post['id']}"
                    if key in queued_ids or key in holdout_ids:
                        continue
                    points, hits = priority(post["text"])
                    scored.append((-points, post["score"], key))
                scored.sort()
                targeted.extend(dict(platform=platform, id=k.split(":", 1)[1], state="targeted",
                                     band=band_of(s), key=k)
                                for _, s, k in scored[:args.targeted_per_platform])
        write_jsonl(out / "audit.jsonl", audit + targeted)

        excluded = [dict(material_id=f"{p['platform']}:{p['id']}", reason="holdout", platform=p["platform"],
                         id=p["id"], source=p["source"], date_segment=p["date_segment"])
                    for p in holdout]
        excluded += [dict(material_id=k, reason="calibration") for k in sorted(calibration)]
        write_jsonl(out / "excluded.jsonl", excluded)

        score_check = None
        if args.scores and args.scores.exists():
            reference = {f"{r['platform']}:{str(r['id'])}": r["score"] for r in read_jsonl(args.scores)}
            mine = {f"{p['platform']}:{p['id']}": p["score"] for p in posts}
            shared = set(reference) & set(mine)
            mismatched = sorted(k for k in shared if reference[k] != mine[k])
            score_check = dict(compared=len(shared), mismatched=len(mismatched),
                               examples=mismatched[:20],
                               relative_order_equal=sorted(
                                   shared, key=lambda k: (-mine[k], k)) == sorted(
                                   shared, key=lambda k: (-reference[k], k)))

        plan = dict(
            code_version=CODE_VERSION, variant=args.variant, experiment=manifest.get("experiment"),
            run_id=manifest.get("run_id"), seed=seed, budget_chars=budget, comment_share=share,
            comment_cap=built["comment_cap"], spent_post_chars=built["spent_posts"],
            spent_comment_chars=built["spent_comments"], tail_chars=built["tail"],
            posts_queued=len(built["read_posts"]), comments_queued=len(built["read_comments"]),
            posts_read=None, comments_read=None,
            pool_ready=len(posts), holdout=len(holdout), calibration_excluded=len(calibration),
            holdout_share=round(len(holdout) / max(1, len(eligible_posts)), 4),
            streams=dict(Counter(item.get("stream") for item in built["queue"])),
            transfers=built["transfers"], chunks=len(chunks),
            audit_rows=len(audit), targeted_rows=len(targeted), audit_error=audit_error,
            score_rule_check=score_check,
            snapshot_fingerprint=manifest.get("input_fingerprints"),
            history_fingerprint=manifest.get("history_fingerprint"))
        (out / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(plan, ensure_ascii=False, indent=2))
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
