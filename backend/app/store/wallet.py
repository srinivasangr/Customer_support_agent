from sqlalchemy.engine import Connection

from app.db import fetch_all, fetch_one, run
from app.store.common import dollars, new_id


def summary(customer_id: str) -> dict:
    wallet = fetch_one("SELECT balance_cents FROM wallets WHERE customer_id = :c", c=customer_id)
    activity = fetch_all(
        "SELECT type, amount_cents, description, created_at FROM wallet_transactions "
        "WHERE customer_id = :c ORDER BY created_at DESC LIMIT 5", c=customer_id)
    return {
        "balance": dollars(wallet["balance_cents"] if wallet else 0),
        "recent_activity": [
            {"on": a["created_at"][:10], "type": a["type"], "amount": dollars(a["amount_cents"]),
             "description": a["description"]}
            for a in activity
        ],
    }


def credit(conn: Connection, customer_id: str, amount_cents: int, description: str,
           at: str, refund_id: str | None = None, order_id: str | None = None) -> None:
    run(conn,
        "INSERT INTO wallet_transactions (id, customer_id, type, amount_cents, refund_id, order_id, "
        "description, created_at) VALUES (:id, :c, 'credit', :a, :r, :o, :d, :at)",
        id=new_id("WT"), c=customer_id, a=amount_cents, r=refund_id, o=order_id, d=description, at=at)
    run(conn, "UPDATE wallets SET balance_cents = balance_cents + :a, updated_at = :at WHERE customer_id = :c",
        a=amount_cents, at=at, c=customer_id)
