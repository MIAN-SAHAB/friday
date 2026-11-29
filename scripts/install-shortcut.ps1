<#
.SYNOPSIS
  Adds "Friday" shortcuts to your Desktop and Start Menu (opens the desktop app).
  Remove them any time by deleting the shortcuts.
#>
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Exe = Join-Path $Root 'desktop\node_modules\electron\dist\electron.exe'
if (-not (Test-Path $Exe)) { throw "Desktop app not installed; run scripts\setup.ps1 first." }
$shell = New-Object -ComObject WScript.Shell
$targets = @(
    [Environment]::GetFolderPath('Desktop'),
    (Join-Path ([Environment]::GetFolderPath('StartMenu')) 'Programs')
)
foreach ($dir in $targets) {
    $lnk = $shell.CreateShortcut((Join-Path $dir 'Friday.lnk'))
    $lnk.TargetPath = $Exe
    $lnk.Arguments = '"' + (Join-Path $Root 'desktop') + '"'
    $lnk.WorkingDirectory = Join-Path $Root 'desktop'
    $lnk.IconLocation = (Join-Path $Root 'desktop\assets\icon.ico') + ',0'
    $lnk.Description = 'Friday, your local assistant'
    $lnk.Save()
    Write-Host "  created $($lnk.FullName)"
}
