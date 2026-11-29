@echo off
rem Opens the Friday desktop app (starts Ollama, search and the backend if needed).
set "APP=%~dp0..\desktop"
if not exist "%APP%\node_modules\electron\dist\electron.exe" (
  echo Desktop app not installed. Run: powershell -ExecutionPolicy Bypass -File "%~dp0setup.ps1"
  pause
  exit /b 1
)
start "" "%APP%\node_modules\electron\dist\electron.exe" "%APP%"
