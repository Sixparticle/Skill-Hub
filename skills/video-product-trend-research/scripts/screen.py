"""Offline video triage. No network or product-development recommendations."""
import argparse
import json
import math
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

METRICS = ("views", "likes", "comments", "saves", "shares")
LIMITS = {"tiktok": (100000, 5000, 100, 1000, 500),
          "shorts": (100000, 3000, 50), "long": (30000, 1000, 50)}
RATES = dict(zip(METRICS[1:], (.03, .001, .005, .003)))


def stamp(value):
    if not isinstance(value, str):
        raise ValueError("missing time")
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.utcoffset() is None:
        raise ValueError("timezone required")
    return result


def normalize(v, end, days):
    if not isinstance(v, dict) or v.get("pool") not in ("broad", "control"):
        raise ValueError("outside_pool")
    if any(not isinstance(v.get(k), str) or not v[k].strip()
           for k in ("kind", "id", "author", "published", "captured", "url", "text", "source")):
        raise ValueError("missing_identity_or_content")
    if v["kind"] not in LIMITS or not isinstance(v.get("cohort", ""), str):
        raise ValueError("unknown_group")
    url = urlsplit(v["url"])
    if url.scheme not in ("http", "https") or not url.hostname:
        raise ValueError("url")
    published, captured = stamp(v["published"]), stamp(v["captured"])
    age = (end - published).total_seconds() / 86400
    if not 0 <= age < days or not published <= captured <= end:
        raise ValueError("time_window")
    vals = {k: v.get(k) for k in METRICS if v.get(k) is not None}
    if ("views" not in vals or len(vals) < 2
            or any(type(n) is not int or n < 0 for n in vals.values())):
        raise ValueError("metrics")
    bucket = next(b for b in (4, 8, 15, 31, 91, 181, math.inf) if age < b)
    group = (v["kind"], str(bucket), v.get("cohort", ""))
    platform = "tiktok" if v["kind"] == "tiktok" else "youtube"
    rates = {k + "_rate": n / vals["views"] for k, n in vals.items()
             if k != "views" and vals["views"] >= 10000}
    return (platform, v["id"].strip()), (captured, group, v, rates)


def screen(lines, end, days):
    rows, rejected, controls = {}, Counter(), defaultdict(list)
    total = 0
    for total, line in enumerate(lines, 1):
        try:
            key, row = normalize(json.loads(line), end, days)
        except (ValueError, TypeError, OverflowError) as exc:
            reason = str(exc) if str(exc).isidentifier() else "invalid_json_or_time"
            rejected[reason] += 1
            continue
        if key in rows:
            rejected["duplicate"] += 1
            if row[0] <= rows[key][0]:
                continue
            # A refreshed detail must not change the sampling frame.
            prior = rows[key]
            if row[2]["kind"] != prior[2]["kind"]:
                rejected["duplicate"] -= 1
                rejected["kind_conflict"] += 1
                continue
            for k in ("pool", "source", "cohort"):
                row[2][k] = prior[2].get(k, "")
            row = row[0], prior[1], row[2], row[3]
        rows[key] = row
    for _, group, v, rates in rows.values():
        if v["pool"] == "control":
            for k, x in {"views": v["views"], **rates}.items():
                controls[group, k].append(x)
    for sample in controls.values():
        sample.sort()
    result = []
    for _, group, v, rates in rows.values():
        kind, views = v["kind"], v["views"]
        signals = ["absolute:" + k for k, n in zip(METRICS, LIMITS[kind])
                   if (v.get(k) or 0) >= n]
        if kind == "tiktok":
            signals += ["rate:" + k for k, n in RATES.items() if rates.get(k + "_rate", 0) >= n]
        base = v.get("baseline")
        if (type(base) in (int, float) and math.isfinite(base) and base > 0
                and views >= 10000 and views >= 10 * base):
            signals.append("baseline:10x")
        comparisons = {}
        for k, x in {"views": views, **rates}.items():
            if k == "likes_rate":
                continue
            sample = controls.get((group, k), [])
            n = len(sample)
            comparisons[k] = {"n": n}
            for pct, minimum in ((95, 40), (99, 100)):
                if n >= minimum:
                    threshold = sample[math.ceil(n * pct / 100) - 1]
                    comparisons[k]["p" + str(pct)] = threshold
                    if x > 0 and x >= threshold and threshold > 0:
                        signals.append(f"p{pct}:{k}")
        result.append({"video": v, "rates": rates, "age_days_below": group[1],
                       "controls": comparisons, "signals": signals})
    return {"rows": total, "excluded": dict(+rejected), "valid": len(rows),
            "by_kind": dict(Counter(item["video"]["kind"] for item in result)),
            "nominated": sum(bool(item["signals"]) for item in result), "items": result}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--cutoff", required=True, type=stamp)
    cli.add_argument("--days", type=int, default=90)
    args = cli.parse_args()
    if args.days < 1 or args.input.resolve() == args.output.resolve():
        cli.error("Use positive days and a separate output path")
    with args.input.open(encoding="utf-8-sig") as src:
        data = screen(src, args.cutoff, args.days)
    args.output.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in data.items() if k != "items"}))


if __name__ == "__main__":
    main()
