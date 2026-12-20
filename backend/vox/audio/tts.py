"""TTS engines (TZ §11). Interface is engine-agnostic; synthesis runs
off the audio-capture thread and chunks are pushed to AudioPlayer as
soon as each phrase is ready.

Engines:
- HolosTTS (primary, Ukrainian) — adapter pending research results.
- Piper (fallback) — `pip install piper-tts` + a uk voice .onnx.
"""
from __future__ import annotations

from pathlib import Path
from typing import AsyncIterator

import numpy as np


class TTSEngine:
    name = "base"

    def synthesize(self, text: str) -> AsyncIterator[tuple[np.ndarray, int]]:
        """Yield (pcm float32 mono, sample_rate) chunks for one phrase."""
        raise NotImplementedError

    async def warmup(self) -> None:
        pass


class PiperTTS(TTSEngine):
    name = "piper"

    def __init__(self, voice_path: str | Path, length_scale: float = 1.0):
        self.voice_path = str(voice_path)
        self.length_scale = length_scale
        self._voice = None

    def _load(self):
        if self._voice is None:
            from piper import PiperVoice
            self._voice = PiperVoice.load(self.voice_path)
        return self._voice

    async def synthesize(self, text: str):
        voice = self._load()
        import asyncio
        chunks: list[tuple[np.ndarray, int]] = []

        def _gen():
            for audio in voice.synthesize(text, length_scale=self.length_scale):
                chunks.append((np.asarray(audio.audio_float_array, dtype=np.float32),
                               audio.sample_rate))

        await asyncio.to_thread(_gen)
        for c in chunks:
            yield c


class HolosTTSEngine(TTSEngine):
    """Primary Ukrainian TTS: holos-tts-onnx (CUDA) with the
    ukrainian-word-stress → ipa-uk frontend. Model auto-downloads from
    HF on first use, then works offline. Sample rate 24000 Hz."""

    name = "holos"

    def __init__(self, model: str = "patriotyk/HolosTTS/onnx",
                 voice: str | None = None, speed: float = 1.0):
        self.model, self.voice, self.speed = model, voice, speed
        self._tts = None
        self._stress = None
        self.sample_rate = 24000

    def _load(self):
        if self._tts is None:
            import os
            # torch + onnxruntime ship separate OpenMP runtimes; without
            # this the process intermittently dies with OMP Error #135.
            os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
            os.environ.setdefault("OMP_NUM_THREADS", "8")
            import onnxruntime as ort
            from holos_onnx import HolosTTS
            from ukrainian_word_stress import Stressifier
            # Stanza checkpoints predate PyTorch 2.6's weights_only=True
            # default. They are trusted downloads from the Stanza CDN.
            import torch
            _orig_load = torch.load
            torch.load = lambda *a, **k: _orig_load(*a, **{**k, "weights_only": False})
            providers = [p for p in ("CUDAExecutionProvider", "CPUExecutionProvider")
                         if p in ort.get_available_providers()]
            self._tts = HolosTTS(self.model, providers=providers, streaming=True)
            self._stress = Stressifier()
        return self._tts, self._stress

    async def warmup(self) -> None:
        import asyncio
        await asyncio.to_thread(self._load)
        # First stressify() call builds the Stanza pipeline (~7 s);
        # amortize it at startup instead of on the first spoken reply.
        await asyncio.to_thread(self._phonemes, "Привіт")

    def _phonemes(self, text: str) -> str:
        from ipa_uk import ipa
        _, stress = self._load()
        return ipa(stress(text))

    async def synthesize(self, text: str):
        """Stream 1-second chunks as they are generated, so playback can
        start long before the whole phrase is synthesized."""
        import asyncio
        tts, _ = self._load()
        phonemes = self._phonemes(text)  # ~100 ms; keep OpenMP in main thread
        queue: asyncio.Queue = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def _produce():
            try:
                for chunk in tts.stream(phonemes, voice=self.voice, speed=self.speed):
                    loop.call_soon_threadsafe(
                        queue.put_nowait,
                        (np.asarray(chunk, dtype=np.float32).reshape(-1), self.sample_rate))
            except Exception as exc:  # propagate instead of deadlocking
                loop.call_soon_threadsafe(queue.put_nowait, exc)
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, None)

        task = asyncio.ensure_future(asyncio.to_thread(_produce))
        while True:
            item = await queue.get()
            if item is None:
                break
            if isinstance(item, Exception):
                raise item
            yield item
        await task
