"""Desktop capture (MSS primary, Win32 metadata via ctypes).

MSS uses BitBlt/GDI on Windows — acceptable for the first slice; DXGI
Desktop Duplication is the planned upgrade (DECISIONS.md). Capture runs
in a dedicated asyncio task and never blocks the audio pipeline.
"""
from __future__ import annotations

import asyncio
import ctypes
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from .broker import VisualBroker

if sys.platform == "win32":
    _user32 = ctypes.windll.user32
    _POINT = ctypes.wintypes.POINT if hasattr(ctypes, "wintypes") else None


def get_cursor_position() -> tuple[int, int] | None:
    if sys.platform != "win32":
        return None
    try:
        import ctypes.wintypes as wt
        pt = wt.POINT()
        if _user32.GetCursorPos(ctypes.byref(pt)):
            return (pt.x, pt.y)
    except Exception:
        pass
    return None


_pid_name_cache: dict[int, str | None] = {}


def _process_name(pid: int) -> str | None:
    """Pure-ctypes process name (no subprocess per frame)."""
    if pid in _pid_name_cache:
        return _pid_name_cache[pid]
    name: str | None = None
    try:
        import ctypes.wintypes as wt
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        handle = ctypes.windll.kernel32.OpenProcess(
            PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if handle:
            buf = ctypes.create_unicode_buffer(512)
            size = wt.DWORD(512)
            if ctypes.windll.kernel32.QueryFullProcessImageNameW(
                    handle, 0, buf, ctypes.byref(size)):
                name = Path(buf.value).stem or None
            ctypes.windll.kernel32.CloseHandle(handle)
    except Exception:
        name = None
    _pid_name_cache[pid] = name
    return name


def get_foreground_window() -> tuple[str | None, str | None]:
    """Return (process name, window title) for the foreground window."""
    if sys.platform != "win32":
        return (None, None)
    try:
        import ctypes.wintypes as wt
        hwnd = _user32.GetForegroundWindow()
        if not hwnd:
            return (None, None)
        length = _user32.GetWindowTextLengthW(hwnd)
        title = ctypes.create_unicode_buffer(length + 1)
        _user32.GetWindowTextW(hwnd, title, length + 1)
        pid = wt.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return (_process_name(pid.value), title.value or None)
    except Exception:
        return (None, None)


@dataclass
class CaptureConfig:
    monitor: int = 1
    fps: float = 20.0


class ScreenCapturer:
    def __init__(self, broker: VisualBroker, cfg: CaptureConfig):
        self.broker = broker
        self.cfg = cfg
        self._running = False
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self.broker.set_enabled(True)
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        self.broker.set_enabled(False)

    async def _loop(self) -> None:
        import mss  # deferred: capture is optional at import time

        with mss.mss() as sct:
            interval = 1.0 / max(self.cfg.fps, 1.0)
            while self._running:
                t0 = time.monotonic()
                try:
                    mon = sct.monitors[self.cfg.monitor] if self.cfg.monitor < len(sct.monitors) else sct.monitors[1]
                    shot = sct.grab(mon)
                    img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
                    app, title = await asyncio.to_thread(get_foreground_window)
                    cursor = await asyncio.to_thread(get_cursor_position)
                    await self.broker.push(img, monitor=self.cfg.monitor, cursor=cursor,
                                           active_app=app, window_title=title)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # capture must never crash the app
                    print(f"[capture] {exc!r}")
                await asyncio.sleep(max(0.0, interval - (time.monotonic() - t0)))
