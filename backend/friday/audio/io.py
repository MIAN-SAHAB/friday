"""Microphone capture and interruptible playback via sounddevice (MIT; PortAudio, MIT)."""

from __future__ import annotations

import asyncio
import logging
import threading
from collections.abc import Callable

import numpy as np

from friday.audio.vad import FRAME, SAMPLE_RATE

log = logging.getLogger(__name__)


def resolve_device(spec: str | int | None, kind: str) -> int | None:
    """None -> system default; int -> index; str -> first device whose name contains it
    (MME first: it resamples for us, so 16 kHz capture works on any mic)."""
    if spec is None or isinstance(spec, int):
        return spec
    if spec.isdigit():
        return int(spec)
    import sounddevice as sd

    key = "max_input_channels" if kind == "input" else "max_output_channels"
    for i, d in enumerate(sd.query_devices()):
        if d[key] > 0 and spec.lower() in d["name"].lower():
            return i
    log.warning("No %s device matching %r; using the default", kind, spec)
    return None


def device_name(index: int | None, kind: str) -> str:
    import sounddevice as sd

    try:
        return str(sd.query_devices(index, kind=kind)["name"])
    except Exception:
        return "unknown"


class MicStream:
    """16 kHz mono float32 frames of 512 samples, delivered into an asyncio queue."""

    def __init__(self, device: int | None, loop: asyncio.AbstractEventLoop,
                 queue: asyncio.Queue[np.ndarray]) -> None:
        self.device = device
        self._loop = loop
        self._queue = queue
        self._stream = None

    def _callback(self, data, frames, time_info, status) -> None:  # PortAudio thread
        if status.input_overflow:
            log.debug("mic overflow")
        frame = data[:, 0].copy()
        self._loop.call_soon_threadsafe(self._put, frame)

    def _put(self, frame: np.ndarray) -> None:
        if self._queue.full():  # consumer stalled (e.g. CPU spike): drop oldest audio
            self._queue.get_nowait()
        self._queue.put_nowait(frame)

    def start(self) -> None:
        import sounddevice as sd

        self._stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                                      blocksize=FRAME, device=self.device,
                                      callback=self._callback)
        self._stream.start()

    def stop(self) -> None:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None


class Player:
    """Plays one clip at a time on the output device; `stop()` interrupts within ~40 ms.

    play() blocks (run it in a worker thread). The stream stays open between clips so
    consecutive sentences play without gaps; `close()` releases the device when idle.
    """

    BLOCK = 1024

    def __init__(self, device: int | None, on_level: Callable[[float], None] | None = None) -> None:
        self.device = device
        self.on_level = on_level
        self._stream = None
        self._rate = 0
        self._stop = threading.Event()
        self._lock = threading.Lock()

    def stop(self) -> None:
        self._stop.set()

    def play(self, audio: np.ndarray, rate: int) -> bool:
        """True if played to the end, False if interrupted."""
        import sounddevice as sd

        self._stop.clear()
        with self._lock:
            if self._stream is None or self._rate != rate:
                self._close()
                self._stream = sd.OutputStream(samplerate=rate, channels=1, dtype="float32",
                                               device=self.device, blocksize=self.BLOCK)
                self._stream.start()
                self._rate = rate
            audio = np.asarray(audio, np.float32).reshape(-1, 1)
            for i in range(0, len(audio), self.BLOCK):
                if self._stop.is_set():
                    return False
                block = audio[i:i + self.BLOCK]
                if self.on_level:
                    self.on_level(float(np.sqrt(np.mean(block ** 2))))
                self._stream.write(block)
            return True

    def _close(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

    def close(self) -> None:
        with self._lock:
            self._close()


def chime(kind: str, rate: int = 24000) -> np.ndarray:
    """Short UI tones: 'listen' (rising) when Friday starts listening, 'done' (falling)."""
    notes = {"listen": (660, 990), "done": (880, 587), "error": (330, 262)}[kind]
    parts = []
    for f in notes:
        t = np.arange(int(rate * 0.07)) / rate
        env = np.minimum(1, np.minimum(t / 0.008, (t[-1] - t) / 0.03))
        parts.append(0.18 * np.sin(2 * np.pi * f * t) * env)
    return np.concatenate(parts).astype(np.float32)
