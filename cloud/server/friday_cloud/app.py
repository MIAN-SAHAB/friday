"""Friday Cloud: accounts (email + password with email confirmation, or Google), onboarding
answers, environments linked to the account, and sign-in for the desktop app.

Friday herself (the AI) runs on each user's PC; this service never sees those chats or files.
The website's own chat (and the desktop app's fallback when its local AI is offline) uses a
cloud model, Gemini, through /api/chats and /api/ai (see ai.py).
"""

from __future__ import annotations

import json
import logging
import re
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlencode, urlparse

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
from friday_cloud import ai, mail, questions
from friday_cloud.config import config
from friday_cloud.db import (
    AuthSession,
    Chat,
    ChatMessage,
    Environment,
    Profile,
    Token,
    User,
    get_session,
    init_db,
    now,
)
from friday_cloud.security import (
    check_password,
    email_limit,
    hash_password,
    login_limit,
    new_token,
    sign,
    signup_limit,
    token_hash,
    unsign,
)
from pydantic import BaseModel, Field
from sqlmodel import Session, select

log = logging.getLogger("friday_cloud")
COOKIE = "fr_session"
WEB_DAYS, DEVICE_DAYS, GUEST_DAYS = 30, 90, 365
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", re.IGNORECASE)
LOCAL_REDIRECT = re.compile(r"^http://(127\.0\.0\.1|localhost):\d{2,5}/")

app = FastAPI(title="Friday Cloud", docs_url=None, redoc_url=None)
DB = Annotated[Session, Depends(get_session)]


@app.on_event("startup")
def _startup() -> None:
    init_db()


def _utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _ip(req: Request) -> str:
    return (req.headers.get("x-forwarded-for", "").split(",")[0].strip()
            or (req.client.host if req.client else "?"))


# ---------------------------------------------------------------- sessions
def _create_session(db: Session, user: User, kind: str = "web", device: str = "") -> str:
    token, h = new_token()
    days = GUEST_DAYS if user.guest else DEVICE_DAYS if kind == "device" else WEB_DAYS
    db.add(AuthSession(hash=h, user_id=user.id, kind=kind, device_name=device[:80],
                       expires_at=now() + timedelta(days=days)))
    db.commit()
    return token


def _set_cookie(resp: Response, token: str, days: int = WEB_DAYS) -> None:
    resp.set_cookie(COOKIE, token, max_age=days * 86400, httponly=True, samesite="lax",
                    secure=config.secure_cookies, path="/")


def current(req: Request, db: DB) -> tuple[User, AuthSession] | None:
    token = req.cookies.get(COOKIE)
    auth = req.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        token = auth[7:].strip()
    if not token:
        return None
    s = db.get(AuthSession, token_hash(token))
    if s is None or _utc(s.expires_at) < now():
        return None
    user = db.get(User, s.user_id)
    if user is None or user.disabled:
        return None
    if (now() - _utc(s.last_seen_at)) > timedelta(hours=1):
        s.last_seen_at = now()
        db.add(s)
        db.commit()
    return user, s


def require(req: Request, db: DB) -> User:
    cur = current(req, db)
    if cur is None:
        raise HTTPException(401, "Please sign in.")
    if not (cur[0].email_verified or cur[0].guest):
        raise HTTPException(403, "Please confirm your email first.")
    return cur[0]


Me = Annotated[User, Depends(require)]


def shown_email(user: User) -> str:
    return user.contact_email if user.guest else user.email


