"""Computer Use on Windows (TZ §9.2).

Semantic-first via pywinauto/UI Automation; visual coordinate actions
via pyautogui only after a FRESH screenshot. All actions are async-safe
(threaded) and guarded by an emergency-stop flag. Destructive actions
are blocked until the caller confirms (see MainAgent).
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass

from ..vision.capture import get_cursor_position, get_foreground_window


@dataclass
class DesktopState:
    cursor: tuple[int, int] | None
    app: str | None
    title: str | None


def get_desktop_state() -> DesktopState:
    app, title = get_foreground_window()
    return DesktopState(get_cursor_position(), app, title)


def _require(name: str):
    try:
        return __import__(name)
    except ImportError as exc:
        raise RuntimeError(f"{name} is required for computer use — pip install {name}") from exc


class ComputerUse:
    def __init__(self, *, enabled: bool = True):
        self.enabled = enabled
        self.stopped = False  # emergency stop (set by hotkey / UI)

    def _guard(self) -> None:
        if not self.enabled:
            raise RuntimeError("computer use is disabled")
        if self.stopped:
            raise RuntimeError("computer use stopped by emergency stop")

    # -- read-only -------------------------------------------------------
    async def list_windows(self) -> list[dict]:
        self._guard()

        def _list():
            pywinauto = _require("pywinauto")
            out = []
            for w in pywinauto.Desktop(backend="uia").windows():
                try:
                    out.append({"title": w.window_text(), "handle": w.handle,
                                "class": w.class_name()})
                except Exception:
                    continue
            return out
        return await asyncio.to_thread(_list)

    async def read_ui_tree(self, title_substring: str, depth: int = 3) -> str:
        self._guard()

        def _read():
            pywinauto = _require("pywinauto")
            win = pywinauto.Desktop(backend="uia").window(title_re=f".*{title_substring}.*")
            win.wait("exists", timeout=3)
            return win.element_info.element.tag if hasattr(win, "element_info") else str(win)
        return await asyncio.to_thread(_read)

    async def focus_window(self, title_substring: str) -> dict:
        """Focus an existing window by title substring (semantic, no coords).
        Matches case-insensitively in Python, so locale titles like
        'Untitled - Notepad' vs 'Блокнот' both work."""
        self._guard()

        def _focus():
            pywinauto = _require("pywinauto")
            needle = title_substring.lower()
            for win in pywinauto.Desktop(backend="uia").windows():
                try:
                    if needle in win.window_text().lower():
                        win.set_focus()
                        return win.window_text()
                except Exception:
                    continue
            raise RuntimeError(f"no window containing {title_substring!r}")
        title = await asyncio.to_thread(_focus)
        return {"action": "focus_window", "title": title}

    async def foreground(self) -> dict:
        self._guard()
        state = await asyncio.to_thread(get_desktop_state)
        return {"app": state.app, "title": state.title, "cursor": state.cursor}

    # -- actions ---------------------------------------------------------
    async def click(self, x: int, y: int, *, button: str = "left", double: bool = False) -> dict:
        self._guard()

        def _click():
            pyautogui = _require("pyautogui")
            pyautogui.click(x, y, button=button, clicks=2 if double else 1)
        await asyncio.to_thread(_click)
        return {"action": "click", "x": x, "y": y, "button": button, "double": double}

    async def move_mouse(self, x: int, y: int) -> dict:
        self._guard()

        def _move():
            _require("pyautogui").moveTo(x, y, duration=0.15)
        await asyncio.to_thread(_move)
        return {"action": "move_mouse", "x": x, "y": y}

    async def type_text(self, text: str, *, interval: float = 0.01) -> dict:
        """Type text. Non-ASCII (Ukrainian) goes through the clipboard +
        Ctrl+V — pyautogui.typewrite cannot produce Cyrillic."""
        self._guard()

        def _type():
            if text.isascii():
                _require("pyautogui").typewrite(text, interval=interval)
            else:
                pyperclip = _require("pyperclip")
                pyperclip.copy(text)
                _require("pyautogui").hotkey("ctrl", "v")
        await asyncio.to_thread(_type)
        return {"action": "type_text", "chars": len(text), "method": "paste" if not text.isascii() else "typewrite"}

    async def press_hotkey(self, *keys: str) -> dict:
        self._guard()

        def _press():
            _require("pyautogui").hotkey(*keys)
        await asyncio.to_thread(_press)
        return {"action": "hotkey", "keys": list(keys)}

    async def scroll(self, x: int, y: int, clicks: int) -> dict:
        self._guard()

        def _scroll():
            pg = _require("pyautogui")
            pg.moveTo(x, y)
            pg.scroll(clicks)
        await asyncio.to_thread(_scroll)
        return {"action": "scroll", "x": x, "y": y, "clicks": clicks}


COMPUTER_TOOLS = [
    {"type": "function", "function": {
        "name": "computer_list_windows", "description": "Список відкритих вікон.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "computer_focus_window",
        "description": "Якщо вікно є у результаті computer_list_windows — ВИКОРИСТОВУЙ ЦЕ ПЕРШИМ. Ніколи не використовуй Win, Win+R чи пошук Start для вікна, яке вже у списку. Аргумент — точна підрядка заголовка з результату списку.",
        "parameters": {"type": "object", "properties": {
            "title_substring": {"type": "string"}}, "required": ["title_substring"]}}},
    {"type": "function", "function": {
        "name": "computer_foreground", "description": "Яке вікно зараз активне і де курсор.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "computer_click", "description": "Клік миші за координатами свіжого скриншоту.",
        "parameters": {"type": "object", "properties": {
            "x": {"type": "integer"}, "y": {"type": "integer"},
            "button": {"type": "string", "enum": ["left", "right"]},
            "double": {"type": "boolean"}}, "required": ["x", "y"]}}},
    {"type": "function", "function": {
        "name": "computer_type", "description": "Тільки після підтвердженого фокусу. Вводити текст точно, символ у символ, без перекладу.",
        "parameters": {"type": "object", "properties": {
            "text": {"type": "string"}}, "required": ["text"]}}},
    {"type": "function", "function": {
        "name": "computer_hotkey", "description": "Гарячі клавіші, напр. ['win','r'] або ['ctrl','c'].",
        "parameters": {"type": "object", "properties": {
            "keys": {"type": "array", "items": {"type": "string"}}}, "required": ["keys"]}}},
    {"type": "function", "function": {
        "name": "computer_move_mouse", "description": "Перемістити мишу.",
        "parameters": {"type": "object", "properties": {
            "x": {"type": "integer"}, "y": {"type": "integer"}}, "required": ["x", "y"]}}},
    {"type": "function", "function": {
        "name": "computer_scroll", "description": "Прокрутка миші.",
        "parameters": {"type": "object", "properties": {
            "x": {"type": "integer"}, "y": {"type": "integer"},
            "clicks": {"type": "integer"}}, "required": ["x", "y", "clicks"]}}},
]
