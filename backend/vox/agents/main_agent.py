"""Multimodal Main Agent (TZ §7.3): Glimmer via Basalt, xhigh reasoning,
native tool calling, Observe→Decide→Act→Observe→Verify loop with loop
detection, bounded steps and structured results."""
from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field

from ..events import Event, EventBus, EventType, new_id
from ..llm.base import ChatMessage, image_to_data_url
from ..llm.basalt import BasaltClient
from ..tools.computer import COMPUTER_TOOLS, ComputerUse, get_desktop_state
from ..tools.shell import SHELL_TOOL, run_powershell
from ..vision.broker import VisualBroker

MAIN_SYSTEM = """Ти — головний агент Vox. Виконуєш завдання користувача на цьому комп'ютері.
Використовуй інструменти. Перед кожною дією на десктопі отримуй свіжий стан і скриншот.
Після дій перевіряй результат. Якщо бачиш зображення — аналізуй саме пікселі, а не описи.
Заборонено: дії без підтвердження для руйнівних операцій, покупок і зовнішніх повідомлень.
Не запускай тестові, демонстраційні чи непотрібні команди (Write-Output "test", Get-Date тощо).
Після кожної дії уважно читай результат інструмента: якщо вікно вже відкрито або текст уже введений — НЕ повторюй дію, а продовжуй далі.
Робочий процес для десктопу, СТРОГО:
1. computer_list_windows — подивись, що вже відкрито.
2. Якщо потрібне вікно вже є — computer_focus_window (НЕ Win+R, НЕ меню Start).
3. computer_foreground — підтвердь, що саме воно активне.
4. Тільки тепер computer_type / computer_click / computer_hotkey.
5. Перевір результат (computer_foreground або свіжий список вікон) і повертай фінальний JSON.
Приклад: завдання «напиши в Блокноті» → list_windows → Start-Process notepad (якщо немає) → focus_window "Notepad" → foreground → type "привіт Алекс" → фінальний JSON.
Як тільки маєш потрібні дані й перевірив їх — одразу повертай фінальний JSON, не запускай зайвих кроків.
Відповідай українською. Фінальний результат — структурований JSON:
{"status":"success|failed|needs_input","summary":"...","verified":true|false,"evidence":[...]}"""

DESTRUCTIVE_HINTS = ("remove-item", "del ", "rm ", "format", "shutdown", "stop-process",
                     "uninstall", "drop ", "delete", "отправить", "send")


@dataclass
class Task:
    id: str
    goal: str
    context: str = ""
    priority: str = "normal"
    requires_vision: bool = False
    frame_ids: list[str] = field(default_factory=list)
    include_cursor_crop: bool = False
    status: str = "queued"
    result: dict | None = None
    created_mono: float = field(default_factory=time.monotonic)


