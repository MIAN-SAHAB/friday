<#
.SYNOPSIS
  Start Friday: Ollama (if needed) -> backend (FastAPI :8765) -> HUD (Vite :5173) -> browser.
  Close the two spawned windows (or press Ctrl+C in them) to stop.
#>
param([switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$env:Path = [Environment]::GetEnvironmentVariable('Path', 'User') + ';' +
            [Environment]::GetEnvironmentVariable('Path', 'Machine')

try { & "$PSScriptRoot\start-ollama.ps1" }
catch { Write-Warning "Ollama unavailable ($_). Friday will start with LLM features disabled." }

try { & "$PSScriptRoot\start-searxng.ps1" }
catch { Write-Warning "SearXNG unavailable ($_). Web search will use ddgs instead." }

Write-Host '==> Backend  http://127.0.0.1:8765' -ForegroundColor Cyan
Start-Process powershell -WorkingDirectory "$Root\backend" -ArgumentList @(
    '-NoExit', '-Command', "`$Host.UI.RawUI.WindowTitle='Friday backend'; uv run friday"
)

Write-Host '==> HUD      http://127.0.0.1:5173' -ForegroundColor Cyan
Start-Process powershell -WorkingDirectory "$Root\frontend" -ArgumentList @(
    '-NoExit', '-Command', "`$Host.UI.RawUI.WindowTitle='Friday HUD'; npm run dev"
)

if (-not $NoBrowser) {
    for ($i = 0; $i -lt 40; $i++) {
        try { Invoke-WebRequest 'http://127.0.0.1:5173' -UseBasicParsing -TimeoutSec 1 | Out-Null; break }
        catch { Start-Sleep -Milliseconds 500 }
    }
    Start-Process 'http://127.0.0.1:5173'
}
