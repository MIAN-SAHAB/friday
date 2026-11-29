"""Pipelined speech output: sentence N+1 is synthesized while sentence N plays.

say() queues text, play_clip() queues raw audio (chimes), stop() drops everything queued and
cuts the current clip within ~40 ms (barge-in, Stop button, a new request).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Callable
from typing import Protocol

import numpy as np

from friday.tts.base import BaseTTSEngine

log = logging.getLogger(__name__)


class AudioOut(Protocol):
    def play(self, audio: np.ndarray, rate: int) -> bool: ...
    def stop(self) -> None: ...
    def close(self) -> None: ...


class Speaker:
    IDLE_CLOSE_S = 3.0  # release the output device after this much silence

    def __init__(self, engine: BaseTTSEngine, out: AudioOut,
                 on_active: Callable[[bool], None] | None = None) -> None:
        self.engine = engine
        self.out = out
        self.on_active = on_active
        self._text_q: asyncio.Queue[tuple[int, str | tuple[np.ndarray, int]]] = asyncio.Queue()
        self._audio_q: asyncio.Queue[tuple[int, np.ndarray, int, str]] = asyncio.Queue(maxsize=2)
        self._gen = 0          # bumped by stop(); queued items from older generations are dropped
        self._pending = 0      # items queued, being synthesized, or playing
        self._tasks: list[asyncio.Task] = []
        self.spoken: list[str] = []  # last sentences played, fully or until interrupted

    # ------------------------------------------------------------------ public
    @property
    def active(self) -> bool:
        return self._pending > 0

    def start(self) -> None:
        self._tasks = [asyncio.create_task(self._synth_loop()),
                       asyncio.create_task(self._play_loop())]

    async def close(self) -> None:
        self.stop()
        for t in self._tasks:
            t.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await t
        await asyncio.to_thread(self.out.close)

    def say(self, text: str) -> None:
        if text.strip():
            self._enqueue(text)

    def play_clip(self, audio: np.ndarray, rate: int) -> None:
        self._enqueue((audio, rate))

    def stop(self) -> None:
        self._gen += 1
        for q in (self._text_q, self._audio_q):
            while not q.empty():
                q.get_nowait()
                self._done_one()
        self.out.stop()

    async def wait_idle(self, timeout: float = 60) -> None:
        async with asyncio.timeout(timeout):
            while self.active:
                await asyncio.sleep(0.02)

    # ------------------------------------------------------------------ internals
    def _enqueue(self, item) -> None:
        self._pending += 1
        if self._pending == 1 and self.on_active:
            self.on_active(True)
        self._text_q.put_nowait((self._gen, item))

    def _done_one(self) -> None:
        self._pending = max(0, self._pending - 1)
        if self._pending == 0 and self.on_active:
            self.on_active(False)

    async def _synth_loop(self) -> None:
        while True:
            gen, item = await self._text_q.get()
            if gen != self._gen:
                self._done_one()
                continue
            try:
                if isinstance(item, str):
                    audio = await asyncio.to_thread(self.engine.synthesize, item)
                    rate = self.engine.sample_rate
                else:
                    audio, rate = item
            except Exception as exc:
                log.warning("TTS failed for %r: %s", item if isinstance(item, str) else "clip", exc)
                self._done_one()
                continue
            if gen != self._gen:
                self._done_one()
                continue
            await self._audio_q.put((gen, audio, rate, item if isinstance(item, str) else ""))

    async def _play_loop(self) -> None:
        while True:
            try:
                gen, audio, rate, text = await asyncio.wait_for(self._audio_q.get(),
                                                                self.IDLE_CLOSE_S)
            except TimeoutError:
                if not self.active:
                    await asyncio.to_thread(self.out.close)
                continue
            try:
                if gen == self._gen:
                    if text:
                        self.spoken = (self.spoken + [text])[-20:]
                    await asyncio.to_thread(self.out.play, audio, rate)
            except Exception as exc:
                log.warning("Audio playback failed: %s", exc)
            finally:
                self._done_one()
