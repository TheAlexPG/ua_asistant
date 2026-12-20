"""Voice Agent runtime: llama-server manager + client.

Runs independently of Basalt on port 8091 with the Qwen3-VL GGUF and
its mmproj vision encoder. Foreground conversation has priority;
background visual analysis uses latest-frame-wins (see scheduler).
"""
from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx

from ..config import resolve
from .base import OpenAICompatibleClient


class LlamaServerManager:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.proc: subprocess.Popen | None = None

    def _cmd(self) -> list[str]:
        c = self.cfg
        exe = resolve(c["llama_server"])
        if not exe.exists():
            raise FileNotFoundError(f"llama-server not found: {exe} — run scripts/download_llama.py")
        gguf = resolve(c["gguf"]); mmproj = resolve(c["mmproj"])
        if not gguf.exists():
            raise FileNotFoundError(f"voice model not found: {gguf} — run scripts/download_models.py")
        if not mmproj.exists():
            raise FileNotFoundError(f"mmproj not found: {mmproj}")
        port = c.get("port", 8091)
        cmd = [str(exe),
               "-m", str(gguf),
               "--mmproj", str(mmproj),
               "--host", "127.0.0.1", "--port", str(port),
               "-c", str(c.get("ctx", 8192)),
               "-ngl", str(c.get("gpu_layers", 99)),
               "--parallel", str(c.get("parallel", 1)),
               "--jinja"]
        return cmd

    async def start(self) -> bool:
        if self.proc and self.proc.poll() is None:
            return True
        cmd = self._cmd()
        log = open(resolve("data/llama-server.log"), "ab", buffering=0)
        self.proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT,
                                     creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
        # Wait for health (model load can take ~30-60s)
        deadline = time.monotonic() + 180
        async with httpx.AsyncClient(timeout=5) as client:
            while time.monotonic() < deadline:
                if self.proc.poll() is not None:
                    raise RuntimeError(f"llama-server exited early rc={self.proc.returncode}")
                try:
                    r = await client.get(f"http://127.0.0.1:{self.cfg.get('port', 8091)}/health")
                    if r.status_code == 200:
                        return True
                except Exception:
                    pass
                await asyncio.sleep(1.0)
        raise TimeoutError("llama-server did not become healthy in 180s")

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None

    @property
    def running(self) -> bool:
        return bool(self.proc and self.proc.poll() is None)


class VoiceClient(OpenAICompatibleClient):
    """Qwen3-VL client. No reasoning phase (TZ §6)."""

    def __init__(self, base_url: str, model: str):
        super().__init__(base_url, model)

    async def describe_image(self, prompt: str, images, **kw) -> str:
        res = await self.chat_with_images(prompt, images, max_tokens=384, temperature=0.4, **kw)
        return res.text.strip()
