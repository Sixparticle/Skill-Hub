#!/usr/bin/env python3
"""Compare two offline re-screen arms and score the staged re-read batches.

Stage one compares two arms that differ only in reading order. Stage two reports the
marginal yield of each extra reading batch. Both stages stay offline: no market query,
no new collection, and the online comparator keeps refusing offline cards.

The two arms are only comparable when they share the window, the frozen history, the
seed, the budget unit and the review protocol, and when every cited piece of evidence
was actually read inside the arm that cites it.
"""
import argparse
import hashlib
import csv
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path

from demand_catalog import check_votes
from demand_evidence import semantic_key

CODE_VERSION = "compare_rescreens/1.0"
DECISIONS = ("eligible", "pending", "excluded")


def read_jsonl(path):
    rows = []
    with Path(path).open(encoding="utf-8-sig") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def write_jsonl(path, rows):
    with Path(path).open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def write_csv(path, header, rows):
    with Path(path).open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        for row in rows:
            writer.writerow(["'" + str(v) if isinstance(v, str) and v[:1] in ("=", "-", "+", "@") else v
                             for v in row])


def key_of(text):
    text = unicodedata.normalize("NFKC", str(text or "")).casefold()
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", text)


def load_arm(directory):
    directory = Path(directory)
    review = json.loads((directory / "review.json").read_text(encoding="utf-8-sig"))
    plan = json.loads((directory / "plan.json").read_text(encoding="utf-8-sig")) if (directory / "plan.json").exists() else {}
    read_ids = set()
    path = directory / "reads.jsonl"
    counts = Counter()
    for row in read_jsonl(path) if path.exists() else []:
        if review.get("value_protocol") and not (row.get("decisions") and row.get("version") and row.get("reviewer")):
            continue
        key = f"{row.get('platform')}:{row.get('id')}"
        if row.get("platform") and row.get("id") and key not in read_ids:
            read_ids.add(key)
            counts["comment" if row.get("layer", row.get("kind")) == "comment" else "post"] += 1
            counts["chars"] += row.get("chars") or 0
    if review.get("value_protocol"):
        summary_path = directory / "catalog" / "catalog-summary.json"
        if summary_path.exists():
            audit = json.loads(summary_path.read_text(encoding="utf-8-sig"))
            if (path.exists() and audit.get("reads_digest") == hashlib.sha256(path.read_bytes()).hexdigest()
                    and audit.get("review_digest") == hashlib.sha256((directory / "review.json").read_bytes()).hexdigest()
                    and audit.get("materials_read") == len(read_ids) and not audit.get("missing_records")):
                counts["catalog_verified"] = 1
    problems = review.get("problems") or []
    for problem in problems:
        _, gaps, _, _ = check_votes(problem)
        if gaps:
            problem["review_gaps"] = sorted(set(list(problem.get("review_gaps") or []) + gaps))
    return dict(directory=str(directory), review=review, plan=plan, read_ids=read_ids, counts=counts,
                problems=problems, verified={p.get("problem_id") for p in problems
                                             if p.get("final_decision") == "eligible"
                                             and not p.get("review_gaps")})


def comparable(left, right):
    issues = []
    for field in ("window", "history_fingerprint", "seed", "budget_chars", "budget_unit",
                  "rule_version", "review_protocol", "comment_share", "value_protocol"):
        a = left["review"].get(field, left["plan"].get(field))
        b = right["review"].get(field, right["plan"].get(field))
        if a != b:
            issues.append(f"{field} differs: {a!r} vs {b!r}")
    if not left["review"].get("variant") or left["review"]["variant"] == right["review"].get("variant"):
        issues.append("two distinct variants required")
    if not left["review"].get("run_id") or left["review"]["run_id"] == right["review"].get("run_id"):
        issues.append("two independent run ids required")
    if left["review"].get("value_protocol"):
        if left["counts"]["post"] != right["counts"]["post"] or left["counts"]["comment"] != right["counts"]["comment"]:
            issues.append("unequal actual post or comment reads")
        for field in ("model", "time_limit_minutes", "snapshot_fingerprint"):
            value = left["review"].get(field) or left["plan"].get(field)
            if not value or value != (right["review"].get(field) or right["plan"].get(field)):
                issues.append(f"missing or unequal {field}")
    for arm in (left, right):
        if arm["review"].get("value_protocol"):
            elapsed = arm["review"].get("elapsed_minutes")
            if not elapsed or elapsed > arm["review"].get("time_limit_minutes", 0):
                issues.append("missing elapsed time or time budget exceeded")
            if not arm["counts"]["catalog_verified"]:
                issues.append("catalog missing, incomplete or out of sync with review and receipts")
            if not arm["read_ids"] or not arm["counts"]["chars"]:
                issues.append("missing verified reading receipts")
            if arm["counts"]["chars"] > arm["review"].get("budget_chars", 0):
                issues.append("reading budget exceeded")
            if not (arm["review"].get("blind") and arm["review"].get("frozen")):
                issues.append("unfrozen or unblinded review")
        if not arm["review"].get("review_complete"):
            issues.append(f"{arm['review'].get('variant')} review is not complete")
        seen = Counter(p.get("problem_id") for p in arm["problems"])
        for problem_id, count in seen.items():
            if count > 1:
                issues.append(f"{arm['review'].get('variant')} repeats problem id {problem_id}")
        keys = Counter(semantic_key(p) for p in arm["problems"])
        for key, count in keys.items():
            if count > 1:
                issues.append(f"{arm['review'].get('variant')} repeats a merged problem key")
        for problem in arm["problems"]:
            if problem.get("review_gaps"):
                issues.append(f"{arm['review'].get('variant')} {problem.get('problem_id')}: "
                              + ";".join(problem["review_gaps"]))
            for item in problem.get("evidence") or []:
                if item.get("type") in ("hypothesis", "inference"):
                    continue
                key = f"{item.get('platform')}:{item.get('id')}"
                if key not in arm["read_ids"]:
                    issues.append(f"{arm['review'].get('variant')} cites unread evidence {key}")
    return sorted(set(issues))


