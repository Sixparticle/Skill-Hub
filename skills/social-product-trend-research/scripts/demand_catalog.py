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
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from demand_validation import review_demand
from material_trace import snapshot_window, count_people, identity_error, participant, present
from semantic_review import content, validate_reads
from demand_evidence import PROTOCOL, TEXT, find_visual, merge_problems, visual_lookup, norm
from value_review import CLAIMS, assess, claim_state, save_boards
from evaluate_problem_heat import evaluate_problem, timestamp
from report_quality import audit as quality_audit, main_line_text

CODE_VERSION = "demand_catalog/2.0"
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
    return "".join(c for c in text if c.isalnum())


def build_lookup(snapshot):
    """Map a material to every text version that was actually seen for it."""
    lookup = defaultdict(list)
    for name in ("ready.jsonl", "comments.jsonl", "supplemental.jsonl"):
        path = Path(snapshot) / name
        if not path.exists():
            continue
        for row in read_jsonl(path):
            key = (row["platform"], str(row["id"]))
            lookup[key].append(row.get("text") or content(row)[1])
            lookup[key].extend(row.get("also_seen_texts") or [])
    return lookup


def quote_present(quote, texts):
    if not quote:
        return False
    needle = key_of(quote)
    if not needle:
        return False
    return any(needle in key_of(text) for text in texts)


def product_evidence(path, cutoff, lookup, dates, authors, materials, checked, strict, missing):
    if path is None:
        return {}
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if timestamp(data["as_of"]) != cutoff or data.get("days", 28) != 28:
        raise ValueError("product evidence must use the snapshot cutoff and a 28-day window")
    results = {}
    for problem_id, platforms in data["problems"].items():
        invalid = False
        for platform, sample in platforms.items():
            identities = {}
            for row in sample["evidence"]:
                if row.get("type", "text") not in TEXT:
                    raise ValueError("only verified first-hand text belongs in heat evidence")
                if not row.get("id") or not row.get("quote"):
                    raise ValueError("catalog heat evidence requires both sample id and exact quote")
                material = (platform, str(row["id"]))
                if strict:
                    source = materials.get(material, {})
                    match = checked.get((problem_id, material, norm(row["quote"])))
                    if (not match or not match["firsthand"] or not match["thread_id"]
                            or identity_error(row, source, cutoff)
                            or row["kind"] != ("comment" if source.get("kind") == "comment" else "post")
                            or source.get("phase") not in (None, "fixed", "discovery", "discovery_comments")
                            or source.get("request") == "unmatched"
                            or (row.get("actions") and not match["actor"])):
                        invalid = True
                        missing.append(dict(kind="unverified_heat_input", problem_id=problem_id,
                                            platform=platform, id=row.get("id")))
                        continue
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
        if not invalid:
            results[problem_id] = evaluate_problem(platforms, cutoff)
    return results


def check_votes(problem):
    """Return (final decision, gaps, votes, adjudicator).

    A problem only counts as reviewed with two independent votes and, when the two
    disagree, an adjudication by a third independent reviewer.
    """
    reasons = list(problem.get("review_gaps") or [])
    votes = [v for v in (problem.get("votes") or []) if v.get("reviewer")]
    reviewers = [v["reviewer"].strip().casefold() for v in votes]
    if len(votes) > 2 or any(not r for r in reviewers):
        reasons.append("invalid_reviewer_count")
    if len(votes) < 2:
        reasons.append("fewer_than_two_votes")
    if len(set(reviewers)) != len(reviewers):
        reasons.append("duplicate_reviewer_id")
    decisions = [v.get("decision") for v in votes]
    adjudicator = problem.get("adjudicator") or {}
    adjudicator_id = (adjudicator.get("reviewer") or "").strip().casefold()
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


