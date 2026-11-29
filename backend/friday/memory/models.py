"""SQLite tables. SQLite is the source of truth; Chroma only indexes rows by id."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from sqlmodel import Field, SQLModel

FactCategory = Literal["personal", "preference", "habit", "project", "feedback", "relationship", "other"]
FACT_CATEGORIES: tuple[str, ...] = FactCategory.__args__  # type: ignore[attr-defined]


def utcnow() -> datetime:
    return datetime.now(UTC)


class Fact(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    content: str
    category: str = "other"
    confidence: float = 0.8
    source: str = "extracted"  # extracted | user | tool | reflection
    pinned: bool = False       # always included in the prompt
    # Text this fact had before its last automatic update, so a wrong merge is never a loss.
    previous_content: str | None = None
    use_count: int = 0
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    last_used_at: datetime | None = None


class Turn(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    session_id: str = Field(index=True)
    role: str  # user | assistant
    content: str
    # JSON list of {"name", "arguments"} the assistant called this turn. Replayed into history
    # so the model keeps seeing that actions happen *through tools* (see Agent._fit_history).
    tools_used: str | None = None
    created_at: datetime = Field(default_factory=utcnow, index=True)


class ChatSession(SQLModel, table=True):
    """Which environment a chat belongs to. Chats from before environments have no row and
    belong to the default environment."""
    id: str = Field(primary_key=True)  # = Turn.session_id
    environment_id: int = Field(index=True)
    created_at: datetime = Field(default_factory=utcnow)


class Insight(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    kind: str = "insight"  # insight | pattern | suggestion | briefing
    title: str
    body: str
    source: str = "reflection"
    action: str | None = None  # suggestions: what to ask Friday to do it ("Do it" button)
    dismissed: bool = False
    created_at: datetime = Field(default_factory=utcnow, index=True)
