"""Palettes and background themes for the options channel, drawn locally with Pillow.

A look = background theme + palette. Themes on a light surface (paper, whiteboard...) use the
palette's light variant; dark themes use its dark variant. Sketch themes draw with pencil strokes
and the handwritten font; the rest are clean motion graphics.
"""
from __future__ import annotations

import math
import random

from PIL import Image, ImageDraw, ImageFilter

# name -> dark variant, light variant. Keys match rules.PALETTES.
PALETTES = {
    "green on black": {
        "dark": dict(bg_top=(4, 8, 6), bg_bottom=(10, 22, 14), ink=(220, 255, 228), muted=(110, 160, 120),
                     accent=(60, 230, 110), accent2=(170, 240, 90), grid=(24, 48, 30)),
        "light": dict(paper=(240, 246, 240), ink=(20, 40, 26), muted=(90, 120, 96),
                      accent=(20, 150, 70), accent2=(90, 150, 30), grid=(205, 222, 208))},
    "navy and gold": {
        # Brand system (viewer feedback, Andy 2026-12-11): 70% navy, 20% white/light grey, 10% gold.
        # Red/green only for rare emphasis (losses, gains).
        "dark": dict(bg_top=(8, 18, 38), bg_bottom=(18, 40, 72), ink=(240, 244, 250), muted=(150, 170, 200),
                     accent=(232, 185, 70), accent2=(206, 216, 230), grid=(40, 62, 98),
                     warn=(230, 96, 86), good=(88, 196, 140), amber=(232, 185, 70)),
        "light": dict(paper=(244, 241, 232), ink=(16, 30, 60), muted=(100, 110, 130),
                      accent=(190, 140, 30), accent2=(30, 70, 140), grid=(214, 210, 196))},
    "white and teal": {
        "dark": dict(bg_top=(10, 30, 34), bg_bottom=(14, 48, 54), ink=(245, 250, 250), muted=(150, 190, 192),
                     accent=(40, 210, 196), accent2=(250, 250, 250), grid=(30, 70, 74)),
        "light": dict(paper=(250, 252, 252), ink=(20, 44, 48), muted=(110, 130, 132),
                      accent=(0, 150, 140), accent2=(30, 90, 120), grid=(214, 230, 230))},
    "purple and magenta neon": {
        "dark": dict(bg_top=(14, 6, 30), bg_bottom=(36, 10, 56), ink=(250, 236, 255), muted=(170, 140, 200),
                     accent=(255, 60, 200), accent2=(140, 90, 255), grid=(50, 26, 80)),
        "light": dict(paper=(246, 240, 250), ink=(40, 16, 60), muted=(120, 100, 140),
                      accent=(200, 30, 150), accent2=(100, 50, 200), grid=(222, 210, 232))},
    "cream and charcoal": {
        "dark": dict(bg_top=(30, 30, 32), bg_bottom=(44, 44, 46), ink=(244, 236, 220), muted=(170, 162, 150),
                     accent=(236, 200, 140), accent2=(200, 120, 90), grid=(60, 60, 62)),
        "light": dict(paper=(243, 238, 226), ink=(48, 48, 52), muted=(110, 108, 104),
                      accent=(196, 72, 52), accent2=(52, 96, 160), grid=(200, 194, 180))},
    "orange and slate": {
        "dark": dict(bg_top=(26, 32, 40), bg_bottom=(40, 50, 62), ink=(240, 242, 245), muted=(150, 160, 175),
                     accent=(255, 140, 40), accent2=(120, 170, 220), grid=(54, 64, 78)),
        "light": dict(paper=(242, 243, 245), ink=(40, 48, 60), muted=(110, 118, 130),
                      accent=(230, 110, 20), accent2=(70, 110, 160), grid=(212, 216, 222))},
    "red/green heat map": {
        "dark": dict(bg_top=(16, 16, 18), bg_bottom=(26, 26, 30), ink=(240, 240, 240), muted=(150, 150, 155),
                     accent=(70, 210, 110), accent2=(235, 70, 70), grid=(44, 44, 50)),
        "light": dict(paper=(246, 246, 244), ink=(30, 30, 34), muted=(110, 110, 116),
                      accent=(20, 150, 70), accent2=(200, 40, 40), grid=(218, 218, 214))},
    "monochrome with one accent": {
        "dark": dict(bg_top=(14, 14, 14), bg_bottom=(28, 28, 28), ink=(240, 240, 240), muted=(140, 140, 140),
                     accent=(255, 210, 0), accent2=(190, 190, 190), grid=(46, 46, 46)),
        "light": dict(paper=(245, 245, 245), ink=(25, 25, 25), muted=(120, 120, 120),
                      accent=(230, 60, 40), accent2=(80, 80, 80), grid=(216, 216, 216))},
    # Health Compounded brand colours: emerald #00a86b, navy #0a2540, heart red #e03131 (warnings only).
    # Not in rules.PALETTES, so the options channel never rotates onto it.
    "emerald and navy": {
        "dark": dict(bg_top=(10, 37, 64), bg_bottom=(12, 52, 78), ink=(244, 250, 248), muted=(150, 180, 190),
                     accent=(0, 168, 107), accent2=(236, 246, 242), grid=(30, 70, 96),
                     warn=(224, 49, 49), amber=(240, 165, 0), good=(0, 168, 107)),
        "light": dict(paper=(246, 250, 248), ink=(10, 37, 64), muted=(92, 112, 128),
                      accent=(0, 168, 107), accent2=(10, 37, 64), grid=(214, 234, 226),
                      warn=(224, 49, 49), amber=(232, 150, 0), good=(0, 150, 96))},
    "health teal": {
        # Health Compounded brand system (Andy 2026-12-11): the logo's emerald on soft clinical white.
        # 70% mint-white background, 20% deep teal text, 10% emerald accent. Heart red and amber only
        # for warning bands; no navy.
        "dark": dict(bg_top=(6, 44, 40), bg_bottom=(10, 62, 56), ink=(240, 250, 246), muted=(150, 192, 182),
                     accent=(0, 190, 120), accent2=(200, 232, 222), grid=(24, 80, 72),
                     warn=(224, 49, 49), amber=(240, 165, 0), good=(0, 190, 120)),
        "light": dict(paper=(245, 251, 248), ink=(8, 58, 52), muted=(88, 124, 116),
                      accent=(0, 165, 105), accent2=(8, 58, 52), grid=(210, 236, 226),
                      warn=(224, 49, 49), amber=(232, 150, 0), good=(0, 150, 96))},
    "cinema maroon and gold": {
        # Tamil entertainment child channel (GUESS, 2026-12-12): theatre-curtain maroon, marquee gold,
        # white text. Red only for rare emphasis.
        "dark": dict(bg_top=(34, 6, 14), bg_bottom=(70, 12, 26), ink=(255, 246, 236), muted=(214, 170, 160),
                     accent=(245, 190, 60), accent2=(255, 226, 200), grid=(92, 30, 42),
                     warn=(235, 70, 70), good=(110, 210, 140), amber=(245, 190, 60)),
        "light": dict(paper=(252, 244, 236), ink=(70, 12, 26), muted=(130, 90, 90),
                      accent=(200, 140, 20), accent2=(140, 20, 40), grid=(236, 218, 206))},
}

