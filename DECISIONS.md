# VOX — Decisions log

## D-001 Desktop shell: Python backend + web UI instead of Tauri/React
Tauri/Rust was preferred in the TZ but allows an alternative with a
strong engineering reason. The backend (FastAPI + WebSocket) is the
hard part; a single-page UI over it gives a testable, working app in
this environment. A native window (pywebview) can wrap the same UI
later without backend changes. UI is served from `frontend/`.

## D-002 Voice model: Qwen3-VL-4B Q4_K_M + mmproj Q8_0, llama.cpp b13368 CUDA 12.4
Verified live: correct Ukrainian vision answer in 2.4 s, server up in
2.8 s. Files: `Qwen3VL-4B-Instruct-Q4_K_M.gguf` (2.5 GB),
`mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf` (454 MB) from the official
`Qwen/Qwen3-VL-4B-Instruct-GGUF` repo.

## D-003 Main Agent: external Basalt only
Glimmer is already loaded via Basalt Monitor (`:8080`, vision
dynamic, video true). VOX uses `/v1/chat/completions` with
`reasoning_effort: xhigh`. No duplicate download, no server control.
Verified: image question answered correctly, `reasoning_content`
returned separately from `content`.

## D-004 Capture: MSS first, DXGI later
MSS measured 20.7 FPS with 16 ms frame age after removing the
per-frame PowerShell subprocess (pure-ctypes foreground/cursor).
DXGI Desktop Duplication is the planned low-overhead upgrade.

## D-005 TTS: HolosTTS ONNX (primary), MovaTTS fallback, Piper emergency
Per ASR/TTS research (2026-12-20): `holos-tts-onnx` runs on Windows
with CUDA, RTF ~0.0005 TensorRT / ~11 ms first chunk ONNX CUDA;
needs stress+IPA frontend packages. MovaTTS is a text-in fallback
(0.11 s first audio on 4090) but NeuCodec is gated. Piper uk voices
are CPU-only, emergency only. Voice presets in Holos were recorded
without owner consent — clone a licensed voice for production use.

## D-006 ASR: sherpa-onnx parakeet-uk spike, onnx-asr/faster-whisper interim
The uk Parakeet fine-tune (WER 8.22%) ships only safetensors/CoreML.
Community sherpa-onnx ONNX exports (fp32 + int8) are unvalidated
(0 downloads). Plan: spike parity vs Transformers reference; ship
`onnx-asr` base v3 or faster-whisper meanwhile. No streaming ASR for
uk Parakeet exists on Windows — design is VAD-segment → offline decode.

## D-008 Main Agent tool use: one call per turn, keep xhigh
Glimmer repeatedly burned steps on Win+R/Start loops for desktop tasks.
Per external consultation, the fix is: one tool call per turn (enforced
in code), an `Observed:` / `Next:` preamble, prescriptive tool
descriptions, and a single canonical few-shot example. `reasoning_effort`
stays `xhigh` (TZ §7.1 forbids silent downgrades); temperature 0.1.
Result: Notepad scenario now completes in 4 steps, verified.

## D-007 Port 8766
8765 was already bound by the user's own `http.server`. VOX uses 8766.
