"""Validate the evidence behind a reviewed product demand judgement."""
from math import isfinite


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
