"""Speech-to-text: faster-whisper (MIT) on the CPU, int8.

Measured on the Ryzen 7 3700X (8 threads, greedy): base.en ~0.5 s per command, small.en ~1.8 s.
Whisper pads every input to a 30 s window, so cost hardly depends on utterance length.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

import numpy as np

from friday.config import SttCfg

log = logging.getLogger(__name__)

# Whisper "hears" these in noise / silence (artifacts of its subtitle training data).
HALLUCINATIONS = re.compile(
    r"^\W*(thank you( (so much|very much))?( for watching)?|thanks for watching|you|bye|"
    r"okay|so|uh+|um+|hmm+|\.+|subtitles by.*|please subscribe.*)\W*$", re.I)


class WhisperSTT:
    def __init__(self, cfg: SttCfg, download_root: Path) -> None:
        self.cfg = cfg
        self.download_root = download_root
        self._model = None
        self.extra_hotwords: list[str] = []   # e.g. the user's name from their account

    @property
    def loaded(self) -> bool:
        return self._model is not None

    def load(self) -> None:
        if self._model is None:
            from faster_whisper import WhisperModel

            kw = dict(device="cpu", compute_type=self.cfg.compute_type,
                      cpu_threads=self.cfg.cpu_threads, download_root=str(self.download_root))
            try:  # offline once downloaded: no "is there a newer revision?" call on every start
                self._model = WhisperModel(self.cfg.model, local_files_only=True, **kw)
            except Exception:
                log.info("Downloading Whisper %s (one time)", self.cfg.model)
                self._model = WhisperModel(self.cfg.model, **kw)

    def transcribe(self, audio: np.ndarray) -> str:
        """Blocking; call from a worker thread. Returns "" for noise / hallucinations."""
        self.load()
        segments, _ = self._model.transcribe(
            audio.astype(np.float32, copy=False), language="en", beam_size=self.cfg.beam_size,
            condition_on_previous_text=False, without_timestamps=True, vad_filter=False,
            # Biases decoding toward the assistant's name and the user's own words.
            hotwords=" ".join(["Friday", *self.cfg.hotwords, *self.extra_hotwords])[:300],
        )
        parts = [s.text for s in segments
                 if not (s.no_speech_prob > 0.6 and s.avg_logprob < -0.8)]
        text = " ".join(" ".join(parts).split())
        return "" if HALLUCINATIONS.match(text) else text
