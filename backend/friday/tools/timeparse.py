"""Natural-language times for tools: the LLM passes "Friday 3pm" or "in 20 minutes" verbatim
and code resolves it. A 4B model doing date arithmetic itself gets "next Friday" wrong often
enough to matter for a calendar. Results are echoed back in tool output so the model (and the
user) see the exact resolved date.

Time-of-day is parsed here with explicit rules; dateparser (BSD) only resolves the date part.
Plain dateparser read "at 6" as June and "tonight at 8" as the current time.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, tzinfo

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]

_DURATION = re.compile(
    r"(?P<num>\d+(?:\.\d+)?)\s*(?P<unit>h|hr|hrs|hours?|m|min|mins|minutes?|s|secs?|seconds?|"
    r"d|days?)\b", re.I)
# Order matters: multi-word phrases before their parts ("half an" before "an").
_WORDS = [("half an", "0.5"), ("half a", "0.5"), ("an", "1"), ("a", "1"), ("one", "1"),
          ("two", "2"), ("three", "3"), ("four", "4"), ("five", "5"), ("ten", "10"),
          ("fifteen", "15"), ("twenty", "20"), ("thirty", "30"), ("forty-five", "45")]

_RELATIVE = re.compile(r"\bin\s+(?P<amount>[\w.\- ]+?)\s*(?P<unit>min(ute)?s?|hours?|hrs?|"
                       r"days?|weeks?|secs?|seconds?)\b", re.I)
_AMPM = re.compile(r"\b(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*(?P<ap>am|pm|a\.m\.|p\.m\.)", re.I)
_HHMM = re.compile(r"\b(?P<h>[01]?\d|2[0-3]):(?P<m>[0-5]\d)\b")
_AT_H = re.compile(r"\bat\s+(?P<h>\d{1,2})\b(?!\s*(st|nd|rd|th|/|-|\d))", re.I)
_PART_OF_DAY = {"morning": 9, "noon": 12, "midday": 12, "afternoon": 15, "evening": 19,
                "tonight": 20, "night": 21, "midnight": 0}
_PM_CONTEXT = re.compile(r"\b(tonight|evening|afternoon|night)\b", re.I)


def local_tz() -> tzinfo:
    return datetime.now().astimezone().tzinfo  # type: ignore[return-value]


def now() -> datetime:
    return datetime.now().astimezone()


def _words_to_numbers(t: str) -> str:
    for w, n in _WORDS:
        t = re.sub(rf"\b{w}\b", n, t)
    return t


def _extract_time(t: str) -> tuple[tuple[int, int] | None, str]:
    """Find a time of day; return ((hour, minute) | None, text with the time removed)."""
    pm_context = bool(_PM_CONTEXT.search(t))
    if m := _AMPM.search(t):
        h, mi = int(m["h"]) % 12, int(m["m"] or 0)
        if m["ap"].lower().startswith("p"):
            h += 12
        return (h, mi), t[: m.start()] + t[m.end():]
    if m := _HHMM.search(t):
        return (int(m["h"]), int(m["m"])), t[: m.start()] + t[m.end():]
    if m := _AT_H.search(t):
        h = int(m["h"])
        if h <= 12 and (pm_context or 1 <= h <= 7):  # "at 6" means 18:00, "at 9" means 09:00
            h = (h % 12) + 12
        return (h % 24, 0), t[: m.start()] + t[m.end():]
    for word, hour in _PART_OF_DAY.items():
        if re.search(rf"\b{word}\b", t):
            return (hour, 0), re.sub(rf"\b{word}\b", " ", t)
    return None, t


def parse_when(text: str, base: datetime | None = None,
               prefer_future: bool = True) -> datetime | None:
    """'tomorrow 9am', 'Friday at 3pm', 'in 20 minutes', 'tonight at 8', 'next week Tuesday',
    '2026-12-04 15:00' -> timezone-aware datetime (or None if it can't be understood)."""
    import dateparser

    base = base or now()
    t = " ".join(text.lower().replace(",", " ").split())

    if m := _RELATIVE.search(_words_to_numbers(t)):  # "in 20 minutes", "in 2 days"
        amount = re.sub(r"[^\d.]", "", m["amount"]) or "1"
        return base + parse_duration(f"{amount} {m['unit']}")

    tod, rest = _extract_time(t)
    rest = re.sub(r"\b(at|on|this coming|coming|by|around)\b", " ", rest)
    is_tonight = "tonight" in t
    rest = " ".join(re.sub(r"\b(tonight|o'?clock)\b", " ", rest).split())

    date: datetime | None
    if not rest or rest in ("today", "this"):
        date = base
    elif m := re.search(r"\bnext week\b(?:\s+(\w+))?", rest):
        monday = (base + timedelta(days=7 - base.weekday())).replace(hour=0, minute=0)
        day = m.group(1)
        date = monday + timedelta(days=WEEKDAYS.index(day)) if day in WEEKDAYS else monday
    elif rest in WEEKDAYS or rest.removeprefix("this ").removeprefix("next ") in WEEKDAYS:
        wd = WEEKDAYS.index(rest.split()[-1])
        ahead = (wd - base.weekday()) % 7
        if ahead == 0 and (tod is None or (tod[0], tod[1]) <= (base.hour, base.minute)):
            ahead = 7
        date = base + timedelta(days=ahead)
    else:
        parsed = dateparser.parse(rest, settings={
            "PREFER_DATES_FROM": "future" if prefer_future else "current_period",
            "RELATIVE_BASE": base.replace(tzinfo=None),
            "PREFER_DAY_OF_MONTH": "first",
        })
        if parsed is None:
            return None
        date = parsed.replace(tzinfo=base.tzinfo)

    hour, minute = tod if tod else ((20, 0) if is_tonight else (9, 0))
    result = date.replace(hour=hour, minute=minute, second=0, microsecond=0, tzinfo=base.tzinfo)
    if prefer_future and (not rest or rest == "today") and result <= base:
        result += timedelta(days=1)  # "at 3pm" when it's already 4pm -> tomorrow
    return result


def parse_duration(text: str | int | float | None, default_minutes: int = 60) -> timedelta:
    """'90', '1.5 hours', 'an hour', 'half an hour', '2h 30m' -> timedelta."""
    if text is None or text == "":
        return timedelta(minutes=default_minutes)
    if isinstance(text, int | float):
        return timedelta(minutes=float(text))
    t = _words_to_numbers(text.lower().strip())
    if re.fullmatch(r"\d+(\.\d+)?", t):
        return timedelta(minutes=float(t))
    total = timedelta()
    for m in _DURATION.finditer(t):
        n, u = float(m["num"]), m["unit"][0].lower()
        total += {"h": timedelta(hours=n), "m": timedelta(minutes=n), "s": timedelta(seconds=n),
                  "d": timedelta(days=n)}[u]
    if not total and (w := re.search(r"(\d+(?:\.\d+)?)\s*weeks?", t)):
        total = timedelta(weeks=float(w.group(1)))
    return total or timedelta(minutes=default_minutes)


def fmt(dt: datetime, with_date: bool = True) -> str:
    """Speakable: 'Fri 4 Dec, 15:00'."""
    if not with_date:
        return dt.strftime("%H:%M")
    return f"{dt:%a} {dt.day} {dt:%b}, {dt:%H:%M}"


def day_bounds(day: datetime) -> tuple[datetime, datetime]:
    start = day.replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=1)
