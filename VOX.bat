@echo off
rem VOX desktop app: native window, closing it stops the whole stack.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo .venv not found - run scripts\setup_venv.bat first
  pause
  exit /b 1
)
.venv\Scripts\python.exe scripts\desktop.py
