"""Support tickets: created by the agent, worked by staff at the Desk."""

from app.clock import iso
from app.db import execute, fetch_all, fetch_one, run, transaction
from app.store import chats
from app.store.common import new_id


def create(customer_id: str, chat_id: str | None, category: str, summary: str,
           order_id: str | None = None, priority: str = "normal", channel: str = "chat") -> dict:
    ticket_id, at = new_id("T"), iso()
    with transaction() as conn:
        run(conn, "INSERT INTO support_tickets (id, customer_id, order_id, chat_id, category, priority, status, "
                  "channel, summary, created_at, updated_at) VALUES (:id, :c, :o, :chat, :cat, :p, 'open', "
                  ":channel, :s, :at, :at)",
            id=ticket_id, c=customer_id, o=order_id, chat=chat_id, cat=category, p=priority,
            channel=channel, s=summary, at=at)
        _add_activity(conn, ticket_id, "created", "agent", None, True, summary, at)
    return {"ticket_id": ticket_id, "status": "open", "reply_within": "1 business day"}


def open_for_chat(chat_id: str) -> str | None:
    row = fetch_one("SELECT id FROM support_tickets WHERE chat_id = :c AND status != 'closed' "
                    "ORDER BY created_at DESC LIMIT 1", c=chat_id)
    return row["id"] if row else None


def add_customer_message(ticket_id: str, customer_id: str, body: str) -> None:
    """A message the customer sent while the assistant was unavailable, added to their open ticket."""
    at = iso()
    with transaction() as conn:
        _add_activity(conn, ticket_id, "note", "customer", customer_id, False, f"Customer wrote: {body}", at)
        run(conn, "UPDATE support_tickets SET updated_at = :at WHERE id = :id", at=at, id=ticket_id)


def for_customer(customer_id: str) -> list[dict]:
    tickets = fetch_all("SELECT id, category, status, assignee_staff_id, summary, created_at FROM support_tickets "
                        "WHERE customer_id = :c ORDER BY created_at DESC", c=customer_id)
    return [
        {
            "ticket_id": t["id"],
            "category": t["category"],
            "status": t["status"],
            "picked_up_by_a_person": t["assignee_staff_id"] is not None,
            "opened_on": t["created_at"][:10],
            "replies_from_support": [a["body"] for a in _activity(t["id"])
                                     if a["kind"] == "reply" and a["public"]],
        }
        for t in tickets
    ]


def queue(status: str | None = None) -> list[dict]:
    where = "WHERE t.status = :s" if status else ""
    return fetch_all(
        "SELECT t.id, t.category, t.priority, t.status, t.channel, t.summary, t.created_at, t.updated_at, "
        "c.name AS customer_name, s.name AS assignee_name FROM support_tickets t "
        "JOIN customers c ON c.id = t.customer_id LEFT JOIN staff_users s ON s.id = t.assignee_staff_id "
        f"{where} ORDER BY CASE t.priority WHEN 'high' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END, t.created_at",
        s=status)


def detail(ticket_id: str) -> dict | None:
    ticket = fetch_one(
        "SELECT t.*, c.name AS customer_name, c.email AS customer_email, c.membership_tier, "
        "o.order_number, s.name AS assignee_name FROM support_tickets t "
        "JOIN customers c ON c.id = t.customer_id LEFT JOIN orders o ON o.id = t.order_id "
        "LEFT JOIN staff_users s ON s.id = t.assignee_staff_id WHERE t.id = :id", id=ticket_id)
    if ticket is None:
        return None
    ticket["activity"] = _activity(ticket_id)
    ticket["conversation"] = chats.list_messages(ticket["chat_id"]) if ticket["chat_id"] else []
    return ticket


def assign(ticket_id: str, staff: dict) -> None:
    at = iso()
    with transaction() as conn:
        run(conn, "UPDATE support_tickets SET assignee_staff_id = :s, status = 'in_progress', updated_at = :at "
                  "WHERE id = :id", s=staff["id"], at=at, id=ticket_id)
        _add_activity(conn, ticket_id, "assigned", "staff", staff["id"], False, f"Picked up by {staff['name']}", at)


def add_note(ticket_id: str, staff: dict, body: str) -> None:
    with transaction() as conn:
        _add_activity(conn, ticket_id, "note", "staff", staff["id"], False, body, iso())


def reply(ticket_id: str, staff: dict, body: str) -> None:
    """A public reply: recorded on the ticket and shown in the customer's conversation."""
    ticket = fetch_one("SELECT chat_id, assignee_staff_id FROM support_tickets WHERE id = :id", id=ticket_id)
    if ticket["assignee_staff_id"] is None:
        assign(ticket_id, staff)
    with transaction() as conn:
        at = iso()
        _add_activity(conn, ticket_id, "reply", "staff", staff["id"], True, body, at)
        run(conn, "UPDATE support_tickets SET updated_at = :at WHERE id = :id", at=at, id=ticket_id)
    if ticket["chat_id"]:
        chats.add_message(ticket["chat_id"], chats.next_turn_no(ticket["chat_id"]), "staff",
                          f"{staff['name']} from Shopnest support: {body}")


def set_status(ticket_id: str, staff: dict, status: str) -> None:
    at = iso()
    with transaction() as conn:
        run(conn, "UPDATE support_tickets SET status = :s, updated_at = :at WHERE id = :id",
            s=status, at=at, id=ticket_id)
        _add_activity(conn, ticket_id, "status", "staff", staff["id"], False, f"Status set to {status}", at)


def _activity(ticket_id: str) -> list[dict]:
    return fetch_all("SELECT kind, author_type, author_id, public, body, created_at FROM ticket_activity "
                     "WHERE ticket_id = :t ORDER BY created_at, CASE kind WHEN 'created' THEN 0 "
                     "WHEN 'assigned' THEN 1 WHEN 'reply' THEN 3 ELSE 2 END", t=ticket_id)


def _add_activity(conn, ticket_id: str, kind: str, author_type: str, author_id: str | None,
                  public: bool, body: str, at: str) -> None:
    run(conn, "INSERT INTO ticket_activity (id, ticket_id, kind, author_type, author_id, public, body, created_at) "
              "VALUES (:id, :t, :k, :at_type, :a, :p, :b, :at)",
        id=new_id("TA"), t=ticket_id, k=kind, at_type=author_type, a=author_id, p=int(public), b=body, at=at)
