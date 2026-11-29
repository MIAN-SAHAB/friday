"""Local image generation: FLUX.1-schnell (Apache 2.0) run by stable-diffusion.cpp (MIT).

The GPU has 6 GB and the chat model already uses ~3.7 GB, so a request first asks Ollama to
unload the chat model (it reloads by itself for the next reply), then runs `sd-cli.exe`:
text encoders on the CPU, diffusion + VAE on the GPU via Vulkan. FLUX-schnell's 6.8 GB weights
don't fit either, so stable-diffusion.cpp's auto-fit streams them from RAM in segments.

Images are saved as data/images/friday-<time>-<id>.png and served at /api/images/<name>.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import secrets
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from friday.config import HOME_ROOT, Settings
from friday.events import EventBus

log = logging.getLogger(__name__)

ENGINE = HOME_ROOT / "services" / "sdcpp" / "bin" / "sd-cli.exe"
MODELS = HOME_ROOT / "models" / "image"
FILES = {
    "diffusion": "flux1-schnell-Q4_K_S.gguf",
    "t5xxl": "t5-v1_1-xxl-encoder-Q4_K_M.gguf",
    "clip_l": "clip_l.safetensors",
    "vae": "ae.safetensors",
}
# Measured on the GTX 1660 Super: these fit the ~4.9 GB VRAM budget (3-5 s per step, about a
# minute per image). 768x768 overflows it and streams weights from RAM: ~155 s.
SIZES = {"square": (640, 640), "landscape": (768, 432), "portrait": (432, 768)}
NAME_RE = re.compile(r"^friday-[\w-]+\.png$")
STEP_RE = re.compile(r"\|\s*(\d+)/(\d+)\s*-")


@dataclass
class ImageResult:
    name: str
    path: Path
    seconds: float
    seed: int


class ImageService:
    def __init__(self, settings: Settings, bus: EventBus | None = None, llm: Any = None) -> None:
        self.settings = settings
        self.bus = bus
        self.llm = llm
        self.out_dir = settings.paths.data / "images"
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------------ status
    def status(self) -> dict[str, Any]:
        if not ENGINE.is_file():
            return {"ready": False, "reason": "Engine not installed (run setup with -Extras image)"}
        missing = [f for f in FILES.values()
                   if not (MODELS / f).is_file() or not (MODELS / (f + ".ok")).is_file()]
        if missing:
            return {"ready": False, "reason": f"Model files missing: {', '.join(missing)}"}
        return {"ready": True, "model": "FLUX.1-schnell Q4_K_S", "backend": "Vulkan",
                "busy": self._lock.locked()}

    @property
    def ready(self) -> bool:
        return self.status()["ready"]

    def path_for(self, name: str) -> Path | None:
        if not NAME_RE.match(name):
            return None
        p = self.out_dir / name
        return p if p.is_file() else None

    def _progress(self, name: str, step: int, steps: int, phase: str) -> None:
        if self.bus:
            self.bus.publish("image.progress", step=step, steps=steps, phase=phase, name=name)

    # ------------------------------------------------------------------ generation
    async def _free_gpu(self) -> None:
        """Ask Ollama to unload the chat model now (keep_alive 0); it reloads on the next reply."""
        model = getattr(self.llm, "active_model", None)
        if not model:
            return
        base = self.settings.llm.base_url.rstrip("/")
        with contextlib.suppress(Exception):
            async with httpx.AsyncClient(timeout=10) as c:
                await c.post(f"{base}/api/generate", json={"model": model, "keep_alive": 0})
            await asyncio.sleep(0.5)

    def _cmd(self, prompt: str, width: int, height: int, seed: int, out: Path) -> list[str]:
        m = {k: str(MODELS / v) for k, v in FILES.items()}
        return [str(ENGINE),
                "--diffusion-model", m["diffusion"], "--t5xxl", m["t5xxl"],
                "--clip_l", m["clip_l"], "--vae", m["vae"],
                "-p", prompt, "--cfg-scale", "1.0", "--sampling-method", "euler", "--steps", "4",
                "-W", str(width), "-H", str(height), "-s", str(seed),
                "--backend", "te=cpu", "--vae-tiling", "-o", str(out)]

    async def generate(self, prompt: str, size: str = "square", seed: int | None = None) -> ImageResult:
        if not self.ready:
            raise RuntimeError(self.status()["reason"])
        width, height = SIZES.get(size, SIZES["square"])
        seed = seed if seed is not None else secrets.randbelow(2**31)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        name = f"friday-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}.png"
        out = self.out_dir / name

        async with self._lock:  # one image at a time (GPU)
            await self._free_gpu()
            t0 = time.perf_counter()
            proc = await asyncio.create_subprocess_exec(
                *self._cmd(prompt, width, height, seed, out), cwd=str(ENGINE.parent),
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
                creationflags=0x08000000)  # CREATE_NO_WINDOW
            tail: list[str] = []
            sampling = False  # only the diffusion steps count as progress (not VAE tiles)
            self._progress(name, 0, 4, "Reading your prompt")
            try:
                assert proc.stdout is not None
                buf = b""
                while chunk := await proc.stdout.read(512):
                    buf += chunk
                    *lines, buf = re.split(rb"[\r\n]", buf)
                    for raw in lines:
                        line = raw.decode("utf-8", "replace").strip()
                        if not line:
                            continue
                        tail = (tail + [line])[-15:]
                        if "get_learned_condition completed" in line:
                            sampling = True
                            self._progress(name, 0, 4, "Painting")
                        elif "sampling completed" in line:
                            sampling = False
                            self._progress(name, 4, 4, "Finishing")
                        elif sampling and (m := STEP_RE.search(line)):
                            self._progress(name, int(m.group(1)), int(m.group(2)), "Painting")
                code = await asyncio.wait_for(proc.wait(), 30)
            except asyncio.CancelledError:
                with contextlib.suppress(ProcessLookupError):
                    proc.kill()
                await proc.wait()
                raise
            seconds = time.perf_counter() - t0
            self._progress(name, 4, 4, "Done")
        if code != 0 or not out.is_file():
            log.error("sd-cli failed (%s):\n%s", code, "\n".join(tail))
            raise RuntimeError(f"Image generation failed: {tail[-1] if tail else code}")
        log.info("Image %s in %.1fs (%dx%d, seed %d)", name, seconds, width, height, seed)
        return ImageResult(name, out, seconds, seed)
