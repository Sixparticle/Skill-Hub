"""Render a normalized TikTok Shop research record as an offline HTML report."""

import argparse
import base64
import json
from html import escape
from pathlib import Path
from string import Template
from urllib.parse import urlsplit

from parse_anchors import digit_id, shop_resource


TEMPLATE = Path(__file__).resolve().parents[1] / "assets" / "report-template.html"
RECHECK_SUMMARIES = {
    "recovered": "首个接口没读到，换来源已找到挂车",
    "absent": "确实没挂车（本次核验范围）",
    "uncertain": "暂时无法确认挂车",
}
CHECK_RESULTS = {
    "found": "取得商品挂车",
    "empty": "挂车字段为空",
    "field_missing": "响应缺少挂车字段",
    "unreadable": "有锚点记录，未读到商品 ID",
    "request_failed": "查询失败",
    "identity_unverified": "响应视频 ID 未核对",
    "product_visible": "原生购物视图显示具体商品卡",
    "verified_absent": "原生购物视图确认未挂商品",
}


def text(value):
    return "—" if value is None else escape(str(value), quote=True)


def number(value, unit=""):
    if type(value) in (int, float):
        return f"{value:,}{unit}"
    return value


def paragraph(value, css=""):
    return f'<p class="{css}">{text(value)}</p>' if value else ""


def http_url(value):
    if not isinstance(value, str) or any(char.isspace() for char in value):
        return None
    try:
        url = urlsplit(value)
        if url.scheme in ("https", "http") and url.hostname and not url.username:
            return url
    except ValueError:
        pass
    return None


def link(label, url):
    if http_url(url):
        return f'<a href="{text(url)}">{text(label)}</a>'
    return text(label)


def id_match(first, *rest):
    return isinstance(first, str) and digit_id(first) == first and all(first == value for value in rest)


def has_matching_url(item, resource, market):
    if not item.get("url"):
        return True
    resource_id, url_market = shop_resource(item["url"], resource)
    return resource_id is not None and resource_id == item.get("id") and url_market in (None, market)


def review_anchor_checks(data, checks):
    if not checks:
        return None, []
    primary, *alternates = checks
    video_id = data["video"]["id"]
    if primary.get("result") == "found" and id_match(video_id, primary.get("video_id")):
        return None, []

    market = data["market"]
    product_sets = set()
    matches = []
    product_visible = False
    verified_absent = False
    for observation in alternates:
        source = observation.get("provider")
        if not source or source == primary.get("provider") or not id_match(video_id, observation.get("video_id")):
            continue
        if observation.get("market") not in (None, market):
            continue
        if observation.get("result") == "found":
            records = [
                anchor for anchor in observation.get("anchors", [])
                if id_match(anchor.get("product_id")) and anchor.get("market") in (None, market)
            ]
            if records:
                product_sets.add(frozenset(anchor["product_id"] for anchor in records))
                matches.extend(records)
        if source == "tiktok" and observation.get("market") == market and observation.get("checked_at"):
            product_visible = product_visible or observation.get("result") == "product_visible"
            verified_absent = verified_absent or observation.get("result") == "verified_absent"

    if (product_sets or product_visible) and len(product_sets) <= 1 and not verified_absent:
        return "recovered", matches
    if verified_absent and not (product_sets or product_visible):
        return "absent", []
    return "uncertain", []


def rechecked_anchor(anchor, records):
    if not anchor:
        return None
    matching = [record for record in records if id_match(anchor.get("product_id"), record["product_id"])]
    if not matching:
        return None
    sellers = {record["seller_id"] for record in matching if id_match(record.get("seller_id"))}
    seller = anchor.get("seller_id")
    return {**anchor, "seller_id": seller if sellers == {seller} else None}


def verification_status(data):
    anchor = data.get("anchor") or {}
    product = data.get("product") or {}
    seller = data.get("seller") or {}
    market = data["market"]
    product_id = anchor.get("product_id")
    seller_id = anchor.get("seller_id")
    matched_product = (
        id_match(product_id, product.get("id"))
        and product.get("market") == market
        and has_matching_url(product, "pdp", market)
    )
    if not matched_product:
        return "pending", "挂车商品与卖家待核实"
    if (
        id_match(seller_id, product.get("seller_id"), seller.get("id"))
        and seller.get("market") == market
        and has_matching_url(seller, "store", market)
    ):
        return "verified", "挂车商品与卖家已核对"
    return "product", "商品已核对，卖家待核实"


def facts(fields):
    pairs = []
    for label, value in fields:
        if value is not None and value != "":
            pairs.append(f'<div><dt>{text(label)}</dt><dd>{text(value)}</dd></div>')
    return f'<dl class="facts number">{"".join(pairs)}</dl>' if pairs else ""


