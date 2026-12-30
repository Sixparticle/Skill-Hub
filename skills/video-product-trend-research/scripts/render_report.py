"""Render reviewed product evidence as a local, script-free HTML catalogue."""
import argparse
import base64
import json
import re
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

CSS = """
*{box-sizing:border-box}body{margin:0;background:#f4f6f5;color:#193637;
font:16px/1.7 system-ui,sans-serif;overflow-wrap:anywhere}
main{max-width:1080px;margin:auto;padding:24px 4%}h1,h2,h3,p{margin:0 0 12px}
h1{font-size:clamp(24px,5vw,36px)}h2{font-size:22px}h3{font-size:16px;color:#16645b}
article,details{padding:22px;background:white;border:1px solid #d8e2df;
border-radius:14px;margin:18px 0}a{color:#126559;text-underline-offset:4px}
a,summary{cursor:pointer}nav a,.links a{display:inline-block;margin:4px 16px 8px 0}
small{color:#52736e;font-weight:600}ul{padding-left:1.3em;margin:6px 0 18px}
.grid,.pictures{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,260px),1fr));gap:14px}
img{width:100%;height:260px;object-fit:contain;background:#f7faf9;border-radius:8px}
section{padding:15px;background:#edf6f3;border-radius:9px;margin-bottom:16px}
b{color:#09655f}p,li{white-space:pre-line}summary{font-weight:bold}
@media(max-width:560px){article,details{padding:14px}main{padding:16px}}
"""


def txt(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected non-empty evidence text")
    return escape(value.strip())


def link(url, label):
    parsed = urlsplit(url)
    if parsed.scheme not in ("https", "http") or not parsed.hostname:
        raise ValueError("Expected public http(s) link")
    return f'<a href="{txt(url)}" target="_blank" rel="noopener noreferrer">{txt(label)}</a>'


def bullets(items):
    if not isinstance(items, list):
        raise ValueError("Expected a list of observations")
    return "<ul>" + "".join(f"<li>{txt(x)}</li>" for x in items) + "</ul>"


def picture(root, name, title):
    path = (root / name).resolve()
    mime = {".png": "png", ".jpeg": "jpeg", ".jpg": "jpeg", ".webp": "webp"}
    if not path.is_relative_to(root.resolve()) or path.suffix.lower() not in mime:
        raise ValueError("Use PNG, JPEG or WebP from the report directory")
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return f'<img alt="{title}" loading="lazy" src="data:image/{mime[path.suffix.lower()]};base64,{data}">'


def market(title, m):
    source = link(m["url"], "查看商品") if m.get("url") else ""
    return (f'<section><h3>{title}</h3><b>{txt(m["status"])}</b>'
            f'<p>{txt(m["detail"])}</p>{source}</section>')


def render(data, root):
    cards, nav, ids = [], [], set()
    for p in data["products"]:
        key = p["id"]
        if not re.fullmatch(r"VP-[0-9]{3,}", key) or key in ids:
            raise ValueError(f"Invalid or duplicate product ID: {key}")
        ids.add(key)
        name = txt(p["name"])
        nav.append(f'<a href="#{key}">{key} {name}</a>')
        if not all(p.get(k) for k in ("videos", "reasons", "heat", "comments")):
            raise ValueError(f"{key}: include video, reason, heat and comment coverage")
        photos = "".join(picture(root, x, name) for x in p.get("images", []))
        videos = "".join(link(v["url"], v["label"]) for v in p["videos"])
        reasons = []
        for reason in p["reasons"]:
            tag = reason["tag"]
            if not re.fullmatch(r"R[1-7]", tag):
                raise ValueError(f"{key}: invalid reference tag")
            reasons.append(f'<li><b>{tag}</b>　{txt(reason["text"])}</li>')
        cards.append(f"""
<article id="{key}"><small>{key}</small><h2>{name}</h2>
<div class="pictures">{photos}</div><div class="links">{videos}</div>
<p>{txt(p['description'])}</p><h3>具体参考点</h3><ul>{''.join(reasons)}</ul>
<h3>传播与样本</h3>{bullets(p['heat'])}
<div class="grid">{market('TikTok Shop US', p['shop'])}{market('Amazon US', p['amazon'])}</div>
<h3>评论与使用反馈</h3>{bullets(p['comments'])}
<h3>反例与限制</h3>{bullets(p['limits'])}<a href="#start">回到目录</a></article>""")
    empty = "" if cards else "<p>本批暂无符合参考条件的产品。请查看采集范围与未入选记录。</p>"
    return f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer"><title>视频产品发现报告</title>
<style>{CSS}</style></head><body><main id="start">
<small>TikTok / YouTube</small><h1>视频产品发现报告</h1><p>{txt(data['summary'])}</p>
<details><summary>采集范围与费用</summary>{bullets(data['coverage'])}</details>
<h2>参考产品（{len(cards)}）</h2><nav>{''.join(nav)}</nav>{empty}{''.join(cards)}
<details><summary>其他热门产品与待核记录</summary>{bullets(data['archive'])}</details>
<p>本批已停。请按产品编号记录你的判断，是否深挖由你决定。</p>
</main></body></html>"""


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    if args.output.suffix.lower() != ".html" or args.output.resolve() == args.input.resolve():
        cli.error("Choose a separate .html file")
    data = json.loads(args.input.read_text(encoding="utf-8-sig"))
    args.output.write_text(render(data, args.input.parent), encoding="utf-8")


if __name__ == "__main__":
    main()
