"""Fetch voice model files: `uv run python -m friday.audio.download` (setup.ps1 runs it).

* Kokoro-82M ONNX + voices from the kokoro-onnx GitHub release (Apache 2.0 weights)
* faster-whisper STT model from Hugging Face (Systran, MIT) into models/stt
Already-present files are skipped, so it is safe to re-run.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import httpx

from friday.config import get_settings

KOKORO_RELEASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"


def fetch(url: str, dest: Path) -> None:
    if dest.is_file() and dest.stat().st_size > 0:
        print(f"  ok  {dest.name}")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    print(f"  downloading {dest.name} ...", flush=True)
    with httpx.stream("GET", url, follow_redirects=True, timeout=60) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length", 0))
        done = 0
        with tmp.open("wb") as f:
            for chunk in r.iter_bytes(1 << 20):
                f.write(chunk)
                done += len(chunk)
                if total:
                    print(f"\r    {done * 100 // total:3d}%  {done >> 20} / {total >> 20} MB",
                          end="", flush=True)
    print()
    tmp.replace(dest)


def main() -> int:
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    s = get_settings()
    k = s.tts.kokoro
    for key, default in (("model", "models/tts/kokoro-v1.0.onnx"),
                         ("voices", "models/tts/voices-v1.0.bin")):
        dest = s.paths.resolve(Path(k.get(key, default)))
        fetch(KOKORO_RELEASE + dest.name, dest)

    from friday.audio.stt import WhisperSTT

    print(f"  faster-whisper {s.stt.model} ...", flush=True)
    WhisperSTT(s.stt, s.paths.resolve(s.stt.download_dir)).load()
    print("  ok  speech recognition")
    return 0


if __name__ == "__main__":
    sys.exit(main())