def affected_records(left, right):
    """List the records that stop a comparison, so the refusal stays actionable."""
    rows = []
    for arm in (left, right):
        variant = arm["review"].get("variant")
        for problem in arm["problems"]:
            if problem.get("review_gaps"):
                rows.append(dict(variant=variant, problem_id=problem.get("problem_id"),
                                 reason=";".join(problem["review_gaps"])))
            for item in problem.get("evidence") or []:
                if item.get("type") in ("hypothesis", "inference"):
                    continue
                key = f"{item.get('platform')}:{item.get('id')}"
                if key not in arm["read_ids"]:
                    rows.append(dict(variant=variant, problem_id=problem.get("problem_id"),
                                     reason="evidence not read in this variant", material=key))
    return rows


def materials_of(problem):
    return {f"{e.get('platform')}:{e.get('id')}" for e in (problem.get("evidence") or [])}


def align(left, right, mapping=None):
    """Align problems by scenario, task and obstacle only; evidence is never shared.

    When an explicit cross arm map exists it wins: the map is the reviewed decision
    on which demands are the same, and the unmatched remainder is reported as such.
    """
    if mapping:
        by_a = {p.get("problem_id"): p for p in left["problems"]}
        by_b = {p.get("problem_id"): p for p in right["problems"]}
        pairs = []
        used_a, used_b = set(), set()
        for row in mapping:
            a, b = by_a.get(row.get("a")), by_b.get(row.get("b"))
            if a is None or b is None:
                continue
            pairs.append((a, b))
            used_a.add(a.get("problem_id"))
            used_b.add(b.get("problem_id"))
        only_a = [p for p in left["problems"] if p.get("problem_id") not in used_a]
        only_b = [p for p in right["problems"] if p.get("problem_id") not in used_b]
        disputes = []
        for a in only_a:
            for b in only_b:
                if materials_of(a) & materials_of(b):
                    disputes.append((a, b))
        return pairs, only_a, only_b, disputes
    def index(arm):
        out = {}
        for problem in arm["problems"]:
            out.setdefault(semantic_key(problem), []).append(problem)
        return out
    a, b = index(left), index(right)
    shared, only_a, only_b, disputes = [], [], [], []
    for key in set(a) | set(b):
        if key in a and key in b:
            shared.extend((x, y) for x in a[key] for y in b[key])
        elif key in a:
            only_a.extend(a[key])
        else:
            only_b.extend(b[key])
    for x in only_a:
        for y in only_b:
            if key_of(x.get("task")) and key_of(x.get("task")) == key_of(y.get("task")):
                disputes.append((x, y))
    return shared, only_a, only_b, disputes


