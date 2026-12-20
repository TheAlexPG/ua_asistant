# VOX — Benchmarks (measured, not estimated)

Hardware: Ryzen 9 9950X3D, RTX 5090 32 GB, 96 GB RAM, Windows 11.
Basalt Glimmer already resident (~22 GB GPU used at measurement).

| Measurement | Value | Notes |
|---|---|---|
| Basalt `/health` + vision | OK, 1.5 s | Glimmer, xhigh, 640×480 test image, correct answer |
| llama-server startup (Qwen3-VL) | 2.8 s | CUDA 12.4 build b13368, -ngl 99 |
| Qwen3-VL vision answer | 2.4 s | Same synthetic image, correct Ukrainian answer |
| Desktop capture (MSS) | 20.7 FPS, 16 ms frame age | After pure-ctypes metadata fix (was 5.7 FPS with per-frame PowerShell) |
| Chat via UI backend (text only) | 2.4 s | Qwen3-VL, "Привіт, як справи?" |
| Visual chat via UI backend | 8.6 s | Real screen frame, 1280 px, includes encode + generation |

Targets (TZ §18): <700 ms to first audible speech (needs TTS),
<1.5 s visual first answer (currently 8.6 s — optimize: smaller
preview, prompt-cache reuse, lower max_tokens), interruption stop
<100 ms (player.stop() is synchronous queue flush; unmeasured live).
