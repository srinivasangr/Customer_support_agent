from app.db import fetch_all, fetch_one
from app.kb.search import search_policies
from app.store import orders, rules


def order(customer_id: str, number: str) -> dict:
    return orders.load_order(customer_id, number)


def item(o: dict, name: str) -> dict:
    return next(i for i in o["items"] if name in i["name"])


def test_every_order_adds_up(fresh_db):
    for o in fetch_all("SELECT * FROM orders"):
        assert o["subtotal_cents"] + o["shipping_cents"] + o["tax_cents"] == o["total_cents"]
        lines = fetch_one("SELECT SUM(line_total_cents) AS s FROM order_items WHERE order_id = :o", o=o["id"])
        assert lines["s"] == o["subtotal_cents"]


def test_every_processed_refund_moved_money(fresh_db):
    for r in fetch_all("SELECT * FROM refunds WHERE status = 'processed'"):
        table = "wallet_transactions" if r["destination"] == "wallet" else "transactions"
        moved = fetch_one(f"SELECT amount_cents FROM {table} WHERE refund_id = :r", r=r["id"])
        assert moved["amount_cents"] == r["amount_cents"]


def test_wallet_balance_matches_its_history(fresh_db):
    for w in fetch_all("SELECT * FROM wallets"):
        ledger = fetch_one("SELECT COALESCE(SUM(CASE type WHEN 'credit' THEN amount_cents ELSE -amount_cents END), 0)"
                           " AS s FROM wallet_transactions WHERE customer_id = :c", c=w["customer_id"])
        assert ledger["s"] == w["balance_cents"]


def test_cancel_rules(fresh_db):
    assert rules.cancel_refusal(order("C-1003", "SN-2026-5003")) is None
    assert "already shipped" in rules.cancel_refusal(order("C-1002", "SN-2026-5002"))
    assert "payment failed" in rules.cancel_refusal(order("C-1006", "SN-2026-5006"))


def test_return_rules(fresh_db):
    liam = order("C-1001", "SN-2026-5001")
    assert rules.return_refusal(liam, item(liam, "Jacket")) is None
    assert rules.item_refund_cents(liam, item(liam, "Jacket")) == 5399

    lukas = order("C-1005", "SN-2026-5005")
    assert "closed on 2026-11-02" in rules.return_refusal(lukas, item(lukas, "Smart Watch"))

    amara = order("C-1004", "SN-2026-5004")
    assert "already been returned" in rules.return_refusal(amara, item(amara, "Shoes"))


def test_customers_only_see_their_own_orders(fresh_db):
    assert order("C-1001", "SN-2026-5002") is None
    assert [o["order_number"] for o in orders.list_orders("C-1002")] == ["SN-2026-5002", "SN-2026-5008"]


def test_policy_search_combines_meaning_and_keywords(fresh_db):
    hits = search_policies("how long do I have to return a smart watch")
    assert "Returns policy > Return window" in [h.passage.source for h in hits]
    assert all(h.similarity > 0 for h in hits)
    assert search_policies("gift wrapping") == []
