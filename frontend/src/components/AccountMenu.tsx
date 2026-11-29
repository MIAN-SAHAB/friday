import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { useFriday } from "../store/useFriday";

/** Sidebar footer: who's signed in, a link to the account website, sign out. */
export function AccountMenu() {
  const account = useFriday((s) => s.account);
  const [open, setOpen] = useState(false);
  const [cloud, setCloud] = useState("");
  const [confirm, setConfirm] = useState(false);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    api.account().then((a) => setCloud(a.cloud)).catch(() => {});
    const close = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  if (!account?.user) return null;
  const name = (account.profile?.name as string) || account.user.name || account.user.email;
  return (
    <div ref={box} className="relative border-t border-line p-3">
      {open && (
        <div className="rise absolute bottom-16 left-3 right-3 z-40 rounded-xl border border-line bg-surface p-1 shadow-2xl">
          {cloud && (
            <a href={`${cloud}/account`} target="_blank" rel="noreferrer"
              className="block rounded-lg px-3 py-2 text-sm hover:bg-surface2">Manage account & answers ↗</a>
          )}
          {confirm ? (
            <div className="flex items-center gap-2 px-3 py-2 text-xs">
              <span className="flex-1 text-dim">Sign out of Friday?</span>
              <button onClick={() => api.accountLogout()} className="rounded bg-danger/20 px-2 py-1 text-danger">Sign out</button>
              <button onClick={() => setConfirm(false)} className="rounded px-2 py-1">No</button>
            </div>
          ) : (
            <button onClick={() => setConfirm(true)} className="block w-full rounded-lg px-3 py-2 text-left text-sm text-danger hover:bg-surface2">
              Sign out
            </button>
          )}
        </div>
      )}
      <button onClick={() => setOpen(!open)} className="flex w-full items-center gap-3 rounded-lg p-1.5 text-left hover:bg-surface2">
        <span className="grad-bg grid h-8 w-8 shrink-0 place-items-center rounded-full text-sm font-semibold text-bg">
          {name.slice(0, 1).toUpperCase()}
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm">{name}</span>
          <span className="block truncate text-[11px] text-dim">{account.user.email}</span>
        </span>
        <span className="text-dim">⋯</span>
      </button>
    </div>
  );
}
