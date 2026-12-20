# VOX — Task tracker

## Phase 1 — Foundation ✅
- [x] Hardware/Basalt inspection, Qwen3-VL research, repo + venv
- [x] Config, event bus, metrics

## Phase 2 — Multimodal model validation ✅
- [x] Qwen3-VL download + llama-server + image smoke test
- [x] Glimmer vision verified via Basalt

## Phase 3 — Audio
- [x] Mic capture design, VAD, ASR adapter, chunker, player
- [ ] HolosTTS ONNX adapter + warmup + TTFA measurement
- [ ] ASR spike: sherpa-onnx uk exports; fallback onnx-asr base
- [ ] Live mic end-to-end test

## Phase 4 — Voice Agent ✅ (core)
- [x] Streaming client, chunker, history, personality, delegation
- [ ] Streaming TTS playback of partial answers (currently buffered)

## Phase 5 — Continuous vision ✅ (core)
- [x] Capture, broker, ring buffer, change detection, cursor grounding
- [ ] Background observation loop (scheduler) — wired into server
- [ ] DXGI capture, OCR, UI Automation, privacy exclusions

## Phase 6 — Conversational controller ✅ (core)
- [x] States, interruption, backchannel, cancellation
- [ ] Echo cancellation / self-speech suppression tuning

## Phase 7 — Main Agent ✅ (core)
- [x] Basalt xhigh loop, tools, loop guard, safety guard
- [ ] Live Notepad computer-use scenario test

## Phase 8 — Memory ✅ (core)
- [x] SQLite storage, preferences, task results
- [ ] Rolling summaries, memory UI

## Phase 9 — Desktop application (partial)
- [x] Web UI: orb, transcript, vision preview, status, tasks, metrics
- [ ] pywebview shell, tray, hotkeys, overlay

## Phase 10 — Optimization
- [ ] P50/P95 benchmarks, VRAM budget, idle-mode tuning

## Phase 11 — Release
- [ ] Installer, docs final pass, full scenario suite (TZ §19)
