"""Visual frame broker + rolling ring buffer (TZ §8.4, §8.5).

Latest-frame-wins: background consumers always get the newest relevant
frame; stale frames are evicted rather than queued. Keyframes (significant
changes / window switches) are kept for the configured history window.
"""
from __future__ import annotations

import asyncio
import time
from collections import deque
from typing import AsyncIterator

from PIL import Image

from ..events import EventBus, Event, EventType, new_id
from .frame import Frame, change_score


class VisualBroker:
    def __init__(self, bus: EventBus, history_seconds: float = 30.0,
                 keyframe_threshold: float = 0.02, max_frames: int = 240):
        self.bus = bus
        self.history_seconds = history_seconds
        self.keyframe_threshold = keyframe_threshold
        self._lock = asyncio.Lock()
        self._frames: deque[Frame] = deque(maxlen=max_frames)
        self._latest: Frame | None = None
        self._last_keyframe: Frame | None = None
        self._subscribers: list[asyncio.Queue[Frame]] = []
        self.enabled = False
        self.fps_ema = 0.0
        self.last_capture_mono = 0.0

    # -- lifecycle -------------------------------------------------------
    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        if not enabled:
            self._frames.clear()
            self._latest = None
            self._last_keyframe = None

    # -- ingestion -------------------------------------------------------
    async def push(self, image: Image.Image, *, monitor: int = 1,
                   cursor: tuple[int, int] | None = None,
                   active_app: str | None = None, window_title: str | None = None,
                   dpi: float = 1.0) -> Frame:
        now = time.monotonic()
        if self.last_capture_mono:
            inst = 1.0 / max(now - self.last_capture_mono, 1e-6)
            self.fps_ema = inst if not self.fps_ema else 0.7 * self.fps_ema + 0.3 * inst
        self.last_capture_mono = now

        score = 0.0
        is_key = False
        prev = self._latest
        if prev is not None:
            score = change_score(prev.image, image)
            if score >= self.keyframe_threshold or active_app != prev.active_app:
                is_key = True

        frame = Frame(id=new_id("frame"), image=image.convert("RGB"), mono=now,
                      monitor=monitor, cursor=cursor, active_app=active_app,
                      window_title=window_title, dpi=dpi,
                      change_score=score, is_keyframe=is_key)
        async with self._lock:
            self._frames.append(frame)
            self._latest = frame
            if is_key:
                self._last_keyframe = frame
            self._prune_locked()
            subs = list(self._subscribers)
        for q in subs:  # latest-frame-wins: replace, never block
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            q.put_nowait(frame)
        await self.bus.publish(Event(EventType.SCREEN_FRAME_AVAILABLE,
                                     data={"frame_id": frame.id}, frame_id=frame.id))
        if is_key and score >= self.keyframe_threshold:
            await self.bus.publish(Event(EventType.SCREEN_CHANGED,
                                         data={"frame_id": frame.id, "change_score": score},
                                         frame_id=frame.id))
        if prev is not None and active_app != prev.active_app:
            await self.bus.publish(Event(EventType.ACTIVE_WINDOW_CHANGED,
                                         data={"app": active_app, "title": window_title},
                                         frame_id=frame.id))
        return frame

    def _prune_locked(self) -> None:
        cutoff = time.monotonic() - self.history_seconds
        while self._frames and self._frames[0].mono < cutoff and len(self._frames) > 1:
            self._frames.popleft()

    # -- queries ---------------------------------------------------------
    async def get_latest(self) -> Frame | None:
        async with self._lock:
            return self._latest

    async def get_by_id(self, frame_id: str) -> Frame | None:
        async with self._lock:
            for f in reversed(self._frames):
                if f.id == frame_id:
                    return f
            return None

    async def get_at_time(self, mono: float) -> Frame | None:
        async with self._lock:
            best = None
            for f in self._frames:
                if f.mono <= mono:
                    best = f
                else:
                    break
            return best or (self._frames[0] if self._frames else None)

    async def get_recent_keyframes(self, n: int = 6) -> list[Frame]:
        async with self._lock:
            return [f for f in self._frames if f.is_keyframe][-n:]

    async def get_before_after(self, mono: float) -> tuple[Frame | None, Frame | None]:
        before = await self.get_at_time(mono)
        async with self._lock:
            after = next((f for f in self._frames if f.mono > mono), self._latest)
        return before, after

    async def get_cursor_crop(self, radius: int = 320, max_side: int = 1024) -> Image.Image | None:
        frame = await self.get_latest()
        if frame is None:
            return None
        img = frame.cursor_crop(radius)
        if max(img.size) > max_side:
            s = max_side / max(img.size)
            img = img.resize((round(img.size[0] * s), round(img.size[1] * s)), Image.LANCZOS)
        return img

    def pin(self, frame: Frame) -> None:
        frame.pinned = True

    def subscribe(self) -> AsyncIterator[Frame]:
        q: asyncio.Queue[Frame] = asyncio.Queue(maxsize=1)
        self._subscribers.append(q)
        return self._iterate(q)

    async def _iterate(self, q: asyncio.Queue[Frame]) -> AsyncIterator[Frame]:
        try:
            while True:
                yield await q.get()
        finally:
            if q in self._subscribers:
                self._subscribers.remove(q)

    @property
    def frame_count(self) -> int:
        return len(self._frames)

    def stats(self) -> dict:
        return {"enabled": self.enabled, "frames": self.frame_count,
                "fps_ema": round(self.fps_ema, 2),
                "latest_age_ms": round(self._latest.age_ms, 1) if self._latest else None,
                "latest_id": self._latest.id if self._latest else None,
                "active_app": self._latest.active_app if self._latest else None}
