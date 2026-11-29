import { TasksPanel } from "../panels/TasksPanel";
import { PageShell } from "./PageShell";

export function TasksPage() {
  return (
    <PageShell title="Tasks" subtitle="To-dos and upcoming reminders. Ask Friday to add, finish or remind you of anything.">
      <TasksPanel />
    </PageShell>
  );
}
