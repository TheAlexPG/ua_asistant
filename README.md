# VOX — локальний український мультимодальний асистент

Два незалежних vision-language агента на одному комп'ютері, без хмар:

- **Voice Agent** — Qwen3-VL-4B (llama.cpp, порт 8091): розмова та
  швидке розуміння екрана, працює навіть коли Glimmer зайнятий.
- **Main Agent** — Muse Glimmer 1.5 30B через існуючий Basalt
  (порт 8080): глибоке міркування, PowerShell та Computer Use.
- **Vision** — безперервне захоплення екрана (MSS, ~20 FPS), кільцевий
  буфер кадрів, keyframes, вирізи біля курсора — обидва агенти бачать
  оригінальні пікселі, а не описи.

## Швидкий старт

```powershell
scripts\setup_venv.bat   # venv + залежності
start.bat                # сервер + UI на http://127.0.0.1:8766
```

Моделі Qwen3-VL та llama.cpp уже скачані в `models/` і `runtime/`
(виключені з Git). Basalt має бути запущений окремо (Basalt Monitor).

## Структура

- `backend/vox/` — Python-бекенд: `agents/`, `vision/`, `llm/`,
  `audio/`, `tools/`, `server.py` (FastAPI + WebSocket).
- `frontend/` — UI (орб, транскрипт, превʼю екрана, статус, задачі).
- `scripts/` — встановлення, скачування моделей.
- `tests/` — pytest (7 тестів, усі проходять).

## Документація

`ARCHITECTURE.md`, `DECISIONS.md`, `PROGRESS.md`, `TASKS.md`,
`BENCHMARKS.md`, `TROUBLESHOOTING.md`.
