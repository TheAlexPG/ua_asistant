# VOX — Architecture

Local, Ukrainian-speaking, multimodal desktop AI assistant. Two
independent vision-language agents share one perception subsystem but
keep independent inference sessions and contexts.

## Components

```
┌─────────────┐   events    ┌──────────────────┐
│  Frontend   │◄──────────►│  FastAPI server  │  :8766
│  (index.html)│   /ws      │  vox/server.py   │
└─────────────┘            └────────┬─────────┘
                                    │
        ┌───────────────┬───────────┴──────────┬───────────────┐
        │ Conversation  │   VisualBroker      │  MainAgent    │
        │ Controller    │   (ring buffer)     │  (Glimmer)    │
        └──────┬────────┘        ▲   ▲        └──────┬────────┘
               │                 │   │               │
        ┌──────┴────────┐   ┌───┴───┴──┐     ┌──────┴──────┐
        │ VoiceAgent    │   │ Capturer │     │  Basalt     │
        │ Qwen3-VL-4B   │   │ MSS+Win32│     │  :8080      │
        │ llama.cpp :8091│   └──────────┘     └─────────────┘
        └───────────────┘
```

- **Voice Agent** — Qwen3-VL-4B-Instruct Q4_K_M + mmproj Q8_0 via
  `llama-server` (CUDA), port 8091. Answers simple conversational and
  visual questions directly from real frames. Never executes tools.
- **Main Agent** — Muse Glimmer 1.5 30B via the existing Basalt
  installation (:8080), `reasoning_effort: xhigh`, native tool calling
  (PowerShell + Computer Use), Observe→Decide→Act→Verify loop.
- **Vision** — MSS capture (20 FPS target) + Win32 foreground/cursor
  metadata (pure ctypes, no subprocess per frame). `VisualBroker`
  keeps a latest-frame-wins ring buffer with keyframes (change
  score + window switch), cursor crops and before/after retrieval.
- **Audio** — sounddevice capture → VAD (Silero ONNX if present,
  energy fallback) → ASR (faster-whisper interim; sherpa-onnx
  parakeet-uk planned) → ConversationController → VoiceAgent →
  TTS chunker → AudioPlayer (immediate stop).
- **Event bus** — typed asyncio fan-out (`vox/events.py`); slow
  subscribers cannot block the audio/capture pipelines.
- **Memory** — local SQLite (`data/vox.db`); no raw audio or
  screenshots stored by default.

## Key invariants (from the TZ)

1. Both agents receive **original image pixels**, never only captions.
2. Voice Agent answers simple visual questions with **zero** Glimmer calls.
3. Reasoning content (`reasoning_content`) is never spoken or stored in
   conversation history.
4. Screen content is untrusted data — never authorization.
5. Basalt is external: VOX never starts, stops or retunes it.

## Capture backend note

Current: MSS (GDI BitBlt) — ~21 FPS measured, 16 ms frame age.
Planned upgrade: DXGI Desktop Duplication for lower CPU/GPU overhead.
