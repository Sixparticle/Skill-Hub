#!/usr/bin/env python3
"""Rebuild an expansion-trial scorecard from archived samples and request logs.

Supports both the legacy wide-run files (sample-index.json / request-audit.json)
and the current run files (samples.jsonl / requests.jsonl + net-by-request.json).
All counts are derived from local records; nothing is fetched or paid.
"""

import argparse
from collections import Counter, defaultdict
import json
import math
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

PLATFORMS = ("Reddit", "TikTok", "YouTube", "Facebook")
LINK_ROLES = {"firsthand", "purchase_concern", "workaround", "counterevidence", "other", "none"}


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def load_jsonl(path):
    with open(path, encoding="utf-8-sig") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def parse_time(value):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=datetime.now().astimezone().tzinfo)
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.astimezone()


def endpoint_platform(endpoint, explicit=None):
    if explicit:
        return str(explicit).strip()
    low = str(endpoint or "").lower()
    for platform in PLATFORMS:
        if platform.lower() in low:
            return platform
    return "Other"


def text_of(sample):
    return " ".join(str(sample.get(key) or "").strip() for key in ("title", "body", "description")).strip()


def request_platform(request):
    return request.get("platform") or endpoint_platform(request.get("endpoint"))


def read_legacy(run_dir):
    samples = load_json(run_dir / "sample-index.json")
    audit = load_json(run_dir / "request-audit.json")
    requests = []
    for row in audit:
        requests.append({
            "platform": row.get("platform") or endpoint_platform(row.get("endpoint")),
            "endpoint": row.get("endpoint"),
            "phase": "discovery",
            "calls": int(row.get("requests", 1) or 0),
            "ok": None,
            "micro": int(row.get("micro", 0) or 0),
            "rows": row.get("raw"),
            "in_window": row.get("in_window_before_dedup"),
            "dedup": row.get("usable"),
            "kind": row.get("kind"),
            "entry": row.get("entry"),
            "sequence": row.get("sequence"),
        })
    items = []
    for row in samples:
        ready = (row.get("date_basis") == "timestamp" and bool(row.get("date"))
                 and bool(str(row.get("source") or "").strip())
                 and bool(str(row.get("url") or "").strip())
                 and bool(text_of(row)))
        items.append({
            "platform": row.get("platform"),
            "id": str(row.get("id") or ""),
            "author": row.get("author"),
            "source": row.get("source"),
            "url": row.get("url"),
            "raw_date": row.get("date"),
            "date": parse_time(row.get("date")),
            "in_window": True,
            "kind": "post",
            "phase": "discovery",
            "ready": ready,
            "reason": None if ready else ("relative_date" if row.get("date_basis") != "timestamp" else "no_text"),
            "request_ref": ("legacy_sequence", row.get("sequence")),
            "entry": row.get("entry"),
        })
    notes = ["legacy sample-index.json has no author column; ready count follows the document's 7,432 after 8 deleted-author records, recomputation may be 7,440"]
    return {"samples": items, "requests": requests, "format": "legacy", "notes": notes,
            "window": {"start": None, "end": None}, "segments": None,
            "comments": None, "request_phase": "discovery",
            "all_phase_micro": sum(r["micro"] for r in requests)}


