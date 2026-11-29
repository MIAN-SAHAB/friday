"""Organizer persistence. All datetimes are stored in UTC and returned timezone-aware."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import Engine
from sqlmodel import Session, SQLModel, col, or_, select

from friday.memory.models import utcnow
from friday.organizer.models import Note, Reminder, Task

PRIORITIES = ("low", "normal", "high")
REPEATS = ("daily", "weekdays", "weekly")


def as_utc(dt: datetime) -> datetime:
    return dt.astimezone(UTC)


def aware(dt: datetime | None) -> datetime | None:
    """SQLite drops tzinfo; values are UTC by convention."""
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def next_occurrence(due: datetime, repeat: str) -> datetime:
    local = due.astimezone()
    step = timedelta(days=7 if repeat == "weekly" else 1)
    nxt = local + step
    if repeat == "weekdays":
        while nxt.weekday() >= 5:
            nxt += timedelta(days=1)
    return nxt


class OrganizerStore:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        SQLModel.metadata.create_all(engine, tables=[Reminder.__table__, Task.__table__,  # type: ignore[attr-defined]
                                                     Note.__table__])  # type: ignore[attr-defined]

    def _s(self) -> Session:
        return Session(self.engine, expire_on_commit=False)

    async def _run(self, fn):
        return await asyncio.to_thread(fn)

    @staticmethod
    def _fix(obj):
        for f in ("due_at", "created_at", "fired_at", "completed_at", "updated_at"):
            if hasattr(obj, f):
                setattr(obj, f, aware(getattr(obj, f)))
        return obj

    # ------------------------------------------------------------------ reminders
    async def add_reminder(self, text: str, due: datetime, kind: str = "reminder",
                           repeat: str | None = None) -> Reminder:
        def w() -> Reminder:
            with self._s() as s:
                r = Reminder(text=text, due_at=as_utc(due), kind=kind,
                             repeat=repeat if repeat in REPEATS else None)
                s.add(r)
                s.commit()
                s.refresh(r)
                return self._fix(r)

        return await self._run(w)

    async def pending_reminders(self, limit: int = 50) -> list[Reminder]:
        def r() -> list[Reminder]:
            with self._s() as s:
                q = (select(Reminder).where(Reminder.status == "pending")
                     .order_by(col(Reminder.due_at)).limit(limit))
                return [self._fix(x) for x in s.exec(q)]

        return await self._run(r)

    async def next_due(self) -> Reminder | None:
        items = await self.pending_reminders(limit=1)
        return items[0] if items else None

    async def mark_fired(self, rid: int) -> Reminder | None:
        """Mark fired; repeating reminders are rescheduled instead."""
        def w() -> Reminder | None:
            with self._s() as s:
                r = s.get(Reminder, rid)
                if r is None:
                    return None
                r.fired_at = utcnow()
                if r.repeat:
                    nxt = next_occurrence(aware(r.due_at), r.repeat)
                    while nxt <= utcnow():  # catch up after downtime without spamming
                        nxt = next_occurrence(nxt, r.repeat)
                    r.due_at = as_utc(nxt)
                else:
                    r.status = "fired"
                s.add(r)
                s.commit()
                return self._fix(r)

        return await self._run(w)

    async def cancel_reminder(self, rid: int) -> Reminder | None:
        def w() -> Reminder | None:
            with self._s() as s:
                r = s.get(Reminder, rid)
                if r is None or r.status != "pending":
                    return None
                r.status = "cancelled"
                s.add(r)
                s.commit()
                return self._fix(r)

        return await self._run(w)

    # ------------------------------------------------------------------ tasks
    async def add_task(self, title: str, due: datetime | None = None, priority: str = "normal",
                       notes: str = "") -> Task:
        def w() -> Task:
            with self._s() as s:
                t = Task(title=title.strip(), due_at=as_utc(due) if due else None,
                         priority=priority if priority in PRIORITIES else "normal", notes=notes)
                s.add(t)
                s.commit()
                s.refresh(t)
                return self._fix(t)

        return await self._run(w)

    async def list_tasks(self, include_done: bool = False, limit: int = 100) -> list[Task]:
        def r() -> list[Task]:
            with self._s() as s:
                q = select(Task)
                if not include_done:
                    q = q.where(Task.done == False)  # noqa: E712
                q = q.order_by(col(Task.done), col(Task.due_at).is_(None), col(Task.due_at),
                               col(Task.id)).limit(limit)
                return [self._fix(x) for x in s.exec(q)]

        return await self._run(r)

    async def find_task(self, ref: str | int) -> list[Task]:
        """By id ('3', '#3') or by words in the title (open tasks first)."""
        ref_s = str(ref).strip().lstrip("#")

        def r() -> list[Task]:
            with self._s() as s:
                if ref_s.isdigit():
                    t = s.get(Task, int(ref_s))
                    return [self._fix(t)] if t else []
                words = [w for w in ref_s.lower().split() if len(w) > 2] or [ref_s.lower()]
                q = select(Task).where(*[col(Task.title).ilike(f"%{w}%") for w in words])
                return [self._fix(x) for x in s.exec(q.order_by(col(Task.done), col(Task.id)))]

        return await self._run(r)

    async def set_task_done(self, tid: int, done: bool = True) -> Task | None:
        def w() -> Task | None:
            with self._s() as s:
                t = s.get(Task, tid)
                if t is None:
                    return None
                t.done, t.completed_at = done, (utcnow() if done else None)
                s.add(t)
                s.commit()
                return self._fix(t)

        return await self._run(w)

    async def delete_task(self, tid: int) -> bool:
        def w() -> bool:
            with self._s() as s:
                t = s.get(Task, tid)
                if t is None:
                    return False
                s.delete(t)
                s.commit()
                return True

        return await self._run(w)

    # ------------------------------------------------------------------ notes
    async def add_note(self, body: str, title: str = "") -> Note:
        def w() -> Note:
            with self._s() as s:
                n = Note(title=(title or body.split("\n", 1)[0])[:80].strip(), body=body.strip())
                s.add(n)
                s.commit()
                s.refresh(n)
                return self._fix(n)

        return await self._run(w)

    async def search_notes(self, query: str = "", limit: int = 10) -> list[Note]:
        def r() -> list[Note]:
            with self._s() as s:
                q = select(Note).order_by(col(Note.updated_at).desc()).limit(limit)
                words = [w for w in query.lower().split() if len(w) > 2]
                if words:
                    q = q.where(or_(*[col(Note.body).ilike(f"%{w}%") for w in words],
                                    *[col(Note.title).ilike(f"%{w}%") for w in words]))
                return [self._fix(x) for x in s.exec(q)]

        return await self._run(r)

    async def delete_note(self, nid: int) -> Note | None:
        def w() -> Note | None:
            with self._s() as s:
                n = s.get(Note, nid)
                if n is None:
                    return None
                s.delete(n)
                s.commit()
                return n

        return await self._run(w)
