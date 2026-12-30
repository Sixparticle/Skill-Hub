"""Build or resume versioned reading batches. No automated semantic judgements."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import random
import re

from material_trace import material_key, present, root
from reading_plan import (DISCOVERY_WEIGHTS, merge_streams_reach,
                          read_jsonl, screener_score, write_jsonl)


PATTERNS = {
    "action": r"\b(?:tried|built|made|modified|replaced|repaired|switched|diy|every time|gave up)\b|试过|自制|改装|每次|放弃",
    "payment": r"\b(?:bought|paid|ordered|purchased|spent|refund\w*|returned|brands?)\b|买过|买了|花了|退货",
    "failure": r"\b(?:fail\w*|broke\w*|stopped|won['’]t|didn['’]t|still|keeps?|popped|leak\w*|stuck|useless)\b|失效|还是|坏了|卡住",
}
RULES = {k: re.compile(v, re.I) for k, v in PATTERNS.items()}
ANSWERS = ("who", "task", "obstacle", "attempt", "result", "residual", "follow_up")
NO_CANDIDATE_REASONS = ("no_task", "promo_only", "already_solved", "out_of_scope", "missing_context")
FULL_READ_LAYERS = ("body", "comment")
PREVIEW_LAYERS = ("title", "excerpt")


def plan_fingerprint(input_path, seed, discovery, keep_order, batch_size):
    """Freeze the reading plan: same input, seed, mode and batch size rebuild nothing."""
    digest = hashlib.sha256(Path(input_path).read_bytes()).hexdigest()
    blob = json.dumps(dict(input=digest, seed=seed, discovery=discovery,
                           keep_order=keep_order, batch_size=batch_size), sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()


def content(row):
    title = row.get("title") or ""
    body = next((row[k] for k in ("full", "body", "description") if present(row.get(k))), "")
    if row.get("kind") == "comment":
        return "comment", (row.get("text") or body).strip()
    if body:
        return "body", (title + "\n" + body).strip()
    text = (row.get("text") or title).strip()
    return ("title" if text == title.strip() else "excerpt"), text


def version(row):
    layer, text = content(row)
    return hashlib.sha256((layer + "\n" + text).encode()).hexdigest()


def profile(rows):
    groups = defaultdict(Counter)
    for r in rows:
        key = (r.get("platform"), r.get("endpoint") or "unknown", r.get("kind"))
        c = groups[key]
        c["total"] += 1
        for k in ("title", "author", "url", "published_at", "id"):
            c[k] += int(present(r.get(k)))
        c["body"] += int(content(r)[0] == "body")
        c["text"] += int(present(content(r)[1]))
        c["root"] += int(bool(root(r)[0]))
        c["media"] += int(bool(r.get("media_url") or r.get("frames_available")))
    return [dict(platform=p, endpoint=e, kind=k, counts=c, body_rate=c["body"]/c["total"],
                 check_detail=k != "comment" and not c["body"]) for (p, e, k), c in groups.items()]


def rank(rows, seed, discovery, stats_out=None):
    pool = {}
    by_platform = defaultdict(list)
    for i, r in enumerate(rows):
        key = material_key(r)
        layer, text = content(r)
        if not present(text):
            continue
        if key in pool:
            if pool[key]["version"] != version(r) or pool[key]["author"] != r.get("author"):
                raise ValueError(f"conflicting versions for {key}, freeze one before reading")
            continue
        score, explicit = screener_score({"body": text})
        hits = [k for k, rx in RULES.items() if rx.search(text)]
        if "failure" in hits and "payment" in hits:
            hits.append("paid_failure")
        entry = dict(platform=key[0], id=key[1], layer=layer, text=text, version=version(r),
                     author=r.get("author"), url=r.get("url"), published_at=r.get("published_at"),
                     thread_id=root(r)[0], score=score, signals=explicit + hits, order=i, ranks={})
        pool[key] = entry
        by_platform[key[0]].append(entry)
    ordered = sorted(pool.values(), key=lambda x: -x["score"])
    streams = {"explicit": ordered}
    for name in ("action", "paid_failure"):
        streams[name] = sorted((r for r in ordered if name in r["signals"]),
                               key=lambda x: -len(x["signals"]))
    rng = random.Random(seed)
    groups = []
    for group in by_platform.values():
        group.sort(key=lambda x: -x["score"])
        low = group[len(group)//2:]
        rng.shuffle(low)
        groups.append(low)
    streams["explore"] = [g[i] for i in range(max(map(len, groups), default=0)) for g in groups if i < len(g)]
    for name, stream in streams.items():
        for i, row in enumerate(stream, 1):
            row["ranks"][name] = i
    if not discovery:
        return ordered
    return merge_streams_reach(streams, DISCOVERY_WEIGHTS,
                               sum(len(x["text"]) for x in ordered), stats_out)


def validate_reads(rows, receipts):
    materials = {material_key(r): r for r in rows}
    done, stale = {}, []
    for receipt in receipts:
        key = material_key(receipt)
        if key not in materials:
            raise ValueError(f"read outside pool: {key}")
        row = materials[key]
        if receipt.get("version") != version(row) or receipt.get("layer") != content(row)[0]:
            stale.append(key)
            continue
        if key in done or not present(receipt.get("reviewer")):
            raise ValueError(f"duplicate read or missing reviewer: {key}")
        decisions = receipt.get("decisions")
        if not isinstance(decisions, list) or not decisions:
            raise ValueError(f"missing decisions: {key}")
        for d in decisions:
            if (not all(k in d and (d[k] is None or isinstance(d[k], str)) for k in ANSWERS)
                    or not present(d["follow_up"]) or type(d.get("candidate")) is not bool
                    or not present(d.get("quote")) or d["quote"] not in content(row)[1]):
                raise ValueError(f"incomplete semantic response or invalid quote: {key}")
            if d.get("reason") is not None and d["reason"] not in NO_CANDIDATE_REASONS:
                raise ValueError(f"unknown no-candidate reason: {d['reason']}")
        done[key] = dict(receipt, chars=len(content(row)[1]))
    return done, stale


def reject_reasons(done):
    """Count no-candidate reasons and flag batch-wide default vetoes for re-check."""
    counts = Counter()
    for receipt in done.values():
        for d in receipt.get("decisions") or []:
            if d.get("candidate") is False and d.get("reason"):
                counts[d["reason"]] += 1
    review = []
    total = sum(counts.values())
    for reason, count in counts.items():
        if total >= 5 and count / total >= 0.9:
            review.append(dict(reason=reason, count=count, share=round(count / total, 3)))
    return dict(counts=dict(counts), default_veto_review=review)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="one frozen JSONL pool")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--reads", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--keep-order", action="store_true", help="preserve an existing queue")
    mode.add_argument("--discovery", action="store_true", help="experimental interleaving")
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument("--batch-size", type=int, default=20)
    parser.add_argument("--replan", action="store_true",
                        help="explicitly rebuild the plan in an existing output directory")
    args = parser.parse_args()
    if args.batch_size < 1:
        parser.error("positive batch size required")
    rows = read_jsonl(args.input)
    done, stale = validate_reads(rows, read_jsonl(args.reads) if args.reads else [])
    out = args.output_dir
    out.mkdir(parents=True, exist_ok=True)
    fingerprint = plan_fingerprint(args.input, args.seed, args.discovery, args.keep_order,
                                   args.batch_size)
    previous = None
    if (out / "reading.json").exists() and not args.replan:
        previous = json.loads((out / "reading.json").read_text(encoding="utf-8"))
        if previous.get("plan_fingerprint") != fingerprint:
            parser.error("reading plan mismatch: resume in a fresh output directory or pass --replan")
    reach = None
    if previous and (out / "ranked.jsonl").exists():
        # Resume: reuse the frozen queue. Never re-rank a submitted plan.
        queue = read_jsonl(out / "ranked.jsonl")
        versions = {material_key(r): version(r) for r in rows if present(content(r)[1])}
        for row in queue:
            if versions.get(material_key(row)) != row.get("version"):
                parser.error("queued material no longer matches the frozen input; pass --replan")
        reach = previous.get("reach")
    else:
        reach = {} if args.discovery else None
        queue = rank(rows, args.seed, args.discovery, stats_out=reach)
        if args.keep_order:
            queue.sort(key=lambda r: r["order"])
        previous = None
    plan_keys = {f"{r['platform']}:{r['id']}" for r in queue}
    batch_of = (previous or {}).get("batch_of")
    if not batch_of:
        batch_of = {f"{r['platform']}:{r['id']}": i // args.batch_size + 1
                    for i, r in enumerate(queue)}
    for key, receipt in done.items():
        kid = f"{key[0]}:{key[1]}"
        if kid not in plan_keys:
            raise ValueError(f"read outside plan: {kid}")
        declared = receipt.get("batch")
        if declared is not None and str(declared) != str(batch_of.get(kid)):
            raise ValueError(f"receipt batch mismatch: {kid}")
    todo = [r for r in queue if f"{r['platform']}:{r['id']}" not in done]
    by_batch = defaultdict(list)
    for row in todo:
        by_batch[batch_of[f"{row['platform']}:{row['id']}"]].append(row)
    files = []
    for number in sorted(by_batch):
        files.append(f"read-{number:04d}.jsonl")
        write_jsonl(out / files[-1], [{k: r[k] for k in ("platform", "id", "version", "layer", "text")}
                                      for r in by_batch[number]])
    write_jsonl(out / "ranked.jsonl", queue)
    write_jsonl(out / "verified-reads.jsonl", done.values())
    summary = dict(schema="reading-v1", seed=args.seed, discovery=args.discovery, keep_order=args.keep_order,
                   missing_text=sum(not present(content(r)[1]) for r in rows),
                   input_rows=len(rows), unique_readable=len(queue), verified=len(done), stale=stale,
                   unread=len(todo), batches=files, profile=profile(rows),
                   verified_layers=Counter(r["layer"] for r in done.values()),
                   unread_layers=Counter(r["layer"] for r in todo),
                   plan_fingerprint=fingerprint, resumed=bool(previous), replanned=args.replan,
                   batch_of=batch_of,
                   report=dict(planned=len(queue),
                               preview=sum(1 for r in done.values() if r["layer"] in PREVIEW_LAYERS),
                               full_read=sum(1 for r in done.values() if r["layer"] in FULL_READ_LAYERS),
                               semantic_passed=len(done), unread=len(todo)),
                   no_candidate_reasons=reject_reasons(done))
    if reach is not None:
        summary["reach"] = reach
    (out / "reading.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf8")
    print(json.dumps({k: summary[k] for k in ("unique_readable", "verified", "unread")}))


if __name__ == "__main__":
    main()
