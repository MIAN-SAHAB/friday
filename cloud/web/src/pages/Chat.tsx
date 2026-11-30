import { useCallback, useEffect, useRef, useState } from "react";
import { api, type ChatSummary, type Me, type PublicConfig, sendCloudChat } from "../api";
import { Link, Logo, navigate } from "../ui";
import TalkMode from "./TalkMode";

// The website talks to Friday two ways:
//  - "pc":    the Friday app running on this computer (ws://127.0.0.1:8765), same account.
//             Everything runs locally; tools, files and memory all work; chats stay on the PC.
//  - "cloud": Gemini through this site (/api/chats), saved to the account.
const LOCAL_WS = "ws://127.0.0.1:8765/ws";

type Mode = "pc" | "cloud";
type Presence = "idle" | "listening" | "thinking" | "speaking";
interface Tool { name: string; ok?: boolean }
interface Bubble { id: string; role: "user" | "assistant"; text: string; tools: Tool[]; streaming?: boolean; error?: boolean }
interface Confirm { id: string; summary: string }
type LocalState = "checking" | "ok" | "off" | "locked" | "other";

function greeting(name: string): string {
  const h = new Date().getHours();
  const part = h < 5 ? "Up late" : h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
  return name ? `${part}, ${name}` : part;
}

/** Friday's face on the web: a glowing orb that breathes, swirls while thinking and pulses while
 *  she talks. */
function Orb({ presence, size = 120 }: { presence: Presence; size?: number }) {
  return (
    <div className={`orb orb-${presence}`} style={{ width: size, height: size }} aria-hidden>
      <span className="orb-ring" /><span className="orb-ring orb-ring2" /><span className="orb-core" />
    </div>
  );
}

function useLocalFriday(me: Me) {
  const [state, setState] = useState<LocalState>("checking");
  const [other, setOther] = useState("");
  const ws = useRef<WebSocket | null>(null);
  const handler = useRef<(ev: Record<string, unknown>) => void>(() => {});

  const connect = useCallback(() => {
    ws.current?.close();
    setState("checking");
    let opened = false;
    let sock: WebSocket;
    try { sock = new WebSocket(LOCAL_WS); } catch { setState("off"); return; }
    ws.current = sock;
    const timer = setTimeout(() => { if (!opened) { sock.close(); setState("off"); } }, 2500);
    sock.onmessage = (m) => {
      let ev: Record<string, unknown>;
      try { ev = JSON.parse(m.data); } catch { return; }
      if (ev.type === "hello") {
        opened = true;
        clearTimeout(timer);
        const acct = ev.account as { user?: { id: string; email: string } } | null;
        if (ev.locked) setState("locked");
        else if (acct?.user && acct.user.id !== me.user.id) { setOther(acct.user.email); setState("other"); }
        else setState("ok");
        return;
      }
      handler.current(ev);
    };
    sock.onerror = () => { clearTimeout(timer); if (!opened) setState("off"); };
    sock.onclose = () => { clearTimeout(timer); if (opened) setState("off"); };
  }, [me.user.id]);

  useEffect(() => { connect(); return () => ws.current?.close(); }, [connect]);
  const send = (msg: object) => ws.current?.readyState === WebSocket.OPEN && ws.current.send(JSON.stringify(msg));
  return { state, other, retry: connect, send, handler };
}

