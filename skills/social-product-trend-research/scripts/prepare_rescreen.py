#!/usr/bin/env python3
"""Freeze a reproducible offline re-screen snapshot from an archived social run.

Reads an archived run directory (samples, request ledger, raw response packages and a
frozen history snapshot) and writes a self-contained snapshot under --output-dir.
Field handling is shared with expansion_scorecard / trial_history so the offline
re-screen and the online scorecard agree on eligibility, de-duplication and history.
No network access, no market query, no semantic decision: this script only assigns
records to requests, freezes dates and reports what could not be attributed.
"""
import argparse
from material_trace import trace, root
from semantic_review import profile
import hashlib
import json
import os
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path

import expansion_scorecard as score
import trial_history as history

BJ = timezone(timedelta(hours=8))
DISCOVERY = score.DISCOVERY
SCHEMA_VERSION = 1
CODE_VERSION = "prepare_rescreen/1.1"


# ---------------------------------------------------------------- utilities

def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def lines(path):
    with Path(path).open(encoding="utf-8-sig") as handle:
        for line in handle:
            line = line.strip()
            if line:
                yield json.loads(line)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def stamp(raw):
    if raw is None or raw == "":
        return None
    text = str(raw).strip()
    if text in ("None", "null"):
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


def clean(value):
    """Treat the literal strings the archive uses for missing values as missing."""
    if value is None:
        return None
    text = str(value).strip()
    return None if text in ("", "None", "null") else text


def walk(obj):
    if isinstance(obj, dict):
        yield obj
        for value in obj.values():
            if isinstance(value, (dict, list)):
                yield from walk(value)
    elif isinstance(obj, list):
        for value in obj:
            if isinstance(value, (dict, list)):
                yield from walk(value)


# ------------------------------------------------- raw response content index

def reddit_ids(result):
    for row in (result or {}).get("rows") or []:
        if isinstance(row, dict) and row.get("id") is not None:
            yield "Reddit", str(row["id"])


def tiktok_ids(result):
    for node in walk(result):
        if node.get("aweme_id") is not None and node.get("create_time") is not None:
            yield "TikTok", str(node["aweme_id"])


def facebook_ids(result):
    for node in walk(result):
        if "id" not in node:
            continue
        has_text = any(k in node for k in ("message", "text"))
        has_time = any(k in node for k in ("publishTime", "publish_time", "created_time"))
        if has_text and has_time:
            yield "Facebook", str(node["id"])


def youtube_detail(result):
    """Return video id -> raw publishDate text for the detail endpoint only."""
    for node in walk(result):
        ident = node.get("videoId") or node.get("video_id")
        if not ident:
            continue
        published = (node.get("publishDate") or node.get("publish_date") or node.get("publishedDate")
                     or ((node.get("microformat") or {}).get("playerMicroformatRenderer", {})
                         .get("publishDate")))
        if published:
            yield str(ident), str(published)


def comment_ids(result):
    for node in walk(result):
        if node.get("comment_id") is not None and "text" in node:
            yield "TikTok", str(node["comment_id"])


EXTRACTORS = {
    "crawl4ai.reddit.subreddit.posts": reddit_ids,
    "tikhub.tiktok-app-v3-fetch-user-post-videos": tiktok_ids,
    "tikhub.tiktok.search.videos": tiktok_ids,
    "anyapi.facebook.group.posts": facebook_ids,
    "crawl4ai.tiktok.video.comments": comment_ids,
}


