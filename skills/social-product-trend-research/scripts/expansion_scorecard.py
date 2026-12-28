#!/usr/bin/env python3
"""Recompute an expansion card locally from legacy or normalized archives."""
import argparse
from collections import Counter, defaultdict
from datetime import timedelta
import json
import math
from pathlib import Path
import sqlite3

import trial_history as history
from review_queue import priority
from trial_metrics import review_problems, checkpoints

PLATFORMS = ("Reddit", "TikTok", "YouTube", "Facebook")
DISCOVERY = ("discovery", "discovery_comments")
BASE_TARGET = 10000
parse_time = history.timestamp


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def lines(path):
    with path.open(encoding="utf-8-sig") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def platform(name):
    return next((p for p in PLATFORMS if p.casefold() in str(name).casefold()), "Other")


def text_of(row):
    return "\n".join(str(v).strip() for v in (row.get("title"), row.get("full") or row.get("body")
                     or row.get("description") or row.get("excerpt") or row.get("caption"))
                     if v and str(v).strip().casefold() not in ("[removed]", "[deleted]")).strip()


def normalize(row, legacy=False):
    x = dict(row)
    x["platform"] = next((p for p in PLATFORMS if p.casefold() == row["platform"].strip().casefold()), None)
    if x["platform"] is None:
        raise ValueError("unsupported sample platform")
    x["id"] = str(row.get("id") or "").strip()
    x["request"] = str(row.get("sequence") if legacy else row.get("request"))
    x["text"] = text_of(x)
    x["body_readable"] = bool(str(x.get("full") or x.get("body") or x.get("description") or "").strip())
    x["date"] = parse_time(row.get("date") if legacy else row.get("published_at"))
    if row.get("kind") == "comment" and not x.get("url"):
        x["url"] = row.get("parent_url")
    basis = str(row.get("date_basis") or "").casefold()
    if (basis.startswith(("relative", "unknown", "estimated", "approx"))
            or row.get("date_verified") is False or
            (x["platform"] == "YouTube" and not (basis or row.get("date_verified") is True
                                                or row.get("date_field") in ("publish_date", "publishedAt")))):
        x["date"] = None
    if legacy:
        x["phase"] = "discovery"
        x["screening_score"] = row.get("score")
        if row.get("kind") != "comment":
            x["kind"] = "video" if x["platform"] in ("TikTok", "YouTube") else "post"
            if row.get("date_basis") != "timestamp":
                x["date"] = None
    author = str(row.get("author") or "").strip().casefold()
    checks = {"no_date": not x["date"], "no_id": not x["id"],
              "no_author": author in ("", "[deleted]", "[removed]", "deleted", "unknown", "anonymous"),
              "no_source": str(row.get("source") or "").strip().casefold() in
              ("", "unknown", "[deleted]", "[removed]") and x["kind"] != "comment",
              "no_url": not history.canonical(x.get("url")), "no_text": not x["text"]}
    x["reason"] = next((k for k, bad in checks.items() if bad), None)
    x["ready"] = not x["reason"]
    return x


def visual_candidate(row, lo, hi):
    if row.get("kind") != "video" or not row.get("video_version"):
        return False
    item = normalize(row)
    return item["reason"] in (None, "no_text") and lo <= item["date"] <= hi