def fingerprint_of(needs, opportunities, review):
    blob = json.dumps(dict(needs=needs, opportunities=opportunities, review=review), ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def build_layers(needs, opportunities):
    """Five report views from the same records; native metrics keep their own meanings."""
    def has(row, field):
        return present(row.get(field))
    browse = []
    for n in needs:
        if (has(n, "task") and has(n, "obstacle") and has(n, "main_line")
                and n["quoted_evidence"] >= 1 and n["semantic_checked"] >= 1):
            browse.append(dict(problem_id=n["problem_id"],
                               single_source="|" not in (n.get("platforms") or ""),
                               semantic_level="corrected" if n["semantic_corrected"] else "checked",
                               platforms=n.get("platforms")))
    by_problem = defaultdict(list)
    for o in opportunities:
        by_problem[o["problem_id"]].append(o)
    entity = []
    for pid in sorted(by_problem):
        forms = [o for o in by_problem[pid]
                 if o["opportunity_status"] in ("优先研究", "待验证")
                 and (has(o, "solves_obstacle") or has(o, "fit_evidence"))]
        if forms:
            entity.append(dict(problem_id=pid, forms=len(forms),
                               form_ids="|".join(o["form_id"] for o in forms)))
    focus = [dict(problem_id=n["problem_id"], h1=n["H1"], forms=n["forms"])
             for n in needs if n["H1"] == "supported" and (n["verified"] or n["forms"])]
    tasks = {}
    for o in opportunities:
        if (o["opportunity_status"] in ("优先研究", "待验证") and has(o, "next_check")):
            task = tasks.setdefault(key_of(o["next_check"]),
                                    dict(check=o["next_check"], problem_ids=set(), form_ids=set()))
            task["problem_ids"].add(o["problem_id"])
            task["form_ids"].add(o["form_id"])
    checks = [dict(check=t["check"], problem_ids="|".join(sorted(t["problem_ids"])),
                   form_ids="|".join(sorted(t["form_ids"])), linked_items=len(t["form_ids"]))
              for t in tasks.values()]
    checks.sort(key=lambda c: (-c["linked_items"], c["check"]))
    formal = [dict(problem_id=o["problem_id"], form_id=o["form_id"])
              for o in opportunities if o["high_value"]]
    return dict(need_browse=browse, entity_entries=entity, focus_analysis=focus,
                priority_checks=checks, formal_research=formal,
                counts=dict(need_browse=len(browse), entity_needs=len(entity),
                            entity_forms=sum(e["forms"] for e in entity),
                            focus_analysis=len(focus), priority_checks=len(checks),
                            formal_research=len(formal)))


def research_cards(needs, opportunities):
    """One card per live form: what to check first, current basis, biggest doubt, stop rule."""
    scenes = {n["problem_id"]: n.get("main_line") for n in needs}
    cards = []
    for o in opportunities:
        if o["opportunity_status"] not in ("优先研究", "待验证"):
            continue
        if not (present(o.get("next_check")) or o.get("market_due")):
            continue
        gaps = [g for g in (o.get("value_gaps") or "").split("|") if g]
        cards.append(dict(problem_id=o["problem_id"], form_id=o["form_id"], form=o.get("form"),
                          main_line=scenes.get(o["problem_id"]), status=o["opportunity_status"],
                          basis="|".join(f"{h}:{o.get(h)}" for h in CLAIMS),
                          doubt="|".join(gaps), first_check=o.get("next_check"),
                          cheapest_check=o.get("next_check"),
                          stop_condition=o.get("stop_condition")))
    return cards


def destinations(needs, opportunities):
    """Every nominated item lands in exactly one destination this round."""
    by_problem = defaultdict(list)
    for o in opportunities:
        by_problem[o["problem_id"]].append(o)
    counts = Counter()
    for n in needs:
        if n["need_status"] == "rejected":
            counts["withdrawn"] += 1
        elif n["merged_ids"] and "|" in n["merged_ids"]:
            counts["merged"] += 1
        elif n["needs_rejudgement"]:
            counts["needs_rejudgement"] += 1
        elif n["need_status"] == "pending":
            counts["pending_evidence"] += 1
        elif n["forms"] == 0:
            counts["kept_without_form"] += 1
        elif all(o["opportunity_status"] == "暂不推进" for o in by_problem[n["problem_id"]]):
            counts["excluded"] += 1
        else:
            counts["carried_with_forms"] += 1
    return dict(counts)


def delivery_blockers(needs, opportunities):
    """Stats, links, quotes and final states must agree before formal delivery."""
    blockers = []
    formal = {o["form_id"] for o in opportunities
              if o["opportunity_status"] == "优先研究" and o["high_value"]}
    by_problem = defaultdict(list)
    for o in opportunities:
        by_problem[o["problem_id"]].append(o)
    for o in opportunities:
        if o["in_report"] and (o["form_id"] not in formal or not o["value_ready"]):
            blockers.append(dict(kind="in_report_not_formal", problem_id=o["problem_id"],
                                 id=o["form_id"]))
    for n in needs:
        if n["in_report"] and not any(o["in_report"] for o in by_problem[n["problem_id"]]):
            blockers.append(dict(kind="nominated_problem_without_formal_row",
                                 problem_id=n["problem_id"], id=None))
    return blockers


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
        window = snapshot_window(manifest)
        lookup = build_lookup(args.snapshot_dir)
        visuals = visual_lookup(args.snapshot_dir)
        comments = set()
        originals = set()
        dates, authors, materials = {}, {}, {}
        for name in ("ready.jsonl", "comments.jsonl", "supplemental.jsonl"):
            path = Path(args.snapshot_dir) / name
            if not path.exists():
                continue
            for row in read_jsonl(path):
                material = (row["platform"], str(row["id"]))
                if not row.get("text"):
                    row["text"] = content(row)[1]
                if name == "comments.jsonl":
                    row["kind"] = "comment"
                    comments.add(material)
                elif row.get("kind") in ("post", "video") and row.get("author") and row.get("url"):
                    originals.add(material)
                if material in materials:
                    prior = materials[material]
                    if any(row.get(k) != prior.get(k) for k in ("author", "published_at", "kind")):
                        prior["conflicting_identity"] = True
                    continue
                materials[material] = row
                dates[material] = row.get("published_at")
                authors[material] = row.get("author")
        heat_ids = (set(json.loads(args.heat_evidence.read_text(encoding="utf-8-sig"))["problems"])
                    if args.heat_evidence else set())
        reads = read_jsonl(args.reads) if args.reads else []
        read_ids = {f"{r['platform']}:{r['id']}" for r in reads}
        problems = merge_problems(review.get("problems") or [])
        review["problems"] = problems
        protocol = review.get("value_protocol")
        if protocol not in (None, PROTOCOL):
            raise ValueError("unknown value protocol")
        strict = protocol == PROTOCOL or any(
            "H1" in p or any(any(h in f for h in CLAIMS[1:]) for f in p["forms"]) for p in problems)
        if strict:
            review["value_protocol"] = PROTOCOL
            if args.reads:
                validated, _ = validate_reads(materials.values(), reads)
                read_ids = {f"{p}:{i}" for p, i in validated}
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
        merged_aliases = set()
        participants, decisions, checked = [], [], {}
        heat_keys = set()
        for problem in problems:
            final, reasons, votes, adjudicator = check_votes(problem)
            evidence = problem.get("evidence") or []
            quoted = 0
            valid_ids, original_ids, positive_ids = set(), set(), set()
            issue_start = len(missing)
            seen_ids = set()
            pid = problem["problem_id"]
            people = []
            merged_aliases.update(problem["merged_ids"])
            for item in evidence:
                key = (item.get("platform"), str(item.get("id")))
                kind = item.get("type", "text")
                ident = item.get("evidence_id")
                if ident:
                    if ident in seen_ids:
                        raise ValueError(f"duplicate evidence_id in {pid}: {ident}")
                    seen_ids.add(ident)
                if kind in ("inference", "hypothesis"):
                    continue
                material = f"{key[0]}:{key[1]}"
                issue = None
                stamp = dates.get(key)
                original = key in originals and key not in comments
                if kind == "visual":
                    record = find_visual(item, visuals)
                    if not record or not ident:
                        issue = "visual_unverified"
                    else:
                        stamp = record["published_at"]
                        original = True
                elif kind not in TEXT:
                    issue = "unknown_evidence_type"
                elif key not in lookup:
                    issue = "evidence_not_in_snapshot"
                elif not quote_present(item.get("quote"), lookup[key]):
                    issue = "quote_not_found"
                elif strict and not any(norm(item["quote"]) in norm(text) for text in lookup[key]):
                    issue = "quote_not_contiguous"
                elif strict and (not ident or not authors.get(key)):
                    issue = "missing_evidence_identity"
                if strict and not issue:
                    source = record if kind == "visual" else materials[key]
                    if not present(key[0]) or not present(item.get("id")) or not present(ident):
                        issue = "missing_evidence_identity"
                    elif kind != "visual" and content(source)[0] == "title" and any(
                            item.get(k) for k in ("action_quote", "purchase_quote", "result_quote", "intent_quote")):
                        issue = "title_needs_detail"
                    elif item.get("material_id", material) != material:
                        issue = "wrong_material_id"
                    elif source.get("conflicting_identity"):
                        issue = "conflicting_identity"
                    else:
                        issue = identity_error(item, source, window[1])
                    if not issue and kind != "visual" and norm(item["quote"]) not in norm(source.get("text")):
                        issue = "unverified_text_version"
                if issue is None:
                    try:
                        in_window = stamp and window[0] <= timestamp(stamp) <= window[1]
                    except (TypeError, AttributeError, ValueError):
                        in_window = False
                    if not in_window:
                        issue = "evidence_out_of_window"
                    elif args.reads and material not in read_ids:
                        issue = "evidence_not_read_in_this_variant"
                if strict and not issue and kind != "visual":
                    try:
                        person = participant(item, source, pid)
                        people.append(person)
                        checked[(problem.get("heat_key") or pid, key, norm(item["quote"]))] = person
                    except ValueError:
                        issue = "invalid_behavior_quote"
                if issue:
                    missing.append(dict(kind=issue, problem_id=pid, platform=key[0],
                                        id=key[1], material=material, quote=item.get("quote")))
                elif not ident:
                    quoted += 1
                else:
                    quoted += int(kind in TEXT)
                    valid_ids.add(ident)
                    if not strict or kind == "visual" or person["firsthand"]:
                        positive_ids.add(ident)
                        if original:
                            original_ids.add(ident)
            participants.extend(people)
            problem_conflicts = [c for c in problem["merge_conflicts"] if not c["field"].startswith("forms.")]
            if problem_conflicts:
                reasons.append("merge_conflict")
            if strict and len(missing) > issue_start:
                reasons.append("invalid_evidence")
            if strict and any(v.get("decision") not in ("eligible", "pending", "excluded")
                              or not present(v.get("reason")) for v in votes):
                reasons.append("invalid_vote")
            if strict and len({v.get("decision") for v in votes}) > 1 and not present(adjudicator.get("reason")):
                reasons.append("missing_adjudication_reason")
            if strict and not positive_ids:
                reasons.append("no_verified_evidence")
            if strict and any(not present(f.get("id")) for f in problem["forms"]):
                raise ValueError(f"{pid}: missing or duplicate form id")
            rejudge = market_only_exclusion(problem, final)
            if reasons:
                missing.append(dict(kind="review_incomplete", problem_id=problem.get("problem_id"),
                                    reasons=";".join(reasons)))
            if rejudge:
                missing.append(dict(kind="market_only_exclusion", problem_id=problem.get("problem_id"),
                                    reason="exclusion rests on supply or market maturity alone"))
            forms = problem.get("forms") or []
            verified = final == "eligible" and not reasons and not rejudge
            heat_key = problem.get("heat_key") or pid
            if strict and heat_key in heat_keys:
                raise ValueError("heat_key reused across distinct problems")
            heat_keys.add(heat_key)
            if len(problem["merged_ids"]) > 1 and any(
                    i in heat_ids and i != heat_key for i in problem["merged_ids"]):
                raise ValueError(f"{pid}: reconcile heat evidence under one heat_key before counting")
            h1 = claim_state("H1", problem.get("H1"), valid_ids)
            if h1 == "supported" and not (set(problem["H1"]["support"]) & positive_ids):
                h1 = "pending"
            if problem_conflicts:
                h1 = "pending"
            has_errors = len(missing) > issue_start
            history = problem.get("history") or {}
            relation = history.get("relation") or problem.get("origin") or "unknown"
            if strict and problem.get("need_status", "pending") not in NEED_STATUS:
                raise ValueError(f"{pid}: invalid need_status")
            need_row = dict(
                problem_id=problem.get("problem_id"), scenario=problem.get("scenario"),
                task=problem.get("task"), obstacle=problem.get("obstacle"),
                need_status=problem.get("need_status") or ("pending" if strict else "confirmed" if verified else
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
                merged_ids="|".join(problem["merged_ids"]), heat_key=heat_key, heat_level="pending",
                heat_platforms="", **count_people(people),
                valid_evidence=len(valid_ids), H1=h1, merge_conflicts=len(problem["merge_conflicts"]),
                in_report=bool(problem.get("in_report")),
                product_evidence_platforms="",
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
            if strict and (reasons or rejudge or final == "pending") and need_row["need_status"] == "confirmed":
                need_row["need_status"] = "pending"
            valid_evidence_count = len(valid_ids)
            needs.append(need_row)
            qforms = {f.get("form_id"): f for f in (qrow.get("forms") or [])}
            effective_statuses = {}
            for form in forms:
                qform = qforms.get(form.get("id")) or {}
                mature_common_excluded = qform.get("classification") == "mature_common_same_form"
                excluded = (qform.get("excluded") or qseason.get("excluded")
                            or form.get("scope") == "excluded")
                demand = review_demand(form.get("demand_validation"))
                conflicts = [c for c in problem["merge_conflicts"]
                             if c["field"].startswith(f"forms.{form.get('id')}.")]
                if conflicts:
                    missing.append(dict(kind="form_conflict", problem_id=pid, id=form.get("id")))
                quality_ok = not (has_errors or qform.get("issues") or not qrow.get("main_row_readable")
                                  or (strict and qsem.get("checked", 0) < valid_evidence_count)
                                  or qsem.get("pending") or qsem.get("mismatch")
                                  or any(i["kind"] in ("unsupported_market_claim", "hypothesis_in_summary",
                                                       "seasonal_assumption_only") for i in qrow["issues"]))
                assessment = assess(problem, form, demand, valid_ids, bool(original_ids),
                                    verified and not excluded, quality_ok, conflicts, h1)
                if conflicts:
                    assessment["market_complete"] = False
                qualified = strict and assessment["value_ready"]
                signal_ready = (verified and not mature_common_excluded and
                                need_row["need_status"] == "confirmed" and demand["ready"])
                if strict:
                    signal_ready = qualified
                status = form.get("opportunity_status") or form.get("status")
                initial = form.get("initial_status", status)
                requested = status
                override = form.get("override") or {}
                refs = override.get("refs") or []
                invalid_override = initial != status and not (
                    initial in OPPORTUNITY and present(override.get("reviewer"))
                    and present(override.get("reason")) and isinstance(refs, list)
                    and refs and set(refs) <= valid_ids)
                if strict and invalid_override:
                    missing.append(dict(kind="unsubstantiated_override", problem_id=pid, id=form.get("id")))
                    status = "待验证"
                    qualified = signal_ready = False
                    assessment["value_ready"] = False
                    assessment["value_gaps"] = (assessment["value_gaps"] + "|override").strip("|")
                if status not in OPPORTUNITY:
                    missing.append(dict(kind="unknown_opportunity_status",
                                        problem_id=problem.get("problem_id"), form_id=form.get("id"),
                                        status=status))
                    status = "待验证"
                if excluded or any((form.get(h) or {}).get("veto") for h in CLAIMS[1:]):
                    qualified = signal_ready = False
                    status = "暂不推进"
                elif status == "优先研究" and not signal_ready:
                    status = "待验证"
                    missing.append(dict(kind="product_evidence_not_ready", problem_id=problem.get("problem_id"),
                                        reasons=f"form {form.get('id')}: requires an eligible need and documented demand validation"))
                need_row["product_evidence_ready"] |= signal_ready
                effective_statuses[form.get("id")] = status
                decisions.append(dict(problem_id=pid, form_id=form.get("id"), initial_status=initial,
                                      requested_status=requested, override=override, final_status=status,
                                      value_gaps=assessment["value_gaps"], excluded=bool(excluded),
                                      veto=[h for h in CLAIMS[1:] if (form.get(h) or {}).get("veto")]))
                opportunities.append(dict(
                    form_id=form.get("id"), problem_id=problem.get("problem_id"),
                    form=form.get("form") or form.get("description"),
                    initial_status=initial, requested_status=requested,
                    opportunity_status=status, market_due=bool(form.get("market_due")) and not excluded,
                    market_status=form.get("market_status"), representative_asin=form.get("representative_asin"),
                    purchaseable=form.get("purchaseable"), sales_basis=form.get("sales_basis"),
                    reason=form.get("reason"), next_check=form.get("next_check"),
                    stop_condition=form.get("stop_condition"),
                    evidence="|".join(str(x.get("id")) if isinstance(x, dict) else str(x)
                                       for x in (form.get("evidence") or [])),
                    verified=verified and not excluded and not conflicts and
                    (not strict or (form.get("scope") == "eligible" and form.get("fit_verified") is True)),
                    **assessment, high_value=qualified and status == "优先研究",
                    **{h + "_reason": (form.get(h) or {}).get("reason") for h in CLAIMS[1:]},
                    in_report=bool(problem.get("in_report")) and status == "优先研究",
                    product_evidence_ready=signal_ready,
                    demand_validation_route=demand["route"],
                    demand_validation_status=demand["assessment"],
                    demand_validation_reason=demand["reason"],
                    demand_supporting_sources="|".join(demand["supporting_sources"]),
                    product_evidence_platforms=""))
                opportunity_row = opportunities[-1]
                opportunity_row.update(dict(
                    form_type=form.get("form_type") or qform.get("classification"),
                    solution_scope=form.get("solution_scope"),
                    solves_obstacle=form.get("solves_obstacle"),
                    fit_evidence=form.get("fit_evidence"),
                    compatibility_limits=form.get("compatibility_limits"),
                    exclusion_reason=(qform.get("exclusion_reason") or form.get("exclusion_reason")
                                      or (qseason.get("basis") if qseason.get("excluded") else None)),
                    seasonal_exclusion=bool(qseason.get("excluded")),
                    whole_pack_exclusion=qform.get("classification") == "whole_backpack",
                    mature_common_exclusion=mature_common_excluded,
                ))
            if strict:
                need_row["in_report"] = any(o["problem_id"] == pid and o["in_report"] for o in opportunities)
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
        signals = product_evidence(args.heat_evidence, window[1], lookup, dates, authors,
                                   materials, checked, strict, missing)
        by_problem = {}
        for need in needs:
            signal = signals.get(need["heat_key"], {})
            need["heat_level"] = signal.get("level", "pending")
            need["heat_platforms"] = "|".join(name for name, data in signal.get("platforms", {}).items()
                                              if any(data[k]["level"] in ("hot", "very_hot")
                                                     for k in ("spread", "resonance")))
            by_problem[need["problem_id"]] = "|".join(signal.get("product_evidence_platforms", []))
            need["product_evidence_platforms"] = by_problem[need["problem_id"]]
        for form in opportunities:
            form["product_evidence_platforms"] = by_problem[form["problem_id"]]
        covered_history = merged_aliases
        for pid in sorted(known_history):
            if pid not in covered_history:
                missing.append(dict(kind="historical_problem_not_reviewed", problem_id=pid, reasons="missing"))

        layers = build_layers(needs, opportunities)
        cards = research_cards(needs, opportunities)
        blockers = delivery_blockers(needs, opportunities)
        for b in blockers:
            missing.append(dict(kind="inconsistent_delivery", problem_id=b["problem_id"],
                                platform=None, id=b.get("id"), material=None, quote=None,
                                reasons=b["kind"]))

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
                   "product_evidence_ready", "product_evidence_platforms", "heat_key", "heat_level",
                   "heat_platforms", *count_people([]), "H1", "valid_evidence", "merge_conflicts"], needs)
        write_csv(out / "opportunities.csv",
                  ["form_id", "problem_id", "form", "opportunity_status", "market_due", "market_status",
                   "representative_asin", "purchaseable", "sales_basis", "reason", "next_check",
                   "evidence", "verified", "in_report", "form_type", "solution_scope",
                   "solves_obstacle", "fit_evidence", "compatibility_limits", "exclusion_reason",
                   "seasonal_exclusion", "whole_pack_exclusion", "mature_common_exclusion",
                   "product_evidence_ready", "product_evidence_platforms", "demand_validation_route",
                   "demand_validation_status", "demand_validation_reason", "demand_supporting_sources",
                   *CLAIMS, "H2_reason", "H3_reason", "H4_reason", "us_fit", "market_complete",
                   "query_complete", "traceable_reviews", "matching_reviews", "failed_reviews",
                   "solved_reviews", "incomplete_reviews", "initial_status", "requested_status",
                   "value_ready", "value_gaps", "high_value"], opportunities)
        write_jsonl(out / "participant-evidence.jsonl", participants)
        write_jsonl(out / "decisions.jsonl", decisions)
        (out / "product-evidence.json").write_text(json.dumps(signals, ensure_ascii=False, indent=2) + "\n",
                                                   encoding="utf-8")
        write_jsonl(out / "demand-validation.jsonl", [
            dict(problem_id=problem.get("problem_id"), form_id=form.get("id"),
                 **review_demand(form.get("demand_validation")))
            for problem in problems for form in (problem.get("forms") or [])
        ])
        write_jsonl(out / "changes.jsonl", changes)
        write_csv(out / "research-cards.csv",
                  ["problem_id", "form_id", "form", "main_line", "status", "basis", "doubt",
                   "first_check", "cheapest_check", "stop_condition"], cards)
        (out / "report-layers.json").write_text(json.dumps(layers, ensure_ascii=False, indent=2)
                                                + "\n", encoding="utf-8")
        write_csv(out / "missing-evidence.csv", ["kind", "problem_id", "platform", "id", "material",
                                                 "quote", "reasons"], [
            [m.get("kind"), m.get("problem_id"), m.get("platform"), m.get("id"), m.get("material"),
             m.get("quote"), m.get("reasons")] for m in missing])
        write_csv(out / "quality-issues.csv", ["kind", "problem_id", "field", "evidence_id", "detail"],
                  [dict(kind=i["kind"], problem_id=i["problem_id"], field=i.get("field"),
                        evidence_id=i.get("evidence_id"), detail=i["detail"])
                   for i in quality["issues"]])
        (out / "merged-review.json").write_text(json.dumps(review, ensure_ascii=False, indent=2)
                                                + "\n", encoding="utf-8")
        boards = save_boards(out, needs, opportunities, write_csv)
        due = [o for o in opportunities if o["market_due"]]
        complete = sum(o["market_complete"] for o in due)
        adjacent = [o for o in due if o["demand_validation_route"] == "adjacent"]
        summary = dict(
            review_digest=hashlib.sha256(args.review.read_bytes()).hexdigest(),
            reads_digest=hashlib.sha256(args.reads.read_bytes()).hexdigest() if args.reads else None,
            **boards, value_protocol=review.get("value_protocol") or "legacy",
            confirmed_needs=sum(n["need_status"] == "confirmed" for n in needs),
            merge_conflicts=sum(n["merge_conflicts"] for n in needs),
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
            scope_verified_forms=sum(1 for o in opportunities if o["verified"]),
            verified_opportunities=boards["high_value_forms"],
            layers=layers["counts"], destinations=destinations(needs, opportunities),
            delivery_ok=not blockers,
            delivery_blockers=[dict(kind=b["kind"], problem_id=b["problem_id"], id=b.get("id"))
                               for b in blockers],
            needs_product_evidence_ready=sum(1 for n in needs if n["product_evidence_ready"]),
            in_report_opportunities=sum(1 for o in opportunities if o["in_report"]),
            market_due=len(due), market_checked=complete,
            queries_complete=sum(o["query_complete"] for o in due),
            forms_with_traceable_reviews=sum(bool(o["traceable_reviews"]) for o in due),
            forms_with_matching_reviews=sum(bool(o["matching_reviews"]) for o in due),
            market_completion_rate=complete / len(due) if due else None,
            adjacent_due=len(adjacent), adjacent_checked=sum(o["market_complete"] for o in adjacent),
            cited_evidence=sum(n["valid_evidence"] for n in needs),
            quoted_evidence=sum(n["quoted_evidence"] for n in needs),
            heat_evaluated=sum(n["heat_key"] in signals for n in needs),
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
            changes=len(changes), posts_read=len(read_ids - {f"{p}:{i}" for p, i in comments}),
            materials_read=len(read_ids))
        registration = None
        if args.registry and args.run_id:
            registration = register_catalog(args.registry, args.run_id,
                                           fingerprint_of(needs, opportunities, review),
                                           dict(needs=needs, opportunities=opportunities,
                                                review=review, summary=summary))
            summary["registration"] = registration
        (out / "catalog-summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                                                  encoding="utf-8")
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
