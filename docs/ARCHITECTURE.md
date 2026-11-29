# Friday architecture

## Processes

```
┌──────────────── Windows host ─────────────────────────────────────────────┐
│                                                                           │
│  Ollama (GPU)  ◄── HTTP :11434 ──  Friday backend (Python, CPU)            │
│   qwen3:4b / phi4-mini              FastAPI :8765                           │
│   nomic-embed-text (num_gpu=0)      ├─ audio:  mic → wakeword → VAD → STT   │
│                                     ├─ brain:  router → LLM ⇄ tools         │
│                                     ├─ tts:    sentence chunks → speaker    │
│                                     ├─ memory: SQLite + Chroma (data/)      │
│                                     └─ events: EventBus ──► /ws             │
│                                                   │                         │
│  HUD (React + three.js, Vite :5173) ◄── WebSocket ┘                         │
└───────────────────────────────────────────────────────────────────────────┘
```

- **The backend owns the microphone and speakers.** Wake word works with the HUD closed.
  The HUD is a view plus controls; it never processes raw audio.
- **Only the LLM uses the GPU.** Speech runs on the CPU through onnxruntime (Silero VAD, Kokoro)
  and CTranslate2 (faster-whisper). The optional Pocket TTS uses the CPU-only PyTorch build.
  Embeddings are requested with `num_gpu: 0`.

## VRAM budget (GTX 1660 Super, 6 GB)

| Consumer | Approx. |
|---|---|
| Windows desktop + apps (measured at idle) | 1.9 GB |
| qwen3:4b Q4_K_M weights | 2.5 GB |
| KV cache, 6144 ctx, q8_0 | 0.45 GB |
| CUDA context / compute buffers | 0.4 GB |
| HUD WebGL | 0.2 GB |
| **Total** | **~5.45 GB** |

Levers, in order: `llm.num_ctx` → `OLLAMA_KV_CACHE_TYPE` → switch to `phi4-mini` → partial CPU offload.
The VRAM guard (Phase 2) applies these automatically when free VRAM drops below
`vram_guard.min_free_mb_before_call`.

## Conversation loop (Phase 2–3)

```
idle ──wake word / hotkey──► listening ──VAD end-of-speech──► thinking
  ▲                                                             │ tokens stream
  │                                                             ▼
  └──────── done / barge-in ◄──────── speaking ◄── sentence chunker → TTS queue
```

Think mode: the router enables `think: true` for analysis, planning, calendar review and
reflection. Quick voice replies skip it to save time. Reasoning text goes to the HUD's
analysis feed and is never spoken.

**Model choice:** `qwen3:4b-q4_K_M` is the original *hybrid* Qwen3: one resident model, with
thinking switched per request. Plain `qwen3:4b` on Ollama is the always-thinking 2507 build
(it ignores `think: false`; a one-sentence answer took 745 tokens), and only one 4B model fits.

## Brain (Phase 2): measured on this machine

| Turn | First token |
|---|---|
| Simple question, warm cache | 0.17–0.9 s |
| Tool call (remember) | ~1.4 s |
| Thinking mode (analysis) | ~5–7 s |
| Cold model load from disk | ~20 s (once; `keep_alive: 30m`) |

qwen3 at 6144 ctx: 3.7 GB VRAM, ~74 tok/s. Embeddings: CPU, ~30 ms.

**KV-cache rule:** the system prompt + tool schemas must stay byte-identical between turns so
Ollama reuses the cached prefix. Time, memory facts and insights travel in a `[context]` block
on the newest user message (never stored in history). Dynamic content in the system prompt
cost ~2 s per turn.

**Memory pipeline:**

```
user turn ─► search_facts (Chroma, cosine) + pinned facts + past episodes ─► [context]
reply ─► Turn rows (SQLite) + episode embedding
every N turns / session end / "remember…" without a tool call ─► FactExtractor (JSON schema)
add_fact: d < 0.03 merge · 0.03–0.20 LLM resolver (same / update / different) · else insert
          updates keep previous_content, so a wrong merge is never a loss (HUD: restore / keep both)
```

Resolver accuracy (nomic-embed-text + qwen3 4B, no thinking): 8/8 on tuned cases, 9/12 held-out;
errors are mostly the safe kind (keeping a stale fact next to the new one).

**Honesty guard:** small models over-promise. The system prompt lists what Friday CAN do and,
generated from `PLANNED_CAPABILITIES` vs the registered tools, what she CANNOT do yet. The list
shrinks automatically as tools with the matching prefix (`calendar_`, `timer_`, …) are added.

**GPU gate:** one `LLMGate` lock serialises conversation, extraction, resolver and reflection.
Background reflection runs only after 2 min of user inactivity; the daily briefing waits its turn.