def index_responses(response_dir, call_by_id):
    """Map (platform, content id) -> list of (started_at, attempt_no, position, call_id)."""
    index = defaultdict(list)
    youtube = {}
    missing = []
    for path in sorted(Path(response_dir).rglob("*.json")):
        try:
            record = load_json(path)
        except (ValueError, OSError):
            missing.append({"file": str(path), "reason": "unreadable_json"})
            continue
        meta = record.get("_treg") or {}
        call = meta.get("call_id")
        row = call_by_id.get(call)
        if row is None:
            missing.append({"file": str(path), "reason": "call_id_not_in_ledger",
                            "call_id": call})
            continue
        result = record.get("result")
        endpoint = row["endpoint"]
        if endpoint == "tikhub.youtube-web-v2-get-video-info-v2":
            for position, (ident, published) in enumerate(youtube_detail(result), 1):
                youtube[ident] = published
                index["YouTube", ident].append((row["started_ts"], row["attempt_no"], position, call))
            continue
        extractor = EXTRACTORS.get(endpoint)
        if extractor is None:
            continue
        for position, (platform, ident) in enumerate(extractor(result), 1):
            index[platform, ident].append((row["started_ts"], row["attempt_no"], position, call))
    return index, youtube, missing


# ------------------------------------------------------------- request ledger

def read_process_log(run_dir):
    rows = []
    ledger = Path(run_dir) / "ledger"
    if not ledger.is_dir():
        return rows
    for path in sorted(ledger.glob("*.jsonl")):
        for row in lines(path):
            row = dict(row)
            row["_ledger_file"] = path.name
            rows.append(row)
    return rows


def request_meta(row):
    # Both historical exports and current Treg logs, preserving billed zero.
    meta = {key: value for source in ("_treg", "meta", "treg")
            for key, value in (row.get(source) or {}).items() if value is not None}
    if row.get("call_id"):
        meta["call_id"] = row["call_id"]
    return meta


def build_requests(run_dir):
    """Merge the process log and the consolidated ledger into one canonical attempt list."""
    process = read_process_log(run_dir)
    merged = list(lines(Path(run_dir) / "requests.jsonl")) if (Path(run_dir) / "requests.jsonl").exists() else []
    merged_by_call = {}
    for row in merged:
        call = request_meta(row).get("call_id")
        if call:
            merged_by_call[call] = row
    attempts = []
    for index, row in enumerate(process):
        meta = request_meta(row)
        call = meta.get("call_id")
        charged = row.get("charged_micro")
        if charged is None:
            charged = meta.get("charged_micro")
        started = stamp(row.get("started_at"))
        attempts.append(dict(
            source="process_log", ledger_file=row.get("_ledger_file"),
            original_name=row.get("name"), endpoint=row.get("endpoint"), phase=row.get("phase"),
            status=row.get("status"), call_id=call, charged_micro=charged,
            max_micro=row.get("max_micro"), started_at=started.isoformat() if started else None,
            started_ts=started.timestamp() if started else None,
            response_file=row.get("response_file"), log_index=index,
            merged_present=call in merged_by_call if call else False,
            merged_charged_micro=(merged_by_call.get(call, {}) or {}).get("charged_micro") if call else None,
        ))
    known_calls = {a["call_id"] for a in attempts if a["call_id"]}
    for index, row in enumerate(merged):
        call = request_meta(row).get("call_id")
        if call and call in known_calls:
            continue
        charged = row.get("charged_micro")
        if charged is None:
            charged = request_meta(row).get("charged_micro")
        attempts.append(dict(
            source="merged_only", ledger_file=None, original_name=row.get("name"),
            endpoint=row.get("endpoint"), phase=row.get("phase"), status=row.get("status"),
            call_id=call, charged_micro=charged, max_micro=row.get("max_micro"),
            started_at=(stamp(row.get("started_at")).isoformat() if stamp(row.get("started_at")) else None),
            started_ts=(stamp(row.get("started_at")).timestamp() if stamp(row.get("started_at")) else None),
            response_file=row.get("response_file"),
            log_index=len(process) + index, merged_present=True,
            merged_charged_micro=charged,
        ))
    order = sorted(range(len(attempts)), key=lambda i: (
        attempts[i]["started_ts"] if attempts[i]["started_ts"] is not None else datetime.max.replace(tzinfo=timezone.utc).timestamp(),
        attempts[i]["log_index"]))
    for number, index in enumerate(order, 1):
        attempts[index]["attempt_no"] = number
        attempts[index]["name"] = f"{number:04d} {attempts[index]['original_name']}"
    return attempts


# ------------------------------------------------------------ sample adapter

