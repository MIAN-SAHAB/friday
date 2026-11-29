"""Desktop account: always-online check, sign-in callback, per-account data (and adopting the
PC's older data), profile -> Friday, environment sync, and the locked app."""

import json
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient

from friday.account import AccountService
from friday.account_sync import sync_environments
from friday.locked import create_locked_app

PROFILE = {"name": "Ali", "role": "Designer", "field": "Technology", "goals": ["Plan my day"],
           "style": "Short and to the point", "proactive": "A few times a day"}


class FakeCloud:
    def __init__(self):
        self.tokens = {"good": "u1"}
        self.envs = [{"id": "c1", "name": "Thesis"}]
        self.down = False
        self.calls: list[str] = []

    def handler(self, req: httpx.Request) -> httpx.Response:
        self.calls.append(f"{req.method} {req.url.path}")
        if self.down:
            raise httpx.ConnectError("offline", request=req)
        tok = req.headers.get("authorization", "")[7:]
        if tok not in self.tokens:
            return httpx.Response(401, json={"detail": "Please sign in."})
        if req.url.path == "/api/me":
            return httpx.Response(200, json={"user": {"id": "u1", "email": "ali@example.com", "name": "Ali"},
                                             "profile": {"answers": PROFILE, "completed": True},
                                             "environments": self.envs})
        if req.url.path == "/api/environments" and req.method == "POST":
            e = {"id": f"c{len(self.envs) + 10}", "name": json.loads(req.content)["name"]}
            self.envs.append(e)
            return httpx.Response(200, json=e)
        if req.url.path.startswith("/api/environments/") and req.method == "DELETE":
            self.envs = [e for e in self.envs if e["id"] != req.url.path.rsplit("/", 1)[1]]
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(200, json={"ok": True})


@pytest.fixture
def cloud():
    return FakeCloud()


@pytest.fixture
def account(settings, cloud):
    return AccountService(settings, transport=httpx.MockTransport(cloud.handler))


def test_always_online_check(account, cloud):
    assert account.check().status == "signed_out"
    account._save("good")
    st = account.check()
    assert st.signed_in and st.user["email"] == "ali@example.com" and st.profile["role"] == "Designer"
    cloud.down = True
    assert account.check().status == "offline"                 # no internet: locked, not silent
    cloud.down = False
    account._save("revoked")
    assert account.check().status == "signed_out" and account.token() is None  # revoked token dropped


def test_sign_in_callback_needs_the_matching_state(account):
    url = account.login_url(8765)
    q = parse_qs(urlparse(url).query)
    assert q["redirect_uri"] == ["http://127.0.0.1:8765/api/account/callback"]
    assert account.complete_login("good", "forged").status == "error" and account.token() is None
    url = account.login_url(8765)
    st = account.complete_login("good", parse_qs(urlparse(url).query)["state"][0])
    assert st.signed_in and account.token() == "good"


def test_each_account_gets_its_own_data_and_adopts_older_data(account, settings):
    data = settings.paths.data
    data.mkdir(parents=True, exist_ok=True)
    (data / "friday.db").write_text("old chats")
    (data / "chroma").mkdir()
    account._save("good")
    account.check()
    s = account.account_settings()
    assert s.paths.data == data / "accounts" / "u1"
    assert (s.paths.data / "friday.db").read_text() == "old chats" and not (data / "friday.db").exists()
    assert s.calendar.token_file == s.paths.data / "google_token.json"
    assert s.assistant.user_name == "Ali"
    about = account.about_user()
    assert "works as Designer in Technology" in about and "Short and to the point" in about
    assert account.proactive_level() == "some"


async def test_environment_sync(account, cloud, settings, memory):
    from friday.workspace import WorkspaceService
    ws = WorkspaceService(memory.engine)
    local = ws.create("Clients")            # local only -> pushed
    stale = ws.create("Old project")
    ws.link(stale.id, "gone")               # deleted on the website -> removed here
    account._save("good")
    account.check()
    stats = await sync_environments(ws, account, memory)
    names = {e.name: e.cloud_id for e in ws.rows()}
    assert names["Thesis"] == "c1"          # pulled from the account
    assert names["Clients"] and "Old project" not in names
    assert {e["name"] for e in cloud.envs} == {"Thesis", "Clients"}
    assert stats["pulled"] == 1 and stats["pushed"] == 1 and stats["removed"] == 1
    assert local.id in [e.id for e in ws.rows()]


def test_locked_app_signs_in_and_restarts(account, settings):
    restarts = []
    app = create_locked_app(settings, account, lambda: restarts.append(1))
    with TestClient(app) as c:
        assert c.get("/api/health").json()["status"] == "locked"
        with c.websocket_connect("/ws") as ws:
            hello = ws.receive_json()
            assert hello["locked"] is True and hello["account"]["status"] == "signed_out"
        url = c.post("/api/account/login").json()["url"]
        state = parse_qs(urlparse(url).query)["state"][0]
        r = c.get("/api/account/callback", params={"token": "good", "state": state})
        assert "Welcome, Ali" in r.text and account.token() == "good"
        import time
        time.sleep(0.8)
        assert restarts == [1]               # reopens as the signed-in account
        bad = c.get("/api/account/callback", params={"token": "good", "state": "nope"})
        assert "come from this Friday" in bad.text
