import { useEffect, useRef, useState } from "react";
import { api, type Suggestion } from "../api";
import { FridayOrb, STATE_COLORS } from "../components/orb/FridayOrb";
import { type ChatMessage, type ToolActivity, useFriday } from "../store/useFriday";
import { send } from "../ws/client";
import type { AssistantState } from "../ws/protocol";
import { AddMenu } from "./AddMenu";
import { ModelPicker } from "./ModelPicker";

const TOOL_ICON = { running: "◌", ok: "✓", error: "✗", denied: "⊘" } as const;
const TOOL_LABEL: Record<string, string> = {
  web_search: "Searched the web", web_fetch: "Read a page", remember: "Remembered", recall: "Recalled",
  forget: "Forgot", file_list: "Listed files", file_read: "Read a file", file_find: "Searched files",
  file_create: "Created a file", file_move: "Moved", file_delete: "Recycled", image_generate: "Drew an image",
  timer_start: "Started a timer", timer_remind: "Set a reminder", task_add: "Added a task",
  calendar_agenda: "Checked the calendar", calendar_add_event: "Added an event",
  file_overview: "Looked over the project", dev_scaffold: "Set up the project",
  dev_list: "Listed project files", dev_read_file: "Read", dev_write_file: "Wrote",
  dev_edit_file: "Edited", dev_run: "Ran",
};
const LIVE_LOG = new Set(["dev_run", "dev_scaffold"]);

/** Last lines of the command that is running right now (npm install, next build, ...). */
function LiveLog() {
  const lines = useFriday((s) => s.toolOutput);
  if (!lines.length) return null;
  return (
    <pre className="max-h-40 overflow-hidden rounded-lg border border-line bg-bg/70 px-3 py-2 font-mono text-[11px] leading-5 text-dim">
      {lines.join("\n")}
    </pre>
  );
}
const IMAGE_RE = /image_id:\s*([\w.-]+\.png)/;

const SUGGESTIONS = [
  "What's on my calendar today?",
  "Remind me to stretch in 30 minutes",
  "Draw a cozy cabin in a snowy forest at night",
  "What's the latest news in AI?",
];

export function imageOf(t: ToolActivity): string | null {
  if (t.image) return t.image;
  const m = t.output && IMAGE_RE.exec(t.output);
  return m ? m[1] : null;
}

function PaintingPlaceholder() {
  const p = useFriday((s) => s.imageProgress);
  const pct = !p ? 3 : p.phase === "Reading your prompt" ? 10 : p.phase === "Finishing" ? 95 : 15 + Math.round((p.step / p.steps) * 75);
  return (
    <div className="relative grid h-64 w-64 place-items-center overflow-hidden rounded-xl border border-line bg-surface2">
      <div className="grad-bg absolute inset-0 animate-pulse opacity-10" />
      <div className="relative w-40 space-y-2 text-center text-xs text-dim">
        <div>{!p ? "Preparing the GPU…" : p.phase === "Painting" ? `Painting… step ${p.step} of ${p.steps}` : `${p.phase}…`}</div>
        <div className="text-[10px] opacity-70">about a minute on this GPU</div>
        <div className="h-1 overflow-hidden rounded bg-line">
          <div className="grad-bg h-full transition-all duration-500" style={{ width: `${pct}%` }} />
        </div>
      </div>
    </div>
  );
}