def table(title, headers, rows, *, collapsible=False):
    cells = "".join(f'<th scope="col">{text(header)}</th>' for header in headers)
    table_rows = []
    for values, focus in rows:
        row_class = ' class="focus-row"' if focus else ""
        row = "".join(f"<td>{value}</td>" for value in values)
        table_rows.append(f"<tr{row_class}>{row}</tr>")
    markup = (
        f'<div class="table-scroll" role="region" aria-label="{text(title)}" tabindex="0">'
        f'<table><caption class="visually-hidden">{text(title)}</caption>'
        f'<thead><tr>{cells}</tr></thead><tbody>{"".join(table_rows)}</tbody></table></div>'
    )
    if collapsible:
        return f"<details><summary>{text(title)}</summary>{markup}</details>"
    return markup


def embedded_image(value, alt, base):
    candidate = (base / value).resolve()
    if Path(value).is_absolute() or not candidate.is_relative_to(base):
        raise ValueError(f"Image must be relative to the report data folder: {value}")
    content = candidate.read_bytes()
    if content.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    elif content.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        mime = "image/webp"
    else:
        raise ValueError(f"Expected a JPEG, PNG, or WebP image: {value}")
    blob = base64.b64encode(content).decode("ascii")
    return f'<img src="data:{mime};base64,{blob}" alt="{text(alt)}">'


def render_selection(data):
    selection = data.get("selection") or {}
    review_mode = data["mode"] == "video"
    default = "按指定视频进行复查。" if review_mode else "当前可用样本范围见下方。"
    pieces = [paragraph(selection.get("summary") or default)]
    cohort_size = selection.get("cohort_size")
    rank = selection.get("target_rank")
    threshold = selection.get("threshold_percent")
    rank_label = f"第 {rank} / {cohort_size} 名" if rank is not None and cohort_size else None
    fields = [(step["label"], number(step["count"])) for step in selection.get("steps", [])]
    fields += [
        ("同组样本", number(cohort_size, " 条")),
        ("目标排名", rank_label),
        ("筛选线", f"样本内前 {threshold}%" if threshold is not None else None),
    ]
    pieces.append(facts(fields))
    if selection.get("keywords"):
        pieces.append(paragraph("检索词为 " + " · ".join(selection["keywords"]), "note"))
    pieces.append(paragraph(selection.get("cohort"), "note"))
    rows = [
        ((
            text(row.get("rank")), link(row.get("label") or row["id"], row.get("url")),
            text(number(row.get("age_days"), " 天")), text(number(row.get("views"))),
        ), row["id"] == data["video"]["id"])
        for row in selection.get("rows", [])
    ]
    if rows:
        pieces.append(table("同组视频对比", ["名次", "视频", "发布时长", "搜索快照播放量"], rows, collapsible=True))
    pieces.append(paragraph(selection.get("note"), "note"))
    return "".join(pieces)


def render_content(video, base):
    metrics = video.get("metrics") or {}
    fields = [(label, number(metrics.get(key))) for key, label in (
        ("views", "播放"), ("likes", "点赞"), ("comments", "评论"),
        ("shares", "分享"), ("saves", "收藏"),
    )]
    fields += [
        ("发布时间", video.get("published_at")),
        ("复查时已发布", number(video.get("age_days"), " 天")),
        ("视频时长", number(video.get("duration_seconds"), " 秒")),
        ("详情快照", video.get("detail_snapshot")),
    ]
    cards = []
    for moment in video.get("moments", []):
        when = number(moment.get("time_seconds"), " 秒")
        media = embedded_image(moment["image"], moment["description"], base) if moment.get("image") else ""
        cards.append(
            f'<figure class="tile frame">{media}<figcaption class="tile-copy">'
            f'<h3>{text(when or "片段观察")}</h3>{paragraph(moment["description"])}'
            f'{paragraph(moment.get("source"), "subtle")}</figcaption></figure>'
        )
    gallery = f'<div class="gallery">{"".join(cards)}</div>' if cards else ""
    return "".join((
        f'<p>{link("查看原视频", video.get("url"))}</p>' if video.get("url") else "",
        facts(fields), paragraph(video.get("summary")), paragraph(video.get("caption_status"), "note"),
        gallery, paragraph(video.get("evidence_note"), "note"),
    ))


def identity(label, name, href=None, entry_id=None, detail=None):
    identifier = f"<code>{text(entry_id)}</code>" if entry_id else ""
    return (
        f'<div class="tile tile-copy identity"><span class="subtle">{text(label)}</span>'
        f'<h3>{link(name, href)}</h3>{identifier}{paragraph(detail, "subtle")}</div>'
    )


