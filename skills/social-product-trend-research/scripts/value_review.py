"""Per-claim evidence checks and independent opportunity and heat outputs."""
from collections import Counter
from html import escape
from math import isfinite
from demand_evidence import nonempty
from demand_validation import audit_reviews

CLAIMS = ("H1", "H2", "H3", "H4")
STATES = ("supported", "mixed", "pending", "insufficient")


def query_complete(form, demand):
    """The checked flag means documented completion, even for verified zero sales."""
    units = form.get("sales_units")
    if not (form.get("market_status") == "verified" and form.get("market_due") is True
            and form.get("match_verified") is True and type(form.get("purchaseable")) is bool
            and type(units) in (int, float) and isfinite(units) and units >= 0
            and all(nonempty(form.get(k)) for k in ("representative_asin", "sales_basis",
                                                     "market_ref", "search_scope"))):
        return False
    route = demand["route"]
    if route not in ("direct", "adjacent") or demand["missing_checks"]:
        return False
    if route == "adjacent" and not all(nonempty(form.get(k)) for k in ("exact_gap", "adjacent_scope")):
        return False
    for key in ("amazon_reviews", "amazon_search", "google_trends"):
        check = demand["checks"][key]
        if check["status"] != "checked":
            return False
        if not (any(nonempty(r.get("source_ref")) for r in check.get("records", []))
                or (nonempty(check.get("empty_reason")) and nonempty(check.get("source_ref")))):
            return False
    return True


def claim_state(name, claim, valid):
    claim = claim or {}
    state = claim.get("status", "pending")
    if state not in STATES:
        raise ValueError(f"{name}: invalid hypothesis status {state}")
    pro, con = claim.get("support", []), claim.get("against", [])
    if not isinstance(pro, list) or not isinstance(con, list):
        raise ValueError(f"{name}: expected evidence ID lists")
    if state == "supported" and not (
            pro and set(pro + con) <= valid and not set(pro).intersection(con)
            and all(nonempty(claim.get(k)) for k in ("reason", "scope", "next_check"))
            and (not con or nonempty(claim.get("resolution"))) and not claim.get("veto")):
        return "pending"
    return state


def assess(problem, form, demand, valid_ids, original, eligible, quality_ok, conflicts, h1):
    """An explicit conclusion needs traceable sources. Counts cannot infer motivation."""
    claims = {"H1": problem.get("H1"), **{k: form.get(k) for k in CLAIMS[1:]}}
    states, gaps = {}, []
    reviews = audit_reviews(form, demand)
    market_ids = set(reviews["located"])
    for source, check in demand["checks"].items():
        if source == "amazon_reviews":
            continue
        if check.get("status") == "checked":
            for r in check.get("records", []):
                if nonempty(r.get("source_ref")):
                    market_ids.add(r["source_ref"])
    if nonempty(form.get("market_ref")):
        market_ids.add(form["market_ref"])
    valid = valid_ids | market_ids
    for name, claim in claims.items():
        state = h1 if name == "H1" else claim_state(name, claim, valid)
        if state != "supported":
            gaps.append(name)
        states[name] = state
    queried = query_complete(form, demand)
    market = (queried and bool(reviews["located"]) and not reviews["invalid"]
              and form.get("marketplace") in ("US", "Amazon US")
              and all(nonempty(form.get(k)) for k in ("variant", "selection_reason", "query", "task_match")))
    h2 = claims["H2"] or {}
    h3 = claims["H3"] or {}
    motives = {e.get("evidence_id") for e in problem["evidence"]
               if e.get("evidence_id") in valid_ids and e.get("role") == "firsthand"
               and (e.get("semantic") or {}).get("status") in ("checked", "corrected")
               and e.get("same_task") is True and e.get("intent_form_id") == form.get("id")
               and e.get("intent") in ("willing_to_pay", "paid_for_form")
               and nonempty(e.get("intent_quote")) and e["intent_quote"] in (e.get("quote") or "")}
    if states["H3"] == "supported" and not motives.intersection(h3["support"]):
        gaps.append("H3")
        states["H3"] = "pending"
    if states["H2"] == "supported" and not (
            reviews["failed"].intersection(h2["support"])
            and reviews["solved"].issubset(h2.get("against", []))
            and (demand["route"] != "adjacent" or nonempty(h2.get("transfer_limits")))):
        gaps.append("H2")
        states["H2"] = "pending"
    us = form.get("us_fit") or {}
    conditions = {
        "review": eligible and problem.get("need_status") == "confirmed",
        "original": original and not problem.get("comment_only"),
        "next_check": nonempty(form.get("next_check")),
        "quality": quality_ok,
        "conflict": not conflicts,
        "form_fit": form.get("scope") == "eligible" and form.get("fit_verified") is True and all(
            nonempty(form.get(k)) for k in ("id", "form", "solves_obstacle", "fit_evidence")),
        "us_fit": us.get("status") in ("direct", "transferable") and nonempty(us.get("basis"))
                  and us.get("ref") in valid,
        "market": market,
        "demand": demand["ready"],
        "net_improvement": all(nonempty((claims["H4"] or {}).get(k))
                               for k in ("baseline", "benefit", "burden", "test")),
    }
    gaps.extend(k for k, ok in conditions.items() if not ok)
    return dict(**states, query_complete=queried, traceable_reviews=len(reviews["located"]),
                matching_reviews=len(reviews["matched"]), failed_reviews=len(reviews["failed"]),
                solved_reviews=len(reviews["solved"]), incomplete_reviews=reviews["invalid"],
                market_complete=market, us_fit=us.get("status") or "pending",
                value_gaps="|".join(gaps), value_ready=not gaps)