def adapt_samples(run_dir, attempts, index, youtube):
    by_name = {a["name"]: a for a in attempts}
    occurrences = Counter(a["original_name"] for a in attempts)
    for a in attempts:
        if a["original_name"] and occurrences[a["original_name"]] == 1:
            by_name.setdefault(a["original_name"], a)
    samples = []
    unmatched = []
    for row in lines(Path(run_dir) / "samples.jsonl"):
        row = dict(row)
        platform = row.get("platform")
        ident = str(row.get("id") or "").strip()
        key = (platform, ident)
        hits = index.get(key) or []
        origin = "raw_response"
        attempt = None
        if hits:
            floor = datetime.min.replace(tzinfo=timezone.utc).timestamp()
            best = min(hits, key=lambda h: (h[0] if h[0] is not None else floor, h[1], h[2]))
            attempt = next((a for a in attempts if a["call_id"] == best[3]), None)
        else:
            archived = clean(row.get("request"))
            if archived and archived in by_name:
                candidate = by_name[archived]
                if candidate.get("phase") and row.get("phase", candidate["phase"]) == candidate["phase"]:
                    attempt, origin = candidate, "archive_request_field"
        if attempt is None:
            unmatched.append({"platform": platform, "id": ident, "kind": row.get("kind"),
                              "title": (row.get("title") or "")[:80], "reason": "no_verifiable_request"})
            row["request"] = "unmatched"
            row.setdefault("phase", "discovery_comments" if row.get("kind") == "comment" else "discovery")
            row["attribution"] = "unmatched"
        else:
            row["endpoint"] = attempt["endpoint"]
            row["request"] = attempt["name"]
            row["phase"] = attempt["phase"]
            row["attribution"] = origin
            row["attribution_call_id"] = attempt["call_id"]
        if platform == "YouTube":
            raw_published = clean(row.get("date_raw"))
            published = clean(row.get("published_at"))
            detail = youtube.get(ident)
            ok = bool(detail) and detail == raw_published and stamp(published) == stamp(raw_published) \
                and stamp(published) is not None and stamp(published).tzinfo is not None
            if ok:
                row["date_verified"] = True
                row["date_evidence"] = "raw_detail_publishDate"
            else:
                row["date_evidence"] = "detail_mismatch" if detail else "no_raw_detail"
        samples.append(row)
    return samples, unmatched


def eligible(samples, window):
    lo, hi = window
    dated = []
    for row in samples:
        if row.get("kind") == "comment":
            continue
        if row.get("phase") != "discovery":
            continue
        if str(row.get("request")) == "unmatched":
            # No verifiable raw package: never guess an address or count as independent support.
            continue
        item = score.normalize(row)
        if item["date"] and lo <= item["date"] <= hi and item["id"]:
            dated.append(item)
    ordered = sorted(dated, key=lambda x: str(x["request"]))
    unique = score.deduplicate(ordered)
    ready = [x for x in unique if x["ready"]]
    return dated, unique, ready


def isolate_thread_conflicts(items):
    """Split out records whose own fields disagree about the root post.

    A conflict that cannot be confirmed from the frozen packages must not enter
    the screening pool; it is isolated with the conflicting fields for review.
    """
    kept, conflicts = [], []
    for item in items:
        _, source = root(item)
        if source == "conflict":
            conflicts.append(dict(
                platform=item.get("platform"), id=item.get("id"), kind=item.get("kind"),
                author=item.get("author"), url=item.get("url"),
                title=(item.get("title") or "")[:80],
                conflict_fields={k: item.get(k) for k in
                                 ("thread_id", "post_id", "link_id", "video_id", "parent_id", "parent_url")
                                 if item.get(k)}))
        else:
            kept.append(item)
    return kept, conflicts


def comment_pool(samples, window):
    lo, hi = window
    pool = {}
    for row in samples:
        if row.get("kind") != "comment":
            continue
        item = score.normalize(row)
        if not item["id"] or not item["date"]:
            continue
        if not (lo <= item["date"] <= hi):
            continue
        key = (item["platform"], item["id"])
        if key not in pool or (pool[key].get("phase") not in DISCOVERY and item.get("phase") in DISCOVERY):
            pool[key] = item
    return list(pool.values())


