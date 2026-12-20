# VOX — Progress

## Done (verified by execution)

- [x] Environment inspection: RTX 5090 (32 GB), 96 GB RAM, Python 3.12,
      Node 22, uv, Basalt `:8080` healthy, Glimmer loaded, vision+video.
- [x] Basalt vision smoke test: Glimmer answered "червоне" correctly
      from a synthetic image (1.5 s, reasoning in `reasoning_content`).
- [x] Qwen3-VL-4B Q4_K_M + mmproj downloaded; llama.cpp b13368 CUDA
      12.4 installed; independent vision smoke test passed (2.4 s).
- [x] Project skeleton: config, typed event bus, metrics, memory (SQLite).
- [x] Vision: VisualBroker (ring buffer, keyframes, change score,
      cursor crop, before/after), MSS capturer + ctypes metadata.
- [x] LLM clients: OpenAI-compatible streaming, Basalt xhigh wrapper,
      llama-server manager, priority visual scheduler.
- [x] Voice Agent: direct image answering, DELEGATE parsing, visual
      grounding (latest frame + cursor crop).
- [x] Main Agent: tool loop, loop guard, xhigh, structured results,
      PowerShell + Computer Use tools with destructive-command guard.
- [x] Audio: VAD (energy + Silero ONNX adapter), faster-whisper ASR
      adapter, speech chunker, immediate-stop player.
- [x] Conversation controller: states, backchannel/stop/cancel
      classification, interruption handling.
- [x] FastAPI server + WebSocket UI: status, chat, vision/mic toggles,
      task submit/cancel, live preview, metrics, orb visualization.
- [x] Integration test: Basalt health, vision 20.7 FPS / 16 ms age,
      chat 2.4 s, visual question answered from a real frame (8.6 s).
- [x] Unit/integration tests: 7 passed (broker, chunker, event bus,
      delegation parse, memory, Main Agent fake loop).

## Done (audio)

- [x] HolosTTS ONNX adapter (stress → IPA → CUDA), warmup 10.9 s,
      0.14 s/phrase warm, wired into server + ConversationController.
- [x] ASR spike: sherpa-onnx parakeet-uk int8 — 100% accuracy on
      Holos-synthesized clips, 0.05 s decode (CPU). Integrated as
      primary ASR; faster-whisper kept as fallback.
- [x] End-to-end spoken reply verified in-process (Qwen → Holos →
      playback), state stays ASSISTANT_SPEAKING until drained.

## Done (polish)

- [x] Delegation routing: system metrics / computer actions force the
      Main Agent deterministically (no hallucinated numbers).
- [x] Computer Use tools verified directly: focus_window (Python title
      match), Cyrillic paste typing, list_windows (33 windows), foreground.
- [x] Global hotkeys (Ctrl+Shift+V vision, Ctrl+Shift+Q emergency stop)
      via RegisterHotKey; pywebview desktop shell; /api/history.
- [x] Main Agent desktop-task reliability: one-call-per-turn +
      Observed:/Next: + prescriptive tools (per consultation).
      Notepad scenario: 4 steps, verified success.

## Not yet done

- [ ] Live mic test (needs user speaking into a real microphone).
- [ ] Background visual awareness loop wired to the scheduler.
- [ ] Desktop-use verification (Notepad scenario) against live Glimmer.
- [ ] Hotkeys / tray / overlay / pywebview shell.
- [ ] DXGI capture, OCR, UI Automation tree, benchmarks P50/P95.
- [ ] Release build / installer.