class MainAgent:
    def __init__(self, client: BasaltClient, broker: VisualBroker, bus: EventBus,
                 *, max_steps: int = 12, timeout_s: float = 600.0,
                 confirm_destructive: bool = True):
        self.client = client
        self.broker = broker
        self.bus = bus
        self.max_steps = max_steps
        self.timeout_s = timeout_s
        self.confirm_destructive = confirm_destructive
        self.computer = ComputerUse(enabled=True)
        self._queue: asyncio.Queue[Task] = asyncio.Queue()
        self._worker: asyncio.Task | None = None
        self._cancelled: set[str] = set()

    # -- public API ------------------------------------------------------
    async def submit(self, goal: str, **kw) -> Task:
        self.computer.stopped = False  # new explicit task re-arms automation
        task = Task(id=new_id("task"), goal=goal, **kw)
        if self._worker is None or self._worker.done():
            self._worker = asyncio.create_task(self._run_worker())
        await self._queue.put(task)
        await self.bus.publish(Event(EventType.TASK_CREATED, data={"task_id": task.id, "goal": goal}, task_id=task.id))
        return task

    def cancel(self, task_id: str) -> None:
        self._cancelled.add(task_id)

    async def stop(self) -> None:
        if self._worker:
            self._worker.cancel()
            try:
                await self._worker
            except asyncio.CancelledError:
                pass

    # -- worker ----------------------------------------------------------
    async def _run_worker(self) -> None:
        while True:
            task = await self._queue.get()
            if task.id in self._cancelled:
                task.status = "cancelled"
                await self.bus.publish(Event(EventType.TASK_CANCELLED, data={"task_id": task.id}, task_id=task.id))
                continue
            try:
                await self._execute(task)
            except asyncio.CancelledError:
                task.status = "cancelled"
                await self.bus.publish(Event(EventType.TASK_CANCELLED, data={"task_id": task.id}, task_id=task.id))
            except Exception as exc:
                task.status = "failed"
                task.result = {"status": "failed", "summary": f"Помилка виконання: {exc}", "verified": False}
                await self.bus.publish(Event(EventType.TASK_FAILED, data={"task_id": task.id, "error": str(exc)}, task_id=task.id))
            finally:
                self._queue.task_done()

    async def _execute(self, task: Task) -> None:
        task.status = "running"
        await self.bus.publish(Event(EventType.TASK_STARTED, data={"task_id": task.id, "goal": task.goal}, task_id=task.id))
        deadline = time.monotonic() + self.timeout_s
        msgs = await self._build_initial(task)
        seen_calls: dict[str, int] = {}
        final: dict | None = None

        for step in range(self.max_steps):
            if task.id in self._cancelled or time.monotonic() > deadline:
                task.status = "cancelled"
                await self.bus.publish(Event(EventType.TASK_CANCELLED, data={"task_id": task.id}, task_id=task.id))
                return
            try:
                res = await self.client.chat(
                    msgs, temperature=0.2, max_tokens=4096,
                    tools=[SHELL_TOOL] + COMPUTER_TOOLS,
                    extra=self.client.with_reasoning("xhigh"))
            except Exception as exc:
                await self.bus.publish(Event(EventType.TASK_FAILED,
                                             data={"task_id": task.id, "error": str(exc)}, task_id=task.id))
                raise
            normalized = self._normalize_tool_calls(res)
            if normalized:
                # Basalt requires tool_calls on the assistant message that
                # precedes tool results; content may be empty.
                msgs.append(ChatMessage("assistant", res.text, tool_calls=normalized))
            elif res.text.strip():
                msgs.append(ChatMessage("assistant", res.text))
            if not normalized:
                final = self._parse_final(res.text)
                break
            for tc in normalized:
                name = tc.get("function", {}).get("name", "?")
                args_raw = tc.get("function", {}).get("arguments", "{}")
                try:
                    args = json.loads(args_raw) if isinstance(args_raw, str) else args_raw
                except json.JSONDecodeError:
                    args = {}
                key = name + json.dumps(args, sort_keys=True, ensure_ascii=False)
                seen_calls[key] = seen_calls.get(key, 0) + 1
                if seen_calls[key] > 4:  # hard loop guard
                    final = {"status": "failed", "summary": "Виявлено цикл повторних викликів інструмента.", "verified": False}
                    break
                await self.bus.publish(Event(EventType.TASK_PROGRESS,
                                             data={"task_id": task.id, "step": step, "tool": name, "args": args},
                                             task_id=task.id))
                out = await self._dispatch(name, args, task)
                if seen_calls[key] > 1:
                    out = {**out, "warning": "Цей виклик уже повторювався. Перевір результат і продовжуй іншим способом, а не повторюй."}
                msgs.append(ChatMessage("tool", json.dumps(out, ensure_ascii=False)[:12000],
                                        tool_call_id=tc.get("id", ""), name=name))
            if final:
                break
        else:
            final = {"status": "failed", "summary": "Перевищено максимальну кількість кроків.", "verified": False}

        task.result = final or {"status": "failed", "summary": "Немає результату.", "verified": False}
        task.status = "completed" if task.result.get("status") == "success" else "failed"
        await self.bus.publish(Event(EventType.TASK_COMPLETED if task.status == "completed" else EventType.TASK_FAILED,
                                     data={"task_id": task.id, **task.result}, task_id=task.id))

    # -- helpers ---------------------------------------------------------
    async def _build_initial(self, task: Task) -> list[ChatMessage]:
        msgs = [ChatMessage("system", MAIN_SYSTEM)]
        content: list[dict] = [{"type": "text", "text": f"Завдання: {task.goal}\nКонтекст: {task.context}"}]
        if task.requires_vision or task.frame_ids:
            frames = []
            for fid in task.frame_ids:
                f = await self.broker.get_by_id(fid)
                if f:
                    frames.append(f)
            latest = await self.broker.get_latest()
            if latest and latest not in frames:
                frames.append(latest)
            if task.include_cursor_crop and latest and latest.cursor:
                frames.append(latest)  # cursor crop appended below as second image
            for f in frames:
                content.append({"type": "image_url", "image_url": {"url": image_to_data_url(f.resize_long_side(1280))}})
            if task.include_cursor_crop and latest:
                content.append({"type": "image_url",
                                "image_url": {"url": image_to_data_url(latest.cursor_crop(320))}})
        msgs.append(ChatMessage("user", content))
        return msgs

    @staticmethod
    def _normalize_tool_calls(res) -> list[dict]:
        """Basalt/llama stream may merge partial tool calls; chat() already
        collected them. Reassemble by index when needed."""
        merged: dict[int, dict] = {}
        for tc in res.tool_calls:
            idx = tc.get("index", 0)
            slot = merged.setdefault(idx, {"id": "", "type": "function",
                                           "function": {"name": "", "arguments": ""}})
            slot["id"] = tc.get("id") or slot["id"]
            fn = tc.get("function", {})
            slot["function"]["name"] += fn.get("name", "")
            slot["function"]["arguments"] += fn.get("arguments", "")
        return list(merged.values()) if merged else []

    @staticmethod
    def _parse_final(text: str) -> dict:
        m = text[text.rfind("{"):text.rfind("}") + 1] if "{" in text and "}" in text else ""
        try:
            obj = json.loads(m)
            if isinstance(obj, dict) and "status" in obj:
                return obj
        except Exception:
            pass
        return {"status": "success", "summary": text.strip()[:1000], "verified": False}

    async def _dispatch(self, name: str, args: dict, task: Task) -> dict:
        if name == "run_powershell":
            cmd = str(args.get("command", ""))
            if self.confirm_destructive and any(h in cmd.lower() for h in DESTRUCTIVE_HINTS):
                return {"error": "destructive_command_requires_confirmation",
                        "detail": "Підтвердь руйнівну команду у користувача перед виконанням."}
            r = await run_powershell(cmd, cwd=args.get("cwd"), timeout_s=float(args.get("timeout_s", 120)))
            return {"stdout": r.stdout, "stderr": r.stderr, "exit_code": r.exit_code,
                    "timed_out": r.timed_out, "truncated": r.truncated}
        if name == "computer_list_windows":
            return {"windows": await self.computer.list_windows()}
        if name == "computer_focus_window":
            return await self.computer.focus_window(str(args["title_substring"]))
        if name == "computer_foreground":
            return await self.computer.foreground()
        if name == "computer_click":
            return await self.computer.click(int(args["x"]), int(args["y"]),
                                             button=args.get("button", "left"),
                                             double=bool(args.get("double", False)))
        if name == "computer_type":
            return await self.computer.type_text(str(args["text"]))
        if name == "computer_hotkey":
            return await self.computer.press_hotkey(*[str(k) for k in args["keys"]])
        if name == "computer_move_mouse":
            return await self.computer.move_mouse(int(args["x"]), int(args["y"]))
        if name == "computer_scroll":
            return await self.computer.scroll(int(args["x"]), int(args["y"]), int(args["clicks"]))
        return {"error": f"unknown tool: {name}"}
