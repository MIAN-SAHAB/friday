import { create } from "zustand";
import type { Page } from "../nav";
import type { AccountInfo, AssistantState, ChatTurn, EnvironmentInfo, Insight, ResourceSnapshot, ServerEvent, VoiceStatus } from "../ws/protocol";

export interface Toast {
  id: string;
  title: string;
  body: string;
  action?: string;                 // Friday's suggestion: message to send on "Do it"
}

export type Connection = "connecting" | "open" | "closed";

export interface ToolActivity {
  name: string;
  args: Record<string, unknown>;
  status: "running" | "ok" | "error" | "denied";
  output?: string;
  image?: string;          // generated image id (served at /api/images/<id>)
}

export interface ChatMessage {
  id: string;              // turn id + role
  turn: string;
  role: "user" | "assistant" | "system";
  text: string;
  thinking: string;
  think: boolean;
  tools: ToolActivity[];
  streaming: boolean;
  stats?: Record<string, number | string>;
  voice?: boolean;         // spoken, not typed
}

export interface PendingConfirm {
  id: string;
  tool: string;
  summary: string;
}

interface FridayStore {
  connection: Connection;
  version: string | null;
  model: string | null;
  state: AssistantState;
  resources: ResourceSnapshot | null;
  messages: ChatMessage[];
  sessionId: string | null;
  voice: VoiceStatus | null;
  page: Page;
  locked: boolean;                 // no verified Friday account: show the sign-in screen
  account: AccountInfo | null;
  imageProgress: { step: number; steps: number; phase: string } | null;
  toolOutput: string[];
  suggestionsVersion: number;            // live lines of the running command (coding mode)
  environment: EnvironmentInfo | null;
  envVersion: number;              // bumps when environments change (switcher refetches)
  chatsVersion: number;            // bumps when the chat list may have changed
  cloudLLM: boolean;               // local AI offline: Friday is thinking with the cloud model
  talkMode: boolean;               // full-screen voice conversation view
  setTalkMode: (on: boolean) => void;
  setHistory: (sessionId: string, turns: ChatTurn[]) => void;
  confirm: PendingConfirm | null;
  insights: Insight[];
  learned: number;                 // bumps when memory changes, panels refetch
  organizerVersion: number;        // bumps when tasks/reminders/notes change
  calendarVersion: number;         // bumps when calendar events change
  toasts: Toast[];
  dismissToast: (id: string) => void;
  setConnection: (c: Connection) => void;
  setInsights: (i: Insight[]) => void;
  apply: (ev: ServerEvent) => void;
}

const MAX_MESSAGES = 200;

/** Live mic / speech loudness (~10-20 updates/s). Kept outside React state on purpose: the orb
 *  reads it every animation frame, and re-rendering the HUD at that rate would be wasteful. */
export const audioLevels = { mic: 0, tts: 0, micAt: 0, ttsAt: 0 };

/** Stored turns (from /api/chats/{id}) -> chat bubbles. */
export function turnsToMessages(turns: ChatTurn[]): ChatMessage[] {
  return turns.map((t) => ({
    id: `h${t.id}`, turn: `h${t.id}`, role: t.role, text: t.text, thinking: "", think: false,
    tools: t.tools.map((c) => ({ name: c.name, args: c.args, status: "ok" as const, image: c.image })),
    streaming: false,
  }));
}

function upsertAssistant(msgs: ChatMessage[], turn: string,
                         fn: (m: ChatMessage) => ChatMessage): ChatMessage[] {
  const id = `${turn}:assistant`;
  const idx = msgs.findIndex((m) => m.id === id);
  if (idx === -1) {
    const fresh: ChatMessage = { id, turn, role: "assistant", text: "", thinking: "",
      think: false, tools: [], streaming: true };
    return [...msgs, fn(fresh)].slice(-MAX_MESSAGES);
  }
  const copy = msgs.slice();
  copy[idx] = fn(copy[idx]);
  return copy;
}

