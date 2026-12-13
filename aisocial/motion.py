"""Render scene visuals locally, frame by frame, in two looks:

- "motion": cinematic motion graphics (dark navy, gold accent, animated charts/numbers)
- "sketch": pencil-drawn storytelling (paper, graphite strokes that draw themselves)

No footage or network needed. Frames are piped straight into ffmpeg.
"""
from __future__ import annotations

import math
import random
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import brand
from .dedupe import similar
from .script import Scene, Visual

FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"
FPS = 30

THEMES = {
    "motion": {
        "bg_top": (8, 18, 38), "bg_bottom": (18, 40, 72),
        "ink": (240, 244, 250), "muted": (150, 170, 200),
        "accent": (232, 185, 70), "accent2": (64, 196, 200), "grid": (40, 62, 98),
        "font": "Montserrat.ttf", "bold": b"ExtraBold", "regular": b"Medium", "scale": 1.0,
    },
    "sketch": {
        "paper": (243, 238, 226),
        "ink": (48, 48, 52), "muted": (110, 108, 104),
        "accent": (196, 72, 52), "accent2": (52, 96, 160), "grid": (200, 194, 180),
        "font": "Caveat.ttf", "bold": b"Bold", "regular": b"Regular", "scale": 1.3,
    },
}


# ---------- helpers ----------

def ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def ease_in_out(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 3 * t * t - 2 * t * t * t


_font_cache: dict = {}


def font(theme: dict, size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    size = int(size * theme.get("scale", 1.0))
    key = (theme["font"], size, bold)
    if key not in _font_cache:
        f = ImageFont.truetype(str(FONTS / theme["font"]), size)
        try:
            f.set_variation_by_name(theme["bold"] if bold else theme["regular"])
        except (OSError, ValueError):
            pass
        _font_cache[key] = f
    return _font_cache[key]


def wrap(draw: ImageDraw.ImageDraw, text: str, fnt, max_w: int) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        test = f"{cur} {word}".strip()
        if draw.textlength(test, font=fnt) <= max_w or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def fit_font(draw, theme, text, max_w, max_lines, start, bold=True, min_size=40):
    size = start
    while size > min_size:
        if size * theme.get("scale", 1.0) < min_size:
            break
        f = font(theme, size, bold)
        lines = wrap(draw, text, f, max_w)
        if len(lines) <= max_lines and all(draw.textlength(l, font=f) <= max_w for l in lines):
            return f
        size -= 6
    return font(theme, min_size, bold)


def parse_number(value: str):
    """'37.8x' -> (prefix '', 37.8, suffix 'x', decimals 1). None if no number."""
    m = re.search(r"-?\d[\d,]*\.?\d*", value)
    if not m or re.search(r"\d\s*[-–]\s*\d", value):  # ranges like 3-8% don't count up
        return None
    num = m.group(0)
    decimals = len(num.split(".")[1]) if "." in num else 0
    return value[:m.start()], float(num.replace(",", "")), value[m.end():], decimals


DENSE = {"tree", "table", "payoff", "myth_fact"}  # visuals that need the most height (2D style: compact guide)
HOOK_INDEX = 99  # scene index of a Short's hook card: shown in full on the very first frame

# ---------- base renderer ----------

class Renderer:
    def __init__(self, style: str, width: int, height: int, seed: int = 7, watermark: str = "",
                 look: dict | None = None, editorial: bool = False, animation: dict | None = None,
                 channel: str = "finance", pro: bool = False):
        """look: a theme from looks.theme() (background + palette). Overrides `style`.

        editorial: the options channel's design system (viewer feedback, 2026-12-11): three text
        levels (headline 100%, support 65%, footnote 40%), no pill badge, one idea revealed at a
        time with something new on screen every few seconds, and the active element highlighted.
        Visuals keep clear of the Shorts caption band and the app's buttons.

        animation: the free 2D style (cartoon.settings()): a cartoon guide and props on a stage strip
        above the captions, popping shapes and pop-in text. None = off."""
        self.watermark = watermark
        self.editorial = editorial
        self.look = look
        self.style = look["stroke"] if look else style
        self.t = look or THEMES[style]
        self.W, self.H = width, height
        self.s = min(width, height) / 1080  # scale factor vs. the 1080-wide portrait design
        self.rng = random.Random(seed)
        self.bg = self._background()
        # Visuals live in the top ~68%; captions sit below.
        self.top = int(height * 0.12) if height > width else int(height * 0.11)
        self.bottom = int(height * 0.68) if height > width else int(height * 0.78)
        if editorial and height > width:  # captions sit at ~64-70% of the height, the app's UI below
            self.top, self.bottom = int(height * 0.115), int(height * 0.585)
        self.base_top, self.base_bottom = self.top, self.bottom
        self.cast = None
        self.anim = animation or {}
        self.progress: dict[int, tuple[int, int]] = {}  # scene index -> (n, of) for the progress pill
        self.no_fade: set[int] = {HOOK_INDEX}  # scenes shown from frame one (hook card, a long video's cold open)
        self.stage = None  # story scenes (aisocial/story.py), made on first use
        self.photos: dict = {}  # scene index -> photos.Backdrop: topic photos behind the scene
        # Professional look (aisocial/pro.py): glass panels, 3D bars, photo scenes instead of stick
        # figures, no cartoon cast; plus the trade ticket pinned top-right
        self.pro = pro
        self.tickets: dict = {}  # scene index -> (rows, new labels, first appearance?)
        if animation:
            from .cartoon import Cast
            self.cast = Cast(width, height, self.t, channel=channel)
            if height > width:  # leave the stage strip (~48-63%) to the guide and its prop
                self.bottom = int(height * 0.47)
        # Type scale: headline, support, footnote (100 / 65 / 40)
        self.TH, self.TS, self.TF = int(100 * self.s), int(65 * self.s), int(40 * self.s)
        self.base_TH = self.TH
        self.cues: dict[int, set[float]] = {}  # scene index -> times something new appears (for SFX)
        self._idx = 0
        self.particles = [(self.rng.random(), self.rng.random(), self.rng.uniform(2, 5),
                           self.rng.uniform(0.005, 0.02)) for _ in range(40)]

    def _background(self) -> Image.Image:
        W, H, t = self.W, self.H, self.t
        if self.look:
            from .looks import draw_background
            return draw_background(self.look["background"], W, H, self.look)
        if self.style == "motion":
            img = Image.new("RGB", (W, H))
            d = ImageDraw.Draw(img)
            for y in range(H):
                k = y / H
                c = tuple(int(a + (b - a) * k) for a, b in zip(t["bg_top"], t["bg_bottom"]))
                d.line([(0, y), (W, y)], fill=c)
            step = int(90 * W / 1080)
            for x in range(0, W, step):
                d.line([(x, 0), (x, H)], fill=t["grid"], width=1)
            for y in range(0, H, step):
                d.line([(0, y), (W, y)], fill=t["grid"], width=1)
            # soften grid + vignette
            img = Image.blend(Image.new("RGB", (W, H), t["bg_top"]), img, 0.85)
            return img
        # paper: base colour + fibre noise + soft vignette
        img = Image.new("RGB", (W, H), t["paper"])
        noise = Image.effect_noise((W // 2, H // 2), 18).resize((W, H)).filter(ImageFilter.GaussianBlur(1))
        img = Image.blend(img, Image.merge("RGB", (noise, noise, noise)), 0.06)
        d = ImageDraw.Draw(img)
        rng = random.Random(3)
        for _ in range(250):  # faint fibres
            x, y = rng.randrange(W), rng.randrange(H)
            L = rng.randrange(10, 40)
            a = rng.uniform(0, math.pi)
            d.line([(x, y), (x + L * math.cos(a), y + L * math.sin(a))], fill=(228, 222, 208), width=1)
        return img

    # Drawing primitives that change with the style.
    def stroke(self, d: ImageDraw.ImageDraw, pts, color, width, progress=1.0, seed=0):
        """Polyline revealed up to `progress` (0..1). Sketch style adds pencil jitter."""
        if progress <= 0 or len(pts) < 2:
            return
        seglens = [math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
        total = sum(seglens) or 1
        target = total * min(progress, 1.0)
        out, acc = [pts[0]], 0.0
        for i, L in enumerate(seglens):
            if acc + L <= target:
                out.append(pts[i + 1])
                acc += L
            else:
                k = (target - acc) / L if L else 0
                out.append((pts[i][0] + (pts[i + 1][0] - pts[i][0]) * k,
                            pts[i][1] + (pts[i + 1][1] - pts[i][1]) * k))
                break
        if self.style == "sketch":
            rng = random.Random(seed)
            for p in range(2):  # two graphite passes, slightly offset
                jit = [(x + rng.uniform(-1.6, 1.6) * self.s, y + rng.uniform(-1.6, 1.6) * self.s)
                       for x, y in _densify(out, 14 * self.s)]
                d.line(jit, fill=color, width=max(1, int(width * (0.8 if p else 1))), joint="curve")
        else:
            d.line(out, fill=color, width=int(width), joint="curve")

    def text(self, img, d, xy, txt, fnt, color, reveal=1.0, anchor="la"):
        """Text that fades/slides in (motion) or is 'written' left to right (sketch)."""
        if reveal <= 0:
            return
        bbox = d.textbbox(xy, txt, font=fnt, anchor=anchor)
        pad = int(30 * self.s)
        x0, y0 = int(bbox[0]) - pad, int(bbox[1]) - pad
        w, h = int(bbox[2] - bbox[0]) + 2 * pad, int(bbox[3] - bbox[1]) + 2 * pad
        if reveal >= 1:
            d.text(xy, txt, font=fnt, fill=color, anchor=anchor)
            return
        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        local = (xy[0] - x0, xy[1] - y0)
        if self.style == "sketch":
            # "written" left to right
            ImageDraw.Draw(layer).text(local, txt, font=fnt, fill=color, anchor=anchor)
            cut = pad + int((bbox[2] - bbox[0]) * reveal)
            ImageDraw.Draw(layer).rectangle([cut, 0, w, h], fill=(0, 0, 0, 0))
            img.paste(layer, (x0, y0), layer)
        elif self.cast is not None:
            # pop: scale up from 60% with an overshoot, around the text's own anchor point
            from .cartoon import back
            r = ease(reveal)
            k = 0.6 + 0.4 * back(reveal)
            ImageDraw.Draw(layer).text(local, txt, font=fnt, fill=color + (int(255 * r),), anchor=anchor)
            nw, nh = max(1, int(w * k)), max(1, int(h * k))
            small = layer.resize((nw, nh), Image.BILINEAR)
            ax, ay = local
            img.paste(small, (int(xy[0] - ax * k), int(xy[1] - ay * k)), small)
        else:
            # fade + slide up
            r = ease(reveal)
            ImageDraw.Draw(layer).text(local, txt, font=fnt, fill=color + (int(255 * r),), anchor=anchor)
            img.paste(layer, (x0, y0 + int((1 - r) * 40 * self.s)), layer)

    # ---------- frame ----------

    def frame(self, scene: Scene, t: float, dur: float, index: int) -> Image.Image:
        backdrop = self.photos.get(index)
        img = backdrop.frame(t, dur) if backdrop is not None else self.bg.copy()
        d = ImageDraw.Draw(img)
        if self.style == "motion":
            self._particles(d, t + index * 3)
        if self.cast is not None and v_kind(scene) != "story":
            self.cast.background_shapes(img, t + index * 2.3)
        v = scene.visual
        p = t / max(dur, 0.1)  # scene progress 0..1
        self.dur = dur
        self._idx = index
        kind = v.kind if v.kind != "footage" else "title"
        if self.cast is not None and self.H > self.W:
            # Busy visuals (decision trees, tables) keep more height; the guide shrinks for them
            self.bottom = int(self.H * (0.545 if kind in DENSE else 0.47))
        ticket = self.tickets.get(index)
        self.top = self.base_top
        self.TH = self.base_TH
        if self.cast is None:
            self.bottom = self.base_bottom
        if ticket and ticket[0] and kind != "story":  # visuals start below the trade ticket
            from .pro import ticket_box
            self.top = max(self.base_top, ticket_box(self.W, self.H, len(ticket[0]))[3] + int(60 * self.s))
            if self.H > self.W:  # a phone: a smaller headline and a little more height keep the visual big
                self.TH = int(self.base_TH * 0.78)
                if self.cast is None:
                    self.bottom = int(self.H * 0.605)
        if self.pro and kind not in ("story", "title", "stat", "hook"):
            # a dashboard panel with depth behind charts, tables and lists (readable over photos)
            from .pro import glass
            glass(img, (self.W * 0.035, self.top - 30 * self.s, self.W * 0.965,
                        self.bottom + (80 if v.note else 30) * self.s),
                  self.t, self.s, 1.0 if index in self.no_fade else ease(t / 0.35))
            d = ImageDraw.Draw(img)
        if self.pro and kind == "story":
            self._photo_story(img, d, v, t, p, index, scene)
        else:
            getattr(self, f"_{kind}")(img, d, v, t, p, index)
        d = ImageDraw.Draw(img)
        if self.watermark:
            fw = font(self.t, int(30 * self.s), bold=True)
            brand.tag(img, d, self.watermark, fw, self.t["accent"] if self.style == "motion" else self.t["muted"],
                      self.W // 2, int(self.H * 0.045))
        self._overlays(img, d, scene, t)
        if ticket and ticket[0]:
            from .pro import draw_ticket
            draw_ticket(img, ticket[0], ticket[1], t, self.t, lambda size, bold: font(self.t, size, bold),
                        first=ticket[2])
            d = ImageDraw.Draw(img)
        if self.pro:
            from .pro import light_sweep
            light_sweep(img, t + index * 1.7)
            d = ImageDraw.Draw(img)
        if (self.cast is not None or self.pro) and index in self.progress:
            from .cartoon import progress_pill
            progress_pill(img, *self.progress[index], self.t, self.s, int(self.H * 0.083), t)
            d = ImageDraw.Draw(img)
        if self.cast is not None and kind != "story":
            words = " ".join([v.headline or "", v.value or "", " ".join(v.items or []),
                              getattr(scene, "voiceover", "") or getattr(scene, "narration", "") or ""])
            self.cast.draw(img, kind if v.kind != "footage" else "footage", words, t, dur, index,
                           cues=list(self.cues.get(index, ())), first=index == HOOK_INDEX,
                           hook=index == HOOK_INDEX, compact=kind in DENSE,
                           guide=self.anim.get("guide", True))
            d = ImageDraw.Draw(img)
        if v.note:
            f = font(self.t, self.TF if self.editorial else int(30 * self.s), bold=False)
            ny = self.bottom + int((70 if self.cast is not None and v.kind == "stat" else 34 if self.pro else 10)
                                   * self.s)
            self.text(img, d, (self.W // 2, ny), v.note, f, self.t["muted"],
                      reveal=(t - 0.8) / 0.6, anchor="mt")
        # scene fade in (motion) to soften cuts
        if self.style == "motion" and t < 0.25 and not (self.editorial and index in self.no_fade):
            img = Image.blend(Image.new("RGB", img.size, self.t["bg_top"]), img, ease(t / 0.25))
        return img

    def _particles(self, d, t):
        for px, py, r, sp in self.particles:
            x = px * self.W
            y = ((py - t * sp) % 1.0) * self.H
            a = 0.35 + 0.25 * math.sin(t * 2 + px * 10)
            tint = self.t["accent"] if self.t.get("surface") == "light" else self.t["accent2"]
            if self.t.get("surface") == "light":
                a *= 0.5  # faint on paper
            c = tuple(int(bg + (ac - bg) * a) for bg, ac in zip(self.t["bg_bottom"], tint))
            rr = r * self.s
            d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=c)

    def cue(self, t0: float) -> None:
        if t0 >= 0:
            self.cues.setdefault(self._idx, set()).add(round(t0, 2))

    def _at(self, i: int, n: int, first: float = 0.5, last: float = 0.72) -> float:
        """Editorial: when element i of n appears, spread over the scene (one idea at a time,
        something new every few seconds). Records the time as a sound cue."""
        end = max(first, self.dur * last)
        step = min((end - first) / (n - 1), 4.5) if n > 1 else 0.0
        t0 = first + step * i
        self.cue(t0)
        return t0

    def _active(self, t: float, starts: list[float]) -> int:
        return max([i for i, s in enumerate(starts) if t >= s] or [-1])

    def _headline(self, img, d, v: Visual, t, y=None, size=92):
        if not v.headline:
            return self.top
        if self.editorial:
            self.cue(0.0)
            f = fit_font(d, self.t, v.headline, int(self.W * 0.84), 2, self.TH, min_size=int(self.TH * 0.72))
        else:
            f = fit_font(d, self.t, v.headline, int(self.W * 0.84), 2, int(size * self.s))
        y = y or self.top
        lines = wrap(d, v.headline, f, int(self.W * 0.84))
        lh = int(f.size * 1.15)
        for i, line in enumerate(lines):
            self.text(img, d, (self.W // 2, y + i * lh), line, f, self.t["ink"],
                      reveal=(t - 0.1 * i) / (0.5 if self.style == "motion" else 0.9), anchor="mt")
        end = y + len(lines) * lh
        # accent underline
        uw = int(self.W * 0.18)
        self.stroke(d, [(self.W / 2 - uw / 2, end + 18 * self.s), (self.W / 2 + uw / 2, end + 14 * self.s)],
                    self.t["accent"], 8 * self.s, progress=ease((t - 0.4) / 0.6), seed=1)
        return end + int(60 * self.s)

    # ---------- visual kinds ----------

    def _story(self, img, d, v, t, p, idx):
        """A full-screen cartoon scene: stick-figure people acting the line out in a place."""
        spec = getattr(v, "story", None)
        if not spec or not getattr(spec, "cast", None):
            return self._title(img, d, v, t, p, idx)
        if self.stage is None:
            from .story import StoryStage
            self.stage = StoryStage(self.W, self.H, self.t, people=self.anim.get("people", "stick"),
                                    banner=bool(self.anim.get("story_banner", False)))
        img.paste(self.stage.frame(spec, v.headline or "", t, self.dur, idx, cue=self.cue))

    def _photo_story(self, img, d, v, t, p, idx, scene):
        """Professional look: the story scene is a real photo of the moment (its photos sit behind
        it) with the line's key words on a glass caption bar, instead of stick figures."""
        from .pro import caption_bar, story_text
        if self.editorial:
            self.cue(0.2)
        caption_bar(img, story_text(v, scene), t, self.t, lambda size, bold: font(self.t, size, bold), wrap,
                    y_frac=0.44 if self.H > self.W else 0.62)

    def _hook(self, img, d, v, t, p, idx):
        """A Short's first frame: the big number or a striking photo with a punchy line (hook.py)."""
        from .hook import draw
        draw(self, img, v, t)

    def _title(self, img, d, v, t, p, idx):
        text = v.headline or ""
        hook = self.editorial and idx == HOOK_INDEX
        start = int((self.TH * 1.15) if self.editorial else 120 * self.s)
        f = fit_font(d, self.t, text, int(self.W * 0.86), 4, start)
        lines = wrap(d, text, f, int(self.W * 0.86))
        lh = int(f.size * 1.12)
        y0 = (self.top + self.bottom) // 2 - len(lines) * lh // 2
        if self.editorial:
            self.cue(0.0)
        for i, line in enumerate(lines):
            col = self.t["accent"] if i == len(lines) - 1 and len(lines) > 1 else self.t["ink"]
            self.text(img, d, (self.W // 2, y0 + i * lh), line, f, col,
                      reveal=1.0 if hook else (t - 0.15 * i) / (0.5 if self.style == "motion" else 0.8), anchor="mt")
        uw = int(self.W * 0.3)
        y = y0 + len(lines) * lh + int(30 * self.s)
        self.stroke(d, [(self.W / 2 - uw / 2, y), (self.W / 2 + uw / 2, y - 6 * self.s)], self.t["accent"],
                    10 * self.s, progress=ease((t - 0.5) / 0.7), seed=idx)

    def _stat(self, img, d, v, t, p, idx):
        y = self._headline(img, d, v, t)
        parsed = parse_number(v.value)
        count = min(2.5, max(1.4, self.dur * 0.35)) if self.editorial else 1.4
        k = ease((t - 0.3) / count)
        if self.editorial:
            self.cue(0.3)
        if parsed:
            pre, num, suf, dec = parsed
            shown = f"{pre}{num * k:,.{dec}f}{suf}"
        else:
            shown = v.value
        f = fit_font(d, self.t, v.value + "0", int(self.W * 0.85), 1, int(300 * self.s))
        cy = (y + self.bottom) // 2 - int(40 * self.s)
        band = getattr(v, "band", "")
        if self.pro:  # a glass panel with depth behind the number
            from .pro import glass
            nw = d.textlength(v.value, font=f)
            glass(img, (self.W / 2 - nw / 2 - 80 * self.s, cy - f.size * 0.72, self.W / 2 + nw / 2 + 80 * self.s,
                        cy + f.size * 0.62), self.t, self.s, ease((t - 0.1) / 0.4))
            d = ImageDraw.Draw(img)
        elif self.cast is not None:  # a glowing outlined card behind the number (reference style)
            from .cartoon import glow_card
            k_card = ease((t - 0.1) / 0.4)
            nw = d.textlength(v.value, font=f)
            glow_card(img, (self.W / 2 - nw / 2 - 70 * self.s, cy - f.size * 0.72, self.W / 2 + nw / 2 + 70 * self.s,
                            cy + f.size * 0.62), self._band_colour(band) if band else self.t["accent"], k_card, self.s,
                      light=self.t.get("surface") == "light")
            d = ImageDraw.Draw(img)
        self.text(img, d, (self.W // 2, cy), shown, f, self._band_colour(band) if band else self.t["accent"],
                  reveal=(t - 0.2) / 0.4, anchor="mm")
        if band:  # word label pill under the number (rule: colour always with a word)
            word = {"green": "NORMAL", "amber": "BORDERLINE", "red": "HIGH"}.get(band.lower(), band.upper())
            fp = font(self.t, int(40 * self.s))
            tw = d.textlength(word, font=fp)
            py = cy - int(f.size * 0.75)
            if t > 0.8:
                self._card(img, [self.W / 2 - tw / 2 - 26 * self.s, py - 34 * self.s, self.W / 2 + tw / 2 + 26 * self.s,
                                 py + 34 * self.s], self._band_colour(band), radius=34 * self.s)
                d.text((self.W / 2, py), word, font=fp, fill=(255, 255, 255), anchor="mm")
        if self.style == "sketch":  # scribbled circle around the number
            bw = d.textlength(v.value, font=f) / 2 + 60 * self.s
            bh = f.size * 0.75
            pts = [(self.W / 2 + bw * math.cos(a) * (1 + 0.04 * math.sin(3 * a)),
                    cy + bh * math.sin(a)) for a in [i / 40 * 2.15 * math.pi - 0.6 for i in range(41)]]
            self.stroke(d, pts, self.t["accent2"], 5 * self.s, progress=ease((t - 1.0) / 1.0), seed=idx)
        if v.items:
            f2 = fit_font(d, self.t, v.items[0], int(self.W * 0.8), 2,
                          self.TS if self.editorial else int(56 * self.s), bold=False)
            t_label = self._at(0, 1, first=0.3 + count) if self.editorial else 1.2
            for i, line in enumerate(wrap(d, v.items[0], f2, int(self.W * 0.8))):
                self.text(img, d, (self.W // 2, cy + int(f.size * 0.7) + i * int(f2.size * 1.2)), line, f2,
                          self.t["ink"], reveal=(t - t_label) / 0.6, anchor="mt")

    def _plot_area(self, y):
        left, right = int(self.W * 0.12), int(self.W * 0.9)
        return left, y + int(30 * self.s), right, self.bottom - int(40 * self.s)

    def _line_chart(self, img, d, v, t, p, idx):
        y = self._headline(img, d, v, t, size=84)
        x0, y0, x1, y1 = self._plot_area(y)
        nums = v.numbers or [1, 2, 3]
        lo, hi = min(nums), max(nums)
        pad = (hi - lo) * 0.1 or 1
        lo, hi = lo - pad, hi + pad

        def pt(i, val, n):
            return (x0 + (x1 - x0) * i / max(n - 1, 1), y1 - (y1 - y0) * (val - lo) / (hi - lo))

        axis_p = ease((t - 0.2) / 0.6)
        self.stroke(d, [(x0, y0), (x0, y1), (x1, y1)], self.t["muted"], 4 * self.s, axis_p, seed=idx)
        if self.style == "motion":
            for k in range(1, 4):
                yy = y0 + (y1 - y0) * k / 4
                d.line([(x0, yy), (x0 + (x1 - x0) * axis_p, yy)], fill=self.t["grid"], width=1)
        if self.editorial:  # the line keeps drawing through the scene, with a live readout at its head
            span = max(self.dur * 0.78 - 0.6, 1.0)
            for k in range(int(span // 4) + 1):
                self.cue(0.6 + 4 * k)
            line_p = ease_in_out((t - 0.6) / span)
        else:
            line_p = ease_in_out((t - 0.6) / min(max(self.dur * 0.5, 1.0), 3.5))
        series = [pt(i, val, len(nums)) for i, val in enumerate(nums)]
        self.stroke(d, series, self.t["accent2"] if v.items[1:] else self.t["accent"], 7 * self.s, line_p, seed=idx + 1)
        # optional moving average as a second, smoother line
        if len(v.items) >= 2:
            win = max(3, len(nums) // 5)
            ma = [sum(nums[max(0, i - win + 1):i + 1]) / len(nums[max(0, i - win + 1):i + 1]) for i in range(len(nums))]
            self.stroke(d, [pt(i, val, len(ma)) for i, val in enumerate(ma)], self.t["accent"], 8 * self.s,
                        ease_in_out((t - 1.4) / 2.5), seed=idx + 2)
        # dot at the head of the line (motion)
        if self.style == "motion" and 0 < line_p < 1:
            hx, hy = _point_at(series, line_p)
            r = 12 * self.s
            d.ellipse([hx - r, hy - r, hx + r, hy + r], fill=self.t["ink"])
            if self.editorial and len(nums) > 1:
                pos = line_p * (len(nums) - 1)
                j = min(int(pos), len(nums) - 2)
                val = nums[j] + (nums[j + 1] - nums[j]) * (pos - j)
                dec = 0 if max(abs(lo), abs(hi)) >= 100 else (1 if max(abs(lo), abs(hi)) >= 10 else 2)
                fr = font(self.t, int(self.TS * 0.8))
                anchor = "rb" if hx > (x0 + x1) / 2 else "lb"
                d.text((hx + (-1 if anchor == "rb" else 1) * 20 * self.s, hy - 16 * self.s), f"{val:,.{dec}f}",
                       font=fr, fill=self.t["accent"], anchor=anchor)
        # legend
        f = font(self.t, self.TF if self.editorial else int(40 * self.s), bold=False)
        cols = [self.t["accent2"] if len(v.items) >= 2 else self.t["accent"], self.t["accent"]]
        for i, label in enumerate(v.items[:2]):
            lx = x0 + i * (x1 - x0) // 2
            ly = y0 - int(10 * self.s)
            d.rectangle([lx, ly - 4 * self.s, lx + 40 * self.s, ly + 4 * self.s], fill=cols[i]) if t > 1 + i * 0.6 else None
            self.text(img, d, (lx + int(52 * self.s), ly), label, f, self.t["ink"], reveal=(t - 1 - i * 0.6) / 0.5, anchor="lm")

    def _bars(self, img, d, v, t, p, idx):
        y = self._headline(img, d, v, t, size=84)
        x0, y0, x1, y1 = self._plot_area(y + int(20 * self.s))
        n = max(len(v.numbers), 1)
        top = max(v.numbers or [1])
        gap = (x1 - x0) / n
        bw = gap * 0.6
        fl = font(self.t, self.TF if self.editorial else int(44 * self.s), bold=False)
        fv = font(self.t, int(self.TS * 0.9) if self.editorial else int(58 * self.s))
        self.stroke(d, [(x0, y1), (x1, y1)], self.t["muted"], 4 * self.s, ease(t / 0.5), seed=idx)
        starts = [self._at(i, n, first=0.4) if self.editorial else 0.4 + 0.35 * i for i in range(len(v.numbers))]
        active = self._active(t, starts)
        for i, val in enumerate(v.numbers):
            k = ease((t - starts[i]) / 0.9)
            h = (y1 - y0 - 120 * self.s) * val / top * k
            bx = x0 + gap * i + (gap - bw) / 2
            col = self.t["accent"] if i == 0 else self.t["accent2"]
            if self.editorial:  # the bar being talked about is gold and slightly wider; the rest step back
                col = self.t["accent"] if i == active else _fade(self.t["accent2"], self.t["bg_bottom"], 0.45)
                grow = 1 + 0.12 * ease((t - starts[i]) / 0.4) if i == active else 1.0
                bx -= bw * (grow - 1) / 2
                bw_i = bw * grow
            else:
                bw_i = bw
            if h > 1:
                if self.style == "sketch":
                    hatch = Image.new("L", img.size, 0)
                    hd = ImageDraw.Draw(hatch)
                    step = int(20 * self.s)
                    for off in range(-int(h), int(bw) + step, step):
                        hd.line([(bx + off, y1), (bx + off + h, y1 - h)], fill=255, width=max(2, int(3 * self.s)))
                    clip = Image.new("L", img.size, 0)
                    ImageDraw.Draw(clip).rectangle([bx, y1 - h, bx + bw, y1], fill=255)
                    from PIL import ImageChops
                    img.paste(Image.new("RGB", img.size, col), (0, 0), ImageChops.multiply(hatch, clip))
                    self.stroke(d, [(bx, y1), (bx, y1 - h), (bx + bw, y1 - h), (bx + bw, y1)], self.t["ink"], 4 * self.s, 1, seed=i)
                elif self.pro:
                    from .pro import bar3d
                    bar3d(img, (bx, y1 - h, bx + bw_i, y1), col, self.s)
                    d = ImageDraw.Draw(img)
                else:
                    d.rounded_rectangle([bx, y1 - h, bx + bw_i, y1], radius=int(14 * self.s), fill=col)
            pct = "%" if top <= 100 and sum(v.numbers) in (100, 100.0) else ""
            if self.editorial:  # the value counts up with the bar
                dec = 0 if float(val).is_integer() else len(f"{val:g}".split(".")[-1])
                label = f"{val * k:,.{dec}f}{pct}"
            else:
                label = f"{val:g}{pct}"
            self.text(img, d, (bx + bw_i / 2, y1 - h - 16 * self.s), label, fv, self.t["ink"], reveal=k * 1.5 - 0.5, anchor="mb")
            if i < len(v.items):
                self.text(img, d, (bx + bw_i / 2, y1 + 18 * self.s), v.items[i], fl, self.t["ink"], reveal=k * 2, anchor="mt")

    def _list(self, img, d, v, t, p, idx):
        y = self._headline(img, d, v, t)
        items = v.items[:4]
        if not items:
            return
        f = fit_font(d, self.t, max(items, key=len), int(self.W * 0.66), 2,
                     self.TS if self.editorial else int(76 * self.s), bold=False,
                     min_size=int(self.TS * 0.75) if self.editorial else 40)
        space = (self.bottom - y) / len(items)
        step = max(0.6, (self.dur * 0.7 - 0.6) / len(items))
        starts = [self._at(i, len(items), first=0.6) if self.editorial else 0.6 + step * i for i in range(len(items))]
        active = self._active(t, starts)
        for i, item in enumerate(items):
            ti = t - starts[i]
            cy = y + space * (i + 0.5)
            bx = int(self.W * 0.12)
            box = 48 * self.s
            if self.style == "sketch":
                self.stroke(d, [(bx, cy - box / 2), (bx + box, cy - box / 2), (bx + box, cy + box / 2), (bx, cy + box / 2), (bx, cy - box / 2)],
                            self.t["ink"], 4 * self.s, ease(ti / 0.4), seed=i)
                self.stroke(d, [(bx + box * 0.15, cy), (bx + box * 0.42, cy + box * 0.3), (bx + box * 1.05, cy - box * 0.6)],
                            self.t["accent"], 6 * self.s, ease((ti - 0.4) / 0.3), seed=i + 9)
            elif ti > 0:
                r = box / 2 * ease(ti / 0.3)
                dot = self.t["accent"] if not self.editorial or i == active else self.t["muted"]
                d.ellipse([bx + box / 2 - r, cy - r, bx + box / 2 + r, cy + r], fill=dot)
                d.text((bx + box / 2, cy), str(i + 1), font=font(self.t, int(30 * self.s)), fill=self.t["bg_top"], anchor="mm") if ti > 0.3 else None
            lines = wrap(d, item, f, int(self.W * 0.66))
            lh = int(f.size * 1.1)
            ink = self.t["ink"] if not self.editorial or i == active else self.t["muted"]
            for j, line in enumerate(lines):
                self.text(img, d, (bx + int(box + 36 * self.s), cy - (len(lines) * lh) / 2 + j * lh + lh / 2), line, f,
                          ink, reveal=(ti - 0.2) / (0.4 if self.style == "motion" else 0.7), anchor="lm")

    def _compare(self, img, d, v, t, p, idx):
        y = self._headline(img, d, v, t)
        left, right = (v.items + ["", ""])[:2]
        notes = (v.items[2:] + ["", ""])[:2]
        cx = [self.W * 0.26, self.W * 0.74]
        cy = (y + self.bottom) / 2
        bw, bh = self.W * 0.38, (self.bottom - y) * 0.8
        if self.editorial and self.H > self.W:  # wider boxes so labels stay at support size
            cx, bw = [self.W * 0.255, self.W * 0.745], self.W * 0.44
        if self.editorial:
            fb = fit_font(d, self.t, max(left, right, key=len), int(bw * 0.85), 2, self.TS, min_size=self.TF)
            fn = fit_font(d, self.t, max(notes, key=len) or " ", int(bw * 0.8), 4, int(self.TS * 0.8), bold=False,
                          min_size=self.TF)
            starts = [self._at(0, 2, first=0.4, last=0.45), self._at(1, 2, first=0.4, last=0.45)]
        else:
            fb = fit_font(d, self.t, max(left, right, key=len), int(bw * 0.85), 2, int(72 * self.s))
            fn = font(self.t, int(48 * self.s), bold=False)
            starts = [0.4, 1.3]
        for i, (label, note) in enumerate(zip([left, right], notes)):
            ti = t - starts[i]
            col = self.t["muted"] if i == 0 else self.t["accent"]
            x0, y0, x1, y1 = cx[i] - bw / 2, cy - bh / 2, cx[i] + bw / 2, cy + bh / 2
            if self.style == "sketch":
                self.stroke(d, [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)], col, 5 * self.s, ease(ti / 0.8), seed=i)
            elif ti > 0:
                k = ease(ti / 0.5)
                d.rounded_rectangle([x0, y0 + (1 - k) * 40, x1, y1], radius=int(24 * self.s), outline=col, width=int(5 * self.s))
            label_lines = wrap(d, label, fb, int(bw * 0.85))
            for j, line in enumerate(label_lines):
                self.text(img, d, (cx[i], y0 + bh * 0.15 + j * fb.size * 1.1), line, fb, col if i else self.t["ink"],
                          reveal=(ti - 0.2) / 0.5, anchor="mt")
            ny = max(y0 + bh * 0.55, y0 + bh * 0.15 + len(label_lines) * fb.size * 1.1 + 30 * self.s)
            for j, line in enumerate(wrap(d, note, fn, int(bw * 0.8))):
                self.text(img, d, (cx[i], ny + j * fn.size * 1.2), line, fn, self.t["ink"],
                          reveal=(ti - 0.6) / 0.5, anchor="mt")
        fvs = font(self.t, int(44 * self.s))
        self.text(img, d, (self.W / 2, cy), "vs", fvs, self.t["muted"], reveal=(t - 1.0) / 0.4, anchor="mm")



    # ---------- health kinds (green / amber / red bands, myth vs fact, emergency card) ----------

    def _band_colour(self, band: str):
        b = (band or "").lower()
        return {"green": self.t.get("good", self.t["accent"]), "amber": self.t.get("amber", (232, 150, 0)),
                "red": self.t.get("warn", (224, 49, 49))}.get(b, self.t["accent"])

    def _card(self, img, box, fill, alpha=255, radius=None, outline=None):
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(layer).rounded_rectangle(box, radius=int(radius or 28 * self.s), fill=fill + (alpha,),
                                                outline=(outline + (255,)) if outline else None,
                                                width=int(4 * self.s))
        img.paste(layer, (0, 0), layer)

    def _range(self, img, d, v, t, p, idx):
        y = self._headline(img, d, v, t, size=84)
        items = v.items[:4] or ["Normal", "Borderline", "High"]
        cols = {2: ["green", "red"], 3: ["green", "amber", "red"], 4: ["green", "amber", "red", "red"]}[max(len(items), 2)]
        space = (self.bottom - y) / len(items)
        step = max(0.5, (self.dur * 0.6 - 0.5) / len(items))
        x0, x1 = int(self.W * 0.08), int(self.W * 0.92)
        starts = [self._at(i, len(items), first=0.5) if self.editorial else 0.5 + step * i
                  for i in range(len(items))]
        active = self._active(t, starts)
        for i, item in enumerate(items):
            ti = t - starts[i]
            if ti <= 0:
                continue
            k = ease(ti / 0.4)
            cy = y + space * (i + 0.5)
            h = min(space * 0.78, 190 * self.s)
            col = self._band_colour(cols[i])
            if self.editorial and i != active:  # the band being talked about stays bright; the rest step back
                col = _fade(col, self.t["bg_bottom"], 0.45)
            grow = 1 + 0.04 * ease(ti / 0.4) if self.editorial and i == active else 1.0
            gx = (x1 - x0) * (grow - 1) / 2
            self._card(img, [x0 - gx, cy - h * grow / 2, x0 - gx + (x1 - x0 + 2 * gx) * k, cy + h * grow / 2], col,
                       alpha=int(235 * k))
            if k > 0.5:
                f = fit_font(d, self.t, item, int((x1 - x0) * 0.86), 2,
                             self.TS if self.editorial else int(64 * self.s))
                lines = wrap(d, item, f, int((x1 - x0) * 0.86))
                lh = int(f.size * 1.1)
                for j, line in enumerate(lines):
                    d.text(((x0 + x1) / 2, cy - len(lines) * lh / 2 + j * lh + lh / 2), line, font=f,
                           fill=(255, 255, 255), anchor="mm")

    def _myth_fact(self, img, d, v, t, p, idx):
        y = self._headline(img, d, v, t, size=80)
        myth, fact = (v.items + ["", ""])[:2]
        x0, x1 = int(self.W * 0.07), int(self.W * 0.93)
        gap = 40 * self.s
        h = (self.bottom - y - gap) / 2
        half = max(self.dur * 0.4, 1.2)
        if self.editorial:
            self.cue(0.4)
            self.cue(0.4 + half)
        for i, (label, text, col) in enumerate((("MYTH", myth, self.t.get("warn", (224, 49, 49))),
                                                ("FACT", fact, self.t.get("good", self.t["accent"])))):
            ti = t - 0.4 - half * i
            if ti <= 0:
                continue
            k = ease(ti / 0.4)
            top = y + i * (h + gap)
            self._card(img, [x0, top, x1, top + h], col, alpha=int(40 * k), outline=col)
            fl = font(self.t, self.TF if self.editorial else int(48 * self.s))
            d.text((x0 + 36 * self.s, top + 30 * self.s), label, font=fl, fill=col, anchor="la")
            if i == 0 and t > 0.4 + half:  # strike through the myth once the fact appears
                d.line([(x0 + 30 * self.s, top + 58 * self.s), (x0 + 200 * self.s, top + 58 * self.s)],
                       fill=col, width=int(6 * self.s))
            f = fit_font(d, self.t, text, int((x1 - x0) * 0.86), 4, self.TS if self.editorial else int(64 * self.s),
                         bold=(i == 1))
            lines = wrap(d, text, f, int((x1 - x0) * 0.86))
            lh = int(f.size * 1.15)
            ty = top + 110 * self.s
            for j, line in enumerate(lines):
                self.text(img, d, (x0 + 36 * self.s, ty + j * lh), line, f, self.t["ink"],
                          reveal=(ti - 0.2) / 0.4, anchor="la")

    def _alert(self, img, d, v, t, p, idx):
        red = self.t.get("warn", (224, 49, 49))
        x0, x1 = int(self.W * 0.06), int(self.W * 0.94)
        for k in (1.0, 0.88, 0.77, 0.67, 0.58):  # shrink until the card fits above the stage/captions
            f = fit_font(d, self.t, v.headline or "When to get help", int((x1 - x0) * 0.86), 3, int(96 * self.s * k))
            f2 = fit_font(d, self.t, max(v.items or [""], key=len) or " ", int((x1 - x0) * 0.84), 3,
                          int(60 * self.s * k), min_size=min(40, int(60 * self.s * k)))
            need = (len(wrap(d, v.headline or "When to get help", f, int((x1 - x0) * 0.86))) * f.size * 1.12
                    + sum(len(wrap(d, it, f2, int((x1 - x0) * 0.84))) * f2.size * 1.2 + 20 * self.s
                          for it in v.items[:4])
                    + 190 * self.s)
            if need <= self.bottom - self.top:
                break
        mid = (self.top + self.bottom) / 2
        top, bot = max(self.top, mid - need / 2), min(self.bottom, mid + need / 2)
        pulse = 0.5 + 0.5 * math.sin(t * 5)
        self._card(img, [x0, top, x1, bot], red, alpha=235)
        self._card(img, [x0 - 6 * self.s, top - 6 * self.s, x1 + 6 * self.s, bot + 6 * self.s], red,
                   alpha=int(60 * pulse), radius=34 * self.s)
        lines = wrap(d, v.headline or "When to get help", f, int((x1 - x0) * 0.86))
        lh = int(f.size * 1.12)
        y = top + 70 * self.s
        for j, line in enumerate(lines):
            self.text(img, d, (self.W // 2, y + j * lh), line, f, (255, 255, 255), reveal=t / 0.3, anchor="mt")
        y += len(lines) * lh + 50 * self.s
        if self.editorial:
            self.cue(0.0)
        for i, item in enumerate(v.items[:4]):
            if self.editorial:
                self.cue(0.4 + 0.3 * i)
            for line in wrap(d, item, f2, int((x1 - x0) * 0.84)):
                self.text(img, d, (self.W // 2, y), line, f2, (255, 255, 255), reveal=(t - 0.4 - 0.3 * i) / 0.4,
                          anchor="mt")
                y += int(f2.size * 1.2)
            y += int(20 * self.s)

    # ---------- overlays (brand constants: lower third, on-screen text tag) ----------

    def _overlays(self, img, d, scene, t):
        chapter = getattr(scene, "chapter", "")
        if chapter and t < 3.5:  # lower third: accent bar + chapter name, slides in, out at 3.5s
            k = ease(t / 0.4) * (1 - ease((t - 3.0) / 0.5))
            f = font(self.t, int(40 * self.s) if self.W > self.H else int(46 * self.s), bold=True)
            tw = d.textlength(chapter, font=f)
            x0 = int(self.W * 0.05)
            y0 = int(self.H * (0.80 if self.W > self.H else 0.70))
            bar_w = int((tw + 60 * self.s) * k)
            if bar_w > 4:
                layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
                ld = ImageDraw.Draw(layer)
                h = int(f.size * 1.6)
                ld.rectangle([x0, y0, x0 + bar_w, y0 + h], fill=self.t["bg_top"] + (220,))
                ld.rectangle([x0, y0, x0 + int(10 * self.s), y0 + h], fill=self.t["accent"] + (255,))
                if k > 0.6:
                    ld.text((x0 + int(30 * self.s), y0 + h // 2), chapter, font=f, fill=self.t["ink"] + (int(255 * k),), anchor="lm")
                img.paste(layer, (0, 0), layer)
        tag = getattr(scene, "on_screen_text", "")
        dup = any(similar(tag, x) for x in (scene.visual.headline or "", scene.visual.note or "",
                                            scene.visual.value or ""))
        if tag and not dup and t > 0.8 and not self.editorial:  # editorial: footnote only, no pill badge
            f = font(self.t, int(36 * self.s), bold=True)
            tw = d.textlength(tag, font=f)
            cx, cy = self.W // 2, int(self.bottom + 80 * self.s)
            r = ease((t - 0.8) / 0.4)
            layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
            ld = ImageDraw.Draw(layer)
            pad = 24 * self.s
            ld.rounded_rectangle([cx - tw / 2 - pad, cy - f.size * 0.8, cx + tw / 2 + pad, cy + f.size * 0.8],
                                 radius=int(f.size * 0.8), fill=self.t["accent"] + (int(235 * r),))
            ld.text((cx, cy), tag, font=f, fill=self.t["bg_top"] + (int(255 * r),), anchor="mm")
            img.paste(layer, (0, 0), layer)

    # ---------- options visuals ----------

    def _table(self, img, d, v, t, p, idx):
        y = self._headline(img, d, v, t, size=80)
        rows = [r for r in (getattr(v, "rows", None) or []) if r][:9]
        if not rows:
            return self._list(img, d, v, t, p, idx)
        ncol = max(len(r) for r in rows)
        x0, x1 = int(self.W * 0.07), int(self.W * 0.93)
        avail = self.bottom - y - int(20 * self.s)
        rh = min(avail / len(rows), 120 * self.s)
        widths = [max(d.textlength(str(r[c]) if c < len(r) else "", font=font(self.t, 40)) for r in rows) + 40
                  for c in range(ncol)]
        tot = sum(widths)
        xs = [x0]
        for w in widths:
            xs.append(xs[-1] + (x1 - x0) * w / tot)
        size = int(min(rh * 0.42, (self.TS * 0.8) if self.editorial else 52 * self.s))
        fh, fb = font(self.t, size, bold=True), font(self.t, size, bold=False)
        starts = ([0.3] + [self._at(i, len(rows) - 1, first=0.8) for i in range(len(rows) - 1)]
                  if self.editorial else [0.3 + 0.25 * i for i in range(len(rows))])
        active = self._active(t, starts)
        for i, row in enumerate(rows):
            ry = y + i * rh
            k = ease((t - starts[i]) / 0.5)
            if k <= 0:
                continue
            if i == 0 and self.editorial:  # header: gold text over a thin gold rule, not a gold slab
                d.line([(x0, ry + rh - 3 * self.s), (x0 + (x1 - x0) * k, ry + rh - 3 * self.s)],
                       fill=self.t["accent"], width=max(2, int(3 * self.s)))
            elif self.editorial and i == active and len(rows) > 2:
                d.rectangle([x0, ry, x0 + (x1 - x0) * k, ry + rh], fill=self.t["grid"])
                d.rectangle([x0, ry, x0 + 8 * self.s, ry + rh], fill=self.t["accent"])
            elif i == 0:
                d.rectangle([x0, ry, x0 + (x1 - x0) * k, ry + rh], fill=self.t["accent"])
            elif self.style == "motion" and i % 2 == 0:
                d.rectangle([x0, ry, x0 + (x1 - x0) * k, ry + rh], fill=self.t["grid"])
            elif self.style == "sketch":
                self.stroke(d, [(x0, ry + rh), (x1, ry + rh)], self.t["muted"], 2 * self.s, k, seed=i)
            for c in range(ncol):
                txt = str(row[c]) if c < len(row) else ""
                f = fh if i == 0 else fb
                col = self.t["bg_top"] if (i == 0 and self.style == "motion") else (self.t["ink"] if i else self.t["ink"])
                if self.editorial:
                    col = self.t["accent"] if i == 0 else (self.t["ink"] if i == active or len(rows) <= 2
                                                           else _fade(self.t["ink"], self.t["muted"], 0.5))
                while d.textlength(txt, font=f) > xs[c + 1] - xs[c] - 16 * self.s and len(txt) > 3:
                    txt = txt[:-2] + "…"
                self.text(img, d, (xs[c] + 16 * self.s, ry + rh / 2), txt, f, col, reveal=k * 1.4 - 0.3, anchor="lm")

    def _payoff(self, img, d, v, t, p, idx):
        from .optmath import payoff_at_expiry
        y = self._headline(img, d, v, t, size=80)
        legs = getattr(v, "legs", None) or []
        if not legs:
            return self._line_chart(img, d, v, t, p, idx)
        strikes = [l.strike for l in legs] + ([v.spot] if getattr(v, "spot", 0) else [])
        lo, hi = min(strikes) * 0.8, max(strikes) * 1.2
        xs = [lo + (hi - lo) * i / 120 for i in range(121)]
        pnl = payoff_at_expiry(legs, xs)
        x0, y0, x1, y1 = self._plot_area(y)
        pmin, pmax = min(pnl + [0]), max(pnl + [0])
        pad = (pmax - pmin) * 0.12 or 1
        pmin, pmax = pmin - pad, pmax + pad

        def P(x, val):
            return (x0 + (x1 - x0) * (x - lo) / (hi - lo), y1 - (y1 - y0) * (val - pmin) / (pmax - pmin))
        zy = P(lo, 0)[1]
        axis = ease((t - 0.2) / 0.5)
        self.stroke(d, [(x0, zy), (x1, zy)], self.t["muted"], 3 * self.s, axis, seed=idx)
        draw_s = max(self.dur * 0.6 - 0.6, 1.0) if self.editorial else min(max(self.dur * 0.5, 1.0), 3.0)
        prog = ease_in_out((t - 0.6) / draw_s)
        if self.editorial:
            for k in range(int(draw_s // 4) + 1):
                self.cue(0.6 + 4 * k)
        pts = [P(x, val) for x, val in zip(xs, pnl)]
        if self.style == "motion" and prog > 0:  # green above zero, red below
            n = max(2, int(len(pts) * prog))
            for a, b, va in zip(pts[:n], pts[1:n], pnl[:n]):
                col = self.t["accent"] if va >= 0 else self.t.get("warn", (235, 80, 80))
                d.polygon([a, b, (b[0], zy), (a[0], zy)], fill=_fade(col, self.t["bg_bottom"], 0.7))
        self.stroke(d, pts, self.t["ink"], 6 * self.s, prog, seed=idx + 1)
        f = font(self.t, self.TF if self.editorial else int(34 * self.s), bold=False)
        for l in legs:
            if l.kind == "stock":
                continue
            sx = P(l.strike, 0)[0]
            if t > 1.5:
                d.line([(sx, y0), (sx, y1)], fill=self.t["muted"], width=max(1, int(2 * self.s)))
                self.text(img, d, (sx, y1 + 8 * self.s), f"{l.strike:g}", f, self.t["muted"], reveal=(t - 1.5) / 0.4, anchor="mt")
        if getattr(v, "spot", 0):
            sx = P(v.spot, 0)[0]
            if t > 1.8:
                d.line([(sx, y0), (sx, y1)], fill=self.t["accent2"], width=max(2, int(3 * self.s)))
                self.text(img, d, (sx, y0 - 6 * self.s), f"Now {v.spot:g}", f, self.t["accent2"], reveal=(t - 1.8) / 0.4, anchor="mb")

    def _tree(self, img, d, v, t, p, idx):
        y = self._headline(img, d, v, t, size=76)
        items = v.items or []
        if not items:
            return
        q, branches = items[0], items[1:5]
        fq = fit_font(d, self.t, q, int(self.W * 0.7), 2, int(56 * self.s))
        qy = y + int(20 * self.s)
        lines = wrap(d, q, fq, int(self.W * 0.7))
        bh = len(lines) * fq.size * 1.15 + 40 * self.s
        bw = max(d.textlength(l, font=fq) for l in lines) + 60 * self.s
        k = ease((t - 0.2) / 0.5)
        if k > 0:
            if self.style == "sketch":
                self.stroke(d, [(self.W / 2 - bw / 2, qy), (self.W / 2 + bw / 2, qy), (self.W / 2 + bw / 2, qy + bh),
                                (self.W / 2 - bw / 2, qy + bh), (self.W / 2 - bw / 2, qy)], self.t["accent"], 4 * self.s, k, seed=idx)
            else:
                d.rounded_rectangle([self.W / 2 - bw / 2, qy, self.W / 2 + bw / 2, qy + bh], radius=int(20 * self.s),
                                    outline=self.t["accent"], width=int(5 * self.s))
            for i, line in enumerate(lines):
                self.text(img, d, (self.W / 2, qy + 20 * self.s + i * fq.size * 1.15), line, fq, self.t["ink"], reveal=k, anchor="mt")
        if not branches:
            return
        n = len(branches)
        top = qy + bh + 60 * self.s
        space = self.bottom - top
        fb = fit_font(d, self.t, max(branches, key=len), int(self.W * 0.8 / n) if self.W > self.H else int(self.W * 0.62),
                      3, int(self.TS * 0.8) if self.editorial else int(44 * self.s), bold=False,
                      min_size=self.TF if self.editorial else 26)
        res_lines = 2
        if self.W <= self.H:  # stacked rows: shrink the type until each branch fits its row,
            row_h, bw_ = space / n, int(self.W * 0.74)  # then keep one result line, not two

            def need(f, k):
                fc_ = font(self.t, int(f.size / self.t.get("scale", 1.0)), True)
                return max(len(wrap(d, b.partition(":")[0].strip(), fc_, bw_))
                           + len(wrap(d, b.partition(":")[2].strip(), f, bw_)[:k]) for b in branches) * f.size * 1.15
            while need(fb, res_lines) > row_h * 0.88:
                if fb.size > self.TF:
                    fb = font(self.t, int((fb.size - 2) / self.t.get("scale", 1.0)), False)
                elif res_lines == 2:
                    res_lines = 1
                else:
                    break
        step = max(0.6, (self.dur * 0.7 - 1.0) / n)
        start = (self.W / 2, qy + bh)
        for i, b in enumerate(branches):
            ti = t - (self._at(i, n, first=1.0) if self.editorial else 1.0 + step * i)
            choice, _, result = b.partition(":")
            fc = font(self.t, fb.size, True)
            if self.W > self.H:  # side by side under the question
                cx, cy = self.W * (i + 0.5) / n, top + space * 0.3
                box_w = self.W / n * 0.86
                self.stroke(d, [start, (cx, cy - 20 * self.s)], self.t["muted"], 4 * self.s, ease(ti / 0.4), seed=i + 5)
                cl = wrap(d, choice.strip(), fc, int(box_w))
                for j, line in enumerate(cl):
                    self.text(img, d, (cx, cy + j * fb.size * 1.15), line, fc, self.t["accent"], reveal=(ti - 0.3) / 0.4, anchor="mt")
                for j, line in enumerate(wrap(d, result.strip(), fb, int(box_w))[:3]):
                    self.text(img, d, (cx, cy + (len(cl) + j + 0.2) * fb.size * 1.15), line, fb, self.t["ink"],
                              reveal=(ti - 0.6) / 0.4, anchor="mt")
            else:  # stacked: a spine down the left, one branch per row
                spine = self.W * 0.12
                row_h = space / n
                cy = top + row_h * (i + 0.35)
                tx = self.W * 0.19
                box_w = self.W * 0.74
                self.stroke(d, [start, (start[0], top - 25 * self.s), (spine, top - 25 * self.s), (spine, cy), (tx - 16 * self.s, cy)]
                            if i == 0 else [(spine, top + row_h * (i - 0.65)), (spine, cy), (tx - 16 * self.s, cy)],
                            self.t["muted"], 4 * self.s, ease(ti / 0.4), seed=i + 5)
                cl = wrap(d, choice.strip(), fc, int(box_w))
                for j, line in enumerate(cl):
                    self.text(img, d, (tx, cy + j * fb.size * 1.15), line, fc, self.t["accent"], reveal=(ti - 0.3) / 0.4, anchor="lm")
                for j, line in enumerate(wrap(d, result.strip(), fb, int(box_w))[:res_lines]):
                    self.text(img, d, (tx, cy + (len(cl) + j) * fb.size * 1.15), line, fb, self.t["ink"],
                              reveal=(ti - 0.6) / 0.4, anchor="lm")

def v_kind(scene) -> str:
    return getattr(getattr(scene, "visual", None), "kind", "")


def _fade(a, b, k):
    return tuple(int(x + (y - x) * k) for x, y in zip(a, b))


def _densify(pts, step):
    out = [pts[0]]
    for a, b in zip(pts, pts[1:]):
        n = max(1, int(math.dist(a, b) / step))
        out += [(a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n) for k in range(1, n + 1)]
    return out


def _point_at(pts, progress):
    lens = [math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    target, acc = sum(lens) * progress, 0
    for i, L in enumerate(lens):
        if acc + L >= target:
            k = (target - acc) / L if L else 0
            return pts[i][0] + (pts[i + 1][0] - pts[i][0]) * k, pts[i][1] + (pts[i + 1][1] - pts[i][1]) * k
        acc += L
    return pts[-1]


def render_scenes(scenes: list[Scene], spans: list[float], out: Path, style: str,
                  width: int, height: int, watermark: str = "", look: dict | None = None,
                  editorial: bool = False, index: int | None = None, animation: dict | None = None,
                  channel: str = "finance", progress: tuple[int, int] | None = None,
                  photos: list | None = None, photo_settings: dict | None = None) -> dict[int, set[float]]:
    """Render all scenes into one silent MP4 (no captions, no audio). look: looks.theme() result.
    editorial: the design system (type scale, one-at-a-time reveals) with a new framing every few
    seconds; index: the scene number for a single scene (HOOK_INDEX shows it in full on frame one).
    Returns the times new things appear, per scene index (for click cues)."""
    r = Renderer(style, width, height, watermark=watermark, look=look, editorial=editorial,
                 animation=animation, channel=channel)
    if progress and index is not None:
        r.progress[index] = progress
    if photos:  # topic photos (aisocial/photos.py) behind this scene
        from .photos import Backdrop
        r.photos[index if index is not None else 0] = Backdrop(photos, width, height, r.t, photo_settings)
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{width}x{height}", "-r", str(FPS), "-i", "-",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", str(out)],
        stdin=subprocess.PIPE,
    )
    try:
        for idx, (scene, dur) in enumerate(zip(scenes, spans)):
            idx = index if index is not None else idx
            n = max(1, round(dur * FPS))
            for f in range(n):
                img = r.frame(scene, f / FPS, dur, idx)
                if editorial and height > width:
                    from .longform import _camera  # a new framing every BEAT_SECONDS
                    proc.stdin.write(_camera(img, "beats", f / n, dur).tobytes())
                    continue
                z = 1 + 0.035 * (f / n)  # slow push-in keeps long scenes alive
                if z > 1.001:
                    cw, ch = width / z, height / z
                    box = ((width - cw) / 2, (height - ch) / 2 * 0.8, (width + cw) / 2, (height - ch) / 2 * 0.8 + ch)
                    img = img.resize((width, height), Image.BILINEAR, box=box)
                proc.stdin.write(img.tobytes())
    finally:
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg failed while rendering motion graphics")
    return r.cues