def render_anchor_checks(checks, recheck):
    rows = []
    for check in checks:
        result = CHECK_RESULTS.get(check.get("result"), "待核对")
        product_ids = ", ".join(dict.fromkeys(
            anchor["product_id"] for anchor in check.get("anchors", []) if id_match(anchor.get("product_id"))
        ))
        rows.append(((
            link(check.get("source") or check.get("provider"), check.get("url")),
            text(check.get("video_id")), text(check.get("market") or "未确认"), text(check.get("checked_at")),
            text(result), text(product_ids or None), text(check.get("note")),
        ), False))
    return (
        "<h3>同一视频 ID 的挂车复查</h3>"
        + paragraph(RECHECK_SUMMARIES[recheck], "note" if recheck == "recovered" else "pending")
        + table("挂车复查记录", ["来源", "视频 ID", "购物市场", "检查时间", "结果", "商品 ID", "依据"], rows)
    )


def render_verification(data, state, checks=(), recheck=None):
    video = data["video"]
    anchor = data.get("anchor") or {}
    product = data.get("product") or {}
    seller = data.get("seller") or {}
    verification = data.get("verification") or {}
    chain = [identity("发布账号", video.get("account"), video.get("url"), video["id"])]
    if state in ("product", "verified"):
        chain.append(identity("挂车商品", product["name"], product.get("url"), product["id"]))
    else:
        chain.append(identity("挂车商品", "待核实", entry_id=anchor.get("product_id")))
    if state == "verified":
        detail = " · ".join(value for value in (seller.get("identity"), seller.get("account")) if value)
        chain.append(identity("挂车卖家", seller["name"], seller.get("url"), seller["id"], detail))
    elif recheck == "absent":
        chain[-1] = identity("挂车商品", "未挂商品")
        chain.append(identity("挂车卖家", "不适用"))
    else:
        chain.append(identity("挂车卖家", "待核实"))
    pieces = [f'<div class="chain">{"".join(chain)}</div>']
    if recheck:
        pieces.insert(0, render_anchor_checks(checks, recheck))
    if state in ("product", "verified"):
        pieces.append(facts((
            ("挂车名称", anchor.get("name")), ("销售地区", product.get("market")),
            ("商品价格", product.get("price")), ("商品公开累计已售", number(product.get("public_sold"), " 件")),
            ("商品快照", product.get("detail_snapshot")),
        )))
    if state == "verified":
        pieces.append(paragraph(seller.get("relationship"), "note"))
    note = verification.get("note")
    if not note and state != "verified" and recheck != "absent":
        if not digit_id(anchor.get("product_id")):
            note = "有效购物挂车证据待补充。"
        elif state == "product":
            note = "商品已核对，需补充匹配的卖家与地区证据。"
        else:
            note = "挂车和商品详情的 ID、地区或链接待复核。"
    pieces.append(paragraph(note, "note" if state == "verified" else "pending"))
    other_anchors = []
    for other in verification.get("other_anchors", []):
        product_link = {"id": other.get("product_id"), "url": other.get("product_url")}
        seller_link = {"id": other.get("seller_id"), "url": other.get("seller_url")}
        product_href = product_link["url"] if has_matching_url(product_link, "pdp", data["market"]) else None
        seller_href = seller_link["url"] if has_matching_url(seller_link, "store", data["market"]) else None
        other_anchors.append(((
            text(other.get("name")), link(product_link["id"], product_href),
            link(seller_link["id"], seller_href), text(other.get("note")),
        ), False))
    if other_anchors:
        pieces.append(table("同视频其他挂车", ["挂车名称", "商品 ID", "卖家 ID", "核对状态"], other_anchors))
    candidates = []
    for candidate in verification.get("candidates", []):
        seller_label = candidate.get("seller_name")
        candidate_seller = (
            f'<p class="subtle">候选店铺 · {link(seller_label, candidate.get("seller_url"))}</p>'
            if seller_label else ""
        )
        candidates.append(
            f'<div class="tile tile-copy"><h3>{link(candidate["name"], candidate.get("url"))}</h3>'
            f'{candidate_seller}{paragraph(candidate.get("reason"))}</div>'
        )
    if candidates:
        pieces.append(f'<h3>候选商品与店铺线索</h3><div class="gallery">{"".join(candidates)}</div>')
    return "".join(pieces)