# ---------------------------------------------------------------- guests
def _absorb_guest(db: Session, req: Request, user: User) -> None:
    """Signing in to a real account from a browser that was a guest: the guest's environments,
    web chats and answers move into the account (and the desktop app adopts the guest's local
    data, see `absorbed`)."""
    cur = current(req, db)
    if cur is None or not cur[0].guest or cur[0].id == user.id:
        return
    guest = cur[0]
    taken = {e.name.lower() for e in db.exec(select(Environment).where(Environment.user_id == user.id))}
    for e in db.exec(select(Environment).where(Environment.user_id == guest.id)).all():
        if e.name.lower() in taken:
            db.delete(e)
        else:
            e.user_id = user.id
            db.add(e)
    for c in db.exec(select(Chat).where(Chat.user_id == guest.id)).all():
        c.user_id = user.id
        db.add(c)
    gp, up = db.get(Profile, guest.id), db.get(Profile, user.id)
    if gp is not None:
        if up is None or up.completed_at is None:
            if up is not None:
                db.delete(up)
                db.flush()
            db.add(Profile(user_id=user.id, answers=gp.answers, completed_at=gp.completed_at))
        db.delete(gp)
    for model in (AuthSession, Token):
        for row in db.exec(select(model).where(model.user_id == guest.id)).all():
            db.delete(row)
    user.absorbed = [*(user.absorbed or []), guest.id]
    if not user.name and guest.name:
        user.name = guest.name
    db.add(user)
    db.delete(guest)
    db.commit()
    log.info("Guest %s merged into account %s", guest.id, user.id)


class GuestIn(BaseModel):
    email: str = Field(max_length=254)
    name: str = Field(default="", max_length=80)


@app.post("/api/auth/guest")
def guest_login(body: GuestIn, req: Request, db: DB) -> Response:
    """Email only, no password: a guest account on this browser. Creating a real account later
    keeps the guest's environments and chats."""
    if not signup_limit.allow(_ip(req)):
        raise HTTPException(429, "Too many sign-ups from here. Try again later.")
    email = body.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(400, "Please enter a valid email address.")
    cur = current(req, db)
    if cur is not None and cur[0].guest:  # same browser: keep the same guest
        user = cur[0]
        user.contact_email, user.name = email, body.name.strip() or user.name
        db.add(user)
        db.commit()
        return Response(json.dumps(_me(db, user)), media_type="application/json")
    gid = secrets.token_hex(16)
    user = User(id=gid, email=f"guest-{gid}@guest.invalid", contact_email=email,
                name=body.name.strip(), guest=True)
    db.add(user)
    db.commit()
    resp = Response(json.dumps(_me(db, user)), media_type="application/json")
    _set_cookie(resp, _create_session(db, user), GUEST_DAYS)
    return resp


class UpgradeIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=8, max_length=200)
    name: str = Field(default="", max_length=80)


@app.post("/api/auth/upgrade")
def upgrade_guest(body: UpgradeIn, req: Request, db: DB) -> dict[str, Any]:
    """Guest -> real account, in place: same id, so environments, chats and the desktop app's
    data all stay. The email still has to be confirmed."""
    cur = current(req, db)
    if cur is None or not cur[0].guest:
        raise HTTPException(400, "Only guests can do this.")
    email = body.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(400, "Please enter a valid email address.")
    other = db.exec(select(User).where(User.email == email)).first()
    if other is not None and other.email_verified:
        raise HTTPException(409, "That email already has a Friday account. Sign in to it and "
                                 "your guest environments and chats will move over.")
    if other is not None:  # an old, never-confirmed sign-up: this one wins
        db.delete(other)
        db.flush()
    user = cur[0]
    user.email, user.guest, user.contact_email = email, False, ""
    user.password_hash = hash_password(body.password)
    user.name = body.name.strip() or user.name
    db.add(user)
    db.commit()
    _send_verify(db, user)
    return {"ok": True, "verify_sent": True}


def _profile(db: Session, user: User) -> Profile:
    return db.get(Profile, user.id) or Profile(user_id=user.id, answers={})


def _me(db: Session, user: User) -> dict[str, Any]:
    p = _profile(db, user)
    envs = db.exec(select(Environment).where(Environment.user_id == user.id)
                   .order_by(Environment.created_at)).all()
    return {
        "user": {"id": user.id, "email": shown_email(user), "name": user.name,
                 "email_verified": user.email_verified, "google": bool(user.google_sub),
                 "has_password": bool(user.password_hash), "guest": user.guest,
                 "absorbed": list(user.absorbed or [])},
        "profile": {"answers": p.answers or {}, "completed": p.completed_at is not None},
        "environments": [{"id": e.id, "name": e.name} for e in envs],
    }


