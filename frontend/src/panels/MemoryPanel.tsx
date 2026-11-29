import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { useFriday } from "../store/useFriday";
import type { Fact } from "../ws/protocol";

/** Inspect / edit what Friday has learned. Phase 5 adds search and category filters. */
export function MemoryPanel() {
  const learned = useFriday((s) => s.learned);
  const connected = useFriday((s) => s.connection === "open");
  const [facts, setFacts] = useState<Fact[]>([]);
  const [editing, setEditing] = useState<number | null>(null);
  const [draft, setDraft] = useState("");

  const load = useCallback(() => { api.facts().then(setFacts).catch(() => {}); }, []);
  useEffect(() => { if (connected) load(); }, [connected, learned, load]);

  const save = async (f: Fact) => {
    if (draft.trim() && draft !== f.content) await api.patchFact(f.id, { content: draft.trim() });
    setEditing(null);
    load();
  };

  return (
    <section className="rounded-2xl border border-line bg-surface p-5 space-y-2">
      <h2 className="text-xs font-semibold uppercase tracking-wider text-dim">MEMORY · {facts.length}</h2>
      {facts.length === 0 && <p className="text-xs text-dim">Nothing learned yet.</p>}
      <ul className="space-y-1.5 max-h-[65vh] overflow-y-auto pr-1">
        {facts.map((f) => (
          <li key={f.id} className="group text-xs flex gap-2 items-start">
            <button title={f.pinned ? "Unpin" : "Pin (always in context)"}
              onClick={() => api.patchFact(f.id, { pinned: !f.pinned }).then(load)}
              className={f.pinned ? "text-warn" : "text-dim/50 hover:text-warn"}>◆</button>
            {editing === f.id ? (
              <input autoFocus value={draft} onChange={(e) => setDraft(e.target.value)}
                onBlur={() => save(f)} onKeyDown={(e) => e.key === "Enter" && save(f)}
                className="flex-1 bg-bg border border-accent rounded px-1" />
            ) : (
              <span className="flex-1 cursor-text" onDoubleClick={() => { setEditing(f.id); setDraft(f.content); }}>
                <span className="text-dim">[{f.category}]</span> {f.content}
                {f.previous_content && (
                  <span className="block text-[10px] text-dim">
                    was: “{f.previous_content}”{" "}
                    <button className="underline hover:text-warn" title="Friday merged these; restore the old text"
                      onClick={() => api.patchFact(f.id, { content: f.previous_content!, clear_previous: true }).then(load)}>
                      restore</button>
                    {" · "}
                    <button className="underline hover:text-accent" title="Keep both as separate facts"
                      onClick={() => api.splitFact(f.id).then(load)}>
                      keep both</button>
                  </span>
                )}
              </span>
            )}
            <button title="Delete" onClick={() => api.deleteFact(f.id).then(load)}
              className="opacity-0 group-hover:opacity-100 text-dim hover:text-red-400">✕</button>
          </li>
        ))}
      </ul>
      <p className="text-[10px] text-dim">Double-click to edit · ◆ pins a fact into every prompt</p>
    </section>
  );
}
