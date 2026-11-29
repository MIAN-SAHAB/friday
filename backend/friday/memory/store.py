"""MemoryStore: one facade over SQLite + Chroma used by the agent, extractor, reflection and API.

All public methods are async; blocking SQLite/Chroma work runs in a worker thread.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import Engine
from sqlmodel import Session, SQLModel, col, create_engine, select

from friday.brain.llm_client import Embedder
from friday.memory.models import FACT_CATEGORIES, ChatSession, Fact, Insight, Turn, utcnow
from friday.memory.resolver import Resolver

log = logging.getLogger(__name__)

# Calibrated on nomic-embed-text (cosine distance):
#   rephrasings 0.006-0.036 | updates 0.09-0.13 | distinct-but-similar 0.06-0.21
# Below DUPLICATE_DISTANCE we merge blindly; up to CANDIDATE_DISTANCE the resolver decides.
DUPLICATE_DISTANCE = 0.03
CANDIDATE_DISTANCE = 0.20
# Facts further than this from the query are not worth putting in the prompt.
RELEVANCE_DISTANCE = 0.55

# nomic-embed-text is trained with task prefixes; using them noticeably improves retrieval.
DOC_PREFIX = "search_document: "
QUERY_PREFIX = "search_query: "


def as_utc(dt: datetime) -> datetime:
    """SQLite drops tzinfo; every stored timestamp is UTC."""
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


@dataclass
class ScoredFact:
    fact: Fact
    distance: float


class MemoryStore:
    def __init__(self, data_dir: Path, embedder: Embedder, sqlite_file: str = "friday.db",
                 chroma_dir: str = "chroma", resolver: Resolver | None = None) -> None:
        import chromadb
        from chromadb.config import Settings as ChromaSettings

        data_dir.mkdir(parents=True, exist_ok=True)
        self.engine: Engine = create_engine(
            f"sqlite:///{data_dir / sqlite_file}", connect_args={"check_same_thread": False}
        )
        SQLModel.metadata.create_all(self.engine)
        self._migrate()
        self._chroma = chromadb.PersistentClient(
            path=str(data_dir / chroma_dir),
            settings=ChromaSettings(anonymized_telemetry=False),  # stay fully offline
        )
        self._facts = self._chroma.get_or_create_collection(
            "facts", metadata={"hnsw:space": "cosine"}
        )
        self._episodes = self._chroma.get_or_create_collection(
            "episodes", metadata={"hnsw:space": "cosine"}
        )
        self.embedder = embedder
        self.resolver = resolver  # None -> only near-identical facts merge

    # ------------------------------------------------------------------ helpers
    # Additive column migrations: (table, column, SQL type). create_all() never alters tables.
    _COLUMNS = [("fact", "previous_content", "VARCHAR"), ("turn", "tools_used", "VARCHAR"),
                ("insight", "action", "VARCHAR")]

    def _migrate(self) -> None:
        from sqlalchemy import text

        with self.engine.begin() as conn:
            for table, column, sql_type in self._COLUMNS:
                cols = {r[1] for r in conn.execute(text(f"PRAGMA table_info({table})"))}
                if column not in cols:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {sql_type}"))
                    log.info("Migrated: added %s.%s", table, column)

    def _session(self) -> Session:
        return Session(self.engine, expire_on_commit=False)

    async def _embed_docs(self, texts: list[str]) -> list[list[float]]:
        return await self.embedder.embed([DOC_PREFIX + t for t in texts])

    async def _embed_query(self, text: str) -> list[float]:
        return (await self.embedder.embed([QUERY_PREFIX + text]))[0]

    @staticmethod
    def _query(coll: Any, emb: list[float], k: int, where: dict | None = None) -> list[tuple[str, float]]:
        n = coll.count()
        if n == 0:
            return []
        res = coll.query(query_embeddings=[emb], n_results=min(k, n), where=where)
        return list(zip(res["ids"][0], res["distances"][0], strict=True))

    # ------------------------------------------------------------------ facts
    async def add_fact(self, content: str, category: str = "other", confidence: float = 0.8,
                       source: str = "extracted", pinned: bool = False,
                       dedupe: bool = True) -> tuple[Fact, bool]:
        """Insert a fact, or refresh its near-duplicate. Returns (fact, created).

        dedupe=False always inserts (explicit user action such as "keep both")."""
        content = " ".join(content.split())
        if category not in FACT_CATEGORIES:
            category = "other"
        emb = (await self._embed_docs([content]))[0]
        nearest = await asyncio.to_thread(self._query, self._facts, emb, 3) if dedupe else []

        # Which existing fact (if any) does this one restate or replace?
        target_id: int | None = None
        for fid, dist in nearest:
            if dist < DUPLICATE_DISTANCE:
                target_id = int(fid)
                break
            if dist < CANDIDATE_DISTANCE and self.resolver is not None:
                old = await self.get_fact(int(fid))
                if old and await self.resolver(old.content, content) in ("same", "update"):
                    target_id = old.id
                    break

        def write() -> tuple[Fact, bool]:
            with self._session() as s:
                if target_id is not None:
                    fact = s.get(Fact, target_id)
                    if fact is not None:
                        if fact.content.strip(" .").lower() != content.strip(" .").lower():
                            fact.previous_content = fact.content
                        fact.content = content  # newer phrasing / value wins
                        fact.confidence = min(1.0, max(fact.confidence, confidence) + 0.05)
                        fact.updated_at = utcnow()
                        fact.pinned = fact.pinned or pinned
                        s.add(fact)
                        s.commit()
                        self._facts.upsert(ids=[str(fact.id)], embeddings=[emb],
                                           documents=[content], metadatas=[{"category": fact.category}])
                        return fact, False
                fact = Fact(content=content, category=category, confidence=confidence,
                            source=source, pinned=pinned)
                s.add(fact)
                s.commit()
                s.refresh(fact)
                self._facts.upsert(ids=[str(fact.id)], embeddings=[emb], documents=[content],
                                   metadatas=[{"category": category}])
                return fact, True

        return await asyncio.to_thread(write)

    async def update_fact(self, fact_id: int, **changes: Any) -> Fact | None:
        new_content = changes.get("content")
        emb = (await self._embed_docs([new_content]))[0] if new_content else None

        def write() -> Fact | None:
            with self._session() as s:
                fact = s.get(Fact, fact_id)
                if fact is None:
                    return None
                for k, v in changes.items():
                    if k in {"content", "category", "confidence", "pinned"} and v is not None:
                        setattr(fact, k, v)
                if changes.get("clear_previous"):
                    fact.previous_content = None
                fact.updated_at = utcnow()
                s.add(fact)
                s.commit()
                meta = [{"category": fact.category}]
                if emb is not None:
                    self._facts.upsert(ids=[str(fact.id)], embeddings=[emb],
                                       documents=[fact.content], metadatas=meta)
                elif "category" in changes:
                    self._facts.update(ids=[str(fact.id)], metadatas=meta)
                return fact

        return await asyncio.to_thread(write)

    async def delete_fact(self, fact_id: int) -> bool:
        def write() -> bool:
            with self._session() as s:
                fact = s.get(Fact, fact_id)
                if fact is None:
                    return False
                s.delete(fact)
                s.commit()
            self._facts.delete(ids=[str(fact_id)])
            return True

        return await asyncio.to_thread(write)

    async def get_fact(self, fact_id: int) -> Fact | None:
        def read() -> Fact | None:
            with self._session() as s:
                return s.get(Fact, fact_id)

        return await asyncio.to_thread(read)

    async def list_facts(self, category: str | None = None, limit: int = 500) -> list[Fact]:
        def read() -> list[Fact]:
            with self._session() as s:
                q = select(Fact).order_by(col(Fact.updated_at).desc()).limit(limit)
                if category:
                    q = q.where(Fact.category == category)
                return list(s.exec(q))

        return await asyncio.to_thread(read)

    async def search_facts(self, query: str, k: int = 6,
                           max_distance: float = RELEVANCE_DISTANCE) -> list[ScoredFact]:
        emb = await self._embed_query(query)

        def read() -> list[ScoredFact]:
            hits = [(i, d) for i, d in self._query(self._facts, emb, k) if d <= max_distance]
            if not hits:
                return []
            with self._session() as s:
                out = []
                for fid, dist in hits:
                    fact = s.get(Fact, int(fid))
                    if fact:
                        fact.use_count += 1
                        fact.last_used_at = utcnow()
                        s.add(fact)
                        out.append(ScoredFact(fact, dist))
                s.commit()
                return out

        return await asyncio.to_thread(read)

    async def pinned_facts(self) -> list[Fact]:
        def read() -> list[Fact]:
            with self._session() as s:
                return list(s.exec(select(Fact).where(Fact.pinned == True)))  # noqa: E712

        return await asyncio.to_thread(read)

    # ------------------------------------------------------------------ conversation
    async def add_turn(self, session_id: str, role: str, content: str,
                       tools_used: str | None = None) -> Turn:
        def write() -> Turn:
            with self._session() as s:
                t = Turn(session_id=session_id, role=role, content=content, tools_used=tools_used)
                s.add(t)
                s.commit()
                s.refresh(t)
                return t

        return await asyncio.to_thread(write)

    async def index_exchange(self, user_turn: Turn, assistant_text: str) -> None:
        """Make a user/assistant exchange searchable as an 'episode'."""
        doc = f"User: {user_turn.content}\nFriday: {assistant_text}"
        emb = (await self._embed_docs([doc]))[0]
        await asyncio.to_thread(
            self._episodes.upsert,
            ids=[f"turn-{user_turn.id}"], embeddings=[emb], documents=[doc],
            metadatas=[{"session_id": user_turn.session_id,
                        "ts": user_turn.created_at.isoformat()}],
        )

    async def search_episodes(self, query: str, k: int = 3,
                              max_distance: float = RELEVANCE_DISTANCE) -> list[tuple[str, str]]:
        """Returns [(timestamp_iso, exchange_text)] of relevant past conversations."""
        emb = await self._embed_query(query)

        def read() -> list[tuple[str, str]]:
            n = self._episodes.count()
            if n == 0:
                return []
            res = self._episodes.query(query_embeddings=[emb], n_results=min(k, n))
            return [
                (m.get("ts", ""), doc)
                for doc, m, d in zip(res["documents"][0], res["metadatas"][0],
                                     res["distances"][0], strict=True)
                if d <= max_distance
            ]

        return await asyncio.to_thread(read)

    async def recent_turns(self, session_id: str | None = None, limit: int = 20,
                           since: timedelta | None = None) -> list[Turn]:
        def read() -> list[Turn]:
            with self._session() as s:
                q = select(Turn).order_by(col(Turn.id).desc()).limit(limit)
                if session_id:
                    q = q.where(Turn.session_id == session_id)
                if since:
                    q = q.where(Turn.created_at >= utcnow() - since)
                return list(reversed(list(s.exec(q))))

        return await asyncio.to_thread(read)

    # ------------------------------------------------------------------ chats (sessions)
    async def ensure_chat(self, session_id: str, environment_id: int) -> None:
        def write() -> None:
            with self._session() as s:
                if s.get(ChatSession, session_id) is None:
                    s.add(ChatSession(id=session_id, environment_id=environment_id))
                    s.commit()

        await asyncio.to_thread(write)

    def _chat_envs(self, s: Session) -> dict[str, int]:
        return {c.id: c.environment_id for c in s.exec(select(ChatSession))}

    async def chat_environment(self, session_id: str, default: int | None = None) -> int | None:
        def read() -> int | None:
            with self._session() as s:
                c = s.get(ChatSession, session_id)
                return c.environment_id if c else default

        return await asyncio.to_thread(read)

    async def move_chats(self, from_env: int, to_env: int) -> None:
        def write() -> None:
            with self._session() as s:
                for c in s.exec(select(ChatSession).where(ChatSession.environment_id == from_env)):
                    c.environment_id = to_env
                    s.add(c)
                s.commit()

        await asyncio.to_thread(write)

    async def list_sessions(self, limit: int = 50, environment_id: int | None = None,
                            default_env: int | None = None) -> list[dict[str, Any]]:
        """Previous conversations, newest first: id, title (first user message), times, size.
        With environment_id: only that environment's chats (legacy chats -> default_env)."""
        from sqlalchemy import func

        def read() -> list[dict[str, Any]]:
            with self._session() as s:
                rows = s.exec(
                    select(Turn.session_id, func.min(Turn.created_at),
                           func.max(Turn.created_at), func.count(Turn.id))
                    .group_by(Turn.session_id)
                    .order_by(func.max(Turn.id).desc())
                ).all()
                envs = self._chat_envs(s)
                if environment_id is not None:
                    rows = [r for r in rows if envs.get(r[0], default_env) == environment_id]
                out = []
                for sid, started, last, n in rows[:limit]:
                    first = s.exec(select(Turn.content)
                                   .where(Turn.session_id == sid, Turn.role == "user")
                                   .order_by(col(Turn.id)).limit(1)).first()
                    title = " ".join((first or "").split())
                    out.append({"id": sid, "title": title[:80] or "(empty)",
                                "started_at": as_utc(started).isoformat(),
                                "last_at": as_utc(last).isoformat(),
                                "environment_id": envs.get(sid, default_env),
                                "turns": n})
                return out

        return await asyncio.to_thread(read)

    async def last_session(self, environment_id: int | None = None,
                           default_env: int | None = None) -> tuple[str, datetime] | None:
        """(session_id, time of its last turn) of the most recent conversation."""
        chats = await self.list_sessions(1, environment_id, default_env)
        if not chats:
            return None
        return chats[0]["id"], datetime.fromisoformat(chats[0]["last_at"])

    async def delete_session(self, session_id: str) -> int:
        """Delete a conversation's turns and its searchable episodes. Learned facts stay."""
        def write() -> int:
            with self._session() as s:
                turns = list(s.exec(select(Turn).where(Turn.session_id == session_id)))
                for t in turns:
                    s.delete(t)
                if (c := s.get(ChatSession, session_id)) is not None:
                    s.delete(c)
                s.commit()
                return len(turns)

        n = await asyncio.to_thread(write)
        with contextlib.suppress(Exception):
            await asyncio.to_thread(self._episodes.delete, where={"session_id": session_id})
        return n

    # ------------------------------------------------------------------ insights
    async def add_insight(self, title: str, body: str, kind: str = "insight",
                          source: str = "reflection", action: str | None = None) -> Insight:
        def write() -> Insight:
            with self._session() as s:
                i = Insight(title=title, body=body, kind=kind, source=source, action=action)
                s.add(i)
                s.commit()
                s.refresh(i)
                return i

        return await asyncio.to_thread(write)

    async def list_insights(self, include_dismissed: bool = False, limit: int = 50,
                            since: datetime | None = None) -> list[Insight]:
        def read() -> list[Insight]:
            with self._session() as s:
                q = select(Insight).order_by(col(Insight.id).desc()).limit(limit)
                if not include_dismissed:
                    q = q.where(Insight.dismissed == False)  # noqa: E712
                if since:
                    q = q.where(Insight.created_at >= since)
                return list(s.exec(q))

        return await asyncio.to_thread(read)

    async def dismiss_insight(self, insight_id: int) -> bool:
        def write() -> bool:
            with self._session() as s:
                i = s.get(Insight, insight_id)
                if i is None:
                    return False
                i.dismissed = True
                s.add(i)
                s.commit()
                return True

        return await asyncio.to_thread(write)
