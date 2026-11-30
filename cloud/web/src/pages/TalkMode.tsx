// Talk mode on the website: a full-screen voice conversation with Friday.
//  - "pc": Friday on this computer listens with its own mic and answers with its own voice; this
//          page asks her to listen (push-to-talk) and shows what's happening.
//  - "cloud": this browser listens (speech recognition) and speaks (speech synthesis); the cloud
//          model answers. Hands-free: after she answers, she listens again until you're done.
import { useEffect, useRef, useState } from "react";
import { canListen, canSpeak, listenOnce, micLevel, SentenceSplitter, Speaker, startMicMeter, stopMicMeter } from "../voice";

export type TalkState = "idle" | "listening" | "thinking" | "speaking";

export interface TalkProps {
  mode: "pc" | "cloud";
  name: string;
  // Latest exchange on screen.
  lastUser: string;
  reply: { id: string; text: string; streaming: boolean } | null;
  // Cloud: send a spoken request (resolves when the reply has finished streaming).
  send: (text: string) => Promise<void>;
  stop: () => void;
  // PC: state and audio levels reported by Friday on this computer.
  pcState: TalkState;
  pcLevel: { value: number };
  pcTalk: () => void;
  onClose: () => void;
}

const THINKING = ["Hmm, let me think…", "One moment…", "Working on it…", "Let me see…"];
const DONE = /^(stop( listening)?|that'?s (all|it)|thanks?( you)?,? (that'?s all|bye)|bye|goodbye|never ?mind)\W*$/i;

function Orb({ state, level }: { state: TalkState; level: { value: number } }) {
  const el = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let raf = 0;
    const tick = () => {
      el.current?.style.setProperty("--lvl", String(level.value));
      raf = requestAnimationFrame(tick);
    };
    tick();
    return () => cancelAnimationFrame(raf);
  }, [level]);
  return (
    <div ref={el} className={`orb talk-orb orb-${state}`} aria-hidden>
      <span className="orb-wave" /><span className="orb-wave orb-wave2" />
      <span className="orb-ring" /><span className="orb-ring orb-ring2" /><span className="orb-core" />
    </div>
  );
}

