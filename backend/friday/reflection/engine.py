"""Self-reflection engine.

Periodically (and on demand) Friday reviews what she knows: memory facts, recent conversations,
her previous insights, and any registered context providers (calendar and tasks plug in here in
Phase 4). Using thinking mode, she writes a few concrete observations: patterns, risks,
suggestions. They are stored as Insights, shown in the HUD, and fed back into her prompt.

Add a context source:
    engine.add_provider("calendar", my_async_fn)   # async () -> str (markdown-ish text)
"""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any

from friday.brain.gate import LLMGate
from friday.brain.llm_client import LLM
from friday.events import EventBus
from friday.memory.models import Insight
from friday.memory.store import MemoryStore

log = logging.getLogger(__name__)

ContextProvider = Callable[[], Awaitable[str]]

INSIGHT_KINDS = ["pattern", "suggestion", "risk", "insight"]
SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "insights": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": INSIGHT_KINDS},
                    "title": {"type": "string"},
                    "body": {"type": "string"},
                },
                "required": ["kind", "title", "body"],
            },
        }
    },
    "required": ["insights"],
}

REFLECT_PROMPT = """You are Friday, the user's personal assistant, reflecting privately on what
you know so you can help better. Study the material below and produce at most {max_items} NEW
insights. Good insights are specific and actionable: recurring patterns, risks (overload,
missed breaks, stalled projects), and concrete suggestions tied to the user's goals and
preferences. Do not repeat PREVIOUS INSIGHTS. Do not invent facts. If there is nothing
genuinely useful, return {{"insights": []}}.

Each insight: kind (pattern | suggestion | risk | insight), a short title (max 8 words), and a
body of 1-3 sentences addressed to the user ("You ...").
Answer with JSON only: {{"insights": [{{"kind": "...", "title": "...", "body": "..."}}]}}

{material}"""

BRIEFING_PROMPT = """You are Friday. Write the user's spoken daily briefing for {today}.
Use only the material below. 4-7 short sentences, natural speech, no lists or markdown:
greet them, summarise what matters today, flag one risk if any, and end with one concrete
suggestion. If there is little material, keep it short and friendly.

{material}"""


