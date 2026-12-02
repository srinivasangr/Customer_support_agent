import json

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app.db import fetch_one
from app.main import create_app
from tests.helpers import ScriptedModel, tool_call


def client_for(replies: list[AIMessage]) -> TestClient:
    return TestClient(create_app(model=ScriptedModel(replies=replies)))


def sign_in(client: TestClient, email: str, password: str):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def events(response) -> list[dict]:
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def test_login_logout_and_lockout(fresh_db):
    with client_for([]) as client:
        assert sign_in(client, "liam.carter@example.com", "wrong").json()["detail"] == "Invalid email or password."
        assert sign_in(client, "nobody@example.com", "x").json()["detail"] == "Invalid email or password."
        assert "locked" in sign_in(client, "omar.haddad@example.com", "Demo-1007!").json()["detail"]

        assert sign_in(client, "liam.carter@example.com", "Demo-1001!").status_code == 200
        assert client.get("/api/auth/me").json()["customer"]["name"] == "Liam Carter"
        client.post("/api/auth/logout")
        assert client.get("/api/auth/me").status_code == 401

        for _ in range(5):
            sign_in(client, "sofia.martinez@example.com", "wrong")
        assert "locked" in sign_in(client, "sofia.martinez@example.com", "Demo-1002!").json()["detail"]


def test_chat_cancel_with_confirmation(fresh_db):
    replies = [
        tool_call("cancel_order", order_number="SN-2026-5003", reason="Changed my mind", refund_to="wallet"),
        AIMessage(content="Your order can be cancelled. Please confirm on the card."),
    ]
    with client_for(replies) as client:
        sign_in(client, "kenji.tanaka@example.com", "Demo-1003!")
        chat = client.post("/api/chats").json()["chat"]

        response = client.post(f"/api/chats/{chat['id']}/messages", json={"text": "Cancel my order SN-2026-5003"})
        stream = events(response)
        kinds = [e["type"] for e in stream]
        assert kinds[0] == "turn.started" and kinds[-1] == "turn.completed"
        assert "step.started" in kinds
        assert next(e for e in stream if e["type"] == "answer")["text"].startswith("Your order can be cancelled")
        confirm = next(e for e in stream if e["type"] == "confirm.required")

        status = fetch_one("SELECT status FROM orders WHERE id = 'O-5003'")["status"]
        assert status == "confirmed", "nothing changes before the customer confirms"

        decided = client.post(f"/api/chats/{chat['id']}/actions/{confirm['action_id']}",
                              json={"decision": "confirm"}).json()
        assert decided["result"]["status"] == "done"
        assert fetch_one("SELECT status FROM orders WHERE id = 'O-5003'")["status"] == "cancelled"
        assert fetch_one("SELECT balance_cents FROM wallets WHERE customer_id = 'C-1003'")["balance_cents"] == 7775

        trace = client.get(f"/api/chats/{chat['id']}/turns/1/trace").json()["trace"]
        assert [c["role"] for c in trace["llm_calls"]] == ["agent", "agent"]
        assert trace["tool_calls"][0]["tool"] == "cancel_order"
        assert trace["tokens_in"] == 200 and trace["cost_micros"] > 0

        history = client.get(f"/api/chats/{chat['id']}").json()["messages"]
        assert [m["role"] for m in history] == ["user", "assistant", "assistant"]


def test_refused_return_and_other_customers_chat(fresh_db):
    replies = [
        tool_call("request_return", order_number="SN-2026-5005", item_name="Smart Watch S5", reason="Stopped working"),
        AIMessage(content="The return window closed on 2026-11-02. I can pass this to a specialist."),
    ]
    with client_for(replies) as client:
        sign_in(client, "lukas.becker@example.com", "Demo-1005!")
        chat = client.post("/api/chats").json()["chat"]
        stream = events(client.post(f"/api/chats/{chat['id']}/messages", json={"text": "Return my watch"}))
        step = next(e for e in stream if e["type"] == "step.completed")
        assert step["ok"] is False
        assert "confirm.required" not in [e["type"] for e in stream]

        client.post("/api/auth/logout")
        sign_in(client, "liam.carter@example.com", "Demo-1001!")
        assert client.get(f"/api/chats/{chat['id']}").status_code == 404


def test_ticket_reply_from_the_desk_reaches_the_chat(fresh_db):
    replies = [
        tool_call("create_ticket", summary="Wants a person to review a refund", category="refund"),
        AIMessage(content="I've passed this to a specialist."),
    ]
    with client_for(replies) as client:
        sign_in(client, "lukas.becker@example.com", "Demo-1005!")
        chat = client.post("/api/chats").json()["chat"]
        stream = events(client.post(f"/api/chats/{chat['id']}/messages", json={"text": "I want a person"}))
        ticket_id = next(e for e in stream if e["type"] == "ticket.created")["ticket_id"]

        assert client.post("/api/desk/login", json={"email": "alex.morgan@shopnest.example",
                                                    "password": "Desk-0001!"}).status_code == 200
        assert ticket_id in [t["id"] for t in client.get("/api/desk/tickets?status=open").json()["tickets"]]
        client.post(f"/api/desk/tickets/{ticket_id}/notes", json={"body": "Checked, outside window."})
        ticket = client.post(f"/api/desk/tickets/{ticket_id}/replies",
                             json={"body": "We reviewed your case and approved a one-time exception."}).json()
        assert ticket["ticket"]["status"] == "in_progress"

        last = client.get(f"/api/chats/{chat['id']}").json()["messages"][-1]
        assert last["role"] == "staff" and "one-time exception" in last["content"]


@pytest.mark.parametrize("path", ["/api/chats", "/api/desk/tickets"])
def test_signed_out_requests_are_refused(fresh_db, path):
    with client_for([]) as client:
        assert client.get(path).status_code == 401
