"""Voice activity detection: Silero VAD v6 (MIT) as ONNX, plus a segmenter that turns
per-frame speech probabilities into complete utterances.

The ONNX model ships with faster-whisper (`faster_whisper/assets/silero_vad_v6.onnx`), so no
PyTorch is needed. It takes 512-sample frames at 16 kHz (32 ms) with 64 samples of left
context and an LSTM state (h, c) carried between frames.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

SAMPLE_RATE = 16000
FRAME = 512                       # samples per VAD frame (32 ms)
FRAME_MS = FRAME * 1000 // SAMPLE_RATE
CONTEXT = 64


def bundled_model() -> Path:
    import faster_whisper

    return Path(faster_whisper.__file__).parent / "assets" / "silero_vad_v6.onnx"


class SileroVAD:
    def __init__(self, path: Path | None = None) -> None:
        import onnxruntime as ort

        opts = ort.SessionOptions()
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 1  # ~0.1 ms per frame; never compete with STT/TTS
        opts.log_severity_level = 4
        self._sess = ort.InferenceSession(str(path or bundled_model()), sess_options=opts,
                                          providers=["CPUExecutionProvider"])
        self.reset()

    def reset(self) -> None:
        self._h = np.zeros((1, 1, 128), np.float32)
        self._c = np.zeros((1, 1, 128), np.float32)
        self._ctx = np.zeros(CONTEXT, np.float32)

    def __call__(self, frame: np.ndarray) -> float:
        x = np.concatenate([self._ctx, frame.astype(np.float32, copy=False)])[None, :]
        out, self._h, self._c = self._sess.run(None, {"input": x, "h": self._h, "c": self._c})
        self._ctx = x[0, -CONTEXT:]
        return float(np.asarray(out).reshape(-1)[0])


@dataclass
class Segmenter:
    """Frames + speech probabilities in, utterances out.

    push() returns "start" when speech begins, the utterance audio (np.ndarray) when it ends
    (after `min_silence_ms` of silence or `max_s`), or None. Speech shorter than
    `min_speech_ms` (a cough, a click) ends with "cancel" instead. `preroll_ms` of audio
    before the start is kept so the first syllable isn't clipped.
    """

    threshold: float = 0.5
    min_silence_ms: int = 700
    min_speech_ms: int = 250
    max_s: float = 30.0
    preroll_ms: int = 320
    _pre: deque = field(init=False, repr=False)
    _buf: list[np.ndarray] = field(init=False, default_factory=list, repr=False)
    _active: bool = field(init=False, default=False)
    _silence: int = field(init=False, default=0)
    _speech: int = field(init=False, default=0)

    def __post_init__(self) -> None:
        self._pre = deque(maxlen=self.preroll_ms // FRAME_MS + 1)  # + the triggering frame

    @property
    def active(self) -> bool:
        return self._active

    def reset(self) -> None:
        self._pre.clear()
        self._buf = []
        self._active = False
        self._silence = self._speech = 0

    def push(self, frame: np.ndarray, prob: float) -> str | np.ndarray | None:
        if not self._active:
            self._pre.append(frame)
            if prob >= self.threshold:
                self._active = True
                self._buf = list(self._pre)
                self._pre.clear()
                self._speech, self._silence = 1, 0
                return "start"
            return None

        self._buf.append(frame)
        # Hysteresis: once talking, only clearly-not-speech frames count as silence.
        if prob >= self.threshold - 0.15:
            self._speech += 1
            self._silence = 0
        else:
            self._silence += 1
        ended = self._silence * FRAME_MS >= self.min_silence_ms
        too_long = len(self._buf) * FRAME_MS >= self.max_s * 1000
        if not (ended or too_long):
            return None
        audio = np.concatenate(self._buf)
        long_enough = self._speech * FRAME_MS >= self.min_speech_ms
        self.reset()
        return audio if long_enough else "cancel"
