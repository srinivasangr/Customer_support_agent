"""What happened inside a turn: kept in our own traces table (the drawer), and sent to Langfuse if enabled."""

import json
import logging
import re
import time
from uuid import UUID

from langchain_core.callbacks import AsyncCallbackHandler
from langchain_core.messages import BaseMessage

from app.agent.llm import text_of
from app.agent.tools import TOOLS
from app.settings import settings

log = logging.getLogger(__name__)

TOOL_NAMES = [t.name for t in TOOLS]


def price_of(model: str) -> tuple[float, float]:
    """Dollars per million tokens (input, output) for a model."""
    return settings.model_prices.get(model, (settings.price_input_per_million, settings.price_output_per_million))


def cost_micros(model: str, tokens_in: int, tokens_out: int) -> int:
    """Price is dollars per million tokens, so tokens x price = millionths of a dollar."""
    price_in, price_out = price_of(model)
    return round(tokens_in * price_in + tokens_out * price_out)


def _message(message: BaseMessage) -> dict:
    entry = {"role": message.type, "content": text_of(message.content)}
    if getattr(message, "tool_calls", None):
        entry["tool_calls"] = [{"name": c["name"], "args": c["args"]} for c in message.tool_calls]
    if message.type == "tool":
        entry["tool"] = message.name
    return entry


def _parse(content):
    try:
        return json.loads(content)
    except (TypeError, ValueError):
        return content


class TurnRecorder(AsyncCallbackHandler):
    def __init__(self):
        self.started = time.perf_counter()
        self.first_token_ms: int | None = None
        self.llm_calls: list[dict] = []
        self.tool_calls: list[dict] = []
        self._open: dict[UUID, dict] = {}

    def elapsed_ms(self) -> int:
        return round((time.perf_counter() - self.started) * 1000)

    async def on_chat_model_start(self, serialized, messages, *, run_id, tags=None, metadata=None, **kwargs):
        role = "judge" if tags and "judge" in tags else "agent"
        self._open[run_id] = {
            "role": role,
            "model": (metadata or {}).get("ls_model_name", ""),
            "start_ms": self.elapsed_ms(),
            "first_token_ms": None,
            "tools_offered": TOOL_NAMES if role == "agent" else [],
            "messages_sent": [_message(m) for m in messages[0]],
        }

    async def on_llm_new_token(self, token, *, run_id, **kwargs):
        call = self._open.get(run_id)
        if call and call["first_token_ms"] is None:
            call["first_token_ms"] = self.elapsed_ms()
            if call["role"] == "agent" and self.first_token_ms is None and token:
                self.first_token_ms = call["first_token_ms"]

    async def on_llm_end(self, response, *, run_id, **kwargs):
        call = self._open.pop(run_id, None)
        if call is None:
            return
        message = response.generations[0][0].message
        usage = getattr(message, "usage_metadata", None) or {}
        tokens_in, tokens_out = usage.get("input_tokens", 0), usage.get("output_tokens", 0)
        call.update(ms=self.elapsed_ms() - call["start_ms"], response=_message(message),
                    tokens_in=tokens_in, tokens_out=tokens_out,
                    cost_micros=cost_micros(call["model"], tokens_in, tokens_out))
        self.llm_calls.append(call)

    async def on_llm_error(self, error, *, run_id, **kwargs):
        call = self._open.pop(run_id, None)
        if call:
            call.update(ms=self.elapsed_ms() - call["start_ms"], error=str(error), tokens_in=0, tokens_out=0,
                        cost_micros=0)
            self.llm_calls.append(call)

    async def on_chain_start(self, serialized, inputs, *, run_id, name=None, **kwargs):
        if (name or (serialized or {}).get("name")) == "model_health":
            self._open[run_id] = {"role": "agent", "model": "main model", "start_ms": self.elapsed_ms(),
                                  "tools_offered": TOOL_NAMES, "messages_sent": []}

    async def on_chain_end(self, outputs, *, run_id, **kwargs):
        self._open.pop(run_id, None)

    async def on_chain_error(self, error, *, run_id, **kwargs):
        call = self._open.pop(run_id, None)
        if call:
            call.update(ms=self.elapsed_ms() - call["start_ms"], error=str(error), tokens_in=0, tokens_out=0,
                        cost_micros=0, first_token_ms=None)
            self.llm_calls.append(call)

    async def on_tool_start(self, serialized, input_str, *, run_id, inputs=None, **kwargs):
        self._open[run_id] = {"tool": serialized.get("name", ""), "args": inputs or _parse(input_str),
                              "start_ms": self.elapsed_ms()}

    async def on_tool_end(self, output, *, run_id, **kwargs):
        call = self._open.pop(run_id, None)
        if call:
            call.update(ms=self.elapsed_ms() - call["start_ms"], result=_parse(getattr(output, "content", output)))
            self.tool_calls.append(call)

    async def on_tool_error(self, error, *, run_id, **kwargs):
        call = self._open.pop(run_id, None)
        if call:
            call.update(ms=self.elapsed_ms() - call["start_ms"], error=str(error))
            self.tool_calls.append(call)

    def totals(self) -> dict:
        return {
            "total_ms": self.elapsed_ms(),
            "first_token_ms": self.first_token_ms,
            "tokens_in": sum(c["tokens_in"] for c in self.llm_calls),
            "tokens_out": sum(c["tokens_out"] for c in self.llm_calls),
            "cost_micros": sum(c["cost_micros"] for c in self.llm_calls),
        }

    def spans(self) -> list[dict]:
        spans = [{"name": c["role"], "kind": "model", "start_ms": c["start_ms"], "dur_ms": c["ms"],
                  "ok": "error" not in c} for c in self.llm_calls]
        spans += [{"name": c["tool"], "kind": "tool", "start_ms": c["start_ms"], "dur_ms": c["ms"],
                   "ok": "error" not in c} for c in self.tool_calls]
        return sorted(spans, key=lambda s: s["start_ms"])


