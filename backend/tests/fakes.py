"""Deterministic stand-ins for Ollama so tests run offline and fast."""

from __future__ import annotations

import math
import re
import zlib
from collections.abc import AsyncIterator
from typing import Any

from friday.brain.llm_client import ChatResult, Chunk, ToolCall, collect

DIM = 256


class FakeEmbedder:
    """Bag-of-words hashing embedder: texts sharing words are close in cosine space."""

    def __init__(self) -> None:
        self.calls = 0

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        out = []
        for t in texts:
            t = t.split(": ", 1)[1] if t.startswith("search_") else t  # drop nomic prefixes
            v = [0.0] * DIM
            for w in re.findall(r"[a-z0-9']+", t.lower()):
                v[zlib.crc32(w.encode()) % DIM] += 1.0
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out


class FakeLLM:
    """Replays scripted replies. Each script item is a str (plain answer) or a list of Chunks."""

    def __init__(self, script: list[str | list[Chunk]] | None = None) -> None:
        self.script = list(script or [])
        self.calls: list[dict[str, Any]] = []

    def queue(self, *items: str | list[Chunk]) -> None:
        self.script.extend(items)

    async def chat_stream(self, messages, *, tools=None, think=False,
                          format=None) -> AsyncIterator[Chunk]:
        self.calls.append({"messages": messages, "tools": tools, "think": think,
                           "format": format})
        item = self.script.pop(0) if self.script else "ok"
        chunks = [Chunk(content=item)] if isinstance(item, str) else item
        for c in chunks:
            yield c
        yield Chunk(done=True, stats={"model": "fake"})

    async def chat(self, messages, **kw) -> ChatResult:
        return await collect(self.chat_stream(messages, **kw))


def tool_call(name: str, **args: Any) -> list[Chunk]:
    return [Chunk(tool_calls=[ToolCall(name, args)])]
