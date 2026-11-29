# Talking to Friday

Everything runs on the CPU (the GPU stays with the LLM), and no audio leaves your PC.

## Using it

| Do | What happens |
|---|---|
| "Friday, what's on tomorrow?" | One breath: name + request. |
| "Hey Friday." … "set a ten minute timer" | Name alone: a rising chime, then Friday waits up to 8 s for the request. |
| **Ctrl+Alt+Space** or the 🎙 button in the HUD | Push-to-talk: listening starts at once (and interrupts Friday). Press again to cancel. |
| Answer right after she speaks | For 6 s after a spoken reply she listens without the wake word ("and on Friday?"). |
| "Friday, stop." | Barge-in: she stops talking. The HUD's STOP button does the same. |
| "Friday, stop listening." / "go to sleep" / "mute yourself" | The mic closes for real. Only the mic button, Ctrl+Alt+Space or typing "start listening" opens it again. |
| "…, Friday?" at the end | Also works: "what's the weather, Friday?" ("Is it on Friday?" doesn't wake her.) |

**Confirmations by voice.** When a voice request needs approval (deleting, moving events, running code),
Friday reads the action out and asks "Should I go ahead?". Only a clear *yes / go ahead / do it*
or *no / cancel / stop* counts; anything else is ignored and the HUD dialog stays open.

**Typed chats** stay silent by default. Turn on *Speak typed replies* in the HUD's Voice panel to
hear those too. Reminders and timers are always spoken (plus the toast and Windows notification).

## How it works

```
mic 16 kHz ─► Silero VAD (ONNX, 32 ms frames) ─► utterance ─► faster-whisper base.en ─► "Friday …"?
                                                                                    └► orchestrator
LLM tokens ─► sentence chunker ─► Kokoro (ONNX) ─► speakers      (next sentence synthesizes while
                                                                  the current one plays)
```

Measured on the Ryzen 7 3700X:

| Step | Time |
|---|---|
| End-of-speech detection (pause) | 0.7 s (`vad.min_silence_ms`) |
| Speech recognition, base.en int8 | ~0.5 s per request (small.en: ~1.8 s) |
| LLM first sentence (warm) | 0.3–1 s |
| Kokoro first sentence | ~0.4 s (≈0.3× real time) |
| **You stop talking → Friday starts talking** | **~2.2 s** |

**No echo cancellation.** With speakers (not headphones) the mic hears Friday herself. So speech
that *starts while she is talking* is only checked for her name (barge-in); it never counts as a
request, follow-up or "yes". A wake word said over her own voice is less reliable. Headphones help.

**Wake word.** Until a custom model is trained, Friday uses a *keyword spotter*: every speech
segment is transcribed (~0.5 s of CPU) and checked for "Friday" as a form of address. Background
conversation costs some CPU but nothing is stored or sent anywhere. A trained openWakeWord model
(`models/wakeword/friday.onnx`) is picked up automatically (`wakeword.engine: auto`); the training
guide arrives in Phase 6. openWakeWord's bundled models are non-commercial, so Friday never uses them.

## Voices

Kokoro has 54 voices. Set one in `config.yaml`:

```yaml
tts:
  kokoro:
    voice: af_heart   # af_bella, af_nicole, af_sky, bf_emma, bf_isabella, am_michael, bm_george, ...
    speed: 1.0
```

### Voice cloning (optional): Pocket TTS

Kyutai's Pocket TTS (code MIT, weights CC-BY-4.0) runs on the CPU at about Kokoro's speed and can speak
in a voice from a 5–15 s recording.

1. Install it: `powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -Extras brain,tools,voice,clone -SkipModels`
   (adds CPU-only PyTorch, ~350 MB; it can't use the GPU).
2. Built-in voices work right away: set `tts.engine: pocket` and `tts.pocket.voice: jane`
   (or alba, mary, eve, anna, michael, george, …).
3. **Cloning a voice** needs Kyutai's gated cloning weights:
   - Sign in at <https://huggingface.co/kyutai/pocket-tts> and accept the terms.
   - Create a *read* token at <https://huggingface.co/settings/tokens> and run `uvx hf auth login` in a terminal.
   - Record 5–15 s of clean speech (no music or echo) as `data\voices\me.wav`, then set
     `tts.pocket.voice_sample: data/voices/me.wav`.

   The first start analyses the sample (cached as `me.safetensors`).
4. Restart Friday.

Only clone a voice you have the right to use: your own, or with the speaker's consent.

## Settings (config.yaml)

| Key | Default | |
|---|---|---|
| `audio.enabled` | true | false = text-only Friday (mic never opened) |
| `audio.input_device` / `output_device` | null | default device; or a name fragment like `"USB"` |
| `audio.push_to_talk_hotkey` | ctrl+alt+space | global hotkey |
| `audio.follow_up_seconds` | 6 | 0 disables follow-up listening |
| `audio.chimes` | true | listening chime |
| `vad.min_silence_ms` | 700 | shorter = snappier, but may cut you off mid-pause |
| `stt.model` | base.en | small.en is more accurate, ~1.3 s slower |
| `tts.speak_typed_replies` | false | also toggle in the HUD |

## Troubleshooting

| Problem | Fix |
|---|---|
| HUD: "The microphone is sending only silence" | The mic is muted in Windows: Settings → System → Sound → Input → unmute / raise volume. |
| She never reacts to "Friday" | Check the Voice panel's mic meter moves when you talk. Say the name first, clearly: "Friday, …". |
| She reacts to the TV saying "Friday" | The keyword spotter has no sensitivity setting. Use push-to-talk (`wakeword.engine: none`), or switch the mic off in the HUD. |
| Cut off mid-sentence | Raise `vad.min_silence_ms` to 900–1000. |
| Wrong mic / speakers | Set `audio.input_device` / `output_device`. List devices with `cd backend; uv run python -m sounddevice`; the mic in use is shown in the Voice panel. |
| "Voice unavailable" in the HUD | Run `scripts\setup.ps1` (voice models missing) and see the backend window for the error. |
