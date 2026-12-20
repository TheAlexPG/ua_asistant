"""Priority-aware visual inference scheduler (TZ §8.11).

Foreground (user utterance) always pre-empts background visual
awareness. Background jobs use latest-frame-wins: a queued background
request is replaced by a newer frame instead of piling up.
"""
from __future__ import annotations

import asyncio
from enum import IntEnum


class Priority(IntEnum):
    BACKGROUND = 0
    TASK_RESULT = 1
    INTERRUPTION = 2
    USER_VISUAL = 3
    USER_CONVERSATION = 4


class VisualScheduler:
    def __init__(self):
        self._fg_lock = asyncio.Lock()          # foreground requests serialize
        self._fg_active = False
        self._bg_task: asyncio.Task | None = None
        self._bg_cancel = asyncio.Event()

    async def run_foreground(self, coro_fn):
        """Run a foreground job exclusively; cancels pending background work."""
        self.cancel_background()
        async with self._fg_lock:
            self._fg_active = True
            try:
                return await coro_fn()
            finally:
                self._fg_active = False

    @property
    def foreground_active(self) -> bool:
        return self._fg_active

    def submit_background(self, coro_fn) -> None:
        """Schedule background work; replaces any pending background job."""
        self.cancel_background()
        self._bg_cancel.clear()
        self._bg_task = asyncio.create_task(self._run_bg(coro_fn))

    async def _run_bg(self, coro_fn) -> None:
        await asyncio.sleep(0.05)  # let foreground slip in if it arrives now
        if self._bg_cancel.is_set():
            return
        try:
            await coro_fn()
        except asyncio.CancelledError:
            pass
        except Exception as exc:  # background analysis must never crash the app
            print(f"[scheduler] background visual job failed: {exc!r}")

    def cancel_background(self) -> None:
        self._bg_cancel.set()
        if self._bg_task and not self._bg_task.done():
            self._bg_task.cancel()
        self._bg_task = None

    @property
    def background_busy(self) -> bool:
        return bool(self._bg_task and not self._bg_task.done())
