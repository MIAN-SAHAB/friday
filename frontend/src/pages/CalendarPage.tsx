import { CalendarPanel } from "../panels/CalendarPanel";
import { PageShell } from "./PageShell";

export function CalendarPage() {
  return (
    <PageShell title="Calendar" subtitle="Your next 7 days, with Friday's notes on conflicts, back-to-backs and focus time.">
      <CalendarPanel days={7} />
    </PageShell>
  );
}