export const useFriday = create<FridayStore>((set) => ({
  connection: "connecting",
  version: null,
  model: null,
  state: "idle",
  resources: null,
  messages: [],
  sessionId: null,
  voice: null,
  page: "chat",
  locked: false,
  account: null,
  imageProgress: null,
  toolOutput: [],
  suggestionsVersion: 0,
  environment: null,
  envVersion: 0,
  chatsVersion: 0,
  cloudLLM: false,
  talkMode: false,
  setTalkMode: (talkMode) => set({ talkMode }),
  setHistory: (sessionId, turns) => set((s) => (s.sessionId !== sessionId ? {} : {
    // A reply still streaming when the history arrived is not in it yet: keep it.
    messages: [...turnsToMessages(turns), ...s.messages.filter((m) => m.streaming)].slice(-MAX_MESSAGES),
  })),
  confirm: null,
  insights: [],
  learned: 0,
  organizerVersion: 0,
  calendarVersion: 0,
  toasts: [],
  dismissToast: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
  setConnection: (connection) => set({ connection }),
  setInsights: (insights) => set({ insights }),
  apply: (ev) => {
    switch (ev.type) {
      case "hello":
        set({ version: ev.version, state: ev.state, model: ev.model ?? null,
              sessionId: ev.session_id ?? null, voice: ev.voice ?? null,
              environment: ev.environment ?? null, locked: !!ev.locked, account: ev.account ?? null,
              cloudLLM: !!ev.cloud_llm });
        break;
      case "llm.fallback":
        set((s) => ({ cloudLLM: ev.active, toasts: ev.active === s.cloudLLM ? s.toasts : [...s.toasts, {
          id: `fb${ev.ts}`,
          title: ev.active ? "Using cloud AI" : "Local AI is back",
          body: ev.active ? "Friday's local AI isn't running, so she's thinking with the cloud model (Gemini) for now."
            : "Friday is thinking on your PC again.",
        }] }));
        break;
      case "image.progress":
        set({ imageProgress: ev.phase === "Done" ? null : { step: ev.step, steps: ev.steps, phase: ev.phase } });
        break;
      case "suggestion":
        set((s) => ({
          suggestionsVersion: s.suggestionsVersion + 1,
          toasts: [...s.toasts, { id: `s${ev.id}`, title: "Friday suggests", body: ev.title, action: ev.action }],
        }));
        break;
      case "tool.output":
        set((s) => ({ toolOutput: [...s.toolOutput, ev.line].slice(-8) }));
        break;
      case "model":
        set({ model: ev.name });
        break;
      case "workspace":
        set((s) => ({ environment: ev.active, envVersion: s.envVersion + 1 }));
        break;
      case "voice.status": {
        const { type: _t, ts: _ts, ...voice } = ev;
        set({ voice });
        break;
      }
      case "audio.level":
        if (ev.source === "mic") { audioLevels.mic = ev.rms; audioLevels.micAt = performance.now(); }
        else { audioLevels.tts = ev.rms; audioLevels.ttsAt = performance.now(); }
        break;
      case "session":  // another chat was opened or a new one started
        set((s) => ({ sessionId: ev.session_id, messages: [], chatsVersion: s.chatsVersion + 1 }));
        break;
      case "state":
        set({ state: ev.state });
        break;
      case "resources": {
        const { type: _t, ts: _ts, ...snap } = ev;
        set({ resources: snap });
        break;
      }
      case "transcript":
        if (ev.role === "user") {
          set((s) => ({ messages: [...s.messages, {
            id: `${ev.turn}:user`, turn: ev.turn, role: "user", text: ev.text, thinking: "",
            think: false, tools: [], streaming: false, voice: ev.source === "voice",
          } satisfies ChatMessage].slice(-MAX_MESSAGES) }));
        } else {
          set((s) => ({ chatsVersion: s.chatsVersion + 1,
            messages: upsertAssistant(s.messages, ev.turn, (m) => ({
              ...m, text: ev.text, streaming: false, stats: ev.stats, think: ev.think ?? m.think,
            })) }));
        }
        break;
      case "llm.start":
        set((s) => ({ messages: upsertAssistant(s.messages, ev.turn, (m) => ({ ...m, think: ev.think })) }));
        break;
      case "llm.thinking":
        set((s) => ({ messages: upsertAssistant(s.messages, ev.turn,
          (m) => ({ ...m, thinking: m.thinking + ev.text })) }));
        break;
      case "llm.token":
        set((s) => ({ messages: upsertAssistant(s.messages, ev.turn,
          (m) => ({ ...m, text: m.text + ev.text })) }));
        break;
      case "llm.retract":  // reply discarded: it claimed an action without using a tool
        set((s) => ({ messages: upsertAssistant(s.messages, ev.turn, (m) => ({ ...m, text: "" })) }));
        break;
      case "reminder":
        set((s) => ({
          organizerVersion: s.organizerVersion + 1,
          toasts: [...s.toasts, {
            id: `r${ev.id}-${ev.ts}`,
            title: ev.kind === "timer" ? "Timer done" : "Reminder",
            body: ev.text + (ev.missed ? " (missed while Friday was off)" : ""),
          }],
        }));
        break;
      case "llm.cancelled":
        set((s) => ({ messages: upsertAssistant(s.messages, ev.turn,
          (m) => ({ ...m, streaming: false, text: m.text + " [stopped]" })) }));
        break;
      case "tool.call":
        set((s) => ({ toolOutput: [], messages: upsertAssistant(s.messages, ev.turn, (m) => ({
          ...m, tools: [...m.tools, { name: ev.name, args: ev.args, status: "running" }],
        })) }));
        break;
      case "tool.result":
        set((s) => ({ messages: upsertAssistant(s.messages, ev.turn, (m) => {
          const tools = m.tools.slice();
          const i = tools.findLastIndex((t) => t.name === ev.name && t.status === "running");
          if (i >= 0) tools[i] = { ...tools[i], output: ev.output,
            status: ev.denied ? "denied" : ev.ok ? "ok" : "error" };
          return { ...m, tools };
        }),
        learned: ev.name === "remember" || ev.name === "forget" ? s.learned + 1 : s.learned,
        organizerVersion: /^(task_|timer_|note_)/.test(ev.name) ? s.organizerVersion + 1 : s.organizerVersion,
        calendarVersion: ev.name.startsWith("calendar_") ? s.calendarVersion + 1 : s.calendarVersion,
        }));
        break;
      case "confirm.request":
        set({ confirm: { id: ev.id, tool: ev.tool, summary: ev.summary } });
        break;
      case "confirm.closed":
        set((s) => (s.confirm?.id === ev.id ? { confirm: null } : {}));
        break;
      case "insight": {
        const { type: _t, ts: _ts, ...insight } = ev;
        set((s) => ({ insights: [insight, ...s.insights.filter((i) => i.id !== insight.id)] }));
        break;
      }
      case "memory.learned":
        set((s) => ({ learned: s.learned + 1 }));
        break;
      case "error":
        set((s) => ({ messages: [...s.messages, {
          id: `err-${ev.ts}`, turn: ev.turn ?? "", role: "system", text: ev.message,
          thinking: "", think: false, tools: [], streaming: false,
        } satisfies ChatMessage] }));
        break;
    }
  },
}));
