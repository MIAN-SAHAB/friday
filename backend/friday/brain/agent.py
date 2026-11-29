"""The agent loop: memory-augmented prompt -> streamed LLM reply -> tool calls -> final answer.

`Agent.run` is an async generator of AgentEvent dicts so the orchestrator can forward tokens to
the HUD (and, from Phase 3, to TTS) the moment they arrive.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator, Callable
from typing import Any

from friday.brain.llm_client import LLM, LLMUnavailable, Message, ToolCall
from friday.brain.prompts import build_context, build_system_prompt, clean_reply, wrap_user_message
from friday.brain.router import should_think
from friday.brain.tool_router import ToolRouter
from friday.brain.web_router import EXPLICIT_SEARCH
from friday.brain.web_router import route as web_route
from friday.config import Settings
from friday.memory.models import Fact, Turn
from friday.memory.store import MemoryStore
from friday.tools.registry import ConfirmFn, ToolRegistry

log = logging.getLogger(__name__)
REFUSAL = re.compile(
    r"(not (a )?(widely )?(recognized|known|documented)|can(no|')t (provide|access|see|read|tell)|"
    r"(don'?t|do not) have (access|information|details|the ability)|without more (context|information|"
    r"details)|unable to (access|read|see|provide)|no access to)", re.I)
IMAGE_ID = re.compile(r"image_id: ([\w.-]+\.png)")

AgentEvent = dict[str, Any]

CHARS_PER_TOKEN = 3.5  # conservative estimate for English + JSON

NUDGE = ("(Check: you answered without calling a tool, so nothing actually happened and you "
         "have no real data. Call the right tool now to do or look this up. Do not answer from "
         "memory and do not claim success until a tool result confirms it.)")


DEV_NUDGE = ("(Check: you are the developer. Don't give the user instructions or code to paste; "
             "nothing has been built yet. Use the dev tools now: dev_scaffold for a new website, "
             "dev_write_file / dev_edit_file for files, dev_run for commands.)")

# Per-turn guide in coding mode (kept out of the system prompt so its cache stays warm).
DEV_GUIDE = (
    "CODING MODE. You are the developer and you do the work yourself with the dev_* tools; never "
    "hand the user steps, commands or code to paste, and never paste file contents into the chat "
    "(write them with dev_write_file). Plan briefly, then act, one step at a time:\n"
    "1. New website: dev_scaffold(folder) with the next-gsap template (Next.js + TypeScript + "
    "Tailwind + GSAP ScrollTrigger, sticky 100vh scenes, no pinning) in the trusted folder.\n"
    "2. dev_site_copy(business_name, what_they_do, services) writes all the site's text and colours "
    "for this business (no need to read or write content/site.json yourself).\n"
    "3. Other changes: dev_read_file the file first, then dev_edit_file with exact text "
    "(text changes: dev_site_content with just the sections to change).\n"
    "4. Verify with dev_run('npm run build'); if it fails, read the error, fix it, build again.\n"
    "5. Finish with a short summary: the pages and sections built, the placeholders the user must "
    "replace (testimonials, stats, team, contact details), and that `npm run dev` starts it at "
    "http://localhost:3000.")

VERIFY_NUDGE = ("(Check: you changed files but haven't verified the project. Run "
                "dev_run('npm run build') now; if it fails, fix the error and build again. Then give "
                "your final summary.)")
CHANGES_FILES = {"dev_write_file", "dev_edit_file", "dev_scaffold", "dev_site_content",
                 "dev_site_copy"}
FIX_NUDGE = ("(Check: the build is still failing, so the site doesn't work yet. Fix it now with "
             "the tools, then run dev_run('npm run build') again. Last error:\n{error})")
BUILD_FAILED = re.compile(r"^\[(FAILED|STOPPED).*\] .*\b(build|tsc)\b")
BUILD_OK = re.compile(r"^\[ok in \d+ s\] .*\b(build|tsc)\b")

HANDOFF = re.compile(
    r"(^|\n)\s*(\d+[.)]|[-*])\s*(run|create|install|add|open|navigate|cd|touch|npm|npx|mkdir)\b"
    r".*\n(.*\n)*?\s*(\d+[.)]|[-*])\s", re.I)


def est_tokens(text: str) -> int:
    return int(len(text) / CHARS_PER_TOKEN) + 4


def compact_messages(messages: list[dict[str, Any]], budget: int, keep_recent: int = 6) -> None:
    """Shrink old tool traffic in place until the conversation fits `budget` tokens.

    Coding turns can run 40 tool rounds; file contents in write calls and long command outputs
    would overflow a 6K context. The newest `keep_recent` messages stay intact; older tool
    results and write-call arguments are reduced to short stubs (the files are on disk anyway).
    """
    def total() -> int:
        return sum(est_tokens(json.dumps(m, ensure_ascii=False, default=str)) for m in messages)

    if total() <= budget:
        return
    # Never touch the system prompt or the user's request (first user message after history).
    last_user = max(i for i, m in enumerate(messages) if m["role"] == "user" and "[context]" in
                    str(m.get("content", ""))) if any(
        m["role"] == "user" and "[context]" in str(m.get("content", "")) for m in messages) else 0
    for i in range(1, max(1, len(messages) - keep_recent)):
        m = messages[i]
        if i == last_user:
            continue
        if m["role"] == "tool" and len(str(m.get("content", ""))) > 240:
            m["content"] = str(m["content"])[:200] + " …[older output trimmed]"
        elif m["role"] == "assistant" and m.get("tool_calls"):
            for c in m["tool_calls"]:
                args = c["function"].get("arguments") or {}
                for k, v in list(args.items()):
                    if isinstance(v, str) and len(v) > 200:
                        args[k] = f"<{len(v)} chars, already applied>"
        elif m["role"] in ("user", "assistant") and i < last_user and len(str(m.get("content", ""))) > 300:
            m["content"] = str(m["content"])[:280] + " …"
        if total() <= budget:
            return


def _norm(s: str) -> str:
    return " ".join(re.findall(r"[a-z0-9']+", s.lower()))


def filter_episodes(text: str, episodes: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Drop past exchanges that would mislead a small model.

    A past exchange where the user asked the *same* thing is usually one that went wrong (the
    user is retrying), and a 4B model will copy the old answer verbatim. Duplicates are noise.
    """
    current = _norm(text)
    seen: set[str] = set()
    out = []
    for ts, doc in episodes:
        first_line = doc.split("\n", 1)[0].removeprefix("User:").strip()
        key = _norm(doc)
        if _norm(first_line) == current or key in seen:
            continue
        seen.add(key)
        out.append((ts, doc))
    return out


