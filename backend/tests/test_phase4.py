import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from friday.brain.tool_router import ToolRouter
from friday.events import EventBus
from friday.integrations.google_calendar.analyzer import WorkHours, analyze_day, find_slots
from friday.integrations.google_calendar.client import Event, GoogleCalendarClient
from friday.integrations.google_calendar.tools import CalendarTools
from friday.organizer.scheduler import ReminderScheduler
from friday.organizer.store import OrganizerStore, next_occurrence
from friday.organizer.tools import register_organizer_tools
from friday.tools.files import FileAccessError, FileGuard, register_file_tools
from friday.tools.registry import ToolRegistry
from friday.tools.system import match_app
from friday.tools.timeparse import now

ALL = {"core", "calendar", "tasks", "files", "system", "code"}


# ------------------------------------------------------------------ tool router
@pytest.mark.parametrize("text,expected", [
    ("Hey Friday, how are you?", {"core"}),                        # the name isn't a weekday
    ("Thanks Friday!", {"core"}),
    ("What's on my calendar for Friday?", {"core", "calendar"}),
    ("Remind me to call mom at 6", {"core", "tasks"}),
    ("Add milk to my shopping list", {"core", "tasks"}),
    ("Find the invoice PDF in my downloads", {"core", "files"}),
    ("Open Spotify", {"core", "system"}),
    ("Run this python script for me", {"core", "code"}),
])
def test_router_groups(text, expected):
    assert ToolRouter().select(text, ALL) == expected


def test_router_is_sticky_for_follow_ups():
    r = ToolRouter()
    assert "calendar" in r.select("schedule a meeting with Ali tomorrow", ALL)
    assert "calendar" in r.select("make it 4pm instead", ALL)         # follow-up
    assert "calendar" in r.select("invite Hamid too", ALL)
    assert "calendar" not in r.select("ok thanks", ALL)               # expired


# ------------------------------------------------------------------ organizer
@pytest.fixture
def org(memory):
    return OrganizerStore(memory.engine)


async def test_reminder_scheduler_fires_and_notifies(org):
    bus, toasts = EventBus(), []

    async def notifier(title, body):
        toasts.append((title, body))
        return True

    sched = ReminderScheduler(org, bus, notifier)
    reg = ToolRegistry()
    register_organizer_tools(reg, org, sched)
    out = (await reg.execute("timer_start", {"duration": "1 second", "label": "tea"})).output
    assert "Timer #1 'tea'" in out
    async with bus.subscribe() as q:
        sched.start()
        ev = await asyncio.wait_for(_next(q, "reminder"), 5)
        await sched.stop()
    assert ev["text"] == "tea" and ev["kind"] == "timer" and not ev["missed"]
    assert toasts == [("Friday · Timer done", "tea")]
    assert await org.pending_reminders() == []


async def test_missed_reminder_fires_on_startup_marked_missed(org):
    await org.add_reminder("stand-up", now() - timedelta(hours=1))
    bus = EventBus()
    sched = ReminderScheduler(org, bus)
    async with bus.subscribe() as q:
        await sched.tick()
        ev = await _next(q, "reminder")
    assert ev["missed"] is True


async def test_repeating_reminder_reschedules(org):
    r = await org.add_reminder("water plants", now() - timedelta(minutes=1), repeat="daily")
    fired = await org.mark_fired(r.id)
    assert fired.status == "pending" and fired.due_at > datetime.now(UTC)
    sat = datetime(2026, 11, 27, 9, tzinfo=UTC)  # Friday -> weekdays -> Monday
    assert next_occurrence(sat, "weekdays").weekday() == 0


async def test_tasks_and_notes_tools(org):
    reg = ToolRegistry()
    register_organizer_tools(reg, org, ReminderScheduler(org, EventBus()))
    assert "#1" in (await reg.execute("task_add", {"title": "renew passport", "due": "Friday 5pm"})).output
    await reg.execute("task_add", {"title": "buy milk", "priority": "high"})
    listing = (await reg.execute("task_list", {})).output
    assert "renew passport (due Fri" in listing and "buy milk [high]" in listing
    assert "Done: #1" in (await reg.execute("task_complete", {"task": "passport"})).output
    assert "renew passport" not in (await reg.execute("task_list", {})).output
    assert reg.needs_confirmation("task_delete") and reg.needs_confirmation("note_delete")
    await reg.execute("note_add", {"text": "Wifi at the cabin: network Bluebird"})
    assert "Bluebird" in (await reg.execute("note_search", {"query": "cabin wifi"})).output
    bad = (await reg.execute("timer_remind", {"text": "x", "when": "blorp o'clock"})).output
    assert "Couldn't understand" in bad


