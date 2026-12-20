"""Silero VAD (ONNX Runtime) adapter — same interface as EnergyVAD."""
from __future__ import annotations

import numpy as np


class SileroVAD:
    def __init__(self, model_path: str, sample_rate: int = 16000,
                 silence_ms: int = 700, threshold: float = 0.5):
        import onnxruntime as ort
        self.session = ort.InferenceSession(model_path, providers=["CPUExecutionProvider"])
        self.sr = sample_rate
        self.threshold = threshold
        self.silence_frames = max(1, int(silence_ms / 1000 * (sample_rate / 512)))
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._ctx = np.zeros((1, 64), dtype=np.float32)
        self._silent_run = 0
        self.in_speech = False

    def feed(self, pcm: np.ndarray) -> str:
        x = np.ascontiguousarray(pcm.astype(np.float32).reshape(1, -1))
        out, self._state, self._ctx = self.session.run(
            None, {"input": x, "state": self._state, "context": self._ctx})[:3]
        prob = float(out[0][0])
        if prob >= self.threshold:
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
