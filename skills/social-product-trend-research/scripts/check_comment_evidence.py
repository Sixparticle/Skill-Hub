#!/usr/bin/env python3
"""Check comment decisions and their references against archived samples."""

import argparse
from material_trace import root
from collections import Counter
import json
from pathlib import Path


ROLES = {"firsthand", "purchase_concern", "workaround", "counterevidence", "other", "none"}
STATUSES = {"used", "pending", "excluded"}


def records(path):
    with path.open(encoding="utf-8-sig") as source:
        for line_number, line in enumerate(source, 1):
            if not line.strip():
                continue
            location = f"{path}:{line_number}"
            try:
                row = json.loads(line)
            except ValueError as error:
                raise ValueError(f"{location}: {error}") from error
            if not isinstance(row, dict):
                raise ValueError(f"{location}: expected a JSON object")
            yield location, row


def has_text(value):
    return isinstance(value, str) and bool(value.strip())


def sample_key(row, location):
    if not isinstance(row, dict) or not all(has_text(row.get(field)) for field in ("platform", "id")):
        raise ValueError(f"{location}: expected platform and id strings")
    return row["platform"].strip().casefold(), row["id"].strip()


def check(samples_path, decisions_path):
    samples = set()
    comments = {}
    for location, row in records(samples_path):
        item = sample_key(row, location)
        samples.add(item)
        if row.get("kind") == "comment":
            if root(row)[1] == "conflict":
                raise ValueError(f"{location}: conflicting thread")
            comments[item] = row

    tiktok = {item for item in comments if item[0] == "tiktok"}
    reviewed = set()
    statuses = Counter()
    linked_problems = set()
    cross_platform_problems = set()
    for location, row in records(decisions_path):
        comment = sample_key(row, location)
        if comment not in comments:
            raise ValueError(f"{location}: comment {comment} is absent from the samples")
        if comment in reviewed:
            raise ValueError(f"{location}: duplicate record for comment {comment}")
        source = comments[comment]
        for k in ("author", "url", "parent_id"):
            if k in row and row[k] != source.get(k):
                raise ValueError(f"{location}: wrong {k}")
        if "thread_id" in row and row["thread_id"] != root(source)[0]:
            raise ValueError(f"{location}: wrong thread")
        reviewed.add(comment)

        assessments = row.get("assessments")
        if not isinstance(assessments, list) or not assessments:
            raise ValueError(f"{location}: expected at least one assessment")
        assigned_problems = set()
        for assessment in assessments:
            if not isinstance(assessment, dict):
                raise ValueError(f"{location}: expected an assessment object")
            role = assessment.get("role")
            status = assessment.get("status")
            problem = assessment.get("problem_id")
            if not has_text(role) or role not in ROLES or not has_text(status) or status not in STATUSES:
                raise ValueError(f"{location}: invalid role or status")
            if problem is not None and not has_text(problem):
                raise ValueError(f"{location}: problem_id must be a nonempty string or null")
            if status == "used" and problem is None:
                raise ValueError(f"{location}: adopted evidence must identify its problem")
            if role == "none" and status != "excluded":
                raise ValueError(f"{location}: role none is only valid for exclusions")
            if problem in assigned_problems:
                raise ValueError(f"{location}: duplicate assessment for problem {problem!r}")
            assigned_problems.add(problem)
            if not all(has_text(assessment.get(field)) for field in ("finding", "result")):
                raise ValueError(f"{location}: expected a finding and a decision result")

            refs = assessment.get("evidence_refs")
            if not isinstance(refs, list):
                raise ValueError(f"{location}: expected an evidence_refs array")
            ref_keys = {sample_key(ref, location) for ref in refs}
            if comment in ref_keys or ref_keys - samples:
                raise ValueError(f"{location}: evidence_refs contains a self-reference or an unknown sample")
            if comment in tiktok:
                statuses[status] += 1
                if problem is not None:
                    linked_problems.add(problem)
                    if status == "used" and any(ref[0] != "tiktok" for ref in ref_keys):
                        cross_platform_problems.add(problem)

    missing = tiktok - reviewed
    if missing:
        examples = ", ".join(item[1] for item in sorted(missing)[:5])
        raise ValueError(f"{len(missing)} TikTok comments have no decision (examples: {examples})")

    return {
        "tiktok_comments": len(tiktok),
        "other_platform_comments_reviewed": len(reviewed - tiktok),
        "tiktok_assessments": {status: statuses[status] for status in sorted(STATUSES)},
        "tiktok_linked_problems": sorted(linked_problems),
        "problems_with_adopted_tiktok_evidence_and_cross_platform_refs": sorted(cross_platform_problems),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("samples", type=Path)
    parser.add_argument("decisions", type=Path)
    args = parser.parse_args()
    try:
        summary = check(args.samples, args.decisions)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
