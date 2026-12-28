#!/usr/bin/env python3
"""Audit review records for the five report quality rules and render the main table.

The audit separates four checks that must never replace one another:

1. Quote fidelity: does the citation appear in the frozen source text?
2. Chinese intent: does the Chinese summary say who does what, to which object,
   under which constraint, in the same sense as the original wording?
3. Single row readability: can a reviewer read only one visible row of the main
   table (without candidate id, form column or details) and still understand the
   usage scene, object, task and concrete obstacle?
4. Scope exclusions: whole backpacks and season-dependent product directions are
   excluded at the product direction level, while the real need stays archived.

The script is offline and uses only the Python standard library. Existing review
records without the new fields remain valid; missing fields are reported as
quality issues rather than silently changing the existing vote verdicts.
"""
import argparse
import csv
import html
import json
import re
import unicodedata
from collections import Counter
from pathlib import Path

from demand_evidence import find_visual, visual_lookup, merge_problems

CODE_VERSION = "report_quality/1.1"

MAIN_ROW_COLUMNS = (
    "usage_scene", "target_object", "task", "obstacle", "main_line",
    "prototype_status", "feedback_request", "market_supply", "market_evidence",
    "exclusion_reason", "unverified",
)
REQUIRED_MAIN_FIELDS = ("usage_scene", "target_object", "task", "obstacle")
UNSUPPORTED_MARKET_PATTERNS = (
    "市场无同类", "没有同类成品", "市面上没有", "无同类产品", "市场空白",
)
HYPOTHESIS_MARKERS = ("形态假设", "拟议形态", "假设方案", "可调张力", "可考虑加")

# Idiom / polysemy rules: the same English word can express two different intents.
# Quote intent and Chinese summary intent are checked separately so that a literal
# quote match never masks a mistranslation.
INTENT_RULES = (
    dict(
        id="invest_equipment_spend",
        expected="equipment_spend",
        source_patterns=(
            r"invest\s+in\s+(?:my\s+|good\s+|quality\s+|durable\s+|decent\s+|the\s+right\s+)?"
            r"(?:equipment|tools?|gear|shears?|supplies|brushes?)",
            r"worth\s+investing\s+in\s+(?:equipment|tools?|gear|shears?)",
        ),
        summary_terms=("多花钱", "愿意投入", "耐用", "可靠", "设备", "工具", "直剪", "牙剪"),
        mismatch_terms=("值得投资", "投资标的", "股权投资", "买入股票", "买入公司股权", "股票投资", "投资机会"),
        correct_example="愿意多花钱买耐用可靠的宠物美容直剪和牙剪",
    ),
    dict(
        id="invest_equity",
        expected="equity_investment",
        source_patterns=(
            r"invest\s+in\s+(?:a\s+|the\s+|this\s+)?(?:company|stock|shares|equity|startup|fund|business)",
            r"buy\s+(?:company\s+)?(?:stock|shares|equity)",
        ),
        summary_terms=("股权", "股票", "股份", "买入公司", "投资标的", "公司股权"),
        mismatch_terms=("多花钱买", "耐用工具", "买设备", "买直剪"),
        correct_example="询问是否值得买入某公司股权",
    ),
)

WHOLE_PACK_TERMS = ("整包", "整只背包", "完整背包", "重新设计整包", "whole backpack", "whole pack")
ATTACHMENT_TERMS = ("外挂", "快取袋", "肩带袋", "肩带", "分隔件", "内胆", "隔板", "修补", "patch", "add-on", "addon", "divider")
SEASON_WORDS = ("冬", "夏", "春", "秋", "winter", "summer", "spring", "autumn", "fall", "snow", "cold", "holiday", "season")


def key_of(text):
    text = unicodedata.normalize("NFKC", str(text or "")).casefold()
    return "".join(c for c in text if c.isalnum())


def read_jsonl(path):
    rows = []
    with Path(path).open(encoding="utf-8-sig") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def quote_present(quote, texts):
    needle = key_of(quote)
    return bool(needle) and any(needle in key_of(text) for text in texts)


