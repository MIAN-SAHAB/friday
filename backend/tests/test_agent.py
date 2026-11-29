import asyncio

from friday.brain.agent import Agent
from friday.brain.gate import LLMGate
from friday.brain.llm_client import Chunk
from friday.config import Settings
from friday.events import EventBus
from friday.memory.extractor import FactExtractor
from friday.memory.store import MemoryStore
from friday.orchestrator import Orchestrator
from friday.reflection.engine import ReflectionEngine
from friday.tools.builtin_memory import register_memory_tools
from friday.tools.registry import ToolRegistry
from tests.fakes import FakeLLM, tool_call


def make_agent(settings: Settings, llm: FakeLLM, memory: MemoryStore) -> Agent:
    tools = ToolRegistry()
    register_memory_tools(tools, memory)
    return Agent(settings, llm, memory, tools)


async def run(agent: Agent, text: str, **kw) -> list[dict]:
    return [ev async for ev in agent.run(text, "s1", **kw)]


async def test_plain_reply_streams_and_persists(settings, llm, memory):
    llm.queue([Chunk(content="Hello "), Chunk(content="there.")])
    events = await run(make_agent(settings, llm, memory), "hi")
    assert [e["text"] for e in events if e["type"] == "token"] == ["Hello ", "there."]
    assert events[-1] == {**events[-1], "type": "done", "text": "Hello there.", "think": False}
    assert [t.role for t in await memory.recent_turns("s1")] == ["user", "assistant"]


async def test_memory_is_injected_into_system_prompt(settings, llm, memory):
    await memory.add_fact("The user's favourite food is biryani", "preference")
    await memory.add_fact("The user is allergic to peanuts", "personal", pinned=True)
    await run(make_agent(settings, llm, memory), "what is the user's favourite food")
    msgs = llm.calls[0]["messages"]
    user = msgs[-1]["content"]
    assert "biryani" in user and "allergic to peanuts" in user  # relevant + pinned
    assert "biryani" not in msgs[0]["content"]  # system prompt stays static (KV cache)


async def test_system_prompt_is_stable_and_history_is_clean(settings, llm, memory):
    agent = make_agent(settings, llm, memory)
    await run(agent, "first question")
    await memory.add_fact("The user collects vinyl records", "habit")
    await run(agent, "second question about vinyl records")
    first, second = llm.calls[0]["messages"], llm.calls[1]["messages"]
    assert first[0] == second[0]                      # identical prefix
    assert second[1] == {"role": "user", "content": "first question"}  # no context in history


async def test_tool_loop_remember(settings, llm, memory):
    llm.queue(tool_call("remember", fact="The user's dog is called Bolt", category="personal"),
              "Got it, I'll remember Bolt.")
    events = await run(make_agent(settings, llm, memory), "remember my dog is called Bolt")
    kinds = [e["type"] for e in events]
    assert kinds.index("tool_call") < kinds.index("tool_result") < kinds.index("done")
    assert "Saved memory" in next(e for e in events if e["type"] == "tool_result")["output"]
    assert (await memory.list_facts())[0].content == "The user's dog is called Bolt"
    second_call_msgs = llm.calls[1]["messages"]
    assert second_call_msgs[-1]["role"] == "tool" and second_call_msgs[-2]["tool_calls"]


async def test_sensitive_tool_denied(settings, llm, memory):
    f, _ = await memory.add_fact("The user likes cats", "preference")
    llm.queue(tool_call("forget", memory_id=f.id), "Okay, I kept it.")

    async def deny(*_):
        return False

    events = await run(make_agent(settings, llm, memory), "forget that I like cats",
                       confirm=deny)
    result = next(e for e in events if e["type"] == "tool_result")
    assert result["denied"] and len(await memory.list_facts()) == 1


async def test_tool_rounds_are_capped(settings, llm, memory):
    # Different arguments each time (identical repeats are stopped earlier by the repeat guard).
    llm.queue(*[tool_call("recall", query=f"thing {i}") for i in range(10)])
    events = await run(make_agent(settings, llm, memory), "loop forever")
    assert sum(e["type"] == "tool_call" for e in events) == settings.agent.max_tool_rounds
    assert llm.calls[-1]["tools"] is None  # final round forces an answer


async def test_think_flag_follows_router(settings, llm, memory):
    await run(make_agent(settings, llm, memory), "should I take the job offer or stay?")
    assert llm.calls[0]["think"] is True


# ------------------------------------------------------------------ orchestrator
async def collect_bus(bus: EventBus, coro) -> list[dict]:
    out = []
    async with bus.subscribe() as q:
        await coro
        while not q.empty():
            out.append(q.get_nowait())
    return out


