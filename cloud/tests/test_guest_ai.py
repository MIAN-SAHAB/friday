"""Guest sign-in (email only), upgrading a guest, merging a guest into an existing account,
and the cloud chat (Gemini, faked here)."""

import dataclasses
import json
import re

import httpx
import pytest
from fastapi.testclient import TestClient
from test_cloud import client, link, signup_and_verify  # noqa: F401  (fixture + helpers)


@pytest.fixture
def gemini(monkeypatch):
    """Fake Gemini OpenAI-compatible endpoint; records the requests it got."""
    from friday_cloud import ai
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body)
        assert request.headers["authorization"] == "Bearer test-key"
        chunks = [{"choices": [{"delta": {"content": p}}]} for p in ("Hey ", "there!")]
        sse = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
        return httpx.Response(200, text=sse, headers={"content-type": "text/event-stream"})

    real = httpx.AsyncClient
    monkeypatch.setattr(ai.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr(ai, "config", dataclasses.replace(ai.config, gemini_api_key="test-key"))
    return seen


def events(text: str) -> list[dict]:
    return [json.loads(m) for m in re.findall(r"^data: (.+)$", text, re.MULTILINE)]


def test_guest_needs_only_an_email(client):  # noqa: F811
    c = client
    assert c.post("/api/auth/guest", json={"email": "nope"}).status_code == 400
    r = c.post("/api/auth/guest", json={"email": "Guest@Example.com"})
    assert r.status_code == 200 and "fr_session" in r.cookies
    me = c.get("/api/me").json()["user"]
    assert me["guest"] is True and me["email"] == "guest@example.com"
    assert c.post("/api/environments", json={"name": "Work"}).status_code == 200  # guests can use it
    # no password exists, so nobody can "log in" as this guest from elsewhere
    assert c.post("/api/auth/login", json={"email": "guest@example.com", "password": "x" * 8}).status_code == 401


def test_desktop_sign_in_works_for_guests_without_onboarding(client):  # noqa: F811
    c = client
    c.post("/api/auth/guest", json={"email": "g@example.com"})
    r = c.get("/api/device/authorize", params={"redirect_uri": "http://127.0.0.1:8765/api/account/callback",
                                               "state": "s"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("http://127.0.0.1:8765/")


def test_upgrade_keeps_the_same_account_and_data(client, gemini):  # noqa: F811
    c = client
    c.post("/api/auth/guest", json={"email": "g@example.com"})
    gid = c.get("/api/me").json()["user"]["id"]
    c.post("/api/environments", json={"name": "Thesis"})
    c.post("/api/chats/send", json={"text": "hello"})
    r = c.post("/api/auth/upgrade", json={"email": "real@example.com", "password": "correct horse 1"})
    assert r.json()["verify_sent"]
    assert c.get("/api/environments").status_code == 403          # confirm the email first
    c.get(link(c, "/api/auth/verify"), follow_redirects=False)
    me = c.get("/api/me").json()
    assert me["user"]["id"] == gid and me["user"]["guest"] is False
    assert [e["name"] for e in me["environments"]] == ["Thesis"]
    assert len(c.get("/api/chats").json()) == 1
    r = c.post("/api/auth/login", json={"email": "real@example.com", "password": "correct horse 1"})
    assert r.status_code == 200


def test_upgrade_to_an_existing_email_is_refused(client):  # noqa: F811
    c = client
    signup_and_verify(c, email="taken@example.com")
    c.post("/api/auth/logout")
    c.cookies.clear()
    c.post("/api/auth/guest", json={"email": "taken@example.com"})
    r = c.post("/api/auth/upgrade", json={"email": "taken@example.com", "password": "another pw 1"})
    assert r.status_code == 409


def test_signing_in_as_guest_moves_guest_data_into_the_account(client, gemini):  # noqa: F811
    c = client
    signup_and_verify(c, email="ali@example.com")
    c.post("/api/environments", json={"name": "Work"})
    c.post("/api/auth/logout")
    c.cookies.clear()
    c.post("/api/auth/guest", json={"email": "ali@example.com"})
    gid = c.get("/api/me").json()["user"]["id"]
    c.post("/api/environments", json={"name": "Work"})       # same name: merged, not duplicated
    c.post("/api/environments", json={"name": "Garden"})
    c.post("/api/chats/send", json={"text": "plant ideas?"})
    r = c.post("/api/auth/login", json={"email": "ali@example.com", "password": "correct horse 1"})
    assert r.status_code == 200
    me = c.get("/api/me").json()
    assert sorted(e["name"] for e in me["environments"]) == ["Garden", "Work"]
    assert me["user"]["absorbed"] == [gid]                    # the desktop app adopts its data
    assert [ch["title"] for ch in c.get("/api/chats").json()] == ["plant ideas?"]


def test_cloud_chat_streams_saves_and_remembers_context(client, gemini):  # noqa: F811
    c = client
    signup_and_verify(c)
    c.put("/api/onboarding", json={"answers": {"name": "Ali", "role": "Designer"}})
    r = c.post("/api/chats/send", json={"text": "hi Friday"})
    evs = events(r.text)
    assert "".join(e.get("t", "") for e in evs) == "Hey there!" and evs[-1]["done"]
    chat_id = evs[-1]["chat_id"]
    sys_prompt = gemini[0]["messages"][0]["content"]
    assert "Ali" in sys_prompt and "Designer" in sys_prompt
    c.post("/api/chats/send", json={"text": "and again", "chat_id": chat_id})
    assert [m["content"] for m in gemini[1]["messages"][1:]] == ["hi Friday", "Hey there!", "and again"]
    chat = c.get(f"/api/chats/{chat_id}").json()
    assert chat["title"] == "hi Friday" and len(chat["messages"]) == 4
    assert c.delete(f"/api/chats/{chat_id}").json()["ok"] and c.get("/api/chats").json() == []


def test_cloud_chat_daily_limit_and_desktop_passthrough(client, gemini, monkeypatch):  # noqa: F811
    from friday_cloud import ai
    c = client
    c.post("/api/auth/guest", json={"email": "g@example.com"})
    monkeypatch.setattr(ai, "config", dataclasses.replace(ai.config, ai_daily_limit=3))
    body = {"messages": [{"role": "user", "content": "hi"}], "tools": [], "model": "ignored", "api_key": "x"}
    r = c.post("/api/ai/chat/completions", json=body)
    assert r.status_code == 200 and "Hey " in r.text
    assert gemini[-1]["model"] == ai.config.gemini_model and "api_key" not in gemini[-1]
    assert c.post("/api/ai/chat/completions", json=body).status_code == 429   # guests: a third


def test_cloud_chat_off_without_a_key(client):  # noqa: F811
    c = client
    c.post("/api/auth/guest", json={"email": "g@example.com"})
    assert c.get("/api/config").json()["ai"] is False
    assert c.post("/api/chats/send", json={"text": "hi"}).status_code == 503


def test_unrelated_client_has_no_access(client):  # noqa: F811
    assert client.get("/api/chats").status_code == 401
    assert isinstance(client, TestClient)


def test_spoken_requests_ask_for_short_replies(client, gemini):  # noqa: F811
    c = client
    c.post("/api/auth/guest", json={"email": "g@example.com"})
    c.post("/api/chats/send", json={"text": "hi", "voice": True})
    c.post("/api/chats/send", json={"text": "hi again"})
    assert "read aloud" in gemini[0]["messages"][0]["content"]
    assert "read aloud" not in gemini[1]["messages"][0]["content"]
