#!/usr/bin/env python3
"""Verify Amazon US candidate ASINs against the use task before any sales display.

A query term that appears in a product title is not a task match. This script
checks each candidate against the demand's user, scene, object and function,
plus its Amazon category and key specifications, then assigns one of:
同形态 / 直接替代 / 相邻商品 / 匹配待核 / 剔除.

Only products that pass the match check contribute to the comparable sales
summary. Excluded products and their sales are reported separately so the
reason for removal stays auditable. When nothing matches, the searched scope is
returned explicitly instead of borrowing sales from irrelevant products.
"""
import argparse
import csv
import json
import re
from collections import Counter
from pathlib import Path

CODE_VERSION = "amazon_product_match/1.0"
MATCH_CLASSES = ("同形态", "直接替代", "相邻商品", "匹配待核", "剔除")
COMPARABLE_CLASSES = ("同形态", "直接替代")


def contains_any(text, needles):
    lowered = str(text or "").casefold()
    return [str(n) for n in (needles or []) if str(n).casefold() in lowered]


def search_hits_in(title, search_terms):
    """Record when a query word (e.g. 'pencil' in 'pencil grip') hits a title."""
    low = str(title or "").casefold()
    hits = []
    for term in search_terms or []:
        word = str(term).casefold()
        if word in low:
            hits.append(term)
            continue
        parts = [p for p in re.split(r"[^0-9a-z\u4e00-\u9fff]+", word) if len(p) >= 3]
        if parts and any(p in low for p in parts):
            hits.append(term)
    return hits