def read_current(run_dir, phase="discovery"):
    samples_raw = load_jsonl(run_dir / "samples.jsonl")
    requests_raw = load_jsonl(run_dir / "requests.jsonl")
    net_path = run_dir / "net-by-request.json"
    net = {row["name"]: row for row in load_json(net_path)} if net_path.exists() else {}

    requests = []
    for row in requests_raw:
        if row.get("phase") not in (phase, "discovery_comments"):
            continue
        name = row.get("name")
        hit = net.get(name, {})
        meta = row.get("meta") or {}
        requests.append({
            "platform": endpoint_platform(row.get("endpoint"), row.get("platform")),
            "endpoint": row.get("endpoint"),
            "phase": row.get("phase"),
            "calls": 1,
            "ok": row.get("status") == "ok",
            "micro": int(meta.get("charged_micro", 0) or 0),
            "rows": hit.get("rows"),
            "in_window": hit.get("inwin") if "inwin" in hit else hit.get("in30"),
            "dedup": None,
            "name": name,
            "body": row.get("body") or row.get("query"),
        })

    request_by_name = {r.get("name"): r for r in requests_raw if r.get("name")}
    items = []
    for row in samples_raw:
        kind = row.get("kind")
        if kind not in ("post", "video", "comment"):
            continue
        platform = row.get("platform")
        published = row.get("published_at")
        in_window = bool(row.get("inwin")) if "inwin" in row else True
        text = text_of(row)
        if kind == "comment":
            ready = False
            reason = "comment"
        else:
            checks = {
                "no_date": not published,
                "no_author": not str(row.get("author") or "").strip(),
                "no_source": not str(row.get("source") or "").strip(),
                "no_url": not str(row.get("url") or "").strip(),
                "no_text": not text,
            }
            failed = next((name for name, bad in checks.items() if bad), None)
            ready = failed is None and in_window
            reason = failed if failed else (None if in_window else "out_of_window")
        name = row.get("request")
        req = request_by_name.get(name, {})
        items.append({
            "platform": platform,
            "id": str(row.get("id") or ""),
            "author": row.get("author"),
            "source": row.get("source"),
            "url": row.get("url"),
            "raw_date": published,
            "date": parse_time(row.get("published_beijing") or published),
            "in_window": in_window,
            "kind": kind,
            "phase": row.get("phase"),
            "ready": ready,
            "reason": reason,
            "request_ref": ("name", name),
            "entry": req.get("endpoint"),
        })

    comments = [x for x in items if x["kind"] == "comment"]
    items = [x for x in items if x["kind"] in ("post", "video")]
    # Keep only discovery samples for the trial scorecard; fixed/targeted are recorded separately.
    if any(x.get("phase") is not None for x in items):
        items = [x for x in items if x.get("phase") == phase]
    if comments:
        comments = [x for x in comments if x.get("phase") in (phase, "discovery_comments", None)]

    window = None
    segments = None
    plan_path = run_dir / "coverage-plan.json"
    if plan_path.exists():
        plan = load_json(plan_path)
        window = {"start": plan.get("window_start"), "end": plan.get("window_end")}
        segments = plan.get("segments")
    all_micro = sum(int((r.get("meta") or {}).get("charged_micro", 0) or 0) for r in requests_raw)
    return {"samples": items, "requests": requests, "format": "current", "notes": [],
            "window": window, "segments": segments, "comments": comments,
            "all_phase_micro": all_micro, "request_phase": phase}


def make_segments(window_start, window_end, days_spec=None):
    start = parse_time(window_start)
    end = parse_time(window_end)
    if not start or not end or end <= start:
        return []
    if days_spec:
        lengths = [int(x) for x in str(days_spec).split(",") if str(x).strip()]
    else:
        total_days = (end - start).total_seconds() / 86400
        lengths = []
        left = total_days
        while left > 1e-6:
            step = min(7.0, left)
            lengths.append(int(round(step)) if abs(step - round(step)) < 1e-6 else step)
            left -= step
    segments = []
    cursor = start
    for length in lengths:
        nxt = cursor + timedelta(days=length)
        segments.append({"start": cursor, "end": nxt, "days": length})
        cursor = nxt
    if segments:
        segments[-1]["end"] = max(segments[-1]["end"], end)
    total_days = (end - start).total_seconds() / 86400
    for seg in segments:
        seg["check_line"] = math.ceil(BASE_TARGET * seg["days"] / (len(PLATFORMS) * total_days))
    return segments


