"""Voice pipeline: segmentation, wake word, sentence chunking, speech output and the listening
modes, driven end to end through the real orchestrator/agent with fake audio components."""

import asyncio

import numpy as np
import pytest

from friday.audio.vad import FRAME, Segmenter
from friday.audio.wake import match_wake
from friday.tts.speaker import Speaker
from friday.tts.text import SentenceChunker, speakable
from friday.voice import VoiceService
from tests.fakes import FakeLLM, tool_call
from tests.test_agent import make_orch

# ---------------------------------------------------------------- pure units


def test_segmenter_utterances_preroll_and_noise():
    seg = Segmenter(threshold=0.5, min_silence_ms=96, min_speech_ms=64, preroll_ms=64)
    f = np.ones(FRAME, np.float32)
    out = [seg.push(f * 0.1, 0.0) for _ in range(5)]
    assert out == [None] * 5
    assert seg.push(f, 0.9) == "start"
    for _ in range(4):
        assert seg.push(f, 0.9) is None
    assert seg.push(f * 0, 0.1) is None and seg.push(f * 0, 0.1) is None
    audio = seg.push(f * 0, 0.1)  # 3 silent frames = 96 ms -> end
    assert isinstance(audio, np.ndarray)
    assert len(audio) == FRAME * (2 + 5 + 3)  # 2 pre-roll + speech + trailing silence
    # A click: speech too short -> "cancel"
    assert seg.push(f, 0.9) == "start"
    assert [seg.push(f * 0, 0) for _ in range(3)][-1] == "cancel"


@pytest.mark.parametrize("text,woke,rest", [
    ("Friday, what's on tomorrow?", True, "what's on tomorrow?"),
    ("Hey Friday.", True, ""),
    ("OK Friday set a timer for ten minutes", True, "set a timer for ten minutes"),
    ("What's the weather like, Friday?", True, "What's the weather like?"),
    ("Is the meeting on Friday?", False, ""),
    ("I'll see you Friday then", False, ""),
    ("Fridays are the best", False, ""),
])
def test_wake_phrases(text, woke, rest):
    assert match_wake(text) == (woke, rest)


def test_chunker_streams_sentences_and_skips_filler():
    c = SentenceChunker()
    out = []
    for tok in ["Sure", ". Your meeting with Dr. ", "Ahmed is at 9 a.m. tomorrow", "! It's on **Zoom**",
                " (https://zoom.us/j/123).", " Let me know if you need anything else!"]:
        out += c.feed(tok)
    out += c.flush()
    assert out == ["Sure.", "Your meeting with Dr. Ahmed is at 9 a.m. tomorrow!",
                   "It's on Zoom (zoom.us)."]


def test_chunker_keeps_a_bare_number_answer_and_list_items():
    c = SentenceChunker()
    out = c.feed("4. Why do you ask? ") + c.feed("Your list:\n1. Buy milk.\n2. Eggs.") + c.flush()
    assert out == ["4. Why do you ask?", "Your list:", "1. Buy milk.", "2. Eggs."]
    assert c.feed("Need help with something else?") + c.flush() == []


def test_chunker_cuts_a_long_first_clause_at_a_comma():
    c = SentenceChunker()
    out = c.feed("Tomorrow looks busy for you, with a design review in the morning, then lunch "
                 "with Sara and the dentist")
    assert out and out[0].endswith("morning,")
    assert speakable("- item one 😀 & 20°C") == "item one and 20 degrees Celsius"


# ---------------------------------------------------------------- fakes


class FakeEngine:
    name = "fake"
    voice = "test"
    sample_rate = 1000

    def load(self):
        pass

    def synthesize(self, text):
        return np.full(50, 0.1, np.float32)  # 50 ms


class FakeOut:
    def __init__(self):
        self.stopped = 0
        self.plays = 0
        self._stop = False

    def play(self, audio, rate):
        import time

        self._stop = False
        self.plays += 1
        end = time.monotonic() + len(audio) / rate
        while time.monotonic() < end:
            if self._stop:
                return False
            time.sleep(0.005)
        return True

    def stop(self):
        self._stop = True
        self.stopped += 1

    def close(self):
        pass


class FakeMic:
    def __init__(self, q):
        pass

    def start(self):
        pass

    def stop(self):
        pass


