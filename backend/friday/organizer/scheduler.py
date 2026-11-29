"""Fires reminders and timers at their due time.

One asyncio loop sleeps until the next pending reminder (at most 30 s, so clock changes and
sleep/hibernate are tolerated) and wakes early when a new reminder is added. Reminders that
came due while Friday was off fire on startup, marked as missed.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

from friday.events import EventBus
from friday.organizer.models import Reminder
from friday.organizer.store import OrganizerStore
from friday.tools.timeparse import fmt

log = logging.getLogger(__name__)

Notifier = Callable[[str, str], Awaitable[bool]]
MAX_SLEEP_S = 30.0
MISSED_AFTER = timedelta(minutes=2)


class ReminderScheduler:
    def __init__(self, store: OrganizerStore, bus: EventBus,
                 notifier: Notifier | None = None) -> None:
        self.store = store
        self.bus = bus
        self.notifier = notifier
        self._wake = asyncio.Event()
        self._task: asyncio.Task | None = None

    def poke(self) -> None:
        """Call after adding/cancelling a reminder so the loop re-plans its sleep."""
        self._wake.set()

    def start(self) -> None:
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task

    async def fire(self, r: Reminder) -> None:
        now = datetime.now(UTC)
        missed = now - r.due_at > MISSED_AFTER
        await self.store.mark_fired(r.id)  # first, so a crash never re-fires it in a loop
        title = "Timer done" if r.kind == "timer" else "Reminder"
        body = r.text + (f" (was due {fmt(r.due_at.astimezone())})" if missed else "")
        log.info("%s: %s", title, body)
        self.bus.publish("reminder", id=r.id, kind=r.kind, text=r.text, missed=missed,
                         due_at=r.due_at.isoformat(), repeat=r.repeat)
        if self.notifier:
            await self.notifier(f"Friday · {title}", body)

    async def tick(self) -> float:
        """Fire everything due; return seconds until the next check."""
        while (r := await self.store.next_due()) and r.due_at <= datetime.now(UTC):
            try:
                await self.fire(r)
            except Exception:
                log.exception("Firing reminder %s failed", r.id)
                await self.store.mark_fired(r.id)
        nxt = await self.store.next_due()
        if nxt is None:
            return MAX_SLEEP_S
        return max(0.05, min(MAX_SLEEP_S, (nxt.due_at - datetime.now(UTC)).total_seconds()))

    async def _loop(self) -> None:
        while True:
            try:
                delay = await self.tick()
            except Exception:
                log.exception("Reminder loop error")
                delay = MAX_SLEEP_S
            self._wake.clear()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), delay)
