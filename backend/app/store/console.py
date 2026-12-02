"""The Desk console: every conversation, every customer's usage, and the controls staff use on them.

Reading is open to all staff. Changing limits, pausing chat and deleting conversations is for admins.
Every change is written to staff_audit.
"""

from datetime import timedelta

from app.clock import iso, now
from app.db import execute, fetch_all, fetch_one, run, transaction
from app.store import chats, usage
from app.store.common import new_id


def audit(staff: dict, action: str, target: str, detail: str = "") -> None:
    execute("INSERT INTO staff_audit (id, staff_id, action, target, detail, created_at) "
            "VALUES (:id, :s, :a, :t, :d, :at)", id=new_id("AU"), s=staff["id"], a=action, t=target,
            d=detail, at=iso())


def audit_log(limit: int = 100) -> list[dict]:
    return fetch_all("SELECT a.action, a.target, a.detail, a.created_at, s.name AS staff_name FROM staff_audit a "
                     "JOIN staff_users s ON s.id = a.staff_id ORDER BY a.created_at DESC LIMIT :n", n=limit)


# ---------- conversations ----------

def conversations(search: str = "", customer_id: str | None = None, limit: int = 200) -> list[dict]:
    """All chats, newest first, with who, how long, and what they cost."""
    return fetch_all(
        "SELECT ch.id, ch.title, ch.created_at, ch.updated_at, cu.id AS customer_id, cu.name AS customer_name, "
        "cu.email AS customer_email, "
        "(SELECT COUNT(*) FROM messages m WHERE m.chat_id = ch.id AND m.role = 'user') AS customer_messages, "
        "(SELECT COUNT(*) FROM messages m WHERE m.chat_id = ch.id AND m.modality = 'voice') AS voice_messages, "
        "(SELECT COALESCE(SUM(t.tokens_in + t.tokens_out), 0) FROM traces t WHERE t.chat_id = ch.id) AS tokens, "
        "(SELECT COALESCE(SUM(t.cost_micros), 0) FROM traces t WHERE t.chat_id = ch.id) AS cost_micros, "
        "(SELECT COUNT(*) FROM traces t WHERE t.chat_id = ch.id AND t.status = 'failed') AS failed_turns, "
        "(SELECT s.id FROM support_tickets s WHERE s.chat_id = ch.id AND s.status != 'closed' "
        " ORDER BY s.created_at DESC LIMIT 1) AS open_ticket "
        "FROM chats ch JOIN customers cu ON cu.id = ch.customer_id "
        "WHERE (CAST(:customer AS TEXT) IS NULL OR cu.id = :customer) "
        "AND (:q = '' OR LOWER(ch.title) LIKE :like OR LOWER(cu.name) LIKE :like OR LOWER(cu.email) LIKE :like) "
        "ORDER BY ch.updated_at DESC LIMIT :n",
        customer=customer_id, q=search.strip(), like=f"%{search.strip().lower()}%", n=limit)


def conversation(chat_id: str) -> dict | None:
    chat = fetch_one("SELECT ch.*, cu.name AS customer_name, cu.email AS customer_email, cu.membership_tier "
                     "FROM chats ch JOIN customers cu ON cu.id = ch.customer_id WHERE ch.id = :id", id=chat_id)
    if chat is None:
        return None
    chat["messages"] = chats.list_messages(chat_id)
    chat["turns"] = chats.list_traces(chat_id)
    return chat


def delete_conversation(chat_id: str) -> None:
    """Removes the chat, its messages, traces and pending actions. Tickets stay, without the link."""
    with transaction() as conn:
        run(conn, "DELETE FROM messages WHERE chat_id = :c", c=chat_id)
        run(conn, "DELETE FROM traces WHERE chat_id = :c", c=chat_id)
        run(conn, "DELETE FROM pending_actions WHERE chat_id = :c", c=chat_id)
        run(conn, "UPDATE support_tickets SET chat_id = NULL WHERE chat_id = :c", c=chat_id)
        run(conn, "DELETE FROM chats WHERE id = :c", c=chat_id)


# ---------- customers ----------

def customers() -> list[dict]:
    rows = fetch_all("SELECT id, name, email, membership_tier, locked_until, "
                     "(SELECT COUNT(*) FROM chats c WHERE c.customer_id = customers.id) AS chats "
                     "FROM customers ORDER BY name")
    for row in rows:
        row["usage"] = usage.customer_usage(row["id"])
    return rows


def customer_exists(customer_id: str) -> bool:
    return fetch_one("SELECT id FROM customers WHERE id = :c", c=customer_id) is not None


def set_token_limit(customer_id: str, tokens_per_day: int | None) -> None:
    execute("UPDATE customers SET daily_token_limit = :n WHERE id = :c", n=tokens_per_day, c=customer_id)


def reset_usage(customer_id: str) -> None:
    """Start counting today's tokens and messages again. Times are stored to the second, so counting starts at
    the next second: a turn from the same second as the reset is not counted again."""
    execute("UPDATE customers SET usage_reset_at = :at WHERE id = :c", at=iso(now() + timedelta(seconds=1)),
            c=customer_id)


def set_blocked(customer_id: str, blocked: bool) -> None:
    execute("UPDATE customers SET chat_blocked = :b WHERE id = :c", b=int(blocked), c=customer_id)


def unlock(customer_id: str) -> None:
    execute("UPDATE customers SET failed_logins = 0, locked_until = NULL WHERE id = :c", c=customer_id)
