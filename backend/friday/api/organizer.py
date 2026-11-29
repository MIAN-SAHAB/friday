"""HUD endpoints: calendar connection + agenda, tasks, reminders, notes."""

from __future__ import annotations

from dataclasses import asdict
from datetime import timedelta

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from friday.container import Friday
from friday.integrations.google_calendar.analyzer import analyze_day
from friday.integrations.google_calendar.auth import CalendarAuthError
from friday.tools.timeparse import now, parse_when

router = APIRouter(prefix="/api", tags=["organizer"])


def _f(request: Request) -> Friday:
    return request.app.state.friday


# ------------------------------------------------------------------ calendar
@router.get("/calendar/status")
async def calendar_status(request: Request) -> dict:
    return _f(request).calendar.status()


@router.post("/calendar/connect")
async def calendar_connect(request: Request) -> dict:
    """Opens Google's sign-in page in the default browser and waits (up to 5 min)."""
    return await _f(request).calendar.connect()


@router.post("/calendar/disconnect")
async def calendar_disconnect(request: Request) -> dict:
    return _f(request).calendar.disconnect()


def _event_json(e) -> dict:
    d = asdict(e)
    d.pop("raw", None)
    d["start"], d["end"] = e.start.isoformat(), e.end.isoformat()
    return d


@router.get("/calendar/agenda")
async def calendar_agenda(request: Request, days: int = Query(default=2, ge=1, le=14)) -> dict:
    cal = _f(request).calendar
    if cal.cal is None:
        return {"connected": False, "days": []}
    start = now().replace(hour=0, minute=0, second=0, microsecond=0)
    try:
        events = await cal.cal.client.list_events(start, start + timedelta(days=days))
    except CalendarAuthError as exc:
        raise HTTPException(401, str(exc)) from exc
    out = []
    for d in range(days):
        rep = analyze_day(events, start + timedelta(days=d), cal.cal.wh, now())
        out.append({"date": rep.day.date().isoformat(), "events": [_event_json(e) for e in rep.events],
                    "meeting_hours": round(rep.meeting_minutes / 60, 1), "warnings": rep.warnings(),
                    "focus_slots": [[s.isoformat(), e.isoformat()] for s, e in rep.focus_slots]})
    return {"connected": True, "days": out}


# ------------------------------------------------------------------ tasks
class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    due: str = ""
    priority: str = "normal"


@router.get("/tasks")
async def list_tasks(request: Request, include_done: bool = False) -> list:
    return await _f(request).organizer.list_tasks(include_done=include_done)


@router.post("/tasks", status_code=201)
async def add_task(body: TaskIn, request: Request):
    due = parse_when(body.due) if body.due else None
    if body.due and due is None:
        raise HTTPException(422, f"Couldn't understand due date '{body.due}'")
    return await _f(request).organizer.add_task(body.title, due, body.priority)


@router.post("/tasks/{task_id}/done")
async def task_done(task_id: int, request: Request, done: bool = True):
    t = await _f(request).organizer.set_task_done(task_id, done)
    if t is None:
        raise HTTPException(404, "task not found")
    return t


@router.delete("/tasks/{task_id}", status_code=204)
async def delete_task(task_id: int, request: Request) -> None:
    if not await _f(request).organizer.delete_task(task_id):
        raise HTTPException(404, "task not found")


# ------------------------------------------------------------------ reminders & notes
@router.get("/reminders")
async def reminders(request: Request) -> list:
    return await _f(request).organizer.pending_reminders()


@router.delete("/reminders/{rid}", status_code=204)
async def cancel_reminder(rid: int, request: Request) -> None:
    f = _f(request)
    if await f.organizer.cancel_reminder(rid) is None:
        raise HTTPException(404, "no pending reminder")
    f.reminders.poke()


@router.get("/notes")
async def notes(request: Request, q: str = "") -> list:
    return await _f(request).organizer.search_notes(q, limit=50)
