"""Free 2D animation layer: a flat cartoon guide, bouncing props, popping shapes and kinetic text.

Everything is drawn in code with Pillow (no paid tools, no downloads, no stock art). In Shorts the
guide character and a prop stand on a small "stage" strip just above the caption band, so the
visual above keeps its space and nothing sits under the captions or the app's buttons.

- Guide: a round-bodied character in the channel's accent colour. It hops in on the first scene,
  bounces while idle, blinks, and changes pose with the scene (waves on the hook, points at numbers
  and lists, shrugs at comparisons, looks worried at warnings). It never talks, so there is no
  lip-sync to get wrong: it reacts with a surprised mouth when something new pops onto the screen.
- Props: picked from the scene's words (coins, chart, calendar, shield, clock for options; heart,
  apple, dumbbell, moon, water, shoe for health). They pop in with an overshoot and keep moving.
- Shapes: a ring and rays burst each time something new appears (the same moments as the clicks),
  and a few soft shapes drift in the background.

Turned on per channel with `animation: {enabled: true}` in the channel config (see docs/animation.md).
"""
from __future__ import annotations

import math
import random
import re

from PIL import Image, ImageDraw

SS = 2  # supersampling for smooth edges


# ---------- easing ----------

def clamp(t: float) -> float:
    return max(0.0, min(1.0, t))


def back(t: float, k: float = 1.70158) -> float:
    """Ease out with overshoot (pop)."""
    t = clamp(t) - 1
    return 1 + (k + 1) * t ** 3 + k * t ** 2


def elastic(t: float) -> float:
    t = clamp(t)
    if t in (0.0, 1.0):
        return t
    return 2 ** (-10 * t) * math.sin((t * 10 - 0.75) * (2 * math.pi / 3)) + 1


def ease(t: float) -> float:
    t = clamp(t)
    return 1 - (1 - t) ** 3


def _mix(a, b, k):
    return tuple(int(x + (y - x) * k) for x, y in zip(a, b))


def _dark(c, k=0.45):
    return _mix(c, (0, 0, 0), k)


# ---------- props ----------

FINANCE_PROPS = [
    ("coins", r"premium|income|cash|collect|dollar|\$|pay|profit|credit|dividend|money|earn"),
    ("chart", r"chart|price|stock|rise|grow|gain|trend|rally|up|delta|volatil|\biv\b|move"),
    ("calendar", r"expir|day|week|month|dte|date|earnings|time|calendar|leaps?\b|year"),
    ("shield", r"risk|protect|loss|lose|safe|hedge|stop|downside|assign|crash|danger"),
    ("target", r"strike|target|goal|level|price you|aim|choose|pick"),
]
HEALTH_PROPS = [
    ("heart", r"heart|blood pressure|bp\b|pulse|cholesterol|cardio|artery|beat"),
    ("apple", r"food|eat|meal|diet|fiber|sugar|carb|fruit|vegetable|protein|nutrition|snack|breakfast"),
    ("dumbbell", r"muscle|strength|lift|weight|exercise|train|workout|squat|resist"),
    ("moon", r"sleep|night|bed|rest|tired|insomnia|nap"),
    ("water", r"water|drink|hydrat|thirst|alcohol|coffee|tea"),
    ("shoe", r"walk|step|run|move|active|cardio|steps"),
    ("clock", r"minute|hour|time|daily|week|habit|morning|routine|age|40|50|60"),
]
FALLBACK = {"finance": ["coins", "chart", "target"],
            "health": ["heart", "shoe", "clock", "apple"]}


def pick_prop(text: str, channel: str, idx: int) -> str:
    text = (text or "").lower()
    table = HEALTH_PROPS if channel == "health" else FINANCE_PROPS
    for name, pat in table:
        if re.search(pat, text):
            return name
    pool = FALLBACK["health" if channel == "health" else "finance"]
    return pool[idx % len(pool)]


# ---------- the cast ----------

POSES = {
    "title": "wave", "stat": "point", "range": "point", "bars": "point", "line_chart": "point",
    "list": "present", "table": "present", "tree": "present", "payoff": "think",
    "compare": "shrug", "myth_fact": "shrug", "alert": "worried", "footage": "wave",
}


