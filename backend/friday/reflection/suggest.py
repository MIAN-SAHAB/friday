"""Friday's own suggestions: she looks at who the user is (account answers, memory), what's
on (calendar, tasks, reminders) and what they've been doing (recent chats), and proposes a few
concrete next steps, each with an action she can carry out ("Do it").

Runs by itself while the user is idle: often (~45 min), some (~2 h) or off, from the account's
"Should Friday suggest things on her own?" answer (config: reflection.suggestions otherwise),
with a daily cap so it never nags.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from friday.brain.gate import LLMGate
from friday.brain.llm_client import collect
from friday.events import EventBus
from friday.memory.models import Insight
from friday.memory.store import MemoryStore
from friday.reflection.engine import ReflectionEngine

log = logging.getLogger(__name__)

LEVELS = {"often": (45, 8), "some": (120, 3), "off": (0, 0)}  # minutes between runs, per day

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"suggestions": {"type": "array", "maxItems": 3, "items": {
        "type": "object",
        "properties": {"title": {"type": "string"}, "body": {"type": "string"},
                       "action": {"type": "string"}},
        "required": ["title", "body", "action"]}}},
    "required": ["suggestions"],
}

PROMPT = """You are Friday, a personal assistant who thinks ahead for the user. It is {now}.
{about}

Based on the material below, suggest up to {n} genuinely useful things the user could do NOW or
next, that you can help with. Each suggestion:
- title: max 7 words, starting with a verb, about THIS user's real situation
- body: 1-2 sentences, addressed to the user, saying why it helps now (use their goals, schedule,
  calendar, tasks and recent chats). Be specific; no generic advice like "stay hydrated".
- action: the exact request the user would send you to carry it out, written as an
  instruction to you, naming the concrete details from the material.
Do not repeat RECENT SUGGESTIONS. Do not invent facts. If nothing is genuinely useful, return
{{"suggestions": []}}.

{material}

RECENT SUGGESTIONS:
{recent}"""


class SuggestionEngine:
    def __init__(self, llm: Any, memory: MemoryStore, gate: LLMGate, bus: EventBus,
                 reflection: ReflectionEngine, level: str = "some") -> None:
        self.llm, self.memory, self.gate, self.bus = llm, memory, gate, bus
        self.reflection = reflection
        self.level = level if level in LEVELS else "some"
        self.about_user = ""

    @property
    def interval_minutes(self) -> int:
        return LEVELS[self.level][0]

    async def _recent(self) -> list[Insight]:
        since = datetime.now(UTC) - timedelta(days=1)
        return [i for i in await self.memory.list_insights(include_dismissed=True, limit=30, since=since)
                if i.kind == "suggestion"]

    async def suggest(self, n: int = 3, force: bool = False) -> list[Insight]:
        recent = await self._recent()
        if not force and len(recent) >= LEVELS[self.level][1]:
            return []  # daily cap reached
        material, _ = await self.reflection.gather_material()
        now = datetime.now().astimezone().strftime("%A %d %B %Y, %H:%M")
        prompt = PROMPT.format(now=now, about=self.about_user or "", n=n, material=material[:9000],
                               recent="\n".join(f"- {i.title}" for i in recent[:10]) or "(none)")
        self.bus.publish("activity", source="suggestions", status="running")
        res = await collect(self.llm.chat_stream([{"role": "user", "content": prompt}],
                                                 think=False, format=SCHEMA))
        try:
            items = json.loads(res.content).get("suggestions", [])
        except (ValueError, AttributeError):
            items = []
        seen = {i.title.lower() for i in recent}
        saved = []
        for it in items[:n]:
            title = str(it.get("title", "")).strip()[:120]
            body = str(it.get("body", "")).strip()[:600]
            action = str(it.get("action", "")).strip()[:400]
            if not title or not body or title.lower() in seen:
                continue
            ins = await self.memory.add_insight(title, body, kind="suggestion", source="suggestions",
                                                action=action or None)
            saved.append(ins)
            self.bus.publish("suggestion", id=ins.id, title=ins.title, body=ins.body,
                             action=ins.action or "")
        self.bus.publish("activity", source="suggestions", status="done", count=len(saved))
        log.info("Friday suggested %d thing(s)", len(saved))
        return saved

    async def scheduled(self) -> None:
        if self.level == "off":
            return
        try:
            await self.gate.run_when_idle(self.reflection.min_idle_s, self.suggest)
        except Exception:
            log.exception("Scheduled suggestions failed")

    async def current(self, limit: int = 4) -> list[Insight]:
        """Latest suggestions not dismissed (chat home screen)."""
        items = [i for i in await self.memory.list_insights(limit=40) if i.kind == "suggestion"]
        return items[:limit]
