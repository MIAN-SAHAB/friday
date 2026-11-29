"""Calendar tools (group "calendar"). Registered only once Google Calendar is connected."""

from __future__ import annotations

from datetime import timedelta

from friday.integrations.google_calendar.analyzer import (
    WorkHours,
    analyze_day,
    describe_day,
    describe_event,
    describe_week,
    find_slots,
)
from friday.integrations.google_calendar.client import Event, GoogleCalendarClient
from friday.tools.registry import ToolRegistry, build_tool
from friday.tools.timeparse import fmt, now, parse_duration, parse_when

GROUP = "calendar"
LOOKAHEAD_DAYS = 21


class CalendarTools:
    def __init__(self, client: GoogleCalendarClient, wh: WorkHours) -> None:
        self.client = client
        self.wh = wh

    async def _day(self, day_text: str):
        if not day_text or day_text.lower() in ("today", "now"):
            d = now()
        else:
            d = parse_when(day_text)
            if d is None:
                return None, None
        start = d.replace(hour=0, minute=0, second=0, microsecond=0)
        return start, await self.client.list_events(start, start + timedelta(days=1))

    async def resolve(self, ref: str) -> list[Event]:
        """Find upcoming events by id or by words in the title."""
        start = now() - timedelta(hours=12)
        events = await self.client.list_events(start, start + timedelta(days=LOOKAHEAD_DAYS))
        if exact := [e for e in events if e.id == ref]:
            return exact
        words = [w for w in ref.lower().replace("'s", "").split()
                 if len(w) > 2 and w not in {"the", "meeting", "event", "my", "with", "call"}]
        if not words:
            words = ref.lower().split()
        scored = [(sum(w in e.title.lower() for w in words), e) for e in events]
        best = max((s for s, _ in scored), default=0)
        return [e for s, e in scored if s == best and s > 0]

    # ---------------------------------------------------------------- tools
    async def calendar_agenda(self, day: str = "today") -> str:
        """Show the user's calendar for a day, with conflicts, back-to-back meetings and the
        best focus block.

        day: e.g. "today", "tomorrow", "Friday", "Dec 10"
        """
        start, events = await self._day(day)
        if start is None:
            return f"Couldn't understand the day '{day}'."
        rep = analyze_day(events, start, self.wh, now())
        label = "Today" if start.date() == now().date() else start.strftime("%A")
        return describe_day(rep, label)

    async def calendar_week(self) -> str:
        """Overview of the next 7 days: meeting load per day and warnings."""
        start = now().replace(hour=0, minute=0, second=0, microsecond=0)
        events = await self.client.list_events(start, start + timedelta(days=7))
        return describe_week(events, start, 7, self.wh, now())

    async def calendar_find_free(self, duration: str = "1 hour", day: str = "") -> str:
        """Find free time slots during working hours.

        duration: how long, e.g. "30 minutes", "2 hours"
        day: optional specific day, e.g. "Thursday"; empty = next 7 days
        """
        length = parse_duration(duration)
        if day:
            start = parse_when(day)
            if start is None:
                return f"Couldn't understand the day '{day}'."
            start, days = start.replace(hour=0, minute=0), 1
        else:
            start, days = now(), 7
        events = await self.client.list_events(start, start + timedelta(days=days))
        slots = find_slots(events, start, days, length, self.wh, now())
        if not slots:
            return f"No free {duration} slot during working hours then."
        return f"Free {duration} slots: " + "; ".join(f"{fmt(s)}–{fmt(e, False)}" for s, e in slots)

    async def calendar_add_event(self, title: str, when: str, duration: str = "1 hour",
                                 location: str = "", description: str = "") -> str:
        """Add an event to the user's Google Calendar.

        title: event name, e.g. "Dentist"
        when: start time as the user said it, e.g. "Friday 3pm", "tomorrow at 10"
        duration: e.g. "30 minutes", "2 hours" (default 1 hour)
        location: optional place
        description: optional notes
        """
        start = parse_when(when)
        if start is None:
            return f"Couldn't understand '{when}'. Ask the user for the date and time."
        if start < now() - timedelta(minutes=5):
            return f"'{when}' resolves to {fmt(start)}, which is in the past. Ask the user."
        end = start + parse_duration(duration)
        clashes = [e for e in await self.client.list_events(start, end) if e.busy]
        ev = await self.client.create_event(title, start, end, description, location)
        msg = f"Added '{ev.title}' on {fmt(ev.start)}–{fmt(ev.end, False)}."
        if clashes:
            msg += " Heads-up: it overlaps " + ", ".join(f"'{c.title}'" for c in clashes) + "."
        return msg

    async def calendar_move_event(self, event: str, new_time: str, new_duration: str = "") -> str:
        """Move (reschedule) an existing event.

        event: the event's title words, e.g. "dentist"
        new_time: new start, e.g. "Friday 4pm"
        new_duration: optional new length
        """
        matches = await self.resolve(event)
        if len(matches) != 1:
            return self._ambiguous(event, matches)
        start = parse_when(new_time)
        if start is None:
            return f"Couldn't understand '{new_time}'."
        ev = await self.client.move_event(
            matches[0], start, parse_duration(new_duration) if new_duration else None)
        return f"Moved '{ev.title}' to {fmt(ev.start)}–{fmt(ev.end, False)}."

    async def calendar_delete_event(self, event: str) -> str:
        """Delete an event from the user's calendar.

        event: the event's title words, e.g. "team sync"
        """
        matches = await self.resolve(event)
        if len(matches) != 1:
            return self._ambiguous(event, matches)
        await self.client.delete_event(matches[0].id)
        return f"Deleted '{matches[0].title}' ({fmt(matches[0].start)})."

    @staticmethod
    def _ambiguous(ref: str, matches: list[Event]) -> str:
        if not matches:
            return f"No upcoming event matches '{ref}'."
        return "Several events match; ask which one: " + "; ".join(
            f"{e.title} ({fmt(e.start)})" for e in matches[:5])

    async def confirm_summary(self, verb: str, args: dict) -> str:
        matches = await self.resolve(str(args.get("event", "")))
        if len(matches) != 1:
            return f"{verb} calendar event matching “{args.get('event')}” (will ask which one)"
        e = matches[0]
        new = str(args.get("new_time") or "").strip()
        extra = f" → {fmt(t)}" if new and (t := parse_when(new)) else ""
        return f"{verb}: {describe_event(e)} on {e.start:%a %d %b}{extra}"

    # ---------------------------------------------------------------- for reflection/briefing
    async def overview(self) -> str:
        start = now().replace(hour=0, minute=0, second=0, microsecond=0)
        events = await self.client.list_events(start, start + timedelta(days=7))
        today = analyze_day(events, start, self.wh, now())
        return describe_day(today, "Today") + "\n\nNext 7 days:\n" + describe_week(
            events, start, 7, self.wh, now())


def register_calendar_tools(registry: ToolRegistry, cal: CalendarTools) -> None:
    t = lambda fn, **kw: build_tool(fn, group=GROUP, **kw)  # noqa: E731
    registry.add(
        t(cal.calendar_agenda), t(cal.calendar_week), t(cal.calendar_find_free),
        t(cal.calendar_add_event),
        t(cal.calendar_move_event, sensitive=True,
          summary=lambda a: cal.confirm_summary("Move", a)),
        t(cal.calendar_delete_event, sensitive=True,
          summary=lambda a: cal.confirm_summary("Delete", a)),
    )
