from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.agent.runner import remember_staff_message
from app.api.auth_routes import LoginIn
from app.api.deps import current_staff, desk_admin, sign_in, sign_out
from app.store import chats, console, tickets, usage

router = APIRouter(prefix="/api/desk", tags=["desk"])

TicketStatus = Literal["open", "in_progress", "closed"]


class TextIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


class StatusIn(BaseModel):
    status: TicketStatus


def _ticket(ticket_id: str) -> dict:
    ticket = tickets.detail(ticket_id)
    if ticket is None:
        raise HTTPException(404, "Ticket not found.")
    return ticket


@router.post("/login")
def login(body: LoginIn, response: Response):
    return {"staff": sign_in("staff", body.email, body.password, response)}


@router.post("/logout")
def logout(request: Request, response: Response):
    sign_out("staff", request, response)
    return {"ok": True}


@router.get("/me")
def me(staff: dict = Depends(current_staff)):
    return {"staff": staff}


@router.get("/tickets")
def queue(status: TicketStatus | None = None, staff: dict = Depends(current_staff)):
    return {"tickets": tickets.queue(status)}


@router.get("/tickets/{ticket_id}")
def ticket_detail(ticket_id: str, staff: dict = Depends(current_staff)):
    return {"ticket": _ticket(ticket_id)}


@router.post("/tickets/{ticket_id}/assign")
def assign(ticket_id: str, staff: dict = Depends(current_staff)):
    _ticket(ticket_id)
    tickets.assign(ticket_id, staff)
    return {"ticket": _ticket(ticket_id)}


@router.post("/tickets/{ticket_id}/notes")
def add_note(ticket_id: str, body: TextIn, staff: dict = Depends(current_staff)):
    _ticket(ticket_id)
    tickets.add_note(ticket_id, staff, body.body)
    return {"ticket": _ticket(ticket_id)}


@router.post("/tickets/{ticket_id}/replies")
async def reply(ticket_id: str, body: TextIn, request: Request, staff: dict = Depends(current_staff)):
    ticket = _ticket(ticket_id)
    tickets.reply(ticket_id, staff, body.body)
    if ticket["chat_id"]:
        await _tell_agent(request, ticket["chat_id"], staff, body.body)
    return {"ticket": _ticket(ticket_id)}


@router.post("/tickets/{ticket_id}/status")
def set_status(ticket_id: str, body: StatusIn, staff: dict = Depends(current_staff)):
    _ticket(ticket_id)
    tickets.set_status(ticket_id, staff, body.status)
    return {"ticket": _ticket(ticket_id)}


# ---------- console: conversations, customers, usage ----------

class LimitIn(BaseModel):
    tokens_per_day: int | None = Field(default=None, ge=1000, le=10_000_000)   # None = the default


class BlockIn(BaseModel):
    blocked: bool


def _staff_line(staff: dict, text: str) -> str:
    return f"{staff['name']} from Shopnest support: {text}"


async def _tell_agent(request: Request, chat_id: str, staff: dict, text: str) -> None:
    """Puts a staff message into the agent's memory, so its next answer knows what support said."""
    await remember_staff_message(request.app.state.graph, chat_id, staff["name"], text)


def _conversation(chat_id: str) -> dict:
    chat = console.conversation(chat_id)
    if chat is None:
        raise HTTPException(404, "Conversation not found.")
    return chat


def _customer(customer_id: str) -> None:
    if not console.customer_exists(customer_id):
        raise HTTPException(404, "Customer not found.")


@router.get("/overview")
def overview(hours: int = 24, staff: dict = Depends(current_staff)):
    return {"metrics": usage.metrics(hours), "audit": console.audit_log(20)}


@router.get("/conversations")
def conversations(q: str = "", customer_id: str | None = None, staff: dict = Depends(current_staff)):
    return {"conversations": console.conversations(q, customer_id)}


@router.get("/conversations/{chat_id}")
def conversation(chat_id: str, staff: dict = Depends(current_staff)):
    return {"conversation": _conversation(chat_id)}


@router.post("/conversations/{chat_id}/messages")
async def message_customer(chat_id: str, body: TextIn, request: Request, staff: dict = Depends(current_staff)):
    """Write to the customer directly in their chat. The agent sees it too."""
    _conversation(chat_id)
    chats.add_message(chat_id, chats.next_turn_no(chat_id), "staff", _staff_line(staff, body.body))
    await _tell_agent(request, chat_id, staff, body.body)
    console.audit(staff, "message_customer", chat_id, body.body[:200])
    return {"conversation": _conversation(chat_id)}


@router.delete("/conversations/{chat_id}")
async def delete_conversation(chat_id: str, request: Request, staff: dict = Depends(desk_admin)):
    chat = _conversation(chat_id)
    console.delete_conversation(chat_id)
    await request.app.state.graph.checkpointer.adelete_thread(chat_id)
    console.audit(staff, "delete_chat", chat_id, f"{chat['customer_name']}: {chat['title']}")
    return {"ok": True}


@router.get("/customers")
def customers(staff: dict = Depends(current_staff)):
    return {"customers": console.customers()}


@router.put("/customers/{customer_id}/token-limit")
def set_token_limit(customer_id: str, body: LimitIn, staff: dict = Depends(desk_admin)):
    _customer(customer_id)
    console.set_token_limit(customer_id, body.tokens_per_day)
    console.audit(staff, "set_token_limit", customer_id, str(body.tokens_per_day or "default"))
    return {"usage": usage.customer_usage(customer_id)}


@router.post("/customers/{customer_id}/reset-usage")
def reset_usage(customer_id: str, staff: dict = Depends(desk_admin)):
    _customer(customer_id)
    console.reset_usage(customer_id)
    console.audit(staff, "reset_usage", customer_id)
    return {"usage": usage.customer_usage(customer_id)}


@router.post("/customers/{customer_id}/block")
def block(customer_id: str, body: BlockIn, staff: dict = Depends(desk_admin)):
    _customer(customer_id)
    console.set_blocked(customer_id, body.blocked)
    console.audit(staff, "pause_chat" if body.blocked else "resume_chat", customer_id)
    return {"usage": usage.customer_usage(customer_id)}


@router.post("/customers/{customer_id}/unlock")
def unlock(customer_id: str, staff: dict = Depends(desk_admin)):
    _customer(customer_id)
    console.unlock(customer_id)
    console.audit(staff, "unlock_sign_in", customer_id)
    return {"ok": True}