class FakeSTT:
    """Utterances are constant-amplitude frames; the amplitude picks the transcript."""

    def __init__(self):
        self.lines: dict[float, str] = {}

    def load(self):
        pass

    def transcribe(self, audio):
        return self.lines.get(round(float(np.abs(audio).max()), 2), "")


def vad(frame):
    return 1.0 if np.abs(frame).max() > 0.01 else 0.0


@pytest.fixture
async def rig(settings, memory):
    settings.vad.min_silence_ms = 96
    settings.vad.min_speech_ms = 64
    settings.audio.chimes = False
    llm = FakeLLM()
    orch, bus = make_orch(settings, llm, memory)
    stt = FakeSTT()
    speaker = Speaker(FakeEngine(), FakeOut())
    v = VoiceService(settings, bus, orch, vad=vad, stt=stt, speaker=speaker,
                     mic_factory=FakeMic)
    v.wake_engine = "whisper_keyword"
    await v.start()
    v.wake_engine = "whisper_keyword"
    events: list[dict] = []

    async def record():
        async with bus.subscribe() as q:
            while True:
                events.append(await q.get())

    rec = asyncio.create_task(record())
    await asyncio.sleep(0)

    class Rig:
        pass

    r = Rig()
    r.v, r.llm, r.stt, r.speaker, r.bus, r.orch, r.events, r.memory = (
        v, llm, stt, speaker, bus, orch, events, memory)

    async def utter(text: str, amp: float):
        stt.lines[amp] = text
        for _ in range(6):
            v.on_frame(np.full(FRAME, amp, np.float32))
        for _ in range(4):
            v.on_frame(np.zeros(FRAME, np.float32))
        await asyncio.sleep(0.05)

    async def settle(cond, timeout=3.0):
        async with asyncio.timeout(timeout):
            while not cond():
                await asyncio.sleep(0.01)

    r.utter, r.settle = utter, settle
    yield r
    rec.cancel()
    await v.shutdown()
    await orch.shutdown()


def users(events):
    return [e["text"] for e in events if e["type"] == "transcript" and e["role"] == "user"]


# ---------------------------------------------------------------- end to end


async def test_one_breath_request_is_spoken_then_follow_up_needs_no_wake_word(rig):
    rig.llm.queue("It's three o'clock. Anything else?", "Tomorrow is Sunday.")
    await rig.utter("the meeting is on Friday", 0.21)          # not addressed to her
    await rig.utter("Friday, what time is it?", 0.31)
    await rig.settle(lambda: rig.v.mode == "followup")
    assert users(rig.events) == ["what time is it?"]
    assert rig.speaker.spoken[-2:] == ["It's three o'clock.", "Anything else?"]
    assert rig.bus.state == "listening"
    await rig.utter("and tomorrow?", 0.41)                       # no "Friday" needed now
    await rig.settle(lambda: len(users(rig.events)) == 2)
    assert users(rig.events)[-1] == "and tomorrow?"


async def test_name_alone_then_request_and_timeout(rig):
    rig.llm.queue("Done.")
    await rig.utter("Hey Friday.", 0.31)
    assert rig.v.mode == "command" and rig.bus.state == "listening"
    await rig.utter("add milk to my list", 0.32)
    await rig.settle(lambda: users(rig.events) == ["add milk to my list"])
    rig.v._to_wake()
    await rig.utter("Friday", 0.33)
    rig.v._deadline = 0  # command window expires with no speech
    rig.v.on_frame(np.zeros(FRAME, np.float32))
    assert rig.v.mode == "wake"


async def test_own_voice_is_never_a_request_but_wake_word_barges_in(rig):
    class Slow(FakeEngine):
        def synthesize(self, text):
            return np.full(400, 0.1, np.float32)  # 0.4 s per sentence

    rig.speaker.engine = Slow()
    rig.llm.queue("First sentence. Second sentence. Third sentence.")
    await rig.utter("Friday, tell me a story", 0.31)
    await rig.settle(lambda: rig.speaker.active)
    rig.v.mode = "followup"  # even in a listening mode, speech that starts while she talks ...
    await rig.utter("first sentence", 0.51)                      # ... (her echo) is ignored
    assert users(rig.events) == ["tell me a story"]
    await rig.utter("Friday, stop.", 0.52)                       # barge-in
    await rig.settle(lambda: not rig.speaker.active)
    assert rig.speaker.out.stopped >= 1
    assert "Third sentence." not in rig.speaker.spoken


