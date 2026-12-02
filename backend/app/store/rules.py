"""Store policy, as code. The agent's tools call these; the model cannot bypass them."""

from datetime import datetime, timedelta

from app.clock import now, parse


def return_deadline(order: dict, item: dict) -> datetime | None:
    shipment = order.get("shipment")
    if not item["is_returnable"] or not shipment or not shipment["delivered_at"]:
        return None
    return parse(shipment["delivered_at"]) + timedelta(days=item["return_window_days"])


def return_refusal(order: dict, item: dict) -> str | None:
    """Why this item can't be returned, or None if it can."""
    name = item["name"]
    if item["status"] == "returned":
        return f"{name} has already been returned and refunded."
    if item["status"] == "cancelled":
        return f"{name} was cancelled, so there is nothing to return."
    if any(r["order_item_id"] == item["id"] and r["status"] != "rejected" for r in order["returns"]):
        return f"A return for {name} is already in progress."
    if order["status"] != "delivered":
        return "Items can be returned only after the order is delivered."
    if not item["is_returnable"]:
        return f"{name} cannot be returned."
    deadline = return_deadline(order, item)
    if now() > deadline:
        return f"The return window for {name} closed on {deadline:%Y-%m-%d}."
    return None


def cancel_refusal(order: dict) -> str | None:
    """Why this order can't be cancelled, or None if it can."""
    return {
        "confirmed": None,
        "in_transit": "This order has already shipped, so it can't be cancelled. It can be returned after delivery.",
        "delivered": "This order has been delivered, so it can't be cancelled. Items can be returned instead.",
        "cancelled": "This order is already cancelled.",
        "payment_failed": "This order was never placed because its payment failed, so there is nothing to cancel.",
    }[order["status"]]


def item_refund_cents(order: dict, item: dict) -> int:
    """The item's price plus its share of the order's tax."""
    tax_share = round(order["tax_cents"] * item["line_total_cents"] / order["subtotal_cents"])
    return item["line_total_cents"] + tax_share


def cancel_refund_cents(order: dict) -> int:
    return order["total_cents"]
