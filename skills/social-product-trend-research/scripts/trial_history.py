"""Build a fixed, strictly earlier reference set for two offline or live arms."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from urllib.parse import urlsplit, urlunsplit
from contextlib import closing


def timestamp(raw):
    if raw is None or raw == "":
        return None
    try:
        if isinstance(raw, (float, int)) and not isinstance(raw, bool):
            value = raw / 1000 if raw > 1e12 else raw
            return datetime.fromtimestamp(value, tz=timezone.utc)
        value = datetime.fromisoformat(str(raw).strip().replace("Z", "+00:00"))
        if value.utcoffset() is not None:
            return value
    except (ValueError, OverflowError, OSError):
        pass
    return None


def canonical(url):
    """Preserve query identifiers (e.g. watch?v=...), drop only explicit tracking."""
    try:
        u = urlsplit(str(url or "").strip())
    except ValueError:
        return ""
    if u.scheme.lower() not in ("http", "https") or not u.hostname:
        return ""
    query = "&".join(p for p in u.query.split("&") if not p.lower().startswith(("utm_", "fbclid=", "gclid=")))
    return urlunsplit(("https", u.netloc.casefold(), u.path.rstrip("/"), query, ""))


def tokens(row):
    platform = row["platform"].strip().casefold()
    if row.get("id"):
        yield platform + "/id/" + str(row["id"]).strip()
    url = canonical(row.get("url"))
    if url:
        yield platform + "/url/" + url
    if row.get("material_id"):
        yield "material/" + str(row["material_id"]).strip()


def digest(x):
    return sha256(x.encode("utf-8")).hexdigest()


def hashes(rows):
    return {digest(k) for row in rows for version in [row] + row.get("also_seen", [])
            for k in tokens(version)}


def checksum(data):
    return digest(json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")))


def build(index, before=None, current=None, exclude=(), previous=None, problems=None, zone=None):
    with closing(sqlite3.connect(Path(index).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        dates = {r: timestamp(t) for r, t in db.execute("SELECT id, as_of FROM runs")}
        if not before:
            before = dates.get(current)
            if not before:
                raise ValueError("unknown run ID: supply an explicit frozen history or register the run")
        if zone is not None:
            before = before.astimezone(zone)
        if exclude and not set(exclude) <= dates.keys():
            raise ValueError("unregistered exclusion")
        runs = {r for r, t in dates.items() if t and t < before and r != current and r not in exclude}
        if previous and previous not in runs:
            raise ValueError("previous comparable run must be in the earlier history")
        same_day = {r for r in runs if dates[r].astimezone(before.tzinfo).date() == before.date()}
        columns = {r[1] for r in db.execute("PRAGMA table_info(samples)")}
        fields = ["run_id", "platform", "item_id", "url" if "url" in columns else "NULL",
                  "material_id" if "material_id" in columns else "NULL"]
        groups = {"prior": set(), "prior_day": set(), "previous": set()}
        sql = "SELECT " + ",".join(fields) + " FROM samples"
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sample_materials'").fetchone():
            sql = ("SELECT s.run_id,s.platform,s.item_id,s.url,m.material_id FROM samples s "
                   "LEFT JOIN sample_materials m USING(run_id,platform,item_id)")
        for r, p, i, u, m in db.execute(sql):
            if r not in runs:
                continue
            keys = hashes([{"id": i, "platform": p, "url": u, "material_id": m}])
            groups["prior"].update(keys)
            if r not in same_day:
                groups["prior_day"].update(keys)
            if r == previous:
                groups["previous"].update(keys)
    if problems is not None and (not isinstance(problems, list) or
                                 not all(isinstance(x, str) and x.strip() for x in problems)):
        raise ValueError("reviewed historical problem IDs must be a JSON array of strings")
    data = dict(before=before.isoformat(), run_ids=sorted(runs), previous_run=previous,
                problem_ids=sorted({s.strip() for s in problems}) if problems is not None else None,
                material_ids_indexed="material_id" in columns or "sample_materials" in sql,
                **{name: sorted(vals) for name, vals in groups.items()})
    return dict(data, fingerprint=checksum(data))


def verify(data, cutoff, run_id):
    body = {k: v for k, v in data.items() if k != "fingerprint"}
    if checksum(body) != data.get("fingerprint"):
        raise ValueError("history snapshot checksum mismatch")
    if not timestamp(data.get("before")) or timestamp(data["before"]) > cutoff or run_id in data["run_ids"]:
        raise ValueError("history includes current or future data")


def summarize(items, snapshot):
    if snapshot is None:
        return None
    keys = [hashes([x]) for x in items]
    def group(name):
        seen = set(snapshot[name])
        hits = [x["platform"].casefold() for x, ids in zip(items, keys) if not ids.isdisjoint(seen)]
        n = len(items)
        from collections import Counter
        return dict(ready=n, overlap=len(hits), first_seen=n-len(hits),
                    overlap_rate=round(100*len(hits)/n, 1) if n else None,
                    first_seen_rate=round(100*(n-len(hits))/n, 1) if n else None,
                    overlap_by_platform=dict(Counter(hits)))
    return dict(group("prior"), scope="indexed records strictly before " + snapshot["before"],
                fingerprint=snapshot["fingerprint"], history_runs=len(snapshot["run_ids"]),
                previous_run=snapshot["previous_run"],
                previous=group("previous") if snapshot["previous_run"] else None,
                prior_day=group("prior_day"), material_ids_indexed=snapshot["material_ids_indexed"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", type=Path, required=True)
    parser.add_argument("--before", required=True)
    parser.add_argument("--previous-run")
    parser.add_argument("--exclude-run", action="append", default=[])
    parser.add_argument("--problem-ids", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    a = parser.parse_args()
    try:
        before = timestamp(a.before)
        if not before:
            raise ValueError("--before needs date, time and zone")
        labels = json.loads(a.problem_ids.read_text(encoding="utf-8-sig")) if a.problem_ids else None
        data = build(a.index, before, exclude=a.exclude_run, previous=a.previous_run, problems=labels)
        with a.output.open("x", encoding="utf-8") as out:
            json.dump(data, out, ensure_ascii=False)
        print(data["fingerprint"])
    except (OSError, sqlite3.Error, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
