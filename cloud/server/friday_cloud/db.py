"""Database: Postgres in production (Neon, via pg8000), SQLite for local development/tests."""

from __future__ import annotations

import os
import ssl
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime

from sqlalchemy import JSON, Column
from sqlmodel import Field, Session, SQLModel, create_engine


def now() -> datetime:
    return datetime.now(UTC)


def new_id() -> str:
    return uuid.uuid4().hex


class User(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    email: str = Field(index=True, unique=True)
    name: str = ""
    password_hash: str | None = None          # None for Google-only accounts
    google_sub: str | None = Field(default=None, index=True)
    email_verified: bool = False
    disabled: bool = False
    created_at: datetime = Field(default_factory=now)


class Token(SQLModel, table=True):
    """One-time email tokens (verify / reset). Only the SHA-256 of the token is stored."""
    hash: str = Field(primary_key=True)
    user_id: str = Field(index=True)
    kind: str                                   # verify | reset
    expires_at: datetime


class AuthSession(SQLModel, table=True):
    """Signed-in browsers (kind=web, cookie) and desktop apps (kind=device, bearer token)."""
    hash: str = Field(primary_key=True)
    user_id: str = Field(index=True)
    kind: str = "web"
    device_name: str = ""
    created_at: datetime = Field(default_factory=now)
    last_seen_at: datetime = Field(default_factory=now)
    expires_at: datetime


class Profile(SQLModel, table=True):
    user_id: str = Field(primary_key=True)
    answers: dict = Field(default_factory=dict, sa_column=Column(JSON))
    completed_at: datetime | None = None
    updated_at: datetime = Field(default_factory=now)


class Environment(SQLModel, table=True):
    id: str = Field(default_factory=new_id, primary_key=True)
    user_id: str = Field(index=True)
    name: str
    created_at: datetime = Field(default_factory=now)
    updated_at: datetime = Field(default_factory=now)


def _engine():
    url = os.environ.get("DATABASE_URL", "sqlite:///./friday_cloud.db")
    if url.startswith(("postgres://", "postgresql://")):
        # Neon gives postgresql://user:pass@host/db?sslmode=require. pg8000 takes TLS as a
        # context object, not the libpq query string.
        url = url.split("?", 1)[0].replace("postgres://", "postgresql://", 1)
        url = url.replace("postgresql://", "postgresql+pg8000://", 1)
        return create_engine(url, connect_args={"ssl_context": ssl.create_default_context()},
                             pool_pre_ping=True, pool_size=2, max_overflow=2)
    return create_engine(url, connect_args={"check_same_thread": False})


engine = _engine()


def init_db() -> None:
    SQLModel.metadata.create_all(engine)


def get_session() -> Iterator[Session]:
    with Session(engine, expire_on_commit=False) as s:
        yield s