## Voice (Phase 3)

```
mic ─► MicStream (16 kHz, 512-sample frames) ─► Silero VAD v6 ONNX ─► Segmenter (0.7 s pause ends)
     ─► faster-whisper base.en int8 (CPU, ~0.5 s) ─► mode logic ─► orchestrator.submit_text(source=voice)

bus events of the turn ─► SentenceChunker ─► Speaker: Kokoro ONNX synth ║ playback (pipelined)
```

- **Modes:** `wake` (wait for "Friday"), `command` (name alone / push-to-talk), `confirm` (spoken
  yes/no for a sensitive tool), `followup` (6 s after a spoken reply, no wake word needed).
- **Wake word:** keyword spotter on transcripts (`audio/wake.py`) until a trained openWakeWord model
  exists; `wakeword.engine: auto` switches automatically.
- **No AEC:** speech that *starts* while Friday is talking only counts as a wake word (barge-in),
  never as a request or confirmation, so her own voice can't trigger actions.
- **Retract-safe output:** `llm.start` carries `tool_domain`; such replies are held until a
  `tool.call` (or the final transcript), so a reply the agent retracts is never spoken.
- **Latency (3700X):** end of speech → first audio ≈ 2.2 s (0.7 s pause + 0.5 s STT + LLM + 0.4 s TTS).
- **State:** the orchestrator stays `speaking` while audio plays (`orchestrator.is_speaking`).
  The voice service drives `listening`.
- **Muted mic detection:** 10 s with a peak under 0.0003 sets `mic_silent`, and the HUD explains it.
- **Offline:** Whisper loads with `local_files_only` after the first download (no update checks).

## Environments and folder trust

```
HUD + → picker (Electron dialog / tkinter) → "Trust Friday?" → POST /api/environments/{id}/paths
model: file_read("D:/Thesis/a.pdf") → FileGuard: not trusted → NeedsApproval → confirm.request
       {tool: trust_path} (HUD dialog or spoken yes/no) → WorkspaceService.trust() → tool re-runs
```

- `WorkspaceService` (`friday/workspace.py`): `Environment` and `TrustedPath` tables. The active
  environment's paths are the only file roots (`tools.files.roots` adds fixed ones, empty by default).
- `FileGuard.check` raises `NeedsApproval` for untrusted paths. `ToolRegistry.execute` asks through the
  normal confirmation channel and retries once. A declined prompt tells the model not to retry.
- Never trustable: drive roots, the user folder itself, Windows / Program Files, AppData, `.ssh`
  and similar, and Friday's `data/` and `secrets/`. Below a trusted folder, credential-like files stay blocked.
- Missing paths are reported before asking, so a typo never triggers a trust prompt.
- The model sees the trusted paths in its per-turn context (`Agent.context_providers`).
- Chats belong to an environment (`ChatSession` table; older chats count as "General"). Switching
  environments opens that environment's latest chat. Reopening a chat switches to its environment.

## Desktop app

`desktop/main.js` (Electron): single instance, splash → starts Ollama / SearXNG (hidden scripts) and
`friday.exe` if `:8765` isn't answering → loads `http://127.0.0.1:8765` (the backend serves
`frontend/dist`). Closing hides to the tray (voice keeps working); "Quit Friday" stops the backend it
started. `preload.js` exposes only `fridayDesktop.pick(kind)`, which returns paths from the native
dialog. The page has no Node access, can't navigate off `127.0.0.1:8765` (external links open in
the browser), and every permission request is denied (the backend owns the mic). Backend log:
`data/logs/backend.log`.

## Models

`ModelService` (`brain/models.py`) lists Ollama chat models (`/api/tags` + `/api/show`
capabilities; embedding models hidden) and sets `OllamaLLM.active_model`. The choice is saved in
`data/prefs.json`. Requests only send `tools` / `think` to models that report those capabilities
(Ollama rejects them otherwise). A model without tool support can chat but can't act.

## Image generation

```
"draw …" → ToolRouter adds group "image" → image_generate(prompt, size)
  → ImageService: unload chat model (Ollama keep_alive 0) → sd-cli.exe (Vulkan)
     T5-XXL + CLIP-L on CPU, FLUX.1-schnell Q4_K_S (6.8 GB) streamed by auto-fit, 4 steps, cfg 1
  → data/images/friday-<time>-<id>.png → GET /api/images/<name> → shown inline in the chat
```

- Progress: `image.progress {step, steps}` events drive the HUD placeholder.
- The tool is registered only once all model files (each with a `.ok` checksum marker) exist.
- The chat model reloads by itself for the reply after the picture (a few seconds).
- `tools_used` stores `image` with the call, so reopened chats still show their pictures.
- Downloads: `python -m friday.imagegen.download` (pinned engine build + SHA-256 for every file).
  The VAE comes from an ungated mirror whose SHA-256 is identical to Black Forest Labs' `ae.safetensors`.

