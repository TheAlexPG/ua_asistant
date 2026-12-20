@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
set KMP_DUPLICATE_LIB_OK=TRUE
set OMP_NUM_THREADS=8
if not exist .venv\Scripts\python.exe (
  echo .venv not found - run scripts\setup_venv.bat first
  pause
  exit /b 1
)
set PYTHONPATH=%cd%\backend
.venv\Scripts\python.exe -m uvicorn vox.server:create_app --factory --host 127.0.0.1 --port 8766 --reload
pause