async def _next(q, type_):
    while True:
        ev = await q.get()
        if ev["type"] == type_:
            return ev


# ------------------------------------------------------------------ files
def test_file_guard_denies_secrets_and_outside(tmp_path: Path):
    g = FileGuard([str(tmp_path)])
    for bad in [tmp_path / "AppData" / "Local" / "x.txt", tmp_path / ".ssh" / "id_rsa",
                tmp_path / "proj" / ".env", tmp_path / "keys" / "server.pem",
                tmp_path / "client_secret_123.json", Path("C:/Windows/win.ini")]:
        with pytest.raises(FileAccessError):
            g.check(bad.resolve())
    assert g.check((tmp_path / "Documents" / "a.txt").resolve())


async def test_file_tools_roundtrip(tmp_path: Path):
    reg = ToolRegistry()
    register_file_tools(reg, [str(tmp_path)])
    target = str(tmp_path / "notes" / "list.txt")
    assert "Created" in (await reg.execute("file_create", {"path": target, "text": "eggs"})).output
    assert "won't overwrite" in (await reg.execute("file_create", {"path": target, "text": "x"})).output
    assert "eggs" in (await reg.execute("file_read", {"path": target})).output
    assert "list.txt" in (await reg.execute("file_find", {"name": "list", "folder": str(tmp_path)})).output
    assert reg.needs_confirmation("file_delete") and reg.needs_confirmation("file_move")
    assert "outside" in (await reg.execute("file_read", {"path": "C:/Windows/win.ini"})).output


def test_app_matching():
    lnks = {"spotify": Path("s.lnk"), "visual studio code": Path("v.lnk"),
            "google chrome": Path("c.lnk"), "uninstall foo": Path("u.lnk")}
    assert match_app("Spotify", lnks)[0] == "spotify"
    assert match_app("chrome", lnks)[0] == "google chrome"
    assert match_app("visual studio code", lnks)[0] == "visual studio code"
    assert match_app("notepad", lnks)[1] == "notepad.exe"
    assert match_app("photoshop", lnks) is None


async def test_code_tool_runs_and_times_out(tmp_path: Path):
    from friday.tools.code import register_code_tools

    reg = ToolRegistry()
    register_code_tools(reg, tmp_path / "sandbox", timeout_s=3)
    yes = lambda *a: _true()  # noqa: E731
    out = (await reg.execute("code_run_python", {"code": "print(sum(range(101)))"}, yes)).output
    assert "[ok]" in out and "5050" in out
    out = (await reg.execute("code_run_python", {"code": "import time; time.sleep(30)"}, yes)).output
    assert "time limit" in out
    denied = await reg.execute("code_run_python", {"code": "print(1)"}, None)
    assert denied.denied


async def _true():
    return True


async def test_web_fetch_needs_approval_for_unmentioned_links():
    from friday.tools.web import register_web_tools

    reg = ToolRegistry()
    register_web_tools(reg, {"engine": "ddgs"})
    reg.observe_user_text("summarise https://example.com/article please")
    assert not reg.needs_confirmation("web_fetch", {"url": "https://example.com/article"})
    assert reg.needs_confirmation("web_fetch", {"url": "https://evil.example/?d=secret"})


# ------------------------------------------------------------------ calendar
def ev(title, h1, m1, h2, m2, day=None, **kw):
    d = day or datetime(2026, 12, 1, tzinfo=now().tzinfo)  # a Tuesday
    return Event(id=title, title=title, start=d.replace(hour=h1, minute=m1),
                 end=d.replace(hour=h2, minute=m2), **kw)