def read_legacy(directory):
    posts = load_json(directory / "sample-index.json")
    full_file = directory / "screening-full-input.json"
    full = {(r["platform"], str(r["id"])): r for r in load_json(full_file)} if full_file.exists() else {}
    samples = [normalize(dict(r, **full.get((r["platform"], str(r.get("id"))), {})), True) for r in posts]
    comments = directory / "comments-index.json"
    if comments.exists():
        for c in load_json(comments):
            p = c.get("platform", "Reddit")
            extra = full.get((p + " 评论", str(c["id"])), {})
            samples.append(normalize({**c, **extra, "platform": p, "kind": "comment"}, True))
    requests = []
    for r in load_json(directory / "request-audit.json"):
        requests.append(dict(name=str(r["sequence"]), phase="discovery", endpoint=r["endpoint"],
                             platform=r.get("platform") or platform(r["endpoint"]), calls=r.get("requests", 1),
                             micro=r.get("micro"), maximum=r.get("max_micro"), ok=None, raw=r.get("raw"),
                             in_count=r.get("in_window_before_dedup")))
    summary = directory / "summary.json"
    window = load_json(summary).get("window_utc", []) if summary.exists() else []
    notes = ["Legacy archive only contains retained posts. Raw counts from request audit, later phases unknown."]
    if not full and any(not r.get("author") for r in posts):
        notes.append("Missing legacy authors: supply screening-full-input.json to verify eligibility.")
    return samples, requests, window, None, notes


def read_current(directory):
    records = list(lines(directory / "requests.jsonl"))
    if records and all(r.get("attempt_no") is not None for r in records):
        if any(type(r["attempt_no"]) is not int or r["attempt_no"] < 1 for r in records):
            raise ValueError("attempt numbers must be positive integers")
        if len({r["attempt_no"] for r in records}) != len(records):
            raise ValueError("attempt numbers must be unique")
        records.sort(key=lambda r: r["attempt_no"])
        order = "attempt_no"
    else:
        order = "file order (approximate, no complete attempt_no sequence)"
    requests = []
    for i, r in enumerate(records):
        meta = r.get("meta") or {}
        if meta.get("charged_micro") is None:
            meta = r.get("_treg") or {}
        requests.append(dict(name=str(r.get("name") or f"unnamed-{i}"), endpoint=r["endpoint"],
                             platform=r.get("platform") or platform(r["endpoint"]), calls=1,
                             phase=r.get("phase") or "discovery", micro=meta.get("charged_micro"),
                             maximum=r.get("max_micro"), ok=r.get("status") == "ok"))
    by_name = {r["name"]: r for r in requests}
    samples = []
    for r in lines(directory / "samples.jsonl"):
        if r.get("kind") not in ("post", "video", "comment"):
            continue
        req = by_name.get(str(r.get("request")))
        r["phase"] = r.get("phase") or (req["phase"] if req else "discovery")
        if req and r["phase"] != req["phase"]:
            raise ValueError("sample and request phases disagree")
        samples.append(normalize(r))
    f = directory / "coverage-plan.json"
    plan = load_json(f) if f.exists() else {}
    return samples, requests, [plan.get("window_start"), plan.get("window_end")], plan.get("segments"), [
        "Attempt order: " + order, "Rows count normalized posts/videos, not unparsed provider payloads."]


def make_segments(start, end, spec=None):
    days = (end-start).total_seconds()/86400
    lengths = [float(v) for v in spec.split(",")] if spec else []
    if spec and (not all(v > 0 for v in lengths) or not math.isclose(sum(lengths), days, abs_tol=1e-5)):
        raise ValueError("--segment-days must cover the requested window")
    if not spec:
        left = days
        while left > 1e-8:
            lengths.append(min(7, left))
            left -= lengths[-1]
    result = []
    for span in lengths:
        nxt = start + timedelta(days=span)
        result.append((start, nxt, math.ceil(BASE_TARGET * span/(len(PLATFORMS)*days))))
        start = nxt
    return result


def grid_counts(items, segments):
    counts = Counter()
    for x in items:
        for i, (a, b, _) in enumerate(segments):
            if a <= x["date"] < b or (i == len(segments)-1 and x["date"] == b):
                counts[x["platform"], i] += 1
                break
    grid = {}
    for p in PLATFORMS:
        values = [counts[p, i] for i in range(len(segments))]
        limits = [s[2] for s in segments]
        grid[p] = dict(counts=values, check_lines=limits,
                       deficits=[max(0, b-a) for a, b in zip(values, limits)],
                       cells_passed=sum(a >= b for a, b in zip(values, limits)), cells_total=len(segments))
    return grid


