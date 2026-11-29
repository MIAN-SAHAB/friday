import { InsightsPanel } from "../panels/InsightsPanel";
import { MemoryPanel } from "../panels/MemoryPanel";
import { PageShell } from "./PageShell";

export function MemoryPage() {
  return (
    <PageShell title="Memory" subtitle="What Friday knows about you, and what she has noticed. Everything stays on this PC.">
      <div className="grid gap-4 lg:grid-cols-[3fr_2fr]">
        <MemoryPanel />
        <InsightsPanel />
      </div>
    </PageShell>
  );
}
