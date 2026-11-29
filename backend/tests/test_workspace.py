"""Environments + folder trust: file tools only touch trusted paths, ask before anything else,
and each environment keeps its own trusted paths and chats."""

import asyncio
import shutil
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from friday.main import create_app
from friday.tools.files import FileGuard, register_file_tools
from friday.tools.registry import ToolRegistry
from friday.workspace import WorkspaceService, trust_problem
from tests.fakes import FakeEmbedder, FakeLLM, tool_call
from tests.test_chats import ChatLLM


@pytest.fixture
def ws(memory):
    return WorkspaceService(memory.engine)


@pytest.fixture
def proj() -> Path:
    # Not pytest's tmp_path: that lives under AppData, which can never be trusted (by design).
    base = Path(__file__).parent / ".tmp" / uuid.uuid4().hex[:8]
    d = base / "Projects" / "site"
    d.mkdir(parents=True)
    (d / "notes.txt").write_text("deadline is friday", encoding="utf-8")
    yield d
    shutil.rmtree(base, ignore_errors=True)


def test_untrustable_places():
    assert "drive" in trust_problem(Path("C:/").resolve())
    assert "user folder" in trust_problem(Path.home().resolve())
    assert "passwords" in trust_problem(Path.home() / "AppData" / "Roaming" / "x")
    assert "system" in trust_problem(Path("C:/Windows/System32"))
    assert trust_problem(Path.home() / "Documents" / "Work") is None


def test_trust_dedupes_and_parent_replaces_children(ws, proj):
    f = ws.trust(proj / "notes.txt")
    assert f.kind == "file"
    folder = ws.trust(proj.parent)                       # covers the file -> replaces it
    assert [p.path for p in ws._paths] == [str(proj.parent.resolve())]
    assert ws.trust(proj).id == folder.id                # already covered
    assert ws.roots() == [proj.parent.resolve()]
    assert "Trusted folders" in ws.prompt_note() and str(proj.parent.resolve()) in ws.prompt_note()


async def test_untrusted_path_asks_then_continues(ws, proj):
    reg = ToolRegistry()
    register_file_tools(reg, guard=FileGuard(ws.roots, on_trust=ws.trust))
    asked = []

    async def approve(name, args, summary):
        asked.append((name, summary))
        return True

    r = await reg.execute("file_read", {"path": str(proj / "notes.txt")}, approve)
    assert r.ok and "deadline is friday" in r.output
    assert asked == [("trust_path", f"Trust Friday to work in the folder {proj.resolve()}")]
    assert ws.roots() == [proj.resolve()]                # remembered: no second prompt
    r = await reg.execute("file_list", {"folder": str(proj)}, approve)
    assert r.ok and len(asked) == 1


async def test_declined_trust_is_respected(ws, proj):
    reg = ToolRegistry()
    register_file_tools(reg, guard=FileGuard(ws.roots, on_trust=ws.trust))

    async def decline(name, args, summary):
        return False

    r = await reg.execute("file_read", {"path": str(proj / "notes.txt")}, decline)
    assert r.denied and "didn't trust" in r.output and ws.roots() == []
    r = await reg.execute("file_read", {"path": str(proj / "nope.txt")}, decline)
    assert "Nothing found" in r.output                  # missing files never trigger a prompt
    r = await reg.execute("file_list", {"folder": "C:/"}, decline)
    assert "drive" in r.output and not r.denied          # never even offered


async def test_trust_request_reaches_the_user_through_the_orchestrator(settings, memory, proj):
    from friday.brain.agent import Agent
    from friday.brain.gate import LLMGate
    from friday.events import EventBus
    from friday.memory.extractor import FactExtractor
    from friday.orchestrator import Orchestrator

    ws = WorkspaceService(memory.engine)
    reg = ToolRegistry()
    register_file_tools(reg, guard=FileGuard(ws.roots, on_trust=ws.trust))
    llm = FakeLLM()
    llm.queue(tool_call("file_read", path=str(proj / "notes.txt")), "The deadline is Friday.")
    bus = EventBus()
    orch = Orchestrator(settings, bus, Agent(settings, llm, memory, reg), memory,
                        FactExtractor(llm, memory), LLMGate(), workspace=ws)
    async with bus.subscribe() as q:
        task = await orch.submit_text("read my notes in the site project")
        while (ev := await asyncio.wait_for(q.get(), 5))["type"] != "confirm.request":
            pass
        assert ev["tool"] == "trust_path" and ev["args"] == {"path": str(proj.resolve())}
        orch.resolve_confirmation(ev["id"], True)
        await task
    result = next(m for m in llm.calls[1]["messages"] if m["role"] == "tool")
    assert "deadline is friday" in result["content"]


