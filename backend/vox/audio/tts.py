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
    """Primary Ukrainian TTS. Imported lazily; enabled once the engine
    repo is vendored into models/holos and verified (see DECISIONS.md)."""

    name = "holos"

    def __init__(self, model_dir: str | Path = "models/holos"):
        self.model_dir = Path(model_dir)

    async def warmup(self) -> None:
        if not self.model_dir.exists():
            raise RuntimeError(
                "HolosTTS models not installed — see docs/TTS_SETUP.md "
                "(adapter pending research; use Piper fallback meanwhile)")

    async def synthesize(self, text: str):
        raise RuntimeError("HolosTTS adapter not yet enabled — see docs/TTS_SETUP.md")
