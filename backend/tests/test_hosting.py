"""Behaviour that matters when the backend runs as several serverless instances behind CloudFront."""

from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import settings
from app.store import chats
from scripts.seed import seed_if_empty
from tests.helpers import ScriptedModel


def test_one_reply_at_a_time_is_enforced_by_the_database(fresh_db):
    chat = chats.create_chat("C-1001")
    assert chats.claim(chat["id"]) is True
    assert chats.claim(chat["id"]) is False      # a second instance can't start a reply in the same chat
    chats.release(chat["id"])
    assert chats.claim(chat["id"]) is True


def test_only_requests_through_cloudfront_are_served(fresh_db, monkeypatch):
    monkeypatch.setattr(settings, "origin_secret", "from-cloudfront")
    with TestClient(create_app(model=ScriptedModel(replies=[]))) as client:
        assert client.get("/api/health").status_code == 200            # the start-up check stays open
        assert client.get("/api/auth/me").status_code == 404
        assert client.get("/api/auth/me", headers={"X-Origin-Verify": "from-cloudfront"}).status_code == 401


def test_seed_if_empty_leaves_existing_data_alone(fresh_db):
    chats.create_chat("C-1001")
    assert seed_if_empty() is False
    assert len(chats.list_chats("C-1001")) == 1
