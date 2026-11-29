import { useEffect, useState } from "react";
import { api } from "../api";
import { useFriday } from "../store/useFriday";

const KIND_COLOR: Record<string, string> = {
  risk: "text-red-400", pattern: "text-warn", suggestion: "text-accent",
  briefing: "text-emerald-300", insight: "text-ink",
};

/** Friday's own analysis feed: reflection insights and daily briefings. */
export function InsightsPanel() {
  const insights = useFriday((s) => s.insights);
  const setInsights = useFriday((s) => s.setInsights);
  const connected = useFriday((s) => s.connection === "open");
  const [busy, setBusy] = useState<"" | "reflect" | "brief">("");

  useEffect(() => { if (connected) api.insights().then(setInsights).catch(() => {}); },
    [connected, setInsights]);

  const run = async (kind: "reflect" | "brief") => {
    setBusy(kind);
    try { await (kind === "reflect" ? api.reflect() : api.briefing()); } finally { setBusy(""); }
  };
  const dismiss = (id: number) =>
    api.dismissInsight(id).then(() => setInsights(insights.filter((i) => i.id !== id)));

  return (
    <section className="rounded-2xl border border-line bg-surface p-5 space-y-2">
      <div className="flex items-center justify-between">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-dim">ANALYSIS</h2>
        <div className="flex gap-2 text-[10px] tracking-widest">
          <button disabled={!!busy} onClick={() => run("brief")} className="text-emerald-300 disabled:opacity-40">
            {busy === "brief" ? "…" : "BRIEF"}</button>
          <button disabled={!!busy} onClick={() => run("reflect")} className="text-warn disabled:opacity-40">
            {busy === "reflect" ? "REFLECTING…" : "REFLECT"}</button>
        </div>
      </div>
      {insights.length === 0 && <p className="text-xs text-dim">No insights yet. Friday reflects every 2 h when you're idle.</p>}
      <ul className="space-y-2 max-h-[65vh] overflow-y-auto pr-1">
        {insights.map((i) => (
          <li key={i.id} className="group text-xs">
            <div className="flex justify-between gap-2">
              <span className={`${KIND_COLOR[i.kind] ?? ""} tracking-wide`}>{i.title}</span>
              <button onClick={() => dismiss(i.id)} className="opacity-0 group-hover:opacity-100 text-dim hover:text-red-400">✕</button>
            </div>
            <p className="text-dim leading-relaxed">{i.body}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}
