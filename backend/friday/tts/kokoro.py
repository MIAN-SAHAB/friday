"""Kokoro-82M (Apache 2.0) through kokoro-onnx (MIT) on onnxruntime, CPU.

Measured on the 3700X: ~0.3x real time (a 4.6 s sentence in 1.5 s; "Done." in 0.36 s).
Phonemes come from eSpeak NG (GPL-3.0, bundled by espeakng-loader).
"""

from __future__ import annotations

from typing import Any

import numpy as np

from friday.tts.base import BaseTTSEngine, Resolve


class KokoroEngine(BaseTTSEngine):
    name = "kokoro"
    sample_rate = 24000

    def __init__(self, cfg: dict[str, Any], resolve: Resolve) -> None:
        self.model_path = resolve(cfg.get("model", "models/tts/kokoro-v1.0.onnx"))
        self.voices_path = resolve(cfg.get("voices", "models/tts/voices-v1.0.bin"))
        self.voice = str(cfg.get("voice", "af_heart"))
        self.speed = float(cfg.get("speed", 1.0))
        self.lang = str(cfg.get("lang", "en-us"))
        self._k = None

    def load(self) -> None:
        if self._k is not None:
            return
        for p in (self.model_path, self.voices_path):
            if not p.is_file():
                raise FileNotFoundError(f"{p} is missing; run scripts/setup.ps1 -Extras voice")
        from kokoro_onnx import Kokoro

        self._k = Kokoro(str(self.model_path), str(self.voices_path))
        if self.voice not in self._k.get_voices():
            raise ValueError(f"Unknown Kokoro voice {self.voice!r}")
        self._k.create("Ready.", voice=self.voice, speed=self.speed, lang=self.lang)  # warm-up

    def synthesize(self, text: str) -> np.ndarray:
        self.load()
        audio, rate = self._k.create(text, voice=self.voice, speed=self.speed, lang=self.lang)
        self.sample_rate = rate
        return np.asarray(audio, np.float32)

    def voices(self) -> list[str]:
        return sorted(self._k.get_voices()) if self._k else []

    def set_voice(self, voice: str) -> None:
        if self._k and voice not in self._k.get_voices():
            raise ValueError(f"Unknown Kokoro voice {voice!r}")
        self.voice = voice
