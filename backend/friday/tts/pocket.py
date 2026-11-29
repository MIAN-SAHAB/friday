"""Pocket TTS (Kyutai; code MIT, weights CC-BY-4.0): zero-shot voice cloning on the CPU.

Give it 5-15 s of clean speech (`tts.pocket.voice_sample`) and Friday speaks in that voice.
Optional: `setup.ps1 -Extras clone` installs it with the CPU-only PyTorch build.
Only clone a voice you have the right to use (your own, or with the speaker's consent).

The cloned voice is cached next to the sample as `<name>.safetensors`, so later starts skip the
slow audio analysis.
"""

from __future__ import annotations

import logging
import os
from typing import Any

import numpy as np

from friday.tts.base import BaseTTSEngine, Resolve

log = logging.getLogger(__name__)


class PocketEngine(BaseTTSEngine):
    name = "pocket"
    sample_rate = 24000

    def __init__(self, cfg: dict[str, Any], resolve: Resolve) -> None:
        sample = cfg.get("voice_sample")
        self.sample = resolve(sample) if sample else None
        self.builtin = str(cfg.get("voice", "alba"))  # a stock voice when no sample is set
        self.voice = self.sample.stem if self.sample else self.builtin
        self.threads = int(cfg.get("threads", 4))
        self.cache_dir = resolve("models/hf")  # weights stay in the project, like the others
        self._model = None
        self._state = None

    def load(self) -> None:
        if self._model is not None:
            return
        os.environ.setdefault("HF_HUB_CACHE", str(self.cache_dir))
        os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
        try:
            import torch
            from pocket_tts import TTSModel, export_model_state
        except ImportError as exc:
            raise RuntimeError("Pocket TTS isn't installed: run "
                               "scripts\\setup.ps1 -Extras clone") from exc
        torch.set_num_threads(self.threads)
        self._model = TTSModel.load_model()
        self.sample_rate = int(self._model.sample_rate)
        if self.sample is None:
            self._state = self._model.get_state_for_audio_prompt(self.builtin)
        else:
            if not self.sample.is_file():
                raise FileNotFoundError(f"Voice sample not found: {self.sample}")
            cached = self.sample.with_suffix(".safetensors")
            if cached.is_file() and cached.stat().st_mtime >= self.sample.stat().st_mtime:
                self._state = self._model.get_state_for_audio_prompt(str(cached))
            else:
                log.info("Analysing voice sample %s (one time)", self.sample.name)
                try:
                    self._state = self._model.get_state_for_audio_prompt(str(self.sample))
                except ValueError as exc:
                    if "voice cloning" not in str(exc):
                        raise
                    raise RuntimeError(
                        "Voice cloning weights are gated by Kyutai: accept the terms at "
                        "huggingface.co/kyutai/pocket-tts, then run `uvx hf auth login` "
                        "(see docs/VOICE.md). Built-in voices work without this.") from exc
                export_model_state(self._state, str(cached))
        self.synthesize("Ready.")  # warm-up

    def synthesize(self, text: str) -> np.ndarray:
        self.load()
        audio = self._model.generate_audio(self._state, text)
        return audio.detach().cpu().numpy().astype(np.float32).reshape(-1)
