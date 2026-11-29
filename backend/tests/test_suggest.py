"""Friday's own suggestions: generated from context, de-duplicated, capped per day, actionable."""

import json

from fastapi.testclient import TestClient

from friday.brain.gate import LLMGate
from friday.events import EventBus
from friday.reflection.engine import ReflectionEngine
from friday.reflection.suggest import SuggestionEngine
from tests.fakes import FakeEmbedder, FakeLLM

IDEAS = {"suggestions": [
    {"title": "Block focus time for the deck", "body": "Your afternoon is free.", "action": "Block 2-4pm for the deck"},
    {"title": "Reply to Sara", "body": "She asked yesterday.", "action": "Draft a reply to Sara"},
]}


async def test_suggestions_are_saved_published_and_capped(memory):
    llm = FakeLLM()
    bus = EventBus()
    eng = SuggestionEngine(llm, memory, LLMGate(), bus, ReflectionEngine(llm, memory, LLMGate(), bus), "some")
    eng.about_user = "About the user: works as Designer."
    llm.queue(json.dumps(IDEAS))
    async with bus.subscribe() as q:
        saved = await eng.suggest()
        events = [q.get_nowait() for _ in range(q.qsize())]
    assert [s.title for s in saved] == ["Block focus time for the deck", "Reply to Sara"]
    assert saved[0].action == "Block 2-4pm for the deck"
    assert [e["title"] for e in events if e["type"] == "suggestion"] == [s.title for s in saved]
    prompt = llm.calls[0]["messages"][0]["content"]
    assert "works as Designer" in prompt and llm.calls[0]["format"]["required"] == ["suggestions"]
    llm.queue(json.dumps(IDEAS))
    assert await eng.suggest() == []              # same titles again: skipped
    llm.queue(json.dumps({"suggestions": [{"title": "Something new", "body": "b", "action": "a"}]}))
    assert len(await eng.suggest()) == 1          # third of the day
    llm.queue(json.dumps({"suggestions": [{"title": "One more", "body": "b", "action": "a"}]}))
    assert await eng.suggest() == []              # "some" = 3 per day: cap reached
    assert (await eng.current())[0].title == "Something new"


def test_suggestions_api(settings):
    from friday.main import create_app
    llm = FakeLLM()
    app = create_app(settings, llm=llm, embedder=FakeEmbedder(), background=False)
    with TestClient(app) as c:
        llm.queue(json.dumps(IDEAS))
        made = c.post("/api/suggestions/refresh").json()
        assert [m["action"] for m in made] == ["Block 2-4pm for the deck", "Draft a reply to Sara"]
        assert len(c.get("/api/suggestions").json()) == 2
        c.post(f"/api/insights/{made[0]['id']}/dismiss")
        assert [s["title"] for s in c.get("/api/suggestions").json()] == ["Reply to Sara"]
