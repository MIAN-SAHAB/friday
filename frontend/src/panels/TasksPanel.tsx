import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { useFriday } from "../store/useFriday";
import type { Reminder, Task } from "../ws/protocol";

const when = (iso: string) => {
  const d = new Date(iso);
  const sameDay = d.toDateString() === new Date().toDateString();
  return d.toLocaleString([], sameDay ? { hour: "2-digit", minute: "2-digit", hour12: false }
    : { weekday: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false });
};

/** To-dos and pending reminders/timers. Friday's tools and this panel share the same data. */
export function TasksPanel() {
  const connected = useFriday((s) => s.connection === "open");
  const version = useFriday((s) => s.organizerVersion);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [reminders, setReminders] = useState<Reminder[]>([]);
  const [draft, setDraft] = useState("");
  const [, tick] = useState(0);

  const load = useCallback(async () => {
    try {
      const [t, r] = await Promise.all([api.tasks(), api.reminders()]);
      setTasks(t); setReminders(r);
    } catch { /* backend offline: keep last view */ }
  }, []);
  useEffect(() => { if (connected) void load(); }, [connected, version, load]);
  useEffect(() => { const t = setInterval(() => tick((n) => n + 1), 30_000); return () => clearInterval(t); }, []);

  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!draft.trim()) return;
    await api.addTask(draft.trim()); setDraft(""); void load();
  };
  const overdue = (t: Task) => t.due_at && new Date(t.due_at) < new Date();

  return (
    <section className="rounded-2xl border border-line bg-surface p-5 space-y-2">
      <h2 className="text-xs font-semibold uppercase tracking-wider text-dim">TASKS · {tasks.length}</h2>
      {reminders.length > 0 && (
        <ul className="space-y-1">
          {reminders.map((r) => (
            <li key={r.id} className="group text-xs flex gap-2">
              <span className="text-warn">{r.kind === "timer" ? "⏱" : "⏰"}</span>
              <span className="flex-1">{r.text} <span className="text-dim">· {when(r.due_at)}{r.repeat ? ` · ${r.repeat}` : ""}</span></span>
              <button title="Cancel" onClick={() => api.cancelReminder(r.id).then(load)}
                className="opacity-0 group-hover:opacity-100 text-dim hover:text-red-400">✕</button>
            </li>
          ))}
        </ul>
      )}
      <ul className="space-y-1 max-h-[60vh] overflow-y-auto pr-1">
        {tasks.map((t) => (
          <li key={t.id} className="text-xs flex gap-2 items-start">
            <input type="checkbox" className="mt-0.5 accent-cyan-400" checked={t.done}
              onChange={() => api.taskDone(t.id, !t.done).then(load)} />
            <span className={`flex-1 ${t.priority === "high" ? "text-warn" : ""}`}>
              {t.title}
              {t.due_at && <span className={overdue(t) ? "text-red-400" : "text-dim"}> · {overdue(t) ? "overdue " : ""}{when(t.due_at)}</span>}
            </span>
          </li>
        ))}
      </ul>
      <form onSubmit={add}>
        <input value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="+ add a to-do"
          className="w-full bg-bg border border-line rounded px-2 py-1 text-xs outline-none focus:border-accent placeholder:text-dim" />
      </form>
    </section>
  );
}