function ToolChip({ t }: { t: ToolActivity }) {
  const img = t.status === "ok" ? imageOf(t) : null;
  const label = t.status === "running" && t.name === "image_generate" ? "Drawing an image"
    : TOOL_LABEL[t.name] ?? t.name.replace(/_/g, " ");
  const detail = t.name.startsWith("dev_") && t.name !== "dev_run"
    ? String(t.args.path ?? t.args.folder ?? "").split(/[\\/]/).slice(-2).join("/")
    : t.name === "dev_run" ? String(t.args.command ?? "")
    : Object.values(t.args).map(String).join(", ");
  return (
    <div className="space-y-2">
      <div title={t.output ?? detail}
        className={`inline-flex max-w-full items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] ${
          t.status === "error" || t.status === "denied" ? "border-warn/40 text-warn" : "border-line text-dim"}`}>
        <span className={t.status === "running" ? "animate-spin" : ""}>{TOOL_ICON[t.status]}</span>
        <span className="truncate">{label}{detail && t.name !== "image_generate" ? `: ${detail}` : ""}</span>
      </div>
      {LIVE_LOG.has(t.name) && t.status === "running" && <LiveLog />}
      {t.name === "image_generate" && t.status === "running" && (
        <PaintingPlaceholder />
      )}
      {img && (
        <a href={`/api/images/${img}`} target="_blank" rel="noreferrer" className="block w-fit">
          <img src={`/api/images/${img}`} alt={String(t.args.prompt ?? "generated image")}
            className="max-h-[420px] max-w-full rounded-xl border border-line shadow-lg shadow-black/40 hover:opacity-95" />
        </a>
      )}
    </div>
  );
}

function Message({ m }: { m: ChatMessage }) {
  const [open, setOpen] = useState(false);
  if (m.role === "system") {
    return <div className="rise mx-auto max-w-2xl rounded-xl border border-warn/40 bg-warn/5 px-4 py-2 text-sm text-warn">{m.text}</div>;
  }
  const mine = m.role === "user";
  return (
    <div className={`rise flex ${mine ? "justify-end" : "justify-start"}`}>
      <div className={`max-w-[80%] space-y-2 text-[15px] leading-relaxed ${mine
        ? "rounded-2xl rounded-br-md bg-surface2 px-4 py-2.5"
        : "rounded-2xl rounded-bl-md border border-line bg-surface px-4 py-3"}`}>
        {m.voice && <div className="text-[10px] font-semibold uppercase tracking-wider text-ok">🎙 Voice</div>}
        {m.thinking && (
          <button onClick={() => setOpen(!open)} className="block text-xs text-warn/80 hover:text-warn">
            {open ? "▾" : "▸"} {m.streaming && !m.text ? "Thinking…" : "Show reasoning"}
          </button>
        )}
        {open && m.thinking && (
          <pre className="max-h-60 overflow-auto whitespace-pre-wrap border-l-2 border-warn/40 pl-3 font-mono text-[11px] text-dim">
            {m.thinking.trim()}
          </pre>
        )}
        {m.tools.length > 0 && <div className="space-y-1.5">{m.tools.map((t, i) => <ToolChip key={i} t={t} />)}</div>}
        {(m.text || m.streaming) && (
          <div className="whitespace-pre-wrap">
            {m.text || (m.streaming && !m.thinking && !m.tools.length ? <span className="text-dim">…</span> : "")}
            {m.streaming && m.text && <span className="ml-0.5 inline-block h-4 w-1.5 animate-pulse rounded-sm bg-accent align-middle" />}
          </div>
        )}
        {!mine && !m.streaming && m.stats?.eval_s !== undefined && (
          <div className="text-[11px] text-dim">
            {m.think ? "thought · " : ""}{String(m.stats.model ?? "")} · {Number(m.stats.eval_s).toFixed(1)}s
          </div>
        )}
      </div>
    </div>
  );
}

const MAX_INPUT_PX = 200;

function greeting(name: string): string {
  const h = new Date().getHours();
  const part = h < 5 ? "Up late" : h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
  return name ? `${part}, ${name.split(" ")[0]}` : `${part}, I'm Friday`;
}

/** While a conversation is on screen, a small live Friday floats above the input: she visibly
 *  listens, thinks and talks instead of only showing text. */
