import json

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from app.agent import chaos
from app.kb.search import search_policies
from app.main import create_app
from app.settings import settings
from tests.helpers import ScriptedModel, tool_call


@pytest.fixture(autouse=True)
def no_chaos():
    chaos.reset()
    yield
    chaos.reset()


def run_turn(client: TestClient, text: str) -> tuple[list[dict], dict]:
    chat = client.post("/api/chats").json()["chat"]
    response = client.post(f"/api/chats/{chat['id']}/messages", json={"text": text})
    events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
    trace = client.get(f"/api/chats/{chat['id']}/turns/1/trace").json()["trace"]
    return events, trace


def sign_in(client: TestClient, email: str, password: str) -> None:
    assert client.post("/api/auth/login", json={"email": email, "password": password}).status_code == 200


def test_backup_model_answers_when_the_main_model_fails(fresh_db):
    chaos.switch("model_timeout", True)
    main = ScriptedModel(replies=[AIMessage(content="never used")])
    backup = ScriptedModel(replies=[AIMessage(content="Answer from the backup model.")])
    with TestClient(create_app(model=main, fallback=backup)) as client:
        sign_in(client, "liam.carter@example.com", "Demo-1001!")
        events, trace = run_turn(client, "Hello")
    assert next(e for e in events if e["type"] == "answer")["text"] == "Answer from the backup model."
    assert "timed out" in trace["llm_calls"][0]["error"]
    assert "error" not in trace["llm_calls"][1]
    shown = next(e for e in events if e["type"] == "chaos")["failures"]
    assert [f["name"] for f in shown] == ["model_timeout"]
    assert trace["verdicts"]["chaos"] == shown


def test_failed_tool_is_retried_once_then_reported(fresh_db):
    chaos.switch("tool_failure", True)
    model = ScriptedModel(replies=[tool_call("get_order", order_number="SN-2026-5001"),
                                   AIMessage(content="I can't reach your order details right now.")])
    with TestClient(create_app(model=model)) as client:
        sign_in(client, "liam.carter@example.com", "Demo-1001!")
        events, trace = run_turn(client, "Where is my order SN-2026-5001?")
    assert [c["tool"] for c in trace["tool_calls"]] == ["get_order", "get_order"]
    assert all("error" in c for c in trace["tool_calls"])
    assert any(e["type"] == "step.completed" and e["ok"] is False for e in events)
    assert next(e for e in events if e["type"] == "answer")["text"].startswith("I can't reach")
    assert [f["name"] for f in next(e for e in events if e["type"] == "chaos")["failures"]] == ["tool_failure"]


def test_policy_search_falls_back_to_keywords(fresh_db):
    chaos.switch("search_down", True)
    hits = search_policies("does wallet credit expire")
    assert hits and hits[0].passage.source == "Shopnest wallet > Expiry and withdrawals"
    assert hits[0].similarity == 0


def test_switched_off_failures_never_fire(fresh_db):
    model = ScriptedModel(replies=[AIMessage(content="Hi!")])
    with TestClient(create_app(model=model)) as client:
        sign_in(client, "liam.carter@example.com", "Demo-1001!")
        events, trace = run_turn(client, "Hello")
    assert not any(e["type"] == "chaos" for e in events)
    assert "chaos" not in trace["verdicts"]


def test_message_rate_limit(fresh_db, monkeypatch):
    monkeypatch.setattr(settings, "messages_per_minute", 1)
    model = ScriptedModel(replies=[AIMessage(content="Hi!")])
    with TestClient(create_app(model=model)) as client:
        sign_in(client, "liam.carter@example.com", "Demo-1001!")
        chat = client.post("/api/chats").json()["chat"]
        assert client.post(f"/api/chats/{chat['id']}/messages", json={"text": "one"}).status_code == 200
        second = client.post(f"/api/chats/{chat['id']}/messages", json={"text": "two"})
    assert second.status_code == 429 and second.headers["Retry-After"] == "60"


def test_only_demo_operators_use_admin_controls(fresh_db):
    with TestClient(create_app(model=ScriptedModel(replies=[]))) as client:
        sign_in(client, "liam.carter@example.com", "Demo-1001!")
        assert client.get("/api/admin/chaos").status_code == 403

        sign_in(client, "operator@shopnest.example", "Operator-1000!")
        failures = client.put("/api/admin/chaos", json={"name": "slow_tools", "on": True}).json()["failures"]
        assert {"name": "slow_tools", "on": True} in [{k: f[k] for k in ("name", "on")} for f in failures]
        assert client.get("/api/admin/metrics").json()["metrics"]["turns"] == 0
