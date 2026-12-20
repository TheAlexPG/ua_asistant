"""Real performance measurements (TZ §18). P50/P95, never fabricated:
missing measurements stay missing."""
from __future__ import annotations

import time
from collections import deque


class MetricStore:
    def __init__(self, max_samples: int = 500):
        self._samples: dict[str, deque[float]] = {}

    def record(self, name: str, value_ms: float) -> None:
        self._samples.setdefault(name, deque(maxlen=500)).append(value_ms)

    @staticmethod
    def _pct(values: list[float], p: float) -> float | None:
        if not values:
            return None
        s = sorted(values)
        return s[min(len(s) - 1, int(p / 100 * len(s)))]

    def snapshot(self) -> dict:
        out = {}
        for name, values in self._samples.items():
            out[name] = {"n": len(values),
                         "p50": round(self._pct(list(values), 50), 1) if values else None,
                         "p95": round(self._pct(list(values), 95), 1) if values else None,
                         "last": round(values[-1], 1) if values else None}
        return out


class Timer:
    def __init__(self, store: MetricStore, name: str):
        self.store, self.name, self.t0 = store, name, time.monotonic()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.store.record(self.name, (time.monotonic() - self.t0) * 1000)
        return False
