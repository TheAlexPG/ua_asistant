"""ASR engines (TZ §10).

Primary: sherpa-onnx with the community int8 ONNX export of
ihnatov-yuri/parakeet-tdt-0.6b-v3-uk — spike-verified 2026-12-20:
100% word accuracy on Holos-synthesized Ukrainian clips, 0.05 s
decode per clip on CPU. VAD-segmented offline decoding (no streaming
Parakeet on Windows exists).
Fallback: faster-whisper (stock models, no uk fine-tune).
"""
from __future__ import annotations

import numpy as np

HOTWORDS = ("Basalt, Glimmer, Qwen, OpenCode, Blender, Unity, CUDA, "
            "TensorRT, Python, GitHub, Unreal Engine, ComfyUI, Vox")


class SherpaParakeetASR:
    """Parakeet TDT 0.6B uk via sherpa-onnx OfflineRecognizer."""

    def __init__(self, model_dir: str = "models/parakeet-uk-int8",
                 provider: str = "cpu", num_threads: int = 4):
        from pathlib import Path
        self.dir = Path(model_dir)
        if not self.dir.is_absolute():
            self.dir = Path(__file__).resolve().parents[3] / self.dir
        self.provider, self.num_threads = provider, num_threads
        self._rec = None

    def _load(self):
        if self._rec is None:
            import sherpa_onnx
            d = self.dir
            self._rec = sherpa_onnx.OfflineRecognizer.from_transducer(
                encoder=str(d / "encoder.int8.onnx"),
                decoder=str(d / "decoder.int8.onnx"),
                joiner=str(d / "joiner.int8.onnx"),
                tokens=str(d / "tokens.txt"),
                model_type="nemo_transducer", decoding_method="greedy_search",
                num_threads=self.num_threads, provider=self.provider)
        return self._rec

    def transcribe(self, pcm: np.ndarray, sample_rate: int = 16000) -> dict:
        rec = self._load()
        stream = rec.create_stream()
        stream.accept_waveform(sample_rate, pcm.astype(np.float32))
        rec.decode_stream(stream)
        text = stream.result.text.strip()
        return {"text": text, "language": "uk",
                "segments": [{"start": 0.0, "end": len(pcm) / sample_rate,
                              "text": text}] if text else []}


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
