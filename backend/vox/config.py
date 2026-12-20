"""Configuration loading. JSON file + environment overrides."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    p = Path(path) if path else ROOT / "config.json"
    if not p.exists():
        raise FileNotFoundError(f"config not found: {p}")
    with p.open(encoding="utf-8") as f:
        cfg = json.load(f)
    # Env overrides: VOX_MAIN_BASE_URL, VOX_VOICE_BASE_URL, VOX_PROFILE
    if os.environ.get("VOX_PROFILE"):
        cfg["profile"] = os.environ["VOX_PROFILE"]
    if os.environ.get("VOX_MAIN_BASE_URL"):
        cfg.setdefault("main_agent", {})["base_url"] = os.environ["VOX_MAIN_BASE_URL"]
    if os.environ.get("VOX_VOICE_BASE_URL"):
        cfg.setdefault("voice_agent", {})["base_url"] = os.environ["VOX_VOICE_BASE_URL"]
    if os.environ.get("VOX_API_KEY"):
        cfg.setdefault("main_agent", {})["api_key"] = os.environ["VOX_API_KEY"]
    return cfg


def resolve(path_like: str | Path) -> Path:
    p = Path(path_like)
    return p if p.is_absolute() else ROOT / p


@dataclass
class Profiles:
    """Operating profiles (TZ §17)."""

    CAPTURE_FPS: dict[str, float] = field(default_factory=lambda: {
        "full": 30.0, "balanced": 20.0, "gaming": 5.0, "privacy": 0.0})
    BG_VOICE_FPS: dict[str, float] = field(default_factory=lambda: {
        "full": 2.0, "balanced": 0.5, "gaming": 0.0, "privacy": 0.0})
    GPU_LAYERS: dict[str, int] = field(default_factory=lambda: {
        "full": 99, "balanced": 99, "gaming": 0, "privacy": 99})
