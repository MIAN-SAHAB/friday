"""Async wrapper over the Google Calendar v3 API (google-api-python-client, Apache 2.0)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any


@dataclass
class Event:
    id: str
    title: str
    start: datetime
    end: datetime
    all_day: bool = False
    location: str = ""
    description: str = ""
    attendees: int = 0
    declined: bool = False       # the user declined this invitation
    transparent: bool = False    # "show as free"
    link: str = ""
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def busy(self) -> bool:
        return not (self.all_day or self.declined or self.transparent)

    @property
    def minutes(self) -> float:
        return (self.end - self.start).total_seconds() / 60


def _parse_time(t: dict[str, str], tz) -> tuple[datetime, bool]:
    if "dateTime" in t:
        return datetime.fromisoformat(t["dateTime"].replace("Z", "+00:00")).astimezone(tz), False
    d = date.fromisoformat(t["date"])
    return datetime(d.year, d.month, d.day, tzinfo=tz), True


def to_event(item: dict[str, Any], tz) -> Event:
    start, all_day = _parse_time(item["start"], tz)
    end, _ = _parse_time(item["end"], tz)
    me = next((a for a in item.get("attendees", []) if a.get("self")), {})
    return Event(
        id=item["id"], title=item.get("summary", "(no title)"), start=start, end=end,
        all_day=all_day, location=item.get("location", ""),
        description=(item.get("description") or "")[:500],
        attendees=len(item.get("attendees", [])),
        declined=me.get("responseStatus") == "declined",
        transparent=item.get("transparency") == "transparent",
        link=item.get("htmlLink", ""), raw=item,
    )


class GoogleCalendarClient:
    """`service_factory()` returns a googleapiclient Resource (or a fake in tests)."""

    def __init__(self, service_factory, calendar_id: str = "primary", tz_name: str | None = None):
        self._factory = service_factory
        self._service = None
        self.calendar_id = calendar_id
        self.tz_name = tz_name
        self._lock = asyncio.Lock()

    @property
    def tz(self):
        return datetime.now().astimezone().tzinfo

    def _svc(self):
        if self._service is None:
            self._service = self._factory()
        return self._service

    async def _call(self, fn):
        # googleapiclient/httplib2 objects aren't thread-safe: one call at a time.
        async with self._lock:
            return await asyncio.to_thread(fn)

    async def list_events(self, start: datetime, end: datetime, query: str | None = None,
                          limit: int = 100) -> list[Event]:
        def run() -> list[dict]:
            items, token = [], None
            while True:
                req = self._svc().events().list(
                    calendarId=self.calendar_id, timeMin=start.isoformat(), timeMax=end.isoformat(),
                    singleEvents=True, orderBy="startTime", maxResults=min(limit, 250),
                    pageToken=token, q=query)
                resp = req.execute()
                items += resp.get("items", [])
                token = resp.get("nextPageToken")
                if not token or len(items) >= limit:
                    return items[:limit]

        return [to_event(i, self.tz) for i in await self._call(run) if i.get("status") != "cancelled"]

    def _time_body(self, dt: datetime) -> dict[str, str]:
        body = {"dateTime": dt.isoformat()}
        if self.tz_name:
            body["timeZone"] = self.tz_name
        return body

    async def create_event(self, title: str, start: datetime, end: datetime,
                           description: str = "", location: str = "") -> Event:
        body: dict[str, Any] = {"summary": title, "start": self._time_body(start),
                                "end": self._time_body(end)}
        if description:
            body["description"] = description
        if location:
            body["location"] = location

        def run() -> dict:
            return self._svc().events().insert(calendarId=self.calendar_id, body=body).execute()

        return to_event(await self._call(run), self.tz)

    async def move_event(self, event: Event, new_start: datetime,
                         new_duration: timedelta | None = None) -> Event:
        duration = new_duration or (event.end - event.start)
        body = {"start": self._time_body(new_start), "end": self._time_body(new_start + duration)}

        def run() -> dict:
            return self._svc().events().patch(calendarId=self.calendar_id, eventId=event.id,
                                              body=body).execute()

        return to_event(await self._call(run), self.tz)

    async def rename_event(self, event: Event, title: str) -> Event:
        def run() -> dict:
            return self._svc().events().patch(calendarId=self.calendar_id, eventId=event.id,
                                              body={"summary": title}).execute()

        return to_event(await self._call(run), self.tz)

    async def delete_event(self, event_id: str) -> None:
        def run() -> None:
            self._svc().events().delete(calendarId=self.calendar_id, eventId=event_id).execute()

        await self._call(run)


def google_service_factory(auth):
    """Real API client from the stored OAuth token."""
    def make():
        from googleapiclient.discovery import build

        creds = auth.credentials()
        if creds is None:
            from friday.integrations.google_calendar.auth import CalendarAuthError
            raise CalendarAuthError("Google Calendar isn't connected yet.")
        return build("calendar", "v3", credentials=creds, cache_discovery=False)
    return make
