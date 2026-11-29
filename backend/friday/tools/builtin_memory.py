"""Core tools available from Phase 2: time, and explicit memory control."""

from __future__ import annotations

from datetime import datetime

from friday.memory.store import MemoryStore
from friday.tools.registry import ToolRegistry, build_tool


def get_current_datetime() -> str:
    """Get the current local date, time and weekday."""
    now = datetime.now().astimezone()
    return now.strftime("%A, %d %B %Y, %H:%M")


def register_memory_tools(registry: ToolRegistry, memory: MemoryStore) -> None:
    async def remember(fact: str, category: str = "other") -> str:
        """Save a durable fact about the user to long-term memory. Use when the user asks you
        to remember something, or states an important preference or detail.

        fact: the fact in third person, e.g. "The user's sister is named Aisha."
        category: one of personal, preference, habit, project, feedback, relationship, other
        """
        f, created = await memory.add_fact(fact, category=category, confidence=0.95,
                                           source="user")
        return f"{'Saved' if created else 'Updated'} memory #{f.id}: {f.content}"

    async def recall(query: str) -> str:
        """Search long-term memory for facts about the user and past conversations.

        query: what to look for, e.g. "user's work schedule"
        """
        facts = await memory.search_facts(query, k=8, max_distance=0.7)
        episodes = await memory.search_episodes(query, k=3, max_distance=0.65)
        if not facts and not episodes:
            return "Nothing relevant found in memory."
        lines = [f"#{sf.fact.id} [{sf.fact.category}] {sf.fact.content}" for sf in facts]
        lines += [f"(conversation {ts[:10]}) {doc}" for ts, doc in episodes]
        return "\n".join(lines)

    async def forget(memory_id: int) -> str:
        """Permanently delete one fact from long-term memory. Use recall first to find its id.

        memory_id: the numeric id shown by recall, e.g. 12
        """
        fact = await memory.get_fact(int(memory_id))
        if fact is None or not await memory.delete_fact(int(memory_id)):
            return f"No memory #{memory_id} exists."
        # Explicit, because the turn's [context] block may still show the old fact.
        return (f"Deleted memory #{memory_id} (\"{fact.content}\"). It is permanently forgotten; "
                "ignore it if it still appears in this turn's context and tell the user it's "
                "been forgotten.")

    async def forget_summary(args: dict) -> str:
        try:
            fact = await memory.get_fact(int(args.get("memory_id")))
        except (TypeError, ValueError):
            fact = None
        if fact is None:
            return f"Forget memory #{args.get('memory_id')} (no such memory)"
        return f"Forget: “{fact.content}”"

    registry.add(
        build_tool(get_current_datetime),
        build_tool(remember),
        build_tool(recall),
        build_tool(forget, sensitive=True, summary=forget_summary),
    )
