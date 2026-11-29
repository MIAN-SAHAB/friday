"""Schedule analysis: pure functions over Event lists (no network), easy to test and tweak.

What Friday looks for:
- conflicts: overlapping busy events
- back-to-back chains: consecutive meetings with less than `min_break` between them
- long stretches: chains of >= 2.5 h without a real break
- overload: meeting hours vs. the working day
- focus blocks: free stretches >= `focus_minutes` inside working hours
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from friday.integrations.google_calendar.client import Event
from friday.tools.timeparse import fmt

LONG_STRETCH = timedelta(hours=2, minutes=30)


@dataclass
class WorkHours:
    start_hour: int = 9
    end_hour: int = 18
    min_break: timedelta = timedelta(minutes=10)
    focus: timedelta = timedelta(minutes=90)
    overload_ratio: float = 0.7  # > 70% of the working day in meetings


@dataclass
class DayReport:
    day: datetime
    events: list[Event]
    meeting_minutes: float = 0
    conflicts: list[tuple[Event, Event]] = field(default_factory=list)
    chains: list[list[Event]] = field(default_factory=list)          # back-to-back (len >= 2)
    long_stretches: list[list[Event]] = field(default_factory=list)  # chains >= 2.5 h
    free_slots: list[tuple[datetime, datetime]] = field(default_factory=list)
    focus_slots: list[tuple[datetime, datetime]] = field(default_factory=list)
    overloaded: bool = False

    def warnings(self) -> list[str]:
        out = []
        for a, b in self.conflicts:
            out.append(f"Conflict: '{a.title}' and '{b.title}' overlap at {fmt(b.start, False)}.")
        for chain in self.long_stretches:
            hrs = (chain[-1].end - chain[0].start).total_seconds() / 3600
            out.append(f"{hrs:.1f} h without a break from {fmt(chain[0].start, False)} to "
                       f"{fmt(chain[-1].end, False)} ({len(chain)} meetings back-to-back).")
        for chain in self.chains:
            if chain not in self.long_stretches:
                out.append(f"Back-to-back: {' → '.join(e.title for e in chain)} "
                           f"({fmt(chain[0].start, False)}–{fmt(chain[-1].end, False)}).")
        if self.overloaded:
            out.append(f"Heavy day: {self.meeting_minutes / 60:.1f} h of meetings.")
        if self.events and not self.focus_slots and any(e.busy for e in self.events):
            out.append("No free block long enough for focused work.")
        return out


def _merge(intervals: list[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    merged: list[tuple[datetime, datetime]] = []
    for s, e in sorted(intervals):
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return merged


def free_between(busy: list[Event], start: datetime, end: datetime,
                 min_len: timedelta) -> list[tuple[datetime, datetime]]:
    intervals = [(max(e.start, start), min(e.end, end)) for e in busy
                 if e.busy and e.end > start and e.start < end]
    slots, cursor = [], start
    for s, e in _merge(intervals):
        if s - cursor >= min_len:
            slots.append((cursor, s))
        cursor = max(cursor, e)
    if end - cursor >= min_len:
        slots.append((cursor, end))
    return slots


def analyze_day(events: list[Event], day: datetime, wh: WorkHours | None = None,
                now: datetime | None = None) -> DayReport:
    wh = wh or WorkHours()
    day0 = day.replace(hour=0, minute=0, second=0, microsecond=0)
    work_start = day0.replace(hour=wh.start_hour)
    work_end = day0.replace(hour=wh.end_hour)
    if now and day0.date() == now.date():
        work_start = max(work_start, now.replace(second=0, microsecond=0))
    todays = [e for e in events if e.start < day0 + timedelta(days=1) and e.end > day0]
    busy = sorted((e for e in todays if e.busy), key=lambda e: (e.start, e.end))
    rep = DayReport(day=day0, events=sorted(todays, key=lambda e: (not e.all_day, e.start)))

    rep.meeting_minutes = sum((e2 - s2).total_seconds() / 60
                              for s2, e2 in _merge([(e.start, e.end) for e in busy]))
    for i, a in enumerate(busy):
        for b in busy[i + 1:]:
            if b.start >= a.end:
                break
            rep.conflicts.append((a, b))

    chain: list[Event] = []
    for e in busy:
        if chain and e.start - max(x.end for x in chain) < wh.min_break and e.start >= chain[-1].start:
            chain.append(e)
        else:
            if len(chain) >= 2:
                rep.chains.append(chain)
            chain = [e]
    if len(chain) >= 2:
        rep.chains.append(chain)
    rep.long_stretches = [c for c in rep.chains if c[-1].end - c[0].start >= LONG_STRETCH]

    if work_end > work_start and day0.weekday() < 5:  # weekends: no work-hours advice
        rep.free_slots = free_between(busy, work_start, work_end, timedelta(minutes=30))
        rep.focus_slots = [(s, e) for s, e in rep.free_slots if e - s >= wh.focus]
    work_minutes = (wh.end_hour - wh.start_hour) * 60
    rep.overloaded = rep.meeting_minutes >= wh.overload_ratio * work_minutes
    return rep


def find_slots(events: list[Event], start: datetime, days: int, duration: timedelta,
               wh: WorkHours | None = None, now: datetime | None = None,
               limit: int = 6) -> list[tuple[datetime, datetime]]:
    """Earliest free slots of at least `duration` inside working hours, across `days`."""
    wh = wh or WorkHours()
    out = []
    for d in range(days):
        day = (start + timedelta(days=d)).replace(hour=0, minute=0, second=0, microsecond=0)
        ws, we = day.replace(hour=wh.start_hour), day.replace(hour=wh.end_hour)
        if now:
            ws = max(ws, now)
        if day.weekday() >= 5 or we <= ws:  # skip weekends and past hours
            continue
        out += [(s, s + duration) for s, _ in free_between(events, ws, we, duration)]
        if len(out) >= limit:
            break
    return out[:limit]


def describe_event(e: Event) -> str:
    if e.all_day:
        return f"{e.title} (all day)"
    s = f"{fmt(e.start, False)}–{fmt(e.end, False)} {e.title}"
    if e.location:
        s += f" @ {e.location[:60]}"
    if e.declined:
        s += " (declined)"
    return s


def describe_day(rep: DayReport, label: str) -> str:
    if not rep.events:
        return f"{label}: nothing scheduled."
    lines = [f"{label} ({rep.day:%a} {rep.day.day} {rep.day:%b}), "
             f"{rep.meeting_minutes / 60:.1f} h busy:"]
    lines += [f"- {describe_event(e)}" for e in rep.events]
    if warns := rep.warnings():
        lines.append("Notes: " + " ".join(warns))
    if rep.focus_slots:
        s, e = max(rep.focus_slots, key=lambda x: x[1] - x[0])
        lines.append(f"Best focus block: {fmt(s, False)}–{fmt(e, False)}.")
    return "\n".join(lines)


def describe_week(events: list[Event], start: datetime, days: int = 7,
                  wh: WorkHours | None = None, now: datetime | None = None) -> str:
    reports = [analyze_day(events, start + timedelta(days=d), wh, now) for d in range(days)]
    lines = []
    for r in reports:
        if not r.events:
            continue
        flag = " ⚠ " + " ".join(r.warnings()) if r.warnings() else ""
        lines.append(f"{r.day:%a} {r.day.day} {r.day:%b}: {len([e for e in r.events if e.busy])} "
                     f"meetings, {r.meeting_minutes / 60:.1f} h{flag}")
    if not lines:
        return "Nothing scheduled in the next week."
    busiest = max(reports, key=lambda r: r.meeting_minutes)
    if busiest.meeting_minutes:
        lines.append(f"Busiest: {busiest.day:%A} ({busiest.meeting_minutes / 60:.1f} h).")
    return "\n".join(lines)
