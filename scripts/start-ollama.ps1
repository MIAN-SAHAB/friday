<#
.SYNOPSIS
  Ensure an Ollama server is running with Friday's VRAM-saving settings.

  Ollama reads its tuning from environment variables at server start, so if the
  tray app is already running WITHOUT them, we warn instead of silently using f16 KV cache.
#>
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot

# Load OLLAMA_* values from .env (falls back to .env.example).
$envFile = if (Test-Path "$Root\.env") { "$Root\.env" } else { "$Root\.env.example" }
Get-Content $envFile | Where-Object { $_ -match '^\s*(OLLAMA_[A-Z_]+)\s*=\s*(.+?)\s*$' } | ForEach-Object {
    if ($_ -match '^\s*(OLLAMA_[A-Z_]+)\s*=\s*(.+?)\s*$') {
        Set-Item -Path "env:$($Matches[1])" -Value $Matches[2]
    }
}

function Test-Ollama {
    try { Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/version' -TimeoutSec 2 | Out-Null; $true }
    catch { $false }
}

if (Test-Ollama) {
    Write-Host '  ok  Ollama already running.'
    Write-Host '      If it was started by the tray app, it may not use q8_0 KV cache / flash attention.' -ForegroundColor DarkYellow
    Write-Host '      To apply them: quit Ollama from the tray, then re-run this script.' -ForegroundColor DarkYellow
    return
}

$ollama = (Get-Command ollama -ErrorAction SilentlyContinue).Source
if (-not $ollama) { throw 'ollama not found. Run scripts\setup.ps1 first.' }

Write-Host "  starting ollama serve (KV=$env:OLLAMA_KV_CACHE_TYPE, FA=$env:OLLAMA_FLASH_ATTENTION)"
Start-Process -FilePath $ollama -ArgumentList 'serve' -WindowStyle Hidden
for ($i = 0; $i -lt 30; $i++) {
    if (Test-Ollama) { Write-Host '  ok  Ollama is up.'; return }
    Start-Sleep -Milliseconds 500
}
throw 'Ollama did not start within 15 s.'
