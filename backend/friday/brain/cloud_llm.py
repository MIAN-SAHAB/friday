"""Cloud fallback: when the local AI (Ollama) isn't running, Friday can think with the cloud model
(Gemini) through the user's Friday account, so she still answers.

- The API key lives on the account server; this app sends its device token (secrets/account.json).
- Requests go to <cloud>/api/ai/chat/completions in OpenAI format (tools included); the reply
  streams back and is turned into the same `Chunk`s Ollama produces.
- Only used when the local model can't be reached *before* a reply starts; a local answer that
  fails half-way is never silently continued in the cloud.
- `llm.cloud_fallback: false` in config.yaml turns this off (fully local).
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx

from friday.brain.llm_client import LLM, ChatResult, Chunk, LLMUnavailable, Message, ToolCall, collect

log = logging.getLogger(__name__)


def to_openai(messages: list[Message]) -> list[dict[str, Any]]:
    """Ollama-style messages -> OpenAI chat messages (ids pair tool calls with their results)."""
    out: list[dict[str, Any]] = []
    pending: list[tuple[str, str]] = []  # (call id, tool name) waiting for a result
    n = 0
    for m in messages:
        role = m.get("role")
        content = m.get("content") or ""
        if role == "assistant" and m.get("tool_calls"):
            calls = []
            for c in m["tool_calls"]:
                fn = c.get("function", c)
                n += 1
                cid = f"call_{n}"
                pending.append((cid, fn.get("name", "")))
                args = fn.get("arguments", {})
                calls.append({"id": cid, "type": "function",
                              "function": {"name": fn.get("name", ""),
                                           "arguments": args if isinstance(args, str) else json.dumps(args)}})
            out.append({"role": "assistant", "content": content or None, "tool_calls": calls})
        elif role == "tool":
            name = m.get("tool_name", "")
            idx = next((i for i, (_, nm) in enumerate(pending) if nm == name), 0 if pending else -1)
            if idx >= 0:
                cid, name = pending.pop(idx)
                out.append({"role": "tool", "tool_call_id": cid, "content": str(content)})
            else:  # a result with no call to pair it with: keep it as context
                out.append({"role": "user", "content": f"[{name} result] {content}"})
        elif role in ("system", "user", "assistant"):
            out.append({"role": role, "content": str(content)})
    return out


def _detail(raw: bytes) -> str:
    """The server's error message from a JSON body ({"detail": ...}), else the raw text."""
    text = raw.decode(errors="replace")
    try:
        data = json.loads(text)
    except ValueError:
        return text
    return str(data.get("detail", text)) if isinstance(data, dict) else text


def response_format(fmt: dict | str | None) -> dict[str, Any] | None:
    if fmt is None:
        return None
    if fmt == "json":
        return {"type": "json_object"}
    if isinstance(fmt, dict):
        return {"type": "json_schema", "json_schema": {"name": "reply", "schema": fmt}}
    return None


class CloudLLM:
    """The account server's cloud model, spoken to like `OllamaLLM`."""

    name = "cloud"

    def __init__(self, base_url: str, token: Callable[[], str | None], *,
                 timeout_s: float = 90, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.url = base_url.rstrip("/") + "/api/ai/chat/completions"
        self._token = token
        self._timeout = timeout_s
        self._transport = transport

    async def chat_stream(self, messages: list[Message], *, tools: list[dict] | None = None,
                          think: bool = False, format: dict | str | None = None) -> AsyncIterator[Chunk]:
        token = self._token()
        if not token:
            raise LLMUnavailable("Not signed in to a Friday account, so there's no cloud fallback.")
        body: dict[str, Any] = {"messages": to_openai(messages), "stream": True}
        if tools:
            body["tools"] = tools
        if rf := response_format(format):
            body["response_format"] = rf
        calls: dict[int, dict[str, str]] = {}
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(self._timeout, connect=10),
                                         transport=self._transport) as c, \
                    c.stream("POST", self.url, json=body,
                             headers={"Authorization": f"Bearer {token}"}) as r:
                if r.status_code != 200:
                    raise LLMUnavailable(f"Cloud model: {_detail(await r.aread())[:200]}")
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        ev = json.loads(data)
                    except ValueError:
                        continue
                    if ev.get("error"):
                        raise LLMUnavailable(f"Cloud model: {ev['error']}")
                    for choice in ev.get("choices") or []:
                        delta = choice.get("delta") or {}
                        if text := delta.get("content"):
                            yield Chunk(content=text)
                        for tc in delta.get("tool_calls") or []:
                            idx = int(tc.get("index", len(calls)))
                            slot = calls.setdefault(idx, {"name": "", "args": ""})
                            fn = tc.get("function") or {}
                            slot["name"] += fn.get("name") or ""
                            slot["args"] += fn.get("arguments") or ""
        except httpx.HTTPError as exc:
            raise LLMUnavailable(f"Couldn't reach the cloud model: {exc}") from exc
        parsed = []
        for slot in calls.values():
            try:
                args = json.loads(slot["args"] or "{}")
            except ValueError:
                args = {}
            parsed.append(ToolCall(name=slot["name"], arguments=args if isinstance(args, dict) else {}))
        yield Chunk(tool_calls=parsed, done=True, stats={"model": "cloud"})

    async def chat(self, messages: list[Message], **kw: Any) -> ChatResult:
        return await collect(self.chat_stream(messages, **kw))


class FallbackLLM:
    """Local model first; the cloud model only when the local one can't start a reply."""

    def __init__(self, local: LLM, cloud: CloudLLM, *,
                 on_switch: Callable[[bool, str], None] | None = None) -> None:
        self.local = local
        self.cloud = cloud
        self.on_switch = on_switch or (lambda active, why: None)
        self.using_cloud = False

    def __getattr__(self, item: str) -> Any:  # active_model, capabilities, guard, ...
        return getattr(self.local, item)

    def _set(self, cloud: bool, why: str = "") -> None:
        if cloud != self.using_cloud:
            self.using_cloud = cloud
            log.warning("Thinking with the cloud model: %s", why) if cloud else \
                log.info("Local AI is back; using it again.")
            self.on_switch(cloud, why)

    async def chat_stream(self, messages: list[Message], **kw: Any) -> AsyncIterator[Chunk]:
        started = False
        try:
            async for chunk in self.local.chat_stream(messages, **kw):
                started = True
                yield chunk
            self._set(False)
            return
        except LLMUnavailable as exc:
            if started:
                raise
            why = str(exc)
        self._set(True, why)
        async for chunk in self.cloud.chat_stream(messages, **kw):
            yield chunk

    async def chat(self, messages: list[Message], **kw: Any) -> ChatResult:
        return await collect(self.chat_stream(messages, **kw))
