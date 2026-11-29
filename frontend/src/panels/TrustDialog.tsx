import { useState } from "react";
import { api } from "../api";
import { useFriday } from "../store/useFriday";

/** "Trust Friday to work on …?" for paths the user just picked with the + button. */
export function TrustDialog({ paths, onClose }: { paths: string[]; onClose: () => void }) {
  const env = useFriday((s) => s.environment);
  const [busy, setBusy] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);

  const trust = async () => {
    if (!env) return;
    setBusy(true);
    const errs: string[] = [];
    for (const p of paths) {
      try {
        await api.trustPath(env.id, p);
      } catch (e) {
        const msg = String(e).replace(/^Error: \d+ /, "");
        let detail = msg;
        try { detail = JSON.parse(msg).detail ?? msg; } catch { /* plain text */ }
        errs.push(`${p}: ${detail}`);
      }
    }
    setBusy(false);
    if (errs.length) setErrors(errs);
    else onClose();
  };

  const many = paths.length > 1;
  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-black/60 p-4">
      <div role="alertdialog" aria-labelledby="trust-title"
        className="w-full max-w-md rounded-lg border border-accent bg-surface p-5 space-y-4">
        <h2 id="trust-title" className="text-xs tracking-[0.3em] text-accent">TRUST FRIDAY?</h2>
        <p className="text-sm">
          Let Friday work with {many ? "these" : "this"} in the <b>{env?.name ?? "current"}</b> environment:
        </p>
        <ul className="max-h-40 overflow-y-auto space-y-1 font-mono text-xs text-accent break-all">
          {paths.map((p) => <li key={p}>{p}</li>)}
        </ul>
        <p className="text-xs text-dim leading-relaxed">
          Friday can then list, read and create files here. Moving or deleting (to the Recycle Bin)
          still asks you each time. Passwords, keys and AppData stay off-limits. You can remove
          access any time in the Environment panel.
        </p>
        {errors.length > 0 && (
          <ul className="text-xs text-warn space-y-1">{errors.map((e) => <li key={e}>{e}</li>)}</ul>
        )}
        <div className="flex gap-3 justify-end">
          <button onClick={onClose} className="px-4 py-2 rounded-lg border border-line text-sm">
            {errors.length ? "CLOSE" : "CANCEL"}
          </button>
          {!errors.length && (
            <button onClick={trust} disabled={busy || !env} autoFocus
              className="px-4 py-1.5 rounded-lg border border-accent text-accent text-xs tracking-widest disabled:opacity-40">
              {busy ? "…" : "TRUST"}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
