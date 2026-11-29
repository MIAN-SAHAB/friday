# models/

Local model weights (gitignored). Populated by `scripts/setup.ps1` / `backend` model downloaders.

| Path | Contents | License |
|---|---|---|
| `wakeword/friday.onnx` | Custom openWakeWord "Friday" model (trained by you, Phase 6 docs) | yours |
| `whisper/` | faster-whisper CTranslate2 weights | MIT |
| `tts/kokoro/` | Kokoro-82M | Apache 2.0 |
| `tts/pocket/` | Pocket TTS | CC BY 4.0 (weights) |

Ollama models (`qwen3:4b`, `phi4-mini`, `nomic-embed-text`) live in Ollama's own store
(`%USERPROFILE%\.ollama\models`), not here.