# The options channel's brand look: navy and gold on a few clean dark backgrounds only, so every
# video reads as one premium system. The background still rotates among these for variety.
BRAND_PALETTE = "navy and gold"
BRAND_THEMES = ["blueprint grid", "dark trading terminal", "glass dashboard", "starfield",
                "abstract gradient motion"]

LIGHT = {"clinical ECG", "whiteboard sketch", "minimalist paper", "notebook doodles", "newspaper front page",
         "top-down desk with coffee and charts"}
SKETCH = {"whiteboard sketch", "chalkboard", "notebook doodles"}


def theme(background: str, palette: str) -> dict:
    p = PALETTES.get(palette) or PALETTES["navy and gold"]
    light = background in LIGHT
    t = dict(p["light" if light else "dark"])
    if background == "chalkboard":  # chalk on a dark board in the palette's tint
        t.update(bg_top=(28, 40, 34), bg_bottom=(34, 48, 40), ink=(236, 236, 228), muted=(170, 176, 166))
    if light:
        t["bg_top"] = t["bg_bottom"] = t["paper"]
    sketch = background in SKETCH
    t.update(stroke="sketch" if sketch else "motion", surface="light" if light else "dark",
             font="Caveat.ttf" if sketch else "Montserrat.ttf",
             bold=b"Bold" if sketch else b"ExtraBold", regular=b"Regular" if sketch else b"Medium",
             scale=1.3 if sketch else 1.0, background=background, palette=palette)
    return t


