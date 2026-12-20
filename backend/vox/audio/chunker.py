"""Incremental speech chunker (TZ §11).

Feeds the TTS only complete, pronounceable phrases (punctuation / clause
boundaries), never raw LLM tokens. Strips markdown, URLs and code.
"""
from __future__ import annotations

import re

_URL_RE = re.compile(r"https?://\S+")
_CODE_RE = re.compile(r"```.*?```|`[^`]+`", re.S)
_MD_RE = re.compile(r"[*_#>\[\]()]+")
# Sentence / clause boundaries worth speaking as one chunk.
_BOUNDARY_RE = re.compile(r"(?<=[.!?…])\s+|(?<=[,;:—–-])\s+(?=[А-Яа-яA-Za-z])")
_MIN_CHARS = 12


class SpeechChunker:
    def __init__(self, min_chars: int = _MIN_CHARS):
        self.buf = ""
        self.min_chars = min_chars

    @staticmethod
    def clean(text: str) -> str:
        text = _CODE_RE.sub(" ", text)
        text = _URL_RE.sub(" ", text)
        text = _MD_RE.sub(" ", text)
        return re.sub(r"\s+", " ", text).strip()

    def feed(self, delta: str) -> list[str]:
        self.buf += delta
        out: list[str] = []
        while True:
            parts = _BOUNDARY_RE.split(self.buf)
            if len(parts) < 2:
                break
            head = parts[0].strip()
            if len(head) < self.min_chars and len(parts) == 2:
                break  # wait for more context
            if head:
                out.append(self.clean(head))
            self.buf = " ".join(parts[1:])
        return [c for c in out if c]

    def flush(self) -> list[str]:
        tail = self.clean(self.buf)
        self.buf = ""
        return [tail] if tail else []