def tokens(text):
    """Split mixed Chinese/English text into comparable lowercase pieces."""
    return [p for p in re.split(r"[^0-9a-z\u4e00-\u9fff]+", str(text or "").casefold()) if p]


def contains_any(text, needles):
    lowered = str(text or "").casefold()
    return any(str(n).casefold() in lowered for n in needles if n)


def issue(kind, problem_id, detail, field=None, evidence_id=None):
    row = dict(kind=kind, problem_id=problem_id, detail=detail, field=field)
    row["evidence_id"] = evidence_id
    return row


# ---------------------------------------------------------------------------
# 2. Chinese semantic accuracy
# ---------------------------------------------------------------------------

def detect_quote_intent(text):
    for rule in INTENT_RULES:
        for pattern in rule["source_patterns"]:
            if re.search(pattern, str(text or ""), re.IGNORECASE):
                return rule["expected"], rule["id"]
    return "unspecified", None


def detect_summary_intent(text):
    scores = {}
    for rule in INTENT_RULES:
        scores[rule["expected"]] = sum(1 for term in rule["summary_terms"] if term in str(text or ""))
    best = max(scores, key=lambda k: scores[k])
    return (best, scores[best]) if scores[best] > 0 else ("unspecified", 0)


def check_semantic_evidence(item, problem_id, quote_lookup=None, quote_dates=None):
    """Check citation fidelity and Chinese intent separately for one evidence item."""
    quote = item.get("quote") or ""
    summary = item.get("summary") or ""
    semantic = item.get("semantic") or {}
    if semantic.get("summary"):
        summary = semantic["summary"]
    context = " ".join(str(item.get(k) or "") for k in ("context", "title", "body"))
    if semantic.get("context"):
        context += " " + str(semantic["context"])
    declared = semantic.get("intent") or item.get("intent")
    source_text = quote_lookup.get((item.get("platform"), str(item.get("id")))) if quote_lookup else None

    issues = []
    quote_found = None
    if quote_lookup is not None:
        quote_found = bool(quote.strip()) and (source_text is not None) and quote_present(quote, source_text)
        if quote.strip() and not quote_found:
            if source_text is None:
                issues.append(issue("evidence_not_in_snapshot", problem_id,
                                    "引文对应的样本不在冻结快照中", evidence_id=item.get("id")))
            else:
                issues.append(issue("quote_not_found", problem_id,
                                    "引文无法在原文连续找到", evidence_id=item.get("id")))

    quote_intent, rule_id = detect_quote_intent(" ".join([quote, context]))
    summary_intent, summary_score = detect_summary_intent(summary)
    mismatches = [rule for rule in INTENT_RULES if rule["id"] == rule_id]
    for rule in mismatches:
        if contains_any(summary, rule["mismatch_terms"]):
            issues.append(issue("semantic_mismatch", problem_id,
                                f"原文为 {rule['expected']}，中文归纳出现相反意图词：{rule['correct_example']}",
                                field="summary", evidence_id=item.get("id")))
    if quote_intent != "unspecified" and summary_intent != "unspecified" and quote_intent != summary_intent:
        issues.append(issue("semantic_intent_conflict", problem_id,
                            f"原文意图 {quote_intent} 与中文归纳 {summary_intent} 不一致",
                            field="summary", evidence_id=item.get("id")))

    hypothesis_terms = [t for t in HYPOTHESIS_MARKERS if t in summary]
    if hypothesis_terms and quote and not contains_any(quote, hypothesis_terms):
        issues.append(issue("hypothesis_in_summary", problem_id,
                            "分析者形态假设混入原帖归纳，应单列为形态假设",
                            field="summary", evidence_id=item.get("id")))

    status = semantic.get("status") or item.get("semantic_status")
    if status == "pending" or declared == "pending":
        status = "pending"
        issues.append(issue("semantic_pending", problem_id,
                            "评审对原帖意图有分歧或证据不足，标为语义待核",
                            field="summary", evidence_id=item.get("id")))
    elif any(i["kind"] in ("semantic_mismatch", "semantic_intent_conflict") for i in issues):
        status = "mismatch"
    elif status == "corrected" or semantic.get("rewrite_reason"):
        status = "corrected"
    elif summary or quote_intent != "unspecified":
        status = "checked"

    return dict(
        evidence_id=item.get("id"), platform=item.get("platform"),
        quote=quote, summary=summary, context=context, intent=declared or quote_intent,
        quote_intent=quote_intent, summary_intent=summary_intent,
        quote_found=quote_found, status=status,
        rewrite_reason=semantic.get("rewrite_reason") or item.get("rewrite_reason"),
        source=semantic.get("source") or item.get("source_url") or item.get("source"),
        sample_id=semantic.get("sample_id") or item.get("sample_id") or item.get("id"),
        issues=issues,
    )