class Agent:
    def __init__(self, settings: Settings, llm: LLM, memory: MemoryStore,
                 tools: ToolRegistry) -> None:
        self.settings = settings
        self.llm = llm
        self.memory = memory
        self.tools = tools
        self.router = ToolRouter()
        self.about_user = ""  # from the Friday account's onboarding answers
        # Extra per-turn context lines (e.g. the active environment's trusted folders).
        self.context_providers: list[Callable[[], str]] = []
        self._bg: set[asyncio.Task] = set()

    # ------------------------------------------------------------------ context
    async def _memory_context(self, text: str) -> tuple[list[Fact], list[tuple[str, str]]]:
        try:
            pinned = await self.memory.pinned_facts()
            relevant = await self.memory.search_facts(text, k=self.settings.memory.top_k)
            episodes = filter_episodes(text, await self.memory.search_episodes(text, k=4))[:2]
        except LLMUnavailable as exc:  # embeddings down: answer without memory
            log.warning("Memory retrieval skipped: %s", exc)
            return [], []
        seen, facts = set(), []
        for f in [*pinned, *(sf.fact for sf in relevant)]:
            if f.id not in seen:
                seen.add(f.id)
                facts.append(f)
        return facts, episodes

    def _fit_history(self, history: list[Turn], budget: int) -> list[Message]:
        """Recent turns, newest kept first. Assistant turns that used tools are replayed as a
        compact tool call + "done" result: storing only the final words ("I've set a reminder")
        taught the 4B model to claim actions without calling tools (measured: 6/15 correct)."""
        blocks: list[list[Message]] = []
        used = 0
        for t in reversed(history):
            block: list[Message] = []
            if t.role == "assistant" and t.tools_used:
                try:
                    calls = json.loads(t.tools_used)
                except ValueError:
                    calls = []
                if calls:
                    block.append({"role": "assistant", "content": "", "tool_calls": [
                        {"function": {"name": c["name"], "arguments": c.get("arguments", {})}}
                        for c in calls]})
                    block += [{"role": "tool", "tool_name": c["name"], "content": "done"}
                              for c in calls]
            block.append({"role": t.role, "content": t.content})
            cost = sum(est_tokens(json.dumps(m, ensure_ascii=False)) for m in block)
            if used + cost > budget:
                break
            blocks.append(block)
            used += cost
        return [m for block in reversed(blocks) for m in block]

    async def build_messages(self, text: str, session_id: str, think: bool,
                             groups: set[str] | None = None) -> list[Message]:
        facts, episodes = await self._memory_context(text)
        if self.router.last_hits & self.tools.groups():
            # The answer must come from a tool (files, calendar, web, ...): an old answer to a
            # similar question is stale at best, and the 4B model tends to copy it verbatim.
            episodes = []
        insights = await self.memory.list_insights(limit=3)
        # Stable system prompt (KV-cache friendly); per-turn context rides on the user message.
        system = build_system_prompt(
            name=self.settings.assistant.name,
            user_name=self.settings.assistant.user_name,
            tool_names=self.tools.names(),
            about_user=self.about_user,
        )
        extra = self._extra_context()
        if groups and "dev" in groups:
            extra.append(DEV_GUIDE)
            facts, insights = facts[:3], []  # leave the context window to the code
        context = build_context(facts=facts, episodes=episodes, insights=insights, extra=extra)
        user = wrap_user_message(text, context)
        reserve = 2600 if think else 900  # room for thinking + reply
        tools_cost = sum(est_tokens(str(s)) for s in self.tools.schemas(groups))
        budget = (self.settings.llm.num_ctx - reserve - tools_cost
                  - est_tokens(system) - est_tokens(user))
        history = await self.memory.recent_turns(session_id, limit=self.settings.agent.history_turns)
        return [{"role": "system", "content": system},
                *self._fit_history(history, max(0, budget)),
                {"role": "user", "content": user}]

    def _extra_context(self) -> list[str]:
        out = []
        for fn in self.context_providers:
            try:
                if line := fn():
                    out.append(line)
            except Exception as exc:
                log.warning("Context provider failed: %s", exc)
        return out

    # ------------------------------------------------------------------ main loop
    async def run(self, text: str, session_id: str, confirm: ConfirmFn | None = None,
                  think: bool | None = None) -> AsyncIterator[AgentEvent]:
        # Only the tool groups this request needs are sent (prompt tokens = seconds on this GPU).
        groups = self.router.select(text, self.tools.groups())
        dev = "dev" in groups
        if dev:
            think = False  # coding mode: reasoning text would eat the small context window
        think = should_think(text, self.settings.llm) if think is None else think
        self.tools.observe_user_text(text)
        # tool_domain: the reply may be retracted if it claims an action without a tool, so
        # voice output holds such replies until a tool actually runs.
        yield {"type": "start", "think": think, "groups": sorted(groups),
               "tool_domain": bool(self.router.last_hits & self.tools.groups())}

        messages = await self.build_messages(text, session_id, think, groups)
        user_turn = await self.memory.add_turn(session_id, "user", text)
        tools = self.tools.schemas(groups)
        final_text = ""
        stats: dict[str, Any] = {}
        used: list[dict[str, Any]] = []   # tool calls actually executed this turn
        nudges = 0
        max_nudges = 2 if dev else 1
        repeats: dict[str, int] = {}
        last_output: dict[str, str] = {}
        unverified = verify_nudged = False  # coding: files changed since the last good build?
        build_error = ""                     # output of the last failed build, if any
        fix_nudges = 0
        max_rounds = self.settings.agent.dev_max_tool_rounds if dev else self.settings.agent.max_tool_rounds
        budget = self.settings.llm.num_ctx - 1000 - sum(est_tokens(str(s)) for s in tools)

        # Clear web needs (links, "latest", "weather", ...) run the tool up front: the 4B model
        # otherwise tends to say it has no internet access instead of calling it.
        pre = None if dev else web_route(text)
        other_domain = bool(self.router.last_hits) and not EXPLICIT_SEARCH.search(text)
        if pre and pre.tool == "web_search" and other_domain:
            pre = None  # "remind me to check the news" is a reminder, not a search
        if pre and self.tools.get(pre.tool):
            pre_calls = [ToolCall(pre.tool, pre.args)]
            async for ev in self._run_calls(pre_calls, "", messages, confirm):
                yield ev
            used += [{"name": c.name, "arguments": c.arguments} for c in pre_calls]

        for round_ in range(max_rounds + 1):
            last_round = round_ == max_rounds
            if dev:
                compact_messages(messages, budget)  # long coding sessions must fit num_ctx
            content: list[str] = []
            calls: list[ToolCall] = []
            async for chunk in self.llm.chat_stream(
                messages, tools=None if last_round else tools, think=think
            ):
                if chunk.thinking:
                    yield {"type": "thinking", "text": chunk.thinking}
                if chunk.content:
                    content.append(chunk.content)
                    yield {"type": "token", "text": chunk.content}
                calls.extend(chunk.tool_calls)
                if chunk.done:
                    stats = chunk.stats
            reply = "".join(content)

            if (not calls and not last_round and nudges < max_nudges
                    and (self._looks_fake(reply, used)
                         or (dev and (self._hands_off(reply, used) or not reply.strip())))):
                # The request named a tool domain (reminder, calendar, file, ...) but the model
                # answered without any tool (or, coding, handed the user instructions instead of
                # doing the work): nothing actually happened. Retract and retry.
                nudges += 1
                yield {"type": "retract"}
                messages += [{"role": "assistant", "content": reply[:600]},
                             {"role": "user", "content": DEV_NUDGE if dev else NUDGE}]
                continue

            if dev and not calls and not last_round and unverified and (
                    not verify_nudged or (build_error and fix_nudges < 2)):
                # Files changed but nothing proved the project builds (or the last build failed
                # and the model wants to stop with "let's fix that"): keep it working.
                if build_error and verify_nudged:
                    fix_nudges += 1
                    note = FIX_NUDGE.format(error=build_error[-900:])
                else:
                    verify_nudged = True
                    note = VERIFY_NUDGE
                yield {"type": "retract"}
                messages += [{"role": "assistant", "content": reply[:600]},
                             {"role": "user", "content": note}]
                continue

            if not calls or last_round:
                # On the last round tools were withheld; a model that still emits a call
                # (hallucinated) must not get it executed.
                final_text = reply or "Sorry, I got stuck in a loop of tool calls on that one."
                break

            # Repetition guard: a small model can resend the exact same failing call forever.
            sigs = [c.name + json.dumps(c.arguments, sort_keys=True, default=str) for c in calls]
            if any(repeats.get(sg, 0) >= 2 for sg in sigs):
                why = last_output.get(calls[0].name, "")[:300]
                final_text = ("I stopped because I kept repeating the same step and getting the same "
                              f"result: {why}" if why else
                              "I stopped because I kept repeating the same step without progress.")
                break
            for sg in sigs:
                repeats[sg] = repeats.get(sg, 0) + 1

            images: list[str] = []
            async for ev in self._run_calls(calls, reply, messages, confirm):
                if ev["type"] == "tool_result":
                    last_output[ev["name"]] = ev["output"]
                    if ev["ok"] and ev["name"] in CHANGES_FILES and not ev["output"].startswith("Not "):
                        unverified = True
                    if ev["name"] == "dev_run" and BUILD_OK.match(ev["output"]):
                        unverified, build_error = False, ""
                    elif ev["name"] == "dev_run" and BUILD_FAILED.match(ev["output"]):
                        build_error = ev["output"]
                if ev["type"] == "tool_result" and ev["ok"] and (m := IMAGE_ID.search(ev["output"])):
                    images.append(m.group(1))
                yield ev
            for c in calls:
                entry: dict[str, Any] = {"name": c.name, "arguments": c.arguments}
                if c.name == "image_generate" and images:
                    entry["image"] = images.pop(0)  # so reopened chats still show the picture
                used.append(entry)
            if reply:
                yield {"type": "token", "text": "\n"}  # keep pre-tool chatter separate

        final_text = clean_reply(final_text)
        if final_text:
            await self.memory.add_turn(session_id, "assistant", final_text,
                                       tools_used=json.dumps(used, default=str) if used else None)
            self._background(self._index(user_turn, final_text))
        yield {"type": "done", "text": final_text, "think": think, "stats": stats}

    @staticmethod
    def _hands_off(reply: str, used: list[dict[str, Any]] | None = None) -> bool:
        """Coding mode: a reply that gives the user code/commands to do themselves instead of
        doing it ("1. Run npx create-next-app ... 2. Create pages/index.tsx ...")."""
        if any(u["name"].startswith("dev_") and u["name"] not in ("dev_list", "dev_read_file")
               for u in used or []):
            return False  # work happened; a final "run npm run dev" tip is fine
        return bool(HANDOFF.search(reply)) or reply.count("```") >= 2

    def _looks_fake(self, reply: str, used: list[dict[str, Any]]) -> bool:
        """True if this turn needed a tool (its domain matched) but none ran."""
        domains = self.router.last_hits & self.tools.groups()
        if not domains or used or not reply.strip():
            return False
        if REFUSAL.search(reply):  # "I can't provide details without more context. ...?"
            return True
        # A short clarifying question ("Which folder do you mean?") is a fine answer.
        return not (reply.rstrip().endswith("?") and len(reply) <= 220)

    async def _run_calls(self, calls: list[ToolCall], reply: str, messages: list[Message],
                         confirm: ConfirmFn | None) -> AsyncIterator[AgentEvent]:
        """Execute tool calls, append the assistant call + tool results to `messages`."""
        messages.append({
            "role": "assistant", "content": reply,
            "tool_calls": [{"function": {"name": c.name, "arguments": c.arguments}}
                           for c in calls],
        })
        for call in calls:
            yield {"type": "tool_call", "name": call.name, "args": call.arguments}
            result = await self.tools.execute(call.name, call.arguments, confirm)
            yield {"type": "tool_result", "name": call.name, "ok": result.ok,
                   "denied": result.denied, "output": result.output[:2000]}
            messages.append({"role": "tool", "tool_name": call.name,
                             "content": result.output[:6000]})

    # ------------------------------------------------------------------ background
    async def _index(self, user_turn: Turn, reply: str) -> None:
        try:
            await self.memory.index_exchange(user_turn, reply)
        except Exception as exc:
            log.warning("Episode indexing failed: %s", exc)

    def _background(self, coro) -> None:
        task = asyncio.create_task(coro)
        self._bg.add(task)
        task.add_done_callback(self._bg.discard)
