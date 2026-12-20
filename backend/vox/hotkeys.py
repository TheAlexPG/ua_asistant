"""Global hotkeys via Win32 RegisterHotKey (no admin needed for
Ctrl+Shift combos). Runs on a dedicated thread; callbacks are dispatched
to the asyncio loop so they never block the message pump."""
from __future__ import annotations

import asyncio
import ctypes
import threading

MOD_CONTROL, MOD_SHIFT, MOD_ALT, MOD_WIN = 0x0002, 0x0004, 0x0001, 0x0008
WM_HOTKEY = 0x0312


def _vk(key: str) -> int:
    k = key.upper()
    if len(k) == 1 and k.isalnum():
        return ord(k)
    mapping = {"F1": 0x70, "F2": 0x71, "F3": 0x72, "F4": 0x73, "F5": 0x74,
               "F6": 0x75, "F7": 0x76, "F8": 0x77, "F9": 0x78, "F10": 0x79,
               "F11": 0x7A, "F12": 0x7B, "SPACE": 0x20}
    return mapping[k]


class HotkeyManager:
    def __init__(self, loop: asyncio.AbstractEventLoop):
        self.loop = loop
        self._thread: threading.Thread | None = None
        self._handlers: dict[int, object] = {}
        self._next_id = 1
        self._stop = threading.Event()

    def register(self, combo: str, handler) -> None:
        """combo like 'Ctrl+Shift+V'."""
        parts = [p.strip() for p in combo.split("+")]
        key, mods = parts[-1], 0
        for p in parts[:-1]:
            mods |= {"ctrl": MOD_CONTROL, "shift": MOD_SHIFT,
                     "alt": MOD_ALT, "win": MOD_WIN}[p.lower()]
        hid = self._next_id
        self._next_id += 1
        self._handlers[hid] = (mods, _vk(key), handler)
        if not self._thread or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._pump, daemon=True)
            self._thread.start()
        self._register_one(hid)

    def _register_one(self, hid: int) -> None:
        mods, vk, _ = self._handlers[hid]
        ok = ctypes.windll.user32.RegisterHotKey(None, hid, mods, vk)
        if not ok:
            print(f"[hotkeys] failed to register id={hid} mods={mods} vk={vk}")

    def _pump(self) -> None:
        import ctypes.wintypes as wt
        msg = wt.MSG()
        while not self._stop.is_set():
            # PeekMessage with timeout so we can notice stop requests.
            if ctypes.windll.user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                if msg.message == WM_HOTKEY:
                    handler = self._handlers.get(msg.wParam, (None, None, None))[2]
                    if handler:
                        self.loop.call_soon_threadsafe(
                            asyncio.ensure_future, handler())
                ctypes.windll.user32.TranslateMessage(ctypes.byref(msg))
                ctypes.windll.user32.DispatchMessageW(ctypes.byref(msg))
            else:
                self._stop.wait(0.05)

    def shutdown(self) -> None:
        self._stop.set()
        for hid in self._handlers:
            ctypes.windll.user32.UnregisterHotKey(None, hid)
