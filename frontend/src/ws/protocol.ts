// Mirrors backend/friday events (see docs/ARCHITECTURE.md → WebSocket protocol).

export type AssistantState = "idle" | "listening" | "thinking" | "speaking";

export interface GpuStats {
  name: string;
  vram_total_mb: number;
  vram_used_mb: number;
  vram_free_mb: number;
  util_percent: number;
  temperature_c: number | null;
}

export interface ResourceSnapshot {
  cpu_percent: number;
  ram_total_mb: number;
  ram_used_mb: number;
  ram_percent: number;
  gpu: GpuStats | null;
}

export interface Fact {
  id: number;
  content: string;
  category: string;
  confidence: number;
  source: string;
  pinned: boolean;
  previous_content: string | null;
  use_count: number;
  created_at: string;
  updated_at: string;
}

export interface Insight {
  id: number;
  kind: string;
  title: string;
  body: string;
  created_at?: string;
}

export interface Task {
  id: number;
  title: string;
  due_at: string | null;
  priority: string;
  done: boolean;
}

export interface Reminder {
  id: number;
  text: string;
  due_at: string;
  kind: "reminder" | "timer";
  repeat: string | null;
}

export interface CalEvent {
  id: string;
  title: string;
  start: string;
  end: string;
  all_day: boolean;
  location: string;
  declined: boolean;
}

export interface CalendarDay {
  date: string;
  events: CalEvent[];
  meeting_hours: number;
  warnings: string[];
  focus_slots: [string, string][];
}

export interface CalendarStatus {
  enabled: boolean;
  credentials_present: boolean;
  authorized: boolean;
  connected: boolean;
  error: string | null;
}

export interface VoiceStatus {
  enabled: boolean;
  ready: boolean;
  error?: string | null;
  mic_on?: boolean;
  mode?: "wake" | "command" | "confirm" | "followup";
  wake_engine?: string;
  stt_model?: string;
  tts_engine?: string;
  voice?: string | null;
  speak_typed?: boolean;
  hotkey?: string;
  input_device?: string | null;
  mic_silent?: boolean;
}

export interface TrustedPath {
  id: number;
  path: string;
  kind: "folder" | "file";
  exists: boolean;
}

export interface EnvironmentInfo {
  id: number;
  name: string;
  default: boolean;
  paths: TrustedPath[];
}

export interface EnvironmentsState {
  active: number;
  session_id: string;
  environments: EnvironmentInfo[];
}

export interface ModelInfo {
  name: string;
  family?: string;
  params?: string;
  quant?: string;
  size_gb: number;
  tools: boolean;
  thinking: boolean;
  vision: boolean;
}

export interface AccountInfo {
  status: "signed_in" | "signed_out" | "offline" | "error";
  message: string;
  user: { id: string; email: string; name: string; google?: boolean; guest?: boolean } | null;
  profile: Record<string, string | string[]>;
}

export interface ChatSummary {
  id: string;
  title: string;
  started_at: string;
  last_at: string;
  turns: number;
  environment_id?: number;
}

export interface ChatTurn {
  id: number;
  role: "user" | "assistant";
  text: string;
  tools: { name: string; args: Record<string, unknown>; image?: string }[];
  at: string;
}

type Ts = { ts: number };

export type ServerEvent =
  | { type: "hello"; version: string; state: AssistantState; assistant: string; model?: string;
      session_id?: string; voice?: VoiceStatus; environment?: EnvironmentInfo;
      locked?: boolean; account?: AccountInfo | null; cloud_llm?: boolean }
  | ({ type: "llm.fallback"; active: boolean; reason: string } & Ts)
  | ({ type: "workspace"; active: EnvironmentInfo } & Ts)
  | ({ type: "model"; name: string } & Ts)
  | ({ type: "suggestion"; id: number; title: string; body: string; action: string } & Ts)
  | ({ type: "tool.output"; name: string; line: string } & Ts)
  | ({ type: "image.progress"; step: number; steps: number; phase: string; name: string } & Ts)
  | ({ type: "voice.status" } & VoiceStatus & Ts)
  | ({ type: "audio.level"; source: "mic" | "tts"; rms: number } & Ts)
  | ({ type: "session"; session_id: string } & Ts)
  | ({ type: "state"; state: AssistantState } & Ts)
  | ({ type: "resources" } & Ts & ResourceSnapshot)
  | { type: "pong" }
  | ({ type: "transcript"; role: "user" | "assistant"; text: string; final: boolean; turn: string;
       think?: boolean; stats?: Record<string, number | string>; source?: string } & Ts)
  | ({ type: "llm.start"; turn: string; think: boolean } & Ts)
  | ({ type: "llm.thinking"; turn: string; text: string } & Ts)
  | ({ type: "llm.token"; turn: string; text: string } & Ts)
  | ({ type: "llm.cancelled"; turn: string } & Ts)
  | ({ type: "llm.retract"; turn: string } & Ts)
  | ({ type: "reminder"; id: number; kind: "reminder" | "timer"; text: string; missed: boolean;
       due_at: string } & Ts)
  | ({ type: "tool.call"; turn: string; name: string; args: Record<string, unknown> } & Ts)
  | ({ type: "tool.result"; turn: string; name: string; ok: boolean; denied: boolean;
       output: string } & Ts)
  | ({ type: "confirm.request"; id: string; tool: string; args: Record<string, unknown>;
       summary: string } & Ts)
  | ({ type: "confirm.closed"; id: string } & Ts)
  | ({ type: "insight" } & Insight & Ts)
  | ({ type: "memory.learned"; id: number; content: string; category: string } & Ts)
  | ({ type: "activity"; source: string; status: string } & Ts)
  | ({ type: "error"; source: string; message: string; turn?: string } & Ts);

export type ClientMessage =
  | { type: "ping" }
  | { type: "ui.text_input"; text: string }
  | { type: "ui.stop" }
  | { type: "ui.push_to_talk" }
  | { type: "ui.voice"; mic?: boolean; speak_typed?: boolean }
  | { type: "confirm.response"; id: string; approved: boolean };

export function parseServerEvent(raw: string): ServerEvent | null {
  try {
    const msg = JSON.parse(raw);
    return msg && typeof msg.type === "string" ? (msg as ServerEvent) : null;
  } catch {
    return null;
  }
}
