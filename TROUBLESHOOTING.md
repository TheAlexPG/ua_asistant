# VOX — Troubleshooting

## Порт 8765 зайнятий
Це інший `http.server` користувача. VOX слухає **8766**
(`config.json → server.port`).

## `/api/chat` повертає 422 "missing query body"
Моделі запиту (`ToggleIn` тощо) мають бути визначені на рівні модуля,
а не всередині `create_app()` — FastAPI інакше не розв'язує анотації
і чекає query-параметри.

## Basalt health `null`
`/health` лежить на корені (`http://127.0.0.1:8080/health`), а не
під `/v1`. Клієнт (`vox/llm/base.py`) зрізає суфікс `/v1`.

## Захоплення 5 FPS
Симптом першої версії: `get_foreground_window()` спавнив PowerShell
на кожен кадр. Виправлено чистим ctypes (`QueryFullProcessImageNameW`
+ кеш PID). Поточний результат: 20.7 FPS, вік кадру 16 мс.

## llama-server не стартує
- Перевір `runtime/llama.cpp/llama-server.exe` та
  `models/qwen3vl/*.gguf` (див. `scripts/download_models.py`).
- Лог: `data/llama-server.log`.
- Порт 8091 має бути вільним.

## Voice Agent не відповідає зором
- Увімкни «Зір» у UI; без захоплення агент чесно каже, що не бачить.
- Перевір `GET /api/status` → `voice_agent` має містити `{"status":"ok"}`.

## TTS недоступний
HolosTTS ONNX — primary (див. DECISIONS D-005). До завершення
адаптера `_speak()` тихо завершується; текст все одно видно в UI.
