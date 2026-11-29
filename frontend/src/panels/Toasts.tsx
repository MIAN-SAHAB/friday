import { useEffect, useRef } from "react";
import { go } from "../nav";
import { useFriday } from "../store/useFriday";
import { send } from "../ws/client";

/** Short two-tone chime via Web Audio (no audio files needed). */
function chime() {
  try {
    const ctx = new AudioContext();
    [880, 1320].forEach((freq, i) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.frequency.value = freq;
      gain.gain.setValueAtTime(0.0001, ctx.currentTime + i * 0.18);
      gain.gain.exponentialRampToValueAtTime(0.2, ctx.currentTime + i * 0.18 + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + i * 0.18 + 0.35);
      osc.connect(gain).connect(ctx.destination);
      osc.start(ctx.currentTime + i * 0.18);
      osc.stop(ctx.currentTime + i * 0.18 + 0.4);
    });
    setTimeout(() => void ctx.close(), 1200);
  } catch { /* audio blocked until the user interacts with the page */ }
}

/** Reminder / timer pop-ups (Windows also shows a native notification). */
export function Toasts() {
  const toasts = useFriday((s) => s.toasts);
  const dismiss = useFriday((s) => s.dismissToast);
  const seen = useRef(0);

  useEffect(() => {
    if (toasts.length > seen.current) chime();
    seen.current = toasts.length;
  }, [toasts.length]);

  return (
    <div className="fixed right-4 bottom-4 z-40 space-y-2 w-72">
      {toasts.map((t) => (
        <div key={t.id} role="alert"
          className={`rise rounded-xl border bg-surface/95 p-3 shadow-lg shadow-black/50 ${t.action ? "border-accent/60" : "border-warn"}`}>
          <div className="flex justify-between items-start gap-2">
            <div>
              <p className={`text-[10px] tracking-[0.3em] ${t.action ? "grad-text" : "text-warn"}`}>{t.title.toUpperCase()}</p>
              <p className="text-sm mt-1">{t.body}</p>
            </div>
            <button onClick={() => dismiss(t.id)} className="text-dim hover:text-ink">✕</button>
          </div>
          {t.action && (
            <button onClick={() => { send({ type: "ui.text_input", text: t.action! }); dismiss(t.id); go("chat"); }}
              className="grad-bg mt-2 rounded-full px-3 py-1 text-xs font-semibold text-bg">Do it</button>
          )}
        </div>
      ))}
    </div>
  );
}
