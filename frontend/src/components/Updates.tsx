// App updates (desktop app only): a banner when a new version is ready, and the Settings card.
import { useEffect, useState } from "react";
import type { UpdateStatus } from "../desktop";

export function useUpdate(): UpdateStatus | null {
  const [s, setS] = useState<UpdateStatus | null>(null);
  useEffect(() => {
    const d = window.fridayDesktop;
    if (!d?.update || !d.onUpdate) return;
    d.update("status").then((v) => typeof v === "object" && setS(v)).catch(() => {});
    return d.onUpdate(setS);
  }, []);
  return s;
}

const install = () => window.fridayDesktop?.update?.("install");
const check = () => window.fridayDesktop?.update?.("check");

export function UpdateBanner() {
  const s = useUpdate();
  const [hidden, setHidden] = useState(false);
  if (!s || s.state !== "ready" || hidden) return null;
  return (
    <div className="rise mx-4 mt-1 flex items-center gap-3 rounded-xl border border-accent/40 bg-accent/10 px-4 py-2 text-sm">
      <span className="grad-text">✦</span>
      <span className="flex-1">Friday {s.available} is ready. Restart to update; your chats and settings stay.</span>
      <button onClick={() => setHidden(true)} className="text-dim hover:text-ink">Later</button>
      <button onClick={install} className="grad-bg rounded-full px-4 py-1.5 font-semibold text-bg hover:brightness-110">Restart now</button>
    </div>
  );
}

export function UpdatesCard() {
  const s = useUpdate();
  if (!s) return null;
  const line = {
    dev: "Updates are handled by the installed app; this copy runs from source (git pull to update).",
    idle: "Friday checks for updates when she starts and every few hours.",
    checking: "Checking for updates…",
    none: "You're on the latest version.",
    downloading: `Downloading Friday ${s.available ?? ""}… ${s.percent}%`,
    ready: `Friday ${s.available} is downloaded and ready to install.`,
    error: `Couldn't check for updates: ${s.error}`,
  }[s.state];
  return (
    <section className="rounded-2xl border border-line bg-surface p-5">
      <div className="flex items-center justify-between">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-dim">Updates</h2>
        <span className="text-xs text-dim">Version {s.version}</span>
      </div>
      <p className={`mt-3 text-sm ${s.state === "error" ? "text-warn" : ""}`}>{line}</p>
      {s.state === "downloading" && (
        <div className="mt-3 h-1 overflow-hidden rounded bg-line">
          <div className="grad-bg h-full transition-all" style={{ width: `${s.percent}%` }} />
        </div>
      )}
      <div className="mt-4">
        {s.state === "ready" ? (
          <button onClick={install} className="grad-bg rounded-full px-5 py-2 text-sm font-semibold text-bg hover:brightness-110">Restart and update</button>
        ) : s.state !== "dev" && (
          <button onClick={check} disabled={s.state === "checking" || s.state === "downloading"}
            className="rounded-full border border-line px-5 py-2 text-sm transition hover:bg-surface2 disabled:opacity-40">
            Check for updates
          </button>
        )}
      </div>
    </section>
  );
}
