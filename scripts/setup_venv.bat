@echo off
setlocal
cd /d "%~dp0\.."
if not exist .venv (
  uv venv .venv --python 3.12 || python -m venv .venv
)
call .venv\Scripts\activate.bat
uv pip install -r requirements.txt || pip install -r requirements.txt
echo.
echo VOX environment ready. Start with start.bat
pause
