import { useEffect, useState } from "react";
import { Sidebar } from "./components/Sidebar";
import { WindowControls } from "./components/WindowControls";
import { isDesktop } from "./desktop";
import { STATE_COLORS } from "./components/orb/FridayOrb";
import { PAGE_LABEL } from "./nav";
import { CalendarPage } from "./pages/CalendarPage";
import { MemoryPage } from "./pages/MemoryPage";
import { SettingsPage } from "./pages/SettingsPage";
import { SystemPage } from "./pages/SystemPage";
import { TasksPage } from "./pages/TasksPage";
import { SignIn } from "./pages/SignIn";
import { ChatPanel } from "./panels/ChatPanel";
import { ConfirmDialog } from "./panels/ConfirmDialog";
import { Toasts } from "./panels/Toasts";
import { TalkMode } from "./components/TalkMode";
import { UpdateBanner } from "./components/Updates";
import { useFriday } from "./store/useFriday";

const SIDEBAR_KEY = "friday.sidebar";

function readSidebar(): boolean {
  try { return localStorage.getItem(SIDEBAR_KEY) !== "closed"; } catch { return true; }
}

export default function App() {
  const { connection, state, page, environment, locked, cloudLLM } = useFriday();
  const [open, setOpen] = useState(readSidebar);
  const desktop = isDesktop();
  useEffect(() => {
    try { localStorage.setItem(SIDEBAR_KEY, open ? "open" : "closed"); } catch { /* private mode */ }
  }, [open]);

  if (locked) return <SignIn />;

  return (
    <div className="flex h-full overflow-hidden">
      <div className={`shrink-0 overflow-hidden transition-[width] duration-300 ${open ? "w-[272px]" : "w-0"}`}>
        <Sidebar onClose={() => setOpen(false)} />
      </div>
      <main className="relative flex min-w-0 flex-1 flex-col bg-[radial-gradient(ellipse_at_top,rgba(167,139,250,0.08),transparent_60%)]">
        {/* Doubles as the window's title bar in the desktop app: drag to move, double-click to
            maximize (Windows handles both for drag regions). */}
        <header className={`drag flex h-10 shrink-0 items-center gap-3 pl-4 ${desktop ? "" : "pr-4"}`}>
          {!open && (
            <button onClick={() => setOpen(true)} title="Show sidebar" aria-label="Show sidebar"
              className="rounded-lg p-1.5 text-dim transition hover:bg-surface2 hover:text-ink">
              <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.8">
                <path d="M4 5h16v14H4zM9 5v14" /></svg>
            </button>
          )}
          <span className="text-sm text-dim">
            {page === "chat" ? <>{environment?.name ?? ""}</> : PAGE_LABEL[page]}
          </span>
          <span className="flex-1" />
          {cloudLLM && connection === "open" && (
            <span title="Friday's local AI (Ollama) isn't running, so she's using the cloud model through your account."
              className="rounded-full bg-accent2/15 px-3 py-1 text-xs text-accent2">Cloud AI</span>
          )}
          {connection !== "open" ? (
            <span className="rounded-full bg-warn/15 px-3 py-1 text-xs text-warn">
              {connection === "connecting" ? "Connecting…" : "Backend offline"}</span>
          ) : (
            <span className="flex items-center gap-2 rounded-full bg-surface px-3 py-1 text-xs text-dim">
              <span className="h-2 w-2 rounded-full" style={{ background: STATE_COLORS[state], boxShadow: `0 0 8px ${STATE_COLORS[state]}` }} />
              {state === "idle" ? "Ready" : state[0].toUpperCase() + state.slice(1)}
            </span>
          )}
          <WindowControls />
        </header>
        <UpdateBanner />
        <div className="min-h-0 flex-1">
          {page === "chat" && <ChatPanel />}
          {page === "calendar" && <CalendarPage />}
          {page === "tasks" && <TasksPage />}
          {page === "memory" && <MemoryPage />}
          {page === "system" && <SystemPage />}
          {page === "settings" && <SettingsPage />}
        </div>
      </main>
      <ConfirmDialog />
      <Toasts />
      <TalkMode />
    </div>
  );
}
