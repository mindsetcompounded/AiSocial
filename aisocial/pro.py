"""The professional look for Mindset Compounded (Andy 2026-12-13): options sellers expect a
professional, institutional feel, not a cartoon. Same motion and depth, drawn like a trading desk's
screens: glass panels with soft shadows, extruded 3D bars, real photo scenes with a caption bar
instead of stick figures, and no confetti, mascots or cartoon props.

Also the trade ticket: the example's numbers pinned in the top-right corner while the narrator walks
through it ("Stock $100, Strike $95, Premium $0.57, 7 DTE"), so viewers don't have to remember them.
"""
from __future__ import annotations

import math
import re

from PIL import Image, ImageDraw, ImageFilter


def enabled(cfg: dict | None) -> bool:
    return ((cfg or {}).get("animation") or {}).get("style") == "pro"


def _ease(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


# ---------- the trade ticket ----------

def parse_row(row: str) -> tuple[str, str] | None:
    """'Strike: $95' -> ('Strike', '$95'). Rows without a label and a value are ignored."""
    if ":" not in row:
        return None
    label, value = row.rsplit(":", 1)
    label, value = label.strip(), value.strip()
    return (label[:14], value[:12]) if label and value else None


def tickets(scene_rows: list[list[str]], max_rows: int = 4) -> list[tuple[list[tuple[str, str]], set[str]]]:
    """Per scene: (rows on the ticket, labels new or changed in that scene). Numbers carry forward
    until a scene changes them, rows keep their place (a changed value updates in place), and when
    there are too many, the oldest rows the scene doesn't mention drop off. An empty scene list keeps
    the ticket as it was."""
    state: dict[str, str] = {}
    out = []
    for rows in scene_rows:
        new, said = set(), set()
        for r in rows or []:
            p = parse_row(r)
            if not p:
                continue
            label, value = p
            old = next((k for k in state if k.lower() == label.lower()), None)
            if old is None:
                state[label] = value
                new.add(label)
                said.add(label)
            else:
                if state[old] != value:
                    state[old] = value
                    new.add(old)
                said.add(old)
        for k in list(state):
            if len(state) <= max_rows:
                break
            if k not in said:
                del state[k]
        while len(state) > max_rows:  # the scene itself lists too many: keep its last ones
            del state[next(iter(state))]
        out.append((list(state.items()), new))
    return out


def ticket_box(W: int, H: int, rows: int) -> tuple[int, int, int, int]:
    s = min(W, H) / 1080
    portrait = H > W
    k = 1.2 if portrait else 1.0  # bigger on a phone
    w = int((440 if portrait else 400) * s)
    x1 = W - int(36 * s)
    y0 = int(H * (0.105 if portrait else 0.10))
    h = int((64 + 52 * rows) * s * k)
    return x1 - w, y0, x1, y0 + h


def draw_ticket(img: Image.Image, rows: list[tuple[str, str]], new: set[str], t: float, th: dict,
                font_fn, first: bool = False) -> int:
    """Draws the ticket; returns its bottom edge (0 when there is none). New or changed rows slide in
    and glow gold for a moment; the card itself fades in only when it first appears."""
    if not rows:
        return 0
    W, H = img.size
    s = min(W, H) / 1080
    x0, y0, x1, y1 = ticket_box(W, H, len(rows))
    z = 1.2 if H > W else 1.0
    k = _ease(t / 0.35) if first else 1.0
    glass(img, (x0, y0, x1, y1), th, s, k)
    d = ImageDraw.Draw(img)
    ink, muted, accent = th["ink"], th["muted"], th["accent"]
    fh = font_fn(int(24 * s * z), True)
    d.text((x0 + 26 * s, y0 + 22 * s * z), "THE TRADE", font=fh, fill=accent, anchor="lm")
    d.line([(x0 + 26 * s, y0 + 42 * s * z), (x1 - 26 * s, y0 + 42 * s * z)], fill=_mix(muted, th["bg_top"], 0.5),
           width=max(1, int(2 * s)))
    fl, fv = font_fn(int(30 * s * z), False), font_fn(int(34 * s * z), True)
    for i, (label, value) in enumerate(rows):
        cy = y0 + (64 + 52 * i + 22) * s * z
        fresh = label in new
        r = _ease((t - 0.15 - 0.12 * i) / 0.45) if fresh else 1.0
        if r <= 0:
            continue
        dx = (1 - r) * 40 * s
        if fresh and t < 1.6:  # a gold highlight that fades: this number just changed
            a = int(90 * (1 - min(max((t - 0.6) / 1.0, 0), 1)) * r)
            hl = Image.new("RGBA", img.size, (0, 0, 0, 0))
            ImageDraw.Draw(hl).rounded_rectangle([x0 + 10 * s, cy - 22 * s * z, x1 - 10 * s, cy + 22 * s * z],
                                                 radius=int(10 * s), fill=accent + (a,))
            img.paste(hl, (0, 0), hl)
            d = ImageDraw.Draw(img)
        lc = _mix(muted, th["bg_top"], 1 - r)
        vc = _mix(accent if fresh else ink, th["bg_top"], 1 - r)
        d.text((x0 + 26 * s + dx, cy), label, font=fl, fill=lc, anchor="lm")
        d.text((x1 - 26 * s + dx, cy), value, font=fv, fill=vc, anchor="rm")
    return y1


def _mix(a, b, k):
    k = min(max(k, 0.0), 1.0)
    return tuple(int(x + (y - x) * k) for x, y in zip(a, b))


# ---------- panels ----------

def glass(img: Image.Image, box, th: dict, s: float, k: float = 1.0, accent_edge: bool = True) -> None:
    """A glass panel: soft drop shadow (depth), translucent fill with a faint top sheen, a hairline
    border and a thin accent rule along the top edge."""
    if k <= 0.02:
        return
    x0, y0, x1, y1 = [int(v) for v in box]
    W, H = img.size
    light = th.get("surface") == "light"
    r = int(22 * s)
    # shadow, drawn at quarter size and blurred
    sh = Image.new("L", (W // 4 + 1, H // 4 + 1), 0)
    off = 14 * s
    ImageDraw.Draw(sh).rounded_rectangle([x0 / 4, (y0 + off) / 4, x1 / 4, (y1 + off) / 4], radius=r // 4,
                                         fill=int((60 if light else 150) * k))
    sh = sh.filter(ImageFilter.GaussianBlur(max(2, 22 * s / 4))).resize((W, H), Image.BILINEAR)
    img.paste(Image.new("RGB", (W, H), (0, 0, 0) if not light else (40, 60, 60)), (0, 0), sh)
    layer = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    base = (255, 255, 255) if light else (8, 14, 30)
    ld.rounded_rectangle([0, 0, x1 - x0 - 1, y1 - y0 - 1], radius=r, fill=base + (int((215 if light else 200) * k),))
    # sheen: lighter at the top
    sheen = Image.new("L", (1, max(2, y1 - y0)))
    for y in range(sheen.height):
        sheen.putpixel((0, y), int(28 * k * max(0.0, 1 - y / (sheen.height * 0.45))))
    sheen = sheen.resize(layer.size)
    mask = Image.new("L", layer.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, layer.width - 1, layer.height - 1], radius=r, fill=255)
    from PIL import ImageChops
    layer.paste(Image.new("RGBA", layer.size, (255, 255, 255, 255)), (0, 0), ImageChops.multiply(sheen, mask))
    edge = th["muted"] if not light else _mix(th["ink"], (255, 255, 255), 0.7)
    ld.rounded_rectangle([0, 0, x1 - x0 - 1, y1 - y0 - 1], radius=r, outline=edge + (int(110 * k),),
                         width=max(1, int(2 * s)))
    if accent_edge:
        ld.line([(r, 1), (x1 - x0 - r, 1)], fill=th["accent"] + (int(255 * k),), width=max(2, int(4 * s)))
    img.paste(layer, (x0, y0), layer)


def bar3d(img: Image.Image, box, col, s: float, depth: float = 18) -> None:
    """An extruded bar: front face with a vertical gradient, a lighter top face and a darker side,
    seen slightly from the right and above."""
    x0, y0, x1, y1 = box
    if y1 - y0 < 1:
        return
    dp = depth * s
    d = ImageDraw.Draw(img)
    top = _mix(col, (255, 255, 255), 0.35)
    side = _mix(col, (0, 0, 0), 0.4)
    d.polygon([(x1, y0), (x1 + dp, y0 - dp * 0.6), (x1 + dp, y1 - dp * 0.6), (x1, y1)], fill=side)
    d.polygon([(x0, y0), (x0 + dp, y0 - dp * 0.6), (x1 + dp, y0 - dp * 0.6), (x1, y0)], fill=top)
    h = int(y1 - y0)
    grad = Image.new("RGB", (1, max(h, 1)))
    for y in range(grad.height):
        grad.putpixel((0, y), _mix(_mix(col, (255, 255, 255), 0.12), _mix(col, (0, 0, 0), 0.18), y / max(h, 1)))
    img.paste(grad.resize((max(1, int(x1 - x0)), max(h, 1))), (int(x0), int(y0)))


def caption_bar(img: Image.Image, text: str, t: float, th: dict, font_fn, wrap_fn, y_frac: float = 0.42,
                kicker: str = "") -> None:
    """Photo scenes: the line's key words on a glass bar with a gold rule, sliding in from the left."""
    if not text.strip():
        return
    W, H = img.size
    s = min(W, H) / 1080
    k = _ease((t - 0.15) / 0.5)
    if k <= 0:
        return
    d = ImageDraw.Draw(img)
    portrait = H > W
    maxw = int(W * (0.80 if portrait else 0.55))
    f = font_fn(int((70 if portrait else 64) * s), True)
    lines = wrap_fn(d, text, f, maxw)
    while len(lines) > 3 and f.size > 40 * s:
        f = font_fn(int(f.size * 0.88), True)
        lines = wrap_fn(d, text, f, maxw)
    lh = int(f.size * 1.18)
    fk = font_fn(int(26 * s), True)
    kh = int(46 * s) if kicker else 0
    bw = max(d.textlength(l, font=f) for l in lines) + 90 * s
    bh = len(lines) * lh + kh + 56 * s
    x0 = int(W * (0.06 if portrait else 0.06)) - int((1 - k) * 60 * s)
    y0 = int(H * y_frac - bh / 2)
    glass(img, (x0, y0, x0 + bw, y0 + bh), th, s, k, accent_edge=False)
    d = ImageDraw.Draw(img)
    d.rectangle([x0, y0 + 16 * s, x0 + 8 * s, y0 + bh - 16 * s], fill=th["accent"])
    y = y0 + 28 * s
    if kicker:
        d.text((x0 + 44 * s, y), kicker.upper(), font=fk, fill=th["accent"], anchor="lt")
        y += kh
    for i, line in enumerate(lines):
        r = _ease((t - 0.25 - 0.08 * i) / 0.4)
        d.text((x0 + 44 * s, y + i * lh), line, font=f, fill=_mix(th["ink"], th["bg_top"], 1 - r), anchor="lt")


def story_text(v, scene) -> str:
    """What a photo scene shows on its bar: the headline, else the speech bubble, else the voiceover's
    first sentence (trimmed)."""
    if (v.headline or "").strip():
        return v.headline.strip()
    spec = getattr(v, "story", None)
    for a in getattr(spec, "cast", None) or []:
        if (a.say or "").strip():
            return a.say.strip()
    said = (getattr(scene, "voiceover", "") or "").strip()
    first = re.split(r"(?<=[.!?])\s", said)[0]
    words = first.split()
    return " ".join(words[:8]) + ("..." if len(words) > 8 else "")


def light_sweep(img: Image.Image, t: float, period: float = 5.0) -> None:
    """A faint diagonal light sweep across the frame now and then (a premium broadcast touch)."""
    W, H = img.size
    ph = (t % period) / 1.4
    if ph > 1:
        return
    band = Image.new("L", (W // 8 + 1, H // 8 + 1), 0)
    bd = ImageDraw.Draw(band)
    cx = -W / 8 * 0.3 + ph * W / 8 * 1.6
    w = W / 8 * 0.12
    bd.polygon([(cx, 0), (cx + w, 0), (cx + w - H / 8 * 0.4, H / 8), (cx - H / 8 * 0.4, H / 8)],
               fill=int(26 * math.sin(math.pi * ph)))
    band = band.filter(ImageFilter.GaussianBlur(3)).resize((W, H), Image.BILINEAR)
    img.paste(Image.new("RGB", (W, H), (255, 255, 255)), (0, 0), band)
