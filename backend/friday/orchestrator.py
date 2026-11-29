"""Conversation orchestrator: owns sessions, the GPU gate, confirmations and event publishing.

Inputs arrive from the HUD (text) and, from Phase 3, from the voice pipeline. Each user turn
runs the Agent and translates its events into bus events the HUD (and later TTS) consume:

    transcript{role:user}  -> state:thinking -> llm.thinking* / llm.token* / tool.* ->
    transcript{role:assistant} -> state:idle
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from friday.brain.agent import Agent
from friday.brain.gate import LLMGate
from friday.brain.llm_client import LLMUnavailable
from friday.config import Settings
from friday.events import EventBus
from friday.memory.extractor import FactExtractor
from friday.memory.store import MemoryStore
from friday.workspace import WorkspaceService

log = logging.getLogger(__name__)

EXPLICIT_MEMORY = re.compile(
    r"\b(remember|don't forget|keep in mind|note that|for future reference)\b", re.I)


class Orchestrator:
    def __init__(self, settings: Settings, bus: EventBus, agent: Agent, memory: MemoryStore,
                 extractor: FactExtractor, gate: LLMGate,
                 workspace: WorkspaceService | None = None) -> None:
        self.settings = settings
        self.workspace = workspace
        self.bus = bus
        self.agent = agent
        self.memory = memory
        self.extractor = extractor
        self.gate = gate
        self.session_id = self._new_session_id()
        self._last_turn_at = 0.0
        self._user_turns_since_extract = 0
        self._current: asyncio.Task | None = None
        self._pending_confirms: dict[str, asyncio.Future[bool]] = {}
        self._bg: set[asyncio.Task] = set()
        self.is_speaking: Callable[[], bool] = lambda: False  # set by the voice service

    # ------------------------------------------------------------------ sessions
    @staticmethod
    def _new_session_id() -> str:
        return time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]

    def _maybe_rotate_session(self) -> None:
        idle_s = time.monotonic() - self._last_turn_at
        if self._last_turn_at and idle_s > self.settings.agent.session_idle_minutes * 60:
            self.new_session()

    def _set_session(self, session_id: str) -> None:
        self.session_id = session_id
        self.agent.router.reset()
        self.bus.publish("session", session_id=session_id)
        log.info("Session %s", session_id)

    def _env_filter(self) -> dict:
        ws = self.workspace
        return {"environment_id": ws.active_id, "default_env": ws.default_id} if ws else {}

    async def restore_session(self) -> None:
        """On startup, continue the active environment's last chat if it was recent."""
        last = await self.memory.last_session(**self._env_filter())
        if last is None:
            return
        sid, at = last
        idle = (datetime.now(UTC) - at).total_seconds()
        if idle < self.settings.agent.session_idle_minutes * 60:
            self.session_id = sid
            self._last_turn_at = time.monotonic() - idle
            log.info("Resumed session %s", sid)

    def new_session(self) -> str:
        """Start a fresh conversation; the one that just ended gets mined for facts."""
        self._schedule_extraction(force=True)
        self._last_turn_at = 0.0
        self._set_session(self._new_session_id())
        return self.session_id

    async def resume_session(self, session_id: str) -> None:
        """Continue an earlier conversation: its turns become the model's history again.
        A chat from another environment switches to that environment."""
        await self.stop()
        if self.workspace:
            env = await self.memory.chat_environment(session_id, self.workspace.default_id)
            if env is not None and env != self.workspace.active_id and self.workspace.get(env):
                self.workspace.activate(env)
        if session_id != self.session_id:
            self._schedule_extraction(force=True)
            self._last_turn_at = time.monotonic()
            self._set_session(session_id)

    async def switch_environment(self, env_id: int) -> str:
        """Activate an environment and open its most recent chat (or a new one)."""
        await self.stop()
        assert self.workspace is not None
        self.workspace.activate(env_id)
        last = await self.memory.last_session(**self._env_filter())
        if last is None:
            return self.new_session()
        if last[0] != self.session_id:
            self._schedule_extraction(force=True)
            self._last_turn_at = time.monotonic()
            self._set_session(last[0])
        return self.session_id

    # ------------------------------------------------------------------ public API
    @property
    def busy(self) -> bool:
        return self._current is not None and not self._current.done()

    async def submit_text(self, text: str, source: str = "text") -> asyncio.Task | None:
        text = text.strip()
        if not text:
            return None
        await self.stop()  # a new request interrupts the current one (barge-in)
        self.gate.touch()
        self._current = asyncio.create_task(self._handle(text, source))
        return self._current

    async def stop(self) -> None:
        task = self._current
        if task and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        for fut in self._pending_confirms.values():
            if not fut.done():
                fut.set_result(False)
        self._pending_confirms.clear()

    def resolve_confirmation(self, confirm_id: str, approved: bool) -> bool:
        fut = self._pending_confirms.get(confirm_id)
        if fut is None or fut.done():
            return False
        fut.set_result(bool(approved))
        return True

    async def _confirm(self, name: str, args: dict[str, Any], summary: str) -> bool:
        cid = uuid.uuid4().hex[:8]
        fut: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
        self._pending_confirms[cid] = fut
        self.bus.publish("confirm.request", id=cid, tool=name, args=args, summary=summary)
        try:
            return await asyncio.wait_for(fut, self.settings.agent.confirm_timeout_s)
        except TimeoutError:
            return False
        finally:
            self._pending_confirms.pop(cid, None)
            self.bus.publish("confirm.closed", id=cid)

    # ------------------------------------------------------------------ turn handling
    async def _handle(self, text: str, source: str) -> None:
        self._maybe_rotate_session()
        if self.workspace:
            try:
                await self.memory.ensure_chat(self.session_id, self.workspace.active_id)
            except Exception as exc:
                log.warning("Could not tag chat with its environment: %s", exc)
        turn_id = uuid.uuid4().hex[:8]
        self.bus.publish("transcript", role="user", text=text, final=True, turn=turn_id,
                         source=source)
        self.bus.set_state("thinking")
        reply = ""
        called: set[str] = set()
        try:
            async with self.gate.lock:
                async for ev in self.agent.run(text, self.session_id, confirm=self._confirm):
                    match ev["type"]:
                        case "start":
                            self.bus.publish("llm.start", turn=turn_id, think=ev["think"],
                                             tool_domain=ev.get("tool_domain", False))
                        case "thinking":
                            self.bus.publish("llm.thinking", turn=turn_id, text=ev["text"])
                        case "token":
                            self.bus.publish("llm.token", turn=turn_id, text=ev["text"])
                        case "retract":  # reply discarded (claimed an action without a tool)
                            self.bus.publish("llm.retract", turn=turn_id)
                        case "tool_call":
                            called.add(ev["name"])
                            self.bus.publish("tool.call", turn=turn_id, name=ev["name"],
                                             args=ev["args"])
                        case "tool_result":
                            self.bus.publish("tool.result", turn=turn_id, name=ev["name"],
                                             ok=ev["ok"], denied=ev["denied"],
                                             output=ev["output"][:500])
                        case "done":
                            reply = ev["text"]
                            self.bus.publish("transcript", role="assistant", text=reply,
                                             final=True, turn=turn_id, stats=ev["stats"],
                                             think=ev["think"])
            # Safety net: small models sometimes *say* "I'll remember that" without calling the
            # tool. An explicit request then gets immediate, schema-constrained extraction.
            if reply and EXPLICIT_MEMORY.search(text) and "remember" not in called:
                self._spawn(self._extract_explicit(text))
        except asyncio.CancelledError:
            self.bus.publish("llm.cancelled", turn=turn_id)
            raise
        except LLMUnavailable as exc:
            log.error("LLM unavailable: %s", exc)
            self.bus.publish("error", source="llm", turn=turn_id,
                             message="My language model isn't reachable. Is Ollama running?")
        except Exception as exc:
            log.exception("Turn failed")
            self.bus.publish("error", source="agent", turn=turn_id, message=str(exc))
        finally:
            # The reply may still be playing (voice output): stay "speaking" until it ends.
            self.bus.set_state("speaking" if self.is_speaking() else "idle")
            self._last_turn_at = time.monotonic()

        self._user_turns_since_extract += 1
        if self._user_turns_since_extract >= self.settings.memory.extract_after_turns:
            self._schedule_extraction()

    # ------------------------------------------------------------------ learning
    def _spawn(self, coro) -> None:
        task = asyncio.create_task(coro)
        self._bg.add(task)
        task.add_done_callback(self._bg.discard)

    def _schedule_extraction(self, force: bool = False) -> None:
        if not force and self._user_turns_since_extract == 0:
            return
        n = max(2, self._user_turns_since_extract * 2)
        self._user_turns_since_extract = 0
        self._spawn(self._extract(self.session_id, n))

    def _announce(self, facts) -> None:
        for f in facts:
            self.bus.publish("memory.learned", id=f.id, content=f.content, category=f.category)

    async def _extract(self, session_id: str, n_turns: int) -> None:
        try:
            turns = await self.memory.recent_turns(session_id, limit=n_turns)
            async with self.gate.lock:  # waits for any live turn to finish first
                self._announce(await self.extractor.extract(turns))
        except Exception as exc:
            log.warning("Fact extraction failed: %s", exc)

    async def _extract_explicit(self, text: str) -> None:
        try:
            async with self.gate.lock:
                facts = await self.extractor.extract_explicit(text)
            self._announce(facts)
            if not facts:
                log.warning("Explicit memory request produced no fact: %r", text)
        except Exception as exc:
            log.warning("Explicit memory extraction failed: %s", exc)

    async def shutdown(self) -> None:
        await self.stop()
        for t in list(self._bg):
            t.cancel()