def build_lookup(snapshot_dir):
    lookup, dates = {}, {}
    if not snapshot_dir:
        return None, dates
    for name in ("ready.jsonl", "comments.jsonl", "supplemental.jsonl"):
        path = Path(snapshot_dir) / name
        if not path.exists():
            continue
        for row in read_jsonl(path):
            key = (row.get("platform"), str(row.get("id")))
            texts = lookup.setdefault(key, [])
            texts.append(row.get("text") or " ".join(str(row.get(k) or "") for k in ("title", "body")))
            texts.extend(row.get("also_seen_texts") or [])
            dates[key] = row.get("published_at")
    return lookup, dates


# ---------------------------------------------------------------------------
# 3. Single row readability
# ---------------------------------------------------------------------------

def main_line_text(problem):
    scene = str(problem.get("usage_scene") or "待核：使用场景").strip()
    obj = str(problem.get("target_object") or "待核：使用对象").strip()
    task = str(problem.get("task") or "待核：任务").strip()
    obstacle = str(problem.get("obstacle") or "待核：实际卡点").strip()
    return f"场景与对象：{scene} / {obj}；任务：{task}；卡点：{obstacle}"


def check_main_row(problem):
    pid = problem.get("problem_id")
    missing = [f for f in REQUIRED_MAIN_FIELDS if not str(problem.get(f) or "").strip()]
    issues = []
    if missing:
        issues.append(issue("main_row_missing", pid,
                            "主表可见区域缺少场景、对象、任务或卡点：" + ", ".join(missing),
                            field=",".join(missing)))
    supply = str(problem.get("market_supply") or "")
    market_evidence = problem.get("market_evidence")
    if contains_any(supply, UNSUPPORTED_MARKET_PATTERNS) and not market_evidence:
        issues.append(issue("unsupported_market_claim", pid,
                            "市场供给结论缺少原帖或商品回执，不能写「市场无同类成品」",
                            field="market_supply"))
    fields = {name: problem.get(name) for name in MAIN_ROW_COLUMNS if name != "main_line"}
    fields["main_line"] = main_line_text(problem)
    return dict(readable=not missing, missing=missing, main_line=fields["main_line"],
                fields=fields, issues=issues)


def html_table(needs_rows, hide=("problem_id", "forms", "details")):
    """Render CSV-equivalent needs into a main table where one row stands alone.

    The scene/object, task and obstacle are shown in one visible cell on separate
    lines; prototype, exclusion reason and market conclusion stay in their own
    cells. Candidate id, forms and detail columns are omitted by default so the
    readability acceptance check can inspect only the visible row.
    """
    hidden = set(hide or ())
    columns = [("main_line", "场景与对象 / 任务 / 卡点"),
               ("prototype_status", "原型状态"), ("feedback_request", "征求反馈"),
               ("market_supply", "市场供给"), ("exclusion_reason", "排除理由"),
               ("unverified", "待核项")]
    if "problem_id" not in hidden:
        columns.insert(0, ("problem_id", "需求 ID"))
    if "forms" not in hidden:
        columns.append(("forms", "形态"))
    if "details" not in hidden:
        columns.append(("details", "详情"))
    out = ["<table><thead><tr>"]
    for _, label in columns:
        out.append(f"<th>{html.escape(label)}</th>")
    out.append("</tr></thead><tbody>")
    for row in needs_rows:
        out.append("<tr>")
        for key, _ in columns:
            nested = row.get("fields") or row.get("main_row_fields") or {}
            value = row.get(key) or nested.get(key) or ""
            if key == "main_line" and isinstance(value, str):
                cells = [html.escape(part.strip()) for part in value.split("；") if part.strip()]
                rendered = "<br>".join(cells)
            else:
                rendered = html.escape(str(value))
            out.append(f"<td>{rendered}</td>")
        out.append("</tr>")
    out.append("</tbody></table>")
    return "\n".join(out)


