"""Serialises GPU work. Ollama runs one request at a time (OLLAMA_NUM_PARALLEL=1), so background
jobs (fact extraction, reflection) take the same lock as live conversation and back off while the
user is active."""

from __future__ import annotations

import asyncio
import time


class LLMGate:
    def __init__(self) -> None:
        self.lock = asyncio.Lock()
        self._last_user_activity = 0.0

    def touch(self) -> None:
        """Call whenever the user does something (speaks, types)."""
        self._last_user_activity = time.monotonic()

    def idle_for(self) -> float:
        return time.monotonic() - self._last_user_activity

    @property
    def busy(self) -> bool:
        return self.lock.locked()

    async def run_when_idle(self, min_idle_s: float, coro_fn, *args, **kwargs):
        """Run a background job only if the user has been quiet; returns None if skipped."""
        if self.busy or self.idle_for() < min_idle_s:
            return None
        async with self.lock:
            return await coro_fn(*args, **kwargs)
