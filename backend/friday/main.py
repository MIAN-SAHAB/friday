"""FastAPI entry point: REST + a single WebSocket that streams Friday's events to the HUD."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator, Callable

import anyio
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from friday import __version__, resources
from friday.account import AccountService
from friday.account_sync import sync_environments
from friday.api.chats import router as chats_router
from friday.api.memory import router as memory_router
from friday.api.organizer import router as organizer_router
from friday.api.workspaces import router as workspaces_router
from friday.brain.cloud_llm import CloudLLM, FallbackLLM
from friday.brain.llm_client import LLM, Embedder, OllamaLLM
from friday.config import REPO_ROOT, Settings, get_settings
from friday.container import Friday
from friday.events import EventBus
from friday.health import check_ollama, check_wakeword, check_web
from friday.locked import add_account_routes, allowed_origins, create_locked_app
from friday.voice import VoiceService

log = logging.getLogger("friday")

RESOURCE_INTERVAL_S = 2.0


async def _resource_loop(bus: EventBus) -> None:
    resources.snapshot()  # prime psutil's cpu_percent baseline
    while True:
        await asyncio.sleep(RESOURCE_INTERVAL_S)
        if bus.subscriber_count:
            snap = await asyncio.to_thread(resources.snapshot)
            bus.publish("resources", **snap.to_dict())


def create_app(settings: Settings | None = None, *, llm: LLM | None = None,
               embedder: Embedder | None = None, background: bool = True,
               account: AccountService | None = None,
               restart: Callable[[], None] | None = None) -> FastAPI:
    settings = settings or get_settings()
    bus = EventBus()
    fallback: FallbackLLM | None = None
    if llm is None and account is not None and settings.llm.cloud_fallback:
        # Local AI first; the account's cloud model only when Ollama can't answer at all.
        fallback = FallbackLLM(
            OllamaLLM(settings), CloudLLM(account.base, account.token),
            on_switch=lambda active, why: bus.publish("llm.fallback", active=active, reason=why))
        llm = fallback
    friday = Friday.build(settings, bus, llm=llm, embedder=embedder)
    if account is not None:  # signed-in desktop app: Friday knows who she's working for
        friday.agent.about_user = account.about_user()
        friday.suggestions.about_user = friday.agent.about_user
        friday.suggestions.level = account.proactive_level()
    voice = (VoiceService(settings, bus, friday.orchestrator, prefs=friday.prefs)
             if settings.audio.enabled else None)

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        for d in (settings.paths.data, settings.paths.models, settings.paths.secrets):
            d.mkdir(parents=True, exist_ok=True)
        ollama = await check_ollama(settings)
        if not ollama["reachable"]:
            log.warning("Ollama not reachable at %s; LLM features disabled until it is.",
                        ollama["url"])
        elif ollama["missing"]:
            log.warning("Ollama models missing: %s (run scripts/setup.ps1)", ollama["missing"])
        try:
            await friday.orchestrator.restore_session()
        except Exception as exc:  # a broken DB must not stop the server
            log.warning("Could not restore the last chat: %s", exc)
        if background:
            friday.start_background()
        if account is not None and background:
            async def _sync() -> None:
                try:
                    await sync_environments(friday.workspace, account, friday.memory)
                except Exception as exc:  # noqa: BLE001 - offline sync must never stop Friday
                    log.warning("Environment sync failed: %s", exc)
            asyncio.get_running_loop().create_task(_sync())
        voice_start = asyncio.create_task(voice.start()) if voice and background else None
        task = asyncio.create_task(_resource_loop(bus))
        try:
            yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
            if voice_start:
                voice_start.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await voice_start
                await voice.shutdown()
            await friday.shutdown()

    app = FastAPI(title="Friday", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.state.bus = bus
    app.state.friday = friday
    app.state.voice = voice
    app.state.account = account
    if account is not None:
        add_account_routes(app, account, settings, restart or (lambda: None))

    def voice_status() -> dict:
        return voice.status() if voice else {"enabled": False, "ready": False}

    # Who may talk to this Friday from a web page: the HUD itself, the dev server and the
    # account website (its Chat page uses Friday on this PC). Any other site is refused, so a
    # random web page can't drive Friday through the browser.
    origins = allowed_origins(settings, account)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=sorted(origins),
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def private_network(request, call_next):  # Chrome: public site -> 127.0.0.1 preflight
        response = await call_next(request)
        if (request.method == "OPTIONS" and request.headers.get("origin") in origins
                and request.headers.get("access-control-request-private-network")):
            response.headers["Access-Control-Allow-Private-Network"] = "true"
        return response
    app.include_router(memory_router)
    app.include_router(chats_router)
    app.include_router(workspaces_router)
    app.include_router(organizer_router)

    @app.get("/api/health")
    async def health() -> dict:
        return {
            "status": "ok",
            "version": __version__,
            "assistant": settings.assistant.name,
            "state": bus.state,
            "model": friday.models.current,
            "tools": friday.tools.names(),
            "ollama": await check_ollama(settings),
            "calendar": friday.calendar.status(),
            "web": await check_web(settings),
            "wakeword": check_wakeword(settings),
            "voice": voice_status(),
            "images": friday.images.status(),
        }

    @app.get("/api/images/{name}")
    async def get_image(name: str):
        p = friday.images.path_for(name)
        if p is None:
            raise HTTPException(404, "No such image")
        return FileResponse(p, media_type="image/png")

    @app.get("/api/suggestions")
    async def get_suggestions() -> list[dict]:
        return [{"id": i.id, "title": i.title, "body": i.body, "action": i.action or ""}
                for i in await friday.suggestions.current()]

    @app.post("/api/suggestions/refresh")
    async def refresh_suggestions() -> list[dict]:
        async with friday.gate.lock:
            items = await friday.suggestions.suggest(force=True)
        return [{"id": i.id, "title": i.title, "body": i.body, "action": i.action or ""} for i in items]

    @app.get("/api/models")
    async def list_models() -> dict:
        return await friday.models.list()

    @app.post("/api/models/select")
    async def select_model(body: dict) -> dict:
        try:
            return await friday.models.select(str(body.get("name", "")))
        except KeyError as e:
            raise HTTPException(404, "That model isn't installed in Ollama") from e

    @app.get("/api/resources")
    async def get_resources() -> dict:
        return (await asyncio.to_thread(resources.snapshot)).to_dict()

    async def handle_client_message(msg: dict, websocket: WebSocket) -> None:
        orch = friday.orchestrator
        match msg.get("type"):
            case "ping":
                await websocket.send_json({"type": "pong"})
            case "ui.text_input":
                text = str(msg.get("text", ""))
                if not (voice and voice.handle_command(text)):  # "stop listening" typed
                    await orch.submit_text(text, source="text")
            case "ui.stop":
                await orch.stop()
                if voice:
                    voice.stop_speaking()
            case "ui.push_to_talk":
                if voice:
                    await voice.push_to_talk()
            case "ui.voice":  # HUD toggles: {"mic": bool} / {"speak_typed": bool}
                if voice and isinstance(msg.get("mic"), bool):
                    voice.set_mic(msg["mic"])
                if voice and isinstance(msg.get("speak_typed"), bool):
                    voice.set_speak_typed(msg["speak_typed"])
            case "confirm.response":
                orch.resolve_confirmation(str(msg.get("id")), bool(msg.get("approved")))
            case other:
                log.debug("Ignoring unknown client message %r", other)

    @app.websocket("/ws")
    async def ws(websocket: WebSocket) -> None:
        origin = websocket.headers.get("origin")
        if origin and origin not in origins:
            log.warning("Refused a WebSocket from %s", origin)
            await websocket.close(code=1008)
            return
        await websocket.accept()
        async with bus.subscribe() as queue:
            await websocket.send_json(
                {"type": "hello", "version": __version__, "state": bus.state,
                 "cloud_llm": bool(fallback and fallback.using_cloud),
                 "assistant": settings.assistant.name, "model": friday.models.current,
                 "session_id": friday.orchestrator.session_id, "voice": voice_status(),
                 "environment": friday.workspace.active_summary(),
                 "account": account.state.public() if account else None}
            )

            # Structured concurrency (anyio task group) so a server shutdown / client close
            # cancels both directions cleanly; hand-rolled asyncio task juggling raced with
            # Starlette's cancel scope.
            async def pump_out(scope: anyio.CancelScope) -> None:
                try:
                    while True:
                        await websocket.send_json(await queue.get())
                except (WebSocketDisconnect, RuntimeError, OSError):
                    scope.cancel()  # client gone: stop reading too

            try:
                async with anyio.create_task_group() as tg:
                    tg.start_soon(pump_out, tg.cancel_scope)
                    try:
                        while True:
                            try:
                                msg = await websocket.receive_json()
                            except ValueError:  # malformed frame: ignore, keep the session
                                continue
                            if isinstance(msg, dict):
                                await handle_client_message(msg, websocket)
                    finally:
                        tg.cancel_scope.cancel()
            except* WebSocketDisconnect:
                pass

    # The built HUD (frontend/dist, `npm run build`) is served from here too, so the desktop app
    # and a browser need only http://127.0.0.1:8765. Mounted last: API and /ws routes win.
    dist = REPO_ROOT / "frontend" / "dist"
    if (dist / "index.html").is_file():
        from fastapi.staticfiles import StaticFiles

        app.mount("/", StaticFiles(directory=dist, html=True), name="hud")

    return app


def run() -> None:
    """Start Friday. With accounts enabled (the default), a verified Friday account is required:
    without one a small sign-in app runs; after sign-in (or sign-out) the server restarts itself
    in-process with that account's data."""
    import uvicorn

    settings = get_settings()
    logging.basicConfig(
        level=settings.server.log_level.upper(),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )
    for noisy in ("httpx", "chromadb", "apscheduler"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    account = AccountService(settings) if settings.account.enabled else None
    while True:
        holder: dict[str, uvicorn.Server] = {}
        again = {"restart": False}

        def restart(again: dict = again, holder: dict = holder) -> None:
            again["restart"] = True
            holder["server"].should_exit = True

        if account is None:
            app = create_app(settings)
        elif account.check().signed_in:
            log.info("Signed in as %s", account.state.user.get("email"))
            app = create_app(account.account_settings(), account=account, restart=restart)
        else:
            log.info("Not signed in (%s): starting the sign-in screen", account.state.status)
            app = create_locked_app(settings, account, restart)
        server = uvicorn.Server(uvicorn.Config(app, host=settings.server.host,
                                               port=settings.server.port,
                                               log_level=settings.server.log_level))
        holder["server"] = server
        server.run()
        if not again["restart"]:
            break
        log.info("Restarting for the account change...")


if __name__ == "__main__":
    run()
