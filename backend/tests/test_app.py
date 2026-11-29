import pytest
from fastapi.testclient import TestClient

from friday.events import EventBus
from friday.main import create_app
from tests.fakes import FakeEmbedder, FakeLLM


@pytest.fixture
def fake_llm() -> FakeLLM:
    return FakeLLM()


@pytest.fixture
def client(settings, fake_llm):
    app = create_app(settings, llm=fake_llm, embedder=FakeEmbedder(), background=False)
    with TestClient(app) as c:
        yield c


def test_health_degrades_without_ollama(client: TestClient):
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["ollama"]["reachable"] is False
    assert body["calendar"]["credentials_present"] is False and body["calendar"]["connected"] is False
    assert {"remember", "recall", "forget", "get_current_datetime"} <= set(body["tools"])


def test_resources(client: TestClient):
    body = client.get("/api/resources").json()
    assert body["ram_total_mb"] > 0
    assert "gpu" in body  # None on machines without NVIDIA


def _until(ws, type_: str) -> dict:
    for _ in range(100):
        ev = ws.receive_json()
        if ev["type"] == type_:
            return ev
    raise AssertionError(f"no {type_} event")


def test_websocket_hello_and_state(client: TestClient):
    with client.websocket_connect("/ws") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "hello" and hello["state"] == "idle"
        ws.send_json({"type": "ping"})
        assert _until(ws, "pong")
        client.app.state.bus.set_state("listening")
        assert _until(ws, "state")["state"] == "listening"


def test_websocket_chat_roundtrip(client: TestClient, fake_llm: FakeLLM):
    fake_llm.queue("Hi! I'm Friday.")
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "ui.text_input", "text": "hello"})
        assert _until(ws, "transcript")["role"] == "user"
        assert _until(ws, "llm.token")["text"] == "Hi! I'm Friday."
        final = _until(ws, "transcript")
        assert final["role"] == "assistant" and final["text"] == "Hi! I'm Friday."


def test_websocket_survives_malformed_frame(client: TestClient):
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_text("{not json")
        ws.send_json({"type": "ping"})
        assert _until(ws, "pong")


def test_memory_crud_api(client: TestClient):
    r = client.post("/api/memory/facts", json={"content": "The user drinks chai", "category": "preference"})
    assert r.status_code == 201
    fid = r.json()["id"]
    assert client.patch(f"/api/memory/facts/{fid}", json={"pinned": True}).json()["pinned"]
    assert client.patch(f"/api/memory/facts/{fid}", json={"category": "bogus"}).status_code == 422
    assert [f["id"] for f in client.get("/api/memory/facts").json()] == [fid]
    assert client.get("/api/memory/search", params={"q": "chai drinks"}).json()[0]["fact"]["id"] == fid
    assert client.delete(f"/api/memory/facts/{fid}").status_code == 204
    assert client.delete(f"/api/memory/facts/{fid}").status_code == 404


def test_chat_endpoint(client: TestClient, fake_llm: FakeLLM):
    fake_llm.queue("Four.")
    assert client.post("/api/chat", json={"text": "2+2?"}).json()["reply"] == "Four."


async def test_event_bus_drops_oldest_when_full():
    bus = EventBus(queue_size=2)
    async with bus.subscribe() as q:
        for i in range(3):
            bus.publish("n", i=i)
        assert [q.get_nowait()["i"], q.get_nowait()["i"]] == [1, 2]


def test_models_api_lists_and_switches(client: TestClient, monkeypatch):
    f = client.app.state.friday
    fake = [{"name": "qwen3:4b-q4_K_M", "family": "qwen3", "params": "4B", "quant": "Q4_K_M",
             "size_gb": 2.6, "tools": True, "thinking": True, "vision": False},
            {"name": "phi4-mini:latest", "family": "phi3", "params": "3.8B", "quant": "Q4_K_M",
             "size_gb": 2.5, "tools": True, "thinking": False, "vision": False}]

    async def refresh():
        f.models._models = fake
        return fake

    monkeypatch.setattr(f.models, "refresh", refresh)
    body = client.get("/api/models").json()
    assert [m["name"] for m in body["models"]] == ["qwen3:4b-q4_K_M", "phi4-mini:latest"]
    assert client.post("/api/models/select", json={"name": "nope"}).status_code == 404
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        assert client.post("/api/models/select", json={"name": "phi4-mini:latest"}).json()["current"] \
            == "phi4-mini:latest"
        assert _until(ws, "model")["name"] == "phi4-mini:latest"
    assert f.prefs.get("llm_model") == "phi4-mini:latest"           # remembered
    assert client.get("/api/health").json()["model"] == "phi4-mini:latest"


def test_llm_skips_fields_a_model_does_not_support(settings):
    import asyncio

    from friday.brain.llm_client import OllamaLLM

    llm = OllamaLLM(settings)
    seen = {}

    async def chat(**kw):
        seen.update(kw)

        async def gen():
            if False:
                yield None
        return gen()

    llm._client.chat = chat
    llm.capabilities["phi4-mini"] = {"tools"}
    llm.active_model = "phi4-mini"

    async def run():
        async for _ in llm.chat_stream([{"role": "user", "content": "hi"}],
                                       tools=[{"type": "function"}], think=True):
            pass
    asyncio.run(run())
    assert seen["tools"] == [{"type": "function"}] and seen["think"] is None
