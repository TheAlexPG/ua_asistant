"""Frame representation. PIL images stay in RAM; JPEG encoding happens
only at the moment an image is sent to a model or a preview client."""
from __future__ import annotations

import base64
import io
import time
from dataclasses import dataclass, field

from PIL import Image


@dataclass
class Frame:
    id: str
    image: Image.Image  # RGB, full capture resolution
    mono: float = field(default_factory=time.monotonic)
    wall: float = field(default_factory=time.time)
    monitor: int = 1
    cursor: tuple[int, int] | None = None
    active_app: str | None = None
    window_title: str | None = None
    dpi: float = 1.0
    change_score: float = 0.0
    is_keyframe: bool = False
    pinned: bool = False

    @property
    def size(self) -> tuple[int, int]:
        return self.image.size

    @property
    def age_ms(self) -> float:
        return (time.monotonic() - self.mono) * 1000.0

    def resize_long_side(self, max_side: int) -> Image.Image:
        w, h = self.image.size
        if max(w, h) <= max_side:
            return self.image
        scale = max_side / max(w, h)
        return self.image.resize((round(w * scale), round(h * scale)), Image.LANCZOS)

    def crop(self, box: tuple[int, int, int, int], pad: int = 0) -> Image.Image:
        x0, y0, x1, y1 = box
        w, h = self.image.size
        x0 = max(0, x0 - pad); y0 = max(0, y0 - pad)
        x1 = min(w, x1 + pad); y1 = min(h, y1 + pad)
        if x1 <= x0 or y1 <= y0:
            return self.image
        return self.image.crop((x0, y0, x1, y1))

    def cursor_crop(self, radius: int = 320) -> Image.Image:
        if not self.cursor:
            return self.resize_long_side(1280)
        cx, cy = self.cursor
        return self.crop((cx - radius, cy - radius, cx + radius, cy + radius))

    def to_data_url(self, max_side: int = 1280, quality: int = 85) -> str:
        img = self.resize_long_side(max_side)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=quality)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def change_score(a: Image.Image, b: Image.Image, small: int = 64) -> float:
    """Mean absolute pixel difference on a downscaled grayscale pair.
    0.0 = identical, ~1.0 = completely different. Cheap and robust."""
    import numpy as np

    def small_gray(im: Image.Image) -> np.ndarray:
        return np.asarray(im.convert("L").resize((small, small)), dtype=np.float32)

    return float(np.abs(small_gray(a) - small_gray(b)).mean() / 255.0)
