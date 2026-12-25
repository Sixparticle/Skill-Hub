#!/usr/bin/env python3
"""Turn a frozen review ledger into the real demand library and the product opportunity library.

One decision record per period produces two views: needs are counted per problem
(scenario, task and obstacle merged), opportunities are counted per product form.
Only forms marked 优先研究 may enter formal recommendation review. Every row keeps
its evidence, its votes and the reason for its status.

The catalog is also the cross period ledger: registering a run refuses to overwrite a
different catalog under the same run id, and every status change is appended to the
change history so the state before a re-judgement stays reachable.
"""
import argparse
import csv
import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from demand_validation import review_demand
from evaluate_problem_heat import evaluate_problem, timestamp
from report_quality import audit as quality_audit, main_line_text

CODE_VERSION = "demand_catalog/1.3"
NEED_STATUS = ("confirmed", "pending", "rejected")
OPPORTUNITY = ("优先研究", "待验证", "暂不推进")
MARKET_ONLY_PATTERNS = (
    "已有方案", "已有商品", "成熟", "品类成熟", "供给充足", "无开发缺口", "市场饱和",
    "已有成熟", "竞品多", "都有人卖", "不需要新品", "已被满足",
)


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


def read_catalog_rows(path):
    """Read a previous catalog in either the generated CSV form or JSONL."""
    text = Path(path).read_text(encoding="utf-8-sig")
    if str(path).lower().endswith(".csv"):
        return list(csv.DictReader(text.splitlines()))
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def write_csv(path, header, rows):
    with Path(path).open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        for row in rows:
            values = [row.get(column, "") for column in header] if isinstance(row, dict) else list(row)
            writer.writerow(["'" + str(v) if isinstance(v, str) and v[:1] in ("=", "-", "+", "@") else v
                             for v in values])


def key_of(text):
    text = unicodedata.normalize("NFKC", str(text or "")).casefold()
    return re.sub(r"[^0-9a-z一-鿿]+", "", text)


def semantic_key(problem):
    return (key_of(problem.get("scenario")), key_of(problem.get("task")), key_of(problem.get("obstacle")))


def build_lookup(snapshot):
    """Map a material to every text version that was actually seen for it."""
    lookup = defaultdict(list)
    for name in ("ready.jsonl", "comments.jsonl"):
        path = Path(snapshot) / name
        if not path.exists():
            continue
        for row in read_jsonl(path):
            key = (row["platform"], str(row["id"]))
            lookup[key].append(row.get("text") or "")
            lookup[key].extend(row.get("also_seen_texts") or [])
    return lookup


def quote_present(quote, texts):
    if not quote:
        return False
    needle = key_of(quote)
    if not needle:
        return False
    return any(needle in key_of(text) for text in texts)


def product_evidence(path, cutoff, lookup, dates, authors):
    if path is None:
        return {}
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if timestamp(data["as_of"]) != cutoff or data.get("days", 28) != 28:
        raise ValueError("product evidence must use the snapshot cutoff and a 28-day window")
    results = {}
    for problem_id, platforms in data["problems"].items():
        for platform, sample in platforms.items():
            identities = {}
            for row in sample["evidence"]:
                material = (platform, str(row["id"]))
                identity = (row["author"], row["thread"], row["kind"])
                if identity != identities.setdefault(material, identity):
                    raise ValueError(f"evidence {material} has conflicting identities")
                if authors.get(material) and authors[material] != row["author"]:
                    raise ValueError(f"evidence {material} does not match the snapshot author")
                published = dates.get(material)
                if not published or timestamp(published) != timestamp(row["published_at"]):
                    raise ValueError(f"evidence {material} does not match the snapshot date")
                texts = lookup.get(material, [])
                if not quote_present(row.get("quote"), texts) or (row.get("actions") and
                        not quote_present(row.get("action_quote"), texts)):
                    raise ValueError(f"evidence {material} has an unverified quote")
        results[problem_id] = evaluate_problem(platforms, cutoff)
    return results


