"""Wake word detection.

Two engines:

* **whisper_keyword** (default until a model is trained): every speech segment the VAD finds
  is transcribed and checked for "Friday" as a form of address ("Friday, ...", "Hey Friday",
  "..., Friday?"). It allows saying the request in one breath, and needs no training. It costs
  ~0.5 s of CPU per overheard utterance.
* **openwakeword**: frame-level detector using a *self-trained* `friday.onnx`
  (openWakeWord's bundled models are non-commercial, so they are never used). See
  docs/WAKE_WORD.md.
"""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np

_NAME = r"(?:friday|fri-day|fryday)"
# "Friday", "Hey Friday,", "OK Friday." at the start ...
_LEADING = re.compile(rf"^\W*(?:(?:hey|hi|hello|ok(?:ay)?|yo|so)\W+)?{_NAME}\b[\s,.!?:;-]*", re.I)
# ... or a trailing vocative set off by a comma: "what's on tomorrow, Friday?"
# ("Is the meeting on Friday?" has no comma, so it doesn't wake her.)
_TRAILING = re.compile(rf",\s*(?:hey\s+)?{_NAME}\W*$", re.I)


def match_wake(text: str) -> tuple[bool, str]:
    """(woke, request) for a transcript. `request` is the text without the name."""
    m = _LEADING.match(text)
    if m:
        return True, text[m.end():].strip()
    m = _TRAILING.search(text)
    if m:  # keep the question mark: "what's on tomorrow, Friday?" -> "what's on tomorrow?"
        return True, text[:m.start()].strip() + _trailing_punct(text)
    return False, ""


def _trailing_punct(text: str) -> str:
    t = text.rstrip()
    return t[-1] if t and t[-1] in "?!." else ""


class OpenWakeWordDetector:
    """openWakeWord on 80 ms chunks (1280 samples at 16 kHz), fed with 512-sample frames."""

    CHUNK = 1280

    def __init__(self, model_path: Path, threshold: float) -> None:
        from openwakeword.model import Model

        self._model = Model(wakeword_models=[str(model_path)], inference_framework="onnx")
        self._buf = np.zeros(0, np.float32)
        self.threshold = threshold

    def push(self, frame: np.ndarray, threshold: float | None = None) -> bool:
        self._buf = np.concatenate([self._buf, frame])
        hit = False
        while len(self._buf) >= self.CHUNK:
            chunk, self._buf = self._buf[:self.CHUNK], self._buf[self.CHUNK:]
            scores = self._model.predict((np.clip(chunk, -1, 1) * 32767).astype(np.int16))
            if max(scores.values(), default=0.0) >= (threshold or self.threshold):
                hit = True
        if hit:
            self._model.reset()
        return hit
