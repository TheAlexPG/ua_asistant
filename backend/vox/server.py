"""VOX backend server: FastAPI + WebSocket event fan-out + mic loop.

UI is served from frontend/ (single page). The backend owns all
inference clients; the UI never talks to models directly.
"""
from __future__ import annotations

import asyncio
import io
import json
import time
from pathlib import Path

import numpy as np
import uvicorn
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .agents.main_agent import MainAgent
from .agents.voice_agent import VoiceAgent
from .audio.asr import FasterWhisperASR
from .audio.player import AudioPlayer
from .audio.tts import HolosTTSEngine
from .audio.vad import make_vad
from .config import ROOT, load_config, resolve
from .conversation import ConversationController
from .events import Event, EventBus, EventType
from .llm.basalt import BasaltClient
from .llm.scheduler import VisualScheduler
from .llm.voice import LlamaServerManager, VoiceClient
from .memory import Memory
from .metrics import MetricStore
from .vision.broker import VisualBroker
from .vision.capture import CaptureConfig, ScreenCapturer

FRONTEND = ROOT / "frontend"


class App:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.bus = EventBus()
        self.metrics = MetricStore()
        self.broker = VisualBroker(self.bus,
                                   history_seconds=cfg["vision"]["history_seconds"])
        self.scheduler = VisualScheduler()
        self.basalt = BasaltClient(cfg["main_agent"]["base_url"],
                                   cfg["main_agent"]["model"],
                                   cfg["main_agent"].get("api_key"))
        self.voice_client = VoiceClient(cfg["voice_agent"]["base_url"],
                                        cfg["voice_agent"]["model"])
        self.llama_mgr = LlamaServerManager(cfg["voice_agent"])
        self.voice = VoiceAgent(self.voice_client, self.broker, self.scheduler,
                                user_name=cfg["user"]["name"])
        self.main = MainAgent(self.basalt, self.broker, self.bus,
                              max_steps=cfg["main_agent"].get("max_steps", 12),
                              timeout_s=cfg["main_agent"].get("timeout_s", 600))
        self.memory = Memory(resolve("data/vox.db"))
        self.tts = HolosTTSEngine(speed=cfg["audio"]["tts"].get("speed", 1.0))
        self.player = AudioPlayer()
        self.controller = ConversationController(
            self.voice, self.main, self.bus, self.memory,
            tts=self.tts, player=self.player, metrics=self.metrics)
        self.capturer = ScreenCapturer(self.broker, CaptureConfig(
            monitor=cfg["vision"]["monitor"], fps=cfg["vision"]["capture_fps"]))
        self._ws_clients: set[WebSocket] = set()
        self._mic_task: asyncio.Task | None = None
        self._mic_enabled = False
        self._last_task_id: str | None = None
        self._bus_task: asyncio.Task | None = None  # created in start()
        # Background visual awareness: on significant screen change, let the
        # Voice Agent observe the new frame (latest-frame-wins, never
        # pre-empting a foreground conversation).
        self.bus.subscribe(EventType.SCREEN_CHANGED, self._on_screen_changed)
        self.hotkeys = None  # created in start() (needs the running loop)

    async def _on_screen_changed(self, ev: Event) -> None:
        self.voice.background_observe()

    # -- event fan-out -----------------------------------------------------
    async def _bus_forward(self) -> None:
        async def handler(ev: Event) -> None:
            payload = {"type": ev.type.value, "data": ev.data, "mono": ev.mono,
                       "frame_id": ev.frame_id, "task_id": ev.task_id}
            for ws in list(self._ws_clients):
                try:
                    await ws.send_json(payload)
                except Exception:
                    self._ws_clients.discard(ws)
        for et in EventType:
            self.bus.subscribe(et, handler)

    # -- lifecycle -----------------------------------------------------------
    async def start(self) -> None:
        self._bus_task = asyncio.create_task(self._bus_forward())
        vc = self.cfg["voice_agent"]
        if vc.get("auto_start", True):
            try:
                await self.llama_mgr.start()
                print("[vox] voice agent (Qwen3-VL) ready on :8091")
            except Exception as exc:
                print(f"[vox] voice agent unavailable: {exc!r} — Basalt-only mode")
        if self.cfg["vision"].get("enabled"):
            await self.capturer.start()
        # Warm the TTS frontend in the background; first reply stays fast.
        asyncio.create_task(self._warm_tts())
        self._register_hotkeys()

    def _register_hotkeys(self) -> None:
        try:
            from .hotkeys import HotkeyManager
            hk = HotkeyManager(asyncio.get_running_loop())
            hk.register(self.cfg["safety"].get("pause_vision_hotkey", "Ctrl+Shift+V"),
                        self._toggle_vision)
            hk.register(self.cfg["safety"].get("emergency_stop_hotkey", "Ctrl+Shift+Q"),
                        self._emergency_stop)
            self.hotkeys = hk
            print("[vox] hotkeys registered: Ctrl+Shift+V vision, Ctrl+Shift+Q stop")
        except Exception as exc:
            print(f"[vox] hotkeys unavailable: {exc!r}")

    async def _toggle_vision(self) -> None:
        if self.broker.enabled:
            await self.capturer.stop()
        else:
            await self.capturer.start()

    async def _emergency_stop(self) -> None:
        """Emergency stop: silence, freeze computer use, cancel last task."""
        self.controller.stop_speaking()
        self.main.computer.stopped = True
        if self._last_task_id:
            self.main.cancel(self._last_task_id)
        await self.bus.publish(Event(EventType.STATE_CHANGED, data={"state": "STOPPED"}))
        print("[vox] EMERGENCY STOP")

    async def _warm_tts(self) -> None:
        try:
            await self.tts.warmup()
            print("[vox] HolosTTS ready")
        except Exception as exc:
            print(f"[vox] TTS warmup failed: {exc!r} — text-only mode")

    async def shutdown(self) -> None:
        await self.capturer.stop()
        await self.main.stop()
        self.llama_mgr.stop()
        await self.basalt.close()
        await self.voice_client.close()
        if self._bus_task:
            self._bus_task.cancel()

    # -- mic loop -------------------------------------------------------------
    def set_mic(self, enabled: bool) -> None:
        self._mic_enabled = enabled
        if enabled and not self._mic_task:
            self._mic_task = asyncio.create_task(self._mic_loop())
        elif not enabled and self._mic_task:
            self._mic_task.cancel()
            self._mic_task = None

    async def _mic_loop(self) -> None:
        import queue
        import sounddevice as sd

        q: queue.Queue[np.ndarray] = queue.Queue()
        sr = self.cfg["audio"]["sample_rate"]
        vad = make_vad(sr, self.cfg["audio"]["vad_silence_ms"])
        asr_cfg = self.cfg["audio"]["asr"]
        if asr_cfg.get("engine") == "sherpa":
            from .audio.asr import SherpaParakeetASR
            asr = SherpaParakeetASR(model_dir=asr_cfg.get("model_dir", "models/parakeet-uk-int8"))
        else:
            asr = FasterWhisperASR(**{k: asr_cfg[k] for k in
                                      ("model", "device", "compute_type", "language")})
        utterance: list[np.ndarray] = []
        utterance_mono: float | None = None

        def callback(indata, frames, t, status):  # sounddevice thread
            if self._mic_enabled and not self.controller.muted:
                q.put(indata.copy())

        stream = sd.InputStream(samplerate=sr, channels=1, dtype="float32",
                                blocksize=512, callback=callback)
        try:
            with stream:
                while True:
                    try:
                        chunk = await asyncio.to_thread(q.get, True, 0.2)
                    except Exception:
                        continue
                    mono = chunk[:, 0] if chunk.ndim > 1 else chunk
                    event = vad.feed(mono)
                    if event == "start":
                        utterance, utterance_mono = [mono], time.monotonic()
                        await self.bus.publish(Event(EventType.USER_SPEECH_STARTED))
                    elif event == "speech" and utterance is not None:
                        utterance.append(mono)
                    elif event == "end" and utterance:
                        audio = np.concatenate(utterance)
                        utterance = []
                        res = await asyncio.to_thread(asr.transcribe, audio, sr)
                        if res["text"].strip():
                            await self.bus.publish(Event(
                                EventType.USER_SPEECH_FINAL, data={"text": res["text"]}))
                            await self.controller.handle_utterance(
                                res["text"], utterance_mono=utterance_mono)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(f"[mic] loop failed: {exc!r}")