def check_votes(problem):
    """Return (final decision, gaps, votes, adjudicator).

    A problem only counts as reviewed with two independent votes and, when the two
    disagree, an adjudication by a third independent reviewer.
    """
    reasons = []
    votes = [v for v in (problem.get("votes") or []) if v.get("reviewer")]
    reviewers = [v["reviewer"] for v in votes]
    if len(votes) < 2:
        reasons.append("fewer_than_two_votes")
    if len(set(reviewers)) != len(reviewers):
        reasons.append("duplicate_reviewer_id")
    decisions = [v.get("decision") for v in votes]
    adjudicator = problem.get("adjudicator") or {}
    adjudicator_id = adjudicator.get("reviewer")
    if len(decisions) == 2 and decisions[0] != decisions[1]:
        if not adjudicator_id:
            reasons.append("disagreement_without_adjudication")
        elif adjudicator_id in reviewers:
            reasons.append("adjudicator_not_independent")
    if len(decisions) == 2 and decisions[0] == decisions[1]:
        final = decisions[0]
    else:
        final = adjudicator.get("decision")
    if final is None:
        reasons.append("no_final_decision")
    declared = problem.get("final_decision")
    if declared and final and declared != final:
        reasons.append("final_decision_mismatch")
    return final, sorted(set(reasons)), votes, adjudicator


def market_only_exclusion(problem, final):
    """An exclusion that rests on supply or market maturity alone cannot close a demand."""
    if final != "excluded":
        return False
    reason = " ".join(str(v) for v in (problem.get("exclusion_reason"), problem.get("reason"),
                                       (problem.get("adjudicator") or {}).get("reason")))
    return any(pattern in reason for pattern in MARKET_ONLY_PATTERNS)


