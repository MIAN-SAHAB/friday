<#
.SYNOPSIS
  Builds the Windows installer: desktop\release\Friday-Setup-<version>.exe

  The installer contains the desktop app, Friday's code, the HUD and uv (to set up Python).
  On first start the app installs Python packages, Ollama (asks first) and the AI models into
  %LOCALAPPDATA%\Friday, so the installer itself stays small (~120 MB).
#>
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$UvVersion = '0.13.8'
$UvSha256 = '529e78a9cec6cd7e3e014f7ecd8bda0c113969d4ed0f2efeedb85c30943325b8'

Write-Host '==> HUD build' -ForegroundColor Cyan
Push-Location "$Root\frontend"; npm run build; if ($LASTEXITCODE) { throw 'HUD build failed' }; Pop-Location

Write-Host "==> uv $UvVersion (bundled, sets up Python on first run)" -ForegroundColor Cyan
$build = "$Root\desktop\build"
New-Item -ItemType Directory -Force $build | Out-Null
if (-not (Test-Path "$build\uv.exe")) {
    $zip = Join-Path $env:TEMP "uv-$UvVersion.zip"
    Invoke-WebRequest "https://github.com/astral-sh/uv/releases/download/$UvVersion/uv-x86_64-pc-windows-msvc.zip" -OutFile $zip
    if ((Get-FileHash $zip -Algorithm SHA256).Hash.ToLower() -ne $UvSha256) { throw 'uv download checksum mismatch' }
    Expand-Archive $zip -DestinationPath "$build\uv-$UvVersion" -Force
    Copy-Item "$build\uv-$UvVersion\uv.exe" "$build\uv.exe"
}

Write-Host '==> Lock file check' -ForegroundColor Cyan
Push-Location "$Root\backend"; uv lock --check; if ($LASTEXITCODE) { uv lock }; Pop-Location

Write-Host '==> Installer (electron-builder)' -ForegroundColor Cyan
Push-Location "$Root\desktop"
node node_modules\electron\install.js
npx electron-builder --win nsis
if ($LASTEXITCODE) { throw 'electron-builder failed' }
Pop-Location
Get-ChildItem "$Root\desktop\release\*.exe" | ForEach-Object { Write-Host "Built $($_.FullName) ($([math]::Round($_.Length / 1MB)) MB)" -ForegroundColor Green }