def supported(required_value, product_value, title):
    """Check whether a required specification has positive support, a counter example or no evidence."""
    req = str(required_value or "").casefold()
    spec = str(product_value or "").casefold()
    title_low = str(title or "").casefold()
    if not req:
        return "supported"
    req_tokens = [t for t in req.replace("/", " ").replace("-", " ").split() if len(t) > 1]
    if spec:
        hits = sum(1 for t in req_tokens if t in spec)
        if req in spec or (req_tokens and hits >= max(1, len(req_tokens) // 2)):
            return "supported"
        return "counter_example"
    if req in title_low or (req_tokens and all(t in title_low for t in req_tokens)):
        return "supported"
    return "not_stated"


def evaluate_product(demand, product, search_terms):
    title = product.get("title") or ""
    category = product.get("category") or ""
    specs = product.get("specs") or {}
    use = product.get("use") or ""
    obj = product.get("object") or ""
    search_hits = search_hits_in(title, search_terms)
    blocked_cats = contains_any(category, demand.get("blocked_categories"))
    blocked_uses = contains_any(" ".join([title, category, use]), demand.get("blocked_use_terms"))
    allowed_cats = contains_any(category, demand.get("allowed_categories"))
    target_use = demand.get("target_use")
    use_conflict = bool(target_use and use and str(target_use).casefold() not in str(use).casefold()
                        and str(use).casefold() not in str(target_use).casefold())
    target_object_hits = contains_any(" ".join([title, obj, str(specs)]), demand.get("target_object_terms"))
    if demand.get("target_object") and not target_object_hits and not allowed_cats:
        target_object_hits = contains_any(" ".join([title, obj]), [demand.get("target_object")])

    checks = {}
    for key, value in (demand.get("required_specs") or {}).items():
        product_value = specs.get(key, specs.get(key.replace("_", " ")))
        checks[key] = supported(value, product_value, title)
    spec_counter = [k for k, v in checks.items() if v == "counter_example"]
    spec_missing = [k for k, v in checks.items() if v == "not_stated"]

    sales = dict(
        units=product.get("units"),
        period=product.get("sales_period") or demand.get("sales_period"),
        basis=product.get("sales_basis") or demand.get("sales_basis"),
        source=product.get("sales_source") or demand.get("sales_source"),
    )

    def target_use_hit(text):
        return bool(target_use and str(target_use).casefold() in str(text).casefold())

    def verdict(match_class, reason, sales_included):
        return dict(
            asin=product.get("asin"), title=title, category=category, use=use,
            match_class=match_class, sales_included=sales_included,
            keyword_only_hit=bool(search_hits) and match_class == "剔除" and not target_use_hit(title),
            search_hits=search_hits, spec_checks=checks,
            match_reason=reason, sales=sales,
            evidence=product.get("evidence"),
        )

    if blocked_cats or blocked_uses or use_conflict:
        signals = []
        if blocked_cats:
            signals.append("类目命中排除范围：" + "/".join(blocked_cats))
        if blocked_uses:
            signals.append("用途命中排除范围：" + "/".join(blocked_uses))
        if use_conflict:
            signals.append(f"商品声明用途「{use}」与目标用途「{target_use}」不同")
        return verdict("剔除", "商品类型或用途明显不同：" + "；".join(signals)
                       + ("；仅标题关键词命中，不构成任务匹配" if search_hits else ""), False)
    if spec_counter:
        return verdict("剔除", "关键规格与目标使用条件冲突：" + ", ".join(spec_counter), False)
    if spec_missing:
        return verdict("匹配待核", "关键规格缺少证据：" + ", ".join(spec_missing), False)
    if demand.get("target_use") and not target_use_hit(" ".join([title, category, use, str(specs)])) \
            and not allowed_cats and not target_object_hits:
        return verdict("剔除", "缺少目标使用场景或对象证据，不能按关键词纳入", False)

    adjacent = contains_any(" ".join([title, str(product.get("match_hint") or "")]),
                            demand.get("adjacent_terms"))
    substitute = contains_any(" ".join([title, str(product.get("match_hint") or "")]),
                              demand.get("direct_substitute_terms"))
    if product.get("match_hint") == "adjacent" or adjacent:
        return verdict("相邻商品", "同场景对象但功能侧重不同，单列为相邻形态："
                       + "/".join(adjacent or ["adjacent"]), True)
    if product.get("match_hint") == "direct_substitute" or substitute:
        return verdict("直接替代", "形态不同但覆盖目标关键任务：" + "/".join(substitute or ["substitute"]), True)
    basis = []
    if target_use_hit(" ".join([title, category, use, str(specs)])):
        basis.append("用途与场景一致")
    if target_object_hits:
        basis.append("使用对象一致")
    if allowed_cats:
        basis.append("类目一致：" + "/".join(allowed_cats))
    if checks:
        basis.append("关键规格通过：" + ", ".join(sorted(checks)))
    return verdict("同形态", "同形态商品，依据：" + "；".join(basis or ["标题、类目与规格一致"]), True)


def audit(payload):
    demand = payload.get("demand") or {}
    products = payload.get("products") or []
    search_terms = demand.get("search_terms") or payload.get("search_terms") or []
    evaluated = [evaluate_product(demand, product, search_terms) for product in products]
    by_class = Counter(row["match_class"] for row in evaluated)
    included_by_class = {}
    for name in MATCH_CLASSES:
        rows = [r for r in evaluated if r["match_class"] == name and r["sales_included"]]
        included_by_class[name] = dict(
            count=len(rows),
            units=sum(r["sales"]["units"] or 0 for r in rows),
            asins=[r["asin"] for r in rows],
        )
    excluded = [r for r in evaluated if r["match_class"] == "剔除" or not r["sales_included"]]
    comparable = sum(included_by_class[c]["units"] for c in COMPARABLE_CLASSES)
    no_match = not any(r["sales_included"] for r in evaluated)
    return dict(
        code_version=CODE_VERSION,
        form_id=payload.get("form_id") or demand.get("form_id"),
        problem_id=payload.get("problem_id") or demand.get("problem_id"),
        demand={k: demand.get(k) for k in ("user", "usage_scene", "target_object", "task", "function",
                                           "target_use", "required_specs", "allowed_categories",
                                           "blocked_categories", "blocked_use_terms", "search_terms")},
        searched_scope=demand.get("searched_scope") or payload.get("searched_scope"),
        sales_period=demand.get("sales_period"), sales_basis=demand.get("sales_basis"),
        sales_source=demand.get("sales_source"),
        products=evaluated,
        by_class=dict(by_class),
        included_by_class=included_by_class,
        comparable_units=comparable,
        excluded_asins=[r["asin"] for r in excluded],
        excluded_units=sum(r["sales"]["units"] or 0 for r in excluded),
        no_matched_product=no_match,
        representative_asin=payload.get("representative_asin"),
        representative_rejected=bool(payload.get("representative_asin") and
                                     not any(r["asin"] == payload.get("representative_asin") and r["sales_included"]
                                             for r in evaluated)),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="JSON with demand and candidate products")
    parser.add_argument("--output", type=Path, help="write the full match audit as JSON")
    parser.add_argument("--csv", type=Path, help="write per-ASIN decisions as CSV")
    parser.add_argument("--enforce", action="store_true",
                        help="exit non-zero when the declared representative ASIN was rejected")
    args = parser.parse_args()
    try:
        payload = json.loads(args.input.read_text(encoding="utf-8-sig"))
        result = audit(payload)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if args.csv:
            args.csv.parent.mkdir(parents=True, exist_ok=True)
            header = ["asin", "title", "category", "match_class", "sales_included", "keyword_only_hit",
                      "match_reason", "spec_checks", "units", "sales_period", "sales_basis", "sales_source"]
            with args.csv.open("w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(header)
                for row in result["products"]:
                    writer.writerow([row["asin"], row["title"], row["category"], row["match_class"],
                                     row["sales_included"], row["keyword_only_hit"], row["match_reason"],
                                     json.dumps(row["spec_checks"], ensure_ascii=False),
                                     row["sales"]["units"], row["sales"]["period"],
                                     row["sales"]["basis"], row["sales"]["source"]])
        summary = {k: result[k] for k in ("problem_id", "by_class", "comparable_units",
                                          "excluded_asins", "excluded_units", "no_matched_product",
                                          "representative_rejected", "searched_scope")}
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        if args.enforce and result["representative_rejected"]:
            raise SystemExit(1)
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
