from app.db import fetch_all, fetch_one
from app.store import rules
from app.store.common import REFUND_DESTINATIONS, dollars, readable_time


def list_orders(customer_id: str, limit: int = 10) -> list[dict]:
    orders = fetch_all(
        "SELECT id, order_number, status, placed_at, total_cents FROM orders "
        "WHERE customer_id = :c ORDER BY placed_at DESC LIMIT :n",
        c=customer_id, n=limit,
    )
    result = []
    for order in orders:
        items = fetch_all(
            "SELECT p.name, oi.quantity FROM order_items oi JOIN products p ON p.id = oi.product_id "
            "WHERE oi.order_id = :o ORDER BY oi.id", o=order["id"],
        )
        result.append({
            "order_number": order["order_number"],
            "status": order["status"],
            "placed_on": order["placed_at"][:10],
            "total": dollars(order["total_cents"]),
            "items": [f"{i['name']} x{i['quantity']}" for i in items],
        })
    return result


def load_order(customer_id: str, order_number: str) -> dict | None:
    """The full order, only if it belongs to this customer."""
    order = fetch_one("SELECT * FROM orders WHERE order_number = :n AND customer_id = :c",
                      n=order_number.strip().upper(), c=customer_id)
    if order is None:
        return None
    order_id = order["id"]
    order["items"] = fetch_all(
        "SELECT oi.*, p.name, p.is_returnable, p.return_window_days FROM order_items oi "
        "JOIN products p ON p.id = oi.product_id WHERE oi.order_id = :o ORDER BY oi.id", o=order_id)
    order["payment"] = fetch_one(
        "SELECT * FROM payments WHERE order_id = :o ORDER BY created_at DESC LIMIT 1", o=order_id)
    order["shipment"] = fetch_one("SELECT * FROM shipments WHERE order_id = :o", o=order_id)
    order["tracking"] = fetch_all(
        "SELECT status, location, description, occurred_at FROM shipment_events "
        "WHERE shipment_id = :s ORDER BY occurred_at", s=order["shipment"]["id"]) if order["shipment"] else []
    order["history"] = fetch_all(
        "SELECT status, occurred_at, note FROM order_events WHERE order_id = :o ORDER BY occurred_at, id",
        o=order_id)
    order["returns"] = fetch_all(
        "SELECT r.* FROM returns r JOIN order_items oi ON oi.id = r.order_item_id "
        "WHERE oi.order_id = :o ORDER BY r.requested_at", o=order_id)
    order["refunds"] = fetch_all("SELECT * FROM refunds WHERE order_id = :o ORDER BY created_at", o=order_id)
    return order


def find_item(order: dict, item_name: str) -> dict | None:
    wanted = item_name.strip().lower()
    matches = [i for i in order["items"] if wanted in i["name"].lower() or i["name"].lower() in wanted]
    return matches[0] if len(matches) == 1 else None


def describe(order: dict) -> dict:
    """The order in the words a support agent needs."""
    shipment = order["shipment"]
    item_names = {i["id"]: i["name"] for i in order["items"]}
    items_by_id = {i["id"]: i for i in order["items"]}
    return {
        "order_number": order["order_number"],
        "status": order["status"],
        "placed_on": order["placed_at"][:10],
        "shipping_method": order["shipping_method"],
        "subtotal": dollars(order["subtotal_cents"]),
        "shipping": dollars(order["shipping_cents"]),
        "tax": dollars(order["tax_cents"]),
        "total": dollars(order["total_cents"]),
        "items": [
            {
                "name": i["name"],
                "quantity": i["quantity"],
                "price": dollars(i["line_total_cents"]),
                "status": i["status"],
                "return": _return_note(order, i),
            }
            for i in order["items"]
        ],
        "payment": {
            "method": order["payment"]["method"],
            "status": order["payment"]["status"],
            "reference": order["payment"]["provider_ref"],
        } if order["payment"] else None,
        "delivery": {
            "carrier": shipment["carrier"],
            "tracking_number": shipment["tracking_number"],
            "status": shipment["status"],
            "expected": shipment["expected_delivery_date"],
            "delivered_at": readable_time(shipment["delivered_at"]),
            "updates": [
                {"at": readable_time(e["occurred_at"]), "status": e["status"], "where": e["location"],
                 "what": e["description"]}
                for e in order["tracking"]
            ],
        } if shipment else {"status": "not shipped yet", "expected": order["estimated_delivery_date"]},
        "timeline": [{"status": h["status"], "at": readable_time(h["occurred_at"]), "note": h["note"]}
                     for h in order["history"]],
        "returns": [
            {
                "item": item_names[r["order_item_id"]],
                "status": r["status"],
                "requested_on": r["requested_at"][:10],
                "reason": r["reason"],
                "refund_amount": dollars(rules.item_refund_cents(order, items_by_id[r["order_item_id"]])),
                "refund_to": REFUND_DESTINATIONS[r["refund_destination"]],
                "refund_paid": "after the item reaches our warehouse and passes its check",
            }
            for r in order["returns"]
        ],
        "refunds": [
            {
                "amount": dollars(r["amount_cents"]),
                "status": r["status"],
                "to": REFUND_DESTINATIONS[r["destination"]],
                "issued_on": r["created_at"][:10],
                "completed_on": r["processed_at"][:10] if r["processed_at"] else None,
            }
            for r in order["refunds"]
        ],
    }


def _return_note(order: dict, item: dict) -> str:
    refusal = rules.return_refusal(order, item)
    if refusal:
        return refusal
    return f"returnable until {rules.return_deadline(order, item):%Y-%m-%d}"
