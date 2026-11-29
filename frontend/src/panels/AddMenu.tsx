import { useEffect, useRef, useState } from "react";
import { pickPaths } from "../desktop";
import { TrustDialog } from "./TrustDialog";

/** The + button next to the chat box: Add files / Add folder -> native picker -> trust popup. */
export function AddMenu({ disabled }: { disabled?: boolean }) {
  const [open, setOpen] = useState(false);
  const [picked, setPicked] = useState<string[] | null>(null);
  const [error, setError] = useState("");
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  const pick = async (kind: "folder" | "files") => {
    setOpen(false);
    setError("");
    try {
      const paths = await pickPaths(kind);
      if (paths.length) setPicked(paths);
    } catch (e) {
      setError(`Couldn't open the picker: ${e}`);
    }
  };

  return (
    <div ref={box} className="relative shrink-0">
      <button type="button" onClick={() => setOpen(!open)} disabled={disabled}
        aria-label="Add files or folders" aria-expanded={open} title="Give Friday files or folders"
        className={`grid h-9 w-9 place-items-center rounded-full text-xl leading-none transition disabled:opacity-40 ${
          open ? "bg-surface2 text-accent rotate-45" : "text-dim hover:bg-surface2 hover:text-ink"}`}>
        +
      </button>
      {open && (
        <div role="menu" className="rise absolute bottom-11 left-0 z-30 w-48 rounded-xl border border-line bg-surface p-1 shadow-2xl shadow-black/50">
          <button role="menuitem" onClick={() => pick("files")}
            className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm hover:bg-surface2">
            <span aria-hidden>🗎</span> Add files
          </button>
          <button role="menuitem" onClick={() => pick("folder")}
            className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm hover:bg-surface2">
            <span aria-hidden>🗀</span> Add folder
          </button>
        </div>
      )}
      {error && (
        <div className="absolute bottom-11 left-0 z-30 w-64 rounded-lg border border-warn bg-surface p-2 text-xs text-warn"
          onClick={() => setError("")}>{error}</div>
      )}
      {picked && <TrustDialog paths={picked} onClose={() => setPicked(null)} />}
    </div>
  );
}
