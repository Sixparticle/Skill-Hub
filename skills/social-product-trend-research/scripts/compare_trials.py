"""Compare two independently frozen, fully charged, equal-spend trial scorecards."""
import argparse
import json
from pathlib import Path


def compare(left, right):
    issues = []
    a, b = left["problems"], right["problems"]
    for name in ("experiment", "reading_protocol", "rule_version", "reviewer_type", "cohort_protocol"):
        if not a.get(name) or a.get(name) != b.get(name):
            issues.append("different or missing " + name)
    if not a.get("variant") or not b.get("variant") or a["variant"] == b["variant"]:
        issues.append("two distinct variants required")
    if not left.get("run_id") or not right.get("run_id") or left["run_id"] == right["run_id"]:
        issues.append("two independent run IDs required")
    if left["window"] != right["window"]:
        issues.append("different time windows")
    if left["budget"]["cap_usd"] != right["budget"]["cap_usd"]:
        issues.append("unequal budget caps")
    history = [(c.get("archive_overlap") or {}).get("fingerprint") for c in (left, right)]
    if not history[0] or history[0] != history[1]:
        issues.append("shared earlier history missing")
    for card in (left, right):
        p, budget = card["problems"], card["budget"]
        ids = p.get("candidate_new_ids", [])
        if (p.get("primary") is None or len(ids) != p["primary"] or len(set(ids)) != len(ids)
                or p.get("mode") != "live"):
            issues.append("primary metric unverified")
        if (budget.get("all_phase_charged_usd") is None or budget.get("missing_max")
                or budget.get("pending_max_micro")):
            issues.append("unreconciled charges")
        if not card.get("funnel", {}).get("calls") or card["funnel"].get("unmatched_ready"):
            issues.append("missing or unmatched discovery attempts")
        if not p.get("ids_harmonized"):
            issues.append("cross-arm problem identities unreviewed")
        if budget["charged_micro"] > round(1e6*budget["cap_usd"]):
            issues.append("cap exceeded")
    if left["budget"]["charged_micro"] != right["budget"]["charged_micro"]:
        issues.append("use matching cumulative spend")
    if issues:
        return {"net": None, "blocked": sorted(set(issues))}
    old, new = set(a["candidate_new_ids"]), set(b["candidate_new_ids"])
    return {"net": len(new-old)-len(old-new), "old_only": sorted(old-new), "new_only": sorted(new-old),
            "both": sorted(old & new), "spend_micro": left["budget"]["charged_micro"],
            "scope": "one comparison; stability, recall and precision require separate holdouts"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    args = parser.parse_args()
    try:
        result = compare(*(json.loads(p.read_text(encoding="utf-8-sig")) for p in [args.old, args.new]))
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
