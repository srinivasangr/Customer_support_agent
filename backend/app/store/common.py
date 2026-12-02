import uuid


def dollars(cents: int) -> str:
    return f"${cents / 100:,.2f}"


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8].upper()}"


def readable_time(timestamp: str | None) -> str | None:
    """'2026-11-30T22:00:00Z' -> '2026-11-30 22:00 UTC'"""
    return f"{timestamp[:10]} {timestamp[11:16]} UTC" if timestamp else None


REFUND_DESTINATIONS = {
    "original_payment": "the original payment method",
    "wallet": "the Shopnest wallet",
}

REFUND_TIMING = {
    "original_payment": "5 to 7 business days after the refund is issued",
    "wallet": "instantly, as soon as the refund is issued",
}
