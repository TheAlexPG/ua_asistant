"""Conversation controller (TZ §12): full-duplex states, interruptions,
backchannel detection, and routing between Voice / Main agents."""
from __future__ import annotations

import re
import time
from enum import Enum

from .agents.main_agent import MainAgent
from .agents.voice_agent import VoiceAgent
from .audio.player import AudioPlayer
from .audio.tts import TTSEngine
from .audio.chunker import SpeechChunker
from .events import Event, EventBus, EventType
from .memory import Memory
from .metrics import MetricStore

ACK_WORDS = {"угу", "ага", "так", "гу", "мм", "ммм", "зрозумів", "розумію", "слухаю", "продовжуй"}
STOP_WORDS = {"стоп", "зачекай", "затримайся", "зачекай", "зупинись"}
CANCEL_HINTS = ("скасуй", "відміни", "припини", "скасування")


class State(str, Enum):
    IDLE = "IDLE"
    LISTENING = "LISTENING"
    USER_SPEAKING = "USER_SPEAKING"
    PROCESSING = "PROCESSING"
    ASSISTANT_SPEAKING = "ASSISTANT_SPEAKING"
    INTERRUPTED = "INTERRUPTED"
    MUTED = "MUTED"


def classify_short(text: str) -> str:
    """Fast deterministic interruption classification (TZ §12.1)."""
    low = re.sub(r"[.!?…,]", "", text.strip().lower())
    if low in ACK_WORDS:
        return "ack"
    if low in STOP_WORDS:
        return "stop"
    if any(h in low for h in CANCEL_HINTS):
        return "cancel"
    return "utterance"


class ConversationController:
    def __init__(self, voice: VoiceAgent, main: MainAgent, bus: EventBus,
                 memory: Memory, *, tts: TTSEngine | None = None,
                 player: AudioPlayer | None = None, metrics: MetricStore | None = None):
        self.voice, self.main, self.bus, self.memory = voice, main, bus, memory
        self.tts, self.player = tts, player
        self.metrics = metrics or MetricStore()
        self.state = State.IDLE
        self.muted = False
        self._last_spoken_text = ""

    async def _set_state(self, state: State) -> None:
        self.state = state
        await self.bus.publish(Event(EventType.STATE_CHANGED, data={"state": state.value}))

    # -- main entry: one finalized user utterance -------------------------
    async def handle_utterance(self, text: str, *, utterance_mono: float | None = None) -> dict:
        if self.muted or not text.strip():
            return {"ignored": True}
        await self._set_state(State.PROCESSING)
        t0 = time.monotonic()
        try:
            result = await self.voice.respond(text, utterance_mono=utterance_mono)
        except Exception as exc:
            await self._set_state(State.IDLE)
            return {"error": str(exc)}
        self.metrics.record("utterance_to_response_ms", (time.monotonic() - t0) * 1000)
        self.memory.add_message("user", text, frame_ids=result.frame_ids)
        if result.delegated:
            task = await self.main.submit(
                goal=result.delegated.get("goal", text),
                context=result.delegated.get("context", ""),
                priority=result.delegated.get("priority", "normal"),
                requires_vision=bool(result.delegated.get("requires_vision")),
                frame_ids=result.delegated.get("frame_ids") or result.frame_ids,
                include_cursor_crop=bool(result.delegated.get("include_cursor_crop")))
            self.memory.add_message("assistant", result.text)
            await self._speak(result.text)
            return {"speech": result.text, "delegated": True, "task_id": task.id}
        self.memory.add_message("assistant", result.text)
        await self._speak(result.text)
        return {"speech": result.text, "delegated": False}

    async def handle_task_result(self, task_id: str, result: dict) -> None:
        """Announce a background task result only at a conversational moment."""
        if self.state in (State.USER_SPEAKING, State.PROCESSING):
            return  # queue implicitly: caller retries at next idle turn
        summary = result.get("summary") or "Готово."
        self.memory.save_task(task_id, "", result.get("status", "unknown"), result)
        await self._speak(f"Готово. {summary}")
        self.memory.add_message("assistant", summary, task_id=task_id)

    # -- interruptions -----------------------------------------------------
    async def on_user_speech_during_playback(self, text: str) -> str:
        """Called when VAD fires while the assistant speaks. Returns the
        classification; playback is stopped for 'stop'/'utterance'."""
        kind = classify_short(text)
        if kind == "ack":
            return "ack"  # continue speaking (TZ scenario 5)
        if self.player:
            self.player.stop()  # <100 ms, no LLM round-trip
        await self.bus.publish(Event(EventType.ASSISTANT_SPEECH_INTERRUPTED,
                                     data={"reason": kind}))
        await self._set_state(State.INTERRUPTED)
        if kind == "cancel":
            # Cancel the most recent running task if any.
            self.main.cancel(self._last_task_id) if hasattr(self, "_last_task_id") else None
        return kind

    # -- speech -------------------------------------------------------------
    async def _speak(self, text: str) -> None:
        if not text or not self.tts or not self.player:
            await self._set_state(State.IDLE)
            return
        await self._set_state(State.ASSISTANT_SPEAKING)
        await self.bus.publish(Event(EventType.ASSISTANT_SPEECH_STARTED, data={"text": text}))
        self._last_spoken_text = text
        try:
            async for pcm, sr in self.tts.synthesize(text):
                if self.player.sr != sr:
                    self.player.sr = sr
                self.player.play(pcm)
            # Wait until the player thread actually drains the queue
            # (state must stay ASSISTANT_SPEAKING while audio plays).
            import asyncio
            for _ in range(1200):  # up to 60 s
                if self.player.idle:
                    break
                await asyncio.sleep(0.05)
        finally:
            await self.bus.publish(Event(EventType.ASSISTANT_SPEECH_COMPLETED))
            await self._set_state(State.IDLE)

    def stop_speaking(self) -> None:
        if self.player:
            self.player.stop()

    def set_muted(self, muted: bool) -> None:
        self.muted = muted
        if muted:
            self.stop_speaking()