# ---------------------------------------------------------------- email tokens
def _send_verify(db: Session, user: User) -> None:
    if not email_limit.allow(user.email):
        raise HTTPException(429, "Too many emails. Please wait a few minutes.")
    token, h = new_token()
    db.add(Token(hash=h, user_id=user.id, kind="verify", expires_at=now() + timedelta(hours=24)))
    db.commit()
    mail.send_verification(user.email, user.name, f"{config.public_url}/api/auth/verify?token={token}")


def _use_token(db: Session, token: str, kind: str) -> User | None:
    t = db.get(Token, token_hash(token))
    if t is None or t.kind != kind or _utc(t.expires_at) < now():
        return None
    user = db.get(User, t.user_id)
    db.delete(t)
    db.commit()
    return user


# ---------------------------------------------------------------- public config
@app.get("/api/config")
def public_config() -> dict[str, Any]:
    return {"google": config.google_enabled, "installer_url": config.installer_url,
            "email": config.email_enabled, "ai": config.ai_enabled}


# ---------------------------------------------------------------- email + password
class SignupIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=8, max_length=200)
    name: str = Field(default="", max_length=80)


@app.post("/api/auth/signup")
def signup(body: SignupIn, req: Request, db: DB) -> dict[str, Any]:
    if not signup_limit.allow(_ip(req)):
        raise HTTPException(429, "Too many sign-ups from here. Try again later.")
    email = body.email.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(400, "Please enter a valid email address.")
    user = db.exec(select(User).where(User.email == email)).first()
    if user and user.email_verified:
        # Don't reveal which emails exist: same answer, but no new account.
        return {"ok": True, "verify_sent": True}
    if user is None:
        user = User(email=email, name=body.name.strip(), password_hash=hash_password(body.password))
    else:  # unverified duplicate: latest sign-up wins
        user.password_hash, user.name = hash_password(body.password), body.name.strip() or user.name
    db.add(user)
    db.commit()
    _send_verify(db, user)
    return {"ok": True, "verify_sent": True}


@app.get("/api/auth/verify")
def verify(token: str, req: Request, db: DB) -> RedirectResponse:
    user = _use_token(db, token, "verify")
    if user is None:
        return RedirectResponse("/login?error=link", 303)
    user.email_verified = True
    db.add(user)
    db.commit()
    _absorb_guest(db, req, user)
    resp = RedirectResponse("/onboarding?welcome=1", 303)
    _set_cookie(resp, _create_session(db, user))
    return resp


class EmailIn(BaseModel):
    email: str = Field(max_length=254)


@app.post("/api/auth/resend")
def resend(body: EmailIn, db: DB) -> dict[str, Any]:
    user = db.exec(select(User).where(User.email == body.email.strip().lower())).first()
    if user and not user.email_verified:
        _send_verify(db, user)
    return {"ok": True}


class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


@app.post("/api/auth/login")
def login(body: LoginIn, req: Request, db: DB) -> Response:
    email = body.email.strip().lower()
    if not login_limit.allow(f"{_ip(req)}|{email}"):
        raise HTTPException(429, "Too many attempts. Wait a few minutes and try again.")
    user = db.exec(select(User).where(User.email == email)).first()
    if user is None or not check_password(body.password, user.password_hash) or user.disabled:
        raise HTTPException(401, "Wrong email or password.")
    if not user.email_verified:
        raise HTTPException(403, "Please confirm your email first. We can send the link again.")
    _absorb_guest(db, req, user)
    resp = Response(json.dumps(_me(db, user)), media_type="application/json")
    _set_cookie(resp, _create_session(db, user))
    return resp


@app.post("/api/auth/logout")
def logout(req: Request, db: DB) -> Response:
    cur = current(req, db)
    if cur:
        db.delete(cur[1])
        db.commit()
    resp = Response('{"ok": true}', media_type="application/json")
    resp.delete_cookie(COOKIE, path="/")
    return resp