class ReflectionEngine:
    def __init__(self, llm: LLM, memory: MemoryStore, gate: LLMGate, bus: EventBus,
                 min_idle_s: float = 120) -> None:
        self.llm = llm
        self.memory = memory
        self.gate = gate
        self.bus = bus
        self.min_idle_s = min_idle_s
        self.providers: dict[str, ContextProvider] = {}
        self._last_turn_id: int | None = None

    def add_provider(self, name: str, fn: ContextProvider) -> None:
        self.providers[name] = fn

    async def gather_material(self) -> tuple[str, int | None]:
        facts = await self.memory.list_facts(limit=60)
        turns = await self.memory.recent_turns(limit=40, since=timedelta(days=2))
        previous = await self.memory.list_insights(include_dismissed=True, limit=15)

        sections = []
        sections.append("KNOWN FACTS ABOUT THE USER:\n" +
                        ("\n".join(f"- [{f.category}] {f.content}" for f in facts) or "(none)"))
        sections.append("RECENT CONVERSATIONS (last 2 days):\n" + (
            "\n".join(f"{t.created_at:%a %H:%M} {'User' if t.role == 'user' else 'Friday'}: "
                      f"{t.content[:300]}" for t in turns) or "(none)"))
        for name, fn in self.providers.items():
            try:
                sections.append(f"{name.upper()}:\n{await fn()}")
            except Exception as exc:  # a broken provider must not stop reflection
                log.warning("Reflection provider %s failed: %s", name, exc)
        sections.append("PREVIOUS INSIGHTS:\n" +
                        ("\n".join(f"- {i.title}: {i.body}" for i in previous) or "(none)"))
        last_turn = turns[-1].id if turns else None
        return "\n\n".join(sections), last_turn

    @staticmethod
    def parse(raw: str) -> list[dict[str, str]]:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            s, e = raw.find("{"), raw.rfind("}")
            try:
                data = json.loads(raw[s : e + 1]) if 0 <= s < e else {}
            except json.JSONDecodeError:
                return []
        out = []
        for it in (data.get("insights") or []) if isinstance(data, dict) else []:
            if isinstance(it, dict) and it.get("title") and it.get("body"):
                kind = it.get("kind") if it.get("kind") in INSIGHT_KINDS else "insight"
                out.append({"kind": kind, "title": str(it["title"])[:120],
                            "body": str(it["body"])[:1000]})
        return out

    async def reflect(self, *, force: bool = False, max_items: int = 3) -> list[Insight]:
        """Generate insights. Skips when nothing changed since the last run (unless forced)."""
        material, last_turn = await self.gather_material()
        if not force and not self.providers and last_turn == self._last_turn_id:
            log.info("Reflection skipped: nothing new")
            return []
        self.bus.publish("activity", source="reflection", status="running")
        # Thinking first, then a cheap JSON pass. Structured output constrains decoding from
        # the first token, which would suppress the model's reasoning if combined.
        analysis = await self.llm.chat(
            [{"role": "user", "content": REFLECT_PROMPT.format(max_items=max_items,
                                                               material=material)}],
            think=True,
        )
        items = self.parse(analysis.content)
        if not items and "insights" not in analysis.content:
            # Model answered in prose: one cheap constrained pass to get JSON.
            structured = await self.llm.chat(
                [{"role": "user", "content":
                  "Convert these insights to JSON exactly as described. Keep wording.\n\n"
                  + (analysis.content or analysis.thinking[-3000:])}],
                think=False, format=SCHEMA,
            )
            items = self.parse(structured.content)
        saved = []
        for item in items[:max_items]:
            ins = await self.memory.add_insight(item["title"], item["body"], kind=item["kind"])
            saved.append(ins)
            self.bus.publish("insight", id=ins.id, kind=ins.kind, title=ins.title, body=ins.body)
        self._last_turn_id = last_turn
        self.bus.publish("activity", source="reflection", status="done", count=len(saved))
        log.info("Reflection produced %d insight(s)", len(saved))
        return saved

    async def briefing(self) -> Insight:
        from datetime import datetime

        material, _ = await self.gather_material()
        today = datetime.now().astimezone().strftime("%A %d %B %Y")
        r = await self.llm.chat(
            [{"role": "user", "content": BRIEFING_PROMPT.format(today=today, material=material)}],
            think=False,
        )
        ins = await self.memory.add_insight(f"Briefing · {today}", r.content.strip(),
                                            kind="briefing")
        self.bus.publish("insight", id=ins.id, kind=ins.kind, title=ins.title, body=ins.body)
        return ins

    # ---------------------------------------------------- scheduled entry points (gated)
    async def scheduled_reflect(self) -> None:
        try:
            await self.gate.run_when_idle(self.min_idle_s, self.reflect)
        except Exception:
            log.exception("Scheduled reflection failed")

    async def scheduled_briefing(self) -> None:
        try:
            async with self.gate.lock:  # briefing is time-bound: wait for the GPU, don't skip
                await self.briefing()
        except Exception:
            log.exception("Scheduled briefing failed")


def start_scheduler(engine: ReflectionEngine, interval_minutes: int, briefing_time: str):
    """APScheduler (MIT) on the running asyncio loop. Returns the scheduler (call .shutdown())."""
    from apscheduler.schedulers.asyncio import AsyncIOScheduler

    sched = AsyncIOScheduler()
    sched.add_job(engine.scheduled_reflect, "interval", minutes=interval_minutes,
                  id="reflect", coalesce=True, max_instances=1)
    hh, mm = (int(x) for x in briefing_time.split(":"))
    sched.add_job(engine.scheduled_briefing, "cron", hour=hh, minute=mm, id="briefing",
                  coalesce=True, max_instances=1, misfire_grace_time=3600)
    sched.start()
    return sched