async def test_tool_domain_reply_is_held_so_a_retracted_claim_is_never_spoken(rig):
    from friday.organizer.scheduler import ReminderScheduler
    from friday.organizer.store import OrganizerStore
    from friday.organizer.tools import register_organizer_tools

    org = OrganizerStore(rig.memory.engine)
    register_organizer_tools(rig.orch.agent.tools, org, ReminderScheduler(org, rig.bus))
    rig.llm.queue("I've added it to your tasks.", tool_call("task_add", title="buy milk"),
                  "Added buy milk.")
    await rig.utter("Friday, add buy milk to my tasks", 0.31)
    await rig.settle(lambda: rig.v.mode == "followup")
    types = [e["type"] for e in rig.events]
    assert "llm.retract" in types
    assert "I've added it to your tasks." not in rig.speaker.spoken
    assert rig.speaker.spoken[-1] == "Added buy milk."


async def test_sensitive_action_asks_by_voice_and_needs_a_clear_yes(rig):
    f, _ = await rig.memory.add_fact("The user likes cats", "preference")
    rig.llm.queue(tool_call("forget", memory_id=f.id), "Forgotten.")
    await rig.utter("Friday, forget that I like cats", 0.31)
    await rig.settle(lambda: rig.v.mode == "confirm" and not rig.speaker.active)
    assert any("Forget" in s for s in rig.speaker.spoken)
    await rig.utter("hmm maybe", 0.61)                           # not an answer: still waiting
    assert rig.v.mode == "confirm" and await rig.memory.list_facts()
    await rig.utter("yes, go ahead", 0.62)
    await rig.settle(lambda: rig.speaker.spoken[-1:] == ["Forgotten."])
    assert await rig.memory.list_facts() == []


async def test_typed_turns_are_silent_unless_enabled_and_reminders_are_spoken(rig):
    rig.llm.queue("Typed answer.", "Spoken typed answer.")
    await (await rig.orch.submit_text("hello"))
    await asyncio.sleep(0.1)
    assert "Typed answer." not in rig.speaker.spoken
    rig.v.set_speak_typed(True)
    await (await rig.orch.submit_text("hello again"))
    await rig.settle(lambda: "Spoken typed answer." in rig.speaker.spoken)
    assert rig.v.mode == "wake"  # follow-up listening is for voice turns only
    rig.bus.publish("reminder", id=1, kind="timer", text="pasta", missed=False, due_at="")
    await rig.settle(lambda: "Timer done: pasta." in rig.speaker.spoken)


async def test_mic_off_ignores_speech(rig):
    rig.v.set_mic(False)
    await rig.utter("Friday, are you there?", 0.31)
    assert users(rig.events) == []
    assert rig.v.status()["mic_on"] is False


async def test_a_muted_mic_is_reported(rig):
    for _ in range(rig.v.SILENCE_WINDOW * 2):
        rig.v.on_frame(np.full(FRAME, 0.00003, np.float32))  # 1 LSB: Windows mute
    assert rig.v.status()["mic_silent"] is True
    for _ in range(rig.v.SILENCE_WINDOW):
        rig.v.on_frame(np.full(FRAME, 0.002, np.float32))     # room noise
    assert rig.v.status()["mic_silent"] is False


@pytest.mark.parametrize("phrase", ["Friday, stop listening.", "Friday, go to sleep",
                                    "Hey Friday, mute yourself"])
async def test_stop_listening_closes_the_mic_and_nothing_reopens_it(rig, phrase):
    rig.llm.queue("Here you go.")
    await rig.utter("Friday, what's up?", 0.31)
    await rig.settle(lambda: rig.v.mode == "followup")
    await rig.utter(phrase, 0.71)
    await rig.settle(lambda: not rig.speaker.active)
    assert rig.v.mic_on is False and rig.v.mode == "wake" and rig.bus.state == "idle"
    assert users(rig.events) == ["what's up?"]            # never sent to the LLM
    assert "stopped listening" in rig.speaker.spoken[-1]
    await rig.utter("Friday, are you there?", 0.72)       # ignored while muted
    assert users(rig.events) == ["what's up?"]
    await rig.v.push_to_talk()                             # hotkey / mic button: back on
    assert rig.v.mic_on and rig.v.mode == "command"


async def test_typed_stop_and_start_listening(rig):
    assert rig.v.handle_command("stop listening") and not rig.v.mic_on
    assert rig.v.handle_command("Start listening") and rig.v.mic_on
    assert not rig.v.handle_command("stop listening to the radio and play jazz")
