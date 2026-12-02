"""Demo-only failure switches, to show how the agent behaves when something breaks.

Each switch is on or off. Only demo operators can change them. The switches live in the database, so every
server instance (several on Lambda) sees the same ones. Every failure that fires during a turn is logged with how
the system recovered, so the chat and the observability drawer can show it.
"""

import time
from contextvars import ContextVar

from app.db import execute, fetch_all

SLOW_TOOL_SECONDS = 3

FAILURES = {
    "model_timeout": "The main model times out.",
    "model_rate_limit": "The main model is rate limited.",
    "tool_failure": "Account tools (orders, wallet, tickets) fail.",
    "slow_tools": "Account tools take a few seconds longer.",
    "search_down": "Meaning-based policy search is down.",
}

RECOVERY = {
    "model_timeout": "The backup model answered instead.",
    "model_rate_limit": "The backup model answered instead.",
    "tool_failure": "The tool was retried once; then the agent said it couldn't check right now.",
    "slow_tools": f"Each account tool took {SLOW_TOOL_SECONDS} seconds longer; the answer was slower.",
    "search_down": "Keyword search answered on its own.",
}

_turn: ContextVar[tuple[dict[str, bool], list[dict]] | None] = ContextVar("chaos_turn", default=None)


class SimulatedFailure(Exception):
    pass


def _switches() -> dict[str, bool]:
    on = {row["name"] for row in fetch_all("SELECT name FROM chaos_switches WHERE enabled = 1")}
    return {name: name in on for name in FAILURES}


def current() -> list[dict]:
    switches = _switches()
    return [{"name": name, "description": text, "on": switches[name]} for name, text in FAILURES.items()]


def switch(name: str, on: bool) -> None:
    if name not in FAILURES:
        raise KeyError(name)
    execute("INSERT INTO chaos_switches (name, enabled) VALUES (:n, :e) "
            "ON CONFLICT (name) DO UPDATE SET enabled = :e", n=name, e=int(on))


def reset() -> None:
    execute("UPDATE chaos_switches SET enabled = 0")


def start_turn() -> list[dict]:
    """Reads the switches once for this turn and starts a fresh log. Model and tool calls run in the same
    context, so they see these switches and add to the log."""
    fired: list[dict] = []
    _turn.set((_switches(), fired))
    return fired


def _happens(name: str) -> bool:
    turn = _turn.get()
    switches, fired = turn if turn else (_switches(), None)
    if not switches[name]:
        return False
    if fired is not None and all(f["name"] != name for f in fired):
        fired.append({"name": name, "simulated": True, "what": FAILURES[name], "recovery": RECOVERY[name]})
    return True


def check_model(value):
    """Placed in front of the main model. Passes the input through, or fails as switched on."""
    if _happens("model_timeout"):
        raise SimulatedFailure("Simulated: the main model timed out.")
    if _happens("model_rate_limit"):
        raise SimulatedFailure("Simulated: the main model is rate limited (429).")
    return value


def check_tool() -> None:
    if _happens("slow_tools"):
        time.sleep(SLOW_TOOL_SECONDS)
    if _happens("tool_failure"):
        raise SimulatedFailure("Simulated: the account service is unavailable.")


def check_search() -> None:
    if _happens("search_down"):
        raise SimulatedFailure("Simulated: meaning-based search is down.")
