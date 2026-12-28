"""Stable material identity, thread recovery and point-in-time evidence checks."""
from collections import defaultdict
from datetime import datetime, timedelta
import re
from urllib.parse import parse_qs, urlsplit


def snapshot_window(manifest):
    """Convert legacy [start,end) and current inclusive boundaries to inclusive instants."""
    window = manifest["window"]
    if isinstance(window, list):
        lo, hi = map(datetime.fromisoformat, window)
        hi -= timedelta(microseconds=1)
    else:
        lo, hi = datetime.fromisoformat(window["start"]), datetime.fromisoformat(window["end"])
    if lo.utcoffset() is None or hi.utcoffset() is None or hi < lo:
        raise ValueError("invalid timestamp range or missing time zone")
    return lo, hi


def present(value):
    return str(value or "").strip().casefold() not in {
        "", "null", "none", "unknown", "anonymous", "deleted", "[removed]", "[deleted]"}


def material_key(row):
    if not all(present(row.get(k)) for k in ("platform", "id")):
        raise ValueError("missing material platform or id")
    platform, ident = row["platform"].strip(), str(row["id"]).strip()
    if row.get("material_id") and row["material_id"] != f"{platform}:{ident}":
        raise ValueError("inconsistent material_id")
    return platform, ident


def url_root(platform, url):
    parts = urlsplit(url or "")
    host = (parts.hostname or "").lower()
    domain = ".".join(host.split(".")[-2:])
    if platform == "youtube" and domain == "youtu.be":
        return parts.path.strip("/").split("/")[0]
    if domain != platform + ".com":
        return None
    if platform == "youtube" and parts.path == "/watch":
        return parse_qs(parts.query).get("v", [None])[0]
    patterns = {"reddit": r"/comments/([a-z0-9]+)(?:/|$)", "tiktok": r"/video/(\d+)",
                "youtube": r"/(?:shorts|live|embed)/([\w-]+)",
                "facebook": r"/(?:posts|permalink|videos)/([\w-]+)"}
    match = re.search(patterns[platform], parts.path, re.I) if platform in patterns else None
    return match[1] if match else None


def root(row):
    """Return root and provenance. Bare parent_id may be another comment."""
    platform = str(row.get("platform") or "").lower()
    fields = ("thread_id", "post_id", "link_id", "video_id")
    candidates = [(k, row.get(k)) for k in fields]
    if row.get("kind") in ("post", "video"):
        candidates.insert(0, ("self", row.get("id")))
    if platform == "reddit" and str(row.get("parent_id")).startswith("t3_"):
        candidates.append(("parent_id", row["parent_id"]))
    candidates.extend((k, url_root(platform, row.get(k))) for k in ("parent_url", "url"))
    roots = {}
    for source, value in candidates:
        if not present(value):
            continue
        value = str(value).strip()
        if platform == "reddit":
            if value.startswith("t1_"):
                continue
            value = value.removeprefix("t3_")
        if present(value):
            roots.setdefault(value, source)
    if len(roots) == 1:
        return next(iter(roots.items()))
    return None, "conflict" if roots else "unknown"


def trace(row):
    thread, source = root(row)
    return dict(thread_id=thread, thread_source=source,
                **{k: row[k] for k in ("edited_at", "collected_at", "content_version", "author_id",
                                       "endpoint", "media_url", "detail_status") if row.get(k) is not None})


def identity_error(item, row, cutoff):
    if not present(row.get("author")) or not present(row.get("url")):
        return "missing_identity"
    thread, method = root(row)
    if method == "conflict":
        return "thread_conflict"
    if row.get("platform") == "Reddit" and row.get("kind") == "comment" and thread:
        path = urlsplit(row["url"]).path
        comment = re.search(r"/comments/[^/]+/[^/]+/([a-z0-9]+)(?:/|$)", path, re.I)
        if comment and comment[1] != str(row["id"]).removeprefix("t1_"):
            return "wrong_comment_url"
    for k in ("author", "author_id", "url", "parent_id"):
        if k in item and item[k] != row.get(k):
            return "wrong_" + k
    for k in ("thread_id", "thread"):
        if k in item and item[k] != thread:
            return "wrong_thread"
    for field in ("edited_at", "published_at"):
        try:
            if field == "published_at" and item.get(field):
                if datetime.fromisoformat(item[field]) != datetime.fromisoformat(row[field]):
                    return "wrong_publication_date"
            if field == "edited_at" and row.get(field) and datetime.fromisoformat(row[field]) > cutoff:
                return "edited_after_cutoff"
        except (KeyError, TypeError, ValueError):
            return "invalid_" + field
    return None


def participant(item, row, pid):
    """No semantic inference. Require explicit reviewed roles and contiguous subquotes."""
    thread, source = root(row)
    role = item.get("role")
    reviewed = (item.get("semantic") or {}).get("status") in ("checked", "corrected")
    firsthand = reviewed and role == "firsthand" and item.get("same_task") is True
    quote = item["quote"]
    for field in ("action_quote", "purchase_quote", "result_quote", "intent_quote"):
        if field in item and (not present(item[field]) or item[field] not in quote):
            raise ValueError("invalid subquote " + field)
    action = firsthand and bool(item.get("action_quote") or item.get("purchase_quote"))
    result = item.get("result") if firsthand and item.get("result_quote") else None
    paid_failure = bool(action and item.get("purchase_quote") and present(item.get("purchased_object"))
                        and result == "failed")
    return dict(problem_id=pid, platform=row["platform"], id=row["id"], author=row["author"],
                author_id=row.get("author_id"), thread_id=thread, thread_source=source,
                evidence_id=item["evidence_id"], role=role, url=row["url"], phase=row.get("phase"),
                quote=quote, firsthand=firsthand, actor=action, paid_failure=paid_failure,
                unresolved=result in ("failed", "unresolved"), solved=result == "solved")


def count_people(records):
    people = defaultdict(set)
    identities = defaultdict(set)
    for r in records:
        if present(r.get("author_id")):
            identities[(r["platform"], r["author"].strip().casefold())].add(str(r["author_id"]))
    threads = set()
    names = ("firsthand", "actor", "paid_failure", "unresolved", "solved")
    for r in records:
        if r["firsthand"] and r["thread_id"]:
            threads.add((r["platform"], r["thread_id"]))
        for k in names:
            if r[k]:
                alias = (r["platform"], r["author"].strip().casefold())
                ids = identities[alias]
                account = str(r["author_id"]) if present(r.get("author_id")) else (
                    next(iter(ids)) if len(ids) == 1 else None)
                people[k].add((alias[0], "id", account) if account else (alias[0], "name", alias[1]))
    return dict(known_threads=len(threads), **{k + "_authors": len(people[k]) for k in names})