def make_orch(settings, llm, memory):
    bus = EventBus()
    agent = make_agent(settings, llm, memory)
    return Orchestrator(settings, bus, agent, memory, FactExtractor(llm, memory), LLMGate()), bus


async def test_orchestrator_event_flow(settings, llm, memory):
    orch, bus = make_orch(settings, llm, memory)
    llm.queue("Sure thing.")

    async def go():
        await (await orch.submit_text("hello"))

    types = [e["type"] for e in await collect_bus(bus, go())]
    assert types[:2] == ["transcript", "state"]
    assert "llm.token" in types and types[-1] == "state"
    assert types.count("transcript") == 2


async def test_orchestrator_confirmation_roundtrip(settings, llm, memory):
    f, _ = await memory.add_fact("The user likes cats", "preference")
    orch, bus = make_orch(settings, llm, memory)
    llm.queue(tool_call("forget", memory_id=f.id), "Done, forgotten.")
    async with bus.subscribe() as q:
        task = await orch.submit_text("forget that I like cats")
        while True:
            ev = await asyncio.wait_for(q.get(), 5)
            if ev["type"] == "confirm.request":
                assert ev["summary"] == "Forget: “The user likes cats”"
                assert orch.resolve_confirmation(ev["id"], True)
                break
        await task
    assert await memory.list_facts() == []


async def test_orchestrator_stop_cancels(settings, memory):
    class SlowLLM(FakeLLM):
        async def chat_stream(self, *a, **k):
            yield Chunk(content="thinking about it...")
            await asyncio.sleep(10)
            yield Chunk(done=True)

    orch, bus = make_orch(settings, SlowLLM(), memory)
    task = await orch.submit_text("long question")
    await asyncio.sleep(0.05)
    await orch.stop()
    assert task.cancelled() and bus.state == "idle"


async def test_explicit_remember_without_tool_call_triggers_extraction(settings, llm, memory):
    orch, _ = make_orch(settings, llm, memory)
    llm.queue("Got it, I'll remember that.",  # model claims it but calls no tool
              '{"facts": [{"content": "The user likes their coffee black", '
              '"category": "preference", "confidence": 0.7}]}')
    await (await orch.submit_text("Remember that I like my coffee black."))
    for _ in range(50):
        if await memory.list_facts():
            break
        await asyncio.sleep(0.02)
    facts = await memory.list_facts()
    assert [f.content for f in facts] == ["The user likes their coffee black"]
    assert facts[0].source == "user" and facts[0].confidence >= 0.95  # explicit = trusted
    explicit_prompt = llm.calls[-1]["messages"][0]["content"]
    assert "explicitly asked" in explicit_prompt


def test_filter_episodes_drops_retries_and_duplicates():
    from friday.brain.agent import filter_episodes
    eps = [("t1", "User: Forget my test code word.\nFriday: I can't find that."),
           ("t2", "User: Forget my test code word.\nFriday: I can't find that."),
           ("t3", "User: What's my code word?\nFriday: Pineapple."),
           ("t4", "User: What's my code word?\nFriday: Pineapple.")]
    assert filter_episodes("forget my test code word", eps) == [eps[2]]


def test_prompt_lists_only_real_abilities():
    from friday.brain.prompts import build_system_prompt
    p = build_system_prompt(name="Friday", tool_names=["remember", "recall"])
    assert "CANNOT" in p and "calendar" in p.split("CANNOT")[1]
    p2 = build_system_prompt(name="Friday", tool_names=["remember", "calendar_list_events"])
    assert "calendar" not in p2.split("CANNOT")[1]


async def test_extraction_runs_after_n_turns(settings, llm, memory):
    settings.memory.extract_after_turns = 2
    orch, bus = make_orch(settings, llm, memory)
    llm.queue("a", "b", '{"facts": [{"content": "The user is training for a 10k run", '
                        '"category": "habit", "confidence": 0.9}]}')
    await (await orch.submit_text("I'm training for a 10k"))
    await (await orch.submit_text("running every morning"))
    for _ in range(50):
        if await memory.list_facts():
            break
        await asyncio.sleep(0.02)
    assert (await memory.list_facts())[0].content == "The user is training for a 10k run"


