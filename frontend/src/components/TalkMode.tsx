// Talk mode: a full-screen voice conversation. Friday's orb reacts to your voice while she
// listens and to her own voice while she speaks; captions show what was heard and what she says.
import { useEffect, useMemo, useRef } from "react";
import { audioLevels, useFriday } from "../store/useFriday";
import { send } from "../ws/client";
import { FridayOrb, STATE_COLORS } from "./orb/FridayOrb";

const THINKING = ["Hmm, let me think…", "One moment…", "Working on it…", "Let me see…"];

function Wave({ source }: { source: "mic" | "tts" }) {
  const bars = useRef<(HTMLSpanElement | null)[]>([]);
  useEffect(() => {
    let raf = 0;
    const tick = () => {
      const now = performance.now();
      const fresh = now - (source === "mic" ? audioLevels.micAt : audioLevels.ttsAt) < 300;
      const lvl = fresh ? Math.min(1, Math.sqrt(source === "mic" ? audioLevels.mic : audioLevels.tts) * 3.2) : 0;
      bars.current.forEach((b, i) => {
        if (!b) return;
        const wobble = 0.55 + 0.45 * Math.sin(now / 140 + i * 1.7);
        b.style.transform = `scaleY(${0.12 + lvl * wobble})`;
      });
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [source]);
  return (
    <div className="flex h-10 items-center gap-1" aria-hidden>
      {Array.from({ length: 9 }, (_, i) => (
        <span key={i} ref={(el) => { bars.current[i] = el; }}
          className="block h-full w-1.5 origin-center rounded-full bg-current transition-transform duration-75" />
      ))}
    </div>
  );
}

export function TalkMode() {
  const on = useFriday((s) => s.talkMode);
  const setTalkMode = useFriday((s) => s.setTalkMode);
  const state = useFriday((s) => s.state);
  const voice = useFriday((s) => s.voice);
  const name = useFriday((s) => String(s.account?.profile?.name || s.account?.user?.name || ""));
  const messages = useFriday((s) => s.messages);
  const lastUser = [...messages].reverse().find((m) => m.role === "user");
  const lastReply = [...messages].reverse().find((m) => m.role === "assistant");
  const thinkingLine = useMemo(() => THINKING[Math.floor(Math.random() * THINKING.length)], [lastUser?.id]);
  const ready = !!voice?.ready;

  useEffect(() => {
    if (!on) return;
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setTalkMode(false); };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [on, setTalkMode]);

  // Opening talk mode starts listening right away, like turning to face someone.
  useEffect(() => {
    if (on && ready && state === "idle") send({ type: "ui.push_to_talk" });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [on]);

  if (!on) return null;

  const line = !ready ? "Voice is still starting up…"
    : state === "listening" ? (name ? `I'm listening, ${name}…` : "I'm listening…")
    : state === "thinking" ? thinkingLine
    : state === "speaking" ? ""
    : "Tap the mic or say “Friday”";

  return (
    <div className="fixed inset-0 z-50 flex flex-col items-center justify-between bg-bg/95 px-6 py-10 backdrop-blur-xl" role="dialog" aria-label="Talk to Friday">
      <div className="flex w-full max-w-3xl justify-end">
        <button onClick={() => setTalkMode(false)} aria-label="Close talk mode"
          className="rounded-full border border-line px-4 py-2 text-sm text-dim transition hover:text-ink">Done</button>
      </div>

      <div className="flex flex-col items-center gap-6">
        <div className={`h-80 w-80 transition-transform duration-500 ${state === "listening" ? "scale-110" : ""}`}>
          <FridayOrb state={state} />
        </div>
        <div className="h-10" style={{ color: STATE_COLORS[state] }}>
          {state === "listening" ? <Wave source="mic" /> : state === "speaking" ? <Wave source="tts" /> : null}
        </div>
        <p className="min-h-[1.75rem] text-lg" style={{ color: STATE_COLORS[state] }}>{line}</p>
      </div>

      <div className="w-full max-w-2xl space-y-3 text-center">
        {lastUser && <p className="text-sm text-dim">“{lastUser.text}”</p>}
        {lastReply?.text && (state === "speaking" || state === "idle" || state === "listening") && (
          <p className="max-h-40 overflow-y-auto text-xl leading-relaxed">{lastReply.text}</p>
        )}
        <div className="flex justify-center gap-3 pt-4">
          <button onClick={() => send({ type: "ui.push_to_talk" })} disabled={!ready} aria-label="Talk"
            className={`grid h-16 w-16 place-items-center rounded-full transition disabled:opacity-40 ${
              state === "listening" ? "bg-ok/20 text-ok ring-4 ring-ok/40" : "grad-bg text-bg hover:brightness-110"}`}>
            <svg viewBox="0 0 24 24" className="h-7 w-7" fill="none" stroke="currentColor" strokeWidth="2">
              <rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
            </svg>
          </button>
          {(state === "thinking" || state === "speaking") && (
            <button onClick={() => send({ type: "ui.stop" })} aria-label="Stop"
              className="grid h-16 w-16 place-items-center rounded-full bg-warn/15 transition hover:bg-warn/25">
              <span className="block h-4 w-4 rounded-sm bg-warn" />
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
