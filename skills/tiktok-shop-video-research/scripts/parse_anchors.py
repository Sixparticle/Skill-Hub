"""Extract precise product and seller IDs from TikTok video detail responses."""

import argparse
import json
import re
from pathlib import Path
from urllib.parse import urlsplit


def digit_id(value):
    if isinstance(value, str):
        return value if re.fullmatch(r"[1-9][0-9]*", value) else None
    if type(value) is int and value > 0:
        return str(value)
    return None


def shop_resource(value, resource):
    if not isinstance(value, str) or any(char.isspace() for char in value):
        return None, None
    try:
        url = urlsplit(value)
        host = url.hostname or ""
    except ValueError:
        return None, None
    if url.scheme not in ("https", "http") or url.username or not (
        host == "tiktok.com" or host.endswith(".tiktok.com")
    ):
        return None, None
    path = url.path.strip("/").split("/")
    if len(path) < 3 or path[1] != resource:
        return None, None
    if path[0] == "shop":
        return digit_id(path[-1]), None
    if re.fullmatch(r"[a-zA-Z]{2}", path[0]):
        return digit_id(path[-1]), path[0].upper()
    return None, None


def decode_extra(value):
    if isinstance(value, str):
        try:
            return json.loads(value, parse_int=str)
        except json.JSONDecodeError:
            return None
    return value


def video_detail(payload):
    if not isinstance(payload, dict):
        return {}
    body = payload.get("body", payload)
    if not isinstance(body, dict):
        return {}
    data = body.get("data")
    if isinstance(data, dict) and "aweme_detail" in data:
        detail = data["aweme_detail"]
    else:
        detail = body.get("aweme_detail", body)
    return detail if isinstance(detail, dict) else {}


def extract_anchors(payload):
    detail = video_detail(payload)
    anchors = detail.get("anchors")
    if not isinstance(anchors, list):
        anchors = []
    records = []
    seen = set()
    for anchor in anchors:
        if not isinstance(anchor, dict):
            continue
        details = decode_extra(anchor.get("extra"))
        entries = details if isinstance(details, list) else [details]
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            product = decode_extra(entry.get("extra", entry))
            if not isinstance(product, dict):
                continue
            product_id = digit_id(product.get("product_id"))
            seller_id = digit_id(product.get("seller_id"))
            key = (product_id, seller_id)
            if product_id is None or key in seen:
                continue
            seen.add(key)
            name = entry.get("keyword") or anchor.get("keyword") or product.get("title")
            records.append({"name": name, "product_id": product_id, "seller_id": seller_id})
    if not records:
        product_id, market = shop_resource(detail.get("shop_product_url"), "pdp")
        if product_id:
            record = {"name": None, "product_id": product_id, "seller_id": None}
            if market:
                record["market"] = market
            records.append(record)
    return records


def request_failed(payload):
    if not isinstance(payload, dict):
        return False
    status = digit_id(payload.get("status"))
    if payload.get("error") or (status and not 200 <= int(status) < 300):
        return True
    body = payload.get("body", payload)
    if not isinstance(body, dict):
        return False
    data = body.get("data")
    return body.get("success") is False or (
        isinstance(data, dict) and data.get("status_code") not in (None, 0, "0")
    )


def inspect_anchors(payload, expected_video_id):
    detail = video_detail(payload)
    video_id = digit_id(detail.get("aweme_id"))
    records = []
    if request_failed(payload):
        result = "request_failed"
    elif not video_id or video_id != expected_video_id:
        result = "identity_unverified"
    else:
        records = extract_anchors(payload)
        if records:
            result = "found"
        elif "anchors" not in detail:
            result = "field_missing"
        elif detail["anchors"] in (None, []):
            result = "empty"
        else:
            result = "unreadable"
    return {"video_id": video_id, "result": result, "anchors": records}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("detail", type=Path)
    parser.add_argument("--video-id", help="Inspect the result for this exact video ID")
    args = parser.parse_args()
    if args.video_id and not digit_id(args.video_id):
        parser.error("--video-id must be a decimal TikTok video ID")
    payload = json.loads(args.detail.read_text(encoding="utf-8-sig"), parse_int=str)
    if args.video_id:
        output = inspect_anchors(payload, args.video_id)
    else:
        output = extract_anchors(payload)
    print(json.dumps(output, ensure_ascii=True, indent=2))
