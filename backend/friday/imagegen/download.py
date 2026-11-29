"""Fetch the image-generation engine + FLUX.1-schnell files, verifying SHA-256 of every file.

    uv run python -m friday.imagegen.download

All Apache-2.0 weights (FLUX.1-schnell by Black Forest Labs; GGUF conversions by city96; text
encoders as repackaged by ComfyAnonymous; the VAE mirror is byte-identical to BFL's ae.safetensors).
The engine is stable-diffusion.cpp (MIT), Vulkan build, pinned to a fixed release.
Re-running skips files that are already complete.
"""

from __future__ import annotations

import hashlib
import io
import sys
import zipfile
from pathlib import Path

import httpx

from friday.config import HOME_ROOT

HF = "https://huggingface.co/{repo}/resolve/main/{file}"
SD_RELEASE = "master-1062-b43af40"
ENGINE = {
    "url": f"https://github.com/leejet/stable-diffusion.cpp/releases/download/{SD_RELEASE}/"
           "sd-master-b43af40-bin-win-vulkan-x64.zip",
    "sha256": "4ecc7e5f0b9b5ba9ad0ec6d6a10ed9c6693d0838b3123824fc5db7a9b06a0171",
}
MODELS = [  # (repo, file, sha256)
    ("city96/FLUX.1-schnell-gguf", "flux1-schnell-Q4_K_S.gguf",
     "4fd16477b3a5296d"),
    ("city96/t5-v1_1-xxl-encoder-gguf", "t5-v1_1-xxl-encoder-Q4_K_M.gguf",
     "6be2b0b7e2de7cf2"),
    ("comfyanonymous/flux_text_encoders", "clip_l.safetensors",
     "660c6f5b1abae9dc"),
    ("ffxvs/vae-flux", "ae.safetensors",
     "afc8e28272cd15db3919bacdb6918ce9c1ed22e96cb12c4d5ed0fba823529e38"),
]
MODEL_DIR = HOME_ROOT / "models" / "image"
ENGINE_DIR = HOME_ROOT / "services" / "sdcpp" / "bin"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def fetch(url: str, dest: Path, sha_prefix: str) -> None:
    done_marker = dest.with_suffix(dest.suffix + ".ok")
    if dest.is_file() and done_marker.is_file():
        print(f"  ok  {dest.name}", flush=True)
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    have = tmp.stat().st_size if tmp.exists() else 0
    headers = {"Range": f"bytes={have}-"} if have else {}
    print(f"  downloading {dest.name}" + (f" (resuming at {have >> 20} MB)" if have else ""),
          flush=True)
    with httpx.stream("GET", url, headers=headers, follow_redirects=True, timeout=60) as r:
        if r.status_code == 416:  # already complete
            pass
        else:
            r.raise_for_status()
            if have and r.status_code != 206:
                have = 0  # server ignored the range: start over
            total = have + int(r.headers.get("content-length", 0))
            with tmp.open("ab" if have else "wb") as f:
                n, last = have, -1
                for chunk in r.iter_bytes(1 << 20):
                    f.write(chunk)
                    n += len(chunk)
                    pct = n * 100 // total if total else 0
                    if pct != last and pct % 5 == 0:
                        print(f"    {dest.name}: {pct}%  ({n >> 20} / {total >> 20} MB)", flush=True)
                        last = pct
    print(f"  verifying {dest.name} ...", flush=True)
    digest = _sha256(tmp)
    if not digest.startswith(sha_prefix):
        tmp.unlink()
        raise RuntimeError(f"Checksum mismatch for {dest.name}: {digest[:16]} != {sha_prefix}")
    tmp.replace(dest)
    done_marker.write_text(digest)
    print(f"  ok  {dest.name}", flush=True)


def ensure_engine() -> None:
    if (ENGINE_DIR / "sd-cli.exe").is_file():
        print("  ok  stable-diffusion.cpp", flush=True)
        return
    print("  downloading stable-diffusion.cpp (Vulkan)", flush=True)
    data = httpx.get(ENGINE["url"], follow_redirects=True, timeout=120).content
    if hashlib.sha256(data).hexdigest() != ENGINE["sha256"]:
        raise RuntimeError("stable-diffusion.cpp checksum mismatch")
    ENGINE_DIR.mkdir(parents=True, exist_ok=True)
    zipfile.ZipFile(io.BytesIO(data)).extractall(ENGINE_DIR)
    print("  ok  stable-diffusion.cpp", flush=True)


def main() -> int:
    ensure_engine()
    for repo, file, sha in MODELS:
        fetch(HF.format(repo=repo, file=file), MODEL_DIR / file, sha)
    print("Image generation ready.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
