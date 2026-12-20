"""Basalt Main Agent client. Glimmer is managed externally by
Basalt Monitor — VOX only talks to the OpenAI-compatible API, never
starts/stops/retunes the server (TZ §7.1)."""
from __future__ import annotations

from .base import OpenAICompatibleClient


class BasaltClient(OpenAICompatibleClient):
    def __init__(self, base_url: str, model: str, api_key: str | None = None):
        super().__init__(base_url, model, api_key=api_key)
        self.reasoning_effort = "xhigh"

    def with_reasoning(self, effort: str | None = None) -> dict:
        return {"reasoning_effort": effort or self.reasoning_effort}