def render_store(data, state, base, recheck=None):
    if recheck == "absent":
        return paragraph("本次核验无挂车商品，店铺主营不适用。", "note")
    if state != "verified":
        return paragraph("卖家待核实，本节保留为待补证据。", "pending")
    seller = data["seller"]
    store = data.get("store") or {}
    if not id_match(seller["id"], store.get("seller_id")) or store.get("market") != data["market"]:
        return paragraph("可归到该卖家的热卖目录待补充。", "pending")
    focus_id = data["anchor"]["product_id"]
    rows = store.get("rows", [])
    sample = store.get("sample_size")
    pages = {True: "接口提示有下一页", False: "接口提示无下一页"}.get(store.get("has_more"))
    hit = next((row for row in rows if id_match(focus_id, row["id"])), None)
    if hit:
        rank = f'第 {hit["rank"]} 名'
    elif rows and len(rows) == sample:
        rank = f"前 {sample} 款样本未见"
    else:
        rank = None
    pieces = [
        paragraph(store.get("summary")),
        facts((
            ("店铺显示在售", number(store.get("displayed_total"), " 款")),
            ("目录返回去重", number(store.get("returned_count"), " 款")),
            ("热卖分析样本", number(sample, " 款")), ("挂车款位置", rank), ("分页状态", pages),
        )),
        paragraph(store.get("sort_note"), "note"),
    ]
    categories = [
        ((
            text(group["name"]), text(number(group.get("items"), " 款")),
            text(number(group.get("public_sold"), " 件")), text(group.get("share")),
        ), False)
        for group in store.get("categories", [])
    ]
    if categories:
        pieces.append(table("店铺样本品类构成", ["品类", "商品数", "公开累计已售", "样本已售占比"], categories))
    cards = []
    ranked_rows = []
    for row in rows:
        focused = id_match(focus_id, row["id"])
        rank_label = f'第 {row["rank"]} 名' + (" · 视频挂车款" if focused else "")
        href = row.get("url") if has_matching_url(row, "pdp", data["market"]) else None
        name = link(row["name"], href)
        sold = number(row.get("public_sold"), " 件")
        ranked_rows.append(((text(rank_label), name, text(row.get("category")), text(sold)), focused))
        if row.get("image"):
            cover = embedded_image(row["image"], row.get("image_alt") or row["name"], base)
            sold_note = paragraph(f"公开累计已售 {sold}" if sold is not None else None, "subtle")
            cards.append(
                f'<div class="tile product">{cover}<div class="tile-copy">'
                f'{paragraph(rank_label, "subtle")}<h3>{name}</h3>'
                f'{sold_note}{paragraph(row.get("description"))}</div></div>'
            )
    if cards:
        pieces.append(f'<div class="gallery">{"".join(cards)}</div>')
    if ranked_rows:
        labels = ["名次", "商品", "品类", "公开累计已售"]
        pieces.append(table("热卖榜单", labels, ranked_rows, collapsible=True))
    pieces.append(paragraph(store.get("note"), "note"))
    return "".join(pieces)


def render_coverage(data):
    coverage = data.get("coverage") or {}
    notes = "".join(f"<li>{text(note)}</li>" for note in coverage.get("notes", []))
    sources = "".join(f'<li>{link(item["label"], item["url"])}</li>' for item in coverage.get("sources", []))
    costs = [
        ((
            text(cost["label"]), text(number(cost.get("calls"))), text(number(cost.get("billed_calls"))),
            text(cost.get("usd")),
        ), False)
        for cost in coverage.get("costs", [])
    ]
    return "".join((
        paragraph(coverage.get("scope")),
        f'<ul class="plain-list">{notes}</ul>' if notes else "",
        table("Treg 费用记录", ["Treg 数据来源", "调用数", "计费数", "金额（美元）"], costs) if costs else "",
        f'<h3>证据与来源</h3><ul class="plain-list">{sources}</ul>' if sources else "",
    ))


def render_report(data, base):
    checks = (data.get("verification") or {}).get("anchor_checks") or []
    recheck, records = review_anchor_checks(data, checks)
    if recheck:
        data = {**data, "anchor": rechecked_anchor(data.get("anchor"), records)}
    state, description = verification_status(data)
    if recheck and state == "pending":
        description = RECHECK_SUMMARIES[recheck]
    meta = " · ".join(filter(None, (data.get("run_label"), f'TikTok Shop {data["market"]}', data["snapshot"])))
    return Template(TEMPLATE.read_text(encoding="utf-8")).substitute(
        title=text(data["title"]),
        meta=text(meta),
        lead=paragraph(data.get("lead"), "lead"),
        status_css="status-verified" if state == "verified" else "status-pending",
        status=text(description),
        selection=render_selection(data),
        content=render_content(data["video"], base),
        verification=render_verification(data, state, checks, recheck),
        store=render_store(data, state, base, recheck),
        coverage=render_coverage(data),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Normalized research JSON")
    parser.add_argument("output", type=Path, help="Output HTML file")
    args = parser.parse_args()
    data = json.loads(args.source.read_text(encoding="utf-8-sig"))
    report = render_report(data, args.source.resolve().parent)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(report, encoding="utf-8")