# ------------------------------------------------------------------ reflection
async def test_reflection_generates_and_skips_when_unchanged(settings, llm, memory):
    await memory.add_turn("s", "user", "I keep skipping lunch on busy days")
    bus = EventBus()
    engine = ReflectionEngine(llm, memory, LLMGate(), bus)
    # Prose answer from the thinking pass -> falls back to a constrained JSON pass.
    llm.queue("You skip lunch when busy; block 30 minutes.",
              '{"insights": [{"kind": "pattern", "title": "Skipped lunches", '
              '"body": "You skip lunch on busy days. Block 30 minutes at 1pm."}]}')
    saved = await engine.reflect()
    assert [i.title for i in saved] == ["Skipped lunches"]
    assert llm.calls[0]["think"] is True and llm.calls[1]["format"] is not None
    assert await engine.reflect() == []  # nothing new since last run
    # JSON straight from the thinking pass -> single call; providers feed the prompt.
    engine.add_provider("calendar", lambda: _const("3 meetings today"))
    n = len(llm.calls)
    llm.queue('{"insights": [{"kind": "risk", "title": "Packed day", "body": "You have 3 meetings."}]}')
    assert [i.title for i in await engine.reflect()] == ["Packed day"]
    assert len(llm.calls) == n + 1
    assert "3 meetings today" in llm.calls[-1]["messages"][0]["content"]


async def _const(s: str) -> str:
    return s


async def test_gate_skips_background_work_while_user_active():
    gate = LLMGate()
    gate.touch()

    async def job():
        return "ran"

    assert await gate.run_when_idle(60, job) is None
    assert await gate.run_when_idle(0, job) == "ran"


# ------------------------------------------------------------------ Phase 4 safeguards
def test_clean_reply_strips_markdown_and_filler():
    from friday.brain.prompts import clean_reply
    assert clean_reply("It's at **3 PM**. Let me know if you need anything else!") == "It's at 3 PM."
    assert clean_reply("Let me know if you need anything else.") == \
        "Let me know if you need anything else."  # never return an empty reply


async def test_fake_action_is_retracted_and_retried(settings, llm, memory, embedder):
    from friday.organizer.scheduler import ReminderScheduler
    from friday.organizer.store import OrganizerStore
    from friday.organizer.tools import register_organizer_tools

    org = OrganizerStore(memory.engine)
    tools = ToolRegistry()
    register_memory_tools(tools, memory)
    register_organizer_tools(tools, org, ReminderScheduler(org, EventBus()))
    agent = Agent(settings, llm, memory, tools)
    llm.queue("I've added it to your list.",                          # claims, no tool
              tool_call("task_add", title="buy milk"), "Added buy milk.")
    events = [e async for e in agent.run("add buy milk to my to-do list", "s")]
    kinds = [e["type"] for e in events]
    assert "retract" in kinds and kinds.index("retract") < kinds.index("tool_call")
    assert [t.title for t in await org.list_tasks()] == ["buy milk"]
    assert any("nothing actually happened" in m["content"] for m in llm.calls[1]["messages"])


async def test_history_replays_tool_calls(settings, llm, memory):
    agent = make_agent(settings, llm, memory)
    llm.queue(tool_call("remember", fact="The user likes tea"), "Noted.")
    await run(agent, "remember I like tea")
    await run(agent, "thanks")
    msgs = llm.calls[-1]["messages"]
    replay = [m for m in msgs if m.get("tool_calls")]
    assert replay and replay[0]["tool_calls"][0]["function"]["name"] == "remember"
    assert any(m["role"] == "tool" and m["content"] == "done" for m in msgs)


def test_refusals_and_long_questions_count_as_fake_when_a_tool_was_needed(settings, llm, memory):
    agent = make_agent(settings, llm, memory)
    agent.router.last_hits = {"core"}
    assert agent._looks_fake(
        "The app is not a widely recognized tool, so I cannot provide details without more "
        "context. What would you like me to do?", [])
    assert agent._looks_fake("Sure, it is a big project. " * 10 + "Anything else?", [])
    assert not agent._looks_fake("Which folder do you mean?", [])            # real clarification
    assert not agent._looks_fake("I cannot provide that.", [{"name": "remember"}])  # tool ran


async def test_tool_domain_turns_get_no_old_episodes(settings, llm, memory, monkeypatch):
    agent = make_agent(settings, llm, memory)
    old = ("2026-11-28", "User: Read and understand this application\n"
                         "Friday: The Answer Well Less app is not a recognized tool.")

    async def episodes(text, k=3, max_distance=0.55):
        return [old]
    monkeypatch.setattr(memory, "search_episodes", episodes)
    q = "Read and understand this application, then tell me what it does"  # near-repeat
    agent.router.last_hits = set()
    assert "Answer Well Less" in (await agent.build_messages(q, "s", False))[-1]["content"]
    agent.router.last_hits = {"core"}  # a tool domain matched: answers must come from tools
    assert "Answer Well Less" not in (await agent.build_messages(q, "s", False))[-1]["content"]
