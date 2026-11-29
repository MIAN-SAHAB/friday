// Minimal REST client for the backend (proxied by Vite under /api).
import type { AccountInfo, CalendarDay, ChatSummary, ChatTurn, EnvironmentsState, ModelInfo, TrustedPath, CalendarStatus, Fact, Insight, Reminder, Task } from "./ws/protocol";

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`/api${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return (r.status === 204 ? undefined : await r.json()) as T;
}

const json = (body: unknown) => ({ body: JSON.stringify(body) });

export interface Suggestion { id: number; title: string; body: string; action: string }

export const api = {
  suggestions: () => req<Suggestion[]>("/suggestions"),
  refreshSuggestions: () => req<Suggestion[]>("/suggestions/refresh", { method: "POST" }),
  account: () => req<AccountInfo & { cloud: string }>("/account"),
  accountLogin: () => req<{ url: string }>("/account/login", { method: "POST" }),
  accountLogout: () => req<{ ok: boolean }>("/account/logout", { method: "POST" }),
  accountRetry: () => req<AccountInfo>("/account/retry", { method: "POST" }),
  environments: () => req<EnvironmentsState>("/environments"),
  createEnvironment: (name: string) =>
    req<EnvironmentsState>("/environments", { method: "POST", ...json({ name }) }),
  renameEnvironment: (id: number, name: string) =>
    req<EnvironmentsState>(`/environments/${id}`, { method: "PATCH", ...json({ name }) }),
  activateEnvironment: (id: number) =>
    req<EnvironmentsState>(`/environments/${id}/activate`, { method: "POST" }),
  deleteEnvironment: (id: number) => req<EnvironmentsState>(`/environments/${id}`, { method: "DELETE" }),
  trustPath: (envId: number, path: string) =>
    req<EnvironmentsState & { trusted: TrustedPath }>(`/environments/${envId}/paths`,
      { method: "POST", ...json({ path }) }),
  untrustPath: (envId: number, pathId: number) =>
    req<EnvironmentsState>(`/environments/${envId}/paths/${pathId}`, { method: "DELETE" }),
  pick: (kind: "folder" | "files") =>
    req<{ paths: string[] }>("/pick", { method: "POST", ...json({ kind }) }),
  chats: (scope: "env" | "all" = "env") =>
    req<{ current: string; chats: ChatSummary[] }>(`/chats?scope=${scope}&limit=500`),
  models: () => req<{ current: string; default: string; models: ModelInfo[]; error: string | null }>("/models"),
  selectModel: (name: string) =>
    req<{ current: string; models: ModelInfo[] }>("/models/select", { method: "POST", ...json({ name }) }),
  health: () => req<Record<string, unknown>>("/health"),
  chat: (id: string) =>
    req<{ id: string; current: boolean; turns: ChatTurn[] }>(`/chats/${encodeURIComponent(id)}`),
  newChat: () => req<{ current: string }>("/chats/new", { method: "POST" }),
  resumeChat: (id: string) =>
    req<{ current: string }>(`/chats/${encodeURIComponent(id)}/resume`, { method: "POST" }),
  deleteChat: (id: string) =>
    req<{ deleted: number; current: string }>(`/chats/${encodeURIComponent(id)}`, { method: "DELETE" }),
  facts: () => req<Fact[]>("/memory/facts"),
  addFact: (content: string, category = "other") =>
    req<Fact>("/memory/facts", { method: "POST", body: JSON.stringify({ content, category }) }),
  patchFact: (id: number,
              patch: Partial<Pick<Fact, "content" | "category" | "pinned">> & { clear_previous?: boolean }) =>
    req<Fact>(`/memory/facts/${id}`, { method: "PATCH", body: JSON.stringify(patch) }),
  splitFact: (id: number) => req<Fact>(`/memory/facts/${id}/split`, { method: "POST" }),
  deleteFact: (id: number) => req<void>(`/memory/facts/${id}`, { method: "DELETE" }),
  insights: () => req<Insight[]>("/insights"),
  dismissInsight: (id: number) => req<void>(`/insights/${id}/dismiss`, { method: "POST" }),
  reflect: () => req<Insight[]>("/reflection/run", { method: "POST" }),
  briefing: () => req<Insight>("/reflection/briefing", { method: "POST" }),
  tasks: () => req<Task[]>("/tasks"),
  addTask: (title: string, due = "") =>
    req<Task>("/tasks", { method: "POST", body: JSON.stringify({ title, due }) }),
  taskDone: (id: number, done = true) => req<Task>(`/tasks/${id}/done?done=${done}`, { method: "POST" }),
  reminders: () => req<Reminder[]>("/reminders"),
  cancelReminder: (id: number) => req<void>(`/reminders/${id}`, { method: "DELETE" }),
  calendarStatus: () => req<CalendarStatus>("/calendar/status"),
  calendarConnect: () => req<CalendarStatus>("/calendar/connect", { method: "POST" }),
  calendarAgenda: (days = 2) =>
    req<{ connected: boolean; days: CalendarDay[] }>(`/calendar/agenda?days=${days}`),
};
