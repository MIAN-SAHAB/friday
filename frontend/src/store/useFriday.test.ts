import { beforeEach, describe, expect, it } from "vitest";
import { vramLevel } from "../panels/ResourcePanel";
import { parseServerEvent } from "../ws/protocol";
import { turnsToMessages, useFriday } from "./useFriday";

describe("store", () => {
  beforeEach(() => useFriday.setState({ state: "idle", resources: null, version: null }));

  it("applies hello and state events", () => {
    useFriday.getState().apply({ type: "hello", version: "0.1.0", state: "idle", assistant: "Friday" });
    useFriday.getState().apply({ type: "state", state: "thinking", ts: 1 });
    expect(useFriday.getState().version).toBe("0.1.0");
    expect(useFriday.getState().state).toBe("thinking");
  });

  it("stores resource snapshots without envelope fields", () => {
    useFriday.getState().apply({
      type: "resources", ts: 1, cpu_percent: 12, ram_total_mb: 32768, ram_used_mb: 9000,
      ram_percent: 27, gpu: null,
    });
    expect(useFriday.getState().resources).toEqual({
      cpu_percent: 12, ram_total_mb: 32768, ram_used_mb: 9000, ram_percent: 27, gpu: null,
    });
  });
});

describe("chat streaming", () => {
  beforeEach(() => useFriday.setState({ messages: [], confirm: null, learned: 0 }));
  const a = () => useFriday.getState().apply;

  it("builds an assistant message from thinking, tokens, tools and final transcript", () => {
    a()({ type: "transcript", role: "user", text: "remember Bolt", final: true, turn: "t1", ts: 1 });
    a()({ type: "llm.start", turn: "t1", think: true, ts: 1 });
    a()({ type: "llm.thinking", turn: "t1", text: "The user wants…", ts: 1 });
    a()({ type: "tool.call", turn: "t1", name: "remember", args: { fact: "Bolt" }, ts: 1 });
    a()({ type: "tool.result", turn: "t1", name: "remember", ok: true, denied: false, output: "Saved", ts: 1 });
    a()({ type: "llm.token", turn: "t1", text: "Got ", ts: 1 });
    a()({ type: "llm.token", turn: "t1", text: "it.", ts: 1 });
    let [user, bot] = useFriday.getState().messages;
    expect(user.text).toBe("remember Bolt");
    expect(bot).toMatchObject({ text: "Got it.", think: true, streaming: true, thinking: "The user wants…" });
    expect(bot.tools).toEqual([{ name: "remember", args: { fact: "Bolt" }, status: "ok", output: "Saved" }]);
    expect(useFriday.getState().learned).toBe(1);
    a()({ type: "transcript", role: "assistant", text: "Got it.", final: true, turn: "t1", ts: 2 });
    [, bot] = useFriday.getState().messages;
    expect(bot.streaming).toBe(false);
    expect(useFriday.getState().messages).toHaveLength(2);
  });

  it("tracks confirmation requests", () => {
    a()({ type: "confirm.request", id: "c1", tool: "forget", args: {}, summary: "Forget memory #3", ts: 1 });
    expect(useFriday.getState().confirm?.summary).toBe("Forget memory #3");
    a()({ type: "confirm.closed", id: "other", ts: 1 });
    expect(useFriday.getState().confirm).not.toBeNull();
    a()({ type: "confirm.closed", id: "c1", ts: 1 });
    expect(useFriday.getState().confirm).toBeNull();
  });
});

describe("protocol + vram", () => {
  it("rejects malformed frames", () => {
    expect(parseServerEvent("not json")).toBeNull();
    expect(parseServerEvent('{"no":"type"}')).toBeNull();
  });

  it("flags the 6 GB VRAM budget", () => {
    expect(vramLevel(4000, 6144)).toBe("ok");
    expect(vramLevel(5000, 6144)).toBe("warn");
    expect(vramLevel(5800, 6144)).toBe("crit");
  });
});