# ---------------------------------------------------------------------------
# 4. Backpack scope: whole pack excluded, evidenced attachment held
# ---------------------------------------------------------------------------

def form_classification(form, context=""):
    label = str(form.get("form") or form.get("description") or "")
    explicit = form.get("form_type") or form.get("solution_scope")
    text = " ".join([label, str(explicit or "")])
    if (explicit == "mature_common_same_form" or form.get("solution_scope") == "mature_common_same_form"
            or re.search(r"(?:雨伞|自动伞|折叠伞|整伞|抗风复位伞|^umbrellas?|\b(?:compact |automatic |folding |rain )umbrellas?)$",
                         label.strip(), re.IGNORECASE)):
        return "mature_common_same_form"
    if contains_any(text, WHOLE_PACK_TERMS) or form.get("solution_scope") == "whole_pack_redesign":
        return "whole_backpack"
    pack_context = contains_any(text + " " + context, ("背包", "包内", "肩带", "背负", "backpack"))
    if (explicit == "non_whole_part" or (pack_context and contains_any(text, ATTACHMENT_TERMS))
            or form.get("solution_scope") in (
                "attachment", "internal_divider", "repair_patch")):
        return "non_whole_part"
    return "unspecified"


def check_forms(problem):
    pid = problem.get("problem_id")
    issues = []
    results = []
    for form in problem.get("forms") or []:
        classification = form_classification(form, main_line_text(problem))
        status = form.get("opportunity_status") or form.get("status")
        reason = form.get("reason") or ""
        item = dict(form_id=form.get("id"), form=form.get("form") or form.get("description"),
                    classification=classification, opportunity_status=status,
                    solves_obstacle=form.get("solves_obstacle"), fit_evidence=form.get("fit_evidence"),
                    compatibility_limits=form.get("compatibility_limits"), reason=reason,
                    excluded=False, held=False, issues=[])
        if classification == "mature_common_same_form":
            item["excluded"] = True
            item["exclusion_reason"] = "成熟通用品同形态开发排除"
            if status != "暂不推进":
                item["issues"].append(issue("mature_common_same_form_not_excluded", pid,
                                            item["exclusion_reason"], field="opportunity_status"))
        elif classification == "whole_backpack":
            item["excluded"] = True
            item["exclusion_reason"] = ("整包形态排除：完整背包需适配不同身形与背负需求，"
                                        "多型号设计、打样和备货超出当前成本限制")
            if status == "优先研究":
                item["issues"].append(issue("whole_pack_not_excluded", pid,
                                            "整包方案不得列为优先研究", field="opportunity_status"))
            if status != "暂不推进" and not reason:
                item["issues"].append(issue("whole_pack_reason_missing", pid,
                                            "整包排除需写明范围依据", field="reason"))
        elif classification == "non_whole_part":
            item["held"] = True
            missing = [f for f in ("solves_obstacle", "fit_evidence", "compatibility_limits")
                       if not form.get(f)]
            if missing:
                item["issues"].append(issue("attachment_evidence_missing", pid,
                                            "非整包形态保留待验证，需记录具体卡点、适配方式与待核限制："
                                            + ", ".join(missing),
                                            field=",".join(missing)))
            if status == "优先研究" and missing:
                item["issues"].append(issue("attachment_unverified_priority", pid,
                                            "适配限制未核实的非整包形态不得进入优先研究",
                                            field="opportunity_status"))
        elif status == "优先研究" and contains_any(str(form.get("form") or ""), ("背包", "backpack")):
            item["issues"].append(issue("backpack_scope_unclassified", pid,
                                        "背包相关形态须明确判为整包排除或有依据的非整包方案",
                                        field="form_type"))
        issues.extend(item["issues"])
        results.append(item)
    return results, issues


