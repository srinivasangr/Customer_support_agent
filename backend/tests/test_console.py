"""Per-customer limits, the Desk console, and what happens when no model can answer."""

import json

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app.db import fetch_all
from app.main import create_app
from app.settings import settings
from tests.helpers import ScriptedModel

LIAM = ("liam.carter@example.com", "Demo-1001!")
ALEX = ("alex.morgan@shopnest.example", "Desk-0001!")      # support agent
JORDAN = ("jordan.lee@shopnest.example", "Admin-0002!")     # Desk admin


class BrokenModel(ScriptedModel):
    """Every call fails, like a provider outage or no internet."""

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        raise ConnectionError("network is unreachable")


def customer_login(client: TestClient, who=LIAM) -> None:
    assert client.post("/api/auth/login", json={"email": who[0], "password": who[1]}).status_code == 200


def desk_login(client: TestClient, who) -> None:
    assert client.post("/api/desk/login", json={"email": who[0], "password": who[1]}).status_code == 200


def send(client: TestClient, chat_id: str, text: str):
    return client.post(f"/api/chats/{chat_id}/messages", json={"text": text})


def events(response) -> list[dict]:
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def test_long_messages_are_refused(fresh_db):
    with TestClient(create_app(model=ScriptedModel(replies=[]))) as client:
        customer_login(client)
        chat = client.post("/api/chats").json()["chat"]
        response = send(client, chat["id"], "word " * (settings.max_message_words + 1))
    assert response.status_code == 422 and "under 300 words" in response.json()["detail"]


def test_daily_token_limit_and_admin_reset(fresh_db, monkeypatch):
    monkeypatch.setattr(settings, "daily_tokens_per_customer", 100)   # one scripted turn uses 120
    model = ScriptedModel(replies=[AIMessage(content="One."), AIMessage(content="Two.")])
    with TestClient(create_app(model=model)) as client:
        customer_login(client)
        chat = client.post("/api/chats").json()["chat"]
        assert send(client, chat["id"], "first").status_code == 200
        assert client.get("/api/chats/usage").json()["usage"]["tokens_used"] == 120

        blocked = send(client, chat["id"], "second")
        assert blocked.status_code == 429 and "allowance" in blocked.json()["detail"]

        desk_login(client, JORDAN)
        client.post("/api/desk/customers/C-1001/reset-usage")
        assert send(client, chat["id"], "second").status_code == 200


def test_only_admins_change_limits_and_pause_chat(fresh_db):
    with TestClient(create_app(model=ScriptedModel(replies=[]))) as client:
        assert client.get("/api/desk/customers").status_code == 401
        desk_login(client, ALEX)
        assert client.get("/api/desk/customers").status_code == 200
        assert client.post("/api/desk/customers/C-1001/block", json={"blocked": True}).status_code == 403

        desk_login(client, JORDAN)
        limit = client.put("/api/desk/customers/C-1001/token-limit", json={"tokens_per_day": 50_000})
        assert limit.json()["usage"]["token_limit"] == 50_000
        assert client.post("/api/desk/customers/C-1001/block", json={"blocked": True}).status_code == 200

        customer_login(client)
        chat = client.post("/api/chats").json()["chat"]
        assert send(client, chat["id"], "hello").status_code == 403

    actions = [row["action"] for row in fetch_all("SELECT action FROM staff_audit ORDER BY created_at")]
    assert actions == ["set_token_limit", "pause_chat"]


def test_when_no_model_answers_a_person_takes_over(fresh_db):
    with TestClient(create_app(model=BrokenModel(replies=[]), fallback=BrokenModel(replies=[]))) as client:
        customer_login(client)
        chat = client.post("/api/chats").json()["chat"]
        first = events(send(client, chat["id"], "How long does a refund to my card take?"))
        second = events(send(client, chat["id"], "Hello?"))

    answer = next(e for e in first if e["type"] == "answer")["text"]
    ticket = next(e for e in first if e["type"] == "ticket.created")["ticket_id"]
    assert f"ticket {ticket}" in answer and "Refunds policy" in answer   # help page found without any model
    assert next(e for e in second if e["type"] == "ticket.created")["ticket_id"] == ticket   # one ticket per chat
    notes = fetch_all("SELECT body FROM ticket_activity WHERE ticket_id = :t AND kind = 'note'", t=ticket)
    assert notes[0]["body"] == "Customer wrote: Hello?"


def test_staff_can_read_message_and_delete_conversations(fresh_db):
    model = ScriptedModel(replies=[AIMessage(content="Hi Liam!"), AIMessage(content="Alex said it's on the way.")])
    with TestClient(create_app(model=model)) as client:
        customer_login(client)
        chat = client.post("/api/chats").json()["chat"]
        send(client, chat["id"], "hello")

        desk_login(client, ALEX)
        listed = client.get("/api/desk/conversations", params={"q": "liam"}).json()["conversations"]
        assert [c["id"] for c in listed] == [chat["id"]]
        client.post(f"/api/desk/conversations/{chat['id']}/messages", json={"body": "Your parcel ships today."})
        assert client.delete(f"/api/desk/conversations/{chat['id']}").status_code == 403   # agents can't delete

        roles = [m["role"] for m in client.get(f"/api/chats/{chat['id']}").json()["messages"]]
        assert roles == ["user", "assistant", "staff"]
        send(client, chat["id"], "what did support say?")
        sent = client.get(f"/api/chats/{chat['id']}/turns/3/trace").json()["trace"]["llm_calls"][0]["messages_sent"]
        assert any("Your parcel ships today." in m["content"] for m in sent)

        desk_login(client, JORDAN)
        assert client.delete(f"/api/desk/conversations/{chat['id']}").status_code == 200
        assert client.get(f"/api/chats/{chat['id']}").status_code == 404
