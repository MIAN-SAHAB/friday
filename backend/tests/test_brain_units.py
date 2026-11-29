from typing import Literal

import pytest

from friday.brain.router import should_think
from friday.brain.vram_guard import VramGuard
from friday.config import LLMCfg
from friday.tools.registry import ToolRegistry, build_tool, tool


# ------------------------------------------------------------------ think router
@pytest.mark.parametrize("text,expected", [
    ("hey, what's up?", False),
    ("what time is it", False),
    ("Should I move my gym session to the evening?", True),
    ("compare these two laptops for me", True),
    ("think about how to organise my week", True),
    ("quickly, why is the sky blue", False),  # explicit "quick" beats "why"
    ("word " * 50, True),                      # long multi-part request
])
def test_should_think_auto(text, expected):
    assert should_think(text, LLMCfg()) is expected


def test_should_think_modes():
    assert should_think("hi", LLMCfg(think_mode="always")) is True
    assert should_think("analyze my plan", LLMCfg(think_mode="never")) is False


# ------------------------------------------------------------------ vram guard
def test_vram_plan_full_when_room():
    assert VramGuard.plan(4200, 6144, 4096, 600) == {"num_ctx": 6144}


def test_vram_plan_reduces_ctx_then_offloads():
    assert VramGuard.plan(3700, 6144, 4096, 600) == {"num_ctx": 4096}
    tight = VramGuard.plan(2000, 6144, 4096, 600)
    assert tight["num_ctx"] == 4096 and 0 <= tight["num_gpu"] < 36


def test_vram_plan_without_nvml():
    assert VramGuard.plan(None, 6144, 4096, 600) == {"num_ctx": 6144}


# ------------------------------------------------------------------ tool registry
@tool(sensitive=True)
async def delete_note(note_id: int, permanent: bool = False) -> str:
    """Delete a note.

    note_id: id of the note
    permanent: skip the trash
    """
    return f"deleted {note_id} permanent={permanent}"


def set_mode(mode: Literal["focus", "relax"], tags: list[str] | None = None) -> dict:
    """Switch mode."""
    return {"mode": mode, "tags": tags or []}


def test_schema_generation():
    t = delete_note.__friday_tool__
    fn = t.schema()["function"]
    assert fn["description"] == "Delete a note."
    assert fn["parameters"]["properties"]["note_id"] == {"type": "integer",
                                                         "description": "id of the note"}
    assert fn["parameters"]["required"] == ["note_id"]
    s = build_tool(set_mode).parameters["properties"]
    assert s["mode"] == {"type": "string", "enum": ["focus", "relax"]}
    assert s["tags"] == {"type": "array", "items": {"type": "string"}}


async def test_sensitive_tool_requires_confirmation():
    reg = ToolRegistry()
    reg.add(delete_note)
    asked = []

    async def deny(name, args, summary):
        asked.append(summary)
        return False

    async def allow(name, args, summary):
        return True

    r = await reg.execute("delete_note", {"note_id": 3}, deny)
    assert r.denied and not r.ok and asked == ["delete_note(note_id=3)"]
    r = await reg.execute("delete_note", {"note_id": 3}, None)  # no UI = deny
    assert r.denied
    r = await reg.execute("delete_note", {"note_id": 3, "bogus": 1}, allow)
    assert r.ok and r.output == "deleted 3 permanent=False"


async def test_config_can_force_confirmation_and_errors_are_contained():
    reg = ToolRegistry(require_confirmation=["set_mode"])
    reg.add(set_mode)
    assert reg.needs_confirmation("set_mode")
    r = await reg.execute("set_mode", {"mode": "focus"}, None)
    assert r.denied
    r = await reg.execute("nope", {}, None)
    assert not r.ok and "Unknown tool" in r.output

    def boom() -> str:
        """Explode."""
        raise RuntimeError("kaput")

    reg.add(boom)
    r = await reg.execute("boom", {})
    assert not r.ok and "kaput" in r.output


def test_duplicate_tool_rejected():
    reg = ToolRegistry()
    reg.add(set_mode)
    with pytest.raises(ValueError):
        reg.add(set_mode)