def rule_comparison(old, new):
    old_by = {p.get("problem_id"): p for p in old.get("problems") or []}
    new_by = {p.get("problem_id"): p for p in new.get("problems") or []}
    rows = []
    for pid in sorted(set(old_by) | set(new_by)):
        a, b = old_by.get(pid), new_by.get(pid)
        old_decision = (a or {}).get("final_decision")
        new_decision = (b or {}).get("final_decision")
        changed = old_decision != new_decision
        category = "unchanged"
        if changed:
            if old_decision == "excluded" and new_decision in ("eligible", "pending"):
                category = "market_judgement_too_early" if "market_only" in str(
                    (b or {}).get("rejudgement_reason", "")) else "reinstated"
            elif new_decision == "excluded":
                category = "excluded_by_new_rule"
            else:
                category = "decision_changed"
        rows.append(dict(problem_id=pid, old_decision=old_decision, new_decision=new_decision,
                         changed=changed, category=category,
                         old_reason=(a or {}).get("final_reason"), new_reason=(b or {}).get("final_reason")))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arm-a", type=Path, required=True)
    parser.add_argument("--arm-b", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--problem-map", type=Path)
    parser.add_argument("--dispute-resolution", type=Path,
                        help="reviewed resolution of the remaining cross arm synonym disputes")
    parser.add_argument("--batches", type=Path, help="directory with stage two batch results")
    parser.add_argument("--old-review", type=Path, help="review under the previous rule set")
    parser.add_argument("--new-review", type=Path, help="review under the current rule set")
    args = parser.parse_args()
    try:
        left, right = load_arm(args.arm_a), load_arm(args.arm_b)
        issues = comparable(left, right)
        mapping = []
        if args.problem_map and args.problem_map.exists():
            text = args.problem_map.read_text(encoding="utf-8-sig").strip()
            if text.startswith("["):
                mapping = json.loads(text)
            else:
                mapping = [json.loads(line) for line in text.splitlines() if line.strip()]
        shared, only_a, only_b, disputes = align(left, right, mapping or None)
        resolution = {}
        if args.dispute_resolution and args.dispute_resolution.exists():
            text = args.dispute_resolution.read_text(encoding="utf-8-sig").strip()
            rows = json.loads(text) if text.startswith("[") else [json.loads(l) for l in text.splitlines() if l.strip()]
            resolution = {(r.get("a"), r.get("b")): r for r in rows}
            merged = []
            kept = []
            for a, b in disputes:
                key = (a.get("problem_id"), b.get("problem_id"))
                verdict = resolution.get(key, {}).get("resolution")
                if verdict == "same_demand":
                    merged.append((a, b))
                elif verdict:
                    continue
                else:
                    kept.append((a, b))
            for a, b in merged:
                for item in (a, b):
                    if item in only_a:
                        only_a.remove(item)
                    if item in only_b:
                        only_b.remove(item)
                shared.append((a, b))
            disputes = kept
        eligible_a = {p.get("problem_id") for p in left["problems"]
                      if p.get("final_decision") == "eligible" and not p.get("review_gaps")}
        eligible_b = {p.get("problem_id") for p in right["problems"]
                      if p.get("final_decision") == "eligible" and not p.get("review_gaps")}
        pairs = {(x.get("problem_id"), y.get("problem_id")) for x, y in shared}
        paired_a = {a for a, _ in pairs}
        paired_b = {b for _, b in pairs}
        eligible_a_only = {a for a in eligible_a if a not in paired_a or
                           all(b not in eligible_b for x, b in pairs if x == a)}
        eligible_b_only = {b for b in eligible_b if b not in paired_b or
                           all(a not in eligible_a for a, y in pairs if y == b)}
        shared_eligible = {a for a, b in pairs if a in eligible_a and b in eligible_b}
        blocked = list(issues)
        alignment = dict(map_used=len(mapping), semantic_key=not mapping)
        if mapping:
            alignment["a_covered"] = len(shared)
            alignment["b_covered"] = len(shared)
        if disputes:
            blocked.append(f"{len(disputes)} synonym disputes are not aligned")
        alignment["resolved_disputes"] = len(resolution)
        alignment["documented_distinct_demands"] = len(
            [1 for r in resolution.values() if r.get("resolution") == "different_demand"])
        diff_rows = []
        seen = set()
        for x, y in shared:
            key = semantic_key(x)
            seen.add(key)
            diff_rows.append([x.get("problem_id"), y.get("problem_id"), "both",
                              x.get("final_decision"), y.get("final_decision"),
                              x.get("need_status"), y.get("need_status"),
                              "|".join(str(e.get("id")) for e in (x.get("evidence") or [])),
                              "|".join(str(e.get("id")) for e in (y.get("evidence") or [])),
                              len(x.get("forms") or []), len(y.get("forms") or [])])
        for x in only_a:
            diff_rows.append([x.get("problem_id"), "", "a_only", x.get("final_decision"), "",
                              x.get("need_status"), "", "|".join(str(e.get("id")) for e in (x.get("evidence") or [])),
                              "", len(x.get("forms") or []), ""])
        for y in only_b:
            diff_rows.append([y.get("problem_id"), "", "b_only", "", y.get("final_decision"), "",
                              y.get("need_status"), "", "|".join(str(e.get("id")) for e in (y.get("evidence") or [])),
                              "", len(y.get("forms") or [])])
        net = None
        if not blocked:
            net = len(eligible_b_only) - len(eligible_a_only)
        result = dict(
            code_version=CODE_VERSION,
            experiment=left["review"].get("experiment"), variant_a=left["review"].get("variant"),
            variant_b=right["review"].get("variant"),
            window=left["review"].get("window"),
            budget_chars=(left["plan"] or {}).get("budget_chars"),
            planned_chars=dict(a=(left["plan"] or {}).get("spent_post_chars", 0) + (left["plan"] or {}).get("spent_comment_chars", 0),
                             b=(right["plan"] or {}).get("spent_post_chars", 0) + (right["plan"] or {}).get("spent_comment_chars", 0)),
            spend_chars=dict(a=left["counts"]["chars"], b=right["counts"]["chars"]),
            posts_read=dict(a=left["counts"]["post"], b=right["counts"]["post"]),
            comments_read=dict(a=left["counts"]["comment"], b=right["counts"]["comment"]),
            eligible_a=sorted(eligible_a), eligible_b=sorted(eligible_b),
            shared=sorted({x.get("problem_id") for x, _ in shared}),
            shared_pairs=[{"a": a, "b": b} for a, b in sorted(pairs)],
            eligible_shared=sorted(shared_eligible),
            a_only=sorted(eligible_a_only),
            b_only=sorted(eligible_b_only),
            a_only_all=sorted({p.get("problem_id") for p in only_a}),
            b_only_all=sorted({p.get("problem_id") for p in only_b}),
            counts=dict(a=len(eligible_a), b=len(eligible_b),
                        shared=len(shared_eligible),
                        a_only=len(eligible_a_only), b_only=len(eligible_b_only),
                        a_problems=len(left["problems"]), b_problems=len(right["problems"])),
            net=net, blocked=blocked, affected_records=affected_records(left, right),
            alignment=alignment,
            rerunnable_scope="same snapshot, same budget, same protocol; only the cited records need rework",
            pending_disputes=[(x.get("problem_id"), y.get("problem_id")) for x, y in disputes],
            note="one comparison; stability and recall need an independent holdout")
        out = args.output_dir
        out.mkdir(parents=True, exist_ok=True)
        (out / "comparison.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                                              encoding="utf-8")
        write_csv(out / "problem-diff.csv",
                  ["problem_id_a", "problem_id_b", "presence", "decision_a", "decision_b", "need_status_a",
                   "need_status_b", "evidence_a", "evidence_b", "forms_a", "forms_b"], diff_rows)
        if args.problem_map and args.problem_map.exists():
            mapping = []
            for x, y in shared:
                mapping.append(dict(key=list(semantic_key(x)), a=x.get("problem_id"), b=y.get("problem_id")))
            write_jsonl(out / "problem-map.jsonl", mapping)
        if args.batches and args.batches.exists():
            rows = []
            cumulative = set()
            for path in sorted(Path(args.batches).glob("batch-*.json")):
                data = json.loads(path.read_text(encoding="utf-8-sig"))
                new_ids = set(data.get("first_eligible_problem_ids") or [])
                cumulative |= new_ids
                rows.append([data.get("batch"), data.get("posts_read"), data.get("comments_read"),
                             data.get("chars"), data.get("minutes"),
                             "|".join(sorted(new_ids)), data.get("reinforced"), data.get("pending_promoted"),
                             data.get("new_forms"), data.get("status_changes"),
                             len(cumulative), data.get("stop_reason") or data.get("layer_switch")])
            write_csv(out / "batches.csv",
                      ["batch", "posts_read", "comments_read", "chars", "minutes", "first_eligible_problem_ids",
                       "reinforced", "pending_promoted", "new_forms", "status_changes",
                       "cumulative_unique_problems", "stop_reason"], rows)
        if args.old_review and args.new_review:
            old = json.loads(args.old_review.read_text(encoding="utf-8-sig"))
            new = json.loads(args.new_review.read_text(encoding="utf-8-sig"))
            rows = rule_comparison(old, new)
            write_csv(out / "rejudgements.csv",
                      ["problem_id", "old_decision", "new_decision", "changed", "category",
                       "old_reason", "new_reason"], [[r["problem_id"], r["old_decision"], r["new_decision"],
                                                      r["changed"], r["category"], r["old_reason"],
                                                      r["new_reason"]] for r in rows])
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main();
