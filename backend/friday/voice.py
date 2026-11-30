"""Voice: microphone -> VAD -> wake word -> STT -> orchestrator, and replies -> TTS -> speakers.

Listening modes
    wake      waiting for "Friday" (keyword in a transcript, or openWakeWord)
    command   "Friday" was heard alone, or push-to-talk: the next utterance is the request
    confirm   a sensitive action awaits a spoken yes / no
    followup  just after a spoken reply: answer without the wake word for a few seconds

Friday's own voice reaches the mic when there are speakers instead of headphones (there is no
echo cancellation), so speech that *starts while she is talking* is only checked for the wake
word (barge-in). It never counts as a request, answer or confirmation.

Output follows the event bus: tokens of a voice turn (or of a typed turn, if enabled) are cut into
sentences and spoken while the LLM is still writing. Turns that name a tool domain are held until a
tool really runs, because the agent may retract a reply that claims an action it never took.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import time
from typing import Any

import numpy as np

from friday.audio.wake import match_wake
from friday.config import Settings
from friday.events import EventBus
from friday.orchestrator import Orchestrator
from friday.tts.speaker import Speaker
from friday.tts.text import SentenceChunker

# Said when Friday starts using a tool before she has said anything for this turn.
FILLERS = ("One sec.", "Let me check.", "On it.", "Give me a moment.", "Okay, let me look.")

log = logging.getLogger(__name__)

YES = re.compile(r"^\W*(yes|yeah|yep|yup|sure|ok(ay)?|approve[d]?|confirm(ed)?|do it|go ahead|"
                 r"please do|affirmative|correct)\b", re.I)
NO = re.compile(r"^\W*(no|nope|nah|don'?t|do not|cancel|stop|decline|abort|never ?mind|negative)\b",
                re.I)
# Voice/typed commands handled here, never sent to the LLM.
STOP_LISTENING = re.compile(
    r"^\W*(?:please\W+)?(?:stop listening(?: to me)?|mute(?: yourself| the mic(?:rophone)?)?|"
    r"go to sleep|sleep|turn off (?:the |your )?mic(?:rophone)?|stand ?by|"
    r"(?:you can )?stop listening now|that'?s all(?: for now)?)\W*$", re.I)
START_LISTENING = re.compile(
    r"^\W*(?:please\W+)?(?:start listening|wake up|unmute(?: yourself)?|"
    r"turn on (?:the |your )?mic(?:rophone)?|listen to me)\W*$", re.I)
ECHO_TAIL_S = 0.35   # ignore the room's echo of Friday's last word before listening again


class VoiceService:
    def __init__(self, settings: Settings, bus: EventBus, orch: Orchestrator, *,
                 vad=None, stt=None, speaker: Speaker | None = None, wake_detector=None,
                 mic_factory=None, prefs=None) -> None:
        self.settings = settings
        self.bus = bus
        self.orch = orch
        self.vad = vad
        self.stt = stt
        self.speaker = speaker
        self.wake_detector = wake_detector     # openWakeWord or None (keyword mode)
        self._mic_factory = mic_factory
        self._mic = None
        self.frames: asyncio.Queue[np.ndarray] = asyncio.Queue(maxsize=200)
        self._utterances: asyncio.Queue[tuple[str, np.ndarray]] = asyncio.Queue()
        self._tasks: list[asyncio.Task] = []
        self.ready = False
        self.error: str | None = None
        self.mic_on = True
        self.prefs = prefs
        self.speak_typed = (prefs.get("speak_typed", settings.tts.speak_typed_replies)
                            if prefs else settings.tts.speak_typed_replies)
        self.wake_engine = "none"

        self.mode = "wake"
        self._deadline = 0.0
        self._seg_mode = "wake"         # mode when the current speech segment started
        self._segmenter = None
        self._frame_n = 0
        # output state
        self._spoken_turn: str | None = None
        self._said = False                 # anything spoken yet for the current turn
        self._filler_n = 0
        self._voice_turn: str | None = None  # turn started by voice -> follow-up afterwards
        self._turn_done = False
        self._chunker = SentenceChunker()
        self._hold = False
        self._held = ""
        self._confirm_id: str | None = None
        self._level_n = 0
        self._peak = 0.0                # loudest sample in the current ~10 s window
        self.mic_silent = False         # muted in Windows / unplugged: only digital silence

    # ------------------------------------------------------------------ lifecycle
    def status(self) -> dict[str, Any]:
        s = self.settings
        engine = getattr(self.speaker, "engine", None)
        return {"enabled": s.audio.enabled, "ready": self.ready, "error": self.error,
                "mic_on": self.mic_on, "mode": self.mode, "wake_engine": self.wake_engine,
                "stt_model": s.stt.model, "tts_engine": s.tts.engine if s.tts.enabled else "off",
                "voice": getattr(engine, "voice", None), "speak_typed": self.speak_typed,
                "hotkey": s.audio.push_to_talk_hotkey,
                "input_device": getattr(self._mic, "name", None), "mic_silent": self.mic_silent}

    def _publish_status(self) -> None:
        self.bus.publish("voice.status", **self.status())

    async def start(self) -> None:
        """Load models (CPU, in worker threads), open the mic, start listening."""
        from friday.audio.vad import Segmenter

        cfg = self.settings
        try:
            t0 = time.perf_counter()
            await asyncio.to_thread(self._load)
            log.info("Voice models ready in %.1fs (STT %s, TTS %s, wake %s)",
                     time.perf_counter() - t0, cfg.stt.model, cfg.tts.engine, self.wake_engine)
        except Exception as exc:
            log.exception("Voice disabled")
            self.error = f"Voice unavailable: {exc}"
            self._publish_status()
            return
        self._segmenter = Segmenter(cfg.vad.threshold, cfg.vad.min_silence_ms,
                                    cfg.vad.min_speech_ms, cfg.vad.max_utterance_s)
        if self.speaker:
            self.speaker.on_active = self._on_speaking
            self.speaker.start()
        self.orch.is_speaking = lambda: bool(self.speaker and self.speaker.active)
        self._tasks = [asyncio.create_task(self._frames_loop()),
                       asyncio.create_task(self._utterance_loop()),
                       asyncio.create_task(self._bus_loop())]
        try:
            self._open_mic()
        except Exception as exc:
            log.warning("Microphone unavailable: %s", exc)
            self.error = f"Microphone unavailable: {exc}"
        self._register_hotkey()
        self.ready = True
        self._publish_status()

    def _load(self) -> None:
        """Blocking model loading; real components are built here unless injected (tests)."""
        cfg = self.settings
        if self.vad is None:
            from friday.audio.vad import SileroVAD

            self.vad = SileroVAD()
        if self.stt is None:
            from friday.audio.stt import WhisperSTT

            self.stt = WhisperSTT(cfg.stt, cfg.paths.resolve(cfg.stt.download_dir))
        if cfg.assistant.user_name and hasattr(self.stt, "extra_hotwords"):
            self.stt.extra_hotwords = [cfg.assistant.user_name]  # she should hear your name right
        self.stt.load()
        if self.speaker is None and cfg.tts.enabled:
            from friday.audio.io import Player, resolve_device
            from friday.tts.base import build_engine

            engine = build_engine(cfg)
            engine.load()
            player = Player(resolve_device(cfg.audio.output_device, "output"), self._tts_level)
            self.speaker = Speaker(engine, player)
        self.wake_engine = self._pick_wake_engine()

    def _pick_wake_engine(self) -> str:
        w = self.settings.wakeword
        if self.wake_detector is not None:
            return "openwakeword"
        if w.engine in ("auto", "openwakeword"):
            model = self.settings.paths.resolve(w.model_path)
            if model.is_file():
                try:
                    from friday.audio.wake import OpenWakeWordDetector

                    self.wake_detector = OpenWakeWordDetector(model, w.threshold)
                    return "openwakeword"
                except Exception as exc:
                    log.warning("openWakeWord unavailable (%s); using the keyword spotter", exc)
            elif w.engine == "openwakeword":
                log.warning("No wake-word model at %s; using the keyword spotter", model)
        return "none" if w.engine == "none" else "whisper_keyword"

    def _open_mic(self) -> None:
        if self._mic_factory:
            self._mic = self._mic_factory(self.frames)
        else:
            from friday.audio.io import MicStream, device_name, resolve_device

            dev = resolve_device(self.settings.audio.input_device, "input")
            self._mic = MicStream(dev, asyncio.get_running_loop(), self.frames)
            self._mic.name = device_name(dev, "input")
        self._mic.start()

    def _register_hotkey(self) -> None:
        hotkey = self.settings.audio.push_to_talk_hotkey
        if not hotkey or self._mic_factory:  # no global hooks in tests
            return
        loop = asyncio.get_running_loop()
        try:
            import keyboard

            keyboard.add_hotkey(hotkey, lambda: loop.call_soon_threadsafe(
                lambda: asyncio.ensure_future(self.push_to_talk())))
            self._hotkey = hotkey
        except Exception as exc:
            log.warning("Push-to-talk hotkey %r unavailable: %s", hotkey, exc)

    async def shutdown(self) -> None:
        if getattr(self, "_hotkey", None):
            with contextlib.suppress(Exception):
                import keyboard

                keyboard.remove_hotkey(self._hotkey)
        if self._mic:
            with contextlib.suppress(Exception):
                self._mic.stop()
        for t in self._tasks:
            t.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await t
        if self.speaker:
            await self.speaker.close()

    # ------------------------------------------------------------------ controls (HUD / hotkey)
    def handle_command(self, text: str) -> bool:
        """'Stop listening' / 'start listening' (spoken or typed). True if handled."""
        if not self.ready:
            return False
        if STOP_LISTENING.match(text):
            self.stop_speaking()
            self._to_wake()
            self.set_mic(False)  # mic really closes; nothing reopens it until you do
            self.say("Okay, I've stopped listening. Press the mic button or "
                     f"{self.settings.audio.push_to_talk_hotkey.replace('+', ' ')} when you need me.")
            return True
        if START_LISTENING.match(text) and not self.mic_on:
            self.set_mic(True)
            self.say("I'm listening.")
            return True
        return False

    async def push_to_talk(self) -> None:
        """Toggle: start listening for a request now (interrupting Friday), or cancel.
        With the mic switched off, this switches it back on first."""
        if not self.ready:
            return
        if not self.mic_on:
            self.set_mic(True)
        if self.mode == "command":
            self._to_wake()
            return
        self.stop_speaking()
        if self.orch.busy:
            await self.orch.stop()
        self._listen("command")

    def stop_speaking(self) -> None:
        """Interrupt: no follow-up listening for an answer the user cut off."""
        self._spoken_turn = None
        self._voice_turn = None
        if self.speaker:
            self.speaker.stop()

    def set_mic(self, on: bool) -> None:
        if on == self.mic_on:
            return
        self.mic_on = on
        if self._mic:
            try:
                (self._mic.start if on else self._mic.stop)()  # mic LED really goes off
            except Exception as exc:
                log.warning("Mic toggle failed: %s", exc)
        if not on:
            self._to_wake()
            if self._segmenter:
                self._segmenter.reset()
        self._publish_status()

    def set_speak_typed(self, on: bool) -> None:
        self.speak_typed = on
        if self.prefs:
            self.prefs.set("speak_typed", on)
        self._publish_status()

    def say(self, text: str) -> None:
        if self.speaker and self.ready:
            self.speaker.say(text)

    # ------------------------------------------------------------------ input
    def _listen(self, mode: str, seconds: float | None = None) -> None:
        cfg = self.settings.audio
        self.mode = mode
        self._deadline = time.monotonic() + (seconds or cfg.command_timeout_seconds)
        if mode in ("command", "confirm") and cfg.chimes and self.speaker:
            from friday.audio.io import chime

            self.speaker.play_clip(chime("listen"), 24000)
        if not self.orch.busy or mode == "confirm":
            self.bus.set_state("listening")
        self._publish_status()

    def _to_wake(self) -> None:
        was = self.mode
        self.mode = "wake"
        if was != "wake":
            if self.bus.state == "listening":
                self.bus.set_state("speaking" if self.speaker and self.speaker.active else "idle")
            self._publish_status()

    async def _frames_loop(self) -> None:
        while True:
            frame = await self.frames.get()
            try:
                self.on_frame(frame)
            except Exception:
                log.exception("Voice frame processing failed")

    def on_frame(self, frame: np.ndarray) -> None:
        self._frame_n += 1
        if self._frame_n % 3 == 0 and self.bus.subscriber_count:
            self.bus.publish("audio.level", source="mic",
                             rms=round(float(np.sqrt(np.mean(frame ** 2))), 4))
        if not self.mic_on:
            return
        self._check_silence(frame)
        speaking = bool(self.speaker and self.speaker.active)
        if self.wake_detector is not None and self.mode in ("wake", "followup"):
            w = self.settings.wakeword
            if self.wake_detector.push(frame, w.threshold_while_speaking if speaking else w.threshold):
                self._on_wake_detected()
        r = self._segmenter.push(frame, self.vad(frame))
        if isinstance(r, str) and r == "start":
            self._seg_mode = "wake" if speaking else self.mode
            if self.mode != "wake":
                self._deadline = max(self._deadline, time.monotonic() + 1.0)
        elif isinstance(r, np.ndarray):
            if self._utterances.qsize() >= 3:  # TV / crowd: keep the newest speech only
                self._utterances.get_nowait()
            self._utterances.put_nowait((self._seg_mode, r))
        if self.mode != "wake" and not self._segmenter.active and time.monotonic() > self._deadline:
            if self.mode == "confirm":
                self._confirm_id = None  # the HUD dialog stays open; the orchestrator times out
            self._to_wake()

    SILENCE_WINDOW = 312     # frames (~10 s)
    SILENT_PEAK = 0.0003     # ~10 LSB of 16-bit audio; any real mic's noise floor is above this

    def _check_silence(self, frame: np.ndarray) -> None:
        self._peak = max(self._peak, float(np.abs(frame).max()))
        if self._frame_n % self.SILENCE_WINDOW:
            return
        silent = self._peak < self.SILENT_PEAK
        self._peak = 0.0
        if silent != self.mic_silent:
            self.mic_silent = silent
            if silent:
                log.warning("Microphone delivers only silence: muted in Windows sound settings?")
            self._publish_status()

    def _on_wake_detected(self) -> None:
        self.stop_speaking()
        if self._segmenter:
            self._segmenter.reset()
        asyncio.ensure_future(self._interrupt_and_listen())

    async def _interrupt_and_listen(self) -> None:
        if self.orch.busy:
            await self.orch.stop()
        self._listen("command")

    async def _utterance_loop(self) -> None:
        while True:
            mode, audio = await self._utterances.get()
            try:
                if mode == "wake" and self.wake_engine != "whisper_keyword":
                    continue  # nothing to do with speech we're not listening to
                text = await asyncio.to_thread(self.stt.transcribe, audio)
                log.debug("heard (%s): %r", mode, text)
                await self.on_text(text, mode)
            except Exception:
                log.exception("Speech recognition failed")

    async def on_text(self, text: str, mode: str) -> None:
        if not text:
            return
        woke, rest = match_wake(text)
        addressed = woke or mode in ("command", "followup", "confirm")
        if addressed and self.handle_command(rest if woke else text):
            return
        if mode == "confirm" and self._confirm_id:
            answer = rest if woke else text
            if YES.match(answer) or NO.match(answer):
                cid, self._confirm_id = self._confirm_id, None
                self.orch.resolve_confirmation(cid, bool(YES.match(answer)) and not NO.match(answer))
                self._to_wake()
            elif woke and len(rest.split()) > 3:  # a new request instead of an answer
                await self._submit(rest)
            return
        if mode in ("command", "followup"):
            await self._submit(rest if woke and rest else text)
            return
        if self.wake_engine == "whisper_keyword" and woke:
            self.stop_speaking()  # barge-in
            if len(rest.split()) >= 1 and re.search(r"\w", rest):
                if NO.match(rest) and len(rest.split()) <= 2:  # "Friday, stop."
                    await self.orch.stop()
                    self._to_wake()
                    return
                await self._submit(rest)
            else:
                await self._interrupt_and_listen()

    async def _submit(self, text: str) -> None:
        self.mode = "wake"
        self._publish_status()
        await self.orch.submit_text(text, source="voice")

    # ------------------------------------------------------------------ output
    def _on_speaking(self, active: bool) -> None:
        if active:
            if self.mode not in ("command", "confirm"):
                self.bus.set_state("speaking")
            return
        if self.mode in ("command", "confirm"):
            self.bus.set_state("listening")
        elif self.orch.busy:
            self.bus.set_state("thinking")
        elif not self.mic_on:
            self._voice_turn = None
            self.bus.set_state("idle")
        elif self._voice_turn and self._turn_done:
            self._voice_turn = None
            if self._segmenter:
                self._segmenter.reset()  # drop the echo of the last sentence
            self._listen("followup", self.settings.audio.follow_up_seconds + ECHO_TAIL_S)
        else:
            self.bus.set_state("idle")

    def _tts_level(self, rms: float) -> None:  # Player thread
        self._level_n += 1
        if self._level_n % 2 == 0:
            loop = getattr(self, "_loop", None)
            if loop:
                loop.call_soon_threadsafe(lambda: self.bus.publish(
                    "audio.level", source="tts", rms=round(rms, 4)))

    async def _bus_loop(self) -> None:
        self._loop = asyncio.get_running_loop()
        async with self.bus.subscribe(internal=True) as q:
            while True:
                ev = await q.get()
                try:
                    self.on_event(ev)
                except Exception:
                    log.exception("Voice output failed on %s", ev.get("type"))

    def on_event(self, ev: dict[str, Any]) -> None:
        t, turn = ev["type"], ev.get("turn")
        sp = self.speaker
        if sp is None:
            return
        if t == "transcript" and ev.get("role") == "user":
            self.stop_speaking()  # a new request interrupts the previous answer
            voice = ev.get("source") == "voice"
            self._spoken_turn = turn if (voice or self.speak_typed) else None
            self._voice_turn = turn if voice else None
            self._turn_done = False
            self._chunker, self._hold, self._held = SentenceChunker(), False, ""
            self._said = False
            if self.mode == "followup":
                self._to_wake()
            return
        if turn is None or turn != self._spoken_turn:
            if t == "reminder":
                self.say(f"Timer done: {ev['text']}." if ev.get("kind") == "timer"
                         else f"Reminder: {ev['text']}.")
            elif t == "confirm.request" and self._voice_turn:
                self._ask_confirmation(ev)
            elif t == "confirm.closed" and ev.get("id") == self._confirm_id:
                self._confirm_id = None
                self._to_wake()
            return
        match t:
            case "llm.start":
                self._hold = bool(ev.get("tool_domain"))
            case "llm.token":
                if self._hold:
                    self._held += ev["text"]
                else:
                    self._say_all(self._chunker.feed(ev["text"]))
            case "tool.call":
                if self._hold:
                    self._hold = False
                    self._say_all(self._chunker.feed(self._held))
                    self._held = ""
                if not self._said:  # like a person: acknowledge before going quiet to work
                    self._filler_n += 1
                    self._say_all([FILLERS[self._filler_n % len(FILLERS)]])
            case "llm.retract":
                if not self._hold:
                    sp.stop()
                self._chunker, self._held = SentenceChunker(), ""
            case "transcript":  # assistant, final
                if self._hold:
                    self._say_all(self._chunker.feed(ev["text"]))
                self._say_all(self._chunker.flush())
                self._turn_done = True
                self._spoken_turn = None
                if not sp.active:
                    self._on_speaking(False)
            case "llm.cancelled":
                self.stop_speaking()
                self._voice_turn = None
            case "error":
                self._say_all([ev.get("message", "Something went wrong.")])
                self._turn_done = True

    def _say_all(self, sentences: list[str]) -> None:
        for s in sentences:
            self._said = self._said or bool(s.strip())
            self.speaker.say(s)

    def _ask_confirmation(self, ev: dict[str, Any]) -> None:
        self._confirm_id = ev["id"]
        self._say_all([f"Before I do that: {ev['summary']}.", "Should I go ahead? Say yes or no."])
        self._listen("confirm", float(self.settings.agent.confirm_timeout_s))
