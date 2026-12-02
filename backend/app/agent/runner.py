"""One turn: the customer's message in, a stream of events out, and everything saved."""

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.errors import GraphRecursionError

from app.agent.graph import HISTORY_MESSAGES
from app.agent import chaos
from app.agent.grounding import check_grounding, evidence_for
from app.agent.llm import text_of
from app.agent.prompts import SYSTEM_PROMPT_VERSION
from app.agent.tools import STEP_LABELS
from app.agent.tracing import TurnRecorder, flush_langfuse, langfuse_callbacks, langfuse_trace_id
from app.clock import iso, long_date, now
from app.settings import settings
from app.kb.search import keyword_search
from app.store import chats, tickets

log = logging.getLogger(__name__)

RECURSION_LIMIT = 20
UNVERIFIED_REPLY = ("I couldn't confirm that answer from our records, so I won't guess. "
                    "I can pass your question to a specialist if you'd like.")
TOO_MANY_STEPS_REPLY = "This is taking more steps than it should. I can pass your case to a specialist if you'd like."
ERROR_REPLY = "Something went wrong on our side. Please try again in a moment."
OFFLINE_REPLY = ("Our assistant is unavailable right now, so I've passed your message to our support team "
                 "(ticket {ticket}). A specialist will reply in this chat, usually within 1 business day.")
OFFLINE_HELP = "Meanwhile, this is what our help pages say: {text} [{source}]"
BACKUP_USED = {"name": "backup_model", "simulated": False, "what": "The main model failed.",
               "recovery": "The backup model answered instead."}


def event(kind: str, **data) -> dict:
    return {"type": kind, **data}


def memory_config(chat_id: str) -> dict:
    return {"configurable": {"thread_id": chat_id}}


STAFF_NOTE = "Support specialist {name} wrote to the customer in this chat: {text}"


async def remember_staff_message(graph, chat_id: str, staff_name: str, text: str) -> None:
    """Puts a Desk message into the agent's memory, marked as coming from a person, so the agent can refer
    to it and the grounding check accepts it as a fact."""
    await remember(graph, chat_id, STAFF_NOTE.format(name=staff_name, text=text))


async def remember(graph, chat_id: str, text: str) -> None:
    """Add an assistant message to the agent's memory, for things that happen outside a turn."""
    await graph.aupdate_state(memory_config(chat_id), {"messages": [AIMessage(content=text)]}, as_node="agent")


async def run_turn(graph, judge, chat: dict, customer: dict, text: str,
                   modality: str = "chat") -> AsyncIterator[dict]:
    turn_no = chats.next_turn_no(chat["id"])
    chats.add_message(chat["id"], turn_no, "user", text, modality)
    chats.name_chat(chat["id"], text)

    trace_id, started_at = str(uuid.uuid4()), iso()
    recorder = TurnRecorder()
    failures = chaos.start_turn()
    langfuse = langfuse_callbacks(trace_id)
    config = {
        "configurable": {
            "thread_id": chat["id"], "chat_id": chat["id"], "customer_id": customer["id"],
            "customer_name": customer["name"], "tier": customer["membership_tier"],
        },
        "callbacks": [recorder, *langfuse],
        "metadata": {"langfuse_session_id": chat["id"], "langfuse_user_id": customer["id"],
                     "langfuse_trace_name": "support-turn", "trace_id": trace_id, "turn_no": turn_no},
        "recursion_limit": RECURSION_LIMIT,
    }
    yield event("turn.started", turn_no=turn_no, trace_id=trace_id)

    answer, citations, status, verdicts = "", [], "done", {}
    try:
        async for item in graph.astream_events({"messages": [HumanMessage(text)]}, config, version="v2"):
            for out in _translate(item, citations):
                if out["type"] == "ticket.created":
                    status = "escalated"
                yield out

        if _backup_model_answered(recorder) and not failures:
            failures.append(BACKUP_USED)
        if failures:
            yield event("chaos", failures=failures)

        memory = (await graph.aget_state(config)).values["messages"]
        final = memory[-1]
        answer = text_of(final.content)

        if settings.grounding_check and judge is not None and answer:
            evidence = evidence_for(memory[-HISTORY_MESSAGES:], customer, long_date(now()))
            verdict = await check_grounding(judge, answer, evidence, config)
            verdicts["grounding"] = verdict
            yield event("verification", **verdict)
            if verdict["grounded"] is False:
                answer = UNVERIFIED_REPLY
                await graph.aupdate_state(config, {"messages": [AIMessage(content=answer, id=final.id)]},
                                          as_node="agent")
        yield event("answer", text=answer)

    except GraphRecursionError:
        answer, status = TOO_MANY_STEPS_REPLY, "failed"
        await _close_turn(graph, config, answer)
        yield event("error", message=answer, trace_id=trace_id)
    except Exception:
        log.exception("Turn failed (trace %s)", trace_id)
        status = "failed"
        try:
            answer, ticket = _offline_reply(chat, customer, text, modality, citations)
        except Exception:
            log.exception("Offline reply failed too (trace %s)", trace_id)
            answer, ticket = ERROR_REPLY, None
        await _close_turn(graph, config, answer)
        if ticket:
            yield event("ticket.created", **ticket)
            yield event("answer", text=answer)
        else:
            yield event("error", message=answer, trace_id=trace_id)

    if failures:
        verdicts["chaos"] = failures
    totals = recorder.totals()
    chats.save_trace({
        "id": trace_id, "chat_id": chat["id"], "turn_no": turn_no, "status": status,
        "prompt_version": SYSTEM_PROMPT_VERSION, "started_at": started_at, **totals,
        "spans": recorder.spans(), "llm_calls": recorder.llm_calls, "tool_calls": recorder.tool_calls,
        "verdicts": verdicts, "langfuse_trace_id": langfuse_trace_id(trace_id),
    })
    chats.add_message(chat["id"], turn_no, "assistant", answer, modality, citations, trace_id)
    yield event("turn.completed", turn_no=turn_no, trace_id=trace_id, status=status, **totals)
    if langfuse and settings.flush_traces_each_turn:
        await asyncio.to_thread(flush_langfuse)


