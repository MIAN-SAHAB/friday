import { useFriday } from "../store/useFriday";

export function vramLevel(usedMb: number, totalMb: number): "ok" | "warn" | "crit" {
  const pct = totalMb > 0 ? usedMb / totalMb : 0;
  return pct >= 0.92 ? "crit" : pct >= 0.8 ? "warn" : "ok";
}

const LEVEL_COLOR = { ok: "bg-accent", warn: "bg-warn", crit: "bg-red-500" } as const;

function Meter({ label, value, max, unit, level = "ok" }: {
  label: string; value: number; max: number; unit: string; level?: keyof typeof LEVEL_COLOR;
}) {
  const pct = max > 0 ? Math.min(100, (value / max) * 100) : 0;
  return (
    <div className="space-y-1">
      <div className="flex justify-between text-xs">
        <span className="text-dim">{label}</span>
        <span>{unit === "%" ? `${value.toFixed(0)}%` : `${(value / 1024).toFixed(2)} / ${(max / 1024).toFixed(1)} GB`}</span>
      </div>
      <div className="h-1.5 rounded bg-line">
        <div className={`h-full rounded transition-all ${LEVEL_COLOR[level]}`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

export function ResourcePanel() {
  const r = useFriday((s) => s.resources);
  return (
    <section className="rounded-2xl border border-line bg-surface p-5 space-y-3">
      <h2 className="text-xs font-semibold uppercase tracking-wider text-dim">SYSTEM</h2>
      {!r ? (
        <p className="text-xs text-dim">Waiting for telemetry…</p>
      ) : (
        <>
          <Meter label="CPU" value={r.cpu_percent} max={100} unit="%" />
          <Meter label="RAM" value={r.ram_used_mb} max={r.ram_total_mb} unit="mb" />
          {r.gpu ? (
            <Meter label={`VRAM · ${r.gpu.name}`} value={r.gpu.vram_used_mb} max={r.gpu.vram_total_mb}
              unit="mb" level={vramLevel(r.gpu.vram_used_mb, r.gpu.vram_total_mb)} />
          ) : (
            <p className="text-xs text-dim">No NVIDIA GPU detected</p>
          )}
        </>
      )}
    </section>
  );
}