export default function Chat({ me, config }: { me: Me; config: PublicConfig | null }) {
  const name = String(me.profile.answers.name || me.user.name || "");
  const local = useLocalFriday(me);
  const [mode, setMode] = useState<Mode>("cloud");
  const [chats, setChats] = useState<ChatSummary[]>([]);
  const [chatId, setChatId] = useState<string | null>(null);
  const [msgs, setMsgs] = useState<Bubble[]>([]);
  const [text, setText] = useState("");
  const [presence, setPresence] = useState<Presence>("idle");
  const [confirm, setConfirm] = useState<Confirm | null>(null);
  const [error, setError] = useState("");
  const [sidebar, setSidebar] = useState(false);
  const abort = useRef<AbortController | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const cloudOn = !!config?.ai;
  const [talk, setTalk] = useState(false);
  const pcLevel = useRef({ value: 0 });

  // Prefer the PC when it's there.
  useEffect(() => {
    if (local.state === "ok") setMode("pc");
    else if (local.state !== "checking") setMode("cloud");
  }, [local.state]);

  const loadChats = useCallback(() => { api.chats().then(setChats).catch(() => {}); }, []);
  useEffect(loadChats, [loadChats]);
  useEffect(() => { bottom.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs]);
  useEffect(() => {
    const el = input.current;
    if (!el) return;
    el.style.height = "";
    if (!text) return;
    el.style.height = "0px";
    el.style.height = `${Math.min(el.scrollHeight + 2, 200)}px`;
  }, [text]);

  const patchLast = (fn: (b: Bubble) => Bubble) =>
    setMsgs((m) => { if (!m.length) return m; const c = m.slice(); c[c.length - 1] = fn(c[c.length - 1]); return c; });

  // Events from the PC's Friday.
  local.handler.current = (ev) => {
    switch (ev.type) {
      case "state":
        setPresence(ev.state === "thinking" ? "thinking" : ev.state === "speaking" ? "speaking"
          : ev.state === "listening" ? "listening" : "idle");
        break;
      case "audio.level":  // her mic while listening, her voice while speaking
        pcLevel.current.value = Math.min(1, Math.sqrt(Number(ev.rms) || 0) * 3.2);
        break;
      case "llm.token":
        setPresence("speaking");
        patchLast((b) => (b.role === "assistant" ? { ...b, text: b.text + String(ev.text) } : b));
        break;
      case "llm.retract":
        patchLast((b) => (b.role === "assistant" ? { ...b, text: "" } : b));
        break;
      case "tool.call":
        patchLast((b) => (b.role === "assistant" ? { ...b, tools: [...b.tools, { name: String(ev.name) }] } : b));
        break;
      case "tool.result":
        patchLast((b) => (b.role === "assistant" ? { ...b, tools: b.tools.map((t, i) =>
          i === b.tools.length - 1 ? { ...t, ok: !!ev.ok } : t) } : b));
        break;
      case "transcript":
        if (ev.role === "user" && ev.source === "voice") {  // spoken to the PC's mic
          const stamp = Date.now();
          setMsgs((m) => [...m, { id: `u${stamp}`, role: "user", text: String(ev.text), tools: [] },
            { id: `a${stamp}`, role: "assistant", text: "", tools: [], streaming: true }]);
        }
        if (ev.role === "assistant" && ev.final) {
          patchLast((b) => (b.role === "assistant" ? { ...b, text: String(ev.text), streaming: false } : b));
          setPresence("idle");
        }
        break;
      case "confirm.request":
        setConfirm({ id: String(ev.id), summary: String(ev.summary) });
        break;
      case "confirm.closed":
        setConfirm(null);
        break;
      case "llm.cancelled":
        patchLast((b) => ({ ...b, streaming: false }));
        setPresence("idle");
        break;
      case "error":
        patchLast((b) => (b.role === "assistant" ? { ...b, text: b.text || String(ev.message), streaming: false, error: true } : b));
        setPresence("idle");
        break;
    }
  };

  const busy = (presence !== "idle" && presence !== "listening") || msgs.some((m) => m.streaming);

  const submit = async (value?: string, voice = false) => {
    const t = (value ?? text).trim();
    if (!t || busy) return;
    setText("");
    setError("");
    const stamp = Date.now();
    setMsgs((m) => [...m, { id: `u${stamp}`, role: "user", text: t, tools: [] },
      { id: `a${stamp}`, role: "assistant", text: "", tools: [], streaming: true }]);
    setPresence("thinking");
    if (mode === "pc") {
      local.send({ type: "ui.text_input", text: t });
      return;
    }
    abort.current = new AbortController();
    try {
      const id = await sendCloudChat(t, chatId, (piece) => {
        setPresence("speaking");
        patchLast((b) => ({ ...b, text: b.text + piece }));
      }, abort.current.signal, voice);
      if (!chatId) { setChatId(id); loadChats(); }
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        patchLast((b) => ({ ...b, text: b.text || (err as Error).message, error: true }));
      }
    } finally {
      patchLast((b) => ({ ...b, streaming: false }));
      setPresence("idle");
    }
  };

  const stop = () => {
    if (mode === "pc") local.send({ type: "ui.stop" });
    else abort.current?.abort();
  };

  const openChat = async (id: string) => {
    setSidebar(false);
    setMode("cloud");
    try {
      const c = await api.chat(id);
      setChatId(c.id);
      setMsgs(c.messages.map((m, i) => ({ id: `${c.id}-${i}`, role: m.role, text: m.text, tools: [] })));
    } catch (err) { setError((err as Error).message); }
  };

  const newChat = () => { setSidebar(false); setChatId(null); setMsgs([]); setError(""); input.current?.focus(); };

  const removeChat = async (id: string) => {
    await api.deleteChat(id).catch(() => {});
    if (id === chatId) newChat();
    loadChats();
  };

  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void submit(); }
  };

  const canSend = mode === "pc" ? local.state === "ok" : cloudOn;
  const status = mode === "pc" ? "Friday on your PC · private, with your files and memory"
    : cloudOn ? "Cloud (Gemini) · saved to your account" : "Cloud chat isn't set up yet";
  const ideas = [
    "Plan my day in three steps",
    "Give me a quick idea for dinner tonight",
    "Help me write a friendly follow-up email",
    "Teach me one useful thing in 60 seconds",
  ];

  return (
    <div className="flex h-[100dvh] overflow-hidden">
      {/* chat list */}
      <aside className={`${sidebar ? "fixed inset-0 z-30 flex" : "hidden"} w-full flex-col border-r border-line bg-surface/95 p-4 backdrop-blur md:static md:flex md:w-72`}>
        <div className="flex items-center justify-between">
          <Logo />
          <button className="rounded-lg px-2 py-1 text-dim hover:bg-surface2 md:hidden" onClick={() => setSidebar(false)} aria-label="Close">✕</button>
        </div>
        <button onClick={newChat} className="mt-6 rounded-xl border border-line px-4 py-2.5 text-left text-sm transition hover:border-accent/60 hover:bg-surface2">＋ New chat</button>
        <p className="mt-6 mb-2 text-[11px] uppercase tracking-wider text-dim">Cloud chats</p>
        <div className="-mx-1 flex-1 space-y-0.5 overflow-y-auto">
          {chats.length === 0 && <p className="px-1 text-xs text-dim">Nothing yet.</p>}
          {chats.map((c) => (
            <div key={c.id} className={`group flex items-center rounded-lg px-1 ${c.id === chatId ? "bg-surface2" : "hover:bg-surface2/60"}`}>
              <button onClick={() => void openChat(c.id)} className="flex-1 truncate px-2 py-2 text-left text-sm">{c.title}</button>
              <button onClick={() => void removeChat(c.id)} aria-label="Delete chat"
                className="px-2 text-dim opacity-0 transition hover:text-danger group-hover:opacity-100">✕</button>
            </div>
          ))}
        </div>
        <p className="mt-3 text-[11px] leading-relaxed text-dim">Chats with Friday on your PC are saved in the app on that PC.</p>
        <div className="mt-4 flex items-center justify-between border-t border-line pt-4 text-sm">
          <Link to="/account" className="truncate text-dim hover:text-ink">{me.user.guest ? "Guest" : (name || me.user.email)}</Link>
          <Link to="/download" className="text-dim hover:text-ink">Get the app</Link>
        </div>
      </aside>

      <main className="relative flex min-w-0 flex-1 flex-col">
        <header className="flex items-center gap-3 border-b border-line px-4 py-3">
          <button className="rounded-lg px-2 py-1 text-dim hover:bg-surface2 md:hidden" onClick={() => setSidebar(true)} aria-label="Chats">☰</button>
          <div className="flex rounded-full border border-line p-0.5 text-xs">
            <button onClick={() => local.state === "ok" ? setMode("pc") : local.retry()}
              className={`rounded-full px-3 py-1.5 transition ${mode === "pc" ? "grad-bg font-semibold text-bg" : "text-dim hover:text-ink"}`}>
              Your PC
            </button>
            <button onClick={() => setMode("cloud")} disabled={!cloudOn}
              className={`rounded-full px-3 py-1.5 transition ${mode === "cloud" ? "grad-bg font-semibold text-bg" : "text-dim hover:text-ink"}`}>
              Cloud
            </button>
          </div>
          <span className="hidden truncate text-xs text-dim sm:inline">{status}</span>
          <span className="flex-1" />
          {me.user.guest && (
            <button onClick={() => navigate("/signup")} className="rounded-full border border-accent/50 px-3 py-1.5 text-xs text-accent hover:bg-accent/10">
              Save your stuff: create account
            </button>
          )}
        </header>

        {mode === "pc" && local.state !== "ok" && (
          <div className="mx-4 mt-3 rounded-xl border border-warn/40 bg-warn/10 px-4 py-3 text-sm text-warn">
            {local.state === "checking" ? "Looking for Friday on this PC…"
              : local.state === "locked" ? "Friday on this PC isn't signed in yet. Open the app and sign in."
              : local.state === "other" ? `Friday on this PC is signed in as ${local.other}, not this account.`
              : <>Friday isn't running on this PC. <Link to="/download" className="underline">Get the app</Link> or open it, then <button className="underline" onClick={local.retry}>try again</button>. Your browser may ask to allow access to apps on this device.</>}
          </div>
        )}

        <div className="flex-1 overflow-y-auto">
          {msgs.length === 0 ? (
            <div className="flex h-full flex-col items-center justify-center gap-6 px-6 pb-16 text-center">
              <Orb presence={presence} size={140} />
              <div>
                <h1 className="text-3xl font-semibold sm:text-4xl">{greeting(name)}<span className="grad-text">.</span></h1>
                <p className="mt-2 text-dim">What's on your mind?</p>
              </div>
              <div className="grid w-full max-w-2xl gap-2 sm:grid-cols-2">
                {ideas.map((s) => (
                  <button key={s} onClick={() => void submit(s)} disabled={!canSend}
                    className="rounded-xl border border-line bg-surface px-4 py-3 text-left text-sm text-dim transition hover:-translate-y-0.5 hover:border-accent/50 hover:text-ink disabled:opacity-40">
                    {s}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="mx-auto max-w-3xl space-y-5 px-4 py-6">
              {msgs.map((m) => m.role === "user" ? (
                <div key={m.id} className="flex justify-end">
                  <p className="max-w-[85%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-surface2 px-4 py-2.5">{m.text}</p>
                </div>
              ) : (
                <div key={m.id} className="flex gap-3">
                  <div className="mt-0.5 shrink-0"><Orb presence={m.streaming ? presence : "idle"} size={28} /></div>
                  <div className="min-w-0 flex-1 space-y-2">
                    {m.tools.length > 0 && (
                      <div className="flex flex-wrap gap-1.5">
                        {m.tools.map((t, i) => (
                          <span key={i} className="rounded-full border border-line px-2.5 py-0.5 text-[11px] text-dim">
                            {t.ok === undefined ? "◌" : t.ok ? "✓" : "✗"} {t.name.replace(/_/g, " ")}
                          </span>
                        ))}
                      </div>
                    )}
                    {m.text ? (
                      <p className={`whitespace-pre-wrap leading-relaxed ${m.error ? "text-warn" : ""}`}>{m.text}</p>
                    ) : m.streaming ? (
                      <span className="typing" aria-label="Friday is thinking"><i /><i /><i /></span>
                    ) : null}
                  </div>
                </div>
              ))}
              <div ref={bottom} />
            </div>
          )}
        </div>

        {confirm && (
          <div className="mx-auto mb-3 w-full max-w-3xl px-4">
            <div className="rounded-2xl border border-accent/40 bg-surface p-4">
              <p className="text-sm">Friday wants to: <b>{confirm.summary}</b></p>
              <div className="mt-3 flex gap-2">
                <button className="grad-bg rounded-full px-4 py-1.5 text-sm font-semibold text-bg" onClick={() => { local.send({ type: "confirm.response", id: confirm.id, approved: true }); setConfirm(null); }}>Allow</button>
                <button className="rounded-full border border-line px-4 py-1.5 text-sm" onClick={() => { local.send({ type: "confirm.response", id: confirm.id, approved: false }); setConfirm(null); }}>Don't</button>
              </div>
            </div>
          </div>
        )}

        <div className="px-4 pb-4">
          {error && <p className="mx-auto mb-2 max-w-3xl text-sm text-danger">{error}</p>}
          <form onSubmit={(e) => { e.preventDefault(); void submit(); }}
            className="mx-auto flex max-w-3xl items-end gap-2 rounded-2xl border border-line bg-surface p-2 shadow-xl shadow-black/30 transition focus-within:border-accent/60">
            <textarea ref={input} rows={1} value={text} onChange={(e) => setText(e.target.value)} onKeyDown={onKey}
              disabled={!canSend} aria-label="Message Friday"
              placeholder={canSend ? "Message Friday…" : mode === "pc" ? "Waiting for Friday on your PC…" : "Cloud chat isn't available"}
              className="block max-h-[200px] flex-1 resize-none bg-transparent px-3 py-2 text-[15px] leading-6 outline-none placeholder:text-dim" />
            <button type="button" onClick={() => setTalk(true)} disabled={!canSend} aria-label="Talk to Friday"
              title={mode === "pc" ? "Talk to Friday (uses your PC's microphone)" : "Talk to Friday (uses this browser's microphone)"}
              className={`grid h-10 w-10 place-items-center rounded-full transition disabled:opacity-30 ${
                presence === "listening" ? "bg-ok/20 text-ok ring-2 ring-ok/50" : "text-dim hover:bg-surface2 hover:text-ink"}`}>
              <svg viewBox="0 0 24 24" className="h-[19px] w-[19px]" fill="none" stroke="currentColor" strokeWidth="2">
                <rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
              </svg>
            </button>
            {busy ? (
              <button type="button" onClick={stop} aria-label="Stop"
                className="grid h-10 w-10 place-items-center rounded-full bg-warn/15 transition hover:bg-warn/25">
                <span className="block h-3 w-3 rounded-sm bg-warn" />
              </button>
            ) : (
              <button type="submit" disabled={!canSend || !text.trim()} aria-label="Send"
                className="grad-bg grid h-10 w-10 place-items-center rounded-full text-bg transition hover:brightness-110 disabled:opacity-30">
                <svg viewBox="0 0 24 24" className="h-[18px] w-[18px]" fill="none" stroke="currentColor" strokeWidth="2.5"><path d="M12 19V5M5 12l7-7 7 7" /></svg>
              </button>
            )}
          </form>
          <p className="mt-2 text-center text-[11px] text-dim">
            {mode === "cloud" ? "Cloud replies come from Google's Gemini. Friday on your PC keeps everything private." : "Shift+Enter for a new line"}
          </p>
        </div>
      </main>

      {talk && (() => {
        const lastUser = [...msgs].reverse().find((m) => m.role === "user");
        const reply = [...msgs].reverse().find((m) => m.role === "assistant");
        return (
          <TalkMode
            mode={mode} name={name.split(" ")[0]}
            lastUser={lastUser?.text ?? ""}
            reply={reply ? { id: reply.id, text: reply.text, streaming: !!reply.streaming } : null}
            send={(t) => submit(t, true)}
            stop={stop}
            pcState={presence}
            pcLevel={pcLevel.current}
            pcTalk={() => local.send({ type: "ui.push_to_talk" })}
            onClose={() => setTalk(false)} />
        );
      })()}
    </div>
  );
}
