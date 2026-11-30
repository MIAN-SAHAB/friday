"""Cloud fallback (Gemini through the account server), website access to the local Friday, and a
guest's local data moving into the account it became."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from friday.account import AccountService
from friday.brain.cloud_llm import CloudLLM, FallbackLLM, response_format, to_openai
from friday.brain.llm_client import Chunk, LLMUnavailable, ToolCall, collect
from friday.locked import allowed_origins, create_locked_app
from friday.main import create_app


def test_messages_become_openai_format_with_paired_tool_ids():
    msgs = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "weather?"},
        {"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": "web_search", "arguments": {"q": "weather"}}}]},
        {"role": "tool", "tool_name": "web_search", "content": "sunny"},
        {"role": "tool", "tool_name": "orphan", "content": "x"},
    ]
    out = to_openai(msgs)
    call = out[2]["tool_calls"][0]
    assert call["id"] == "call_1" and json.loads(call["function"]["arguments"]) == {"q": "weather"}
    assert out[3] == {"role": "tool", "tool_call_id": "call_1", "content": "sunny"}
    assert out[4]["role"] == "user" and "orphan" in out[4]["content"]
    assert response_format("json") == {"type": "json_object"}
    assert response_format({"type": "object"})["json_schema"]["schema"] == {"type": "object"}


def _sse(*events: dict) -> str:
    return "".join(f"data: {json.dumps(e)}\n\n" for e in events) + "data: [DONE]\n\n"


def cloud_with(handler) -> CloudLLM:
    return CloudLLM("https://cloud.test", lambda: "devtok", transport=httpx.MockTransport(handler))


async def test_cloud_llm_streams_text_and_tool_calls():
    seen = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append((req.url.path, req.headers["authorization"], json.loads(req.content)))
        return httpx.Response(200, text=_sse(
            {"choices": [{"delta": {"content": "Let me "}}]},
            {"choices": [{"delta": {"content": "check."}}]},
            {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"name": "web_search", "arguments": '{"q": '}}]}}]},
            {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": '"news"}'}}]}}]},
        ))

    r = await cloud_with(handler).chat([{"role": "user", "content": "news?"}], tools=[{"type": "function"}])
    assert r.content == "Let me check."
    assert r.tool_calls == [ToolCall("web_search", {"q": "news"})]
    path, auth, body = seen[0]
    assert path == "/api/ai/chat/completions" and auth == "Bearer devtok" and body["tools"]


async def test_cloud_llm_errors_are_llm_unavailable():
    over = cloud_with(lambda req: httpx.Response(429, json={"detail": "today's limit"}))
    with pytest.raises(LLMUnavailable, match="today's limit"):
        await over.chat([{"role": "user", "content": "hi"}])
    signed_out = CloudLLM("https://cloud.test", lambda: None)
    with pytest.raises(LLMUnavailable, match="Not signed in"):
        await signed_out.chat([{"role": "user", "content": "hi"}])


class DownLLM:
    active_model = "qwen3"

    def __init__(self, fail_after_start=False):
        self.fail_after_start = fail_after_start

    async def chat_stream(self, messages, **kw):
        if self.fail_after_start:
            yield Chunk(content="half")
        raise LLMUnavailable("Ollama is not running")


class StubCloud:
    async def chat_stream(self, messages, **kw):
        yield Chunk(content="from the cloud")
        yield Chunk(done=True)


async def test_fallback_uses_cloud_only_when_local_cannot_start():
    switches = []
    llm = FallbackLLM(DownLLM(), StubCloud(), on_switch=lambda a, why: switches.append(a))
    assert (await collect(llm.chat_stream([]))).content == "from the cloud"
    assert switches == [True] and llm.using_cloud and llm.active_model == "qwen3"
    half = FallbackLLM(DownLLM(fail_after_start=True), StubCloud())
    with pytest.raises(LLMUnavailable):  # never silently finish a local answer in the cloud
        await collect(half.chat_stream([]))


def test_only_the_account_website_may_use_friday_from_a_browser(settings, llm, embedder):
    account = AccountService(settings)
    assert account.base in allowed_origins(settings, account)
    app = create_app(settings, llm=llm, embedder=embedder, background=False)
    with TestClient(app) as c:
        with c.websocket_connect("/ws", headers={"origin": "http://127.0.0.1:8765"}) as ws:
            assert ws.receive_json()["type"] == "hello"
        with pytest.raises(Exception), c.websocket_connect(  # noqa: B017 - WebSocketDisconnect
                "/ws", headers={"origin": "https://evil.example"}) as ws:
            ws.receive_json()
    locked = create_locked_app(settings, account, lambda: None)
    with TestClient(locked) as c:
        with c.websocket_connect("/ws", headers={"origin": account.base}) as ws:
            assert ws.receive_json()["locked"] is True
        with pytest.raises(Exception), c.websocket_connect(  # noqa: B017
                "/ws", headers={"origin": "https://evil.example"}) as ws:
            ws.receive_json()


def test_guest_data_moves_into_the_account_it_became(settings):
    guest_dir = settings.paths.data / "accounts" / "g123"
    guest_dir.mkdir(parents=True)
    (guest_dir / "friday.db").write_text("chats")
    account = AccountService(settings)
    account.state.user = {"id": "u9", "email": "ali@example.com", "absorbed": ["g123"]}
    s = account.account_settings()
    assert (s.paths.data / "friday.db").read_text() == "chats" and not guest_dir.exists()
