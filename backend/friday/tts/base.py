"""Text-to-speech engine interface. Engines are swappable via `tts.engine` in config.yaml."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from collections.abc import Callable
from pathlib import Path

import numpy as np

from friday.config import Settings

log = logging.getLogger(__name__)

Resolve = Callable[[str | Path], Path]


class BaseTTSEngine(ABC):
    name: str = "base"
    sample_rate: int = 24000

    @abstractmethod
    def load(self) -> None:
        """Load weights (blocking). Called once from a worker thread at startup."""

    @abstractmethod
    def synthesize(self, text: str) -> np.ndarray:
        """Blocking: one sentence -> mono float32 audio at `sample_rate`."""

    def voices(self) -> list[str]:
        return []

    def set_voice(self, voice: str) -> None:  # optional
        raise NotImplementedError


def build_engine(settings: Settings) -> BaseTTSEngine:
    cfg = settings.tts

    def resolve(p: str | Path) -> Path:
        return settings.paths.resolve(Path(p))

    if cfg.engine == "kokoro":
        from friday.tts.kokoro import KokoroEngine

        return KokoroEngine(cfg.kokoro, resolve)
    if cfg.engine == "pocket":
        from friday.tts.pocket import PocketEngine

        return PocketEngine(cfg.pocket, resolve)
    raise ValueError(f"TTS engine {cfg.engine!r} is not installed in this build "
                     "(available: kokoro, pocket)")