function Presence({ state, onOpen }: { state: AssistantState; onOpen: () => void }) {
  if (state === "idle") return null;
  const label = state === "listening" ? "Listening…" : state === "thinking" ? "Thinking…" : "Speaking…";
  return (
    <button onClick={onOpen} title="Open talk mode"
      className="rise mx-auto mb-2 flex items-center gap-2 rounded-full border border-line bg-surface/90 py-1 pl-1 pr-4 text-xs shadow-lg shadow-black/30 backdrop-blur"
      style={{ color: STATE_COLORS[state] }}>
      <span className="h-9 w-9"><FridayOrb state={state} /></span>
      {label}
    </button>
  );
}

export function ChatPanel() {
  const messages = useFriday((s) => s.messages);
  const state = useFriday((s) => s.state);
  const connected = useFriday((s) => s.connection === "open");
  const sessionId = useFriday((s) => s.sessionId);
  const setHistory = useFriday((s) => s.setHistory);
  const voice = useFriday((s) => s.voice);
  const env = useFriday((s) => s.environment);
  const voiceReady = connected && !!voice?.ready;
  const userName = useFriday((s) => String(s.account?.profile?.name || s.account?.user?.name || ""));
  const setTalkMode = useFriday((s) => s.setTalkMode);
  const [text, setText] = useState("");
  const bottom = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const empty = messages.length === 0;
  const suggestionsVersion = useFriday((s) => s.suggestionsVersion);
  const [ideas, setIdeas] = useState<Suggestion[]>([]);
  useEffect(() => {
    if (connected && empty) api.suggestions().then(setIdeas).catch(() => {});
  }, [connected, empty, suggestionsVersion]);

  useEffect(() => { bottom.current?.scrollIntoView({ block: "end", behavior: "smooth" }); }, [messages]);

  useEffect(() => {
    if (!connected || !sessionId) return;
    let live = true;
    api.chat(sessionId).then((c) => { if (live) setHistory(sessionId, c.turns); }).catch(() => {});
    return () => { live = false; };
  }, [connected, sessionId, setHistory]);

  useEffect(() => {
    const el = input.current;
    if (!el) return;
    el.style.height = "";
    if (!text) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight + 2, MAX_INPUT_PX)}px`;
  }, [text]);

  const submit = (value = text) => {
    if (!value.trim() || !connected) return;
    send({ type: "ui.text_input", text: value });
    setText("");
  };

  const onKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      submit();
    }
  };

  const busy = state === "thinking" || state === "speaking";
  const listening = state === "listening";

  return (
    <section className="relative flex h-full min-h-0 flex-col">
      <div className="flex-1 min-h-0 overflow-y-auto">
        {empty ? (
          <div className="flex h-full flex-col items-center justify-center gap-6 px-6 pb-10">
            <div className="h-56 w-56"><FridayOrb state={state} /></div>
            <div className="text-center">
              <h2 className="text-3xl font-semibold">{greeting(userName)}<span className="grad-text">.</span></h2>
              <p className="mt-2 text-dim">
                {voice?.ready && voice.mic_on ? "Say “Friday, …” or type below." : "Type below to get started."}
                {env && !env.default ? <> Working in <span className="text-ink">{env.name}</span>.</> : null}
              </p>
            </div>
            {ideas.length > 0 && (
              <div className="w-full max-w-2xl">
                <p className="mb-2 text-xs uppercase tracking-wider text-dim"><span className="grad-text">✦</span> Friday suggests</p>
                <div className="grid gap-2 sm:grid-cols-2">
                  {ideas.map((s) => (
                    <button key={s.id} onClick={() => submit(s.action || s.title)} disabled={!connected}
                      className="rounded-xl border border-accent/30 bg-surface px-4 py-3 text-left transition hover:-translate-y-0.5 hover:border-accent/70">
                      <span className="block text-sm font-medium">{s.title}</span>
                      <span className="mt-1 block text-xs text-dim">{s.body}</span>
                    </button>
                  ))}
                </div>
              </div>
            )}
            <div className="grid w-full max-w-2xl grid-cols-1 gap-2 sm:grid-cols-2">
              {(ideas.length ? [] : SUGGESTIONS).map((s) => (
                <button key={s} onClick={() => submit(s)} disabled={!connected}
                  className="rounded-xl border border-line bg-surface px-4 py-3 text-left text-sm text-dim transition hover:-translate-y-0.5 hover:border-accent/50 hover:text-ink disabled:opacity-40">
                  {s}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="mx-auto max-w-3xl space-y-4 px-4 py-6">
            {messages.map((m) => <Message key={m.id} m={m} />)}
            <div ref={bottom} />
          </div>
        )}
      </div>

      <div className="flex flex-col px-4 pb-4">
        {!empty && <Presence state={state} onOpen={() => setTalkMode(true)} />}
        <form onSubmit={(e) => { e.preventDefault(); submit(); }}
          className="mx-auto max-w-3xl rounded-2xl border border-line bg-surface p-2 shadow-xl shadow-black/30 transition focus-within:border-accent/60">
          <textarea ref={input} rows={1} value={text} onChange={(e) => setText(e.target.value)}
            onKeyDown={onKeyDown} disabled={!connected} aria-label="Message Friday"
            placeholder={connected ? "Ask Friday anything…" : "Connecting to Friday…"}
            className="block w-full resize-none bg-transparent px-3 py-2 text-[15px] leading-6 outline-none placeholder:text-dim" />
          <div className="flex items-center gap-1.5 px-1 pt-1">
            <AddMenu disabled={!connected} />
            <ModelPicker />
            <span className="flex-1" />
            <span className="hidden text-[11px] text-dim sm:inline">Shift+Enter for a new line</span>
            {voiceReady && (
              <button type="button" onClick={() => setTalkMode(true)} title="Talk mode: a face-to-face voice conversation"
                aria-label="Talk mode"
                className="grid h-9 w-9 place-items-center rounded-full text-dim transition hover:bg-surface2 hover:text-ink">
                <svg viewBox="0 0 24 24" className="h-[18px] w-[18px]" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
                  <path d="M4 10v4M8 6v12M12 3v18M16 7v10M20 10v4" />
                </svg>
              </button>
            )}
            {voiceReady && (
              <button type="button" onClick={() => send({ type: "ui.push_to_talk" })}
                title={`Talk to Friday (${voice?.hotkey?.toUpperCase() ?? ""})`} aria-label="Talk"
                className={`grid h-9 w-9 place-items-center rounded-full transition ${
                  listening ? "bg-ok/20 text-ok ring-2 ring-ok/50 animate-pulse"
                    : voice?.mic_on ? "text-dim hover:bg-surface2 hover:text-ink" : "text-dim/50 hover:text-dim"}`}>
                <svg viewBox="0 0 24 24" className="h-[18px] w-[18px]" fill="none" stroke="currentColor" strokeWidth="2">
                  <rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
                  {!voice?.mic_on && <path d="M4 4l16 16" />}
                </svg>
              </button>
            )}
            {busy ? (
              <button type="button" onClick={() => send({ type: "ui.stop" })} aria-label="Stop"
                className="grid h-9 w-9 place-items-center rounded-full bg-warn/15 text-warn transition hover:bg-warn/25">
                <span className="block h-3 w-3 rounded-sm bg-warn" />
              </button>
            ) : (
              <button type="submit" disabled={!connected || !text.trim()} aria-label="Send"
                className="grad-bg grid h-9 w-9 place-items-center rounded-full text-bg transition hover:brightness-110 disabled:opacity-30">
                <svg viewBox="0 0 24 24" className="h-[18px] w-[18px]" fill="none" stroke="currentColor" strokeWidth="2.5">
                  <path d="M12 19V5M5 12l7-7 7 7" />
                </svg>
              </button>
            )}
          </div>
        </form>
        <p className="mt-2 text-center text-[11px]" style={{ color: STATE_COLORS[state] }}>
          {state === "idle" ? "" : state === "listening" ? "Listening…" : state === "thinking" ? "Thinking…" : "Speaking…"}
        </p>
      </div>
    </section>
  );
}
