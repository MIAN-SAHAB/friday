"""Image generation: routing, the service (with a fake stable-diffusion.cpp), the tool, and
images surviving in chat history."""

import sys

import pytest
from fastapi.testclient import TestClient

from friday.brain.tool_router import ToolRouter
from friday.events import EventBus
from friday.imagegen import service as svc
from friday.imagegen.service import ImageService
from friday.main import create_app
from tests.fakes import FakeEmbedder, tool_call
from tests.test_chats import ChatLLM

FAKE_ENGINE = r'''
import sys, time
out = sys.argv[sys.argv.index("-o") + 1]
print("[I] get_learned_condition completed, taking 6.1s", flush=True)
for i in range(1, 5):
    print(f"  |=====>     | {i}/4 - 0.01s/it", flush=True)
    time.sleep(0.01)
open(out, "wb").write(b"\x89PNG\r\n\x1a\nfake")
'''


@pytest.fixture
def fake_engine(tmp_path, monkeypatch):
    models = tmp_path / "models"
    models.mkdir()
    for f in svc.FILES.values():
        (models / f).write_bytes(b"x")
        (models / (f + ".ok")).write_text("sha")
    script = tmp_path / "fake_sd.py"
    script.write_text(FAKE_ENGINE)
    monkeypatch.setattr(svc, "MODELS", models)
    monkeypatch.setattr(svc, "ENGINE", script)
    monkeypatch.setattr(ImageService, "_cmd",
                        lambda self, prompt, w, h, seed, out: [sys.executable, str(script), "-o", str(out)])

    async def no_unload(self):
        return None
    monkeypatch.setattr(ImageService, "_free_gpu", no_unload)
    return models


@pytest.mark.parametrize("text,hit", [
    ("draw a cat wearing a hat", True), ("Friday, make me a wallpaper of mountains", True),
    ("generate an image of a red car", True), ("what's the picture of health?", True),
    ("remind me to buy paint", False), ("what's on my calendar", False),
])
def test_router_sends_image_tools_only_when_asked(text, hit):
    r = ToolRouter()
    assert ("image" in r.select(text, {"core", "image", "tasks", "calendar"})) is hit


def test_not_ready_without_models(settings, tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "MODELS", tmp_path / "none")
    st = ImageService(settings).status()
    assert st["ready"] is False


async def test_generate_reports_progress_and_saves(settings, fake_engine):
    bus = EventBus()
    images = ImageService(settings, bus)
    async with bus.subscribe() as q:
        r = await images.generate("a cabin", "landscape")
        steps = []
        while not q.empty():
            ev = q.get_nowait()
            if ev["type"] == "image.progress":
                steps.append((ev["step"], ev["phase"]))
    assert [s for s, ph in steps if ph == "Painting"] == [0, 1, 2, 3, 4]
    assert steps[0] == (0, "Reading your prompt") and steps[-1] == (4, "Done")
    assert r.path.is_file() and images.path_for(r.name) == r.path
    assert images.path_for("../secrets/token.json") is None


def test_chat_draws_and_image_survives_reload(settings, fake_engine):
    llm = ChatLLM()
    app = create_app(settings, llm=llm, embedder=FakeEmbedder(), background=False)
    with TestClient(app) as c:
        assert "image_generate" in c.get("/api/health").json()["tools"]
        llm.queue(tool_call("image_generate", prompt="a cozy cabin, snow, night"), "Here's your cabin.")
        assert c.post("/api/chat", json={"text": "draw a cozy cabin in the snow"}).json()["reply"] \
            == "Here's your cabin."
        sid = c.get("/api/chats").json()["current"]
        turns = c.get(f"/api/chats/{sid}").json()["turns"]
        img = turns[1]["tools"][0]["image"]
        r = c.get(f"/api/images/{img}")
        assert r.status_code == 200 and r.headers["content-type"] == "image/png"
        assert c.get("/api/images/..%2F..%2Fconfig.yaml").status_code == 404
        tool_msg = next(m for m in llm.calls[1]["messages"] if m["role"] == "tool")
        assert "image_id" in tool_msg["content"]


def test_tool_hidden_until_models_exist(settings, tmp_path, monkeypatch):
    monkeypatch.setattr(svc, "MODELS", tmp_path / "none")
    app = create_app(settings, llm=ChatLLM(), embedder=FakeEmbedder(), background=False)
    with TestClient(app) as c:
        body = c.get("/api/health").json()
        assert "image_generate" not in body["tools"] and body["images"]["ready"] is False
