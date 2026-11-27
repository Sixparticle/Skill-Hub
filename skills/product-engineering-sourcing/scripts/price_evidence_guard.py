"""Check declared price audibility for opt-in 1.2.2 projects."""
from decimal import Decimal, InvalidOperation

RECORD_TYPES = {
    "E1": "quote",
    "E2": "bulk_sku",
    "E3": "comparable_bulk",
    "E4": "input_rate",
}


def positive_price(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        amount = Decimal(str(value))
        return amount.is_finite() and amount > 0
    except InvalidOperation:
        return False


def positive_count(value):
    return type(value) is int and value > 0


def nonblank(record, *fields):
    return all(isinstance(record.get(field), str) and record[field].strip()
               for field in fields)


def record_errors(source, currency):
    record = source.get("evidence_record")
    level = source["grade"]
    if not isinstance(record, dict):
        return ["structured evidence_record required"]
    errors = []
    if record.get("record_type") != RECORD_TYPES[level]:
        errors.append("record_type incompatible with evidence grade")
    if not nonblank(record, "sku", "unit", "logistics"):
        errors.append("SKU, unit, and logistics statement required")
    if record.get("currency") != currency or not positive_price(record.get("unit_price")):
        errors.append("positive observed amount in project currency required")
    if record.get("tax_status") not in ("included", "excluded", "unknown"):
        errors.append("tax_status must be explicit")
    if level == "E4":
        if not nonblank(record, "rate_scope", "conversion"):
            errors.append("rate scope and calculation trail required")
        return errors

    quantity, tier_min, moq, increment = (
        record.get(key) for key in ("order_qty", "tier_min", "moq", "increment")
    )
    tier_max = record.get("tier_max")
    has_counts = all(positive_count(x) for x in (quantity, tier_min, moq))
    approved_missing_increment = level == "E3" and increment is None and nonblank(record, "increment_note")
    usable_increment = positive_count(increment) or approved_missing_increment
    if not has_counts or not usable_increment or "tier_max" not in record or (
        tier_max is not None and not positive_count(tier_max)
    ):
        errors.append("order quantity, tier range, MOQ, and increment must be declared")
    elif quantity < max(tier_min, moq) or (tier_max is not None and quantity > tier_max):
        errors.append("order quantity is outside the cited tier or MOQ")
    elif positive_count(increment) and quantity % increment:
        errors.append("order quantity is incompatible with ordering increment")

    supply = record.get("supply")
    if not isinstance(supply, dict):
        errors.append("order fulfillment evidence required")
    elif supply.get("type") == "stock":
        available = supply.get("qty")
        if not positive_count(available) or (has_counts and available < quantity):
            errors.append("published stock is insufficient for the modeled order")
    elif supply.get("type") not in ("published_lead", "confirmed") or not nonblank(supply, "basis"):
        errors.append("published lead time or explicit fulfillment basis required")
    if level == "E3" and not nonblank(record, "comparison_limits"):
        errors.append("comparable price requires specification and scope differences")
    return errors


def gate(project, sources):
    protocol = project.get("price_evidence_protocol")
    if protocol is None:
        return []
    if protocol != "1.2.2":
        return ["unsupported project.price_evidence_protocol"]
    return [
        f"{source['id']}: {error}"
        for source in sources
        if source.get("grade") in RECORD_TYPES
        for error in record_errors(source, project.get("currency"))
    ]
