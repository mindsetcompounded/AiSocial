"""Keep a video from saying or showing the same line twice (Andy 2026-12-09: the title/hook was repeated)."""
from __future__ import annotations

import re

_SMALL = {"a", "an", "the", "and", "or", "of", "to", "in", "on", "for", "is", "are", "it", "its", "your",
          "you", "and", "but", "with", "at", "by", "be", "this", "that", "so"}


def _words(text: str) -> list[str]:
    return [w for w in re.sub(r"[^a-z0-9/%.]+", " ", (text or "").lower()).replace(". ", " ").split()
            if w.strip(".") and w.strip(".") not in _SMALL]


def similar(a: str, b: str, threshold: float = 0.6) -> bool:
    """True when two lines say essentially the same thing (most key words shared)."""
    wa, wb = set(w.strip(".") for w in _words(a)), set(w.strip(".") for w in _words(b))
    if not wa or not wb:
        return False
    return len(wa & wb) / min(len(wa), len(wb)) >= threshold


def sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", (text or "").strip()) if s]


def drop_lead_repeat(text: str, before: str, threshold: float = 0.8) -> str:
    """Drop opening sentences of `text` that only repeat `before` (the line spoken just before it)."""
    parts = sentences(text)
    while len(parts) > 1 and similar(parts[0], before, threshold):
        parts.pop(0)
    return " ".join(parts) if parts else text
