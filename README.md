# F.R.I.D.A.Y.

A 100% open-source, fully local, voice-driven personal assistant with a reactive HUD,
long-term memory, self-reflection, and Google Calendar integration.
It is tuned for a Ryzen 7 3700X, 16–32 GB RAM and a 6 GB GTX 1660 Super.

> **Status: Phase 3 (voice).** Say **"Friday, …"** (or press Ctrl+Alt+Space) and she answers out
> loud, speaking while she is still thinking. Everything runs locally on the CPU: Silero VAD,
> faster-whisper and Kokoro TTS. She also chats in the HUD (chats are saved and can be reopened),
> learns facts about you, reflects in the background, and searches the web through a private,
> self-hosted SearXNG. She handles reminders, timers, to-dos, notes, files, apps, a code runner
> (always asks first) and Google Calendar with schedule analysis. See [docs/VOICE.md](docs/VOICE.md).

## Accounts, website and installer

- **Website + accounts** (`cloud/`): sign up with email (confirmation email via Gmail SMTP) or
  Google, answer a few onboarding questions, manage environments, download the installer.
  Free hosting on Vercel + Neon: see [docs/DEPLOY.md](docs/DEPLOY.md).
- **Desktop sign-in** (always online): with `account.enabled: true` Friday shows a sign-in screen,
  signs in through the website, and keeps each account's chats, memory and environments in its
  own folder. Onboarding answers shape how she talks to you and what she suggests.
- **Friday's own suggestions:** while you're idle she proposes a few concrete next steps (with a
  "Do it" button), as often as you chose during onboarding.
- **Installer:** `scriptsuild-installer.ps1` → `desktopelease\Friday-Setup-<version>.exe`
  (~130 MB). One shortcut starts everything; first run installs Python, Ollama (asks first) and the
  models into `%LOCALAPPDATA%\Friday` (15-40 min depending on your connection).

## Stack

| Layer | Components (license) |
|---|---|
| LLM (GPU) | Ollama (MIT) · `qwen3:4b-q4_K_M` hybrid thinking (Apache 2.0) · `phi4-mini` fallback (MIT) |
| Memory | ChromaDB (Apache 2.0) · SQLite / SQLModel (MIT) · `nomic-embed-text` on CPU (Apache 2.0) |
| Voice (CPU) | Silero VAD v6 (MIT) · faster-whisper / CTranslate2 (MIT) · Kokoro-82M (Apache 2.0) via kokoro-onnx (MIT) · onnxruntime (MIT) · sounddevice / PortAudio (MIT) · optional: Pocket TTS voice cloning (MIT code, CC BY 4.0 weights), openWakeWord (Apache 2.0) |
| Backend | Python 3.11 · FastAPI · Uvicorn · Pydantic · APScheduler |
| HUD | React · Vite · TypeScript · Tailwind · three.js / react-three-fiber · zustand |
| Desktop | Electron (MIT) |
| Images | stable-diffusion.cpp (MIT, Vulkan build) · FLUX.1-schnell Q4_K_S GGUF + T5-XXL / CLIP-L / VAE (Apache 2.0) |
| Web | SearXNG self-hosted metasearch (AGPL-3.0) · `ddgs` fallback (MIT) · trafilatura (Apache 2.0) |
| Calendar | google-api-python-client · google-auth-oauthlib (Apache 2.0) |

License notes: Kokoro's phonemes come from eSpeak NG and `phonemizer`, both GPL-3.0 (open source,
not permissive). Ollama uses NVIDIA's
proprietary driver and CUDA runtime for GPU access. Only a self-trained "Friday" wake-word
model is used, never openWakeWord's non-commercial bundled models.

## Quick start (Windows)

```powershell
# 1. One-time setup: installs uv / Ollama / Node if missing, Python + npm deps, and downloads models
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1

# 2. Run the desktop app (starts Ollama, search and the backend for you)
scripts\friday-desktop.bat

# optional: Desktop + Start Menu shortcuts
powershell -ExecutionPolicy Bypass -File scripts\install-shortcut.ps1
```

