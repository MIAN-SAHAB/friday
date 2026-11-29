"""Chat history: turns persist, list/reopen/new/delete, and the last chat resumes on restart."""

from fastapi.testclient import TestClient

from friday.brain.llm_client import Chunk
from friday.main import create_app
from tests.fakes import FakeEmbedder, FakeLLM


class ChatLLM(FakeLLM):
    """Background fact extraction (JSON-format calls) gets an empty answer instead of racing
    the conversation for the scripted replies."""

    async def chat_stream(self, messages, *, tools=None, think=False, format=None):
        if format is not None:
            yield Chunk(content='{"facts": []}')
            yield Chunk(done=True, stats={})
            return
        async for c in super().chat_stream(messages, tools=tools, think=think):
            yield c


def _app(settings, llm):
    return create_app(settings, llm=llm, embedder=FakeEmbedder(), background=False)


def _chat(c: TestClient, llm: FakeLLM, text: str, reply: str) -> None:
    llm.queue(reply)
    assert c.post("/api/chat", json={"text": text}).json()["reply"] == reply


def test_history_list_reopen_new_delete(settings):
    llm = ChatLLM()
    with TestClient(_app(settings, llm)) as c:
        _chat(c, llm, "hello   there\nFriday", "Hi!")
        first = c.get("/api/chats").json()
        sid = first["current"]
        assert first["chats"][0] == {**first["chats"][0], "id": sid, "title": "hello there Friday",
                                     "turns": 2}
        turns = c.get(f"/api/chats/{sid}").json()["turns"]
        assert [(t["role"], t["text"]) for t in turns] == [("user", "hello   there\nFriday"),
                                                           ("assistant", "Hi!")]
        assert turns[0]["at"].endswith("+00:00")

        new = c.post("/api/chats/new").json()["current"]
        assert new != sid
        _chat(c, llm, "second chat", "Sure.")
        chats = c.get("/api/chats").json()["chats"]
        assert [x["id"] for x in chats] == [new, sid]  # newest first

        assert c.post(f"/api/chats/{sid}/resume").json()["current"] == sid
        assert c.post("/api/chats/nope/resume").status_code == 404

        # Deleting the open chat starts a fresh one; learned facts are untouched.
        out = c.delete(f"/api/chats/{sid}").json()
        assert out["deleted"] == 2 and out["current"] not in (sid, new)
        assert [x["id"] for x in c.get("/api/chats").json()["chats"]] == [new]
        assert c.delete(f"/api/chats/{sid}").status_code == 404


def test_recent_chat_resumes_after_restart(settings):
    llm = ChatLLM()
    with TestClient(_app(settings, llm)) as c:
        _chat(c, llm, "remember-less chat", "Okay.")
        sid = c.get("/api/chats").json()["current"]
    with TestClient(_app(settings, FakeLLM())) as c:
        assert c.get("/api/chats").json()["current"] == sid
        with c.websocket_connect("/ws") as ws:
            assert ws.receive_json()["session_id"] == sid


def test_stale_chat_does_not_resume(settings):
    settings.agent.session_idle_minutes = 0
    llm = ChatLLM()
    with TestClient(_app(settings, llm)) as c:
        _chat(c, llm, "old chat", "Okay.")
        sid = c.get("/api/chats").json()["current"]
    with TestClient(_app(settings, FakeLLM())) as c:
        assert c.get("/api/chats").json()["current"] != sid