@app.post("/api/auth/forgot")
def forgot(body: EmailIn, db: DB) -> dict[str, Any]:
    user = db.exec(select(User).where(User.email == body.email.strip().lower())).first()
    if user and user.email_verified and email_limit.allow(user.email):
        token, h = new_token()
        db.add(Token(hash=h, user_id=user.id, kind="reset", expires_at=now() + timedelta(hours=1)))
        db.commit()
        mail.send_reset(user.email, f"{config.public_url}/reset?token={token}")
    return {"ok": True}  # same answer whether or not the email exists


class ResetIn(BaseModel):
    token: str
    password: str = Field(min_length=8, max_length=200)


@app.post("/api/auth/reset")
def reset(body: ResetIn, db: DB) -> dict[str, Any]:
    user = _use_token(db, body.token, "reset")
    if user is None:
        raise HTTPException(400, "This reset link is invalid or expired.")
    user.password_hash = hash_password(body.password)
    db.add(user)
    for s in db.exec(select(AuthSession).where(AuthSession.user_id == user.id)).all():
        db.delete(s)  # sign out everywhere
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- Google sign-in
def _safe_next(nxt: str | None) -> str:
    return nxt if nxt and nxt.startswith("/") and not nxt.startswith("//") else ""


@app.get("/api/auth/google/start")
def google_start(next: str = "") -> RedirectResponse:
    if not config.google_enabled:
        raise HTTPException(404, "Google sign-in isn't configured.")
    state = sign(json.dumps({"n": secrets.token_urlsafe(12), "next": _safe_next(next)}))
    q = urlencode({"client_id": config.google_client_id,
                   "redirect_uri": f"{config.public_url}/api/auth/google/callback",
                   "response_type": "code", "scope": "openid email profile",
                   "state": state, "prompt": "select_account"})
    resp = RedirectResponse(f"https://accounts.google.com/o/oauth2/v2/auth?{q}", 303)
    resp.set_cookie("fr_oauth", state, max_age=600, httponly=True, samesite="lax",
                    secure=config.secure_cookies, path="/")
    return resp


@app.get("/api/auth/google/callback")
def google_callback(req: Request, db: DB, code: str = "", state: str = "") -> RedirectResponse:
    if not state or state != req.cookies.get("fr_oauth") or unsign(state) is None:
        return RedirectResponse("/login?error=google", 303)
    nxt = json.loads(unsign(state) or "{}").get("next", "")
    try:
        with httpx.Client(timeout=15) as c:
            tok = c.post("https://oauth2.googleapis.com/token", data={
                "code": code, "client_id": config.google_client_id,
                "client_secret": config.google_client_secret,
                "redirect_uri": f"{config.public_url}/api/auth/google/callback",
                "grant_type": "authorization_code"}).json()
            info = c.get("https://openidconnect.googleapis.com/v1/userinfo",
                         headers={"Authorization": f"Bearer {tok['access_token']}"}).json()
    except Exception as exc:  # noqa: BLE001 - network error or a bad/expired code
        log.warning("Google sign-in failed: %s", exc)
        return RedirectResponse("/login?error=google", 303)
    email = str(info.get("email", "")).lower()
    if not email or not info.get("email_verified"):
        return RedirectResponse("/login?error=google_email", 303)
    user = db.exec(select(User).where(User.google_sub == info["sub"])).first() \
        or db.exec(select(User).where(User.email == email)).first()
    if user is None:
        user = User(email=email, name=info.get("given_name") or info.get("name") or "")
    user.google_sub, user.email_verified = info["sub"], True  # Google confirmed the address
    db.add(user)
    db.commit()
    _absorb_guest(db, req, user)
    done = _profile(db, user).completed_at is not None
    resp = RedirectResponse(nxt or ("/account" if done else "/onboarding?welcome=1"), 303)
    _set_cookie(resp, _create_session(db, user))
    resp.delete_cookie("fr_oauth", path="/")
    return resp


# ---------------------------------------------------------------- the signed-in user
@app.get("/api/me")
def me(req: Request, db: DB) -> dict[str, Any]:
    cur = current(req, db)
    if cur is None:
        raise HTTPException(401, "Please sign in.")
    out = _me(db, cur[0])
    out["session"] = {"kind": cur[1].kind, "device": cur[1].device_name}
    return out