def test_environments_api_isolates_chats_and_trust(settings, proj):
    llm = ChatLLM()
    app = create_app(settings, llm=llm, embedder=FakeEmbedder(), background=False)
    with TestClient(app) as c:
        st = c.get("/api/environments").json()
        general = st["active"]
        assert [e["name"] for e in st["environments"]] == ["General"]
        llm.queue("Hi.")
        c.post("/api/chat", json={"text": "general chat"})
        general_chat = c.get("/api/chats").json()["current"]

        st = c.post("/api/environments", json={"name": "Uni  project"}).json()
        uni = st["active"]
        assert uni != general and st["session_id"] != general_chat
        assert c.post("/api/environments", json={"name": "uni project"}).status_code == 400
        assert c.get("/api/chats").json()["chats"] == []        # fresh environment
        llm.queue("Sure.")
        c.post("/api/chat", json={"text": "uni chat"})
        assert [x["title"] for x in c.get("/api/chats").json()["chats"]] == ["uni chat"]

        r = c.post(f"/api/environments/{uni}/paths", json={"path": str(proj)}).json()
        assert r["trusted"]["kind"] == "folder"
        assert c.post(f"/api/environments/{uni}/paths",
                      json={"path": str(Path.home())}).status_code == 400
        with c.websocket_connect("/ws") as w:
            hello = w.receive_json()
            assert hello["environment"]["name"] == "Uni project"
            assert hello["environment"]["paths"][0]["path"] == str(proj.resolve())

        # Switching back restores General's chat; trusted paths are per environment.
        st = c.post(f"/api/environments/{general}/activate").json()
        assert st["session_id"] == general_chat
        assert app.state.friday.workspace.roots() == []
        assert [x["title"] for x in c.get("/api/chats").json()["chats"]] == ["general chat"]
        # Reopening a chat from another environment switches to it.
        uni_chat = [x for x in app.state.friday.workspace.list() if x["id"] == uni]
        assert uni_chat
        assert c.patch(f"/api/environments/{uni}", json={"name": "Thesis"}).status_code == 200

        # Deleting an environment keeps its chats (moved to General) and never the default.
        assert c.delete(f"/api/environments/{general}").status_code == 400
        st = c.delete(f"/api/environments/{uni}").json()
        assert [e["name"] for e in st["environments"]] == ["General"]
        assert {x["title"] for x in c.get("/api/chats").json()["chats"]} == {"general chat", "uni chat"}
        assert proj.exists()  # files on disk untouched


def test_resuming_a_chat_from_another_environment_switches_to_it(settings):
    llm = ChatLLM()
    app = create_app(settings, llm=llm, embedder=FakeEmbedder(), background=False)
    with TestClient(app) as c:
        general = c.get("/api/environments").json()["active"]
        work = c.post("/api/environments", json={"name": "Work"}).json()["active"]
        llm.queue("Ok.")
        c.post("/api/chat", json={"text": "work chat"})
        work_chat = c.get("/api/chats").json()["current"]
        c.post(f"/api/environments/{general}/activate")
        assert c.post(f"/api/chats/{work_chat}/resume").status_code == 200
        assert c.get("/api/environments").json()["active"] == work
        every = c.get("/api/chats?scope=all").json()["chats"]
        assert {(x["title"], x["environment_id"]) for x in every} == {("work chat", work)}


@pytest.mark.parametrize("text,files", [
    ("Read and understand this application do not change anything. Just tell me what you understand", True),
    ("What it's tech stack?", True),
    ("explain the answer wellness code", True),
    ("what does Answer-Wellness do", True),
    ("go through it and summarise", True),
    ("explain quantum physics", False),          # unrelated: no file tools forced on it
    ("what's the weather like", False),
])
def test_project_requests_bring_file_tools_when_a_folder_is_trusted(text, files):
    from friday.brain.tool_router import ToolRouter

    r = ToolRouter()
    r.workspace_terms = lambda: ["answer wellness"]
    assert ("files" in r.select(text, {"core", "files"})) is files
    r2 = ToolRouter()  # nothing trusted: plain behaviour
    assert "files" not in r2.select("Read and understand this application", {"core", "files"})


def test_file_overview_summarises_a_project(ws, proj):
    import json as _json

    (proj / "package.json").write_text(_json.dumps({
        "name": "answer-wellness", "scripts": {"dev": "next dev"},
        "dependencies": {"next": "16.2.6", "react": "19.2.4"}}), encoding="utf-8")
    (proj / "README.md").write_text("Supplement shop built with Next.js", encoding="utf-8")
    (proj / "app").mkdir()
    (proj / "app" / "layout.tsx").write_text("export const metadata = { title: 'Answer Wellness' }",
                                            encoding="utf-8")
    (proj / "node_modules").mkdir()
    (proj / "node_modules" / "junk.js").write_text("x", encoding="utf-8")
    (proj / ".env").write_text("SECRET=1", encoding="utf-8")
    ws.trust(proj)
    reg = ToolRegistry()
    register_file_tools(reg, guard=FileGuard(ws.roots, on_trust=ws.trust))
    out = asyncio.run(reg.execute("file_overview", {"folder": str(proj)})).output
    assert "next 16.2.6" in out and "Supplement shop" in out and "Answer Wellness" in out
    assert "junk.js" not in out and "SECRET" not in out          # deps skipped, secrets unread
    assert out.count("Supplement shop") == 1                      # README.md == readme.md once
    assert "Never guess" in ws.prompt_note()
