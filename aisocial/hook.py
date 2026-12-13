"""The first frame of a Short: a bold visual hook that makes sense with the sound off.

A YouTube Shorts study Andy shared (2026-12-13) found the first frame decides the scroll: open on
the big number or a striking photo, not a plain title card. So frame one of every Short (Mindset
Compounded and Health Compounded) is fully drawn from the first frame, one of:

- number: a short punchy line over one big number in the accent colour (on a glass panel for the
  professional look, a glowing card for the 2D look) with a small label, over the topic photo;
- photo: no number fits, so the topic photo comes through brighter (less tint) with a short punchy
  line in big type on a scrim.

The number must be one the clip itself shows (its visuals, worked-example ticket or hook line), so
the first frame never promises something the Short doesn't pay off. The voice still says the full
hook line; the screen carries the short version.

Settings: shorts.first_frame in the channel config (see config/channel.yaml).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable

from PIL import Image, ImageDraw, ImageFilter

DEFAULTS = {
    "enabled": True,      # false = the old title card with the hook line
    "max_words": 7,       # a longer hook_text (or hook line) falls back to the hook line, fitted smaller
    "photo_tint": 0.30,   # dark looks: channel colour over the hook photo (scenes use photos.tint, 0.58)
    "photo_tint_light": 0.42,  # light looks (Health's mint); scenes use photos.tint_light, 0.74
}

# A number worth showing: money, a percentage, a multiple, a ratio or a plain number with 2+ digits
NUM = re.compile(r"(?<![\w.])(?:[$£€]\s?\d[\d,]*(?:\.\d+)?\s?[kKmMbB]?|\d[\d,]*(?:\.\d+)?\s?(?:%|x\b|/\d+)"
                 r"|\d{2,}(?:[.,]\d+)?)")


def settings(cfg: dict | None) -> dict | None:
    s = {**DEFAULTS, **(((cfg or {}).get("shorts") or {}).get("first_frame") or {})}
    return s if s.get("enabled", True) else None


@dataclass
class Card:
    text: str    # the punchy line on screen
    number: str  # '' = photo variant
    label: str   # small caps under the number, or ''


def _digits(s: str) -> str:
    """'$3.20' -> '3.20', '1,250' -> '1250': for checking that a number is really in the clip."""
    return re.sub(r"[^\d.]", "", s.replace(",", "")).strip(".")


def in_clip(number: str, corpus: str) -> bool:
    key = _digits(number)
    if not key:
        return False
    for m in NUM.finditer(corpus.replace(",", "")):
        if _digits(m.group(0)) == key:
            return True
    return bool(re.search(rf"(?<![\d.]){re.escape(key)}(?![\d]|\.\d)", corpus.replace(",", "")))


def first_number(text: str) -> str:
    """The most showable number in text: money, % or x first, then plain numbers (not years)."""
    found = [m.group(0).strip() for m in NUM.finditer(text or "")]
    found = [f for f in found if not re.fullmatch(r"(19|20)\d\d", f)]
    strong = [f for f in found if re.search(r"[$£€%x/]", f)]
    return (strong or found or [""])[0]


def words(s: str) -> int:
    return len((s or "").split())


def plan(hook_line: str, corpus: str, hook_text: str = "", hook_number: str = "", hook_label: str = "",
         fallbacks: Iterable[tuple[str, str]] = (), max_words: int = 7) -> Card:
    """What frame one shows. hook_text/number/label come from the script (may be ''); corpus is
    everything the clip shows or says; fallbacks are (number, label) pairs from the clip's own stat
    cards and ticket, best first, used only when the script left the first-frame fields empty."""
    hook_line = (hook_line or "").strip()
    text = (hook_text or "").strip()
    chosen = bool(text)  # the script filled the first-frame fields: '' number means "show the photo"
    if not text or words(text) > max_words:
        text = hook_line
    corpus = f"{corpus} {hook_line} {text}"
    number, label = (hook_number or "").strip(), (hook_label or "").strip()
    if number and not in_clip(number, corpus):  # never a number the Short doesn't show
        number, label = "", ""
    if not number:
        n = first_number(text) or first_number(hook_line)
        if n:
            number, label = n, ""
    if not number and not chosen:  # older scripts: borrow the clip's own stat card or ticket number
        for n, lab in fallbacks:
            n = (n or "").strip()
            if n and len(n) <= 9 and _digits(n) and in_clip(n, corpus):
                number, label = n, (lab or "").strip()
                break
    if words(label) > 4:
        label = " ".join(label.split()[:4])
    return Card(text=text.rstrip(".") if words(text) <= max_words else text, number=number, label=label)


def options_card(pkg: Any, clip: Any, max_words: int = 7) -> Card:
    """Frame one of an options-channel Short (package.Clip)."""
    scenes = [pkg.scenes[i] for i in range(clip.first_scene, clip.last_scene + 1) if 0 <= i < len(pkg.scenes)]
    corpus, fallbacks = [], []
    for sc in scenes:
        v = sc.visual
        corpus += [sc.on_screen_text, v.headline, v.value, v.note, *v.items, *[c for r in v.rows for c in r],
                   *getattr(sc, "ticket", [])]
        if v.kind == "stat" and v.value:
            fallbacks.append((v.value, v.items[0] if v.items else v.headline))
    for sc in scenes:  # then the worked example's numbers, e.g. 'Premium: $3.20'
        for row in getattr(sc, "ticket", []):
            if ":" in row:
                lab, val = row.split(":", 1)
                fallbacks.append((val.strip(), lab.strip()))
    return plan(clip.hook_line, " ".join(corpus), getattr(clip, "hook_text", ""),
                getattr(clip, "hook_number", ""), getattr(clip, "hook_label", ""), fallbacks, max_words)


def health_card(script: Any, max_words: int = 7) -> Card:
    """Frame one of a Health Compounded Short (health.HealthScript)."""
    corpus, fallbacks = [], []
    for sc in script.scenes:
        v = sc.visual
        corpus += [sc.on_screen_text, v.headline, v.value, v.note, *v.items]
        if v.kind == "stat" and v.value:
            fallbacks.append((v.value, v.headline or (v.items[0] if v.items else "")))
    return plan(script.hook, " ".join(corpus), getattr(script, "hook_text", ""),
                getattr(script, "hook_number", ""), getattr(script, "hook_label", ""), fallbacks, max_words)


def visual(base: Any, card: Card) -> Any:
    """A copy of a title visual that the renderer draws as the hook (kind 'hook')."""
    return base.model_copy(update={"kind": "hook", "headline": card.text, "value": card.number,
                                   "items": [card.label] if card.label else [], "note": ""})


def photo_settings(p: dict | None, cfg: dict | None) -> dict | None:
    """Photo settings for the hook's backdrop: less tint, so the photo is the striking part."""
    s = settings(cfg)
    if p is None or s is None:
        return p
    return {**p, "tint": float(s["photo_tint"]), "tint_light": float(s["photo_tint_light"])}