## Chats

Every turn is a `Turn` row (`session_id`). On startup the last chat is resumed if it was active
within `agent.session_idle_minutes`. The HUD lists chats, reopens one (its turns become the
model's history again) and deletes one after an inline confirmation. Facts learned from a deleted
chat stay in Memory.

## Web search

```
question ─► web_router (links / "latest" / "weather" / "who won" …) ─► run tool up front
        └─► otherwise the model may call web_search / web_fetch itself
web_search ─► SearXNG :8888 (google+bing+duckduckgo+mojeek+startpage) ─fallback─► ddgs
           ─► top 2 pages: httpx (SSRF guard) → trafilatura → most relevant ~1,200 chars
           ─► <<<WEB CONTENT: untrusted …>>> block + "answer only from this, cite sites"
```

- **SearXNG runs natively on Windows** from `services/searxng` (no Docker/WSL). Two workarounds:
  a sparse checkout skips 4 Linux template files with `:` in their names, and `shim/pwd.py`
  stands in for the Unix-only `pwd` module (only used in an unused Valkey error path).
- **News:** "news / headlines / this week" questions use SearXNG's `news` category (Google /
  Bing / DuckDuckGo News, past week) or `ddgs.news`; general search mostly returned news-site
  homepages with little readable text.
- **Recency:** "latest / recent / won …" queries ask engines for the past month
  (`time_range=month` / `timelimit=m`), widening to all time if fewer than 3 results come back.
  Without it, "who won the latest Grand Prix" was answered from an all-time-records page.
- **Speed:** search + read ≈ 1–2.5 s. The rest is the LLM reading results: the 1660 Super has no
  tensor cores and processes prompts at **~210 tok/s** (measured; batch size makes no difference),
  so result size is capped (4 results, 2 pages × 1,200 chars). Typical web answer: 5–10 s.
  Identical queries within 5 min are cached (second answer ~0.7 s).
- **Security:** web text is wrapped as untrusted data; fetches to localhost / LAN / link-local
  addresses (including after redirects) are refused, so a page can't make Friday read Ollama or
  her own API; sensitive tools still need approval in the HUD.

## Tools (Phase 4)

| Group | Tools | Needs approval |
|---|---|---|
| core | remember, recall, forget, web_search, web_fetch | forget; web_fetch of links nobody gave |
| tasks | timer_remind, timer_start, timer_list, timer_cancel, task_add/list/complete/delete, note_add/search/delete | task_delete, note_delete |
| calendar | calendar_agenda, calendar_week, calendar_find_free, calendar_add_event, calendar_move_event, calendar_delete_event | move, delete |
| files | file_list, file_find, file_read, file_create, file_move, file_delete (→ Recycle Bin) | move, delete |
| system | system_stats, system_open, system_clipboard_get/set | clipboard read |
| code | code_run_python, code_run_shell | always |

**Per-turn tool groups.** All schemas together are ~2,500 tokens; at ~210 tok/s each prompt
cache miss would cost ~10 s. `ToolRouter` sends `core` plus only the groups the message names
(keywords), keeping the previous turn's groups for two follow-ups ("make it 4pm").

**Small-model reliability (measured, 15 live requests).** First run: 6/15 used the right tool;
the rest claimed actions they never did ("I've marked it done") or invented data. Cause: history
stored only final replies, so the model learned to "act" by talking. Fixes:
1. Past tool calls are replayed into history (`Turn.tools_used`).
2. If a request names a tool domain and the reply used no tool, the reply is retracted
   (`llm.retract`) and the model is told to use a tool (one retry).
3. Groups don't pile up across turns; weekday names don't trigger the calendar.
Result: 15/15 correct tool calls. Final replies are cleaned in code (markdown, stock filler).

**Times.** Tools take natural phrases ("Friday 3pm", "at 6", "in 20 minutes"); `timeparse.py`
resolves them with explicit rules plus dateparser for dates (25/25 test phrases).

**Reminders.** SQLite rows; one asyncio loop sleeps until the next due time (≤30 s, woken on
changes). Missed ones fire at startup, marked missed. Delivery: HUD toast + chime, a native Windows
notification (WinRT via PowerShell, XML passed on stdin), and from Phase 3, speech.

**Safety boundaries in code:** file tools are confined to `tools.files.roots` (default `~`) and
always deny AppData, .ssh, Friday's secrets and credential-like files; `system_open` only starts
Start Menu shortcuts and non-executable files; code runs only after approval (time-limited,
scratch folder; not an OS sandbox).

## WebSocket protocol (`/ws`)

