import json
import uuid

from datetime import timedelta

from app.clock import iso, now
from app.db import execute, fetch_all, fetch_one

TITLE_LENGTH = 60
BUSY_SECONDS = 180   # a stuck reply frees the chat after this long


def create_chat(customer_id: str) -> dict:
    chat = {"id": str(uuid.uuid4()), "customer_id": customer_id, "title": "New chat",
            "status": "active", "created_at": iso(), "updated_at": iso()}
    execute("INSERT INTO chats (id, customer_id, title, status, created_at, updated_at) "
            "VALUES (:id, :customer_id, :title, :status, :created_at, :updated_at)", **chat)
    return chat


def list_chats(customer_id: str) -> list[dict]:
    return fetch_all("SELECT id, title, status, created_at, updated_at FROM chats "
                     "WHERE customer_id = :c ORDER BY updated_at DESC", c=customer_id)


def get_chat(customer_id: str, chat_id: str) -> dict | None:
    return fetch_one("SELECT * FROM chats WHERE id = :id AND customer_id = :c", id=chat_id, c=customer_id)


def claim(chat_id: str) -> bool:
    """Marks the chat as busy writing a reply. False if a reply is already in progress. Works across server
    instances because the database decides."""
    return execute("UPDATE chats SET busy_until = :until WHERE id = :c AND (busy_until IS NULL OR busy_until < :now)",
                   until=iso(now() + timedelta(seconds=BUSY_SECONDS)), now=iso(), c=chat_id) == 1


def release(chat_id: str) -> None:
    execute("UPDATE chats SET busy_until = NULL WHERE id = :c", c=chat_id)


def next_turn_no(chat_id: str) -> int:
    row = fetch_one("SELECT COALESCE(MAX(turn_no), 0) + 1 AS n FROM messages WHERE chat_id = :c", c=chat_id)
    return row["n"]


def add_message(chat_id: str, turn_no: int, role: str, content: str, modality: str = "chat",
                citations: list | None = None, trace_id: str | None = None) -> dict:
    message = {"id": str(uuid.uuid4()), "chat_id": chat_id, "turn_no": turn_no, "role": role,
               "modality": modality, "content": content, "citations": json.dumps(citations or []),
               "trace_id": trace_id, "created_at": iso()}
    execute("INSERT INTO messages (id, chat_id, turn_no, role, modality, content, citations, trace_id, created_at) "
            "VALUES (:id, :chat_id, :turn_no, :role, :modality, :content, :citations, :trace_id, :created_at)",
            **message)
    execute("UPDATE chats SET updated_at = :at WHERE id = :c", at=message["created_at"], c=chat_id)
    return message


def name_chat(chat_id: str, first_message: str) -> None:
    title = first_message.strip().replace("\n", " ")[:TITLE_LENGTH]
    execute("UPDATE chats SET title = :t WHERE id = :c AND title = 'New chat'", t=title, c=chat_id)


def list_messages(chat_id: str) -> list[dict]:
    rows = fetch_all("SELECT id, turn_no, role, modality, content, citations, trace_id, created_at "
                     "FROM messages WHERE chat_id = :c "
                     "ORDER BY turn_no, CASE role WHEN 'user' THEN 0 ELSE 1 END, created_at", c=chat_id)
    for row in rows:
        row["citations"] = json.loads(row["citations"])
    return rows


TRACE_JSON = ("spans", "llm_calls", "tool_calls", "verdicts")


def save_trace(trace: dict) -> None:
    row = {key: json.dumps(value) if key in TRACE_JSON else value for key, value in trace.items()}
    columns = ", ".join(row)
    execute(f"INSERT INTO traces ({columns}) VALUES ({', '.join(':' + c for c in row)})", **row)


def list_traces(chat_id: str) -> list[dict]:
    """One line per turn: enough for the answer footers and the session totals."""
    rows = fetch_all("SELECT id, turn_no, status, total_ms, first_token_ms, tokens_in, tokens_out, cost_micros, "
                     "verdicts FROM traces WHERE chat_id = :c ORDER BY turn_no", c=chat_id)
    for row in rows:
        row["verdicts"] = json.loads(row["verdicts"])
    return rows


def get_trace(chat_id: str, turn_no: int) -> dict | None:
    trace = fetch_one("SELECT * FROM traces WHERE chat_id = :c AND turn_no = :t", c=chat_id, t=turn_no)
    if trace:
        for key in TRACE_JSON:
            trace[key] = json.loads(trace[key])
    return trace
