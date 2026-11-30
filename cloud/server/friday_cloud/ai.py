"""Cloud model (Gemini) for the website's chat and for the desktop app when its local AI is down.

The API key stays on the server: browsers and desktop apps call these routes with their Friday
session, and every request counts against a per-account daily limit (Gemini's free tier).
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import httpx
from fastapi import HTTPException
from friday_cloud.config import config
from friday_cloud.db import Chat, ChatMessage, Profile, Usage, User, engine, now
from sqlmodel import Session, select

log = logging.getLogger("friday_cloud.ai")
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
HISTORY = 20            # earlier messages sent with each web chat request
MAX_INPUT = 8000        # characters per web message

PERSONA = """You are Friday, a personal AI assistant. Talk like a real person who knows the user
well: warm, natural and a little witty, with contractions and plain words. React to what they
say (a quick "oh nice" or "ugh, that's annoying" when it fits), use their name now and then,
and ask a short follow-up question when it would genuinely help. Be concise: a few sentences
unless they ask for detail. Lead with the answer. Never say you are a language model and never
end with filler like "let me know if you need anything else".

Right now you're chatting on the Friday website, running in the cloud. Here you can't see
their files, calendar, reminders or memory; those live in the Friday app on their PC. If they
ask for that kind of thing, say so briefly and suggest opening Friday on their computer."""


VOICE_NOTE = """

This message was spoken and your reply will be read aloud: answer in one to three short,
natural sentences, like talking to a friend. No lists, markdown, links or emoji."""


def check_enabled() -> None:
    if not config.ai_enabled:
        raise HTTPException(503, "Cloud chat isn't set up on this server yet.")


def daily_limit(user: User) -> int:
    return max(1, config.ai_daily_limit // 3) if user.guest else config.ai_daily_limit


def count_use(db: Session, user: User) -> None:
    """One cloud-model request; 429 once today's allowance is used up."""
    key = f"{user.id}|{datetime.now(UTC):%Y-%m-%d}"
    row = db.get(Usage, key) or Usage(key=key, count=0)
    if row.count >= daily_limit(user):
        raise HTTPException(429, "You've reached today's limit for cloud chat. It resets at "
                                 "midnight (UTC), or use Friday on your PC, which has no limit.")
    row.count += 1
    db.add(row)
    db.commit()


def about(db: Session, user: User) -> str:
    p = db.get(Profile, user.id)
    a = (p.answers if p else {}) or {}

    def val(k: str) -> str:
        v = a.get(k)
        return ", ".join(v) if isinstance(v, list) else str(v or "").strip()

    lines = []
    name = val("name") or user.name
    if name:
        lines.append(f"The user's name is {name}.")
    if val("role"):
        lines.append(f"They work as {val('role')}" + (f" in {val('field')}." if val("field") else "."))
    if val("goals"):
        lines.append(f"They want help with: {val('goals')}.")
    if val("focus"):
        lines.append(f"They're working toward: {val('focus')}.")
    if val("style"):
        lines.append(f"They like replies that are: {val('style')}.")
    if val("notes"):
        lines.append(f"Always remember: {val('notes')}")
    return " ".join(lines)


def system_prompt(db: Session, user: User) -> str:
    when = datetime.now(UTC).strftime("%A %d %B %Y, %H:%M UTC")
    extra = about(db, user)
    return f"{PERSONA}\n\nIt is {when}." + (f"\n{extra}" if extra else "")


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {config.gemini_api_key}", "Content-Type": "application/json"}


def _error_text(status: int, body: bytes) -> str:
    try:
        msg = json.loads(body)
        msg = (msg[0] if isinstance(msg, list) else msg).get("error", {}).get("message", "")
    except (ValueError, AttributeError, IndexError):
        msg = ""
    if status == 429:
        return "The cloud model is busy (free-tier limit). Try again in a minute."
    return f"The cloud model answered {status}{': ' + msg[:200] if msg else ''}."


# ---------------------------------------------------------------- website chat
def chat_messages(db: Session, chat: Chat, user: User, text: str, *,
                  voice: bool = False) -> list[dict[str, str]]:
    rows = db.exec(select(ChatMessage).where(ChatMessage.chat_id == chat.id)
                   .order_by(ChatMessage.id.desc()).limit(HISTORY)).all()  # type: ignore[union-attr]
    system = system_prompt(db, user) + (VOICE_NOTE if voice else "")
    msgs = [{"role": "system", "content": system}]
    msgs += [{"role": r.role, "content": r.text} for r in reversed(rows)]
    msgs.append({"role": "user", "content": text})
    return msgs


def _sse(obj: dict[str, Any]) -> bytes:
    return f"data: {json.dumps(obj)}\n\n".encode()


async def stream_web_chat(chat_id: str, messages: list[dict[str, str]], text: str,
                          new_title: str | None) -> AsyncIterator[bytes]:
    """Streams {"t": "..."} pieces to the browser, then {"done": true}; saves both turns."""
    parts: list[str] = []
    error = ""
    body = {"model": config.gemini_model, "messages": messages, "stream": True}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(60, connect=10)) as c, \
                c.stream("POST", GEMINI_URL, headers=_headers(), json=body) as r:
            if r.status_code != 200:
                error = _error_text(r.status_code, await r.aread())
            else:
                async for line in r.aiter_lines():
                    if not line.startswith("data:") or line.strip() == "data: [DONE]":
                        continue
                    try:
                        delta = json.loads(line[5:])["choices"][0].get("delta", {})
                    except (ValueError, KeyError, IndexError):
                        continue
                    if piece := delta.get("content"):
                        parts.append(piece)
                        yield _sse({"t": piece})
    except httpx.HTTPError as exc:
        log.warning("Gemini request failed: %s", exc)
        error = "Couldn't reach the cloud model. Try again in a moment."
    answer = "".join(parts).strip()
    with Session(engine, expire_on_commit=False) as db:
        chat = db.get(Chat, chat_id)
        if chat is not None:
            db.add(ChatMessage(chat_id=chat_id, role="user", text=text))
            if answer:
                db.add(ChatMessage(chat_id=chat_id, role="assistant", text=answer))
            if new_title:
                chat.title = new_title
            chat.updated_at = now()
            db.add(chat)
            db.commit()
    if error and not answer:
        yield _sse({"error": error})
    yield _sse({"done": True, "chat_id": chat_id})


def title_for(text: str) -> str:
    t = " ".join(text.split())
    return t if len(t) <= 48 else t[:46].rsplit(" ", 1)[0] + "â€¦"


# ---------------------------------------------------------------- desktop fallback
ALLOWED_KEYS = {"messages", "tools", "tool_choice", "stream", "temperature", "response_format",
                "max_tokens"}


async def stream_passthrough(body: dict[str, Any]) -> AsyncIterator[bytes]:
    """OpenAI-format chat completion for the desktop app (tools included), streamed as-is."""
    clean = {k: v for k, v in body.items() if k in ALLOWED_KEYS}
    clean["model"] = config.gemini_model
    clean["stream"] = True
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(90, connect=10)) as c, \
                c.stream("POST", GEMINI_URL, headers=_headers(), json=clean) as r:
            if r.status_code != 200:
                yield _sse({"error": _error_text(r.status_code, await r.aread())})
                return
            async for chunk in r.aiter_bytes():
                yield chunk
    except httpx.HTTPError as exc:
        log.warning("Gemini passthrough failed: %s", exc)
        yield _sse({"error": "Couldn't reach the cloud model."})
