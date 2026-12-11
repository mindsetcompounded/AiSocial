"""YouTube channel banner (2560x1440) in the brand system: navy, white and gold, with subtle options
graphics. Everything that matters sits inside YouTube's 1546x423 safe area (what phones show).
Upload it yourself in YouTube Studio > Customization > Branding > Banner image.

python -m aisocial banner [--out banner.png]
"""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from . import brand
from .looks import theme
from .motion import font

W, H = 2560, 1440
SAFE_W, SAFE_H = 1546, 423
TAGLINE = "Options income, explained clearly."
PILLARS = ["Options Mechanics", "Risk Management", "Backtests"]


def _payoff(d, x0, y0, w, h, col, width, kind="short_put"):
    """A short put's payoff (flat profit, then a slope down) or a covered call's (slope up, then flat)."""
    k = 0.55
    if kind == "short_put":
        pts = [(x0, y0 + h), (x0 + w * k, y0 + h * 0.35), (x0 + w, y0 + h * 0.35)]
    else:
        pts = [(x0, y0 + h), (x0 + w * k, y0 + h * 0.35), (x0 + w, y0 + h * 0.35)]
        pts = [(x0 + w - (x - x0), y) for x, y in pts][::-1]
    d.line(pts, fill=col, width=width, joint="curve")
    d.line([(x0, y0 + h * 0.62), (x0 + w, y0 + h * 0.62)], fill=col[:3] + (60,), width=2)  # zero line


def render_banner(out: Path, name: str = "MINDSET COMPOUNDED", tagline: str = TAGLINE,
                  pillars: list[str] | None = None) -> Path:
    pillars = PILLARS if pillars is None else pillars
    t = theme("blueprint grid", "navy and gold")
    gold, ink, muted, grid = t["accent"], t["ink"], t["muted"], t["grid"]
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for y in range(H):  # navy gradient, lighter at the centre band
        k = 1 - abs(y - H / 2) / (H / 2)
        d.line([(0, y), (W, y)], fill=tuple(int(a + (b - a) * k) for a, b in zip(t["bg_top"], t["bg_bottom"])))
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    for x in range(0, W, 64):  # faint grid
        ld.line([(x, 0), (x, H)], fill=grid + (70,), width=1)
    for y in range(0, H, 64):
        ld.line([(0, y), (W, y)], fill=grid + (70,), width=1)
    # Subtle options graphics either side of the text: an option-chain ladder and two payoff curves
    sx0, sy0 = (W - SAFE_W) // 2, (H - SAFE_H) // 2
    for side in (0, 1):
        cx = sx0 - 330 if side == 0 else sx0 + SAFE_W + 70
        for i in range(9):  # strike ladder: rows of bars, the at-the-money row in gold
            y = sy0 - 70 + i * 62
            atm = i == 4
            w1 = 70 + (i * 37 % 90)
            ld.rounded_rectangle([cx, y, cx + 120, y + 30], 8, fill=(gold if atm else ink) + (70 if atm else 26,))
            ld.rounded_rectangle([cx + 140, y, cx + 140 + w1, y + 30], 8, fill=(gold if atm else muted) + (55 if atm else 22,))
    _payoff(ld, sx0 - 520, sy0 + SAFE_H + 40, 420, 170, gold + (90,), 6, "short_put")
    _payoff(ld, sx0 + SAFE_W + 100, sy0 - 250, 420, 170, ink + (55,), 5, "covered_call")
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))  # soft gold glow behind the name
    ImageDraw.Draw(glow).ellipse([W / 2 - 700, H / 2 - 200, W / 2 + 700, H / 2 + 200], fill=gold + (26,))
    layer = Image.alpha_composite(glow.filter(ImageFilter.GaussianBlur(120)), layer)
    img = Image.alpha_composite(img.convert("RGBA"), layer)
    d = ImageDraw.Draw(img)

    # Safe area: logo + name, gold rule, tagline, pillars
    fn = font(t, 92)
    ft = font(t, 54, bold=False)
    fp = font(t, 34)
    m = brand.mark(124)
    nw = d.textlength(name, font=fn)
    total = (m.width + 36 if m else 0) + nw
    x = W / 2 - total / 2
    ny = sy0 + 70
    if m:
        brand.paste(img, m, x, ny + 60 - m.height / 2)
        x += m.width + 36
    d.text((x, ny + 60), name, font=fn, fill=ink, anchor="lm")
    ry = ny + 150
    d.rectangle([W / 2 - 160, ry, W / 2 + 160, ry + 6], fill=gold)
    d.text((W / 2, ry + 36), tagline, font=ft, fill=ink, anchor="mt")
    line = "   •   ".join(p.upper() for p in pillars)
    d.text((W / 2, ry + 130), line, font=fp, fill=gold, anchor="mt")
    out = Path(out)
    img.convert("RGB").save(out)
    return out


def safe_area_preview(src: Path, out: Path) -> Path:
    """The banner with YouTube's device crops marked, for checking."""
    img = Image.open(src).convert("RGB")
    d = ImageDraw.Draw(img)
    for w, h, col in ((SAFE_W, SAFE_H, (255, 80, 80)), (2560, 423, (80, 200, 255)), (1855, 423, (120, 255, 120))):
        d.rectangle([(W - w) / 2, (H - h) / 2, (W + w) / 2, (H + h) / 2], outline=col, width=4)
    img.save(out)
    return out


if __name__ == "__main__":  # pragma: no cover
    import sys
    render_banner(Path(sys.argv[1] if len(sys.argv) > 1 else "banner.png"))
