import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { useFriday } from "../store/useFriday";
import type { ModelInfo } from "../ws/protocol";

const short = (name: string) => name.replace(/:latest$/, "");

function Badge({ on, label, title }: { on: boolean; label: string; title: string }) {
  if (!on) return null;
  return <span title={title} className="rounded bg-surface2 px-1.5 py-px text-[10px] text-dim">{label}</span>;
}

/** Composer dropdown: which local model Friday uses (Ollama). One fits the GPU at a time. */
export function ModelPicker() {
  const current = useFriday((s) => s.model);
  const connected = useFriday((s) => s.connection === "open");
  const [open, setOpen] = useState(false);
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [fallback, setFallback] = useState<string>("");
  const [switching, setSwitching] = useState<string | null>(null);
  const [error, setError] = useState("");
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    api.models().then((r) => { setModels(r.models); setFallback(r.default); setError(r.error ?? ""); })
      .catch((e) => setError(String(e)));
    const close = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  const pick = async (name: string) => {
    if (name === current) { setOpen(false); return; }
    setSwitching(name);
    setError("");
    try {
      await api.selectModel(name);
      useFriday.setState({ model: name });
      setOpen(false);
    } catch (e) {
      setError(String(e));
    } finally {
      setSwitching(null);
    }
  };

  return (
    <div ref={box} className="relative">
      <button type="button" onClick={() => setOpen(!open)} disabled={!connected} aria-expanded={open}
        title="Choose the model Friday thinks with"
        className={`flex h-9 items-center gap-1.5 rounded-full px-3 text-xs transition disabled:opacity-40 ${
          open ? "bg-surface2 text-ink" : "text-dim hover:bg-surface2 hover:text-ink"}`}>
        <span className="grad-bg h-2 w-2 rounded-full" />
        <span className="max-w-[140px] truncate">{current ? short(current) : "model"}</span>
        <span className="text-[10px]">▾</span>
      </button>
      {open && (
        <div className="rise absolute bottom-11 left-0 z-30 w-80 rounded-xl border border-line bg-surface p-1.5 shadow-2xl shadow-black/50">
          <p className="px-2.5 pb-1.5 pt-1 text-[11px] text-dim">
            Local models (Ollama). Switching loads the new one into the GPU: a few seconds.
          </p>
          {models.map((m) => (
            <button key={m.name} onClick={() => pick(m.name)} disabled={!!switching}
              className={`w-full rounded-lg px-2.5 py-2 text-left transition hover:bg-surface2 disabled:opacity-60 ${
                m.name === current ? "bg-surface2" : ""}`}>
              <div className="flex items-center gap-2">
                <span className="flex-1 truncate text-sm">{short(m.name)}</span>
                {switching === m.name && <span className="animate-pulse text-[11px] text-accent">loading…</span>}
                {m.name === current && !switching && <span className="text-accent">✓</span>}
              </div>
              <div className="mt-1 flex flex-wrap items-center gap-1">
                <span className="text-[10px] text-dim">{m.params} · {m.size_gb} GB</span>
                <Badge on={m.tools} label="tools" title="Can use Friday's tools (calendar, files, web, …)" />
                <Badge on={m.thinking} label="thinks" title="Can reason before answering" />
                <Badge on={m.vision} label="vision" title="Understands images" />
                {m.name === fallback && <Badge on label="default" title="config.yaml default" />}
              </div>
              {!m.tools && (
                <div className="mt-1 text-[10px] text-warn">No tool support: chat only, no reminders/files/web.</div>
              )}
            </button>
          ))}
          {!models.length && !error && <p className="px-2.5 py-2 text-xs text-dim">Loading…</p>}
          {error && <p className="px-2.5 py-2 text-xs text-warn">{error}</p>}
          <p className="border-t border-line px-2.5 pb-1 pt-2 text-[10px] leading-relaxed text-dim">
            Add more with <span className="font-mono text-ink">ollama pull &lt;name&gt;</span> (e.g. gemma3:4b,
            llama3.2:3b). Up to ~4B parameters fits your 6 GB GPU comfortably.
          </p>
        </div>
      )}
    </div>
  );
}