_langfuse_started = False


_switch = {"value": True, "checked_at": 0.0}
SWITCH_CACHE_SECONDS = 60


def _switched_on() -> bool:
    """On AWS, Langfuse runs only when needed: an SSM parameter says whether it is on. Checked once a minute."""
    if not settings.langfuse_switch_parameter:
        return True
    if time.monotonic() - _switch["checked_at"] > SWITCH_CACHE_SECONDS:
        try:
            import boto3

            ssm = boto3.client("ssm", region_name=settings.aws_region)
            value = ssm.get_parameter(Name=settings.langfuse_switch_parameter)["Parameter"]["Value"]
            _switch["value"] = value.strip().lower() == "on"
        except Exception as error:
            log.warning("Could not read the Langfuse switch, treating it as off: %s", error)
            _switch["value"] = False
        _switch["checked_at"] = time.monotonic()
    return _switch["value"]


def langfuse_enabled() -> bool:
    return bool(settings.langfuse_public_key and settings.langfuse_secret_key) and _switched_on()


def langfuse_callbacks(turn_id: str) -> list:
    """A Langfuse handler for one turn, or nothing if Langfuse is not configured. Every model and tool call
    of the turn, including the grounding check, goes into the same Langfuse trace."""
    global _langfuse_started
    if not langfuse_enabled():
        return []
    from langfuse import Langfuse
    from langfuse.langchain import CallbackHandler

    if not _langfuse_started:
        Langfuse(public_key=settings.langfuse_public_key, secret_key=settings.langfuse_secret_key,
                 base_url=settings.langfuse_base_url, environment=settings.langfuse_environment)
        _langfuse_started = True
    return [CallbackHandler(public_key=settings.langfuse_public_key,
                            trace_context={"trace_id": langfuse_trace_id(turn_id)})]


def langfuse_trace_id(turn_id: str) -> str | None:
    """The Langfuse trace id for one of our turns: derived from our id, so it is known before the turn runs."""
    if not langfuse_enabled():
        return None
    from langfuse import Langfuse

    return Langfuse.create_trace_id(seed=turn_id)


def langfuse_link(trace_id: str | None) -> str | None:
    """Built locally: asking Langfuse for the link would add a network call to every turn."""
    if not trace_id or not settings.langfuse_project_id:
        return None
    base = settings.langfuse_public_url or settings.langfuse_base_url
    return f"{base.rstrip('/')}/project/{settings.langfuse_project_id}/traces/{trace_id}"


def flush_langfuse() -> None:
    if _langfuse_started:
        from langfuse import get_client

        get_client(public_key=settings.langfuse_public_key).flush()


def sync_langfuse_prices() -> None:
    """Gives Langfuse the same model prices the app uses, so its cost columns are right. Replaces the definitions
    this app created before; Langfuse's built-in models are left alone. Prices apply to traces from now on."""
    if not langfuse_enabled():
        return
    import httpx

    base = f"{settings.langfuse_base_url.rstrip('/')}/api/public/models"
    auth = (settings.langfuse_public_key, settings.langfuse_secret_key)
    try:
        with httpx.Client(auth=auth, timeout=10) as client:
            existing = client.get(base, params={"limit": 100}).raise_for_status().json()["data"]
            for model, (price_in, price_out) in settings.model_prices.items():
                for old in existing:
                    if old["modelName"] == model and not old["isLangfuseManaged"]:
                        client.delete(f"{base}/{old['id']}").raise_for_status()
                client.post(base, json={
                    "modelName": model, "matchPattern": f"(?i)^(models/)?{re.escape(model)}$", "unit": "TOKENS",
                    "inputPrice": price_in / 1_000_000, "outputPrice": price_out / 1_000_000,
                }).raise_for_status()
        log.info("Langfuse model prices updated for %s", ", ".join(settings.model_prices))
    except Exception as error:
        log.warning("Could not update Langfuse model prices: %s", error)

