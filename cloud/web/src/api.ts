// Client for the Friday accounts API (same origin; cookies carry the session).

export interface Question {
  id: string;
  title: string;
  type: "text" | "single" | "multi";
  suggestions?: string[];
  other?: boolean;
  required?: boolean;
  placeholder?: string;
}

export interface Me {
  user: { id: string; email: string; name: string; email_verified: boolean; google: boolean;
          has_password: boolean; guest: boolean; absorbed?: string[] };
  profile: { answers: Record<string, string | string[]>; completed: boolean };
  environments: { id: string; name: string }[];
}

export interface PublicConfig { google: boolean; installer_url: string; email: boolean; ai: boolean }

export interface ChatSummary { id: string; title: string; updated_at: string }
export interface ChatMsg { role: "user" | "assistant"; text: string }

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

async function req<T>(path: string, init: RequestInit = {}): Promise<T> {
  const r = await fetch(`/api${path}`, {
    credentials: "same-origin",
    ...init,
    headers: { "Content-Type": "application/json", ...(init.headers ?? {}) },
  });
  if (!r.ok) {
    let msg = `Something went wrong (${r.status}).`;
    try {
      const d = await r.json();
      msg = typeof d.detail === "string" ? d.detail
        : Array.isArray(d.detail) ? "Please check the form: " + d.detail.map((x: { msg: string }) => x.msg).join("; ")
        : msg;
    } catch { /* not JSON */ }
    throw new ApiError(r.status, msg);
  }
  return r.json() as Promise<T>;
}

const body = (b: unknown) => ({ method: "POST", body: JSON.stringify(b) });

export const api = {
  config: () => req<PublicConfig>("/config"),
  me: () => req<Me>("/me"),
  signup: (email: string, password: string, name: string) => req<{ ok: boolean }>("/auth/signup", body({ email, password, name })),
  resend: (email: string) => req<{ ok: boolean }>("/auth/resend", body({ email })),
  login: (email: string, password: string) => req<Me>("/auth/login", body({ email, password })),
  logout: () => req<{ ok: boolean }>("/auth/logout", { method: "POST" }),
  forgot: (email: string) => req<{ ok: boolean }>("/auth/forgot", body({ email })),
  reset: (token: string, password: string) => req<{ ok: boolean }>("/auth/reset", body({ token, password })),
  questions: () => req<Question[]>("/onboarding/questions"),
  saveAnswers: (answers: Record<string, unknown>) =>
    req<Me>("/onboarding", { method: "PUT", body: JSON.stringify({ answers }) }),
  createEnv: (name: string) => req<{ id: string; name: string }>("/environments", body({ name })),
  renameEnv: (id: string, name: string) =>
    req<{ id: string; name: string }>(`/environments/${id}`, { method: "PATCH", body: JSON.stringify({ name }) }),
  deleteEnv: (id: string) => req<{ ok: boolean }>(`/environments/${id}`, { method: "DELETE" }),
  deleteAccount: (confirm: string) => req<{ ok: boolean }>("/me/delete", body({ confirm })),
  guest: (email: string, name = "") => req<Me>("/auth/guest", body({ email, name })),
  upgrade: (email: string, password: string, name: string) =>
    req<{ ok: boolean }>("/auth/upgrade", body({ email, password, name })),
  chats: () => req<ChatSummary[]>("/chats"),
  chat: (id: string) => req<{ id: string; title: string; messages: ChatMsg[] }>(`/chats/${id}`),
  deleteChat: (id: string) => req<{ ok: boolean }>(`/chats/${id}`, { method: "DELETE" }),
};

/** Sends a message to the cloud model; calls onText for each streamed piece. */
export async function sendCloudChat(text: string, chatId: string | null, onText: (t: string) => void,
                                    signal?: AbortSignal, voice = false): Promise<string> {
  const r = await fetch("/api/chats/send", {
    method: "POST", credentials: "same-origin", signal,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, chat_id: chatId, voice }),
  });
  if (!r.ok || !r.body) {
    let msg = `Something went wrong (${r.status}).`;
    try { const d = await r.json(); if (typeof d.detail === "string") msg = d.detail; } catch { /* not JSON */ }
    throw new ApiError(r.status, msg);
  }
  const reader = r.body.getReader();
  const dec = new TextDecoder();
  let buf = "", id = chatId ?? "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let i;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const line = buf.slice(0, i).trim();
      buf = buf.slice(i + 2);
      if (!line.startsWith("data:")) continue;
      const ev = JSON.parse(line.slice(5));
      if (ev.t) onText(ev.t);
      if (ev.error) throw new ApiError(502, ev.error);
      if (ev.done) id = ev.chat_id;
    }
  }
  return id;
}
