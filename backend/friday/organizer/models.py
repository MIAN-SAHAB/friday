from __future__ import annotations

from datetime import datetime

from sqlmodel import Field, SQLModel

from friday.memory.models import utcnow


class Reminder(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    text: str
    due_at: datetime = Field(index=True)        # stored as UTC
    kind: str = "reminder"                      # reminder | timer
    repeat: str | None = None                   # None | daily | weekdays | weekly
    status: str = Field(default="pending", index=True)  # pending | fired | cancelled
    created_at: datetime = Field(default_factory=utcnow)
    fired_at: datetime | None = None


class Task(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    title: str
    notes: str = ""
    due_at: datetime | None = None              # UTC
    priority: str = "normal"                    # low | normal | high
    done: bool = Field(default=False, index=True)
    created_at: datetime = Field(default_factory=utcnow)
    completed_at: datetime | None = None


class Note(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    title: str
    body: str
    created_at: datetime = Field(default_factory=utcnow, index=True)
    updated_at: datetime = Field(default_factory=utcnow)
