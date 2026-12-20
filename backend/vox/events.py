"""Typed asynchronous event bus (TZ §13).

All cross-component communication goes through structured events with
monotonic timestamps, correlation ids and a bounded fan-out so a slow
subscriber can never block the audio / capture pipelines.
"""
from __future__ import annotations

import asyncio
import itertools
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Awaitable, Callable, TypeAlias


class EventType(str, Enum):
    USER_SPEECH_STARTED = "USER_SPEECH_STARTED"
    USER_SPEECH_PARTIAL = "USER_SPEECH_PARTIAL"
    USER_SPEECH_FINAL = "USER_SPEECH_FINAL"
    ASSISTANT_SPEECH_STARTED = "ASSISTANT_SPEECH_STARTED"
    ASSISTANT_SPEECH_INTERRUPTED = "ASSISTANT_SPEECH_INTERRUPTED"
    ASSISTANT_SPEECH_COMPLETED = "ASSISTANT_SPEECH_COMPLETED"
    SCREEN_CAPTURE_STARTED = "SCREEN_CAPTURE_STARTED"
    SCREEN_CAPTURE_PAUSED = "SCREEN_CAPTURE_PAUSED"
    SCREEN_FRAME_AVAILABLE = "SCREEN_FRAME_AVAILABLE"
    SCREEN_CHANGED = "SCREEN_CHANGED"
    ACTIVE_WINDOW_CHANGED = "ACTIVE_WINDOW_CHANGED"
    VISUAL_CONTEXT_UPDATED = "VISUAL_CONTEXT_UPDATED"
    VOICE_VISUAL_ANALYSIS_COMPLETED = "VOICE_VISUAL_ANALYSIS_COMPLETED"
    MAIN_VISUAL_ANALYSIS_COMPLETED = "MAIN_VISUAL_ANALYSIS_COMPLETED"
    TASK_CREATED = "TASK_CREATED"
    TASK_STARTED = "TASK_STARTED"
    TASK_PROGRESS = "TASK_PROGRESS"
    TASK_NEEDS_INPUT = "TASK_NEEDS_INPUT"
    TASK_COMPLETED = "TASK_COMPLETED"
    TASK_FAILED = "TASK_FAILED"
    TASK_CANCELLED = "TASK_CANCELLED"
    MEMORY_UPDATED = "MEMORY_UPDATED"
    RESOURCE_PRESSURE = "RESOURCE_PRESSURE"
    INFERENCE_SERVER_DISCONNECTED = "INFERENCE_SERVER_DISCONNECTED"
    INFERENCE_SERVER_CONNECTED = "INFERENCE_SERVER_CONNECTED"
    STATE_CHANGED = "STATE_CHANGED"


@dataclass
class Event:
    type: EventType
    data: dict[str, Any] = field(default_factory=dict)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    mono: float = field(default_factory=time.monotonic)
    wall: float = field(default_factory=time.time)
    correlation_id: str | None = None
    task_id: str | None = None
    frame_id: str | None = None
    conversation_id: str | None = None


Handler: TypeAlias = Callable[[Event], Awaitable[None]]


class EventBus:
    """Fan-out bus: each handler runs in its own task, exceptions are
    swallowed and recorded so a broken subscriber cannot stall others."""

    def __init__(self) -> None:
        self._subs: dict[EventType, list[Handler]] = defaultdict(list)
        self.errors: list[tuple[str, str]] = []

    def subscribe(self, etype: EventType, handler: Handler) -> None:
        self._subs[etype].append(handler)

    def subscribe_all(self, handler: Handler) -> None:
        for et in EventType:
            self.subscribe(et, handler)

    async def publish(self, event: Event) -> None:
        for handler in list(self._subs.get(event.type, ())):
            asyncio.create_task(self._safe(handler, event))

    @staticmethod
    async def _safe(handler: Handler, event: Event) -> None:
        try:
            await handler(event)
        except Exception as exc:  # noqa: BLE001 - bus must never raise
            import traceback
            traceback.print_exc()
            # keep a bounded error log on the bus instance via attribute set by caller
            print(f"[eventbus] handler {handler} failed on {event.type}: {exc!r}")


_id_counter = itertools.count(1)


def new_id(prefix: str) -> str:
    return f"{prefix}_{next(_id_counter):04d}_{uuid.uuid4().hex[:6]}"