Closing the window keeps Friday in the tray, still listening; quit from the tray icon. The HUD also
works in a browser at http://127.0.0.1:8765 (`scripts\start.bat` runs the dev setup with hot reload).

**Using it.** The left sidebar (toggle with the panel icon) has search, **Settings**, the
**Calendar / Tasks / Memory / System** pages, and your **environments** with their chats. In the chat
box: **+** gives Friday files/folders, the model chip switches the local LLM, 🎙 talks.

**Models.** Any chat model installed in Ollama shows up in the model menu (tools / thinking / vision
badges). One ~4B model fits the 6 GB GPU at a time; switching loads it in a few seconds. Add more
with `ollama pull gemma3:4b` (or any other).

**Pictures.** "Friday, draw a cozy cabin in a snowy forest" creates the image locally with
FLUX.1-schnell (Apache 2.0) run by stable-diffusion.cpp (MIT, Vulkan). Install once with
`scripts\setup.ps1 -Extras brain,tools,voice,image` (~10 GB, checksum-verified). Images are saved in
`data\images` and shown in the chat.

**Environments and folder access.** Friday only touches files you trust. Pick an environment
(header **ENV ▾**, e.g. "Thesis"), then click **+ → Add folder / Add files** and confirm, or just
ask ("summarise the PDFs in D:\Thesis"): she asks *"Trust Friday to work in …?"* first. Each
environment keeps its own trusted folders and chats. Drive roots, Windows folders, AppData and
key/password files can never be trusted.

Optional extras: `clone` (Pocket TTS voice cloning, adds CPU-only PyTorch) and `wakeword`
(openWakeWord, for a trained model):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -Extras brain,tools,voice,clone -SkipModels
```

## Layout

```
backend/    Python package `friday` (FastAPI, brain, memory, audio, tts, tools, workspace)
frontend/   React + three.js HUD
desktop/    Electron shell: window, tray, native file pickers
scripts/    setup.ps1, friday-desktop.bat, install-shortcut.ps1, start.ps1/.bat (dev)
docs/       ARCHITECTURE.md, VOICE.md, GOOGLE_CALENDAR_SETUP.md
config.yaml all tunables; override any key in .env as FRIDAY_<SECTION>__<KEY>
data/ models/ secrets/   gitignored runtime state, weights, OAuth files
```

## Development

```powershell
cd backend;  uv run pytest            # backend tests
cd frontend; npm test; npm run build  # HUD tests + typecheck/build
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the process model, VRAM budget and
WebSocket protocol.

## Roadmap

- [x] **Phase 1:** Scaffold, config, health/resources API, placeholder HUD
- [x] **Phase 2:** Ollama client (think + tools), VRAM guard, memory, self-reflection, chat HUD
- [x] **Web search** (pulled forward from Phase 4): SearXNG + ddgs, page reading, injection guards
- [x] **Phase 3:** voice: VAD, keyword wake word, faster-whisper STT, Kokoro TTS with sentence
      streaming, barge-in, follow-ups, spoken confirmations, Pocket TTS voice cloning ([guide](docs/VOICE.md));
      saved and reopenable chats
- [x] **Desktop app + environments:** Electron window/tray, native pickers, named environments with
      per-environment trusted folders and chats, "trust this folder?" prompts
- [x] **Phase 4:** reminders/timers (Windows notifications), to-dos, notes, files, apps, clipboard,
      code runner, Google Calendar + schedule analyzer ([setup guide](docs/GOOGLE_CALENDAR_SETUP.md))
- [ ] **Phase 5:** Audio-reactive orb, transcript/insight/calendar/memory/voice panels
- [x] **UI 2.0 + models + images:** sidebar with search and pages, plum/violet theme, model switcher,
      local image generation (FLUX.1-schnell)
- [ ] **Phase 6:** Installer (.exe), wake-word training guide
