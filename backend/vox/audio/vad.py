"""Voice activity detection.

Silero VAD via onnxruntime when available; energy-based fallback with
adaptive noise floor otherwise. Both expose the same interface.
"""
from __future__ import annotations

import numpy as np


class EnergyVAD:
    def __init__(self, sample_rate: int = 16000, threshold_db: float = -38.0,
                 silence_ms: int = 700):
        self.sr = sample_rate
        self.threshold = 10 ** (threshold_db / 20)
        self.silence_frames = max(1, int(silence_ms / 1000 * (sample_rate / 512)))
        self._silent_run = 0
        self.in_speech = False
        self._floor = 0.005

    def feed(self, pcm: np.ndarray) -> str:
        """Return 'start' | 'speech' | 'end' | 'silence'."""
        rms = float(np.sqrt(np.mean(pcm.astype(np.float32) ** 2))) if pcm.size else 0.0
        if rms < self._floor:
            self._floor = max(0.001, 0.98 * self._floor + 0.02 * rms)
        active = rms > max(self.threshold, 2.2 * self._floor)
        if active:
            self._silent_run = 0
            if not self.in_speech:
                self.in_speech = True
                return "start"
            return "speech"
        if self.in_speech:
            self._silent_run += 1
            if self._silent_run >= self.silence_frames:
                self.in_speech = False
                return "end"
            return "speech"
        return "silence"


def make_vad(sample_rate: int = 16000, silence_ms: int = 700):
    """Prefer Silero ONNX if the model file is present; else energy VAD."""
    try:
        from pathlib import Path
        import onnxruntime  # noqa: F401
        model = Path(__file__).resolve().parents[3] / "models" / "silero_vad.onnx"
        if model.exists():
            from .silero import SileroVAD
            return SileroVAD(str(model), sample_rate, silence_ms)
    except Exception:
        pass
    return EnergyVAD(sample_rate, silence_ms=silence_ms)
