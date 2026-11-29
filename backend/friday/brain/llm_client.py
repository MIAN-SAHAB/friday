"""Thin async wrapper around Ollama: streaming chat (thinking + tools), JSON output, embeddings.

Everything else in Friday talks to the `LLM` / `Embedder` protocols, so tests use fakes and
another local runtime (llama.cpp server, vLLM) could be swapped in later.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Protocol

from friday.brain.vram_guard import VramGuard
from friday.config import Settings

log = logging.getLogger(__name__)

Message = dict[str, Any]


class LLMUnavailable(RuntimeError):
    """Ollama is not running / model missing / request failed after fallback."""


@dataclass
class ToolCall:
    name: str
    arguments: dict[str, Any]


@dataclass
class Chunk:
    """One streamed piece of a reply. Any field may be empty."""

    content: str = ""
    thinking: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    done: bool = False
    stats: dict[str, Any] = field(default_factory=dict)


@dataclass
class ChatResult:
    content: str
    thinking: str
    tool_calls: list[ToolCall]
    stats: dict[str, Any]


class LLM(Protocol):
    def chat_stream(
        self,
        messages: list[Message],
        *,
        tools: list[dict] | None = None,
        think: bool = False,
        format: dict | str | None = None,
    ) -> AsyncIterator[Chunk]: ...

    async def chat(
        self,
        messages: list[Message],
        *,
        tools: list[dict] | None = None,
        think: bool = False,
        format: dict | str | None = None,
    ) -> ChatResult: ...


class Embedder(Protocol):
    async def embed(self, texts: list[str]) -> list[list[float]]: ...


async def collect(stream: AsyncIterator[Chunk]) -> ChatResult:
    content, thinking, calls, stats = [], [], [], {}
    async for c in stream:
        content.append(c.content)
        thinking.append(c.thinking)
        calls.extend(c.tool_calls)
        if c.done:
            stats = c.stats
    return ChatResult("".join(content), "".join(thinking), calls, stats)


class OllamaLLM:
    def __init__(self, settings: Settings, guard: VramGuard | None = None) -> None:
        from ollama import AsyncClient

        self.cfg = settings.llm
        self.guard = guard or VramGuard(settings)
        self._client = AsyncClient(host=self.cfg.base_url, timeout=self.cfg.request_timeout_s)
        self.active_model = self.cfg.model
        # model -> Ollama capabilities ("tools", "thinking", "vision"); filled by ModelService.
        # Unknown models get everything requested (Ollama reports an error if unsupported).
        self.capabilities: dict[str, set[str]] = {}

    async def _options(self, model: str) -> dict[str, Any]:
        opts: dict[str, Any] = {"temperature": self.cfg.temperature}
        opts.update(await self.guard.options_for(model))
        return opts

    async def chat_stream(
        self,
        messages: list[Message],
        *,
        tools: list[dict] | None = None,
        think: bool = False,
        format: dict | str | None = None,
    ) -> AsyncIterator[Chunk]:
        models = [self.active_model]
        if self.cfg.fallback_model and self.cfg.fallback_model != self.active_model:
            models.append(self.cfg.fallback_model)

        last_exc: Exception | None = None
        for model in models:
            started = False
            try:
                caps = self.capabilities.get(model)
                stream = await self._client.chat(
                    model=model,
                    messages=messages,
                    # Models without tool/thinking support reject those fields outright.
                    tools=(tools or None) if caps is None or "tools" in caps else None,
                    think=think if caps is None or "thinking" in caps else None,
                    format=format,
                    stream=True,
                    options=await self._options(model),
                    keep_alive=self.cfg.keep_alive,
                )
                async for part in stream:
                    started = True
                    yield _to_chunk(part)
                if model != self.active_model:
                    log.warning("Using fallback model %s", model)
                return
            except Exception as exc:  # connection refused, model missing, OOM, ...
                if started:  # never silently restart a half-streamed answer
                    raise LLMUnavailable(f"{model} failed mid-stream: {exc}") from exc
                log.warning("LLM %s failed: %s", model, exc)
                last_exc = exc
        raise LLMUnavailable(f"No LLM available ({last_exc})") from last_exc

    async def chat(self, messages: list[Message], **kw: Any) -> ChatResult:
        return await collect(self.chat_stream(messages, **kw))


class OllamaEmbedder:
    """nomic-embed-text, pinned to CPU (num_gpu=0) so it never competes for VRAM."""

    def __init__(self, settings: Settings) -> None:
        from ollama import AsyncClient

        self.model = settings.memory.embed_model
        self.cpu = settings.memory.embed_on_cpu
        self._client = AsyncClient(host=settings.llm.base_url, timeout=60)

    async def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            r = await self._client.embed(
                model=self.model,
                input=texts,
                options={"num_gpu": 0} if self.cpu else None,
                keep_alive="30m",
            )
        except Exception as exc:
            raise LLMUnavailable(f"Embedding failed: {exc}") from exc
        return [list(v) for v in r.embeddings]


def _to_chunk(part: Any) -> Chunk:
    msg = part.message
    calls = [
        ToolCall(name=tc.function.name, arguments=dict(tc.function.arguments or {}))
        for tc in (msg.tool_calls or [])
    ]
    stats = {}
    if part.done:
        stats = {
            "model": part.model,
            "eval_count": part.eval_count,
            "eval_s": (part.eval_duration or 0) / 1e9,
            "prompt_tokens": part.prompt_eval_count,
            "total_s": (part.total_duration or 0) / 1e9,
        }
    return Chunk(
        content=msg.content or "",
        thinking=getattr(msg, "thinking", None) or "",
        tool_calls=calls,
        done=bool(part.done),
        stats=stats,
    )
