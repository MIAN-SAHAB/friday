<#
.SYNOPSIS
  Install (first run) and start the private SearXNG search engine on http://127.0.0.1:8888.
  Friday falls back to the ddgs library automatically if this isn't running.
.PARAMETER Foreground
  Run in this window instead of a hidden background process.
#>
param([switch]$Foreground)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Base = Join-Path $Root 'services\searxng'
$Src = Join-Path $Base 'src'
$Py = Join-Path $Base '.venv\Scripts\python.exe'
$Run = Join-Path $Base 'run'
$env:Path = [Environment]::GetEnvironmentVariable('Path', 'User') + ';' +
            [Environment]::GetEnvironmentVariable('Path', 'Machine')

function Test-Searx {
    try { (Invoke-WebRequest 'http://127.0.0.1:8888/healthz' -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200 }
    catch { $false }
}

if (Test-Searx) { Write-Host '  ok  SearXNG already running on :8888'; return }

# ---------------------------------------------------------------- install (first run)
if (-not (Test-Path (Join-Path $Src 'searx\webapp.py'))) {
    Write-Host '  cloning SearXNG (AGPL-3.0)...'
    # Sparse checkout: skip Linux server templates whose names contain ':' (invalid on Windows).
    git clone --depth 1 --filter=blob:none --no-checkout https://github.com/searxng/searxng $Src
    git -C $Src sparse-checkout set --no-cone '/*' '!/utils/templates/'
    git -C $Src checkout
}
if (-not (Test-Path $Py)) {
    Write-Host '  creating SearXNG environment...'
    uv venv (Join-Path $Base '.venv') --python 3.11
    uv pip install --python $Py -r (Join-Path $Src 'requirements.txt')
}

# ---------------------------------------------------------------- settings (per machine)
New-Item -ItemType Directory -Force $Run | Out-Null
$settings = Join-Path $Run 'settings.yml'
if (-not (Test-Path $settings)) {
    $bytes = New-Object byte[] 32
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $secret = -join ($bytes | ForEach-Object { $_.ToString('x2') })
    (Get-Content (Join-Path $Base 'settings.template.yml') -Raw).Replace('__SECRET__', $secret) |
        Set-Content -Path $settings -Encoding utf8
    Write-Host '  generated services/searxng/run/settings.yml'
}

# ---------------------------------------------------------------- start
$env:SEARXNG_SETTINGS_PATH = $settings
# shim/ provides Windows stand-ins for Unix-only modules SearXNG imports (see shim/pwd.py).
$env:PYTHONPATH = (Join-Path $Base 'shim') + ';' + $Src
if ($Foreground) {
    Push-Location $Src
    try { & $Py -m searx.webapp } finally { Pop-Location }
    return
}
Start-Process -FilePath $Py -ArgumentList '-m', 'searx.webapp' -WorkingDirectory $Src -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $Run 'searxng.log') -RedirectStandardError (Join-Path $Run 'searxng.err.log')
for ($i = 0; $i -lt 40; $i++) {
    if (Test-Searx) { Write-Host '  ok  SearXNG is up on http://127.0.0.1:8888'; return }
    Start-Sleep -Milliseconds 500
}
Write-Warning "SearXNG did not come up in 20 s; see $Run\searxng.err.log. Friday will use ddgs instead."