class DeleteIn(BaseModel):
    confirm: str


@app.post("/api/me/delete")
def delete_account(body: DeleteIn, user: Me, db: DB) -> Response:
    if body.confirm.strip().lower() != shown_email(user):
        raise HTTPException(400, "Type your email address to confirm.")
    for model in (AuthSession, Token, Environment):
        for row in db.exec(select(model).where(model.user_id == user.id)).all():
            db.delete(row)
    for chat in db.exec(select(Chat).where(Chat.user_id == user.id)).all():
        for m in db.exec(select(ChatMessage).where(ChatMessage.chat_id == chat.id)).all():
            db.delete(m)
        db.delete(chat)
    if (p := db.get(Profile, user.id)) is not None:
        db.delete(p)
    db.delete(user)
    db.commit()
    resp = Response('{"ok": true}', media_type="application/json")
    resp.delete_cookie(COOKIE, path="/")
    return resp


# ---------------------------------------------------------------- onboarding
@app.get("/api/onboarding/questions")
def onboarding_questions() -> list[dict[str, Any]]:
    return questions.QUESTIONS


class AnswersIn(BaseModel):
    answers: dict[str, Any]


@app.put("/api/onboarding")
def save_answers(body: AnswersIn, user: Me, db: DB) -> dict[str, Any]:
    answers = questions.clean(body.answers)
    p = _profile(db, user)
    p.answers = answers
    p.updated_at = now()
    if not questions.missing(answers):
        p.completed_at = p.completed_at or now()
    if answers.get("name") and not user.name:
        user.name = answers["name"]
        db.add(user)
    db.add(p)
    db.commit()
    return _me(db, user)


# ---------------------------------------------------------------- environments
class EnvIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)


@app.get("/api/environments")
def list_envs(user: Me, db: DB) -> list[dict[str, Any]]:
    return _me(db, user)["environments"]


@app.post("/api/environments")
def create_env(body: EnvIn, user: Me, db: DB) -> dict[str, Any]:
    name = " ".join(body.name.split())
    exists = db.exec(select(Environment).where(Environment.user_id == user.id)).all()
    if any(e.name.lower() == name.lower() for e in exists):
        raise HTTPException(400, f'An environment called "{name}" already exists.')
    if len(exists) >= 50:
        raise HTTPException(400, "That's the maximum number of environments.")
    e = Environment(user_id=user.id, name=name)
    db.add(e)
    db.commit()
    return {"id": e.id, "name": e.name}


@app.patch("/api/environments/{env_id}")
def rename_env(env_id: str, body: EnvIn, user: Me, db: DB) -> dict[str, Any]:
    e = db.get(Environment, env_id)
    if e is None or e.user_id != user.id:
        raise HTTPException(404, "No such environment.")
    e.name, e.updated_at = " ".join(body.name.split()), now()
    db.add(e)
    db.commit()
    return {"id": e.id, "name": e.name}


@app.delete("/api/environments/{env_id}")
def delete_env(env_id: str, user: Me, db: DB) -> dict[str, Any]:
    e = db.get(Environment, env_id)
    if e is None or e.user_id != user.id:
        raise HTTPException(404, "No such environment.")
    db.delete(e)
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- cloud chat (Gemini)
def _chat_of(db: Session, user: User, chat_id: str) -> Chat:
    c = db.get(Chat, chat_id)
    if c is None or c.user_id != user.id:
        raise HTTPException(404, "No such chat.")
    return c


@app.get("/api/chats")
def list_chats(user: Me, db: DB) -> list[dict[str, Any]]:
    rows = db.exec(select(Chat).where(Chat.user_id == user.id)
                   .order_by(Chat.updated_at.desc()).limit(100)).all()  # type: ignore[attr-defined]
    return [{"id": c.id, "title": c.title, "updated_at": c.updated_at.isoformat()} for c in rows]