# ------------------------------------------------------------------- output

def write_json(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_jsonl(path, rows):
    with Path(path).open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def reconcile(attempts, unmatched, missing_files, balance_delta=None):
    by_phase = defaultdict(lambda: dict(attempts=0, ok=0, failed=0, charged_micro=0,
                                       unknown_charge=0, call_ids=set()))
    for attempt in attempts:
        bucket = by_phase[attempt.get("phase") or "unknown"]
        bucket["attempts"] += 1
        if attempt.get("status") == "ok":
            bucket["ok"] += 1
        elif attempt.get("status") == "failed":
            bucket["failed"] += 1
        if attempt.get("charged_micro") is None:
            bucket["unknown_charge"] += 1
        else:
            bucket["charged_micro"] += attempt["charged_micro"]
        if attempt.get("call_id"):
            bucket["call_ids"].add(attempt["call_id"])
    phases = {}
    for phase, bucket in by_phase.items():
        phases[phase] = dict(attempts=bucket["attempts"], ok=bucket["ok"], failed=bucket["failed"],
                              charged_micro=bucket["charged_micro"],
                              charged_usd=round(bucket["charged_micro"] / 1e6, 6),
                              unknown_charge_attempts=bucket["unknown_charge"],
                              distinct_call_ids=len(bucket["call_ids"]))
    ids = [a["call_id"] for a in attempts if a.get("call_id")]
    seen = set()
    duplicates = [i for i in ids if i in seen or seen.add(i)]
    charges = defaultdict(set)
    for a in attempts:
        if a.get("call_id") and a.get("charged_micro") is not None:
            charges[a["call_id"]].add(a["charged_micro"])
    conflicts = sorted(k for k, fees in charges.items() if len(fees) > 1)
    known = sum(next(iter(fees)) for fees in charges.values() if len(fees) == 1)
    difference = None if balance_delta is None else balance_delta - known
    return dict(
        phases=phases,
        unique_known_micro=known, conflicting_call_ids=conflicts,
        balance_delta_micro=balance_delta, unexplained_micro=difference,
        balance_verified=difference == 0 and not conflicts and len(charges) == len(attempts),
        total_attempts=len(attempts),
        free_attempts=sum(a.get("charged_micro") == 0 for a in attempts),
        paid_attempts=sum((a.get("charged_micro") or 0) > 0 for a in attempts),
        missing_call_ids=len(attempts) - len(ids),
        reconciled=not (difference or duplicates or len(attempts) != len(ids) or unmatched or missing_files
                        or any(a.get("charged_micro") is None for a in attempts)),
        charged_micro=sum(a.get("charged_micro") or 0 for a in attempts),
        unknown_charge_attempts=sum(1 for a in attempts if a.get("charged_micro") is None),
        distinct_call_ids=len(set(ids)),
        duplicate_call_ids=sorted(set(duplicates)),
        unmatched_records=len(unmatched),
        missing_response_packages=missing_files,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--history", type=Path, help="frozen history snapshot (trial_history.py output)")
    parser.add_argument("--experiment", default="rescreen-offline")
    parser.add_argument("--variant", default="a")
    parser.add_argument("--run-id")
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--window-start")
    parser.add_argument("--window-end")
    parser.add_argument("--budget-chars", type=int, default=0,
                        help="per-variant visible character budget; 0 leaves it unset")
    parser.add_argument("--comment-share", type=float, default=0.10)
    parser.add_argument("--balance-delta-micro", type=int, help="observed balance before minus after, micro USD")
    parser.add_argument("--reference", type=Path,
                        help="reference scorecard to diff against (record level)")
    parser.add_argument("--reference-ids", type=Path,
                        help="newline separated Platform|id eligible list from the reference logic")
    args = parser.parse_args()
    try:
        run_dir = args.run_dir
        out = args.output_dir / "snapshot"
        out.mkdir(parents=True, exist_ok=True)
        plan = load_json(run_dir / "coverage-plan.json") if (run_dir / "coverage-plan.json").exists() else {}
        state = load_json(run_dir / "state.json") if (run_dir / "state.json").exists() else {}
        window = plan.get("window_start"), plan.get("window_end")
        if not all(window) and isinstance(plan.get("window"), dict):
            window = plan["window"].get("start"), plan["window"].get("end")
        if not all(window) and state.get("window"):
            window = tuple(state["window"])
        if args.window_start or args.window_end:
            window = args.window_start, args.window_end
        lo, hi = stamp(window[0]), stamp(window[1])
        if not lo or not hi or hi <= lo:
            raise ValueError("supply a valid window with time zone")

        attempts = build_requests(run_dir)
        call_by_id = {a["call_id"]: a for a in attempts if a.get("call_id")}
        index, youtube, missing_files = index_responses(run_dir / "responses", call_by_id)
        samples, unmatched = adapt_samples(run_dir, attempts, index, youtube)
        dated, unique, ready = eligible(samples, (lo, hi))
        ready_pool, ready_conflicts = isolate_thread_conflicts(ready)
        comments = comment_pool(samples, (lo, hi))
        comments, comment_conflicts = isolate_thread_conflicts(comments)
        conflict_rows = ready_conflicts + comment_conflicts

        history_data = load_json(args.history) if args.history else None
        overlap = history.summarize(ready_pool, history_data) if history_data else None
        if history_data:
            history.verify(history_data, hi, plan.get("run_id") or (args.run_id or run_dir.name))

        ready_rows = []
        for item in ready_pool:
            ready_rows.append(dict(
                **trace(item), platform=item["platform"], id=item["id"], kind=item.get("kind"), source=item.get("source"),
                author=item.get("author"), url=item.get("url"), parent_url=item.get("parent_url"),
                request=item.get("request"),
                phase=item.get("phase"), published_at=item.get("date") and item["date"].isoformat(),
                chars=len(item["text"]), body_readable=item.get("body_readable"),
                text=item["text"], title=item.get("title"), body=item.get("body") or item.get("full"),
                also_seen_texts=[x["text"] for x in item.get("also_seen", []) if x.get("text")],
            ))
        comments_rows = [dict(kind="comment", author=c.get("author"), platform=c["platform"], id=c["id"], url=c.get("url"),
                               parent_url=c.get("parent_url"),
                               parent_id=c.get("parent_id"), **trace(c),
                               request=c.get("request"),
                               phase=c.get("phase"), published_at=c["date"].isoformat(),
                               chars=len(c["text"]), text=c["text"]) for c in comments]
        # Visual records and non-discovery evidence never inflate text screening counts.
        visual = [dict(row, published_at=score.parse_time(row["published_at"]).isoformat())
                  for row in samples if score.visual_candidate(row, lo, hi)]
        supplemental = [score.normalize(row) for row in samples
                        if row.get("phase") not in DISCOVERY and row.get("kind") in ("post", "video")]
        supplemental = [dict(**trace(x), platform=x["platform"], id=x["id"], text=x["text"], kind=x["kind"],
                             phase=x["phase"], author=x["author"], url=x["url"], request=x["request"],
                             published_at=x["date"].isoformat()) for x in supplemental
                        if x["ready"] and lo <= x["date"] <= hi]
        write_jsonl(out / "supplemental.jsonl", supplemental)
        write_jsonl(out / "visual.jsonl", visual)
        write_jsonl(out / "requests.jsonl", attempts)
        endpoints = {a["name"]: a.get("endpoint") for a in attempts if a.get("name")}
        write_json(out / "coverage.json", profile([dict(r, endpoint=r.get("endpoint") or
                   endpoints.get(r.get("request"))) for r in samples]))
        write_json(out / "trace.json", dict(
            thread_sources=dict(Counter(r.get("thread_source") or "unknown"
                                        for r in ready_rows + comments_rows)),
            conflict_isolated=len(conflict_rows), unmatched=len(unmatched),
            note="conflict rows carry their own conflicting fields; unmatched rows stay in unmatched.jsonl"))
        write_jsonl(out / "conflicts.jsonl", conflict_rows)
        write_jsonl(out / "samples.jsonl", samples)
        write_jsonl(out / "ready.jsonl", ready_rows)
        write_jsonl(out / "comments.jsonl", comments_rows)
        write_jsonl(out / "unmatched.jsonl", unmatched)

        by_platform = Counter(r["platform"] for r in ready_rows)
        cost = reconcile(attempts, unmatched, missing_files, args.balance_delta_micro)
        manifest = dict(
            schema_version=SCHEMA_VERSION, code_version=CODE_VERSION, experiment=args.experiment,
            variant=args.variant, source_run_id=plan.get("run_id") or run_dir.name,
            run_id=args.run_id or plan.get("run_id") or run_dir.name,
            window=dict(start=lo.isoformat(), end=hi.isoformat()), timezone=plan.get("timezone") or "Asia/Shanghai",
            rule_version="small-item-v1", review_protocol="review-protocol-v1",
            random_seed=args.seed, budget_unit="visible_chars", budget_chars=args.budget_chars,
            comment_share=args.comment_share,
            input_fingerprints=dict(
                samples=digest(run_dir / "samples.jsonl"),
                requests=digest(run_dir / "requests.jsonl") if (run_dir / "requests.jsonl").exists() else None,
                history=digest(args.history) if args.history else None,
                state=digest(run_dir / "state.json") if (run_dir / "state.json").exists() else None),
            history_fingerprint=(overlap or {}).get("fingerprint"),
            counts=dict(visual_records=len(visual), supplemental_records=len(supplemental),
                        normalized_records=len(samples), dated_in_window=len(dated),
                        dedup_in_window=len(unique), screening_ready=len(ready_rows),
                        comments_in_window=len(comments_rows),
                        conflict_isolated=len(conflict_rows),
                        unmatched=len(unmatched),
                        platform_ready={p: by_platform[p] for p in score.PLATFORMS},
                        loss_reasons=dict(Counter(x["reason"] for x in unique if not x["ready"]))),
            cost=cost, frozen=True, generated_by=CODE_VERSION)
        write_json(out / "manifest.json", manifest)
        write_json(out / "cost.json", cost)
        write_json(out / "eligibility.json", manifest["counts"])

        diff = None
        if args.reference:
            diff = compare_reference(ready_rows, load_json(args.reference), args.reference_ids)
            write_json(out / "reference-diff.json", diff)
        print(json.dumps(dict(snapshot=str(out), counts=manifest["counts"], cost=cost,
                              reference_diff=(diff or {}).get("summary")), ensure_ascii=False, indent=2))
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.error(str(error))


def compare_reference(ready_rows, reference, reference_ids=None):
    """Record level diff of the eligible ID set against an independently produced card."""
    card = reference.get("funnel") if "funnel" in reference else reference
    expected = card.get("screening_ready")
    mine = {(r["platform"].casefold(), r["id"]): r for r in ready_rows}
    detail = dict(expected_ready=expected, actual_ready=len(mine),
                  expected_by_platform=card.get("platform_ready"),
                  actual_by_platform=dict(Counter(r["platform"] for r in ready_rows)),
                  identical=None)
    if reference_ids:
        theirs = set()
        for line in Path(reference_ids).read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                platform, _, ident = line.partition("|")
                theirs.add((platform.strip().casefold(), ident.strip()))
        only_mine = sorted("%s|%s" % k for k in set(mine) - theirs)
        only_theirs = sorted("%s|%s" % k for k in theirs - set(mine))
        detail.update(identical=not only_mine and not only_theirs,
                      only_in_new_adapter=only_mine[:200],
                      only_in_reference=only_theirs[:200],
                      only_in_new_adapter_count=len(only_mine),
                      only_in_reference_count=len(only_theirs),
                      intersection=len(theirs & set(mine)))
    return dict(summary=detail, note="record level diff against the reference review logic")


if __name__ == "__main__":
    main()
