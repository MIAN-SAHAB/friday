"""Which local LLM Friday talks with. Lists installed Ollama chat models (+ capabilities) and
switches between them at runtime; the choice is remembered in data/prefs.json.

Only one 4B model fits the 6 GB GPU at a time: switching makes Ollama load the new one
(a few seconds; ~20 s from a cold disk) and drop the old one.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import httpx

from friday.config import Settings
from friday.events import EventBus
from friday.prefs import Prefs

log = logging.getLogger(__name__)

EMBED_FAMILIES = {"nomic-bert", "bert", "clip"}


class ModelService:
    def __init__(self, settings: Settings, llm: Any, bus: EventBus, prefs: Prefs) -> None:
        self.settings = settings
        self.llm = llm
        self.bus = bus
        self.prefs = prefs
        self._models: list[dict[str, Any]] = []
        saved = prefs.get("llm_model")
        if saved and hasattr(llm, "active_model"):
            llm.active_model = saved

    @property
    def current(self) -> str:
        return getattr(self.llm, "active_model", self.settings.llm.model)

    async def refresh(self) -> list[dict[str, Any]]:
        base = self.settings.llm.base_url.rstrip("/")
        async with httpx.AsyncClient(timeout=5) as c:
            tags = (await c.get(f"{base}/api/tags")).json().get("models", [])

            async def info(m: dict[str, Any]) -> dict[str, Any] | None:
                d = m.get("details") or {}
                if d.get("family") in EMBED_FAMILIES or "embed" in m["name"]:
                    return None
                try:
                    show = (await c.post(f"{base}/api/show", json={"model": m["name"]})).json()
                    caps = set(show.get("capabilities") or [])
                except Exception:
                    caps = set()
                if caps and "completion" not in caps:
                    return None
                return {"name": m["name"], "family": d.get("family"),
                        "params": d.get("parameter_size"), "quant": d.get("quantization_level"),
                        "size_gb": round(m.get("size", 0) / 1e9, 1),
                        "tools": "tools" in caps, "thinking": "thinking" in caps,
                        "vision": "vision" in caps}

            found = [x for x in await asyncio.gather(*(info(m) for m in tags)) if x]
        found.sort(key=lambda x: x["name"])
        self._models = found
        if hasattr(self.llm, "capabilities"):
            for m in found:
                self.llm.capabilities[m["name"]] = {k for k in ("tools", "thinking", "vision") if m[k]}
        return found

    async def list(self) -> dict[str, Any]:
        try:
            models = await self.refresh()
            error = None
        except Exception as exc:
            models, error = self._models, f"Ollama isn't reachable ({exc.__class__.__name__})."
        return {"current": self.current, "default": self.settings.llm.model,
                "models": models, "error": error}

    async def select(self, name: str) -> dict[str, Any]:
        if not any(m["name"] == name for m in await self.refresh()):
            raise KeyError(name)
        self.llm.active_model = name
        self.prefs.set("llm_model", name)
        log.info("Chat model -> %s", name)
        self.bus.publish("model", name=name)
        return await self.list()
