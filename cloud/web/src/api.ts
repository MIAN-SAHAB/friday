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
  user: { id: string; email: string; name: string; email_verified: boolean; google: boolean; has_password: boolean };
  profile: { answers: Record<string, string | string[]>; completed: boolean };
  environments: { id: string; name: string }[];
}

export interface PublicConfig { google: boolean; installer_url: string; email: boolean }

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
};
