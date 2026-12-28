#!/usr/bin/env python3
"""Read and update the local archive index for social product trend research."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import unicodedata
from uuid import uuid4


SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY, as_of TEXT NOT NULL, directory TEXT NOT NULL,
    report TEXT, digest TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS samples (
    platform TEXT NOT NULL, item_id TEXT NOT NULL, url TEXT, file TEXT,
    run_id TEXT NOT NULL REFERENCES runs(id),
    PRIMARY KEY (platform, item_id, run_id)
);
CREATE INDEX IF NOT EXISTS samples_url ON samples(platform, url);
CREATE TABLE IF NOT EXISTS sample_materials (
    run_id TEXT NOT NULL REFERENCES runs(id), platform TEXT NOT NULL, item_id TEXT NOT NULL,
    material_id TEXT NOT NULL, PRIMARY KEY(run_id,platform,item_id)
);
CREATE TABLE IF NOT EXISTS directions (
    id TEXT PRIMARY KEY, signature TEXT NOT NULL UNIQUE, details TEXT NOT NULL,
    first_run TEXT NOT NULL REFERENCES runs(id),
    last_run TEXT NOT NULL REFERENCES runs(id)
);
CREATE TABLE IF NOT EXISTS run_variants (
    run_id TEXT PRIMARY KEY REFERENCES runs(id),
    variant TEXT, experiment TEXT
);
CREATE TABLE IF NOT EXISTS problem_links (
    run_id TEXT NOT NULL REFERENCES runs(id),
    problem_id TEXT NOT NULL, platform TEXT NOT NULL, item_id TEXT NOT NULL,
    role TEXT, relation TEXT,
    PRIMARY KEY (run_id, problem_id, platform, item_id)
);
CREATE INDEX IF NOT EXISTS problem_links_problem ON problem_links(problem_id);
CREATE TABLE IF NOT EXISTS problem_relations (
    run_id TEXT NOT NULL REFERENCES runs(id),
    kind TEXT NOT NULL, source_problem TEXT NOT NULL, target_problem TEXT NOT NULL,
    reason TEXT,
    PRIMARY KEY (run_id, kind, source_problem, target_problem)
);
CREATE TABLE IF NOT EXISTS forms (
    run_id TEXT NOT NULL REFERENCES runs(id),
    form_id TEXT NOT NULL, problem_id TEXT NOT NULL, details TEXT NOT NULL,
    PRIMARY KEY (run_id, form_id)
);
"""

DIRECTION_FIELDS = ("scenario", "task", "obstacle", "form")
LINK_ROLES = {"firsthand", "purchase_concern", "workaround", "counterevidence", "other", "none"}
RELATION_KINDS = {"merge", "split"}


def archive_root():
    custom = os.environ.get("SOCIAL_PRODUCT_TREND_ARCHIVE")
    root = Path(custom).expanduser() if custom else Path.home() / ".social-product-trend-research"
    if not root.is_absolute():
        raise ValueError("SOCIAL_PRODUCT_TREND_ARCHIVE must be an absolute path")
    return root.resolve()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def field(record, key):
    value = record.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} must be a nonempty string")
    return value.strip()


def rows(value, label):
    if not isinstance(value, list) or any(not isinstance(row, dict) for row in value):
        raise ValueError(f"{label} must be a list of objects")
    return value


def sample_key(sample):
    platform = field(sample, "platform").casefold()
    item_id = sample.get("id") or ""
    url = sample.get("url") or ""
    if not isinstance(item_id, str) or not isinstance(url, str) or not (item_id.strip() or url.strip()):
        raise ValueError("each sample requires an ID or a canonical URL, as strings")
    return platform, item_id.strip(), url.strip()


def signature(direction):
    parts = []
    for key in DIRECTION_FIELDS:
        value = unicodedata.normalize("NFKC", field(direction, key)).casefold()
        parts.append("".join(char for char in value if char.isalnum()))
    if not all(parts):
        raise ValueError("direction fields must contain letters or numbers")
    return json.dumps(parts, ensure_ascii=False)


def optional_text(record, key):
    value = record.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} must be a nonempty string when provided")
    return value.strip()


def link_key(link):
    platform = field(link, "platform").casefold()
    item_id = link.get("id") or link.get("sample_id") or ""
    url = link.get("url") or ""
    if not isinstance(item_id, str) or not isinstance(url, str) or not (item_id.strip() or url.strip()):
        raise ValueError("each problem link requires an id or url sample key")
    return platform, item_id.strip(), url.strip()