def deduplicate(rows):
    # Union all ID, canonical-link and manually confirmed material matches, including bridges.
    parent = list(range(len(rows)))
    def root(i):
        while i != parent[i]:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    keys = {}
    for i, x in enumerate(rows):
        for k in history.tokens(x):
            if k in keys:
                parent[root(i)] = root(keys[k])
            keys[k] = i
    selected = {}
    for i, x in enumerate(rows):
        group = root(i)
        if group not in selected or (x["ready"] and not selected[group]["ready"]):
            selected[group] = x
    for i, x in enumerate(rows):
        rep = selected[root(i)]
        if x is not rep:
            rep.setdefault("also_seen", []).append(x)
    return list(selected.values())


def archive_overlap(ready_items, run_dir, run_id, index_path):
    if not index_path:
        return None
    snap = history.build(index_path, current=run_id or Path(run_dir).name)
    return history.summarize(ready_items, snap)


def entries(requests, raw, dated, ready, legacy):
    result = []
    by_request = {r["name"]: r for r in requests}
    grouped = defaultdict(list)
    for r in requests:
        grouped[r["platform"], r["endpoint"]].append(r)
    cost = sum(r["micro"] or 0 for r in requests)
    raw_by = Counter(x["request"] for x in raw)
    dated_by = Counter(x["request"] for x in dated)
    ready_by = Counter(x["request"] for x in ready)
    for (p, ep), group in grouped.items():
        names = {r["name"] for r in group}
        count = sum(r["calls"] for r in group)
        micro = sum(r["micro"] or 0 for r in group)
        n = sum(ready_by[k] for k in names)
        known = all(r["micro"] is not None for r in group)
        income = sum(r["raw"] or 0 for r in group) if legacy else sum(raw_by[k] for k in names)
        in_count = None if legacy else sum(dated_by[k] for k in names)
        result.append(dict(platform=p, endpoint=ep, calls=count,
                           ok=None if legacy else sum(r["ok"] for r in group), micro=micro,
                           usd=micro/1e6, cost_complete=known, rows=income, in_window=in_count,
                           ready=n, ready_per_call=round(n/count, 2) if count else None,
                           cost_per_1000_ready=round(micro/1000/n, 5) if n and known else None,
                           share_spend_pct=round(micro/cost*100, 1) if cost else None,
                           share_ready_pct=round(n/len(ready)*100, 1) if ready else None))
    return sorted(result, key=lambda r: -r["ready"]), len([x for x in ready if x["request"] not in by_request])


def reading_queue(ready, output, strategy):
    rows = []
    for x in ready:
        score, signals = priority(x["text"])
        prior = x.get("screening_score")
        if type(prior) not in (float, int) or not math.isfinite(prior):
            prior = None
        rows.append(dict(platform=x["platform"], id=x["id"], ref=x.get("ref"), priority=score,
                         signals=signals, request=x["request"], body=x["body_readable"],
                         archived_score=prior, chars=len(x["text"])))
    if strategy == "auto":
        strategy = "archived" if rows and all(x["archived_score"] is not None for x in rows) else "arrival"
    if strategy == "archived" and any(x["archived_score"] is None for x in rows):
        raise ValueError("archived order requires a numeric screening score on every ready record")
    for col, rank in (("archived_score", "archived_rank"), ("priority", "priority_rank")):
        if all(x[col] is not None for x in rows):
            ranked = sorted(rows, key=lambda x: (-x[col], x["ref"] or x["id"], x["platform"]))
            for i, x in enumerate(ranked, 1):
                x[rank] = i
    if strategy != "arrival":
        rows.sort(key=lambda x: x[strategy + "_rank"])
    output.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return strategy


