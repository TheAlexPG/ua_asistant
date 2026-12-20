"""PowerShell execution tool (TZ §9.1). Uses PowerShell 7 (pwsh) when
available, else Windows PowerShell 5.1. Dedicated subprocess per call,
bounded output, timeouts, no shell=True on user input paths."""
from __future__ import annotations

import asyncio
import shutil
from dataclasses import dataclass


def powershell_exe() -> str:
    return shutil.which("pwsh") or shutil.which("powershell") or "powershell"


@dataclass
class ShellResult:
    stdout: str
    stderr: str
    exit_code: int
    truncated: bool = False
    timed_out: bool = False


async def run_powershell(command: str, *, cwd: str | None = None,
                         timeout_s: float = 120.0, max_output: int = 20000) -> ShellResult:
    proc = await asyncio.create_subprocess_exec(
        powershell_exe(), "-NoProfile", "-NonInteractive", "-Command", command,
        cwd=cwd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
    except asyncio.TimeoutError:
        proc.kill()
        out, err = await proc.communicate()
        o, t1 = _trim(out, max_output)
        e, t2 = _trim(err, max_output)
        return ShellResult(o, e, proc.returncode or -1, truncated=t1 or t2, timed_out=True)
    o, t1 = _trim(out, max_output)
    e, t2 = _trim(err, max_output)
    return ShellResult(o, e, proc.returncode or 0, truncated=t1 or t2)


def _trim(data: bytes, limit: int) -> tuple[str, bool]:
    text = data.decode("utf-8", errors="replace")
    return (text[:limit], True) if len(text) > limit else (text, False)


# OpenAI function-calling schema for the shell tool.
SHELL_TOOL = {
    "type": "function",
    "function": {
        "name": "run_powershell",
        "description": "Виконати PowerShell-команду. Для запуску програми — ТІЛЬКИ якщо computer_list_windows показує, що її немає. Наступний виклик має бути computer_list_windows (перевірка). Повертає stdout, stderr і код виходу.",
        "parameters": {
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "PowerShell-команда"},
                "cwd": {"type": "string", "description": "Початкова директорія (необов'язково)"},
                "timeout_s": {"type": "number", "description": "Таймаут у секундах, за замовчуванням 120"},
            },
            "required": ["command"],
        },
    },
}