def _backup_model_answered(recorder: TurnRecorder) -> bool:
    """True when a real (not simulated) main-model failure was answered by the backup model."""
    failed = [c for c in recorder.llm_calls if c["role"] == "agent" and "error" in c]
    return any("Simulated" not in c["error"] for c in failed) and any(
        c["role"] == "agent" and "error" not in c for c in recorder.llm_calls)


def _offline_reply(chat: dict, customer: dict, text: str, modality: str, citations: list) -> tuple[str, dict]:
    """When no model can answer (an outage, no internet): hand the message to a person, and add any help-page
    passage that keyword search finds. Neither needs a model. One open ticket per chat collects the messages."""
    ticket_id = tickets.open_for_chat(chat["id"])
    if ticket_id:
        tickets.add_customer_message(ticket_id, customer["id"], text)
        ticket = {"ticket_id": ticket_id, "status": "open", "reply_within": "1 business day"}
    else:
        ticket = tickets.create(customer["id"], chat["id"], "other",
                                f'The assistant was unavailable. The customer wrote: "{text}"', channel=modality)
    answer = OFFLINE_REPLY.format(ticket=ticket["ticket_id"])
    hits = keyword_search(text)
    if hits:
        passage = hits[0].passage
        answer += "\n\n" + OFFLINE_HELP.format(text=passage.text, source=passage.source)
        citations.append({"source": passage.source, "text": passage.text})
    return answer, ticket


def _translate(item: dict, citations: list) -> list[dict]:
    """Turn a LangGraph stream event into the events the browser understands."""
    kind, name = item["event"], item.get("name", "")
    if kind == "on_chat_model_stream" and item["metadata"].get("langgraph_node") == "agent":
        piece = text_of(item["data"]["chunk"].content)
        return [event("token", text=piece)] if piece else []
    if kind == "on_tool_start":
        return [event("step.started", tool=name, label=STEP_LABELS.get(name, name))]
    if kind == "on_tool_error":
        return [event("step.completed", tool=name, label=STEP_LABELS.get(name, name), ok=False)]
    if kind != "on_tool_end":
        return []

    result = _tool_result(item["data"].get("output"))
    failed = isinstance(result, dict) and ("error" in result or result.get("status") == "refused")
    out = [event("step.completed", tool=name, label=STEP_LABELS.get(name, name), ok=not failed)]
    if isinstance(result, dict):
        if result.get("status") == "needs_confirmation":
            out.append(event("confirm.required", action_id=result["action_id"], summary=result["summary"]))
        if name == "create_ticket" and "ticket_id" in result:
            out.append(event("ticket.created", **result))
        if name == "search_policies":
            citations.extend({"source": r["source"], "text": r["text"]} for r in result.get("results", []))
    return out


def _tool_result(output):
    content = getattr(output, "content", output)
    try:
        return json.loads(content) if isinstance(content, str) else content
    except ValueError:
        return content


async def _close_turn(graph, config: dict, answer: str) -> None:
    """After a failure, leave the memory valid: every tool call answered, then the apology."""
    try:
        messages = (await graph.aget_state(config)).values.get("messages", [])
        last = messages[-1] if messages else None
        unanswered = getattr(last, "tool_calls", None) or []
        closing = [ToolMessage(content="Not run.", tool_call_id=c["id"]) for c in unanswered]
        await graph.aupdate_state(config, {"messages": [*closing, AIMessage(content=answer)]}, as_node="agent")
    except Exception:
        log.exception("Could not close the failed turn")
