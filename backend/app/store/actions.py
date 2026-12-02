"""Changes to an account. The agent proposes them; they run only after the customer confirms."""

import json
from datetime import timedelta

from app.clock import iso, now, parse
from app.db import execute, fetch_all, fetch_one, run, transaction
from app.store import orders, rules, wallet
from app.store.common import REFUND_DESTINATIONS, dollars, new_id

CONFIRM_MINUTES = 15


def propose(chat_id: str, customer_id: str, kind: str, params: dict, summary: str, amount_cents: int) -> dict:
    action = {
        "id": new_id("PA"), "chat_id": chat_id, "customer_id": customer_id, "kind": kind,
        "params": json.dumps(params), "summary": summary, "amount_cents": amount_cents, "status": "pending",
        "created_at": iso(), "expires_at": iso(now() + timedelta(minutes=CONFIRM_MINUTES)),
    }
    execute("INSERT INTO pending_actions (id, chat_id, customer_id, kind, params, summary, amount_cents, status, "
            "created_at, expires_at) VALUES (:id, :chat_id, :customer_id, :kind, :params, :summary, "
            ":amount_cents, :status, :created_at, :expires_at)", **action)
    return action


def pending_for_chat(chat_id: str) -> list[dict]:
    return fetch_all("SELECT id, kind, summary, amount_cents, status, expires_at FROM pending_actions "
                     "WHERE chat_id = :c AND status = 'pending' ORDER BY created_at", c=chat_id)


def decide(customer_id: str, action_id: str, decision: str) -> dict:
    """Confirm or cancel a proposed action. Returns what happened, for the customer."""
    action = fetch_one("SELECT * FROM pending_actions WHERE id = :id AND customer_id = :c",
                       id=action_id, c=customer_id)
    if action is None or action["status"] != "pending":
        return {"status": "closed", "message": "This request is no longer open."}
    if parse(action["expires_at"]) <= now():
        execute("UPDATE pending_actions SET status = 'expired' WHERE id = :id", id=action_id)
        return {"status": "expired", "message": "This request expired. Please ask again."}

    new_status = "confirmed" if decision == "confirm" else "cancelled"
    claimed = execute("UPDATE pending_actions SET status = :s WHERE id = :id AND status = 'pending'",
                      s=new_status, id=action_id)
    if not claimed:
        return {"status": "closed", "message": "This request is no longer open."}
    if decision != "confirm":
        return {"status": "cancelled", "message": "Okay, nothing was changed."}

    params = json.loads(action["params"])
    if action["kind"] == "cancel_order":
        return cancel_order(customer_id, **params)
    return return_item(customer_id, **params)


def cancel_order(customer_id: str, order_number: str, reason: str, refund_to: str) -> dict:
    order = orders.load_order(customer_id, order_number)
    refusal = rules.cancel_refusal(order)
    if refusal:
        return {"status": "refused", "message": refusal}

    amount = rules.cancel_refund_cents(order)
    at = iso()
    cancellation_id, refund_id = new_id("CN"), new_id("R")
    to_wallet = refund_to == "wallet"

    with transaction() as conn:
        run(conn, "UPDATE orders SET status = 'cancelled' WHERE id = :o", o=order["id"])
        run(conn, "UPDATE order_items SET status = 'cancelled' WHERE order_id = :o", o=order["id"])
        run(conn, "INSERT INTO order_events (id, order_id, status, occurred_at, note) "
                  "VALUES (:id, :o, 'cancelled', :at, :note)",
            id=new_id("OE"), o=order["id"], at=at, note="Cancelled at the customer's request")
        run(conn, "INSERT INTO cancellations (id, order_id, requested_at, reason, status) "
                  "VALUES (:id, :o, :at, :reason, 'completed')",
            id=cancellation_id, o=order["id"], at=at, reason=reason)
        run(conn, "INSERT INTO refunds (id, payment_id, order_id, cancellation_id, amount_cents, destination, "
                  "status, created_at, processed_at) VALUES (:id, :p, :o, :cn, :a, :dest, :status, :at, :done)",
            id=refund_id, p=order["payment"]["id"], o=order["id"], cn=cancellation_id, a=amount,
            dest=refund_to, status="processed" if to_wallet else "pending", at=at, done=at if to_wallet else None)
        if to_wallet:
            wallet.credit(conn, customer_id, amount, f"Refund for cancelled order {order['order_number']}",
                          at, refund_id=refund_id, order_id=order["id"])
            run(conn, "UPDATE payments SET status = 'refunded' WHERE id = :p", p=order["payment"]["id"])

    if to_wallet:
        refund_note = f"A refund of {dollars(amount)} is in your Shopnest wallet now."
    else:
        refund_note = (f"A refund of {dollars(amount)} was issued to {REFUND_DESTINATIONS[refund_to]}. "
                       "It arrives in 5 to 7 business days.")
    return {"status": "done", "message": f"Order {order['order_number']} is cancelled. {refund_note}"}


def return_item(customer_id: str, order_number: str, item_id: str, reason: str, refund_to: str) -> dict:
    order = orders.load_order(customer_id, order_number)
    item = next(i for i in order["items"] if i["id"] == item_id)
    refusal = rules.return_refusal(order, item)
    if refusal:
        return {"status": "refused", "message": refusal}

    execute("INSERT INTO returns (id, order_item_id, requested_at, reason, status, refund_destination) "
            "VALUES (:id, :i, :at, :reason, 'requested', :dest)",
            id=new_id("RT"), i=item_id, at=iso(), reason=reason, dest=refund_to)
    amount = rules.item_refund_cents(order, item)
    return {
        "status": "done",
        "message": f"The return for {item['name']} is booked. A courier pickup will be scheduled within "
                   f"2 business days. When the item reaches our warehouse, {dollars(amount)} is refunded "
                   f"to {REFUND_DESTINATIONS[refund_to]}.",
    }