Server → client (JSON, every event carries `type` and `ts`):

| type | payload | phase |
|---|---|---|
| `hello` | `version, state, assistant` | 1 |
| `state` | `state: idle\|listening\|thinking\|speaking` | 1 |
| `resources` | `cpu_percent, ram_*, gpu{vram_*}` every 2 s | 1 |
| `audio.level` | `source: mic\|tts, rms` (mic ~10 Hz, tts ~12 Hz) | 3 |
| `voice.status` | `ready, mic_on, mode, wake_engine, speak_typed, mic_silent, …` | 3 |
| `session` | `session_id` (another chat opened / new chat) | 3 |
| `workspace` | `active` environment (name, trusted paths) | 3 |
| `transcript` | `role, text, final` | 2–3 |
| `llm.token` / `llm.thinking` | `text` | 2 |
| `tool.call` / `tool.result` | `name, args / result` | 4 |
| `confirm.request` | `id, action, summary` | 4 |
| `insight` | `title, body, source` | 2 |

`hello` also carries `session_id` and `voice`. Also (Phase 2): `llm.start {think, tool_domain}`, `llm.cancelled`, `confirm.closed`, `memory.learned`,
`activity {source, status}`, `error {source, message}`.

Client → server: `ping`, `ui.text_input {text}`, `ui.stop` (also stops speech),
`confirm.response {id, approved}`, `ui.push_to_talk`, `ui.voice {mic?, speak_typed?}`.

## REST (Phase 2)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | dependency status, model, tool list |
| GET | `/api/resources` | CPU / RAM / VRAM snapshot |
| POST | `/api/chat` | blocking chat (scripts / curl) |
| GET/POST | `/api/memory/facts` | list / add facts |
| PATCH/DELETE | `/api/memory/facts/{id}` | edit, pin, restore (`clear_previous`) / delete |
| POST | `/api/memory/facts/{id}/split` | undo an automatic merge ("keep both") |
| GET | `/api/memory/search?q=` | semantic search |
| GET | `/api/insights` · POST `/api/insights/{id}/dismiss` | analysis feed |
| POST | `/api/reflection/run` · `/api/reflection/briefing` | on-demand reflection / briefing |
| GET | `/api/chats` · `/api/chats/{id}` | saved chats (newest first) · one chat's turns |
| POST | `/api/chats/new` · `/api/chats/{id}/resume` | start a new chat · continue an old one |
| DELETE | `/api/chats/{id}` | delete a chat's messages (HUD confirms first) |
| GET/POST | `/api/environments` | list · create (+ switch to it) |
| PATCH/DELETE | `/api/environments/{id}` | rename · delete (chats move to General; files untouched) |
| POST | `/api/environments/{id}/activate` | switch environment (opens its latest chat) |
| POST/DELETE | `/api/environments/{id}/paths[/{pid}]` | trust a folder/file · remove access |
| POST | `/api/pick` | native file/folder dialog (browser HUD; localhost only) |
| GET/POST | `/api/models` · `/api/models/select` | installed chat models · switch model |
| GET | `/api/images/{name}` | a generated image |

## Module map

| Package | Responsibility |
|---|---|
| `friday.config` | `config.yaml` + `.env` → typed `Settings` |
| `friday.events` | async pub/sub; drops oldest events for slow clients |
| `friday.resources` | psutil + NVML snapshot |
| `friday.health` | non-fatal dependency checks (Ollama, calendar, wake word) |
| `friday.brain` *(P2)* | Ollama client, think router, agent/tool loop, VRAM guard |
| `friday.memory` *(P2)* | SQLite facts/episodes, Chroma vectors, fact extraction, retrieval |
| `friday.reflection` *(P2)* | scheduled insights + daily briefing |
| `friday.audio` | mic/speaker I/O, Silero VAD + segmenter, wake word, faster-whisper STT, model download |
| `friday.tts` | `BaseTTSEngine`, Kokoro and Pocket engines, sentence chunker, pipelined `Speaker` |
| `friday.voice` | `VoiceService`: listening modes, push-to-talk hotkey, speech output from bus events |
| `friday.api.chats` | chat history REST |
| `friday.workspace` | environments, trusted paths, what can never be trusted |
| `friday.api.workspaces` | environments REST + native picker |
| `friday.tools` | `@tool` registry (groups, confirmations), memory, web, files, system, code, `timeparse` |
| `friday.organizer` | reminders/timers scheduler, tasks, notes, Windows notifications |
| `friday.integrations.google_calendar` | OAuth, API client, schedule analyzer, calendar tools |
| `friday.brain.tool_router` | picks the tool groups sent to the LLM each turn |
| `friday.brain.web_router` | pre-routes obvious web questions so the 4B model doesn't refuse |
