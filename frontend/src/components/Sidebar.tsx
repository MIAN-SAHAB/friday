import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { AccountMenu } from "./AccountMenu";
import { go, type Page } from "../nav";
import { useFriday } from "../store/useFriday";
import type { ChatSummary, EnvironmentInfo } from "../ws/protocol";

const NAV: { page: Page; label: string; icon: string }[] = [
  { page: "calendar", label: "Calendar", icon: "M7 3v3M17 3v3M4 9h16M5 5h14a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1z" },
  { page: "tasks", label: "Tasks", icon: "M9 11l3 3 8-8M20 12v7a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1h11" },
  { page: "memory", label: "Memory", icon: "M12 3a6 6 0 0 0-4 10.5V17h8v-3.5A6 6 0 0 0 12 3zM9 21h6" },
  { page: "system", label: "System", icon: "M4 5h16v11H4zM8 20h8M12 16v4" },
];

function Icon({ d, className = "h-4 w-4" }: { d: string; className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round"><path d={d} /></svg>
  );
}

function errText(e: unknown): string {
  const msg = String(e).replace(/^Error: \d+ /, "");
  try { return JSON.parse(msg).detail ?? msg; } catch { return msg; }
}

function NavItem({ active, onClick, icon, label }: { active: boolean; onClick: () => void; icon: string; label: string }) {
  return (
    <button onClick={onClick}
      className={`flex w-full items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-sm transition ${
        active ? "bg-surface2 text-ink" : "text-dim hover:bg-surface2/60 hover:text-ink"}`}>
      <Icon d={icon} /> {label}
    </button>
  );
}

function EnvMenu({ env, onRename, onDelete }: { env: EnvironmentInfo; onRename: () => void; onDelete: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <span className="relative">
      <button onClick={(e) => { e.stopPropagation(); setOpen(!open); }} title="More"
        className="rounded px-1 text-dim opacity-0 group-hover:opacity-100 focus:opacity-100 hover:text-ink">⋯</button>
      {open && (
        <span className="rise absolute right-0 top-6 z-40 w-36 rounded-lg border border-line bg-surface p-1 shadow-xl"
          onMouseLeave={() => setOpen(false)}>
          <button onClick={(e) => { e.stopPropagation(); setOpen(false); onRename(); }}
            className="block w-full rounded px-2 py-1.5 text-left text-xs hover:bg-surface2">Rename</button>
          {!env.default && (
            <button onClick={(e) => { e.stopPropagation(); setOpen(false); onDelete(); }}
              className="block w-full rounded px-2 py-1.5 text-left text-xs text-danger hover:bg-surface2">Delete…</button>
          )}
        </span>
      )}
    </span>
  );
}

