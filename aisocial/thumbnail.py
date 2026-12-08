"""Custom YouTube thumbnail (1280x720 JPG) for a long video.

Drawn from the package's thumbnail section (text, 4 words max) on the video's own
background and palette, with the headline ticker and the brand name. YouTube only
accepts custom thumbnails from a phone-verified channel.
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

from .brand import tag as brand_tag
from .looks import draw_background, theme as look_theme
from .motion import fit_font, font, wrap

W, H = 1280, 720
MAX_BYTES = 2 * 1024 * 1024  # YouTube's limit


def render_thumbnail(text: str, look: dict, out: Path, ticker: str = "", brand: str = "") -> Path:
    t = look_theme(look["theme"], look["palette"])
    img = draw_background(t["background"], W, H, t).convert("RGB")
    d = ImageDraw.Draw(img)
    # darken/lighten the left side so the words always read
    shade = Image.new("L", (W, H), 0)
    sd, edge = ImageDraw.Draw(shade), int(W * 0.6)
    for xx in range(W):  # solid behind the words, fading out to the right
        sd.line([(xx, 0), (xx, H)], fill=150 if xx < edge else max(0, 150 - (xx - edge) * 150 // 220))
    tint = (0, 0, 0) if t["surface"] == "dark" else (255, 255, 255)
    img.paste(Image.new("RGB", (W, H), tint), (0, 0), shade.point(lambda v: v // 2))
    d = ImageDraw.Draw(img)

    x, max_w = 64, int(W * 0.62)
    y = 60
    ticker = (ticker or "").strip().upper()
    if ticker and ticker != "NONE":
        f = font(t, 46)
        tw = d.textlength(ticker, font=f)
        d.rounded_rectangle([x, y, x + tw + 44, y + 72], radius=18, fill=t["accent"])
        d.text((x + 22, y + 36), ticker, font=f, fill=t["bg_top"] if t["surface"] == "dark" else t["paper"],
               anchor="lm")
    y += 110

    words = text.upper().split()[:6] or ["OPTIONS"]
    phrase = " ".join(words)
    room = H - y - 70  # keep the words above the brand line
    start = 150
    while True:
        f = fit_font(d, t, phrase, max_w, 3, start, min_size=50)
        lines = wrap(d, phrase, f, max_w)
        line_h = int(f.size * (1.2 if t["stroke"] == "sketch" else 1.08))
        block = line_h * len(lines)
        if block <= room or start <= 56:
            break
        start -= 8
    y = max(y, (H - block) // 2 + 20)
    for i, line in enumerate(lines):
        color = t["accent"] if i == len(lines) - 1 else t["ink"]
        d.text((x + 4, y + 4), line, font=f, fill=(0, 0, 0) if t["surface"] == "dark" else (255, 255, 255))
        d.text((x, y), line, font=f, fill=color)
        y += line_h
    d.rectangle([x, y + 14, x + 180, y + 24], fill=t["accent2"])

    # simple rising-payoff motif on the right
    pts, bx, by = [], int(W * 0.72), int(H * 0.72)
    for i in range(9):
        px = bx + i * 34
        py = by - (0 if i < 3 else (i - 3) * 52)
        pts.append((px, py))
    d.line(pts, fill=t["accent"], width=14, joint="curve")
    d.ellipse([pts[-1][0] - 16, pts[-1][1] - 16, pts[-1][0] + 16, pts[-1][1] + 16], fill=t["accent2"])

    if brand:
        bf = font(t, 30, bold=False)
        brand_tag(img, d, brand, bf, t["muted"], W - 40, H - 34 - bf.size * 1.1, align="right")

    out = Path(out)
    for q in (92, 85, 75, 65):
        img.save(out, "JPEG", quality=q, optimize=True)
        if out.stat().st_size <= MAX_BYTES:
            break
    return out


CW, CH = 1080, 1920  # Instagram Reel cover (9:16)


def render_cover(text: str, look: dict, out: Path, ticker: str = "", brand: str = "") -> Path:
    """Instagram Reel cover, 1080x1920 JPG, in the video's look.

    Everything that matters sits in the middle 1080x1440: the profile grid crops covers to 3:4.
    """
    t = look_theme(look["theme"], look["palette"])
    img = draw_background(t["background"], CW, CH, t).convert("RGB")
    tint = (0, 0, 0) if t["surface"] == "dark" else (255, 255, 255)
    img = Image.blend(img, Image.new("RGB", (CW, CH), tint), 0.35)  # calm the background so words read
    d = ImageDraw.Draw(img)
    top, bottom = (CH - 1440) // 2, (CH + 1440) // 2  # the 3:4 grid crop
    x, max_w = 80, CW - 160

    y = top + 60
    ticker = (ticker or "").strip().upper()
    if ticker and ticker != "NONE":
        f = font(t, 56)
        tw = d.textlength(ticker, font=f)
        d.rounded_rectangle([x, y, x + tw + 52, y + 88], radius=22, fill=t["accent"])
        d.text((x + 26, y + 44), ticker, font=f, fill=t["bg_top"] if t["surface"] == "dark" else t["paper"],
               anchor="lm")
    y += 150

    words = (text or "").replace("#shorts", "").split()
    phrase = " ".join(words[:14]).upper() or "OPTIONS"
    room = bottom - 260 - y
    start = 140
    while True:
        f = fit_font(d, t, phrase, max_w, 6, start, min_size=54)
        lines = wrap(d, phrase, f, max_w)
        line_h = int(f.size * (1.2 if t["stroke"] == "sketch" else 1.1))
        block = line_h * len(lines)
        if block <= room or start <= 60:
            break
        start -= 8
    y = max(y, top + (1440 - block) // 2 - 40)
    for i, line in enumerate(lines):
        color = t["accent"] if i == len(lines) - 1 else t["ink"]
        d.text((x + 5, y + 5), line, font=f, fill=(0, 0, 0) if t["surface"] == "dark" else (255, 255, 255))
        d.text((x, y), line, font=f, fill=color)
        y += line_h
    d.rectangle([x, y + 20, x + 240, y + 34], fill=t["accent2"])

    if brand:
        bf = font(t, 40, bold=False)
        brand_tag(img, d, brand, bf, t["muted"], CW // 2, bottom - 70 - bf.size * 1.1)

    out = Path(out)
    for q in (90, 82, 72):
        img.save(out, "JPEG", quality=q, optimize=True)
        if out.stat().st_size <= 8 * 1024 * 1024:  # Instagram's cover limit
            break
    return out
