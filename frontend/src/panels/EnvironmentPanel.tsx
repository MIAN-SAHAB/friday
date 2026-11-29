import { useState } from "react";
import { api } from "../api";
import { pickPaths } from "../desktop";
import { useFriday } from "../store/useFriday";
import { TrustDialog } from "./TrustDialog";

/** Sidebar: what Friday may touch in the active environment, with revoke. */
export function EnvironmentPanel() {
  const env = useFriday((s) => s.environment);
  const connected = useFriday((s) => s.connection === "open");
  const [picked, setPicked] = useState<string[] | null>(null);

  if (!env) return null;
  const add = async (kind: "folder" | "files") => {
    const paths = await pickPaths(kind).catch(() => []);
    if (paths.length) setPicked(paths);
  };

  return (
    <section className="rounded-2xl border border-line bg-surface p-5 space-y-2">
      <div className="flex items-center justify-between">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-dim">ENVIRONMENT</h2>
        <span className="text-xs text-accent truncate max-w-[150px]">{env.name}</span>
      </div>
      {env.paths.length === 0 ? (
        <p className="text-xs text-dim leading-relaxed">
          No folders trusted yet. Add one, or just ask Friday to work somewhere: she'll ask first.
        </p>
      ) : (
        <ul className="space-y-1">
          {env.paths.map((p) => (
            <li key={p.id} className="group flex items-center gap-2 text-xs" title={p.path}>
              <span aria-hidden className="text-dim">{p.kind === "folder" ? "🗀" : "🗎"}</span>
              <span className={`flex-1 truncate font-mono ${p.exists ? "" : "line-through text-dim"}`}
                style={{ direction: "rtl", textAlign: "left" }}>
                {p.path}
              </span>
              <button onClick={() => api.untrustPath(env.id, p.id)} disabled={!connected}
                title="Remove Friday's access (files are not touched)"
                className="opacity-0 group-hover:opacity-100 focus:opacity-100 text-dim hover:text-warn px-1">✕</button>
            </li>
          ))}
        </ul>
      )}
      <div className="flex gap-2 pt-1">
        <button onClick={() => add("folder")} disabled={!connected}
          className="flex-1 rounded-lg border border-line py-1 text-[11px] tracking-widest text-dim hover:text-ink disabled:opacity-40">
          + FOLDER
        </button>
        <button onClick={() => add("files")} disabled={!connected}
          className="flex-1 rounded-lg border border-line py-1 text-[11px] tracking-widest text-dim hover:text-ink disabled:opacity-40">
          + FILES
        </button>
      </div>
      {picked && <TrustDialog paths={picked} onClose={() => setPicked(null)} />}
    </section>
  );
}