class ChatIn(BaseModel):
    text: str


class ToggleIn(BaseModel):
    enabled: bool


class TaskIn(BaseModel):
    goal: str
    context: str = ""
    requires_vision: bool = False


class CancelIn(BaseModel):
    task_id: str


def create_app(cfg: dict | None = None) -> FastAPI:
    cfg = cfg or load_config()
    app_state = App(cfg)
    api = FastAPI(title="VOX")

    @api.on_event("startup")
    async def _startup():
        await app_state.start()

    @api.on_event("shutdown")
    async def _shutdown():
        await app_state.shutdown()

    @api.get("/api/status")
    async def status():
        basalt_h = await app_state.basalt.health()
        voice_h = await app_state.voice_client.health()
        return {
            "basalt": basalt_h, "voice_agent": voice_h,
            "voice_llama_running": app_state.llama_mgr.running,
            "vision": app_state.broker.stats(),
            "mic_enabled": app_state._mic_enabled,
            "state": app_state.controller.state.value,
            "metrics": app_state.metrics.snapshot(),
            "profile": cfg.get("profile"),
        }

    @api.post("/api/chat")
    async def chat(body: ChatIn):
        result = await app_state.controller.handle_utterance(body.text)
        if result.get("task_id"):
            app_state._last_task_id = result["task_id"]
            app_state.controller._last_task_id = result["task_id"]
        return result

    @api.post("/api/vision/toggle")
    async def vision_toggle(body: ToggleIn):
        if body.enabled:
            await app_state.capturer.start()
        else:
            await app_state.capturer.stop()
        await app_state.bus.publish(Event(
            EventType.SCREEN_CAPTURE_STARTED if body.enabled else EventType.SCREEN_CAPTURE_PAUSED))
        return {"vision_enabled": body.enabled}

    @api.post("/api/mic/toggle")
    async def mic_toggle(body: ToggleIn):
        app_state.set_mic(body.enabled)
        return {"mic_enabled": body.enabled}

    @api.post("/api/mute")
    async def mute(body: ToggleIn):
        app_state.controller.set_muted(body.enabled)
        return {"muted": body.enabled}

    @api.post("/api/stop")
    async def stop():
        app_state.controller.stop_speaking()
        return {"stopped": True}

    @api.post("/api/shutdown")
    async def shutdown(request: Request):
        """Quit the whole app: uvicorn exits, lifespan shutdown stops
        llama-server, capturer and clients. Used by the desktop shell
        (window close) and the UI 'Вийти' button."""
        srv = getattr(request.app.state, "server", None)
        if srv is not None:
            srv.should_exit = True
        else:
            # Fallback when run under plain uvicorn: exit the process.
            import os
            os._exit(0)
        return {"shutting_down": True}

    @api.post("/api/task")
    async def submit_task(body: TaskIn):
        task = await app_state.main.submit(goal=body.goal, context=body.context,
                                           requires_vision=body.requires_vision)
        return {"task_id": task.id}

    @api.post("/api/task/cancel")
    async def cancel_task(body: CancelIn):
        app_state.main.cancel(body.task_id)
        return {"cancelled": body.task_id}

    @api.get("/api/history")
    async def history(limit: int = 50):
        return app_state.memory.recent(limit)

    @api.get("/api/preview/latest")
    async def preview_latest():
        frame = await app_state.broker.get_latest()
        if frame is None:
            return JSONResponse({"error": "no frame"}, status_code=404)
        buf = io.BytesIO()
        frame.resize_long_side(1024).save(buf, format="JPEG", quality=85)
        return Response(buf.getvalue(), media_type="image/jpeg")

    @api.websocket("/ws/events")
    async def ws_events(ws: WebSocket):
        await ws.accept()
        app_state._ws_clients.add(ws)
        try:
            while True:
                await ws.receive_text()  # keep-alive / ping
        except WebSocketDisconnect:
            pass
        finally:
            app_state._ws_clients.discard(ws)

    if FRONTEND.exists():
        api.mount("/ui", StaticFiles(directory=str(FRONTEND)), name="ui")

        @api.get("/")
        async def index():
            return FileResponse(str(FRONTEND / "index.html"))

    api.state.app = app_state
    return api


def main() -> None:
    cfg = load_config()
    uvicorn.run(create_app(cfg), host=cfg["server"]["host"], port=cfg["server"]["port"])


if __name__ == "__main__":
    main()
