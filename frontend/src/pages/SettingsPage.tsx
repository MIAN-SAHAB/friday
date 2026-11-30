import { useEffect, useState } from "react";
import { api } from "../api";
import { go } from "../nav";
import { EnvironmentPanel } from "../panels/EnvironmentPanel";
import { VoicePanel } from "../panels/VoicePanel";
import { useFriday } from "../store/useFriday";
import type { CalendarStatus, ModelInfo } from "../ws/protocol";
import { UpdatesCard } from "../components/Updates";
import { Card, PageShell } from "./PageShell";

function Models() {
  const current = useFriday((s) => s.model);
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { api.models().then((r) => { setModels(r.models); setError(r.error ?? ""); }).catch(() => {}); }, []);
  const pick = async (name: string) => {
    setBusy(name);
    try { await api.selectModel(name); useFriday.setState({ model: name }); }
    catch (e) { setError(String(e)); } finally { setBusy(null); }
  };
  return (
    <Card title="Language model">
      <p className="mb-3 text-sm text-dim">
        Friday can use any chat model installed in Ollama; you can also switch from the chat box.
        Only one fits your 6 GB GPU at a time, so switching loads it (a few seconds).
      </p>
      <div className="grid gap-2 sm:grid-cols-2">
        {models.map((m) => (
          <button key={m.name} onClick={() => pick(m.name)} disabled={!!busy}
            className={`rounded-xl border p-3 text-left transition hover:border-accent/60 ${
              m.name === current ? "border-accent bg-accent/10" : "border-line bg-surface2"}`}>
            <div className="flex items-center justify-between">
              <span className="font-medium">{m.name.replace(/:latest$/, "")}</span>
              {busy === m.name ? <span className="animate-pulse text-xs text-accent">loading…</span>
                : m.name === current && <span className="text-xs text-accent">in use</span>}
            </div>
            <div className="mt-1 text-xs text-dim">
              {m.params} · {m.size_gb} GB · {[m.tools && "tools", m.thinking && "thinking", m.vision && "vision"]
                .filter(Boolean).join(" · ") || "chat only"}
            </div>
          </button>
        ))}
      </div>
      {error && <p className="mt-2 text-sm text-warn">{error}</p>}
      <p className="mt-3 text-xs text-dim">
        Add models from a terminal: <span className="font-mono text-ink">ollama pull gemma3:4b</span>. They show up here automatically.
      </p>
    </Card>
  );
}

function Calendar() {
  const [st, setSt] = useState<CalendarStatus | null>(null);
  useEffect(() => { api.calendarStatus().then(setSt).catch(() => {}); }, []);
  return (
    <Card title="Google Calendar">
      <div className="flex items-center gap-3 text-sm">
        <span className={`h-2.5 w-2.5 rounded-full ${st?.connected ? "bg-ok" : "bg-dim"}`} />
        <span className="flex-1">{st?.connected ? "Connected" : st?.credentials_present ? "Not connected" : "Not set up"}</span>
        <button onClick={() => go("calendar")} className="rounded-lg px-3 py-1.5 text-accent hover:bg-surface2">
          Open calendar →</button>
      </div>
    </Card>
  );
}

export function SettingsPage() {
  return (
    <PageShell title="Settings" subtitle="Voice, models, folder access and connections.">
      <div className="grid gap-4 lg:grid-cols-2">
        <VoicePanel />
        <EnvironmentPanel />
      </div>
      <Models />
      <Calendar />
      <UpdatesCard />
    </PageShell>
  );
}
