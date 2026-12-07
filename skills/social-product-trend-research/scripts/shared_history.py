#!/usr/bin/env python3
"""Export or prepare a revision of the private shared direction index."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import sys

from archive_history import DIRECTION_FIELDS, archive_root, field, history, read_json, rows, signature


SCHEMA_VERSION = 1
FIRST = "first_report_as_of"
LAST = "last_report_as_of"


def timestamp(value):
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    date = datetime.fromisoformat(value)
    if date.utcoffset() is None:
        raise ValueError("as_of must include a timezone")
    return date.astimezone(timezone.utc).isoformat(timespec="microseconds")


def direction_fields(row):
    aliases = row.get("aliases", [])
    if not isinstance(aliases, list) or any(not isinstance(alias, str) for alias in aliases):
        raise ValueError("aliases must be a list of strings")
    return {
        "id": field(row, "id"),
        **{key: field(row, key) for key in DIRECTION_FIELDS},
        "aliases": list(dict.fromkeys(alias.strip() for alias in aliases if alias.strip())),
    }


def shared_index(directions, applied_runs):
    return {
        "schema_version": SCHEMA_VERSION,
        "directions": sorted(directions, key=lambda row: row["id"]),
        "applied_runs": dict(sorted(applied_runs.items())),
    }


def validate(data):
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("unsupported shared direction index version")
    applied = data.get("applied_runs")
    if not isinstance(applied, dict) or any(
        not isinstance(digest, str) or len(digest) != 64
        or any(char not in "0123456789abcdef" for char in digest)
        for digest in applied.values()
    ):
        raise ValueError("applied_runs must map run IDs to SHA-256 hashes")
    directions = {}
    signatures = {}
    for row in rows(data.get("directions"), "shared directions"):
        entry = direction_fields(row)
        if set(row) != set(entry) | {FIRST, LAST}:
            raise ValueError("unexpected or missing fields in the shared direction index")
        direction_id, key = entry["id"], signature(entry)
        if direction_id in directions or key in signatures:
            raise ValueError(f"duplicate entry in shared index: {direction_id}")
        first, last = timestamp(field(row, FIRST)), timestamp(field(row, LAST))
        if first > last:
            raise ValueError(f"first report date is after the latest report: {direction_id}")
        directions[direction_id] = dict(entry, **{FIRST: first, LAST: last})
        signatures[key] = direction_id
    return directions, signatures, applied


def export_local(index):
    local = history(index)
    cutoffs = {run["id"]: timestamp(run["as_of"]) for run in local["runs"]}
    directions = [
        dict(direction_fields(row), **{
            FIRST: cutoffs[row["first_run"]],
            LAST: cutoffs[row["last_run"]],
        })
        for row in local["directions"]
    ]
    data = shared_index(directions, {})
    validate(data)
    return data


def prepare(shared, manifest):
    directions, signatures, applied = validate(shared)
    proposed = rows(manifest.get("directions"), "manifest directions")
    if not proposed:
        return "unchanged", None
    run_id = field(manifest, "run_id")
    as_of = timestamp(field(manifest, "as_of"))
    proposed = [
        dict(direction_fields(row), kind=field(row, "kind"),
             **({"reason": field(row, "reason")} if row.get("kind") == "update" else {}))
        for row in proposed
    ]
    if len({row["id"] for row in proposed}) != len(proposed):
        raise ValueError("a run can only list each direction ID once")
    payload = json.dumps((as_of, sorted(proposed, key=lambda row: row["id"])),
                         ensure_ascii=False, sort_keys=True)
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    if run_id in applied:
        if applied[run_id] != digest:
            raise ValueError(f"run already synchronized with different directions: {run_id}")
        return "already_applied", None

    for row in proposed:
        entry = direction_fields(row)
        direction_id, key = entry["id"], signature(entry)
        collision = signatures.get(key)
        previous = directions.get(direction_id)
        if collision and collision != direction_id:
            raise ValueError(f"{direction_id} duplicates shared direction {collision}; reuse its ID")
        if row["kind"] == "new":
            if previous:
                raise ValueError(f"{direction_id} is already delivered in the shared index")
            previous = {FIRST: as_of, LAST: as_of, "aliases": []}
        elif row["kind"] == "update":
            if not previous:
                raise ValueError(f"unknown shared direction for update: {direction_id}")
            if key != signature(previous):
                raise ValueError(f"retain the existing direction definition when updating {direction_id}")
        else:
            raise ValueError("direction kind must be new or update")
        entry["aliases"] = list(dict.fromkeys(previous["aliases"] + entry["aliases"]))
        directions[direction_id] = dict(entry, **{
            FIRST: previous[FIRST],
            LAST: max(previous[LAST], as_of),
        })
        signatures[key] = direction_id

    return "changed", shared_index(directions.values(), {**applied, run_id: digest})


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("export", help="export just the local delivered directions")
    export.add_argument("output", type=Path)
    check = commands.add_parser("check", help="validate a downloaded shared index")
    check.add_argument("index", type=Path)
    merge = commands.add_parser("prepare", help="prepare a write against the downloaded version")
    merge.add_argument("index", type=Path)
    merge.add_argument("manifest", type=Path)
    merge.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "export":
            data = export_local(archive_root() / "index.sqlite3")
            write_json(args.output, data)
            result = {"status": "exported", "directions": len(data["directions"])}
        elif args.command == "check":
            directions, _, applied = validate(read_json(args.index))
            result = {"status": "valid", "directions": len(directions), "applied_runs": len(applied)}
        else:
            status, data = prepare(read_json(args.index), read_json(args.manifest))
            if data is not None:
                write_json(args.output, data)
            result = {"status": status}
    except (OSError, sqlite3.Error, KeyError, TypeError, ValueError, AttributeError) as error:
        parser.exit(1, f"shared history error: {error}\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
