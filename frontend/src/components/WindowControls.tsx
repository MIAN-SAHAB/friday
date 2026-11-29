import { useEffect, useState } from "react";
import { isDesktop } from "../desktop";

/** Minimize / maximize / close for the frameless desktop window (nothing in a browser). */
export function WindowControls() {
  const bridge = window.fridayDesktop;
  const [max, setMax] = useState(false);
  useEffect(() => bridge?.onMaximized?.(setMax), [bridge]);
  if (!isDesktop() || !bridge?.window) return null;
  const act = (a: "minimize" | "toggle-maximize" | "close") => () => {
    bridge.window!(a).then((m) => setMax(m)).catch(() => {});
  };
  const btn = "grid h-full w-12 place-items-center text-dim transition-colors hover:text-ink";
  return (
    <div className="no-drag flex h-10 self-start">
      <button onClick={act("minimize")} title="Minimize" aria-label="Minimize" className={`${btn} hover:bg-surface2`}>
        <svg viewBox="0 0 12 12" className="h-3 w-3" stroke="currentColor" strokeWidth="1.2"><path d="M1.5 6h9" /></svg>
      </button>
      <button onClick={act("toggle-maximize")} title={max ? "Restore" : "Maximize"} aria-label={max ? "Restore" : "Maximize"}
        className={`${btn} hover:bg-surface2`}>
        {max ? (
          <svg viewBox="0 0 12 12" className="h-3 w-3" fill="none" stroke="currentColor" strokeWidth="1.1">
            <rect x="1.5" y="3.5" width="7" height="7" rx="1" /><path d="M3.5 3.5V2.5a1 1 0 0 1 1-1h5a1 1 0 0 1 1 1v5a1 1 0 0 1-1 1h-1" />
          </svg>
        ) : (
          <svg viewBox="0 0 12 12" className="h-3 w-3" fill="none" stroke="currentColor" strokeWidth="1.1">
            <rect x="1.5" y="1.5" width="9" height="9" rx="1.2" />
          </svg>
        )}
      </button>
      <button onClick={act("close")} title="Close (Friday keeps listening in the tray)" aria-label="Close"
        className={`${btn} hover:bg-[#e81123] hover:text-white`}>
        <svg viewBox="0 0 12 12" className="h-3 w-3" stroke="currentColor" strokeWidth="1.2"><path d="M2 2l8 8M10 2l-8 8" /></svg>
      </button>
    </div>
  );
}