/** Left sidebar: search · Settings · pages · environments with their chats. */
export function Sidebar({ onClose }: { onClose: () => void }) {
  const page = useFriday((s) => s.page);
  const active = useFriday((s) => s.environment);
  const sessionId = useFriday((s) => s.sessionId);
  const connected = useFriday((s) => s.connection === "open");
  const envVersion = useFriday((s) => s.envVersion);
  const chatsVersion = useFriday((s) => s.chatsVersion);
  const [envs, setEnvs] = useState<EnvironmentInfo[]>([]);
  const [chats, setChats] = useState<ChatSummary[]>([]);
  const [query, setQuery] = useState("");
  const [expanded, setExpanded] = useState<Record<number, boolean>>({});
  const [creating, setCreating] = useState(false);
  const [newName, setNewName] = useState("");
  const [renaming, setRenaming] = useState<number | null>(null);
  const [renameText, setRenameText] = useState("");
  const [confirmDelete, setConfirmDelete] = useState<EnvironmentInfo | null>(null);
  const [confirmChat, setConfirmChat] = useState<string | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    if (!connected) return;
    api.environments().then((r) => setEnvs(r.environments)).catch(() => {});
    api.chats("all").then((r) => setChats(r.chats)).catch(() => {});
  }, [connected]);
  useEffect(load, [load, envVersion, chatsVersion, sessionId]);
  useEffect(() => { if (active) setExpanded((x) => ({ ...x, [active.id]: true })); }, [active?.id]);

  const run = async (fn: () => Promise<unknown>) => {
    setError("");
    try { await fn(); load(); return true; } catch (e) { setError(errText(e)); return false; }
  };

  const openChat = async (c: ChatSummary) => {
    if (c.id !== sessionId) await run(() => api.resumeChat(c.id));
    go("chat");
  };
  const newChat = async (env: EnvironmentInfo) => {
    await run(async () => {
      if (env.id !== active?.id) await api.activateEnvironment(env.id);
      await api.newChat();
    });
    go("chat");
  };

  const q = query.trim().toLowerCase();
  const byEnv = useMemo(() => {
    const m = new Map<number, ChatSummary[]>();
    for (const c of chats) {
      const id = c.environment_id ?? 0;
      m.set(id, [...(m.get(id) ?? []), c]);
    }
    return m;
  }, [chats]);
  const results = q ? chats.filter((c) => c.title.toLowerCase().includes(q)) : [];
  const envHits = q ? envs.filter((e) => e.name.toLowerCase().includes(q)) : [];

  return (
    <aside className="flex h-full w-[272px] flex-col border-r border-line bg-surface/60 backdrop-blur">
      <div className="drag flex h-10 items-center gap-2 px-3 pt-1">
        <button onClick={() => go("chat")} className="flex flex-1 items-center gap-2 text-left">
          <span className="grad-bg h-6 w-6 rounded-full shadow-[0_0_16px] shadow-accent/40" />
          <span className="text-lg font-semibold tracking-wide">Friday</span>
        </button>
        <button onClick={onClose} title="Hide sidebar" aria-label="Hide sidebar"
          className="rounded-lg p-1.5 text-dim transition hover:bg-surface2 hover:text-ink">
          <Icon d="M4 5h16v14H4zM9 5v14" />
        </button>
      </div>

      <div className="px-3">
        <label className="flex items-center gap-2 rounded-lg border border-line bg-bg/60 px-2.5 py-1.5 text-sm focus-within:border-accent/60">
          <Icon d="M11 18a7 7 0 1 1 0-14 7 7 0 0 1 0 14zM20 20l-4-4" className="h-4 w-4 text-dim" />
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search chats & environments"
            aria-label="Search" className="w-full bg-transparent outline-none placeholder:text-dim" />
          {query && <button onClick={() => setQuery("")} className="text-dim hover:text-ink">✕</button>}
        </label>
      </div>

      <nav className="space-y-0.5 px-3 pt-3">
        <NavItem active={page === "settings"} onClick={() => go("settings")} label="Settings"
          icon="M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" />
        <div className="grid grid-cols-2 gap-1 pt-1">
          {NAV.map((n) => (
            <button key={n.page} onClick={() => go(n.page)}
              className={`flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-[13px] transition ${
                page === n.page ? "bg-surface2 text-ink" : "text-dim hover:bg-surface2/60 hover:text-ink"}`}>
              <Icon d={n.icon} className="h-[15px] w-[15px]" /> {n.label}
            </button>
          ))}
        </div>
      </nav>

      <div className="mt-4 flex items-center justify-between px-5 pb-1">
        <span className="text-[11px] font-semibold uppercase tracking-wider text-dim">Environments</span>
        <button onClick={() => setCreating(!creating)} title="New environment" disabled={!connected}
          className="rounded p-0.5 text-dim hover:bg-surface2 hover:text-ink disabled:opacity-40">
          <Icon d="M12 5v14M5 12h14" />
        </button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-3 pb-3">
        {creating && (
          <form className="rise mb-2 flex gap-1" onSubmit={async (e) => {
            e.preventDefault();
            if (newName.trim() && await run(() => api.createEnvironment(newName.trim()))) {
              setNewName(""); setCreating(false); go("chat");
            }
          }}>
            <input autoFocus value={newName} onChange={(e) => setNewName(e.target.value)} maxLength={60}
              onKeyDown={(e) => e.key === "Escape" && setCreating(false)} placeholder="Name, e.g. Thesis"
              className="min-w-0 flex-1 rounded-lg border border-line bg-bg px-2.5 py-1.5 text-sm outline-none focus:border-accent" />
            <button className="grad-bg rounded-lg px-3 text-xs font-semibold text-bg">Add</button>
          </form>
        )}
        {error && <p className="mb-2 rounded-lg bg-danger/10 px-2.5 py-1.5 text-xs text-danger">{error}</p>}

        {q ? (
          <div className="space-y-0.5">
            {envHits.map((e) => (
              <button key={`e${e.id}`} onClick={() => { setQuery(""); setExpanded((x) => ({ ...x, [e.id]: true })); }}
                className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-sm hover:bg-surface2">
                <Icon d="M3 7l2-3h5l2 3h9v12H3z" className="h-4 w-4 text-accent" /> {e.name}
              </button>
            ))}
            {results.map((c) => (
              <button key={c.id} onClick={() => openChat(c)}
                className="block w-full rounded-lg px-2.5 py-1.5 text-left hover:bg-surface2">
                <div className="truncate text-sm">{c.title}</div>
                <div className="text-[10px] text-dim">{envs.find((e) => e.id === c.environment_id)?.name ?? ""}</div>
              </button>
            ))}
            {!results.length && !envHits.length && <p className="px-2.5 py-2 text-xs text-dim">Nothing found.</p>}
          </div>
        ) : (
          envs.map((env) => {
            const isOpen = expanded[env.id];
            const list = byEnv.get(env.id) ?? [];
            return (
              <div key={env.id} className="mb-1">
                <div className={`group flex items-center gap-1 rounded-lg px-1.5 py-1 ${env.id === active?.id ? "bg-surface2/70" : "hover:bg-surface2/50"}`}>
                  <button onClick={() => setExpanded((x) => ({ ...x, [env.id]: !isOpen }))}
                    className="flex min-w-0 flex-1 items-center gap-1.5 text-left">
                    <span className={`text-[10px] text-dim transition ${isOpen ? "rotate-90" : ""}`}>▶</span>
                    {renaming === env.id ? (
                      <form className="flex-1" onSubmit={async (e) => {
                        e.preventDefault();
                        if (await run(() => api.renameEnvironment(env.id, renameText))) setRenaming(null);
                      }} onClick={(e) => e.stopPropagation()}>
                        <input autoFocus value={renameText} onChange={(e) => setRenameText(e.target.value)}
                          onBlur={() => setRenaming(null)} onKeyDown={(e) => e.key === "Escape" && setRenaming(null)}
                          className="w-full rounded border border-accent bg-bg px-1.5 py-0.5 text-sm outline-none" />
                      </form>
                    ) : (
                      <span className={`truncate text-sm ${env.id === active?.id ? "text-ink" : "text-ink/80"}`}>
                        {env.name}
                      </span>
                    )}
                    {env.id === active?.id && <span className="grad-bg ml-1 h-1.5 w-1.5 shrink-0 rounded-full" title="Active" />}
                  </button>
                  <button onClick={() => newChat(env)} title={`New chat in ${env.name}`}
                    className="rounded px-1 text-dim opacity-0 group-hover:opacity-100 focus:opacity-100 hover:text-ink">
                    <Icon d="M12 5v14M5 12h14" className="h-3.5 w-3.5" />
                  </button>
                  <EnvMenu env={env} onRename={() => { setRenaming(env.id); setRenameText(env.name); }}
                    onDelete={() => setConfirmDelete(env)} />
                </div>
                {isOpen && (
                  <div className="rise ml-4 border-l border-line pl-2 pt-0.5">
                    {env.paths.length > 0 && (
                      <div className="truncate px-2 py-0.5 text-[10px] text-dim" title={env.paths.map((p) => p.path).join("\n")}>
                        🗀 {env.paths.length} trusted {env.paths.length === 1 ? "folder" : "folders/files"}
                      </div>
                    )}
                    {list.slice(0, 30).map((c) => (
                      <div key={c.id} className={`group/chat flex items-center rounded-md ${
                        c.id === sessionId && page === "chat" ? "bg-surface2 text-ink" : "text-dim hover:bg-surface2/60 hover:text-ink"}`}>
                        <button onClick={() => openChat(c)} className="min-w-0 flex-1 truncate px-2 py-1 text-left text-[13px]">
                          {c.title}
                        </button>
                        {confirmChat === c.id ? (
                          <span className="flex shrink-0 gap-1 pr-1 text-[10px]">
                            <button onClick={() => { setConfirmChat(null); run(() => api.deleteChat(c.id)); }}
                              className="rounded bg-danger/20 px-1.5 text-danger">Delete</button>
                            <button onClick={() => setConfirmChat(null)} className="rounded px-1">✕</button>
                          </span>
                        ) : (
                          <button onClick={() => setConfirmChat(c.id)} title="Delete chat"
                            className="px-1.5 text-[11px] opacity-0 group-hover/chat:opacity-100 hover:text-danger">✕</button>
                        )}
                      </div>
                    ))}
                    {!list.length && <p className="px-2 py-1 text-[12px] text-dim">No chats yet</p>}
                    <button onClick={() => newChat(env)}
                      className="mt-0.5 w-full rounded-md px-2 py-1 text-left text-[12px] text-dim hover:bg-surface2/60 hover:text-ink">
                      + New chat
                    </button>
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>

      <AccountMenu />

      {confirmDelete && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-black/60 p-4" onClick={() => setConfirmDelete(null)}>
          <div className="rise w-full max-w-sm space-y-4 rounded-2xl border border-line bg-surface p-5" onClick={(e) => e.stopPropagation()}>
            <h3 className="text-lg font-semibold">Delete “{confirmDelete.name}”?</h3>
            <p className="text-sm text-dim">Friday loses access to its trusted folders. Its chats move to General.
              Your files are never touched.</p>
            <div className="flex justify-end gap-2">
              <button onClick={() => setConfirmDelete(null)} className="rounded-lg px-4 py-2 text-sm hover:bg-surface2">Cancel</button>
              <button onClick={() => { const e = confirmDelete; setConfirmDelete(null); run(() => api.deleteEnvironment(e.id)); }}
                className="rounded-lg bg-danger/20 px-4 py-2 text-sm text-danger hover:bg-danger/30">Delete</button>
            </div>
          </div>
        </div>
      )}
    </aside>
  );
}
