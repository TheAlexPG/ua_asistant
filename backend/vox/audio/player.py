"""Audio playback with <100 ms stop (TZ §12.1).

Chunks are queued into a sounddevice stream; stop() flushes the queue
and closes the stream immediately — no waiting on the LLM or TTS.
"""
from __future__ import annotations

import asyncio
import queue
import threading

import numpy as np


class AudioPlayer:
    def __init__(self, sample_rate: int = 24000, device: int | None = None):
        self.sr = sample_rate
        self.device = device
        self._q: queue.Queue = queue.Queue()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._playing = threading.Event()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def play(self, pcm: np.ndarray) -> None:
        self.start()
        self._q.put(np.asarray(pcm, dtype=np.float32))

    def stop(self) -> None:
        """Immediate cancellation: drop queued audio, close the stream."""
        while not self._q.empty():
            try:
                self._q.get_nowait()
            except queue.Empty:
                break
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=0.3)
            self._thread = None
        self._stop.clear()

    @property
    def is_playing(self) -> bool:
        return self._playing.is_set()

    @property
    def idle(self) -> bool:
        return not self._playing.is_set() and self._q.empty()

    def _run(self) -> None:
        import sounddevice as sd
        with sd.OutputStream(samplerate=self.sr, channels=1, dtype="float32",
                             device=self.device) as stream:
            while not self._stop.is_set():
                try:
                    chunk = self._q.get(timeout=0.05)
                except queue.Empty:
                    self._playing.clear()
                    continue
                self._playing.set()
                stream.write(chunk)
            self._q.queue.clear()
            self._playing.clear()
