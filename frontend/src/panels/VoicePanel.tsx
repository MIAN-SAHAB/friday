import { useEffect, useRef } from "react";
import { audioLevels, useFriday } from "../store/useFriday";
import { send } from "../ws/client";

const MODE_HINT = {
  wake: "Say “Friday, …”",
  command: "Listening for your request…",
  confirm: "Waiting for yes / no…",
  followup: "Listening for a follow-up…",
} as const;

function MicMeter() {
  const bar = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let raf = 0;
    const tick = () => {
      const fresh = performance.now() - audioLevels.micAt < 300;
      const pct = fresh ? Math.min(100, Math.sqrt(audioLevels.mic) * 300) : 0;
      if (bar.current) bar.current.style.width = `${pct}%`;
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, []);
  return (
    <div className="h-1 rounded bg-line overflow-hidden">
      <div ref={bar} className="h-full bg-ok transition-[width] duration-75" style={{ width: 0 }} />
    </div>
  );
}

function Toggle({ label, on, onChange, disabled }: {
  label: string; on: boolean; onChange: (v: boolean) => void; disabled?: boolean;
}) {
  return (
    <button onClick={() => onChange(!on)} disabled={disabled} role="switch" aria-checked={on}
      className="flex w-full items-center justify-between text-xs disabled:opacity-40">
      <span className="text-dim">{label}</span>
      <span className={`relative h-4 w-8 rounded-full border transition-colors ${
        on ? "border-accent bg-accent/30" : "border-line bg-bg"}`}>
        <span className={`absolute top-0.5 h-2.5 w-2.5 rounded-full transition-all ${
          on ? "left-[18px] bg-accent" : "left-0.5 bg-dim"}`} />
      </span>
    </button>
  );
}

export function VoicePanel() {
  const v = useFriday((s) => s.voice);
  const connected = useFriday((s) => s.connection === "open");
  const ready = !!v?.ready && connected;

  let status: string;
  if (!v || !v.enabled) status = "Voice is off (audio.enabled in config.yaml)";
  else if (v.error && !v.ready) status = v.error;
  else if (!v.ready) status = "Loading speech models…";
  else if (!v.mic_on) status = "Microphone off";
  else status = MODE_HINT[v.mode ?? "wake"];

  return (
    <section className="rounded-2xl border border-line bg-surface p-5 space-y-3">
      <div className="flex items-center justify-between">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-dim">VOICE</h2>
        <span className={`text-[10px] tracking-widest ${ready ? "text-ok" : "text-warn"}`}>
          {ready ? (v?.mic_on ? "LIVE" : "MUTED") : v?.enabled ? "STARTING" : "OFF"}
        </span>
      </div>
      <p className={`text-xs ${v?.error ? "text-warn" : ""}`}>{status}</p>
      {ready && v?.mic_on && v?.mic_silent && (
        <p className="text-xs text-warn border border-warn/40 rounded px-2 py-1.5">
          The microphone is sending only silence. It may be muted in Windows: Settings → System →
          Sound → Input{v.input_device ? ` (${v.input_device})` : ""}.
        </p>
      )}
      {ready && v?.mic_on && <MicMeter />}
      {v?.enabled && (
        <div className="space-y-2">
          <Toggle label="Microphone" on={!!v.mic_on} disabled={!ready}
            onChange={(mic) => send({ type: "ui.voice", mic })} />
          <Toggle label="Speak typed replies" on={!!v.speak_typed} disabled={!ready}
            onChange={(speak_typed) => send({ type: "ui.voice", speak_typed })} />
        </div>
      )}
      {v?.ready && (
        <p className="text-[10px] leading-relaxed text-dim">
          Push-to-talk: {v.hotkey?.toUpperCase()} or the mic button · wake: {v.wake_engine}
          <br />STT {v.stt_model} · TTS {v.tts_engine}{v.voice ? ` (${v.voice})` : ""}
          {v.input_device ? <><br />Mic: {v.input_device}</> : null}
        </p>
      )}
    </section>
  );
}
