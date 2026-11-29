"""Environments (named workspaces) and their trusted folders/files, plus a native file picker.

Trusting a path here is an explicit user action: the HUD shows a "Trust Friday to work on …?"
dialog before calling POST /paths.
"""

from __future__ import annotations

import asyncio
import threading
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from friday.container import Friday
from friday.workspace import TrustError

router = APIRouter(prefix="/api", tags=["environments"])


def _friday(request: Request) -> Friday:
    return request.app.state.friday


class EnvIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)


class PathIn(BaseModel):
    path: str = Field(min_length=2, max_length=1000)


def _account(request: Request):
    return getattr(request.app.state, "account", None)


def _state(f: Friday) -> dict:
    return {"active": f.workspace.active_id, "session_id": f.orchestrator.session_id,
            "environments": f.workspace.list()}


@router.get("/environments")
async def list_environments(request: Request) -> dict:
    return _state(_friday(request))


@router.post("/environments")
async def create_environment(body: EnvIn, request: Request) -> dict:
    """Create an environment and switch to it (with a fresh chat)."""
    f = _friday(request)
    try:
        env = f.workspace.create(body.name)
    except TrustError as e:
        raise HTTPException(400, str(e)) from e
    if (acct := _account(request)) is not None:  # linked to the Friday account
        f.workspace.link(env.id, await asyncio.to_thread(acct.push_create, env.name))
    await f.orchestrator.switch_environment(env.id)
    return _state(f)


@router.patch("/environments/{env_id}")
async def rename_environment(env_id: int, body: EnvIn, request: Request) -> dict:
    f = _friday(request)
    try:
        env = f.workspace.rename(env_id, body.name)
        if (acct := _account(request)) is not None and getattr(env, "cloud_id", None):
            await asyncio.to_thread(acct.push_rename, env.cloud_id, env.name)
    except KeyError as e:
        raise HTTPException(404, "No such environment") from e
    except TrustError as e:
        raise HTTPException(400, str(e)) from e
    return _state(f)


@router.post("/environments/{env_id}/activate")
async def activate_environment(env_id: int, request: Request) -> dict:
    f = _friday(request)
    if f.workspace.get(env_id) is None:
        raise HTTPException(404, "No such environment")
    await f.orchestrator.switch_environment(env_id)
    return _state(f)


@router.delete("/environments/{env_id}")
async def delete_environment(env_id: int, request: Request) -> dict:
    """Destructive (HUD confirms first): removes the environment and its trust list. Its chats
    move to the default environment; files on disk are never touched."""
    f = _friday(request)
    was_active = env_id == f.workspace.active_id
    env = f.workspace.get(env_id)
    try:
        f.workspace.delete(env_id)
        if (acct := _account(request)) is not None and env is not None and env.cloud_id:
            await asyncio.to_thread(acct.push_delete, env.cloud_id)
    except KeyError as e:
        raise HTTPException(404, "No such environment") from e
    except TrustError as e:
        raise HTTPException(400, str(e)) from e
    await f.memory.move_chats(env_id, f.workspace.default_id)
    if was_active:
        await f.orchestrator.switch_environment(f.workspace.default_id)
    return _state(f)


@router.post("/environments/{env_id}/paths")
async def trust_path(env_id: int, body: PathIn, request: Request) -> dict:
    f = _friday(request)
    try:
        row = await asyncio.to_thread(f.workspace.trust, body.path, env_id)
    except KeyError as e:
        raise HTTPException(404, "No such environment") from e
    except TrustError as e:
        raise HTTPException(400, str(e)) from e
    return {"trusted": {"id": row.id, "path": row.path, "kind": row.kind}, **_state(f)}


@router.delete("/environments/{env_id}/paths/{path_id}")
async def untrust_path(env_id: int, path_id: int, request: Request) -> dict:
    f = _friday(request)
    if not f.workspace.untrust(path_id):
        raise HTTPException(404, "Not trusted")
    return _state(f)


# ---------------------------------------------------------------- native picker (browser HUD)
_picker_lock = threading.Lock()


def _pick(kind: str) -> list[str]:
    """Windows' own file/folder dialog via tkinter (stdlib). The desktop app uses Electron's
    dialog instead; this serves the HUD when it runs in a normal browser on the same PC."""
    import tkinter as tk
    from tkinter import filedialog

    with _picker_lock:
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        try:
            if kind == "folder":
                p = filedialog.askdirectory(parent=root, title="Choose a folder for Friday",
                                            mustexist=True)
                return [p] if p else []
            ps = filedialog.askopenfilenames(parent=root, title="Choose files for Friday")
            return list(ps or [])
        finally:
            root.destroy()


class PickIn(BaseModel):
    kind: Literal["folder", "files"]


@router.post("/pick")
async def pick(body: PickIn, request: Request) -> dict:
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1", "localhost", "testclient"):
        raise HTTPException(403, "The file picker only opens for this PC")
    return {"paths": await asyncio.to_thread(_pick, body.kind)}