def evaluate(directory, args):
    legacy = args.format == "legacy" or (args.format == "auto" and not (directory / "samples.jsonl").exists())
    samples, reqs, window, plan, notes = (read_legacy if legacy else read_current)(directory)
    if len({x["name"] for x in reqs}) != len(reqs):
        raise ValueError("unique request names required")
    if any(r["calls"] != 1 for r in reqs):
        raise ValueError("use one request per attempt to reconstruct checkpoints")
    if bool(args.window_start) != bool(args.window_end):
        raise ValueError("supply both window bounds")
    lo, hi = map(parse_time, (args.window_start, args.window_end) if args.window_start else window or (None, None))
    if not lo or not hi or hi <= lo:
        raise ValueError("supply a valid start and end including timezone")
    if plan and not args.window_start and not args.segment_days:
        segments = [(parse_time(s["start"]), parse_time(s["end"]), s["check_line"]) for s in plan]
        if (segments[0][0] != lo or segments[-1][1] < hi or
                any(a is None or b is None or b <= a for a, b, _ in segments) or
                any(i[1] != j[0] for i, j in zip(segments, segments[1:]))):
            raise ValueError("plan segments must be contiguous and cover the window")
    else:
        segments = make_segments(lo, hi, args.segment_days)
    if args.window_start:
        notes.append("Filtered evidence only. Costs and attempts cover the original acquisition.")
    wide = [r for r in reqs if r["phase"] in DISCOVERY]
    order = {r["name"]: i for i, r in enumerate(wide)}
    in_scope = [x for x in samples if x["date"] and lo <= x["date"] <= hi]
    discovery = [x for x in samples if x["phase"] == "discovery" and x["kind"] != "comment"]
    dated = [x for x in in_scope if x["phase"] == "discovery" and x["kind"] != "comment"]
    dated.sort(key=lambda x: order.get(x["request"], len(wide)))
    locatable = [x for x in dated if x["id"] or history.canonical(x.get("url"))]
    unique = deduplicate(locatable)
    ready = [x for x in unique if x["ready"]]
    comments = [x for x in samples if x["phase"] in DISCOVERY and x["kind"] == "comment"]
    # Replies can share the parent URL. Only the platform comment ID identifies a comment.
    valid_comments = list({(x["platform"], x["id"]): x for x in reversed(comments)
                           if x["id"] and x["date"] and lo <= x["date"] <= hi}.values())
    by_entry, unmatched = entries(wide, discovery, dated, ready, legacy)
    sources = Counter((x["platform"], x["source"]) for x in ready)
    authors = {(x["platform"], x["author"]) for x in ready}
    n = len(ready)
    platforms = Counter(x["platform"] for x in ready)
    amount = sum(r["micro"] or 0 for r in wide)
    row_total = sum((r.get("raw") or 0) for r in wide) if legacy else len(discovery)
    before_count = None if legacy else len(dated)
    result = dict(calls=len(wide), requests=len(wide),
                  visual_candidates=len({(x["platform"], x["id"]) for x in dated
                                         if visual_candidate(x, lo, hi)}),
                  discovery_calls=sum(r["phase"] == "discovery" for r in wide),
                  comment_calls=sum(r["phase"] == "discovery_comments" for r in wide),
                  charged_micro=amount, charged_usd=amount/1e6,
                  cost_complete=all(r["micro"] is not None for r in wide),
                  raw_rows=row_total, rows_complete=not legacy or all(r.get("raw") is not None for r in wide),
                  in_window_before_dedup=before_count, in_window_complete=not legacy,
                  unverified_date_rows=sum(x["date"] is None for x in discovery),
                  unverified_marked_in_window=len({(x["platform"], x["id"]) for x in discovery
                        if x["date"] is None and (legacy or x.get("inwin"))}),
                  unlocatable=len(dated)-len(locatable), dedup_in_window=len(unique), screening_ready=n,
                  screening_ready_rate_of_dedup_pct=round(100*n/len(unique), 4) if unique else None,
                  loss_reasons=dict(Counter(x["reason"] for x in unique if not x["ready"])),
                  comments_fetched=len(comments), comments_in_window=len(valid_comments), comments=len(valid_comments),
                  distinct_sources=len(sources), distinct_authors=len(authors),
                  top10_source_share_pct=round(100*sum(c for _, c in sources.most_common(10))/n, 1) if n else None,
                  platform_ready={p: platforms[p] for p in PLATFORMS},
                  platform_share_pct={p: round(platforms[p]*100/n, 1) if n else None for p in PLATFORMS},
                  platform_sources=dict(Counter(p for p, _ in sources)), unmatched_ready=unmatched,
                  platform_authors=dict(Counter(p for p, _ in authors)),
                  nonempty_body=sum(x["body_readable"] for x in ready),
                  languages=dict(Counter(x.get("language") or "unknown" for x in ready)))
    if legacy:
        result["provider_in_window_before_dedup"] = sum(r.get("in_count") or 0 for r in wide)
        notes.append("Reliable pre-dedup count unknown. Prior provider window totals may include relative dates.")
    rid = args.run_id or directory.name
    snap = None
    if args.history:
        snap = load_json(args.history)
    elif args.archive_index:
        snap = history.build(args.archive_index, current=rid, previous=args.previous_run, zone=hi.tzinfo)
    if snap is not None:
        history.verify(snap, hi, rid)
    else:
        notes.append("No history supplied: first-seen metrics unknown.")
    overlap = history.summarize(ready, snap)
    ledger = load_json(args.review) if args.review else {}
    metrics, discovered = review_problems(ledger, in_scope, ready, snap, amount, reqs)
    batches, budget = checkpoints(reqs, ready, unique, snap, discovered, ledger, args, legacy,
                                  valid_comments, segments)
    strategy = None
    if args.queue_output:
        strategy = reading_queue(ready, args.queue_output, getattr(args, "queue_order", "auto"))
    status = None
    if args.screening_audit:
        active = {x.get("ref") for x in ready if x.get("ref")}
        status = dict(Counter(x.get("status") for x in load_json(args.screening_audit)
                              if x.get("ref") in active))
    return dict(run_dir=str(directory), run_id=rid, queue_order=strategy, format="legacy" if legacy else "current",
                window=dict(start=lo.isoformat(), end=hi.isoformat()), funnel=result,
                entries=by_entry, date_grid=grid_counts(unique, segments),
                ready_date_grid=grid_counts(ready, segments), archive_overlap=overlap,
                budget=budget, checkpoints=batches, checkpoint_scope="retrospective with final deduplication",
                problems=metrics, screening_status=status, notes=notes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--format", choices=("auto", "legacy", "current"), default="auto")
    parser.add_argument("--output", type=Path)
    sources = parser.add_mutually_exclusive_group()
    sources.add_argument("--archive-index", type=Path)
    sources.add_argument("--history", type=Path, help="frozen trial_history.py snapshot")
    parser.add_argument("--run-id")
    parser.add_argument("--previous-run")
    parser.add_argument("--review", type=Path, help="problem and checkpoint ledger")
    parser.add_argument("--queue-output", type=Path, help="optional local JSONL, every ready ID in reading order")
    parser.add_argument("--queue-order", choices=("auto", "archived", "arrival", "priority"), default="auto",
                        help="auto preserves complete archived scores, otherwise arrival. Priority is exploratory.")
    parser.add_argument("--screening-audit", type=Path)
    parser.add_argument("--window-start")
    parser.add_argument("--window-end")
    parser.add_argument("--segment-days")
    parser.add_argument("--budget", type=float, default=3.0)
    parser.add_argument("--reserve", type=float, default=1.5)
    parser.add_argument("--target", type=int, default=30000)
    args = parser.parse_args()
    try:
        if args.target <= 0 or not all(math.isfinite(v) and v >= 0 for v in (args.reserve, args.budget)):
            raise ValueError("invalid budget or target")
        result = evaluate(args.run_dir, args)
        text = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
        if args.output:
            args.output.write_text(text + "\n", encoding="utf-8")
        print(text)
    except (ValueError, OSError, TypeError, KeyError, sqlite3.Error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
