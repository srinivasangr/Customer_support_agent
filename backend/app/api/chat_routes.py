import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.agent.runner import remember, run_turn
from app.agent.tracing import langfuse_link
from app.api.deps import current_customer
from app.store import actions, chats, usage

router = APIRouter(prefix="/api/chats", tags=["chats"])


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    modality: Literal["chat", "voice"] = "chat"


class DecisionIn(BaseModel):
    decision: Literal["confirm", "cancel"]


def _own_chat(chat_id: str, customer: dict) -> dict:
    chat = chats.get_chat(customer["id"], chat_id)
    if chat is None:
        raise HTTPException(404, "Chat not found.")
    return chat


def _sse(event: dict) -> str:
    return f"event: {event['type']}\ndata: {json.dumps(event, default=str)}\n\n"


@router.get("")
def list_chats(customer: dict = Depends(current_customer)):
    return {"chats": chats.list_chats(customer["id"])}


@router.get("/usage")
def my_usage(customer: dict = Depends(current_customer)):
    return {"usage": usage.customer_usage(customer["id"])}


@router.post("", status_code=201)
def create_chat(customer: dict = Depends(current_customer)):
    return {"chat": chats.create_chat(customer["id"])}


@router.get("/{chat_id}")
def get_chat(chat_id: str, customer: dict = Depends(current_customer)):
    chat = _own_chat(chat_id, customer)
    return {"chat": chat, "messages": chats.list_messages(chat_id),
            "pending_actions": actions.pending_for_chat(chat_id)}


@router.post("/{chat_id}/messages")
async def send_message(chat_id: str, body: MessageIn, request: Request,
                       customer: dict = Depends(current_customer)):
    chat = _own_chat(chat_id, customer)
    problem = usage.too_long(body.text)
    if problem:
        raise HTTPException(422, problem)
    limited = usage.limit_reached(customer["id"])
    if limited:
        status, message, wait_seconds = limited
        raise HTTPException(status, message, headers={"Retry-After": str(wait_seconds)} if wait_seconds else None)
    busy: set = request.app.state.busy_chats
    if chat_id in busy:
        raise HTTPException(409, "A reply is already in progress in this chat.")
    busy.add(chat_id)

    async def stream():
        try:
            turn = run_turn(request.app.state.graph, request.app.state.judge, chat, customer,
                            body.text.strip(), body.modality)
            async for event in turn:
                yield _sse(event)
        finally:
            busy.discard(chat_id)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/{chat_id}/actions/{action_id}")
async def decide_action(chat_id: str, action_id: str, body: DecisionIn, request: Request,
                        customer: dict = Depends(current_customer)):
    _own_chat(chat_id, customer)
    result = actions.decide(customer["id"], action_id, body.decision)
    message = chats.add_message(chat_id, chats.next_turn_no(chat_id), "assistant", result["message"])
    verb = "confirmed" if body.decision == "confirm" else "declined"
    await remember(request.app.state.graph, chat_id, f"The customer {verb} the request. {result['message']}")
    return {"result": result, "message": message}


@router.get("/{chat_id}/traces")
def list_traces(chat_id: str, customer: dict = Depends(current_customer)):
    _own_chat(chat_id, customer)
    return {"traces": chats.list_traces(chat_id)}


@router.get("/{chat_id}/turns/{turn_no}/trace")
def get_trace(chat_id: str, turn_no: int, customer: dict = Depends(current_customer)):
    _own_chat(chat_id, customer)
    trace = chats.get_trace(chat_id, turn_no)
    if trace is None:
        raise HTTPException(404, "No trace for this turn.")
    trace["langfuse_url"] = langfuse_link(trace["langfuse_trace_id"])
    return {"trace": trace}
