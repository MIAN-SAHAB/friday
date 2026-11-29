"""Choose Ollama load options so the LLM never OOMs the 6 GB card.

Important Ollama behaviour: changing `num_ctx` (or `num_gpu`) for a model that is already loaded
forces a full reload. So the guard only intervenes when the model is NOT resident yet; once
loaded, the same options are reused until Ollama unloads it.
"""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx

from friday import resources
from friday.config import Settings

log = logging.getLogger(__name__)

# Rough load cost of a ~4B Q4_K_M model (weights + CUDA buffers) excluding KV cache.
MODEL_BASE_MB = 2900
KV_MB_PER_1K_CTX = 75  # qwen3-4b, q8_0 KV; f16 is ~2x
N_LAYERS = 36
LAYER_MB = 65
CUDA_OVERHEAD_MB = 400


class VramGuard:
    def __init__(self, settings: Settings) -> None:
        self.cfg = settings.vram_guard
        self.base_ctx = settings.llm.num_ctx
        self.base_url = settings.llm.base_url.rstrip("/")
        self._chosen: dict[str, dict[str, Any]] = {}
        self._checked_at: dict[str, float] = {}

    async def _loaded_models(self) -> set[str]:
        try:
            async with httpx.AsyncClient(timeout=2) as c:
                r = await c.get(f"{self.base_url}/api/ps")
                return {m["name"] for m in r.json().get("models", [])}
        except Exception:
            return set()

    @staticmethod
    def plan(free_mb: int | None, base_ctx: int, reduced_ctx: int, min_free_mb: int) -> dict:
        """Pure decision function (unit-tested). Returns Ollama options."""
        if free_mb is None:  # no NVML: trust config
            return {"num_ctx": base_ctx}
        need = MODEL_BASE_MB + KV_MB_PER_1K_CTX * base_ctx / 1024 + min_free_mb
        if free_mb >= need:
            return {"num_ctx": base_ctx}
        need_reduced = MODEL_BASE_MB + KV_MB_PER_1K_CTX * reduced_ctx / 1024 + min_free_mb
        if free_mb >= need_reduced:
            return {"num_ctx": reduced_ctx}
        # Not enough for everything at the conservative estimate: put only as many of the
        # 36 layers (~65 MB each at Q4_K_M) on the GPU as fit; the rest run on the CPU.
        usable = free_mb - min_free_mb - KV_MB_PER_1K_CTX * reduced_ctx / 1024 - CUDA_OVERHEAD_MB
        layers = max(0, int(usable // LAYER_MB))
        if layers >= N_LAYERS:
            return {"num_ctx": reduced_ctx}
        return {"num_ctx": reduced_ctx, "num_gpu": layers}

    async def options_for(self, model: str) -> dict[str, Any]:
        if not self.cfg.enabled:
            return {"num_ctx": self.base_ctx}
        loaded = await self._loaded_models()
        if model in loaded and model in self._chosen:
            return self._chosen[model]
        if model in loaded:
            # Loaded by someone else (e.g. CLI) - reuse base ctx to avoid a reload storm.
            return self._chosen.setdefault(model, {"num_ctx": self.base_ctx})
        gpu = resources.gpu_stats()
        opts = self.plan(
            gpu.vram_free_mb if gpu else None,
            self.base_ctx,
            self.cfg.reduced_num_ctx,
            self.cfg.min_free_mb_before_call,
        )
        if opts != {"num_ctx": self.base_ctx}:
            log.warning("VRAM guard: free=%s MB -> %s", gpu and gpu.vram_free_mb, opts)
        self._chosen[model] = opts
        self._checked_at[model] = time.time()
        return opts