describe("phase 4 events", () => {
  beforeEach(() => useFriday.setState({ messages: [], toasts: [], organizerVersion: 0, calendarVersion: 0 }));
  const a = () => useFriday.getState().apply;

  it("retract clears a fake claim before the real tool-backed answer streams", () => {
    a()({ type: "llm.token", turn: "t", text: "I've added it.", ts: 1 });
    a()({ type: "llm.retract", turn: "t", ts: 1 });
    expect(useFriday.getState().messages[0].text).toBe("");
    a()({ type: "llm.token", turn: "t", text: "Added buy milk.", ts: 2 });
    expect(useFriday.getState().messages[0].text).toBe("Added buy milk.");
  });

  it("reminders raise a toast and refresh tasks; calendar tools refresh the calendar", () => {
    a()({ type: "reminder", id: 3, kind: "timer", text: "pasta", missed: false, due_at: "x", ts: 5 });
    expect(useFriday.getState().toasts[0]).toMatchObject({ title: "Timer done", body: "pasta" });
    expect(useFriday.getState().organizerVersion).toBe(1);
    a()({ type: "tool.call", turn: "t", name: "calendar_add_event", args: {}, ts: 6 });
    a()({ type: "tool.result", turn: "t", name: "calendar_add_event", ok: true, denied: false, output: "", ts: 6 });
    expect(useFriday.getState().calendarVersion).toBe(1);
    useFriday.getState().dismissToast(useFriday.getState().toasts[0].id);
    expect(useFriday.getState().toasts).toHaveLength(0);
  });
});

describe("chat history", () => {
  beforeEach(() => useFriday.setState({ messages: [], sessionId: null, chatsVersion: 0 }));

  it("loads saved turns for the open chat and keeps a reply that is still streaming", () => {
    const s = useFriday.getState();
    s.apply({ type: "hello", version: "1", state: "idle", assistant: "Friday", session_id: "s1" });
    s.apply({ type: "llm.token", turn: "live", text: "Work", ts: 1 });
    useFriday.getState().setHistory("s1", [
      { id: 1, role: "user", text: "line one\nline two", tools: [], at: "" },
      { id: 2, role: "assistant", text: "Done.", tools: [{ name: "task_add", args: { title: "x" } }], at: "" },
    ]);
    const msgs = useFriday.getState().messages;
    expect(msgs.map((m) => m.text)).toEqual(["line one\nline two", "Done.", "Work"]);
    expect(msgs[1].tools[0]).toMatchObject({ name: "task_add", status: "ok" });
    useFriday.getState().setHistory("other", []);  // stale response for a chat no longer open
    expect(useFriday.getState().messages).toHaveLength(3);
  });

  it("switching chats clears the view and refreshes the list", () => {
    useFriday.setState({ messages: turnsToMessages([{ id: 1, role: "user", text: "a", tools: [], at: "" }]) });
    useFriday.getState().apply({ type: "session", session_id: "s2", ts: 1 });
    expect(useFriday.getState()).toMatchObject({ sessionId: "s2", messages: [], chatsVersion: 1 });
  });
});

describe("voice", () => {
  it("tracks voice status, marks spoken messages, and keeps audio levels out of React state", async () => {
    const { audioLevels } = await import("./useFriday");
    useFriday.setState({ messages: [], voice: null });
    const a = useFriday.getState().apply;
    a({ type: "voice.status", enabled: true, ready: true, mic_on: true, mode: "wake", ts: 1 });
    expect(useFriday.getState().voice).toMatchObject({ ready: true, mode: "wake" });
    a({ type: "transcript", role: "user", text: "what time is it", final: true, turn: "v1", source: "voice", ts: 1 });
    expect(useFriday.getState().messages[0].voice).toBe(true);
    const before = useFriday.getState();
    a({ type: "audio.level", source: "tts", rms: 0.2, ts: 2 });
    expect(audioLevels.tts).toBe(0.2);
    expect(useFriday.getState()).toBe(before);  // no re-render
  });
});

describe("environments", () => {
  it("hello and workspace events track the active environment", () => {
    useFriday.setState({ environment: null, envVersion: 0 });
    const env = { id: 1, name: "General", default: true, paths: [] };
    useFriday.getState().apply({ type: "hello", version: "1", state: "idle", assistant: "Friday", environment: env });
    expect(useFriday.getState().environment?.name).toBe("General");
    useFriday.getState().apply({ type: "workspace", ts: 1, active: { ...env, id: 2, name: "Thesis", default: false,
      paths: [{ id: 5, path: "D:\Thesis", kind: "folder", exists: true }] } });
    expect(useFriday.getState()).toMatchObject({ envVersion: 1, environment: { name: "Thesis" } });
  });
});
