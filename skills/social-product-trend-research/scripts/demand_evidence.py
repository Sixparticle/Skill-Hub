"""Merge nominations before review and check visual citations against a frozen version."""
from copy import deepcopy
from math import isfinite
import unicodedata
import json
from pathlib import Path

PROTOCOL = "value-v1"
TEXT = {"text", "comment", "caption", "speech", "subtitle"}


def norm(value):
    return " ".join(unicodedata.normalize("NFKC", str(value or "")).casefold().split())


def semantic_key(problem):
    parts = tuple(norm(problem.get(k)) for k in ("scenario", "task", "obstacle"))
    # Never collapse unrelated incomplete rows or distinct critical constraints.
    return parts + (norm(problem.get("constraint_key")),) if all(parts) else (problem["problem_id"],)


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def visual_match(item, row):
    """Check provenance, not the truth of an observer's interpretation."""
    if (row.get("kind") != "video" or not row.get("url") or not row.get("author")
            or not row.get("published_at") or not row.get("id")):
        return False
    if not nonempty(item.get("video_version")) or item["video_version"] != row.get("video_version"):
        return False
    start, end, duration = item.get("start_s"), item.get("end_s"), row.get("duration_s")
    if not all(type(v) in (int, float) and isfinite(v) for v in (start, end, duration)):
        return False
    return (0 <= start < end <= duration and not item.get("quote")
            and item.get("reviewed") is True and row.get("frames_available") is True
            and all(nonempty(item.get(k)) for k in ("action", "outcome", "continuity", "reviewer")))


def visual_lookup(snapshot):
    index = {}
    if snapshot:
        path = Path(snapshot) / "visual.jsonl"
        if path.exists():
            with path.open(encoding="utf-8-sig") as stream:
                for line in stream:
                    if line.strip():
                        row = json.loads(line)
                        key = (row["platform"], str(row["id"]), row["video_version"])
                        index[key] = row
    return index


def find_visual(item, index):
    key = (item.get("platform"), str(item.get("id")), item.get("video_version"))
    row = index.get(key, {})
    return row if visual_match(item, row) else None


def union_values(dest, src, conflicts, path=""):
    """Retain both sides of a conflict. Never pool votes from different nominations."""
    for k, value in src.items():
        field = path + k
        old = dest.get(k)
        if old == value or value in (None, "", []):
            continue
        if old in (None, "", []):
            dest[k] = deepcopy(value)
        elif isinstance(old, list) and isinstance(value, list) and k != "votes":
            for item in value:
                if item not in old:
                    old.append(deepcopy(item))
        elif isinstance(old, dict) and isinstance(value, dict) and k != "adjudicator":
            union_values(old, value, conflicts, field + ".")
        elif field in ("first_seen", "last_seen"):
            dest[k] = (min if k == "first_seen" else max)(old, value)
        elif field == "comment_only":
            dest[k] = old and value
        elif field in ("scenario", "task", "obstacle", "constraint_key") and norm(old) == norm(value):
            continue
        else:
            issue = dict(field=field, left=deepcopy(old), right=deepcopy(value))
            if issue not in conflicts:
                conflicts.append(issue)


def merge_problems(rows):
    groups, identity = {}, {}
    for row in rows:
        pid = row.get("problem_id")
        if not nonempty(pid):
            raise ValueError("problem_id required")
        key = semantic_key(row)
        if identity.setdefault(pid, key) != key:
            raise ValueError(f"{pid}: conflicting definitions, split or reconcile first")
        p = groups.setdefault(key, dict(problem_id=pid, merged_ids=[], evidence=[], forms=[],
                                        merge_conflicts=[]))
        conflicts = p["merge_conflicts"]
        for ident in [pid, *(row.get("merged_ids") or [])]:
            if identity.setdefault(ident, key) != key:
                raise ValueError(f"{ident}: alias maps to multiple problems")
            if ident not in p["merged_ids"]:
                p["merged_ids"].append(ident)
        union_values(p, {k: v for k, v in row.items() if k not in
                         ("problem_id", "merged_ids", "evidence", "forms", "merge_conflicts")}, conflicts)
        for issue in row.get("merge_conflicts") or []:
            if issue not in conflicts:
                conflicts.append(issue)
        for field, ident in (("evidence", "evidence_id"), ("forms", "id")):
            items = p[field]
            for item in row.get(field) or []:
                if item in items:
                    continue
                uid = item.get(ident)
                existing = next((x for x in items if uid and x.get(ident) == uid), None)
                if existing is None:
                    items.append(deepcopy(item))
                else:
                    union_values(existing, item, conflicts, f"{field}.{uid}.")
    return list(groups.values())
