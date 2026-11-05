@echo off
rem ieumnote launcher (F14-b / F16): embedded python first, then backend\.venv.
if exist "%~dp0python\pythonw.exe" (
  start "" "%~dp0python\pythonw.exe" "%~dp0launcher.py"
  exit /b 0
)
if exist "%~dp0backend\.venv\Scripts\pythonw.exe" (
  start "" "%~dp0backend\.venv\Scripts\pythonw.exe" "%~dp0launcher.py"
  exit /b 0
)
echo Run install.ps1 first:  powershell -ExecutionPolicy Bypass -File "%~dp0install.ps1"
pause
exit /b 1
