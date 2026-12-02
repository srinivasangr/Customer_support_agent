"""Limits that protect a public demo, and the numbers behind the metrics page."""

import json
from datetime import timedelta

from app.clock import iso, now
from app.db import fetch_all, fetch_one
from app.settings import settings


def _user_messages_since(customer_id: str, since: str) -> int:
    row = fetch_one("SELECT COUNT(*) AS n FROM messages m JOIN chats c ON c.id = m.chat_id "
                    "WHERE c.customer_id = :c AND m.role = 'user' AND m.created_at >= :since",
                    c=customer_id, since=since)
    return row["n"]


def _tokens_since(customer_id: str, since: str) -> int:
    row = fetch_one("SELECT COALESCE(SUM(t.tokens_in + t.tokens_out), 0) AS n FROM traces t "
                    "JOIN chats c ON c.id = t.chat_id WHERE c.customer_id = :c AND t.started_at >= :since",
                    c=customer_id, since=since)
    return row["n"]


def _start_of_today() -> str:
    return now().strftime("%Y-%m-%dT00:00:00Z")


def spend_today_micros() -> int:
    row = fetch_one("SELECT COALESCE(SUM(cost_micros), 0) AS total FROM traces WHERE started_at >= :d",
                    d=_start_of_today())
    return row["total"]


def customer_usage(customer_id: str) -> dict:
    """Today's usage and limits for one customer. A Desk admin's reset moves the start of "today" forward."""
    customer = fetch_one("SELECT daily_token_limit, usage_reset_at, chat_blocked FROM customers WHERE id = :c",
                         c=customer_id)
    since = max(_start_of_today(), customer["usage_reset_at"] or "")
    return {
        "since": since,
        "tokens_used": _tokens_since(customer_id, since),
        "token_limit": customer["daily_token_limit"] or settings.daily_tokens_per_customer,
        "messages_used": _user_messages_since(customer_id, since),
        "message_limit": settings.messages_per_day,
        "max_message_words": settings.max_message_words,
        "blocked": bool(customer["chat_blocked"]),
    }


def limit_reached(customer_id: str) -> tuple[int, str, int] | None:
    """(HTTP status, message, seconds to wait) if this customer may not send now, otherwise None."""
    used = customer_usage(customer_id)
    if used["blocked"]:
        return 403, "Chat with the assistant is paused on your account. Please contact Shopnest support.", 0
    if spend_today_micros() >= settings.daily_spend_cap_usd * 1_000_000:
        return 503, "The assistant has reached today's usage limit. Please try again tomorrow.", 3600
    if _user_messages_since(customer_id, iso(now() - timedelta(minutes=1))) >= settings.messages_per_minute:
        return 429, "You're sending messages quickly. Please wait a minute and try again.", 60
    if used["messages_used"] >= used["message_limit"]:
        return 429, "You've reached today's message limit. Please come back tomorrow.", 3600
    if used["tokens_used"] >= used["token_limit"]:
        return 429, "You've used today's assistant allowance. Please come back tomorrow.", 3600
    return None


def too_long(text: str) -> str | None:
    """Why a message is too long, or None."""
    words = len(text.split())
    if words > settings.max_message_words:
        return f"Please keep messages under {settings.max_message_words} words (this one has {words})."
    return None


def _percentile(values: list[int], share: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round(share * (len(ordered) - 1)))]


def metrics(hours: int = 24) -> dict:
    since = iso(now() - timedelta(hours=hours))
    traces = fetch_all("SELECT status, total_ms, first_token_ms, tokens_in, tokens_out, cost_micros, tool_calls, "
                       "llm_calls, verdicts FROM traces WHERE started_at >= :since", since=since)
    totals = [t["total_ms"] for t in traces if t["total_ms"] is not None]
    first_tokens = [t["first_token_ms"] for t in traces if t["first_token_ms"] is not None]
    verdicts = [json.loads(t["verdicts"]).get("grounding", {}) for t in traces]
    tool_calls = [c for t in traces for c in json.loads(t["tool_calls"])]
    model_calls = [c for t in traces for c in json.loads(t["llm_calls"])]
    return {
        "hours": hours,
        "turns": len(traces),
        "escalated": sum(t["status"] == "escalated" for t in traces),
        "failed": sum(t["status"] == "failed" for t in traces),
        "latency_ms": {"p50": _percentile(totals, 0.5), "p95": _percentile(totals, 0.95)},
        "first_token_ms": {"p50": _percentile(first_tokens, 0.5), "p95": _percentile(first_tokens, 0.95)},
        "tokens": {"in": sum(t["tokens_in"] for t in traces), "out": sum(t["tokens_out"] for t in traces)},
        "cost_usd": round(sum(t["cost_micros"] for t in traces) / 1_000_000, 4),
        "spend_today_usd": round(spend_today_micros() / 1_000_000, 4),
        "grounding": {"checked": sum(v.get("grounded") is not None for v in verdicts),
                      "not_grounded": sum(v.get("grounded") is False for v in verdicts)},
        "tool_calls": len(tool_calls),
        "tool_failures": sum("error" in c for c in tool_calls),
        "model_failures": sum("error" in c for c in model_calls),
    }
