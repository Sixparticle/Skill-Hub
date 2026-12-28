"""Validate the evidence behind a reviewed product demand judgement."""
from datetime import date, datetime
from math import isfinite
import re


SOURCES = ("amazon_reviews", "amazon_search", "google_trends")


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def positive(value):
    return type(value) in (int, float) and isfinite(value) and value > 0


def supports(source, row):
    if not nonempty(row.get("source_ref")):
        return False
    if source == "amazon_reviews":
        return (row.get("relation") in ("direct", "adjacent") and
                row.get("match") == "same_obstacle" and
                all(nonempty(row.get(field)) for field in ("asin", "review_id", "quote")))
    if (row.get("relevance") != "direct" or
            not all(nonempty(row.get(field)) for field in ("keyword", "period"))):
        return False
    if source == "amazon_search":
        return positive(row.get("search_volume"))
    index = row.get("max_index")
    return positive(index) and index <= 100


def review_demand(validation):
    """Verify traceable evidence, without scoring demand or requiring a minimum social count."""
    validation = validation or {}
    checks = validation.get("checks") or {}
    assessment = validation.get("assessment", "pending")
    supporting = []
    gaps = []
    for source in SOURCES:
        check = checks.get(source) or {}
        status = check.get("status")
        if status not in ("checked", "unavailable") or not nonempty(check.get("scope")):
            gaps.append(source)
        elif status == "checked" and any(supports(source, row) for row in check.get("records", [])):
            supporting.append(source)
    ready = (assessment == "supported" and validation.get("route") in ("direct", "adjacent") and
             nonempty(validation.get("reason")) and not gaps and bool(supporting))
    return dict(
        ready=ready, route=validation.get("route"), assessment=assessment,
        reason=validation.get("reason"), supporting_sources=supporting, missing_checks=gaps,
        checks=checks,
    )


def audit_reviews(form, demand):
    """Separate retrieval, locatable reviews, task match and unresolved failures."""
    review = demand["checks"].get("amazon_reviews") or {}
    records = review.get("records") or []
    seen, located, matched, failed, solved = set(), set(), set(), set(), set()
    invalid = 0
    for r in records:
        key = (r.get("asin"), r.get("review_id"))
        try:
            day = date.fromisoformat(r["date"])
            checked = datetime.fromisoformat(form["checked_at"])
            valid_date = day <= checked.date() and checked.utcoffset() is not None
        except (ValueError, KeyError, TypeError):
            valid_date = False
        ref = r.get("source_ref")
        if not (review.get("status") == "checked" and valid_date and key not in seen
                and re.fullmatch("[A-Z0-9]{10}", r.get("asin") or "")
                and nonempty(r.get("review_id")) and nonempty(ref) and ref not in located
                and type(r.get("stars")) is int and 1 <= r["stars"] <= 5
                and nonempty(r.get("quote")) and nonempty(r.get("conditions"))
                and r.get("reviewed") is True):
            invalid += 1
            continue
        seen.add(key)
        located.add(ref)
        if (r["asin"] == form.get("representative_asin") and r.get("relation") == demand["route"]
                and r.get("match") == "same_obstacle" and nonempty(r.get("match_reason"))):
            matched.add(ref)
            if nonempty(r.get("failure")) and r.get("outcome") == "failed":
                failed.add(ref)
            if r.get("outcome") == "solved":
                solved.add(ref)
    return dict(located=located, matched=matched, failed=failed, solved=solved, invalid=invalid)
