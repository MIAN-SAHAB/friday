"""In-process async event bus. Backend modules publish; WebSocket clients subscribe.

Every event is a JSON-serialisable dict: {"type": "<kind>", ...payload}.
Message types are documented in docs/ARCHITECTURE.md (WebSocket protocol).
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import AsyncIterator
from typing import Any

AssistantState = str  # "idle" | "listening" | "thinking" | "speaking"


class EventBus:
    def __init__(self, queue_size: int = 256) -> None:
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        self._internal: set[asyncio.Queue[dict[str, Any]]] = set()
        self._queue_size = queue_size
        self.state: AssistantState = "idle"

    def publish(self, type_: str, **payload: Any) -> None:
        event = {"type": type_, "ts": time.time(), **payload}
        for q in list(self._subscribers):
            if q.full():  # slow consumer: drop its oldest event rather than block producers
                with contextlib.suppress(asyncio.QueueEmpty):
                    q.get_nowait()
            q.put_nowait(event)

    def set_state(self, state: AssistantState) -> None:
        if state != self.state:
            self.state = state
            self.publish("state", state=state)

    @contextlib.asynccontextmanager
    async def subscribe(self, internal: bool = False) -> AsyncIterator[asyncio.Queue[dict[str, Any]]]:
        """internal=True: an in-process consumer (voice output) that must see every token, so
        its queue is unbounded, and it doesn't count as a HUD client."""
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=0 if internal else self._queue_size)
        self._subscribers.add(q)
        if internal:
            self._internal.add(q)
        try:
            yield q
        finally:
            self._subscribers.discard(q)
            self._internal.discard(q)

    @property
    def subscriber_count(self) -> int:
        """Connected HUD clients (in-process consumers excluded)."""
        return len(self._subscribers) - len(self._internal)
