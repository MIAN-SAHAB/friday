"""The app Friday serves before anyone has signed in (or when the account can't be verified):
sign-in endpoints, the HUD (which shows its sign-in screen) and a WebSocket hello. No models,
no memory and no tools are loaded until a verified account exists."""

from __future__ import annotations

import asyncio
import contextlib
import html
from collections.abc import Callable

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse

from friday import __version__
from friday.account import AccountService
from friday.config import REPO_ROOT, Settings

PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Friday</title></head>
<body style="margin:0;height:100vh;display:grid;place-items:center;background:#0d0b12;color:#ede9f3;
font-family:Segoe UI,system-ui,sans-serif"><div style="text-align:center;max-width:440px;padding:24px">
<div style="font-size:28px;font-weight:600;color:#a78bfa">Friday</div>
<h1 style="font-size:22px;margin:18px 0 8px">{title}</h1><p style="color:#8f87a0">{text}</p>
</div></body></html>"""


def page(title: str, text: str) -> HTMLResponse:
    return HTMLResponse(PAGE.format(title=html.escape(title), text=html.escape(text)))


def add_account_routes(app: FastAPI, account: AccountService, settings: Settings,
                       restart: Callable[[], None]) -> None:
    """Shared by the locked and the unlocked app."""

    @app.get("/api/account")
    async def account_state() -> dict:
        return {**account.state.public(), "cloud": account.base}

    @app.post("/api/account/login")
    async def account_login() -> dict:
        return {"url": account.login_url(settings.server.port)}

    @app.get("/api/account/callback")
    async def account_callback(token: str = "", state: str = "") -> HTMLResponse:
        st = await asyncio.to_thread(account.complete_login, token, state)
        if not st.signed_in:
            return page("Sign-in didn't complete", st.message or "Please try again from Friday.")
        asyncio.get_running_loop().call_later(0.5, restart)  # reopen as the signed-in account
        name = account.profile_name() or st.user.get("email", "")
        return page(f"Welcome, {name}!", "You're signed in. You can close this tab and go back to Friday.")

    @app.post("/api/account/logout")
    async def account_logout() -> dict:
        await asyncio.to_thread(account.logout)
        asyncio.get_running_loop().call_later(0.3, restart)
        return {"ok": True}

    @app.post("/api/account/retry")
    async def account_retry() -> dict:
        st = await asyncio.to_thread(account.check)
        if st.signed_in:
            asyncio.get_running_loop().call_later(0.3, restart)
        return st.public()


def allowed_origins(settings: Settings, account: AccountService | None = None) -> set[str]:
    """Web pages that may talk to this Friday: the HUD, the dev server and the account website
    (its Chat page can use Friday on this PC). Every other site is refused."""
    port = settings.server.port
    out = {*settings.server.cors_origins, f"http://127.0.0.1:{port}", f"http://localhost:{port}"}
    if account is not None:
        out.add(account.base)
    return out


def create_locked_app(settings: Settings, account: AccountService, restart: Callable[[], None]) -> FastAPI:
    app = FastAPI(title="Friday (signed out)", version=__version__)
    origins = allowed_origins(settings, account)
    app.add_middleware(CORSMiddleware, allow_origins=sorted(origins),
                       allow_methods=["*"], allow_headers=["*"])
    add_account_routes(app, account, settings, restart)

    @app.get("/api/health")
    async def health() -> dict:
        return {"status": "locked", "version": __version__, "account": account.state.public()}

    @app.websocket("/ws")
    async def ws(websocket: WebSocket) -> None:
        origin = websocket.headers.get("origin")
        if origin and origin not in origins:
            await websocket.close(code=1008)
            return
        await websocket.accept()
        await websocket.send_json({"type": "hello", "version": __version__, "state": "idle",
                                   "assistant": settings.assistant.name, "locked": True,
                                   "account": account.state.public()})
        with contextlib.suppress(WebSocketDisconnect, RuntimeError):
            while True:  # the HUD pings; sign-in completion restarts the server (WS closes)
                msg = await websocket.receive_json()
                if isinstance(msg, dict) and msg.get("type") == "ping":
                    await websocket.send_json({"type": "pong"})

    dist = REPO_ROOT / "frontend" / "dist"
    if (dist / "index.html").is_file():
        from fastapi.staticfiles import StaticFiles

        app.mount("/", StaticFiles(directory=dist, html=True), name="hud")

    @app.middleware("http")
    async def _no_cache(request: Request, call_next):  # the HUD must pick up the new state
        resp = await call_next(request)
        if request.url.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    return app