def register_catalog(registry, run_id, fingerprint, payload):
    """Refuse to overwrite a different catalog under the same run id."""
    registry = Path(registry)
    path = registry / "runs" / f"{run_id}.json"
    if path.exists():
        existing = json.loads(path.read_text(encoding="utf-8"))
        if existing.get("fingerprint") == fingerprint:
            return dict(status="unchanged", run_id=run_id, path=str(path))
        raise ValueError("run already registered with different content; refusing to overwrite")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(dict(run_id=run_id, fingerprint=fingerprint, payload=payload),
                               ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return dict(status="registered", run_id=run_id, path=str(path))


def fingerprint_of(needs, opportunities):
    blob = json.dumps(dict(needs=needs, opportunities=opportunities), ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--snapshot-dir", type=Path, required=True)
    parser.add_argument("--heat-evidence", type=Path, help="reviewed 28-day discussion and action evidence")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--reads", type=Path, help="read log for this variant")
    parser.add_argument("--previous-catalog", type=Path, help="previous period catalog for change tracking")
    parser.add_argument("--history-problems", type=Path, help="known historical problem ids")
    parser.add_argument("--registry", type=Path, help="cross period catalog registry")
    parser.add_argument("--run-id")
    args = parser.parse_args()
    try:
        review = json.loads(args.review.read_text(encoding="utf-8-sig"))
        manifest = json.loads((Path(args.snapshot_dir) / "manifest.json").read_text(encoding="utf-8-sig"))
        window = (datetime.fromisoformat(manifest["window"]["start"]),
                  datetime.fromisoformat(manifest["window"]["end"]))
        lookup = build_lookup(args.snapshot_dir)
        dates, authors = {}, {}
        for name in ("ready.jsonl", "comments.jsonl"):
            path = Path(args.snapshot_dir) / name
            if not path.exists():
                continue
            for row in read_jsonl(path):
                material = (row["platform"], str(row["id"]))
                dates[material] = row.get("published_at")
                authors[material] = row.get("author")
        signals = product_evidence(args.heat_evidence, window[1], lookup, dates, authors)
        reads = read_jsonl(args.reads) if args.reads and args.reads.exists() else []
        read_ids = {f"{r['platform']}:{r['id']}" for r in reads}
        problems = review.get("problems") or []
        quality = quality_audit(review, args.snapshot_dir)
        quality_by_pid = {row["problem_id"]: row for row in quality["problems"]}
        previous = {}
        if args.previous_catalog and args.previous_catalog.exists():
            for row in read_catalog_rows(args.previous_catalog):
                key = (row.get("problem_id"), row.get("form_id") or None)
                previous[key] = row

        known_history = set()
        if args.history_problems and args.history_problems.exists():
            known_history = {l.strip() for l in args.history_problems.read_text(encoding="utf-8-sig").splitlines()
                             if l.strip()}

        needs = []
        opportunities = []
        changes = []
        missing = []
        seen_problem_keys = {}
        for problem in problems:
            final, reasons, votes, adjudicator = check_votes(problem)
            evidence = problem.get("evidence") or []
            quoted = 0
            for item in evidence:
                key = (item.get("platform"), str(item.get("id")))
                texts = lookup.get(key)
                if texts is None:
                    missing.append(dict(kind="evidence_not_in_snapshot", problem_id=problem.get("problem_id"),
                                        platform=item.get("platform"), id=item.get("id")))
                    continue
                if not (item.get("quote") or "").strip():
                    continue
                if quote_present(item.get("quote"), texts):
                    quoted += 1
                else:
                    missing.append(dict(kind="quote_not_found", problem_id=problem.get("problem_id"),
                                        platform=item.get("platform"), id=item.get("id"),
                                        quote=item.get("quote")))
                stamp = dates.get(key)
                if stamp:
                    try:
                        when = datetime.fromisoformat(stamp)
                    except ValueError:
                        when = None
                    if when is not None and not (window[0] <= when <= window[1]):
                        missing.append(dict(kind="evidence_out_of_window",
                                            problem_id=problem.get("problem_id"),
                                            platform=item.get("platform"), id=item.get("id")))
                if read_ids:
                    material = f"{item.get('platform')}:{item.get('id')}"
                    if material not in read_ids:
                        missing.append(dict(kind="evidence_not_read_in_this_variant",
                                            problem_id=problem.get("problem_id"), material=material))
            sem = semantic_key(problem)
            if sem in seen_problem_keys:
                seen_problem_keys[sem].setdefault("merged_ids", []).append(problem.get("problem_id"))
                for row in needs:
                    if row["problem_id"] == seen_problem_keys[sem]["problem_id"]:
                        row["merged_ids"] = "|".join(seen_problem_keys[sem]["merged_ids"])
                continue
            seen_problem_keys[sem] = dict(problem_id=problem.get("problem_id"), merged_ids=[problem.get("problem_id")])
            rejudge = market_only_exclusion(problem, final)
            if reasons:
                missing.append(dict(kind="review_incomplete", problem_id=problem.get("problem_id"),
                                    reasons=";".join(reasons)))
            if rejudge:
                missing.append(dict(kind="market_only_exclusion", problem_id=problem.get("problem_id"),
                                    reason="exclusion rests on supply or market maturity alone"))
            forms = problem.get("forms") or []
            verified = final == "eligible" and not reasons and not rejudge
            signal = signals.get(problem.get("problem_id"), {})
            qualifying_platforms = signal.get("product_evidence_platforms", [])
            history = problem.get("history") or {}
            relation = history.get("relation") or problem.get("origin") or "unknown"
            need_row = dict(
                problem_id=problem.get("problem_id"), scenario=problem.get("scenario"),
                task=problem.get("task"), obstacle=problem.get("obstacle"),
                need_status=problem.get("need_status") or ("confirmed" if verified else
                                                           "pending" if final == "pending" else "rejected"),
                decision=final, intervention=problem.get("intervention"), test=problem.get("test"),
                verified=verified, review_complete=not reasons, needs_rejudgement=rejudge,
                evidence_count=len(evidence), quoted_evidence=quoted,
                platforms="|".join(sorted({e.get("platform") for e in evidence if e.get("platform")})),
                origin=problem.get("origin"), history_relation=relation,
                prior_problem_id=history.get("prior_problem_id"),
                comment_only=bool(problem.get("comment_only")),
                forms=len(forms), votes=len(votes),
                adjudicator=(adjudicator or {}).get("reviewer"),
                merged_ids="|".join(seen_problem_keys[sem]["merged_ids"]),
                in_report=bool(problem.get("in_report")),
                product_evidence_platforms="|".join(qualifying_platforms),
                product_evidence_ready=False)
            qrow = quality_by_pid.get(problem.get("problem_id")) or {}
            qfields = qrow.get("main_row_fields") or {}
            qsem = qrow.get("semantic_counts") or {}
            qseason = qrow.get("seasonality") or {}
            need_row.update(dict(
                usage_scene=qfields.get("usage_scene") or problem.get("usage_scene"),
                target_object=qfields.get("target_object") or problem.get("target_object"),
                main_line=qrow.get("main_line") or main_line_text(problem),
                prototype_status=qfields.get("prototype_status") or problem.get("prototype_status"),
                feedback_request=qfields.get("feedback_request") or problem.get("feedback_request"),
                market_supply=qfields.get("market_supply") or problem.get("market_supply"),
                market_evidence=qfields.get("market_evidence") or problem.get("market_evidence"),
                exclusion_reason=qfields.get("exclusion_reason") or problem.get("exclusion_reason"),
                unverified=qfields.get("unverified") or problem.get("unverified"),
                semantic_checked=qsem.get("checked", 0),
                semantic_mismatch=qsem.get("mismatch", 0),
                semantic_corrected=qsem.get("corrected", 0),
                semantic_pending=qsem.get("pending", 0),
                seasonal_exclusion=bool(qseason.get("excluded")),
                seasonal_basis=qseason.get("basis"),
                whole_pack_excluded=bool(qrow.get("whole_pack_excluded")),
                attachment_held=bool(qrow.get("attachment_held")),
            ))
            needs.append(need_row)
            qforms = {f.get("form_id"): f for f in (qrow.get("forms") or [])}
            effective_statuses = {}
            for form in forms:
                qform = qforms.get(form.get("id")) or {}
                mature_common_excluded = qform.get("classification") == "mature_common_same_form"
                demand = review_demand(form.get("demand_validation"))
                signal_ready = (verified and not mature_common_excluded and
                                need_row["need_status"] == "confirmed" and demand["ready"])
                need_row["product_evidence_ready"] |= signal_ready
                status = form.get("opportunity_status") or form.get("status")
                if status not in OPPORTUNITY:
                    missing.append(dict(kind="unknown_opportunity_status",
                                        problem_id=problem.get("problem_id"), form_id=form.get("id"),
                                        status=status))
                    status = "待验证"
                if mature_common_excluded:
                    status = "暂不推进"
                elif status == "优先研究" and not signal_ready:
                    status = "待验证"
                    missing.append(dict(kind="product_evidence_not_ready", problem_id=problem.get("problem_id"),
                                        reasons=f"form {form.get('id')}: requires an eligible need and documented demand validation"))
                effective_statuses[form.get("id")] = status
                opportunities.append(dict(
                    form_id=form.get("id"), problem_id=problem.get("problem_id"),
                    form=form.get("form") or form.get("description"),
                    opportunity_status=status, market_due=bool(form.get("market_due")) and not mature_common_excluded,
                    market_status=form.get("market_status"), representative_asin=form.get("representative_asin"),
                    purchaseable=form.get("purchaseable"), sales_basis=form.get("sales_basis"),
                    reason=form.get("reason"), next_check=form.get("next_check"),
                    evidence="|".join(str(x.get("id")) if isinstance(x, dict) else str(x)
                                       for x in (form.get("evidence") or [])),
                    verified=verified and not mature_common_excluded,
                    in_report=bool(problem.get("in_report")) and status == "优先研究",
                    product_evidence_ready=signal_ready,
                    demand_validation_route=demand["route"],
                    demand_validation_status=demand["assessment"],
                    demand_validation_reason=demand["reason"],
                    demand_supporting_sources="|".join(demand["supporting_sources"]),
                    product_evidence_platforms="|".join(qualifying_platforms)))
                opportunity_row = opportunities[-1]
                opportunity_row.update(dict(
                    form_type=form.get("form_type") or qform.get("classification"),
                    solution_scope=form.get("solution_scope"),
                    solves_obstacle=form.get("solves_obstacle"),
                    fit_evidence=form.get("fit_evidence"),
                    compatibility_limits=form.get("compatibility_limits"),
                    exclusion_reason=qform.get("exclusion_reason") or form.get("exclusion_reason"),
                    seasonal_exclusion=bool(qseason.get("excluded")),
                    whole_pack_exclusion=qform.get("classification") == "whole_backpack",
                    mature_common_exclusion=mature_common_excluded,
                ))
            if previous:
                for form in forms:
                    key = (problem.get("problem_id"), form.get("id"))
                    old = previous.get(key)
                    new_status = effective_statuses[form.get("id")]
                    if old and old.get("opportunity_status") != new_status:
                        changes.append(dict(run_id=review.get("run_id"), problem_id=problem.get("problem_id"),
                                            form_id=form.get("id"), old_status=old.get("opportunity_status"),
                                            new_status=new_status, change_date=(review.get("as_of") or ""),
                                            reason=form.get("reason"), evidence=form.get("evidence"),
                                            next_check=form.get("next_check")))
                old_need = previous.get((problem.get("problem_id"), None))
                if old_need is None:
                    old_need = previous.get((problem.get("problem_id"), ""))
                if old_need and old_need.get("need_status") != need_row["need_status"]:
                    changes.append(dict(run_id=review.get("run_id"), problem_id=problem.get("problem_id"),
                                        form_id=None, old_status=old_need.get("need_status"),
                                        new_status=need_row["need_status"],
                                        change_date=(review.get("as_of") or ""),
                                        reason="need status changed", evidence=None, next_check=None))
        covered_history = {n["problem_id"] for n in needs}
        for pid in sorted(known_history):
            if pid not in covered_history:
                missing.append(dict(kind="historical_problem_not_reviewed", problem_id=pid, reasons="missing"))

        out = args.output_dir
        out.mkdir(parents=True, exist_ok=True)
        write_csv(out / "needs.csv",
                  ["problem_id", "scenario", "task", "obstacle", "need_status", "decision", "verified",
                   "review_complete", "needs_rejudgement", "intervention", "test", "evidence_count",
                   "quoted_evidence", "platforms", "origin", "history_relation", "prior_problem_id",
                   "comment_only", "forms", "votes", "adjudicator", "merged_ids", "in_report",
                   "usage_scene", "target_object", "main_line", "prototype_status", "feedback_request",
                   "market_supply", "market_evidence", "exclusion_reason", "unverified",
                   "semantic_checked", "semantic_mismatch", "semantic_corrected", "semantic_pending",
                   "seasonal_exclusion", "seasonal_basis", "whole_pack_excluded", "attachment_held",
                   "product_evidence_ready", "product_evidence_platforms"], needs)
        write_csv(out / "opportunities.csv",
                  ["form_id", "problem_id", "form", "opportunity_status", "market_due", "market_status",
                   "representative_asin", "purchaseable", "sales_basis", "reason", "next_check",
                   "evidence", "verified", "in_report", "form_type", "solution_scope",
                   "solves_obstacle", "fit_evidence", "compatibility_limits", "exclusion_reason",
                   "seasonal_exclusion", "whole_pack_exclusion", "mature_common_exclusion",
                   "product_evidence_ready", "product_evidence_platforms", "demand_validation_route",
                   "demand_validation_status", "demand_validation_reason", "demand_supporting_sources"], opportunities)
        (out / "product-evidence.json").write_text(json.dumps(signals, ensure_ascii=False, indent=2) + "\n",
                                                   encoding="utf-8")
        write_jsonl(out / "demand-validation.jsonl", [
            dict(problem_id=problem.get("problem_id"), form_id=form.get("id"),
                 **review_demand(form.get("demand_validation")))
            for problem in problems for form in (problem.get("forms") or [])
        ])
        write_jsonl(out / "changes.jsonl", changes)
        write_csv(out / "missing-evidence.csv", ["kind", "problem_id", "platform", "id", "material",
                                                 "quote", "reasons"], [
            [m.get("kind"), m.get("problem_id"), m.get("platform"), m.get("id"), m.get("material"),
             m.get("quote"), m.get("reasons")] for m in missing])
        write_csv(out / "quality-issues.csv", ["kind", "problem_id", "field", "evidence_id", "detail"],
                  [dict(kind=i["kind"], problem_id=i["problem_id"], field=i.get("field"),
                        evidence_id=i.get("evidence_id"), detail=i["detail"])
                   for i in quality["issues"]])
        summary = dict(
            code_version=CODE_VERSION, experiment=review.get("experiment"), variant=review.get("variant"),
            run_id=review.get("run_id"), rule_version=review.get("rule_version"),
            review_protocol=review.get("review_protocol"),
            needs_total=len(needs),
            needs_verified=sum(1 for n in needs if n["verified"]),
            needs_pending=sum(1 for n in needs if n["need_status"] == "pending"),
            needs_rejected=sum(1 for n in needs if n["need_status"] == "rejected"),
            needs_needing_rejudgement=sum(1 for n in needs if n["needs_rejudgement"]),
            merged_problem_ids=sum(1 for n in needs if n["merged_ids"] and "|" in n["merged_ids"]),
            opportunities_total=len(opportunities),
            opportunities_by_status=dict(Counter(o["opportunity_status"] for o in opportunities)),
            problems_by_status=dict(Counter(
                status for status in OPPORTUNITY
                for pid in {o["problem_id"] for o in opportunities if o["opportunity_status"] == status}
                for _ in (pid,))),
            verified_opportunities=sum(1 for o in opportunities if o["verified"]),
            needs_product_evidence_ready=sum(1 for n in needs if n["product_evidence_ready"]),
            in_report_opportunities=sum(1 for o in opportunities if o["in_report"]),
            market_due=sum(1 for o in opportunities if o["market_due"]),
            market_checked=sum(1 for o in opportunities if o["market_status"]),
            missing_records=len(missing),
            missing_by_kind=dict(Counter(m["kind"] for m in missing)),
            quality_issues=quality["summary"]["issues"],
            quality_blocking_issues=quality["summary"]["blocking_issues"],
            quality_by_kind=quality["summary"]["by_kind"],
            quality_main_rows_readable=quality["summary"]["main_rows_readable"],
            quality_semantic=dict(checked=quality["summary"]["semantic_checked"],
                                  mismatch_or_corrected=quality["summary"]["semantic_mismatch_or_corrected"],
                                  corrected=quality["summary"]["semantic_corrected"],
                                  pending=quality["summary"]["semantic_pending"]),
            quality_whole_pack_excluded_forms=quality["summary"]["whole_pack_excluded_forms"],
            quality_mature_common_excluded_forms=quality["summary"]["mature_common_excluded_forms"],
            quality_attachment_held_forms=quality["summary"]["attachment_held_forms"],
            quality_seasonal_excluded_problems=quality["summary"]["seasonal_excluded_problems"],
            changes=len(changes), posts_read=len(reads))
        registration = None
        if args.registry and args.run_id:
            registration = register_catalog(args.registry, args.run_id,
                                           fingerprint_of(needs, opportunities),
                                           dict(needs=needs, opportunities=opportunities,
                                                summary=summary))
            summary["registration"] = registration
        (out / "catalog-summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                                                  encoding="utf-8")
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
