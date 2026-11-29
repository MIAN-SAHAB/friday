import { useEffect, useState } from "react";
import { api } from "../api";
import { ResourcePanel } from "../panels/ResourcePanel";
import { useFriday } from "../store/useFriday";
import { Card, PageShell } from "./PageShell";

type Health = Record<string, any>;  // eslint-disable-line @typescript-eslint/no-explicit-any

function Row({ name, ok, detail }: { name: string; ok: boolean | null; detail: string }) {
  return (
    <div className="flex items-center gap-3 rounded-xl bg-surface2 px-4 py-3">
      <span className={`h-2.5 w-2.5 rounded-full ${ok === null ? "bg-dim" : ok ? "bg-ok shadow-[0_0_8px] shadow-ok/60" : "bg-warn"}`} />
      <span className="w-40 font-medium">{name}</span>
      <span className="flex-1 truncate text-sm text-dim">{detail}</span>
    </div>
  );
}

export function SystemPage() {
  const connected = useFriday((s) => s.connection === "open");
  const [h, setH] = useState<Health | null>(null);
  useEffect(() => {
    if (!connected) return;
    const load = () => api.health().then(setH).catch(() => {});
    load();
    const t = setInterval(load, 10_000);
    return () => clearInterval(t);
  }, [connected]);

  const v = h?.voice ?? {};
  const img = h?.images ?? {};
  return (
    <PageShell title="System" subtitle="Live resources and the local services Friday runs on.">
      <ResourcePanel />
      <Card title="Services">
        {!h ? <p className="text-sm text-dim">Checking…</p> : (
          <div className="space-y-2">
            <Row name="Friday backend" ok={connected} detail={`v${h.version} · ${h.tools?.length ?? 0} tools`} />
            <Row name="Language model" ok={!!h.ollama?.reachable}
              detail={h.ollama?.reachable ? `Ollama · ${h.model}` : "Ollama isn't running"} />
            <Row name="Web search" ok={h.web?.enabled ? true : null}
              detail={h.web?.enabled ? (h.web.searxng_running ? "Private SearXNG" : "ddgs fallback") : "Off"} />
            <Row name="Voice" ok={v.enabled ? !!v.ready : null}
              detail={v.enabled ? `${v.stt_model} speech · ${v.tts_engine} (${v.voice}) · ${v.mic_on ? "mic on" : "mic off"}` : "Off"} />
            <Row name="Google Calendar" ok={h.calendar?.connected ? true : null}
              detail={h.calendar?.connected ? "Connected" : "Not connected"} />
            <Row name="Image generation" ok={img.ready ? true : null}
              detail={img.ready ? `FLUX.1-schnell · stable-diffusion.cpp (${img.backend ?? "Vulkan"})` : (img.reason ?? "Not installed")} />
          </div>
        )}
      </Card>
    </PageShell>
  );
}