# ---------------------------------------------------------------------------
# 5. Seasonality scope
# ---------------------------------------------------------------------------

def check_seasonality(problem):
    pid = problem.get("problem_id")
    season = problem.get("seasonality") or {}
    if not season and not problem.get("seasonal_exclusion"):
        return dict(excluded=False, status="not_applicable", season=None,
                    use_condition=None, post_time_coincidental=None,
                    final_form_primary_use=None, off_season_evidence=None,
                    basis="未标注季节条件", issues=[])
    issues = []
    name = season.get("season")
    use_condition = season.get("use_condition")
    coincidental = bool(season.get("post_time_coincidental"))
    primary_use = season.get("final_form_primary_use") or ""
    off_season = season.get("off_season_evidence") or []
    if isinstance(off_season, (str, dict)):
        off_season = [off_season]
    assumption_only = bool(season.get("assumption_only"))
    location_disclosed = bool(season.get("location_disclosed"))
    if off_season and assumption_only:
        off_season = []
    if off_season and not location_disclosed and season.get("off_season_source") is None:
        # A guess about a year-round cold market without a location or source is not evidence.
        if all(isinstance(e, dict) and e.get("source") for e in off_season):
            pass
        elif all(isinstance(e, str) and ("假设" in e or "推定" in e) for e in off_season):
            off_season = []
            assumption_only = True

    season_dependent = bool(
        use_condition and (
            season.get("season_dependent_product") is True
            or contains_any(primary_use, [name] if name else SEASON_WORDS)
            or contains_any(str(problem.get("obstacle") or ""), [name] if name else SEASON_WORDS)
        )
    )
    excluded = season_dependent and not off_season
    status = "excluded" if excluded else ("off_season_review" if off_season else "not_season_dependent")
    basis = ""
    if excluded:
        basis = (f"季节性排除：核心需求与最终形态主要用途依赖{name or '特定季节'}"
                 + ("" if location_disclosed else "；原帖未披露露营地点或常住地，不能推定常年低温市场"))
    elif off_season:
        basis = "有独立非该季节用途证据，按该用途单独复核"
    elif coincidental and not use_condition:
        basis = "季节仅为发帖时间，非使用条件，不作季节性排除"
    else:
        basis = "核心需求或使用场景不构成季节依赖"
    if assumption_only and not excluded:
        issues.append(issue("seasonal_assumption_only", pid,
                            "仅凭假设补出全年用途或推定常年低温人群，不能作为保留依据",
                            field="seasonality.off_season_evidence"))
    return dict(excluded=excluded, status=status, season=name,
                use_condition=use_condition, post_time_coincidental=coincidental,
                final_form_primary_use=primary_use, off_season_evidence=off_season,
                location_disclosed=location_disclosed, assumption_only=assumption_only,
                basis=basis, issues=issues)


# ---------------------------------------------------------------------------
# Combined audit and CSV / HTML export
# ---------------------------------------------------------------------------

