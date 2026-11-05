@echo off
rem ieumnote launcher (F14-b): opens the profile window with the venv's pythonw (no console).
if not exist "%~dp0backend\.venv\Scripts\pythonw.exe" (
  echo Run install.ps1 first:  powershell -ExecutionPolicy Bypass -File "%~dp0install.ps1"
  pause
  exit /b 1
)
start "" "%~dp0backend\.venv\Scripts\pythonw.exe" "%~dp0launcher.py"
