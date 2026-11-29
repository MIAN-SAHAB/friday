"""Automatic fact extraction: after a few turns, ask the LLM what it learned about the user."""

from __future__ import annotations

import json
import logging
from typing import Any

from friday.brain.llm_client import LLM
from friday.memory.models import FACT_CATEGORIES, Fact, Turn
from friday.memory.store import MemoryStore

log = logging.getLogger(__name__)

MIN_CONFIDENCE = 0.6

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "facts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "content": {"type": "string"},
                    "category": {"type": "string", "enum": list(FACT_CATEGORIES)},
                    "confidence": {"type": "number"},
                },
                "required": ["content", "category", "confidence"],
            },
        }
    },
    "required": ["facts"],
}

PROMPT = """You maintain the long-term memory of a personal assistant named Friday.
Read the conversation and extract NEW, durable facts about the USER that will still matter in
future conversations: identity, preferences, habits, routines, goals, ongoing projects, people
in their life, and feedback about how Friday should behave.

Rules:
- One fact per item, written in third person about "the user" (e.g. "The user prefers tea over coffee.").
- Only facts the user stated or clearly implied. No guesses about mood, no small talk, no
  facts about Friday herself, no one-off requests ("asked for the time").
- If a fact updates something already known, write the new version.
- Skip anything already in KNOWN FACTS unchanged.
- confidence: 0.9+ explicit statement, 0.7 strong implication, below 0.6 don't include.
- Return {{"facts": []}} if nothing qualifies.

KNOWN FACTS:
{known}

CONVERSATION:
{conversation}"""


def _format_turns(turns: list[Turn]) -> str:
    return "\n".join(f"{'User' if t.role == 'user' else 'Friday'}: {t.content}" for t in turns)


def parse_facts(raw: str) -> list[dict[str, Any]]:
    """Lenient parse of the model's JSON; drops malformed / low-confidence items."""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        start, end = raw.find("{"), raw.rfind("}")
        if start < 0 or end <= start:
            return []
        try:
            data = json.loads(raw[start : end + 1])
        except json.JSONDecodeError:
            return []
    items = data.get("facts", []) if isinstance(data, dict) else []
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        content = str(it.get("content", "")).strip()
        try:
            conf = float(it.get("confidence", 0))
        except (TypeError, ValueError):
            continue
        if len(content) < 8 or conf < MIN_CONFIDENCE:
            continue
        cat = it.get("category") if it.get("category") in FACT_CATEGORIES else "other"
        out.append({"content": content, "category": cat, "confidence": min(conf, 1.0)})
    return out


EXPLICIT_PROMPT = """The user explicitly asked their assistant to remember something.
Write exactly what should be remembered as ONE fact in third person about "the user"
(e.g. "The user's locker code is 4417."). Keep every specific detail. Do not judge whether it
is important: the user asked. If there is truly nothing to remember, return an empty list.

User message: {text}"""


class FactExtractor:
    def __init__(self, llm: LLM, memory: MemoryStore) -> None:
        self.llm = llm
        self.memory = memory

    async def extract(self, turns: list[Turn]) -> list[Fact]:
        if not any(t.role == "user" for t in turns):
            return []
        convo = _format_turns(turns)
        related = await self.memory.search_facts(convo[-2000:], k=12, max_distance=0.7)
        known = "\n".join(f"- {sf.fact.content}" for sf in related) or "(none)"
        result = await self.llm.chat(
            [{"role": "user", "content": PROMPT.format(known=known, conversation=convo)}],
            think=False,
            format=SCHEMA,
        )
        return await self._save(parse_facts(result.content), source="extracted")

    async def extract_explicit(self, user_text: str) -> list[Fact]:
        """For "remember that ..." requests the model didn't act on: no importance filter."""
        result = await self.llm.chat(
            [{"role": "user", "content": EXPLICIT_PROMPT.format(text=user_text)}],
            think=False, format=SCHEMA,
        )
        items = [{**it, "confidence": max(it["confidence"], 0.95)}
                 for it in parse_facts(result.content)][:3]
        return await self._save(items, source="user")

    async def _save(self, items: list[dict[str, Any]], source: str) -> list[Fact]:
        saved: list[Fact] = []
        for item in items:
            fact, created = await self.memory.add_fact(**item, source=source)
            saved.append(fact)
            log.info("memory %s: %s", "+" if created else "~", fact.content)
        return saved