class Cast:
    """Draws the guide, props and shapes onto a finished frame (RGB, in place)."""

    def __init__(self, W: int, H: int, theme: dict, channel: str = "finance", seed: int = 5):
        self.W, self.H, self.t = W, H, theme
        self.channel = channel
        self.s = min(W, H) / 1080
        self.portrait = H > W
        light = theme.get("surface") == "light"
        self.body = theme["accent"]
        self.line = theme["ink"] if light else _dark(theme.get("bg_top", (10, 20, 40)), 0.4)
        self.white = (255, 255, 255)
        self.pupil = theme["ink"] if light else (14, 24, 46)
        self.shadow = _mix(theme.get("bg_bottom", theme.get("paper", (240, 240, 240))), (0, 0, 0), 0.18)
        self.cheek = _mix(self.body, (255, 120, 120), 0.35)
        # The stage: a strip between the visual and the caption band (portrait), or the lower left (landscape)
        if self.portrait:
            self.ground = int(H * 0.63)
            self.char_h = int(H * 0.14)
            self.char_x = int(W * 0.17)
            self.prop_x = int(W * 0.83)
        else:
            self.ground = int(H * 0.93)
            self.char_h = int(H * 0.2)
            self.char_x = int(W * 0.07)
            self.prop_x = int(W * 0.93)
        self._bokeh = None
        rng = random.Random(seed)
        self.floaters = [(rng.random(), rng.random(), rng.uniform(10, 26), rng.uniform(0.01, 0.03),
                          rng.choice(["circle", "tri", "plus", "ring"]), rng.uniform(0, 6.28)) for _ in range(9)]

    # ----- public -----

    def background_shapes(self, img: Image.Image, t: float) -> None:
        """Soft out-of-focus lights (bokeh) drifting slowly behind the visual."""
        if self._bokeh is None:
            self._bokeh = _bokeh_layer(self.W, self.H, self.t)
        bw, bh = self._bokeh.size
        dx = int((bw - self.W) / 2 + math.sin(t * 0.25) * (bw - self.W) / 2)
        dy = int((bh - self.H) / 2 + math.cos(t * 0.2) * (bh - self.H) / 2)
        crop = self._bokeh.crop((dx, dy, dx + self.W, dy + self.H))
        img.paste(crop, (0, 0), crop)

    def draw(self, img: Image.Image, kind: str, text: str, t: float, dur: float, idx: int,
             cues: list[float] | None = None, first: bool = False, hook: bool = False,
             compact: bool = False, _prop: bool = True, guide: bool = True) -> None:
        """Guide + prop + bursts for one frame of a scene. t: seconds into the scene.
        compact: a busy visual needs more height, so the guide and prop are drawn smaller."""
        if compact and self.portrait:  # smaller, at the right edge, no prop: the visual and its footnote need the room
            full, fx = self.char_h, self.char_x
            self.char_h, self.char_x = int(full * 0.68), int(self.W * 0.9)
            try:
                if not guide:
                    return None
                return self.draw(img, kind, text, t, dur, idx, cues, first, hook, False, _prop=False)
            finally:
                self.char_h, self.char_x = full, fx
        cues = sorted(cues or [])
        pose = POSES.get(kind, "present")
        # A pop happens at each cue: the guide reacts, a burst goes off by the prop
        since = min([t - c for c in cues if t >= c] or [99.0])
        # Entrance: hop in from the left on the first scene; a small hop at each later scene change
        if first:
            enter = ease(t / 0.55)
            x = -self.char_h + (self.char_x + self.char_h) * back(t / 0.55, 1.2)
            hop = math.sin(clamp(t / 0.55) * math.pi) * 0.35 * self.char_h if enter < 1 else 0
        else:
            x = self.char_x
            hop = math.sin(clamp(t / 0.35) * math.pi) * 0.18 * self.char_h
        bounce = abs(math.sin(t * math.pi * 1.25)) * 0.05 * self.char_h
        react = math.exp(-since * 9) if since < 0.6 else 0.0
        jump = math.sin(clamp(since / 0.3) * math.pi) * 0.12 * self.char_h if since < 0.3 else 0
        y = self.ground - hop - bounce - jump
        squash = 1 + 0.08 * math.cos(t * math.pi * 2.5) * (1 if hop == 0 and jump == 0 else 0)
        if since < 0.12:
            squash = 0.9
        if guide:
            self._shadow(img, x, hop + bounce + jump)
            self._guide(img, x, y, pose, t, squash, react, hook)
        if _prop:
            self._prop(img, pick_prop(text, self.channel, idx), t, since)
        if _prop and since < 0.7:
            self._burst(img, self.prop_x, self.ground - self.char_h * 0.55, since / 0.7)
        if hook and t < 1.6:
            self._confetti(img, t)

    def end_wave(self, img: Image.Image, t: float) -> None:
        """End card: the guide hops and waves goodbye, centred under the end card's text (the end card
        has no captions, and this stays above the app's title and buttons)."""
        x = self.W / 2 if self.portrait else self.char_x
        ground = int(self.H * 0.82) if self.portrait else self.ground
        hop = math.sin(clamp(t / 0.4) * math.pi) * 0.25 * self.char_h
        bounce = abs(math.sin(t * math.pi * 1.6)) * 0.05 * self.char_h
        old, self.ground = self.ground, ground
        try:
            self._shadow(img, x, hop + bounce)
            self._guide(img, x, ground - hop - bounce, "wave", t, 1.0, 0.0, True)
        finally:
            self.ground = old

    # ----- the guide -----

    def _shadow(self, img, x, lift):
        d = ImageDraw.Draw(img)
        w = self.char_h * 0.42 * max(0.55, 1 - lift / self.char_h)
        h = self.char_h * 0.06
        g = self.ground
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(layer).ellipse([x - w, g - h, x + w, g + h], fill=self.shadow + (110,))
        img.paste(layer, (0, 0), layer)
        del d

    def _guide(self, img, cx, foot_y, pose, t, squash, react, hook):
        """A round flat character. (cx, foot_y) = bottom centre of its feet."""
        h = self.char_h
        box = int(h * 1.9)
        S = SS
        layer = Image.new("RGBA", (box * S, box * S), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        ox, oy = box / 2, box * 0.92  # local feet point
        lw = max(2, int(h * 0.035)) * S

        def P(x, y):
            return ((ox + x) * S, (oy + y) * S)

        body_w = h * 0.62 * (2 - squash) ** 0.5
        body_h = h * 0.78 * squash
        leg = h * 0.13
        top = -leg - body_h
        # legs and feet
        for side in (-1, 1):
            lx = side * body_w * 0.22
            d.line([P(lx, -leg - 4), P(lx, -h * 0.02)], fill=self.line + (255,), width=lw * 2)
            fx0, fy0 = P(lx - h * 0.02 + side * h * 0.05 - h * 0.06, -h * 0.05)
            fx1, fy1 = P(lx + side * h * 0.05 + h * 0.07, h * 0.01)
            d.ellipse([fx0, fy0, fx1, fy1], fill=self.line + (255,))
        # arms (behind the body edge, drawn after body for the near arm)
        shoulder_y = top + body_h * 0.48
        arms = self._arm_angles(pose, t, react)
        # body
        d.ellipse([*P(-body_w / 2, top), *P(body_w / 2, -leg)], fill=self.body + (255,), outline=self.line + (255,),
                  width=lw)
        # belly patch
        d.ellipse([*P(-body_w * 0.28, top + body_h * 0.55), *P(body_w * 0.28, -leg - body_h * 0.08)],
                  fill=_mix(self.body, (255, 255, 255), 0.35) + (255,))
        if self.channel == "health":  # a small heart on the belly
            hx, hy, hr = 0, top + body_h * 0.72, body_h * 0.07
            self._heart_shape(d, P(hx, hy), hr * S, self.t.get("warn", (224, 49, 49)))
        else:  # a little gold coin badge with a dollar sign... drawn as a ring + bar
            r = body_h * 0.08
            cx0, cy0 = P(0, top + body_h * 0.72)
            d.ellipse([cx0 - r * S, cy0 - r * S, cx0 + r * S, cy0 + r * S], outline=self.line + (255,), width=lw)
            d.line([(cx0, cy0 - r * 0.6 * S), (cx0, cy0 + r * 0.6 * S)], fill=self.line + (255,), width=lw)
        for side, ang in ((-1, arms[0]), (1, arms[1])):
            sx = side * body_w * 0.46
            L = h * 0.3
            ex = sx + side * L * math.cos(ang)
            ey = shoulder_y - L * math.sin(ang)
            d.line([P(sx, shoulder_y), P(ex, ey)], fill=self.line + (255,), width=lw * 2)
            hr = h * 0.055
            hx, hy = P(ex, ey)
            d.ellipse([hx - hr * S, hy - hr * S, hx + hr * S, hy + hr * S], fill=self.body + (255,),
                      outline=self.line + (255,), width=lw)
        # face
        tilt = {"shrug": 0.06, "think": -0.05, "worried": 0.0}.get(pose, 0.0) * body_w
        if pose == "worried":
            tilt = math.sin(t * 18) * 0.02 * body_w
        ey_ = top + body_h * 0.33
        ex_ = body_w * 0.17
        blink = (t % 3.1) < 0.12
        er = h * 0.075
        look = (h * 0.018, -h * 0.012) if pose in ("point", "present") else (0, 0)
        for side in (-1, 1):
            ex0, ey0 = P(tilt + side * ex_, ey_)
            if blink:
                d.line([(ex0 - er * S, ey0), (ex0 + er * S, ey0)], fill=self.line + (255,), width=lw)
            else:
                k = 1 + 0.25 * react
                d.ellipse([ex0 - er * S, ey0 - er * S * 1.15 * k, ex0 + er * S, ey0 + er * S * 1.15 * k],
                          fill=self.white + (255,), outline=self.line + (255,), width=max(1, lw // 2))
                pr = er * 0.5
                px, py = ex0 + look[0] * S, ey0 + look[1] * S
                d.ellipse([px - pr * S, py - pr * S, px + pr * S, py + pr * S], fill=self.pupil + (255,))
                d.ellipse([px - pr * 0.35 * S + pr * 0.3 * S, py - pr * 0.7 * S, px + pr * 0.25 * S + pr * 0.3 * S,
                           py - pr * 0.1 * S], fill=self.white + (255,))
            # brows
            by = ey0 - er * S * 1.7
            slant = {"worried": -0.5, "think": 0.3}.get(pose, 0.0) * side
            raise_ = react * er * 0.6 * S
            d.line([(ex0 - er * S, by - raise_ + slant * er * S * 0.6), (ex0 + er * S, by - raise_ - slant * er * S * 0.6)],
                   fill=self.line + (255,), width=lw)
        # cheeks
        for side in (-1, 1):
            cx1, cy1 = P(tilt + side * body_w * 0.3, ey_ + h * 0.1)
            r = h * 0.04
            d.ellipse([cx1 - r * S, cy1 - r * 0.6 * S, cx1 + r * S, cy1 + r * 0.6 * S], fill=self.cheek + (200,))
        # mouth: smile; "o" when surprised by a pop; wobbly line when worried
        mx, my = P(tilt, ey_ + h * 0.12)
        mw = h * 0.1 * S
        if react > 0.6 or (hook and t < 0.35):
            r = h * 0.045 * S * (0.6 + 0.6 * react)
            d.ellipse([mx - r * 0.8, my - r, mx + r * 0.8, my + r], fill=_dark(self.line, 0.2) + (255,))
        elif pose == "worried":
            d.arc([mx - mw, my, mx + mw, my + mw], 200, 340, fill=self.line + (255,), width=lw)
        else:
            d.arc([mx - mw, my - mw * 0.9, mx + mw, my + mw * 0.6], 20, 160, fill=self.line + (255,), width=lw)
        if pose == "think":  # thought dots
            for k in range(3):
                if (t * 2.2) % 3 >= k:
                    r = h * (0.02 + 0.012 * k)
                    tx, ty = P(body_w * 0.55 + k * h * 0.09, top - h * 0.05 - k * h * 0.08)
                    d.ellipse([tx - r * S, ty - r * S, tx + r * S, ty + r * S], fill=self.white + (230,),
                              outline=self.line + (255,), width=max(1, lw // 2))
        small = layer.resize((box, box), Image.LANCZOS)
        img.paste(small, (int(cx - ox), int(foot_y - oy)), small)

    def _arm_angles(self, pose, t, react):
        """Angles (radians from horizontal, outward) for the left and right arm."""
        down = -1.1
        if pose == "wave":
            return down, 1.15 + 0.45 * math.sin(t * 9)
        if pose == "point":  # right arm up toward the visual, a jab on each pop
            return down, 0.75 + 0.25 * react + 0.05 * math.sin(t * 3)
        if pose == "present":  # open palm toward the content, small taps
            return down + 0.1 * math.sin(t * 2), 0.25 + 0.15 * abs(math.sin(t * 4)) + 0.3 * react
        if pose == "shrug":
            k = 0.5 + 0.5 * math.sin(t * 2.4)
            return 0.15 + 0.35 * k, 0.15 + 0.35 * k
        if pose == "worried":
            return 1.35 + 0.08 * math.sin(t * 14), 1.35 + 0.08 * math.sin(t * 14 + 1)
        if pose == "think":
            return down, 2.35
        return down, down

    # ----- props -----

    def _prop(self, img, name, t, since):
        s = self.char_h / 175  # prop scale follows the guide
        cx = self.prop_x
        base = self.ground
        size = int(self.char_h * 2.4)
        S = SS
        layer = Image.new("RGBA", (size * S, size * S), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        o = size / 2
        k = back((t - 0.25) / 0.45)  # pops in
        if k <= 0.01:
            return
        bob = math.sin(t * 2.2) * 6 * s
        pulse = 1 + 0.08 * math.exp(-since * 5) if since < 2 else 1.0
        acc, ink, white = self.t["accent"], self.line, (255, 255, 255)
        lw = max(2, int(7 * s)) * S
        sc = k * pulse

        def P(x, y):
            return ((o + x * sc) * S, (o + y * sc) * S)

        def R(x0, y0, x1, y1):
            (a, b), (c, e) = P(x0, y0), P(x1, y1)
            return [min(a, c), min(b, e), max(a, c), max(b, e)]

        warn = self.t.get("warn", (224, 49, 49))
        good = self.t.get("good", (0, 168, 107))
        if name == "coins":  # stack of three coins dropping in one by one
            for i in range(3):
                drop = back((t - 0.25 - 0.18 * i) / 0.35)
                if drop <= 0:
                    continue
                yy = 70 - i * 34 - (1 - min(drop, 1)) * 160
                d.ellipse(R(-62, yy - 20, 62, yy + 26), fill=_dark(acc, 0.25) + (255,), outline=ink + (255,), width=lw)
                d.ellipse(R(-62, yy - 32, 62, yy + 14), fill=acc + (255,), outline=ink + (255,), width=lw)
            d.text(P(0, -40), "$", fill=ink + (255,), anchor="mm", font=_font(int(52 * s * sc * S)))
        elif name == "chart":
            d.rounded_rectangle(R(-80, -70, 80, 80), radius=int(16 * s * S), fill=white + (255,), outline=ink + (255,),
                                width=lw)
            prog = clamp((t - 0.5) / 1.0)
            pts = [(-60, 50), (-25, 15), (5, 30), (55, -40)]
            seg = [P(*pts[0])]
            for a, b in zip(pts, pts[1:]):
                seg.append(P(a[0] + (b[0] - a[0]) * min(1, prog * 3), a[1] + (b[1] - a[1]) * min(1, prog * 3)))
                prog = max(0, prog - 1 / 3)
            d.line(seg, fill=good + (255,), width=lw + S * 2, joint="curve")
            if t > 1.4:
                x, y = P(55, -40)
                r = 18 * s * sc * S
                d.polygon([(x + r, y), (x - r * 0.6, y - r * 0.9), (x - r * 0.6, y + r * 0.9)], fill=good + (255,))
        elif name == "calendar":
            d.rounded_rectangle(R(-70, -60, 70, 75), radius=int(12 * s * S), fill=white + (255,), outline=ink + (255,), width=lw)
            d.rectangle(R(-70, -60, 70, -25), fill=warn + (255,))
            for x in (-35, 35):
                d.line([P(x, -75), P(x, -48)], fill=ink + (255,), width=lw)
            flip = int(t * 1.5) % 30 + 1
            d.text(P(0, 25), str(flip), fill=ink + (255,), anchor="mm", font=_font(int(60 * s * sc * S)))
        elif name == "shield":
            wob = math.sin(t * 3) * 4
            pts = [P(-60 + wob, -70), P(60 + wob, -70), P(60, 0), P(0, 75), P(-60, 0)]
            d.polygon(pts, fill=acc + (255,), outline=ink + (255,), width=lw)
            d.line([P(-28, 0), P(-6, 24), P(32, -24)], fill=white + (255,), width=lw * 2, joint="curve")
        elif name == "target":
            for r, c in ((75, warn), (52, white), (30, warn), (10, white)):
                d.ellipse(R(-r, -r, r, r), fill=c + (255,), outline=ink + (255,), width=max(S, lw // 2))
            fly = back((t - 0.6) / 0.4)
            if fly > 0:
                ax = -150 + 150 * min(fly, 1.05)
                d.line([P(ax - 70, -30 * (1 - min(fly, 1))), P(ax, 0)], fill=ink + (255,), width=lw)
                d.polygon([P(ax - 70, -12), P(ax - 85, -22), P(ax - 85, 2)], fill=acc + (255,))
        elif name == "heart":
            beat = 1 + 0.12 * max(0, math.sin(t * 7)) ** 8 + 0.06 * max(0, math.sin(t * 7 - 0.6)) ** 8
            self._heart_shape(d, P(0, 5), 60 * s * sc * beat * S, warn, outline=ink, width=lw)
            if t > 0.9:  # ECG blip across it
                pr = clamp((t - 0.9) % 1.6 / 1.0)
                ln = [(-90, 0), (-30, 0), (-15, -35), (0, 30), (15, -10), (25, 0), (90, 0)]
                n = max(2, int(len(ln) * pr))
                d.line([P(x, y) for x, y in ln[:n]], fill=white + (255,), width=lw, joint="curve")
        elif name == "apple":
            rot = math.sin(t * 2) * 6
            d.ellipse(R(-62 + rot / 3, -45, 4, 70), fill=warn + (255,), outline=ink + (255,), width=lw)
            d.ellipse(R(-4, -45, 62 + rot / 3, 70), fill=warn + (255,), outline=ink + (255,), width=lw)
            d.line([P(0, -40), P(6 + rot, -72)], fill=ink + (255,), width=lw)
            d.ellipse(R(8 + rot, -82, 52 + rot, -58), fill=good + (255,), outline=ink + (255,), width=max(S, lw // 2))
            d.ellipse(R(-40, -25, -22, -5), fill=(255, 255, 255, 170))
        elif name == "dumbbell":
            lift = -abs(math.sin(t * 2.6)) * 22
            d.line([P(-55, lift), P(55, lift)], fill=ink + (255,), width=lw * 2)
            for x in (-70, 70):
                d.rounded_rectangle(R(x - 18, lift - 42, x + 18, lift + 42), radius=int(8 * s * S), fill=acc + (255,),
                                    outline=ink + (255,), width=lw)
        elif name == "moon":
            d.ellipse(R(-60, -60, 60, 60), fill=(250, 214, 110, 255), outline=ink + (255,), width=lw)
            d.ellipse(R(-20, -78, 90, 32), fill=(0, 0, 0, 0))
            for i in range(3):
                z = (t * 0.8 + i * 0.33) % 1.0
                d.text(P(40 + z * 40 + i * 6, -30 - z * 90), "z", fill=ink + (int(255 * (1 - z)),), anchor="mm",
                       font=_font(int((26 + 14 * i) * s * sc * S)))
        elif name == "water":
            lvl = 0.55 + 0.1 * math.sin(t * 1.5)
            top_y = 70 - 140 * lvl
            d.polygon([P(-52, -70), P(52, -70), P(40, 70), P(-40, 70)], fill=white + (255,))
            d.polygon([P(-52 + 12 * (1 - lvl), top_y), P(52 - 12 * (1 - lvl), top_y), P(40, 70), P(-40, 70)],
                      fill=(80, 170, 230, 255))
            d.polygon([P(-52, -70), P(52, -70), P(40, 70), P(-40, 70)], outline=ink + (255,), width=lw)
            for i in range(3):
                z = (t * 0.7 + i * 0.33) % 1.0
                r = 6 + 3 * i
                bx, by = -20 + i * 18, 60 - z * (60 - top_y)
                d.ellipse(R(bx - r, by - r, bx + r, by + r), outline=(255, 255, 255, 200), width=max(S, lw // 3))
        elif name == "shoe":
            step = math.sin(t * 5) * 10
            d.rounded_rectangle(R(-70, -10 + step, 75, 45 + step), radius=int(26 * s * S), fill=acc + (255,),
                                outline=ink + (255,), width=lw)
            d.rounded_rectangle(R(-70, -55 + step, 5, 25 + step), radius=int(22 * s * S), fill=acc + (255,),
                                outline=ink + (255,), width=lw)
            d.rectangle(R(-72, 38 + step, 77, 50 + step), fill=white + (255,))
            for i in range(3):
                d.line([P(-40 + i * 14, -30 + step), P(-24 + i * 14, -20 + step)], fill=white + (255,), width=lw // 2 + S)
            for i in range(3):  # speed lines
                z = (t * 2 + i * 0.3) % 1.0
                d.line([P(-95 - z * 40, -20 + i * 20), P(-80 - z * 40 - 30, -20 + i * 20)],
                       fill=ink + (int(200 * (1 - z)),), width=max(S, lw // 2))
        elif name == "clock":
            d.ellipse(R(-70, -70, 70, 70), fill=white + (255,), outline=ink + (255,), width=lw)
            for i in range(12):
                a = i * math.pi / 6
                d.line([P(58 * math.cos(a), 58 * math.sin(a)), P(66 * math.cos(a), 66 * math.sin(a))],
                       fill=ink + (255,), width=max(S, lw // 2))
            a1, a2 = t * 2.4 - math.pi / 2, t * 0.3 - math.pi / 2
            d.line([P(0, 0), P(48 * math.cos(a1), 48 * math.sin(a1))], fill=acc + (255,), width=lw)
            d.line([P(0, 0), P(32 * math.cos(a2), 32 * math.sin(a2))], fill=ink + (255,), width=lw)
            d.ellipse(R(-8, -8, 8, 8), fill=ink + (255,))
        small = layer.resize((size, size), Image.LANCZOS)
        img.paste(small, (int(cx - o), int(base - size * 0.5 - 80 * s + bob)), small)

    def _heart_shape(self, d, center, r, fill, outline=None, width=0):
        cx, cy = center
        pts = []
        for i in range(60):
            a = i / 60 * 2 * math.pi
            x = 16 * math.sin(a) ** 3
            y = -(13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a))
            pts.append((cx + x * r / 16, cy + y * r / 16))
        d.polygon(pts, fill=fill + (255,), outline=(outline + (255,)) if outline else None, width=width or 1)

    # ----- shapes -----

    def _burst(self, img, x, y, k):
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        a = int(255 * (1 - k))
        r = (40 + 120 * ease(k)) * self.s
        d.ellipse([x - r, y - r, x + r, y + r], outline=self.t["accent"] + (a,), width=max(2, int(6 * self.s * (1 - k) + 1)))
        for i in range(8):
            ang = i * math.pi / 4 + 0.3
            r0, r1 = r * 0.8, r * 1.15
            d.line([(x + r0 * math.cos(ang), y + r0 * math.sin(ang)), (x + r1 * math.cos(ang), y + r1 * math.sin(ang))],
                   fill=self.t["accent"] + (a,), width=max(2, int(6 * self.s)))
        img.paste(layer, (0, 0), layer)

    def _confetti(self, img, t):
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        rng = random.Random(42)
        cols = [self.t["accent"], self.t.get("accent2", (255, 255, 255)), (255, 255, 255)]
        a = int(255 * clamp(1.6 - t))
        for i in range(36):
            x0 = rng.uniform(0.05, 0.95) * self.W
            vy = rng.uniform(0.25, 0.6) * self.H
            y = -40 * self.s + vy * t + 0.5 * 600 * self.s * t * t * 0.3
            x = x0 + math.sin(t * 6 + i) * 25 * self.s
            w, h = rng.uniform(10, 18) * self.s, rng.uniform(5, 9) * self.s
            ang = t * rng.uniform(3, 8) + i
            pts = [(x + w * math.cos(ang) - h * math.sin(ang), y + w * math.sin(ang) + h * math.cos(ang)),
                   (x - w * math.cos(ang) - h * math.sin(ang), y - w * math.sin(ang) + h * math.cos(ang)),
                   (x - w * math.cos(ang) + h * math.sin(ang), y - w * math.sin(ang) - h * math.cos(ang)),
                   (x + w * math.cos(ang) + h * math.sin(ang), y + w * math.sin(ang) - h * math.cos(ang))]
            d.polygon(pts, fill=cols[i % 3] + (a,))
        img.paste(layer, (0, 0), layer)


def _bokeh_layer(W: int, H: int, th: dict) -> Image.Image:
    from PIL import ImageFilter
    light = th.get("surface") == "light"
    pad = int(W * 0.06)
    small = 6
    w, h = (W + 2 * pad) // small, (H + 2 * pad) // small
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    rng = random.Random(17)
    cols = [th["accent"], th.get("accent2", th["ink"]), (255, 214, 150)]
    for i in range(16):
        x, y = rng.uniform(0, w), rng.uniform(0, h * 0.9)
        r = rng.uniform(30, 110) * W / 1080 / small
        a = int(rng.uniform(18, 46) * (0.7 if light else 1))
        d.ellipse([x - r, y - r, x + r, y + r], fill=cols[i % 3] + (a,))
    layer = layer.filter(ImageFilter.GaussianBlur(3)).resize((W + 2 * pad, H + 2 * pad), Image.BILINEAR)
    return layer


def glow_card(img: Image.Image, box, color, k: float, s: float, light: bool = False) -> None:
    """A rounded, outlined card with a soft glow (the reference's stat card)."""
    from PIL import ImageFilter
    if k <= 0.02:
        return
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    w, h = (x1 - x0) * (0.85 + 0.15 * k), (y1 - y0) * (0.85 + 0.15 * k)
    x0, y0, x1, y1 = cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2
    pad = int(60 * s)
    W, H = img.size
    gl = Image.new("RGBA", (W // 4, H // 4), (0, 0, 0, 0))
    ImageDraw.Draw(gl).rounded_rectangle([x0 / 4, y0 / 4, x1 / 4, y1 / 4], radius=int(36 * s / 4),
                                         outline=color + (int(170 * k),), width=max(2, int(14 * s / 4)))
    gl = gl.filter(ImageFilter.GaussianBlur(max(2, pad / 8))).resize((W, H), Image.BILINEAR)
    img.paste(gl, (0, 0), gl)
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    fill = (255, 255, 255, int(170 * k)) if light else (6, 12, 26, int(170 * k))
    d.rounded_rectangle([x0, y0, x1, y1], radius=int(36 * s), fill=fill, outline=color + (int(255 * k),),
                        width=max(3, int(7 * s)))
    img.paste(layer, (0, 0), layer)


def progress_pill(img: Image.Image, n: int, of: int, th: dict, s: float, y: int, t: float) -> None:
    """'2 / 6' with dots, in a rounded pill near the top (the reference's progress counter)."""
    if of < 2:
        return
    d0 = ImageDraw.Draw(img)
    f = _font(int(40 * s))
    label = f"{n} / {of}"
    tw = d0.textlength(label, font=f)
    dot, gap = 12 * s, 16 * s
    w = tw + 40 * s + of * (dot + gap) + 30 * s
    h = 64 * s
    x0 = img.size[0] / 2 - w / 2
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    light = th.get("surface") == "light"
    d.rounded_rectangle([x0, y - h / 2, x0 + w, y + h / 2], radius=int(h / 2),
                        fill=(255, 255, 255, 150) if light else (0, 0, 0, 110),
                        outline=th["muted"] + (200,), width=max(2, int(3 * s)))
    d.text((x0 + 30 * s, y), label, font=f, fill=th["ink"] + (255,), anchor="lm")
    x = x0 + 30 * s + tw + 26 * s
    pop = back(t / 0.4)
    for i in range(of):
        r = dot / 2 * (1 + 0.5 * max(0, pop - 1) * 4 if i == n - 1 else 1)
        on = i == n - 1
        d.ellipse([x - r, y - r, x + r, y + r], fill=(th["accent"] if on else th["muted"]) + (255 if on else 150,))
        x += dot + gap
    img.paste(layer, (0, 0), layer)


_fonts: dict = {}


def _font(size: int):
    from pathlib import Path

    from PIL import ImageFont
    size = max(8, int(size))
    if size not in _fonts:
        f = ImageFont.truetype(str(Path(__file__).resolve().parent.parent / "assets" / "fonts" / "Montserrat-Bold.ttf"), size)
        _fonts[size] = f
    return _fonts[size]


def settings(cfg: dict | None, fmt: str = "short") -> dict | None:
    """The channel's animation settings when the 2D style is on for this format, else None."""
    a = (cfg or {}).get("animation") or {}
    if not a.get("enabled"):
        return None
    if fmt not in (a.get("formats") or ["short"]):
        return None
    return a