@app.get("/api/chats/{chat_id}")
def get_chat(chat_id: str, user: Me, db: DB) -> dict[str, Any]:
    c = _chat_of(db, user, chat_id)
    msgs = db.exec(select(ChatMessage).where(ChatMessage.chat_id == c.id)
                   .order_by(ChatMessage.id)).all()  # type: ignore[arg-type]
    return {"id": c.id, "title": c.title,
            "messages": [{"role": m.role, "text": m.text} for m in msgs]}


@app.delete("/api/chats/{chat_id}")
def delete_chat(chat_id: str, user: Me, db: DB) -> dict[str, Any]:
    c = _chat_of(db, user, chat_id)
    for m in db.exec(select(ChatMessage).where(ChatMessage.chat_id == c.id)).all():
        db.delete(m)
    db.delete(c)
    db.commit()
    return {"ok": True}


class ChatIn(BaseModel):
    text: str = Field(min_length=1, max_length=ai.MAX_INPUT)
    chat_id: str | None = None
    voice: bool = False          # spoken in talk mode: the reply is read aloud


@app.post("/api/chats/send")
def send_chat(body: ChatIn, user: Me, db: DB) -> StreamingResponse:
    """Streams Friday's reply from the cloud model as server-sent events."""
    ai.check_enabled()
    text = body.text.strip()
    if body.chat_id:
        chat, title = _chat_of(db, user, body.chat_id), None
    else:
        chat, title = Chat(user_id=user.id), ai.title_for(text)
        db.add(chat)
        db.commit()
    ai.count_use(db, user)
    messages = ai.chat_messages(db, chat, user, text, voice=body.voice)
    return StreamingResponse(ai.stream_web_chat(chat.id, messages, text, title),
                             media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.post("/api/ai/chat/completions")
async def ai_completions(req: Request, user: Me, db: DB) -> StreamingResponse:
    """OpenAI-format endpoint for the desktop app when its local AI isn't running."""
    ai.check_enabled()
    if int(req.headers.get("content-length") or 0) > 400_000:
        raise HTTPException(413, "Request too large.")
    try:
        body = await req.json()
    except ValueError as exc:
        raise HTTPException(400, "Invalid JSON.") from exc
    if not isinstance(body, dict) or not isinstance(body.get("messages"), list):
        raise HTTPException(400, "messages is required.")
    ai.count_use(db, user)
    return StreamingResponse(ai.stream_passthrough(body), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


# ---------------------------------------------------------------- desktop app sign-in
@app.get("/api/device/authorize")
def device_authorize(req: Request, db: DB, redirect_uri: str, state: str,
                     device: str = "Windows PC") -> RedirectResponse:
    """The desktop app opens this in a window. Signed in (and email confirmed): hand the app a
    device token through its local callback. Otherwise: sign in first, then come back here."""
    if not LOCAL_REDIRECT.match(redirect_uri):
        raise HTTPException(400, "The app's callback must be on this computer (127.0.0.1).")
    cur = current(req, db)
    here = f"/api/device/authorize?{urlencode({'redirect_uri': redirect_uri, 'state': state, 'device': device})}"
    if cur is None or not (cur[0].email_verified or cur[0].guest):
        return RedirectResponse(f"/login?{urlencode({'next': here})}", 303)
    user = cur[0]
    if not user.guest and _profile(db, user).completed_at is None:
        return RedirectResponse(f"/onboarding?{urlencode({'next': here})}", 303)
    token = _create_session(db, user, kind="device", device=device)
    sep = "&" if urlparse(redirect_uri).query else "?"
    return RedirectResponse(f"{redirect_uri}{sep}{urlencode({'token': token, 'state': state})}", 303)


@app.post("/api/device/logout")
def device_logout(req: Request, db: DB) -> dict[str, Any]:
    cur = current(req, db)
    if cur and cur[1].kind == "device":
        db.delete(cur[1])
        db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- website (local runs)
WEB = Path(__file__).resolve().parents[2] / "web" / "dist"

if WEB.is_dir():  # on Vercel the static site is served by the platform instead
    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        f = (WEB / path).resolve()
        if path and f.is_file() and f.is_relative_to(WEB):
            return FileResponse(f)
        return FileResponse(WEB / "index.html")