GAPS = {"override": "改判依据", "H1": "问题重要性", "H2": "剩余缺口", "H3": "购买动机", "H4": "净改善",
        "original": "原帖或视频", "review": "需求评审", "form_fit": "形态适配",
        "us_fit": "美国适用性", "market": "商业核验", "quality": "证据与复核",
        "conflict": "合并分歧", "demand": "多源验证", "net_improvement": "改善对照",
        "next_check": "下一项验证"}


def action_of(row):
    """Research-card action: clarify the task, prioritise one check, or proceed."""
    gaps = [g for g in (row.get("value_gaps") or "").split("|") if g]
    if row.get("value_ready"):
        return "继续推进"
    if any(g in ("H1", "H2") for g in gaps):
        return "先澄清任务"
    return "优先补证"


def display(column, value):
    if column == "value_gaps" and value:
        return "、".join(GAPS.get(k, k) for k in value.split("|"))
    return str(value if value is not None and value != "" else "—")


def save_boards(out, needs, forms, write_csv):
    hot = [x for x in needs if x["heat_level"] in ("hot", "very_hot")
           and x["need_status"] == "confirmed"]
    hot.sort(key=lambda x: x["heat_level"] != "very_hot")
    high = [x for x in forms if x["high_value"]]
    scenes = {x["problem_id"]: x["main_line"] for x in needs}
    boards = [
        ("hot-needs", "热门需求", hot, {"problem_id": "需求", "main_line": "场景、任务与障碍",
         "firsthand_authors": "亲历账号", "known_threads": "已核串", "heat_level": "等级", "heat_platforms": "达标平台", "heat_key": "复算键"}),
        ("high-value", "高价值产品机会", high, {"problem_id": "需求", "form_id": "形态 ID",
         "form": "形态", "us_fit": "美国适用性", "demand_validation_route": "核验路径",
         "representative_asin": "代表 ASIN", "matching_reviews": "同任务评论", "H2_reason": "剩余缺口", "H3_reason": "购买理由",
         "H4_reason": "净改善依据", "next_check": "下一项验证"}),
        ("pending-forms", "待验证形态", [dict(x, action=action_of(x)) for x in forms
                                        if x["opportunity_status"] == "待验证"],
         {"problem_id": "需求", "form": "形态", "reason": "当前依据", "action": "行动建议",
          "traceable_reviews": "可复核评论", "value_gaps": "未通过项",
          "next_check": "下一项验证"}),
        ("excluded-forms", "暂不推进", [x for x in forms if x["opportunity_status"] == "暂不推进"],
         {"problem_id": "需求", "form": "形态", "exclusion_reason": "排除依据", "reason": "评审理由"}),
    ]
    page = ['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>需求与形态评审</title>',
            '<style>body{font:15px/1.65 system-ui;margin:4%;color:#16334b}table{border-collapse:collapse}'
            'td,th{padding:8px;border:1px solid #cad8de;text-align:left}th{background:#edf5f6}'
            'h2{color:#07685d}td{overflow-wrap:anywhere}</style><h1>需求与形态评审</h1>',
            '<p>热度按问题复算，机会按形态核验。缺证据时榜单可为空。逐项证据见 merged-review.json。</p>']
    for slug, title, rows, columns in boards:
        if slug != "hot-needs":
            columns = {"main_line": "场景、任务与障碍", **columns}
            rows = [dict(r, main_line=scenes[r["problem_id"]]) for r in rows]
        write_csv(out / (slug + ".csv"), list(columns), rows)
        page.append(f"<h2>{title} · {len(rows)}</h2>")
        if not rows:
            page.append("<p>本次没有符合条件的记录。</p>")
        if rows:
            page.append("<table><tr>" + "".join(f"<th>{v}</th>" for v in columns.values()) + "</tr>")
            for row in rows:
                page.append("<tr>" + "".join("<td>" + escape(display(k, row.get(k))) + "</td>"
                                            for k in columns) + "</tr>")
            page.append("</table>")
    (out / "boards.html").write_text("\n".join(page) + "</html>", encoding="utf-8")
    return dict(hot_needs=len(hot), high_value_forms=len(high),
                high_value_problems=len({x["problem_id"] for x in high}),
                hypothesis_counts={key: dict(Counter(r[key] for r in (needs if key == "H1" else forms)))
                                   for key in CLAIMS})
