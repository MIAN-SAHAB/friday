import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { useFriday } from "../store/useFriday";
import type { CalendarDay, CalendarStatus } from "../ws/protocol";

const hm = (iso: string) => new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
const dayLabel = (iso: string) => {
  const d = new Date(iso + "T00:00:00");
  const today = new Date(); today.setHours(0, 0, 0, 0);
  const diff = Math.round((d.getTime() - today.getTime()) / 86400000);
  return diff === 0 ? "TODAY" : diff === 1 ? "TOMORROW" : d.toLocaleDateString([], { weekday: "long" }).toUpperCase();
};

/** Google Calendar agenda + Friday's schedule analysis (conflicts, back-to-backs, focus time). */
export function CalendarPanel({ days: span = 7 }: { days?: number }) {
  const connected = useFriday((s) => s.connection === "open");
  const version = useFriday((s) => s.calendarVersion);
  const [status, setStatus] = useState<CalendarStatus | null>(null);
  const [days, setDays] = useState<CalendarDay[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const st = await api.calendarStatus();
      setStatus(st);
      if (st.connected) setDays((await api.calendarAgenda(span)).days);
      setError(null);
    } catch (e) {
      setError(String(e).slice(0, 160));
    }
  }, [span]);

  useEffect(() => {
    if (!connected) return;
    void load();
    const t = setInterval(() => void load(), 5 * 60_000);
    return () => clearInterval(t);
  }, [connected, version, load]);

  const connect = async () => {
    setBusy(true);
    try { setStatus(await api.calendarConnect()); await load(); } finally { setBusy(false); }
  };

  return (
    <div className="space-y-4">
      {status && !status.connected && (
        <div className="rounded-2xl border border-line bg-surface p-6 text-sm">
          {!status.credentials_present ? (
            <p className="text-dim">Google Calendar isn't set up yet. Put your Google OAuth <code className="font-mono text-ink">credentials.json</code> in{" "}
              <code className="font-mono text-ink">secrets\</code> (see docs/GOOGLE_CALENDAR_SETUP.md), then connect here.</p>
          ) : (
            <div className="flex items-center gap-4">
              <p className="flex-1 text-dim">Connect your Google Calendar so Friday can read and plan your schedule.</p>
              <button onClick={connect} disabled={busy}
                className="grad-bg rounded-xl px-4 py-2 font-semibold text-bg disabled:opacity-40">
                {busy ? "Waiting for Google sign-in…" : "Connect Google Calendar"}</button>
            </div>
          )}
          {status.error && <p className="mt-2 text-warn">{status.error}</p>}
        </div>
      )}
      {error && <p className="text-sm text-warn">{error}</p>}
      {status?.connected && (
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {days.map((d) => (
            <div key={d.date} className="rise rounded-2xl border border-line bg-surface p-4">
              <div className="mb-3 flex items-baseline justify-between">
                <span className={`font-semibold ${dayLabel(d.date) === "TODAY" ? "grad-text" : ""}`}>
                  {dayLabel(d.date).charAt(0) + dayLabel(d.date).slice(1).toLowerCase()}
                </span>
                <span className="text-xs text-dim">{d.meeting_hours} h busy</span>
              </div>
              {d.events.length === 0 && <p className="text-sm text-dim">Free day ✨</p>}
              <div className="space-y-1.5">
                {d.events.map((e) => (
                  <div key={e.id} title={e.location}
                    className={`flex gap-3 rounded-lg bg-surface2 px-3 py-2 text-sm ${e.declined ? "line-through opacity-50" : ""}`}>
                    <span className="w-12 shrink-0 font-mono text-xs leading-5 text-accent">{e.all_day ? "all day" : hm(e.start)}</span>
                    <span className="min-w-0 flex-1 truncate">{e.title}</span>
                  </div>
                ))}
              </div>
              {d.warnings.map((w, i) => (
                <p key={i} className="mt-2 rounded-lg bg-warn/10 px-3 py-1.5 text-xs text-warn">⚠ {w}</p>
              ))}
              {d.focus_slots.length > 0 && (
                <p className="mt-2 rounded-lg bg-ok/10 px-3 py-1.5 text-xs text-ok">
                  Focus time {hm(d.focus_slots[0][0])}–{hm(d.focus_slots[0][1])}</p>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