def audit(review, snapshot_dir=None):
    lookup, _ = build_lookup(snapshot_dir)
    problems = merge_problems(review.get("problems") or [])
    visuals = visual_lookup(snapshot_dir)
    details, all_issues = [], []
    semantic_counts = Counter()
    for problem in problems:
        pid = problem.get("problem_id")
        sem = []
        for item in problem.get("evidence") or []:
            if item.get("type") == "visual":
                found = find_visual(item, visuals)
                sem.append(dict(evidence_id=item.get("id"), status="checked" if found else "pending",
                                issues=[] if found else [issue("visual_unverified", pid,
                                    "画面版本、时间范围或复核记录缺失", evidence_id=item.get("id"))]))
            elif item.get("type") not in ("inference", "hypothesis"):
                sem.append(check_semantic_evidence(item, pid, lookup))
        statuses = Counter(s["status"] for s in sem)
        semantic_counts["checked"] += statuses["checked"] + statuses["corrected"] + statuses["mismatch"]
        semantic_counts["corrected"] += statuses["corrected"]
        semantic_counts["mismatch"] += statuses["mismatch"]
        semantic_counts["pending"] += statuses["pending"]
        row = check_main_row(problem)
        forms, form_issues = check_forms(problem)
        season = check_seasonality(problem)
        issues = row["issues"] + form_issues + season["issues"]
        for entry in sem:
            issues.extend(entry["issues"])
        all_issues.extend(issues)
        details.append(dict(
            problem_id=pid, need_status=problem.get("need_status"),
            final_decision=problem.get("final_decision"),
            main_line=row["main_line"], main_row_readable=row["readable"],
            main_row_fields=row["fields"],
            semantic=sem,
            semantic_counts=dict(checked=sum(statuses[k] for k in ("checked", "corrected", "mismatch")),
                                 mismatch=statuses["mismatch"], corrected=statuses["corrected"],
                                 pending=statuses["pending"]),
            forms=forms,
            whole_pack_excluded=any(f["classification"] == "whole_backpack" for f in forms),
            attachment_held=any(f["held"] for f in forms),
            seasonality=season,
            issues=issues,
        ))
    blocking = [i for i in all_issues if i["kind"] not in ("semantic_pending",)]
    summary = dict(
        code_version=CODE_VERSION,
        problems=len(problems),
        main_rows_readable=sum(1 for d in details if d["main_row_readable"]),
        semantic_checked=semantic_counts["checked"],
        semantic_mismatch=semantic_counts["mismatch"],
        semantic_mismatch_or_corrected=semantic_counts["mismatch"] + semantic_counts["corrected"],
        semantic_corrected=semantic_counts["corrected"],
        semantic_pending=semantic_counts["pending"],
        whole_pack_excluded_forms=sum(1 for d in details for f in d["forms"]
                                      if f["classification"] == "whole_backpack"),
        mature_common_excluded_forms=sum(1 for d in details for f in d["forms"]
                                         if f["classification"] == "mature_common_same_form"),
        attachment_held_forms=sum(1 for d in details for f in d["forms"] if f["held"]),
        seasonal_excluded_problems=sum(1 for d in details if d["seasonality"]["excluded"]),
        issues=len(all_issues), blocking_issues=len(blocking),
        by_kind=dict(Counter(i["kind"] for i in all_issues)),
    )
    return dict(summary=summary, problems=details, issues=all_issues)


def write_csv(path, header, rows):
    with Path(path).open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        for row in rows:
            values = [row.get(column, "") for column in header]
            writer.writerow(["'" + str(v) if isinstance(v, str) and v[:1] in ("=", "-", "+", "@") else v
                             for v in values])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--snapshot-dir", type=Path)
    parser.add_argument("--output", type=Path, help="write the full JSON audit here")
    parser.add_argument("--issues-csv", type=Path, help="write the issue list as CSV")
    parser.add_argument("--html", type=Path, help="render the visible main table as HTML")
    parser.add_argument("--enforce", action="store_true", help="exit non-zero on blocking issues")
    args = parser.parse_args()
    try:
        review = json.loads(args.review.read_text(encoding="utf-8-sig"))
        result = audit(review, args.snapshot_dir)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if args.issues_csv:
            args.issues_csv.parent.mkdir(parents=True, exist_ok=True)
            write_csv(args.issues_csv,
                      ["kind", "problem_id", "field", "evidence_id", "detail"],
                      [dict(kind=i["kind"], problem_id=i["problem_id"], field=i.get("field"),
                            evidence_id=i.get("evidence_id"), detail=i["detail"])
                       for i in result["issues"]])
        if args.html:
            args.html.parent.mkdir(parents=True, exist_ok=True)
            args.html.write_text("<!doctype html><html lang='zh-CN'><meta charset='utf-8'>"
                                 "<body>" + html_table(result["problems"]) + "</body></html>\n",
                                 encoding="utf-8")
        print(json.dumps(result["summary"], ensure_ascii=False, indent=2))
        if args.enforce and result["summary"]["blocking_issues"]:
            raise SystemExit(1)
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
