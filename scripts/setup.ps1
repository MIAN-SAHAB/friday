<#
.SYNOPSIS
  One-time / repeatable setup for Friday. Safe to re-run.
.PARAMETER Extras
  Python dependency groups: brain, tools, voice (default), plus optional
  clone (Pocket TTS voice cloning, adds CPU-only PyTorch), wakeword (openWakeWord) and
  image (downloads stable-diffusion.cpp + FLUX.1-schnell, ~10 GB; no extra Python packages).
.PARAMETER SkipModels
  Do not download models (Ollama, Kokoro, Whisper, FLUX).
#>
param(
    [string[]]$Extras = @('brain', 'tools', 'voice'),
    [switch]$SkipModels
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot

function Refresh-Path {
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'User') + ';' +
                [Environment]::GetEnvironmentVariable('Path', 'Machine')
}
function Test-Cmd($name) { [bool](Get-Command $name -ErrorAction SilentlyContinue) }
function Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }

# ---------------------------------------------------------------- prerequisites
Step 'Checking prerequisites (all open source, installed via winget if missing)'
$prereqs = @(
    @{ Cmd = 'uv';     Id = 'astral-sh.uv' },
    @{ Cmd = 'ollama'; Id = 'Ollama.Ollama' },
    @{ Cmd = 'node';   Id = 'OpenJS.NodeJS.LTS' }
)
foreach ($p in $prereqs) {
    Refresh-Path
    if (Test-Cmd $p.Cmd) { Write-Host "  ok  $($p.Cmd)"; continue }
    Write-Host "  installing $($p.Id)..."
    winget install --id $p.Id --exact --silent --accept-package-agreements --accept-source-agreements
}
# eSpeak NG (Kokoro's phonemizer) ships inside the espeakng-loader wheel: no separate install.
Refresh-Path

# ---------------------------------------------------------------- config
if (-not (Test-Path "$Root\.env")) {
    Copy-Item "$Root\.env.example" "$Root\.env"
    Write-Host '  created .env from .env.example'
}

# ---------------------------------------------------------------- backend
Step 'Python 3.11 + backend dependencies (uv)'
Push-Location "$Root\backend"
uv python install 3.11
$syncArgs = @('sync')
foreach ($e in $Extras) { if ($e -ne 'image') { $syncArgs += @('--extra', $e) } }  # image = downloads only
uv @syncArgs
Pop-Location

# ---------------------------------------------------------------- frontend
Step 'HUD: dependencies + build (served by the backend at http://127.0.0.1:8765)'
Push-Location "$Root\frontend"
npm install --no-fund --no-audit
npm run build
Pop-Location

Step 'Desktop app (Electron)'
Push-Location "$Root\desktop"
npm install --no-fund --no-audit
node node_modules\electron\install.js   # fetch the Electron binary if npm skipped it
Pop-Location

# ---------------------------------------------------------------- private search engine
Step 'SearXNG (private web search, optional; ddgs is used if this fails)'
try { & "$PSScriptRoot\start-searxng.ps1" }
catch { Write-Warning "SearXNG setup failed: $_" }

# ---------------------------------------------------------------- models
if (-not $SkipModels) {
    Step 'Ollama models'
    & "$PSScriptRoot\start-ollama.ps1"
    foreach ($m in 'qwen3:4b-q4_K_M', 'phi4-mini', 'nomic-embed-text') {
        Write-Host "  pulling $m"
        ollama pull $m
    }
    if ($Extras -contains 'voice') {
        Step 'Voice models (Kokoro TTS, faster-whisper STT; CPU only)'
        Push-Location "$Root\backend"
        uv run python -m friday.audio.download
        Pop-Location
    }
    if ($Extras -contains 'image') {
        Step 'Image generation (stable-diffusion.cpp + FLUX.1-schnell, ~10 GB, checksum-verified)'
        Push-Location "$Root\backend"
        uv run python -m friday.imagegen.download
        Pop-Location
    }
}

Write-Host "`nSetup complete. Open the desktop app with scripts\friday-desktop.bat" -ForegroundColor Green
Write-Host "(scripts\install-shortcut.ps1 adds Desktop / Start Menu shortcuts)"
