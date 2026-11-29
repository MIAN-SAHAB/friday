"""Chat history: list previous conversations, reopen one, start a new one, delete one.

Every turn is already stored in SQLite (`Turn` rows grouped by `session_id`); these endpoints
expose them so the HUD can show and continue earlier chats after a reload or restart.
"""

from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Request

from friday.container import Friday
from friday.memory.store import as_utc

router = APIRouter(prefix="/api/chats", tags=["chats"])


def _friday(request: Request) -> Friday:
    return request.app.state.friday


@router.get("")
async def list_chats(request: Request, limit: int = 50, scope: str = "env") -> dict:
    """scope=env: the active environment's chats; scope=all: every chat (sidebar search)."""
    f = _friday(request)
    ws = f.workspace
    env = None if scope == "all" else ws.active_id
    return {"current": f.orchestrator.session_id, "environment": ws.active_id,
            "chats": await f.memory.list_sessions(limit=min(max(limit, 1), 500),
                                                  environment_id=env,
                                                  default_env=ws.default_id)}


@router.get("/{session_id}")
async def get_chat(session_id: str, request: Request) -> dict:
    f = _friday(request)
    turns = await f.memory.recent_turns(session_id, limit=400)
    out = []
    for t in turns:
        tools = []
        if t.tools_used:
            try:
                tools = [{"name": c.get("name", "?"), "args": c.get("arguments") or {},
                          **({"image": c["image"]} if c.get("image") else {})}
                         for c in json.loads(t.tools_used)]
            except (ValueError, AttributeError):
                tools = []
        out.append({"id": t.id, "role": t.role, "text": t.content, "tools": tools,
                    "at": as_utc(t.created_at).isoformat()})
    return {"id": session_id, "current": session_id == f.orchestrator.session_id, "turns": out}


@router.post("/new")
async def new_chat(request: Request) -> dict:
    f = _friday(request)
    await f.orchestrator.stop()
    return {"current": f.orchestrator.new_session()}


@router.post("/{session_id}/resume")
async def resume_chat(session_id: str, request: Request) -> dict:
    f = _friday(request)
    if not await f.memory.recent_turns(session_id, limit=1):
        raise HTTPException(404, "No such chat")
    await f.orchestrator.resume_session(session_id)
    return {"current": f.orchestrator.session_id}


@router.delete("/{session_id}")
async def delete_chat(session_id: str, request: Request) -> dict:
    """Destructive: the HUD asks for confirmation before calling this."""
    f = _friday(request)
    if session_id == f.orchestrator.session_id:
        await f.orchestrator.stop()
        f.orchestrator.new_session()
    n = await f.memory.delete_session(session_id)
    if not n:
        raise HTTPException(404, "No such chat")
    return {"deleted": n, "current": f.orchestrator.session_id}
