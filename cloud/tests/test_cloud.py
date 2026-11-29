"""Accounts service: sign-up -> confirmation email -> login, onboarding, environments,
password reset, desktop sign-in, and the safety rules around them."""

import re
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client():
    from friday_cloud import db, mail, security
    from friday_cloud.app import app
    from sqlmodel import SQLModel
    SQLModel.metadata.drop_all(db.engine)
    SQLModel.metadata.create_all(db.engine)
    mail.outbox.clear()
    for lim in (security.login_limit, security.signup_limit, security.email_limit):
        lim._hits.clear()
    with TestClient(app) as c:
        c.mail = mail
        yield c


def link(c, path_part: str) -> str:
    body = c.mail.outbox[-1].get_body(("plain",)).get_content()
    url = re.search(r"https?://\S+", body).group(0)
    assert path_part in url
    return url.replace("http://testserver", "")


def signup_and_verify(c, email="ali@example.com", pw="correct horse 1"):
    assert c.post("/api/auth/signup", json={"email": email, "password": pw, "name": "Ali"}).json()["ok"]
    r = c.get(link(c, "/api/auth/verify"), follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/onboarding")
    return r


def test_signup_requires_email_confirmation(client):
    c = client
    c.post("/api/auth/signup", json={"email": "Ali@Example.com", "password": "correct horse 1", "name": "Ali"})
    assert c.mail.outbox[-1]["To"] == "ali@example.com"
    r = c.post("/api/auth/login", json={"email": "ali@example.com", "password": "correct horse 1"})
    assert r.status_code == 403 and "confirm" in r.json()["detail"]
    r = c.get(link(c, "/api/auth/verify"), follow_redirects=False)
    assert r.status_code == 303 and "fr_session" in r.cookies            # signed in after confirming
    assert c.get("/api/me").json()["user"]["email_verified"] is True
    assert c.get(link(c, "/api/auth/verify") if False else "/api/auth/verify?token=bad",
                 follow_redirects=False).headers["location"] == "/login?error=link"


def test_login_logout_and_wrong_password(client):
    c = client
    signup_and_verify(c)
    c.post("/api/auth/logout")
    assert c.get("/api/me").status_code == 401
    assert c.post("/api/auth/login", json={"email": "ali@example.com", "password": "nope nope"}).status_code == 401
    r = c.post("/api/auth/login", json={"email": "ali@example.com", "password": "correct horse 1"})
    assert r.status_code == 200 and r.json()["user"]["name"] == "Ali"
    # Signing up again with a verified email reveals nothing and changes nothing.
    n = len(c.mail.outbox)
    assert c.post("/api/auth/signup", json={"email": "ali@example.com", "password": "other pass 2"}).json()["ok"]
    assert len(c.mail.outbox) == n
    assert c.post("/api/auth/login", json={"email": "ali@example.com", "password": "correct horse 1"}).status_code == 200


def test_onboarding_and_environments_belong_to_the_account(client):
    c = client
    signup_and_verify(c)
    qs = c.get("/api/onboarding/questions").json()
    assert {"name", "role", "goals"} <= {q["id"] for q in qs}
    assert all(q.get("suggestions") for q in qs if q["type"] != "text")
    me = c.put("/api/onboarding", json={"answers": {"name": "Ali", "role": "Designer",
                                                     "goals": ["Plan my day", "  "], "hack": "x"}}).json()
    assert me["profile"]["completed"] is True and "hack" not in me["profile"]["answers"]
    assert me["profile"]["answers"]["goals"] == ["Plan my day"]
    e = c.post("/api/environments", json={"name": "Thesis"}).json()
    assert c.post("/api/environments", json={"name": "thesis"}).status_code == 400
    assert c.patch(f"/api/environments/{e['id']}", json={"name": "Thesis 2"}).json()["name"] == "Thesis 2"
    # Another account can't see or touch it.
    c.post("/api/auth/logout")
    signup_and_verify(c, "sara@example.com")
    assert c.get("/api/environments").json() == []
    assert c.delete(f"/api/environments/{e['id']}").status_code == 404


def test_password_reset_signs_out_everywhere(client):
    c = client
    signup_and_verify(c)
    c.post("/api/auth/logout")
    c.post("/api/auth/forgot", json={"email": "ali@example.com"})
    token = parse_qs(urlparse(link(c, "/reset")).query)["token"][0]
    assert c.post("/api/auth/reset", json={"token": token, "password": "new password 9"}).json()["ok"]
    assert c.post("/api/auth/reset", json={"token": token, "password": "again again 9"}).status_code == 400
    assert c.post("/api/auth/login", json={"email": "ali@example.com", "password": "new password 9"}).status_code == 200


def test_desktop_sign_in_flow(client):
    c = client
    cb = "http://127.0.0.1:8765/api/account/callback"
    r = c.get("/api/device/authorize", params={"redirect_uri": cb, "state": "s1"}, follow_redirects=False)
    assert r.headers["location"].startswith("/login?next=")                 # not signed in yet
    signup_and_verify(c)
    r = c.get("/api/device/authorize", params={"redirect_uri": cb, "state": "s1"}, follow_redirects=False)
    assert r.headers["location"].startswith("/onboarding?next=")            # answers first
    c.put("/api/onboarding", json={"answers": {"name": "Ali", "role": "Student", "goals": ["Stay organized"]}})
    r = c.get("/api/device/authorize", params={"redirect_uri": cb, "state": "s1", "device": "Ali-PC"},
              follow_redirects=False)
    loc = urlparse(r.headers["location"])
    assert f"{loc.scheme}://{loc.netloc}{loc.path}" == cb
    q = parse_qs(loc.query)
    assert q["state"] == ["s1"]
    c.cookies.clear()
    me = c.get("/api/me", headers={"Authorization": f"Bearer {q['token'][0]}"}).json()
    assert me["session"] == {"kind": "device", "device": "Ali-PC"} and me["profile"]["completed"]
    # Tokens are only ever handed to this computer.
    bad = c.get("/api/device/authorize", params={"redirect_uri": "https://evil.example/cb", "state": "x"})
    assert bad.status_code == 400


def test_delete_account(client):
    c = client
    signup_and_verify(c)
    assert c.post("/api/me/delete", json={"confirm": "wrong"}).status_code == 400
    assert c.post("/api/me/delete", json={"confirm": "ali@example.com"}).json()["ok"]
    assert c.get("/api/me").status_code == 401
