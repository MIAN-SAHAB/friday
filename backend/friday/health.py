"""Dependency health checks. Each check is non-fatal: Friday starts with degraded features."""

from __future__ import annotations

from typing import Any

import httpx

from friday.config import Settings


async def check_ollama(settings: Settings, timeout: float = 2.0) -> dict[str, Any]:
    url = settings.llm.base_url.rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            r = await client.get(f"{url}/api/tags")
            r.raise_for_status()
            names = [m["name"] for m in r.json().get("models", [])]
    except Exception as exc:
        return {"reachable": False, "error": f"{type(exc).__name__}: {exc}", "url": url}

    def has(model: str) -> bool:
        # "qwen3:4b" matches itself; bare "nomic-embed-text" matches "nomic-embed-text:latest"
        return any(n == model or n == f"{model}:latest" for n in names)

    required = [settings.llm.model, settings.llm.fallback_model, settings.memory.embed_model]
    return {
        "reachable": True,
        "url": url,
        "models": names,
        "missing": [m for m in required if not has(m)],
    }


def check_calendar(settings: Settings) -> dict[str, Any]:
    creds = settings.paths.resolve(settings.calendar.credentials_file)
    token = settings.paths.resolve(settings.calendar.token_file)
    return {
        "enabled": settings.calendar.enabled,
        "credentials_present": creds.is_file(),
        "authorized": token.is_file(),
    }


async def check_web(settings: Settings) -> dict[str, Any]:
    cfg = settings.tools.web_search
    if not cfg.get("enabled", True):
        return {"enabled": False}
    url = (cfg.get("searxng_url") or "http://127.0.0.1:8888").rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=1.5) as c:
            searxng = (await c.get(f"{url}/healthz")).status_code == 200
    except Exception:
        searxng = False
    engine = cfg.get("engine", "auto")
    active = "searxng" if engine == "searxng" or (engine == "auto" and searxng) else "ddgs"
    return {"enabled": True, "engine": engine, "searxng_running": searxng, "active": active}


def check_wakeword(settings: Settings) -> dict[str, Any]:
    model = settings.paths.resolve(settings.wakeword.model_path)
    return {"engine": settings.wakeword.engine, "model_present": model.is_file()}
