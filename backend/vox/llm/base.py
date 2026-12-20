"""OpenAI-compatible chat client with streaming and image payloads.

Both Basalt and llama-server expose /v1/chat/completions. Images are
sent as data-URL image_url parts (verified working against Basalt).
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import AsyncIterator, Literal

import httpx

from PIL import Image
import io
import base64


def image_to_data_url(image: Image.Image, max_side: int = 1280, quality: int = 85) -> str:
    w, h = image.size
    if max(w, h) > max_side:
        s = max_side / max(w, h)
        image = image.resize((round(w * s), round(h * s)), Image.LANCZOS)
    buf = io.BytesIO()
    image.convert("RGB").save(buf, format="JPEG", quality=quality)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


@dataclass
class ChatMessage:
    role: Literal["system", "user", "assistant", "tool"]
    content: str | list[dict] = ""
    tool_calls: list[dict] | None = None
    tool_call_id: str | None = None
    name: str | None = None

    def to_dict(self) -> dict:
        d: dict = {"role": self.role, "content": self.content}
        if self.tool_calls:
            d["tool_calls"] = self.tool_calls
        if self.tool_call_id:
            d["tool_call_id"] = self.tool_call_id
        if self.name:
            d["name"] = self.name
        return d


@dataclass
class StreamDelta:
    text: str = ""
    reasoning: str = ""
    tool_calls: list[dict] = field(default_factory=list)
    done: bool = False


@dataclass
class Completion:
    text: str
    reasoning: str = ""
    tool_calls: list[dict] = field(default_factory=list)
    usage: dict = field(default_factory=dict)
    timings: dict = field(default_factory=dict)
    elapsed_s: float = 0.0
    ttft_s: float | None = None


class OpenAICompatibleClient:
    def __init__(self, base_url: str, model: str, api_key: str | None = None,
                 timeout: float = 300.0):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self._client = httpx.AsyncClient(timeout=timeout, trust_env=False)
        self.headers = {}
        if api_key:
            self.headers["Authorization"] = f"Bearer {api_key}"

    async def close(self) -> None:
        await self._client.aclose()

    async def health(self) -> dict | None:
        try:
            # Basalt serves /health at the server root, not under /v1.
            root = self.base_url.removesuffix("/v1")
            r = await self._client.get(f"{root}/health", timeout=5)
            return r.json() if r.status_code == 200 else None
        except Exception:
            return None

    async def list_models(self) -> list[dict]:
        try:
            r = await self._client.get(f"{self.base_url}/models", timeout=10)
            return r.json().get("data", []) if r.status_code == 200 else []
        except Exception:
            return []

    async def chat_stream(self, messages: list[ChatMessage], *, temperature: float = 0.7,
                          max_tokens: int = 1024, tools: list[dict] | None = None,
                          extra: dict | None = None) -> AsyncIterator[StreamDelta]:
        payload: dict = {"model": self.model, "messages": [m.to_dict() for m in messages],
                         "stream": True, "temperature": temperature,
                         "max_tokens": max_tokens}
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        if extra:
            payload.update(extra)
        async with self._client.stream("POST", f"{self.base_url}/chat/completions",
                                       json=payload, headers=self.headers) as resp:
            if resp.status_code >= 400:
                body = (await resp.aread()).decode("utf-8", errors="replace")[:500]
                raise RuntimeError(f"LLM {resp.status_code}: {body}")
            async for line in resp.aiter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    yield StreamDelta(done=True)
                    return
                try:
                    obj = json.loads(data)
                except json.JSONDecodeError:
                    continue
                choice = (obj.get("choices") or [{}])[0]
                delta = choice.get("delta", {}) or {}
                yield StreamDelta(
                    text=delta.get("content", "") or "",
                    reasoning=delta.get("reasoning_content", "") or "",
                    tool_calls=delta.get("tool_calls") or [],
                    done=bool(choice.get("finish_reason")))

    async def chat(self, messages: list[ChatMessage], *, temperature: float = 0.7,
                   max_tokens: int = 1024, tools: list[dict] | None = None,
                   extra: dict | None = None) -> Completion:
        """Non-streaming convenience wrapper (collects the stream)."""
        t0 = time.monotonic()
        parts, reasoning, tool_calls = [], "", []
        ttft = None
        async for d in self.chat_stream(messages, temperature=temperature,
                                        max_tokens=max_tokens, tools=tools, extra=extra):
            if d.text and ttft is None:
                ttft = time.monotonic() - t0
            parts.append(d.text)
            reasoning += d.reasoning
            if d.tool_calls:
                tool_calls.extend(d.tool_calls)
        return Completion(text="".join(parts), reasoning=reasoning,
                          tool_calls=tool_calls, elapsed_s=time.monotonic() - t0,
                          ttft_s=ttft)

    async def chat_with_images(self, prompt: str, images: list[Image.Image],
                               history: list[ChatMessage] | None = None,
                               *, system: str | None = None,
                               max_side: int = 1280, **kw) -> Completion:
        content: list[dict] = [{"type": "text", "text": prompt}]
        for img in images:
            content.append({"type": "image_url",
                            "image_url": {"url": image_to_data_url(img, max_side=max_side)}})
        msgs: list[ChatMessage] = []
        if system:
            msgs.append(ChatMessage("system", system))
        msgs.extend(history or [])
        msgs.append(ChatMessage("user", content))
        return await self.chat(msgs, **kw)