# ---------- drawing ----------

def _scrim(img: Image.Image, box, light: bool, s: float) -> None:
    """A soft dark (or light) band behind big text so it reads over a bright photo."""
    W, H = img.size
    x0, y0, x1, y1 = box
    m = Image.new("L", (W // 4 + 1, H // 4 + 1), 0)
    ImageDraw.Draw(m).rounded_rectangle([x0 / 4, y0 / 4, x1 / 4, y1 / 4], radius=int(30 * s / 4),
                                        fill=205 if light else 175)
    m = m.filter(ImageFilter.GaussianBlur(max(2, 40 * s / 4))).resize((W, H), Image.BILINEAR)
    img.paste(Image.new("RGB", (W, H), (250, 252, 250) if light else (4, 8, 20)), (0, 0), m)


def draw(r: Any, img: Image.Image, v: Any, t: float) -> None:
    """Draws the hook into img for motion.Renderer r. Everything is on screen at t = 0; after that
    only an accent underline sweeps in and the number gives one small pulse."""
    from .motion import ease, fit_font, font, wrap

    d = ImageDraw.Draw(img)
    th, s, W = r.t, r.s, r.W
    light = th.get("surface") == "light"
    ink, accent = th["ink"], th["accent"]
    text, number = (v.headline or "").strip(), (v.value or "").strip()
    label = (v.items[0] if v.items else "").strip()
    top, bottom = r.top, r.bottom
    r.cue(0.0)
    if number:
        tw_max = int(W * 0.80)
        ft = fit_font(d, th, text, tw_max, 3, int(84 * s), min_size=int(52 * s)) if text else None
        tl = wrap(d, text, ft, tw_max) if text else []
        tlh = int(ft.size * 1.12) if ft else 0
        fn = fit_font(d, th, number + "0", int(W * 0.76), 1, int(380 * s), min_size=int(120 * s))
        fl = font(th, int(38 * s)) if label else None
        gap = int(46 * s)
        nh = int(fn.size * 0.82)
        block = len(tl) * tlh + (gap if tl else 0) + nh + ((int(30 * s) + fl.size) if fl else 0)
        pad = int(54 * s)
        y0 = max(top + pad // 2, (top + bottom) // 2 - block // 2 - int(10 * s))
        box = (W * 0.06, y0 - pad, W * 0.94, y0 + block + pad)
        if r.pro:
            from .pro import glass
            glass(img, box, th, s, 1.0)
        else:
            from .cartoon import glow_card
            glow_card(img, box, accent, 1.0, s, light=light)
        d = ImageDraw.Draw(img)
        for i, line in enumerate(tl):
            d.text((W // 2, y0 + i * tlh), line, font=ft, fill=ink, anchor="mt")
        ny = y0 + len(tl) * tlh + (gap if tl else 0)
        pulse = 1.0 + 0.05 * max(0.0, 1 - abs((t - 0.6) / 0.25))  # one small beat as the voice lands
        if pulse > 1.001:
            fp = font(th, int(fn.size * pulse / th.get("scale", 1.0)))
            d.text((W // 2, ny + nh // 2), number, font=fp, fill=accent, anchor="mm")
        else:
            d.text((W // 2, ny + nh // 2), number, font=fn, fill=accent, anchor="mm")
        if fl:
            lab = " ".join(label.upper())  # spaced caps
            lab = label.upper() if d.textlength(lab, font=fl) > W * 0.8 else lab
            d.text((W // 2, ny + nh + int(30 * s)), lab, font=fl, fill=th["muted"] if not light else ink, anchor="mt")
        uw = W * 0.22
        uy = box[3] - int(22 * s)
        r.stroke(d, [(W / 2 - uw / 2, uy), (W / 2 + uw / 2, uy)], accent, 8 * s, progress=ease((t - 0.3) / 0.6))
        return
    # photo variant: the line in big type on a scrim, the photo bright around it
    tw_max = int(W * 0.86)
    f = fit_font(d, th, text, tw_max, 4, int(150 * s), min_size=int(64 * s))
    lines = wrap(d, text, f, tw_max)
    lh = int(f.size * 1.1)
    y0 = (top + bottom) // 2 - len(lines) * lh // 2
    pad = int(50 * s)
    _scrim(img, (W * 0.04, y0 - pad, W * 0.96, y0 + len(lines) * lh + pad), light, s)
    d = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        col = accent if i == len(lines) - 1 and len(lines) > 1 else ink
        if not light:  # a thin dark edge keeps white type crisp on any photo
            d.text((W // 2, y0 + i * lh), line, font=f, fill=col, anchor="mt", stroke_width=max(1, int(3 * s)),
                   stroke_fill=(4, 8, 20))
        else:
            d.text((W // 2, y0 + i * lh), line, font=f, fill=col, anchor="mt")
    uw = W * 0.3
    uy = y0 + len(lines) * lh + int(24 * s)
    r.stroke(d, [(W / 2 - uw / 2, uy), (W / 2 + uw / 2, uy - 6 * s)], accent, 10 * s,
             progress=ease((t - 0.3) / 0.6))