export default function TalkMode(p: TalkProps) {
  const [state, setState] = useState<TalkState>("idle");
  const [caption, setCaption] = useState("");
  const [error, setError] = useState("");
  const [handsFree, setHandsFree] = useState(true);
  const speaker = useRef(new Speaker());
  const splitter = useRef(new SentenceSplitter());
  const spokenLen = useRef(0);
  const listening = useRef<{ cancel: () => void } | null>(null);
  const alive = useRef(true);
  const level = useRef({ value: 0 });
  const thinking = useRef(THINKING[0]);
  const oldReply = useRef<string | undefined>(undefined);  // the answer already on screen

  const cloud = p.mode === "cloud";
  const replyRef = useRef(p.reply);
  replyRef.current = p.reply;
  const shown: TalkState = cloud ? state : p.pcState;

  // Orb level: mic while listening, her voice while speaking.
  useEffect(() => {
    let raf = 0;
    const tick = () => {
      level.current.value = !cloud ? (p.pcLevel.value *= 0.93)
        : state === "listening" ? micLevel.value : state === "speaking" ? speaker.current.level : 0;
      raf = requestAnimationFrame(tick);
    };
    tick();
    return () => cancelAnimationFrame(raf);
  }, [cloud, state, p.pcLevel]);

  const listen = async () => {
    if (!cloud) { p.pcTalk(); return; }
    speaker.current.stop();
    listening.current?.cancel();
    setError("");
    setCaption("");
    setState("listening");
    try {
      await startMicMeter();
      const l = listenOnce(setCaption);
      listening.current = l;
      const text = await l.done;
      listening.current = null;
      if (!alive.current) return;
      if (!text) { setState("idle"); return; }
      if (DONE.test(text)) { setState("idle"); setCaption(""); speaker.current.say("Okay, I'm here if you need me."); return; }
      thinking.current = THINKING[Math.floor(Math.random() * THINKING.length)];
      setState("thinking");
      splitter.current = new SentenceSplitter();
      spokenLen.current = 0;
      oldReply.current = replyRef.current?.id;
      await p.send(text);
    } catch (err) {
      setError((err as Error).message);
      setState("idle");
    }
  };

  // Speak the cloud reply sentence by sentence while it streams in.
  useEffect(() => {
    if (!cloud || !p.reply || state === "listening" || state === "idle") return;
    if (p.reply.id === oldReply.current) return;
    const fresh = p.reply.text.slice(spokenLen.current);
    spokenLen.current = p.reply.text.length;
    const sentences = splitter.current.feed(fresh);
    if (!p.reply.streaming) sentences.push(...splitter.current.flush());
    if (sentences.length) setState("speaking");
    sentences.forEach((s) => speaker.current.say(s));
    if (!p.reply.streaming && !speaker.current.speaking) setState("idle");
  }, [cloud, p.reply, state]);

  // When she finishes talking: listen again (hands-free) or wait.
  useEffect(() => {
    speaker.current.onIdle = () => {
      if (!alive.current || p.reply?.streaming) return;
      setState("idle");
      if (handsFree && cloud) setTimeout(() => { if (alive.current) void listen(); }, 350);
    };
  });

  // Start listening as soon as talk mode opens, like turning to face someone.
  useEffect(() => {
    alive.current = true;
    if (!cloud || canListen) void listen();
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") p.onClose(); };
    window.addEventListener("keydown", esc);
    return () => {
      alive.current = false;
      window.removeEventListener("keydown", esc);
      listening.current?.cancel();
      speaker.current.stop();
      stopMicMeter();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cloud]);

  const stopAll = () => { speaker.current.stop(); listening.current?.cancel(); p.stop(); setState("idle"); };

  const line = cloud && !canListen ? "Voice needs Chrome or Edge in this browser. You can still type."
    : shown === "listening" ? (p.name ? `I'm listening, ${p.name}…` : "I'm listening…")
    : shown === "thinking" ? thinking.current
    : shown === "speaking" ? "" : cloud ? "Tap the mic to talk" : "Tap the mic or say “Friday”";
  const heard = cloud && state === "listening" ? caption : p.lastUser;

  return (
    <div className="fixed inset-0 z-50 flex flex-col items-center justify-between bg-bg/95 px-6 py-8 backdrop-blur-xl" role="dialog" aria-label="Talk to Friday">
      <div className="flex w-full max-w-3xl items-center justify-between">
        <span className="text-xs text-dim">{cloud ? "Cloud voice · this browser's mic" : "Friday on your PC · its own mic and voice"}</span>
        <button onClick={p.onClose} className="rounded-full border border-line px-4 py-2 text-sm text-dim transition hover:text-ink">Done</button>
      </div>

      <div className="flex flex-col items-center gap-6">
        <Orb state={shown} level={level.current} />
        <p className="min-h-[1.75rem] text-center text-lg text-dim">{line}</p>
        {error && <p className="text-sm text-danger">{error}</p>}
      </div>

      <div className="w-full max-w-2xl space-y-3 text-center">
        {heard && <p className="text-sm text-dim">“{heard}”</p>}
        {p.reply?.text && shown !== "listening" && (
          <p className="max-h-40 overflow-y-auto text-xl leading-relaxed">{p.reply.text}</p>
        )}
        <div className="flex items-center justify-center gap-3 pt-4">
          <button onClick={() => void listen()} disabled={cloud && !canListen} aria-label="Talk"
            className={`grid h-16 w-16 place-items-center rounded-full transition disabled:opacity-40 ${
              shown === "listening" ? "bg-ok/20 text-ok ring-4 ring-ok/40" : "grad-bg text-bg hover:brightness-110"}`}>
            <svg viewBox="0 0 24 24" className="h-7 w-7" fill="none" stroke="currentColor" strokeWidth="2">
              <rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
            </svg>
          </button>
          {(shown === "thinking" || shown === "speaking") && (
            <button onClick={stopAll} aria-label="Stop"
              className="grid h-16 w-16 place-items-center rounded-full bg-warn/15 transition hover:bg-warn/25">
              <span className="block h-4 w-4 rounded-sm bg-warn" />
            </button>
          )}
        </div>
        {cloud && canListen && (
          <label className="flex items-center justify-center gap-2 pt-2 text-xs text-dim">
            <input type="checkbox" checked={handsFree} onChange={(e) => setHandsFree(e.target.checked)} />
            Keep listening after she answers (say “that's all” to finish)
          </label>
        )}
        {cloud && !canSpeak && <p className="text-xs text-dim">This browser can't speak; replies show as text.</p>}
      </div>
    </div>
  );
}
