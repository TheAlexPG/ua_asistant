"""ASR: faster-whisper (Ukrainian) with hotwords for technical vocabulary.

Parakeet-uk ONNX is the preferred engine when the subagent research
confirms a Windows path; this adapter keeps the interface stable.
"""
from __future__ import annotations

import numpy as np

HOTWORDS = ("Basalt, Glimmer, Qwen, OpenCode, Blender, Unity, CUDA, "
            "TensorRT, Python, GitHub, Unreal Engine, ComfyUI, Vox")


class FasterWhisperASR:
    def __init__(self, model: str = "small", device: str = "cuda",
                 compute_type: str = "float16", language: str = "uk"):
        self.model_name, self.device, self.compute_type, self.language = \
            model, device, compute_type, language
        self._model = None

    def _load(self):
        if self._model is None:
            from faster_whisper import WhisperModel
            self._model = WhisperModel(self.model_name, device=self.device,
                                       compute_type=self.compute_type)
        return self._model

    def transcribe(self, pcm: np.ndarray, sample_rate: int = 16000) -> dict:
        """Return {text, language, segments:[{start,end,text}]}."""
        model = self._load()
        segments, info = model.transcribe(
            pcm.astype(np.float32), language=self.language, beam_size=1,
            vad_filter=False, hotwords=HOTWORDS)
        segs = [{"start": s.start, "end": s.end, "text": s.text} for s in segments]
        return {"text": "".join(s["text"] for s in segs).strip(),
                "language": info.language, "segments": segs}