def font_name(background: str) -> str:
    return "Caveat" if background in SKETCH else "Montserrat"


def _gradient(W, H, top, bottom, diagonal=False):
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    steps = W + H if diagonal else H
    for i in range(0, steps, 2):
        k = i / steps
        c = tuple(int(a + (b - a) * k) for a, b in zip(top, bottom))
        if diagonal:
            d.line([(i, 0), (0, i)], fill=c, width=3)
        else:
            d.line([(0, i), (W, i)], fill=c, width=2)
    return img


def _paper(W, H, color):
    img = Image.new("RGB", (W, H), color)
    noise = Image.effect_noise((max(W // 2, 1), max(H // 2, 1)), 18).resize((W, H)).filter(ImageFilter.GaussianBlur(1))
    return Image.blend(img, Image.merge("RGB", (noise, noise, noise)), 0.05)


def _mix(a, b, k):
    return tuple(int(x + (y - x) * k) for x, y in zip(a, b))


def draw_background(name: str, W: int, H: int, t: dict, seed: int = 11) -> Image.Image:
    rng = random.Random(seed)
    s = min(W, H) / 1080
    top, bot = t["bg_top"], t["bg_bottom"]
    if name in LIGHT:
        img = _paper(W, H, t["paper"])
    elif name == "abstract gradient motion":
        img = _gradient(W, H, top, _mix(bot, t["accent2"], 0.25), diagonal=True)
    else:
        img = _gradient(W, H, top, bot)
    d = ImageDraw.Draw(img, "RGBA")
    grid = t["grid"]
    if name == "dark trading terminal":
        step = int(60 * s)
        for y in range(0, H, step):
            d.line([(0, y), (W, y)], fill=grid + (120,), width=1)
        for i in range(int(18 * H / 1920) + 6):  # faint ticker tape rows
            y = rng.randrange(H)
            x = rng.randrange(-200, W)
            for j in range(8):
                w = rng.randrange(30, 90) * s
                d.rectangle([x, y, x + w, y + 10 * s], fill=_mix(top, t["accent"], 0.18) + (255,))
                x += w + 25 * s
    elif name == "blueprint grid":
        for step, a in ((int(30 * s), 70), (int(150 * s), 150)):
            for x in range(0, W, step):
                d.line([(x, 0), (x, H)], fill=grid + (a,), width=1)
            for y in range(0, H, step):
                d.line([(0, y), (W, y)], fill=grid + (a,), width=1)
    elif name == "whiteboard sketch":
        for _ in range(6):  # faint erased marker smudges
            x, y = rng.randrange(W), rng.randrange(H)
            r = rng.randrange(80, 220) * s
            d.ellipse([x - r, y - r * 0.4, x + r, y + r * 0.4], fill=t["muted"] + (10,))
        d.rectangle([0, 0, W - 1, H - 1], outline=t["muted"] + (90,), width=int(10 * s))
    elif name == "chalkboard":
        dust = Image.effect_noise((W // 3, H // 3), 30).resize((W, H)).filter(ImageFilter.GaussianBlur(2))
        img = Image.blend(img, Image.merge("RGB", (dust, dust, dust)), 0.07)
        d = ImageDraw.Draw(img, "RGBA")
        d.rectangle([0, 0, W - 1, H - 1], outline=(110, 80, 50, 255), width=int(18 * s))
    elif name == "neon city at night":
        x = 0
        base = H
        while x < W:
            bw = rng.randrange(60, 160) * s
            bh = rng.randrange(int(H * 0.08), int(H * 0.3))
            d.rectangle([x, base - bh, x + bw, base], fill=_mix(top, (0, 0, 0), 0.4) + (255,))
            for wy in range(int(base - bh + 14 * s), base, int(26 * s)):
                for wx in range(int(x + 10 * s), int(x + bw - 10 * s), int(22 * s)):
                    if rng.random() < 0.3:
                        c = t["accent"] if rng.random() < 0.5 else t["accent2"]
                        d.rectangle([wx, wy, wx + 8 * s, wy + 10 * s], fill=c + (150,))
            x += bw + rng.randrange(4, 20) * s
        glow = Image.new("RGB", (W, H), t["accent"])
        mask = Image.linear_gradient("L").resize((W, H)).point(lambda v: int(v * 0.12))
        img = Image.composite(glow, img, mask)
        d = ImageDraw.Draw(img, "RGBA")
    elif name == "notebook doodles":
        step = int(56 * s)
        for y in range(int(140 * s), H, step):
            d.line([(0, y), (W, y)], fill=(150, 180, 220, 110), width=max(1, int(2 * s)))
        d.line([(int(110 * s), 0), (int(110 * s), H)], fill=(220, 90, 90, 140), width=max(1, int(3 * s)))
    elif name == "newspaper front page":
        d.rectangle([0, int(H * 0.025), W, int(H * 0.03)], fill=t["ink"] + (200,))
        d.rectangle([0, int(H * 0.965), W, int(H * 0.968)], fill=t["ink"] + (160,))
        cols = 4 if W < H else 6
        for i in range(1, cols):
            x = W * i / cols
            d.line([(x, int(H * 0.04)), (x, int(H * 0.96))], fill=t["muted"] + (50,), width=1)
        for _ in range(80):  # faint body text lines
            c = rng.randrange(cols)
            y = rng.randrange(int(H * 0.05), int(H * 0.95))
            x0 = W * c / cols + 12 * s
            d.line([(x0, y), (x0 + W / cols - 24 * s, y)], fill=t["muted"] + (28,), width=max(1, int(4 * s)))
    elif name == "glass dashboard":
        for _ in range(5):
            x, y = rng.randrange(-100, W), rng.randrange(-100, H)
            w, h = rng.randrange(200, 500) * s, rng.randrange(140, 380) * s
            d.rounded_rectangle([x, y, x + w, y + h], radius=int(28 * s), fill=t["ink"] + (14,),
                                outline=t["ink"] + (40,), width=max(1, int(2 * s)))
    elif name == "retro 8-bit chart":
        px = int(24 * s)
        for x in range(0, W, px):
            d.line([(x, 0), (x, H)], fill=grid + (60,), width=1)
        for y in range(0, H, px):
            d.line([(0, y), (W, y)], fill=grid + (60,), width=1)
        y = H * 0.8
        for x in range(0, W, px):
            y = min(H * 0.95, max(H * 0.55, y + rng.choice([-1, 0, 1]) * px))
            d.rectangle([x, y, x + px - 2, H], fill=_mix(top, t["accent"], 0.15) + (255,))
    elif name == "isometric 3D city":
        for _ in range(26):
            cx, cy = rng.randrange(W), rng.randrange(int(H * 0.45), H + 100)
            w = rng.randrange(40, 90) * s
            h = rng.randrange(40, 260) * s
            top_c = _mix(top, t["accent2"], 0.25)
            left_c, right_c = _mix(top, t["accent2"], 0.12), _mix(top, t["accent2"], 0.06)
            d.polygon([(cx, cy - h), (cx + w, cy - h - w / 2), (cx + 2 * w, cy - h), (cx + w, cy - h + w / 2)], fill=top_c + (255,))
            d.polygon([(cx, cy - h), (cx + w, cy - h + w / 2), (cx + w, cy + w / 2), (cx, cy)], fill=left_c + (255,))
            d.polygon([(cx + w, cy - h + w / 2), (cx + 2 * w, cy - h), (cx + 2 * w, cy), (cx + w, cy + w / 2)], fill=right_c + (255,))
    elif name == "starfield":
        for _ in range(int(500 * W * H / (1080 * 1920))):
            x, y = rng.randrange(W), rng.randrange(H)
            r = rng.choice([1, 1, 1, 2, 2, 3]) * s
            d.ellipse([x - r, y - r, x + r, y + r], fill=t["ink"] + (rng.randrange(60, 220),))
    elif name == "top-down desk with coffee and charts":
        img = Image.blend(img, Image.new("RGB", (W, H), (176, 138, 98)), 0.35)
        d = ImageDraw.Draw(img, "RGBA")
        for _ in range(3):  # sheets of paper
            x, y = rng.randrange(-100, W - 200), rng.randrange(-100, H - 200)
            d.rectangle([x, y, x + 420 * s, y + 560 * s], fill=(250, 248, 242, 230))
        cx, cy, r = W * 0.88, H * 0.1, 90 * s  # coffee cup from above
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(240, 240, 240, 255))
        d.ellipse([cx - r * 0.75, cy - r * 0.75, cx + r * 0.75, cy + r * 0.75], fill=(90, 56, 30, 255))
    elif name == "blurred cinematic stock footage":
        blobs = Image.new("RGB", (W // 4, H // 4), top)
        bd = ImageDraw.Draw(blobs)
        for _ in range(16):
            x, y, r = rng.randrange(W // 4), rng.randrange(H // 4), rng.randrange(10, 50)
            c = _mix(top, t["accent"] if rng.random() < 0.5 else t["accent2"], rng.uniform(0.2, 0.5))
            bd.ellipse([x - r, y - r, x + r, y + r], fill=c)
        img = blobs.filter(ImageFilter.GaussianBlur(12)).resize((W, H))
        d = ImageDraw.Draw(img, "RGBA")
    elif name == "abstract gradient motion":
        for _ in range(4):
            x, y, r = rng.randrange(W), rng.randrange(H), rng.randrange(200, 500) * s
            d.ellipse([x - r, y - r, x + r, y + r], fill=t["accent"] + (14,))
    elif name == "split-screen comparison board":
        if W > H:
            d.rectangle([W // 2, 0, W, H], fill=_mix(bot, t["accent2"], 0.08) + (255,))
            d.line([(W // 2, 0), (W // 2, H)], fill=t["accent"] + (160,), width=int(4 * s))
        else:
            d.rectangle([0, H // 2, W, H], fill=_mix(bot, t["accent2"], 0.08) + (255,))
            d.line([(0, H // 2), (W, H // 2)], fill=t["accent"] + (160,), width=int(4 * s))
    elif name == "clinical ECG":  # soft mint paper, ECG-paper grid, one faint heartbeat trace
        img = _gradient(W, H, t["paper"], _mix(t["paper"], t["accent"], 0.07))
        d = ImageDraw.Draw(img, "RGBA")
        for step, a in ((int(27 * s), 60), (int(135 * s), 120)):
            for x in range(0, W, step):
                d.line([(x, 0), (x, H)], fill=grid + (a,), width=1)
            for y in range(0, H, step):
                d.line([(0, y), (W, y)], fill=grid + (a,), width=1)
        base = int(H * 0.9)
        beat = [(0, 0), (0.30, 0), (0.34, -0.06), (0.38, 0), (0.42, 0.05), (0.45, -0.55),
                (0.48, 0.22), (0.51, 0), (0.60, -0.1), (0.68, 0), (1.0, 0)]
        period = int(420 * s)
        amp = int(110 * s)
        pts = []
        for x0 in range(-period, W + period, period):
            pts += [(x0 + fx * period, base + fy * amp) for fx, fy in beat]
        d.line(pts, fill=t["accent"] + (70,), width=max(2, int(4 * s)), joint="curve")
        cx, cy, r = int(W * 0.86), int(H * 0.16), int(70 * s)  # faint medical cross
        d.rectangle([cx - r // 3, cy - r, cx + r // 3, cy + r], fill=t["accent"] + (22,))
        d.rectangle([cx - r, cy - r // 3, cx + r, cy + r // 3], fill=t["accent"] + (22,))
    # soft vignette on dark themes
    if name not in LIGHT:
        vig = Image.radial_gradient("L").resize((W, H)).point(lambda v: int(v * 0.35))
        img = Image.composite(Image.new("RGB", (W, H), (0, 0, 0)), img, vig)
    return img.convert("RGB")


def all_combos_render_ok() -> bool:  # used by tests
    for name in [*LIGHT, *SKETCH, "dark trading terminal"]:
        draw_background(name, 108, 192, theme(name, "navy and gold"))
    return True


__all__ = ["PALETTES", "theme", "draw_background", "font_name", "math"]