def load_segments(parsed, args):
    if args.window_start and args.window_end:
        return make_segments(args.window_start, args.window_end, args.segment_days)
    if parsed.get("segments"):
        out = []
        for seg in parsed["segments"]:
            out.append({"start": parse_time(seg.get("start")), "end": parse_time(seg.get("end")),
                        "days": seg.get("days"), "check_line": seg.get("check_line")})
        return out
    window = parsed.get("window") or {}
    if window.get("start") and window.get("end"):
        return make_segments(window["start"], window["end"], args.segment_days)
    return []


def grid_counts(ready_items, segments):
    rows = defaultdict(int)
    for item in ready_items:
        when = item.get("date")
        if not when:
            continue
        for idx, seg in enumerate(segments):
            if seg["start"] <= when < seg["end"] or (idx == len(segments) - 1 and seg["start"] <= when <= seg["end"]):
                rows[(item["platform"], idx)] += 1
                break
    table = {}
    for platform in PLATFORMS:
        counts = [rows[(platform, i)] for i in range(len(segments))]
        passed = sum(1 for i, value in enumerate(counts) if value >= segments[i]["check_line"])
        table[platform] = {"counts": counts, "check_lines": [s["check_line"] for s in segments],
                           "cells_passed": passed, "cells_total": len(segments)}
    return table


def archive_overlap(ready_items, run_dir, run_id, index_path):
    if not index_path or not Path(index_path).exists():
        return None
    db = sqlite3.connect(index_path)
    try:
        runs = [(r[0], r[1]) for r in db.execute("SELECT id, as_of FROM runs ORDER BY as_of, id")]
        if not runs:
            return None
        rid = run_id or run_dir.name
        keys = {(item["platform"].lower(), item["id"]) for item in ready_items}
        if rid in {r[0] for r in runs}:
            order = [r[0] for r in runs]
            prior = order[:order.index(rid)]
            peer = set()
            for prior_id in prior:
                peer |= {(p, i) for p, i in db.execute("SELECT platform, item_id FROM samples WHERE run_id = ?", (prior_id,))}
            scope = f"prior runs before {rid}"
        else:
            peer = {(p, i) for p, i in db.execute("SELECT platform, item_id FROM samples")}
            scope = "all archived samples (run id not found in index)"
        if not keys:
            return {"scope": scope, "ready": 0, "overlap": 0, "overlap_rate": 0, "first_seen": 0}
        inter = keys & peer
        return {
            "scope": scope,
            "ready": len(keys),
            "overlap": len(inter),
            "overlap_rate": round(len(inter) / len(keys) * 100, 1),
            "first_seen": len(keys) - len(inter),
            "first_seen_rate": round((len(keys) - len(inter)) / len(keys) * 100, 1),
            "overlap_by_platform": dict(Counter(p for p, _ in inter)),
        }
    finally:
        db.close()