def history(index):
    with closing(sqlite3.connect(index.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "run_variants" in tables:
            runs = [dict(row) for row in db.execute(
                "SELECT r.id, r.as_of, r.directory, r.report, v.variant, v.experiment "
                "FROM runs r LEFT JOIN run_variants v ON v.run_id = r.id "
                "ORDER BY r.as_of DESC, r.id"
            )]
        else:
            runs = [dict(row) for row in db.execute(
                "SELECT id, as_of, directory, report FROM runs ORDER BY as_of DESC, id"
            )]
        directions = [
            dict(json.loads(row["details"]), first_run=row["first_run"], last_run=row["last_run"])
            for row in db.execute(
                "SELECT details, first_run, last_run FROM directions ORDER BY id"
            )
        ]
        extra = {}
        for label, table in (("problem_links", "problem_links"), ("problem_relations", "problem_relations"),
                             ("forms", "forms")):
            if table in tables:
                extra[label] = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    return {"runs": runs, "directions": directions, **extra}


def lookup(index, samples):
    keys = [sample_key(sample) for sample in rows(samples, "lookup input")]
    if not index.is_file():
        return [[] for _ in keys]
    with closing(sqlite3.connect(index.as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        matches = []
        for platform, item_id, url in keys:
            found = db.execute("""
                SELECT samples.run_id, runs.as_of, runs.directory, samples.file
                FROM samples JOIN runs ON runs.id = samples.run_id
                WHERE platform = ? AND item_id = ?
                UNION
                SELECT samples.run_id, runs.as_of, runs.directory, samples.file
                FROM samples JOIN runs ON runs.id = samples.run_id
                WHERE platform = ? AND url = ?
                ORDER BY as_of DESC, run_id, file
            """, (platform, item_id or None, platform, url or None))
            matches.append([dict(row) for row in found])
    return matches


def archived_file(directory, value):
    relative = Path(value)
    if relative.anchor:
        raise ValueError(f"archive file must be relative to its run directory: {value}")
    path = (directory / relative).resolve()
    if not path.is_relative_to(directory) or not path.is_file():
        raise ValueError(f"archive file is missing or outside its run directory: {value}")
    return path.relative_to(directory).as_posix()


def record(index, manifest_path, samples_only=False):
    data = read_json(manifest_path)
    if samples_only:
        data = dict(data, directions=[])
    run_id = field(data, "run_id")
    as_of = datetime.fromisoformat(field(data, "as_of"))
    if as_of.utcoffset() is None:
        raise ValueError("as_of must include a timezone")
    timestamp = as_of.astimezone(timezone.utc).isoformat(timespec="microseconds")
    directory = Path(field(data, "directory")).expanduser()
    if not directory.is_absolute() or not directory.is_dir():
        raise ValueError("directory must be an existing absolute run directory")
    directory = directory.resolve()
    report = archived_file(directory, field(data, "report")) if data.get("report") else None
    file_names = {}
    sample_rows = []
    material_rows = {}
    for sample in rows(data.get("samples"), "samples"):
        platform, item_id, url = sample_key(sample)
        if data.get("value_protocol") == "value-v1":
            if not item_id or not url:
                raise ValueError("value-v1 samples require both original ID and URL")
            material = optional_text(sample, "material_id")
            if material and (material.split(":", 1)[0].casefold() != platform
                             or material.partition(":")[2] != item_id):
                raise ValueError("material_id does not match sample id")
        source_file = field(sample, "file")
        if source_file not in file_names:
            file_names[source_file] = archived_file(directory, source_file)
        sample_rows.append((platform, item_id or url, url or None, file_names[source_file], run_id))
        material = optional_text(sample, "material_id")
        if material:
            key = (run_id, platform, item_id or url)
            if material_rows.setdefault(key, material) != material:
                raise ValueError("conflicting material IDs for the same sample")
    directions = rows(data.get("directions"), "directions")
    if directions and not report:
        raise ValueError("delivered directions require an archived report")
    if len({field(direction, "id") for direction in directions}) != len(directions):
        raise ValueError("a run can only list each direction ID once")
    variant = optional_text(data, "variant")
    experiment = optional_text(data, "experiment")
    problem_links = rows(data.get("problem_links", []), "problem_links")
    problem_relations = rows(data.get("problem_relations", []), "problem_relations")
    forms = rows(data.get("forms", []), "forms")
    digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()

    index.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(index, timeout=30)) as db, db:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript(SCHEMA)
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute("SELECT digest FROM runs WHERE id = ?", (run_id,)).fetchone()
        if existing:
            if existing[0] != digest:
                raise ValueError(f"run already indexed with different contents: {run_id}")
            return {"run_id": run_id, "status": "already_indexed"}
        db.execute("INSERT INTO runs VALUES (?, ?, ?, ?, ?)",
                   (run_id, timestamp, str(directory), report, digest))
        db.executemany("INSERT OR IGNORE INTO samples VALUES (?, ?, ?, ?, ?)", sample_rows)
        db.executemany("INSERT INTO sample_materials VALUES (?, ?, ?, ?)",
                       ((*key, value) for key, value in material_rows.items()))
        if variant is not None or experiment is not None:
            db.execute("INSERT INTO run_variants VALUES (?, ?, ?)", (run_id, variant, experiment))
        link_count = 0
        for link in problem_links:
            problem_id = field(link, "problem_id")
            platform, item_id, url = link_key(link)
            if data.get("value_protocol") == "value-v1" and not item_id:
                raise ValueError("value-v1 links require original sample id")
            role = optional_text(link, "role")
            relation = optional_text(link, "relation")
            if role is not None and role not in LINK_ROLES:
                raise ValueError(f"problem link role must be one of {sorted(LINK_ROLES)}")
            found = db.execute(
                "SELECT DISTINCT s.item_id FROM samples s JOIN runs r ON r.id = s.run_id "
                "WHERE s.platform = ? AND (s.run_id = ? OR r.as_of < ?) AND "
                "(? IS NULL OR s.item_id = ?) AND (? IS NULL OR s.url = ? OR s.item_id = ?) LIMIT 2",
                (platform, run_id, timestamp, item_id or None, item_id, url or None, url, url),
            ).fetchall()
            if not found:
                raise ValueError(f"problem link references an unknown sample: {platform}/{item_id or url}")
            if len(found) != 1:
                raise ValueError("ambiguous URL, supply the specific sample ID")
            db.execute("INSERT INTO problem_links VALUES (?, ?, ?, ?, ?, ?)",
                       (run_id, problem_id, platform, found[0][0], role, relation))
            link_count += 1
        relation_count = 0
        for relation in problem_relations:
            kind = field(relation, "kind")
            if kind not in RELATION_KINDS:
                raise ValueError("problem relation kind must be merge or split")
            source = field(relation, "from")
            target = field(relation, "to")
            reason = optional_text(relation, "reason")
            if data.get("value_protocol") == "value-v1" and not reason:
                raise ValueError("merge or split requires a reason")
            db.execute("INSERT INTO problem_relations VALUES (?, ?, ?, ?, ?)",
                       (run_id, kind, source, target, reason))
            relation_count += 1
        for form in forms:
            form_id = field(form, "id")
            problem_id = field(form, "problem_id")
            db.execute("INSERT INTO forms VALUES (?, ?, ?, ?)",
                       (run_id, form_id, problem_id, json.dumps(form, ensure_ascii=False)))
        for direction in directions:
            record_direction(db, direction, run_id)
    return {"run_id": run_id, "status": "indexed", "directions": len(directions),
            "problem_links": link_count, "problem_relations": relation_count, "forms": len(forms)}


def record_direction(db, direction, run_id):
    direction_id = field(direction, "id")
    kind = field(direction, "kind")
    key = signature(direction)
    aliases = direction.get("aliases", [])
    if not isinstance(aliases, list) or any(not isinstance(alias, str) for alias in aliases):
        raise ValueError("aliases must be a list of strings")
    previous = db.execute("SELECT details, signature FROM directions WHERE id = ?", (direction_id,)).fetchone()
    collision = db.execute("SELECT id FROM directions WHERE signature = ?", (key,)).fetchone()
    if collision and collision[0] != direction_id:
        raise ValueError(f"{direction_id} duplicates direction {collision[0]}; reuse its ID")
    if kind == "new" and previous:
        raise ValueError(f"{direction_id} has already been delivered; review it as an update")
    if kind == "update":
        if not previous:
            raise ValueError(f"no delivered direction to update: {direction_id}")
        if key != previous[1]:
            raise ValueError(f"retain the existing direction definition when updating {direction_id}")
        field(direction, "reason")
        aliases = list(dict.fromkeys(json.loads(previous[0]).get("aliases", []) + aliases))
    elif kind != "new":
        raise ValueError("direction kind must be new or update")
    details = json.dumps(dict(direction, id=direction_id, aliases=aliases), ensure_ascii=False)
    if previous:
        db.execute("UPDATE directions SET signature = ?, details = ?, last_run = ? WHERE id = ?",
                   (key, details, run_id, direction_id))
    else:
        db.execute("INSERT INTO directions VALUES (?, ?, ?, ?, ?)",
                   (direction_id, key, details, run_id, run_id))


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("start", help="create a run directory and read history")
    commands.add_parser("history", help="read archived runs and delivered directions")
    lookup_parser = commands.add_parser("lookup", help="find samples by ID or canonical URL")
    lookup_parser.add_argument("input", type=Path)
    record_parser = commands.add_parser("record", help="index a finished run manifest")
    record_parser.add_argument("input", type=Path)
    record_parser.add_argument("--samples-only", action="store_true",
                               help="leave direction tracking to the shared history")
    args = parser.parse_args()
    try:
        root = archive_root()
        index = root / "index.sqlite3"
        if args.command in ("start", "history"):
            result = history(index) if index.is_file() else {"runs": [], "directions": []}
            result["archive_root"] = str(root)
            if args.command == "start":
                date = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
                run_id = f"{date}-{uuid4().hex[:8]}"
                folder = root / "runs" / run_id
                folder.mkdir(parents=True)
                result.update(run_id=run_id, directory=str(folder))
        elif args.command == "lookup":
            result = {"matches": lookup(index, read_json(args.input))}
        else:
            result = record(index, args.input, samples_only=args.samples_only)
    except (OSError, sqlite3.Error, ValueError, TypeError, AttributeError) as error:
        parser.exit(1, f"archive error: {error}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
