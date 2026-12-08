"""The Mindset Compounded logo (gold compounding spiral) for videos, thumbnails and Reel covers.

The mark lives in assets/brand/logo-mark.png (transparent). Delete that file to fall back to
the text-only brand tag.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
MARK = ROOT / "assets" / "brand" / "logo-mark.png"


def use_mark(path: str | Path | None) -> None:
    """Switch to a channel's own mark (channel.logo in its config, relative to the repo)."""
    global MARK
    if path:
        MARK = ROOT / path
        mark.cache_clear()


@lru_cache(maxsize=32)
def mark(height: int) -> Image.Image | None:
    """The logo mark scaled to `height` px, RGBA, or None when the file is missing."""
    if height < 4 or not MARK.exists():
        return None
    src = Image.open(MARK).convert("RGBA")
    return src.resize((max(1, round(src.width * height / src.height)), height), Image.LANCZOS)


def paste(img: Image.Image, m: Image.Image, x: int, y: int, alpha: float = 1.0) -> None:
    if alpha < 1.0:
        m = m.copy()
        m.putalpha(m.getchannel("A").point(lambda v: int(v * max(0.0, alpha))))
    img.paste(m, (int(x), int(y)), m)


def tag(img: Image.Image, d, text: str, fnt, fill, x: float, y: float, align: str = "center",
        alpha: float = 1.0) -> None:
    """Logo mark + brand name on one line. y is the top of the line; align is center/left/right at x."""
    m = mark(int(fnt.size * 1.25))
    tw = d.textlength(text, font=fnt) if text else 0
    gap = int(fnt.size * 0.35) if (m and text) else 0
    total = (m.width if m else 0) + gap + tw
    left = x - total / 2 if align == "center" else (x - total if align == "right" else x)
    mid = y + fnt.size * 0.6
    if m:
        paste(img, m, left, mid - m.height / 2, alpha)
    if text:
        d.text((left + total - tw, mid), text, font=fnt, fill=fill, anchor="lm")