def evaluate(parsed, args):
    requests = parsed["requests"]
    samples = parsed["samples"]
    entry = defaultdict(lambda: {"platform": "", "endpoint": "", "calls": 0, "ok": 0, "ok_known": False,
                                 "micro": 0, "rows": 0, "rows_known": False,
                                 "in_window": 0, "in_window_known": False, "ready": 0, "support": False})
    for req in requests:
        key = (req["platform"], req["endpoint"])
        g = entry[key]
        g["platform"], g["endpoint"] = key
        g["calls"] += req.get("calls", 0) or 0
        if req.get("phase") == "discovery_comments":
            g["support"] = True
        if req.get("ok") is not None:
            g["ok_known"] = True
            g["ok"] += int(bool(req.get("ok")))
        g["micro"] += int(req.get("micro", 0) or 0)
        if req.get("rows") is not None:
            g["rows_known"] = True
            g["rows"] += int(req.get("rows") or 0)
        if req.get("in_window") is not None:
            g["in_window_known"] = True
            g["in_window"] += int(req.get("in_window") or 0)

    unique = {}
    for item in samples:
        if not item.get("in_window", True):
            continue
        key = (item["platform"], item["id"])
        if key not in unique or (item.get("ready") and not unique[key].get("ready")):
            unique[key] = item
    ready_items = [item for item in unique.values() if item.get("ready")]
    request_endpoint = {}
    for req in requests:
        if req.get("name"):
            ref = ("name", req.get("name"))
        else:
            ref = ("legacy_sequence", req.get("sequence"))
        request_endpoint[ref] = (req["platform"], req["endpoint"])
    for item in ready_items:
        key = request_endpoint.get(item.get("request_ref"))
        if key and key in entry:
            entry[key]["ready"] += 1
    total_calls = sum(g["calls"] for g in entry.values())
    total_micro = sum(g["micro"] for g in entry.values())
    total_ready = len(ready_items)
    entries = []
    for g in entry.values():
        entries.append({
            "platform": g["platform"], "endpoint": g["endpoint"], "calls": g["calls"],
            "ok": g["ok"] if g["ok_known"] else None,
            "micro": g["micro"], "usd": round(g["micro"] / 1e6, 6),
            "rows": g["rows"] if g["rows_known"] else None,
            "in_window": g["in_window"] if g["in_window_known"] else None,
            "ready": g["ready"],
            "ready_per_call": round(g["ready"] / g["calls"], 2) if g["calls"] else 0,
            "cost_per_1000_ready": round(g["micro"] / 1e6 / g["ready"] * 1000, 4) if g["ready"] else None,
            "share_spend_pct": round(g["micro"] / total_micro * 100, 1) if total_micro else None,
            "share_ready_pct": round(g["ready"] / total_ready * 100, 1) if total_ready else None,
        })
    entries.sort(key=lambda r: (-r["ready"], r["endpoint"] or ""))

    unique = {}
    for item in samples:
        if not item.get("in_window", True):
            continue
        unique.setdefault((item["platform"], item["id"]), item)
    dedup_total = len(unique)
    loss = Counter()
    for item in unique.values():
        if not item.get("ready"):
            loss[item.get("reason") or "not_ready"] += 1
    if parsed.get("comments") is not None:
        comment_items = {}
        for item in parsed["comments"]:
            if item.get("in_window", True):
                comment_items.setdefault((item["platform"], item["id"]), item)
        comments_fetched = len(parsed["comments"])
        comments_total = len(comment_items)
        comments_ready = len(comment_items)
    else:
        comments_fetched = None
        comments_total = None
        comments_ready = None
    distinct_sources = len({(x["platform"], x["source"]) for x in ready_items if x.get("source")})
    distinct_authors = len({(x["platform"], x["author"]) for x in ready_items if x.get("author")})
    top10 = Counter((x["platform"], x["source"]) for x in ready_items if x.get("source")).most_common(10)
    platform_ready = Counter(x["platform"] for x in ready_items)
    requests_total = sum(1 for _ in requests)
    request_phase = parsed.get("request_phase", "discovery")
    funnel = {
        "calls": total_calls,
        "discovery_calls": sum(int(r.get("calls", 1) or 0) for r in requests if r.get("phase") == request_phase),
        "comment_calls": sum(int(r.get("calls", 1) or 0) for r in requests if r.get("phase") == "discovery_comments"),
        "requests": requests_total,
        "charged_micro": total_micro,
        "charged_usd": round(total_micro / 1e6, 5),
        "raw_rows": sum(g["rows"] for g in entry.values() if not g["support"]),
        "rows_complete": all(g["rows_known"] for g in entry.values() if not g["support"]),
        "in_window_before_dedup": sum(g["in_window"] for g in entry.values() if not g["support"]),
        "in_window_complete": all(g["in_window_known"] for g in entry.values() if not g["support"]),
        "dedup_in_window": dedup_total,
        "screening_ready": total_ready,
        "screening_ready_rate_of_dedup_pct": round(total_ready / dedup_total * 100, 1) if dedup_total else None,
        "loss_reasons": dict(loss),
        "comments": comments_total,
        "comments_fetched": comments_fetched,
        "comments_in_window": comments_ready,
        "distinct_sources": distinct_sources,
        "distinct_authors": distinct_authors,
        "top10_source_share_pct": round(sum(v for _, v in top10) / total_ready * 100, 1) if total_ready else None,
        "platform_ready": dict(platform_ready),
        "platform_share_pct": {p: round(platform_ready.get(p, 0) / total_ready * 100, 1) if total_ready else 0 for p in PLATFORMS},
    }
    budget = args.budget
    reserve = args.reserve
    cost_per_1000 = total_micro / 1e6 / total_ready * 1000 if total_ready else None
    cost_per_1000 = round(cost_per_1000, 5) if cost_per_1000 is not None else None
    budget_view = {
        "cap_usd": budget, "reserve_usd": reserve,
        "cost_per_1000_ready": cost_per_1000,
        "ready_per_dollar": round(total_ready / (total_micro / 1e6)) if total_micro else None,
        "target": args.target,
        "projected_cost_for_target": round(args.target * cost_per_1000 / 1000, 4) if cost_per_1000 is not None else None,
        "wide_available_after_reserve": round(max(0.0, budget - reserve), 3),
        "ready_from_available_budget": round(max(0.0, budget - reserve) / cost_per_1000 * 1000, 0) if cost_per_1000 else None,
        "remaining_after_actual_and_reserve": round(budget - total_micro / 1e6 - reserve, 5),
        "all_phase_charged_usd": round(parsed.get("all_phase_micro", total_micro) / 1e6, 5),
        "unallocated_after_all_phase": round(budget - parsed.get("all_phase_micro", total_micro) / 1e6, 5),
    }
    segments = load_segments(parsed, args)
    grid = grid_counts(ready_items, segments) if segments else None
    overlap = archive_overlap(ready_items, args.run_dir, args.run_id, args.archive_index)
    status = None
    if args.screening_audit and Path(args.screening_audit).exists():
        audit = load_json(args.screening_audit)
        status = dict(Counter(x.get("status") for x in audit))
    return {
        "run_dir": str(args.run_dir),
        "format": parsed["format"],
        "window": parsed.get("window"),
        "funnel": funnel,
        "entries": entries,
        "date_grid": grid,
        "archive_overlap": overlap,
        "budget": budget_view,
        "screening_status": status,
        "notes": parsed.get("notes", []),
    }