def test_analyzer_finds_conflicts_chains_and_focus():
    day = datetime(2026, 12, 1, tzinfo=now().tzinfo)
    events = [ev("Standup", 9, 0, 9, 30), ev("Design", 9, 30, 10, 30), ev("1:1", 10, 35, 11, 30),
              ev("Review", 11, 30, 12, 0), ev("Lunch talk", 13, 0, 14, 0), ev("Clash", 13, 30, 14, 30),
              ev("Holiday", 0, 0, 0, 0, all_day=True), ev("Declined", 15, 0, 16, 0, declined=True)]
    rep = analyze_day(events, day, WorkHours())
    assert [(a.title, b.title) for a, b in rep.conflicts] == [("Lunch talk", "Clash")]
    assert [e.title for e in rep.long_stretches[0]] == ["Standup", "Design", "1:1", "Review"]
    assert rep.meeting_minutes == 90 + 85 + 90  # merged busy time; declined/all-day ignored
    assert [(s.hour, e.hour) for s, e in rep.focus_slots] == [(14, 18)]
    text = " ".join(rep.warnings())
    assert "3.0 h without a break" in text and "overlap" in text


def test_find_slots_skips_weekends_and_busy_time():
    tue = datetime(2026, 12, 1, tzinfo=now().tzinfo)
    events = [ev("Busy morning", 9, 0, 12, 0)]
    slots = find_slots(events, tue, 1, timedelta(hours=2), WorkHours())
    assert slots[0][0].hour == 12
    sat = datetime(2026, 12, 5, tzinfo=now().tzinfo)
    assert find_slots([], sat, 3, timedelta(hours=1), WorkHours())[0][0].weekday() == 0


class FakeCalendarAPI:
    """Mimics googleapiclient: service.events().list(...).execute() etc."""

    def __init__(self):
        self.items, self.n = {}, 0

    def events(self):
        return self

    def list(self, timeMin, timeMax, q=None, **kw):  # noqa: N803
        lo, hi = datetime.fromisoformat(timeMin), datetime.fromisoformat(timeMax)
        items = [i for i in self.items.values()
                 if datetime.fromisoformat(i["start"]["dateTime"]) < hi
                 and datetime.fromisoformat(i["end"]["dateTime"]) > lo]
        return _Exec({"items": sorted(items, key=lambda i: i["start"]["dateTime"])})

    def insert(self, calendarId, body):  # noqa: N803
        self.n += 1
        item = {**body, "id": f"e{self.n}", "status": "confirmed"}
        self.items[item["id"]] = item
        return _Exec(item)

    def patch(self, calendarId, eventId, body):  # noqa: N803
        self.items[eventId].update(body)
        return _Exec(self.items[eventId])

    def delete(self, calendarId, eventId):  # noqa: N803
        self.items.pop(eventId)
        return _Exec(None)


class _Exec:
    def __init__(self, v):
        self.v = v

    def execute(self):
        return self.v


async def test_calendar_tools_end_to_end():
    api = FakeCalendarAPI()
    cal = CalendarTools(GoogleCalendarClient(lambda: api, tz_name="Asia/Karachi"), WorkHours())
    out = await cal.calendar_add_event("Dentist", "tomorrow 3pm", "30 minutes")
    assert out.startswith("Added 'Dentist'") and "15:00–15:30" in out
    clash = await cal.calendar_add_event("Call with Sara", "tomorrow 3:15pm", "1 hour")
    assert "overlaps 'Dentist'" in clash
    agenda = await cal.calendar_agenda("tomorrow")
    assert "Dentist" in agenda and "overlap" in agenda
    assert "Moved 'Dentist'" in await cal.calendar_move_event("dentist", "tomorrow 5pm")
    assert "17:00" in await cal.calendar_agenda("tomorrow")
    summary = await cal.confirm_summary("Delete", {"event": "dentist"})
    assert summary.startswith("Delete: 17:00–17:30 Dentist")
    assert "Deleted 'Dentist'" in await cal.calendar_delete_event("dentist")
    assert "No upcoming event" in await cal.calendar_delete_event("dentist")
    assert "Free 1 hour slots" in await cal.calendar_find_free("1 hour")


def test_calendar_tools_appear_only_when_connected(settings, llm, embedder):
    from friday.container import Friday

    f = Friday.build(settings, EventBus(), llm=llm, embedder=embedder)
    assert "calendar_agenda" not in f.tools.names()                    # no token yet
    f2 = Friday.build(settings, EventBus(), llm=llm, embedder=embedder,
                      calendar_service_factory=lambda: FakeCalendarAPI())
    assert "calendar_add_event" in f2.tools.names()
    f2.calendar.disconnect()
    assert "calendar_add_event" not in f2.tools.names()