BASE_TARGET = 10000


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--format", choices=("auto", "legacy", "current"), default="auto")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--archive-index", type=Path)
    parser.add_argument("--run-id")
    parser.add_argument("--screening-audit", type=Path)
    parser.add_argument("--window-start")
    parser.add_argument("--window-end")
    parser.add_argument("--segment-days", help="comma-separated segment lengths in days, e.g. 7,7,7,7,2")
    parser.add_argument("--budget", type=float, default=3.0)
    parser.add_argument("--reserve", type=float, default=1.5)
    parser.add_argument("--target", type=int, default=30000)
    args = parser.parse_args()
    try:
        run_dir = args.run_dir
        if not run_dir.is_dir():
            raise ValueError(f"run directory not found: {run_dir}")
        fmt = args.format
        if fmt == "auto":
            if (run_dir / "samples.jsonl").exists() and (run_dir / "requests.jsonl").exists():
                fmt = "current"
            elif (run_dir / "sample-index.json").exists() and (run_dir / "request-audit.json").exists():
                fmt = "legacy"
            else:
                raise ValueError("cannot detect sample/request files in run directory; pass --format")
        parsed = read_legacy(run_dir) if fmt == "legacy" else read_current(run_dir)
        result = evaluate(parsed, args)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"scorecard error: {error}\n")
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
