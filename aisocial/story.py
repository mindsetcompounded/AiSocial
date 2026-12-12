"""Story scenes: full-screen 2D cartoon scenes with flat people, places and big props.

The "story" visual kind acts the narration out instead of charting it: one or two cartoon people
in a setting (office, city, kitchen, gym, clinic...), doing something (walking in, pointing,
counting money, lifting, cheering, worrying), with big props that pop or fall in, a speech bubble
and a short headline banner. All drawn in code with Pillow, in the channel's colours.

Layout (9:16): the headline banner sits near the top, the floor line at 62% of the height so the
people's feet stay above the caption band; the floor fills the rest under the captions.
"""
from __future__ import annotations

import math
import random
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .cartoon import back, clamp, ease

FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"

SETTINGS = ["street", "office", "city", "home", "kitchen", "gym", "bedroom", "clinic", "bank", "park",
            "trading_desk", "stage"]
LOOKS = ["man_suit", "woman_suit", "man_casual", "woman_casual", "older_man", "older_woman",
         "doctor_man", "doctor_woman", "man_workout", "woman_workout"]
ACTIONS = ["idle", "talk", "point", "wave", "shrug", "cheer", "think", "sad", "worried", "surprised",
           "walk_in", "typing", "count_money", "lift", "eat", "run", "sleepy"]
PROPS = ["money_stack", "money_bag", "gold_bars", "coins", "piggy_bank", "chart_up", "chart_down",
         "phone", "laptop", "calendar", "briefcase", "house", "receipt", "trophy", "warning",
         "lightbulb", "clock", "heart", "apple", "salad", "dumbbell", "water", "scale", "bp_monitor",
         "coffee", "shoe", "clipboard", "moon"]

SKIN = [(244, 205, 170), (226, 178, 135), (196, 140, 100), (150, 100, 70), (110, 72, 50)]
HAIR = [(40, 30, 26), (90, 60, 36), (150, 110, 60), (30, 30, 34), (190, 140, 80)]
GREY = (196, 196, 200)
WOOD = (176, 124, 82)
PLANT = (64, 160, 96)
WHITE = (255, 255, 255)


def _mix(a, b, k):
    return tuple(int(x + (y - x) * k) for x, y in zip(a, b))


def _font(size: int, bold=True):
    return _ff(max(8, int(size)), bold)


_FONT_FILES = {True: "Montserrat-Bold.ttf", False: "Montserrat-SemiBold.ttf"}


def use_fonts(bold: str | None = None, semibold: str | None = None) -> None:
    """A channel in another script (e.g. Tamil) swaps the speech-bubble fonts for ones that cover it."""
    _FONT_FILES[True] = bold or "Montserrat-Bold.ttf"
    _FONT_FILES[False] = semibold or "Montserrat-SemiBold.ttf"
    _ff.cache_clear()


@lru_cache(maxsize=64)
def _ff(size, bold):
    return ImageFont.truetype(str(FONTS / _FONT_FILES[bool(bold)]), size)


class Colors:
    """Scene colours from the channel theme (navy/gold/white, or mint/teal/emerald)."""

    def __init__(self, th: dict):
        self.light = th.get("surface") == "light"
        self.accent = th["accent"]
        self.ink = th["ink"]
        self.warn = th.get("warn", (224, 49, 49))
        self.good = th.get("good", (0, 168, 107))
        if self.light:
            base = th.get("paper", (245, 251, 248))
            self.wall = _mix(base, th["accent"], 0.10)
            self.wall2 = _mix(base, th["accent"], 0.20)
            self.floor = _mix(_mix(th["ink"], th["accent"], 0.4), WHITE, 0.55)
            self.floor2 = _mix(self.floor, WHITE, 0.2)
            self.trim = _mix(th["ink"], WHITE, 0.25)
            self.sky = (196, 232, 244)
            self.sky2 = (236, 248, 250)
            self.outline = _mix(th["ink"], (0, 0, 0), 0.3)
            self.shirt = [th["accent"], _mix(th["ink"], WHITE, 0.2), (90, 140, 210), (240, 170, 70)]
            self.suit = _mix(th["ink"], (0, 0, 0), 0.1)
        else:
            top, bot = th.get("bg_top", (8, 18, 38)), th.get("bg_bottom", (18, 40, 72))
            self.wall = _mix(bot, WHITE, 0.06)
            self.wall2 = _mix(bot, WHITE, 0.14)
            self.floor = _mix(top, (0, 0, 0), 0.25)
            self.floor2 = _mix(top, WHITE, 0.05)
            self.trim = _mix(bot, WHITE, 0.3)
            self.sky = _mix(top, (0, 0, 0), 0.2)
            self.sky2 = _mix(bot, (60, 80, 140), 0.4)
            self.outline = (12, 16, 28)
            self.shirt = [WHITE, th["accent"], (120, 170, 230), (230, 110, 90)]
            self.suit = _mix(top, (40, 50, 70), 0.5)
        self.pants = (46, 56, 80) if not self.light else _mix(th["ink"], (40, 50, 70), 0.4)


# ---------- people ----------

class Person:
    """A flat cartoon person, front view, drawn from joint angles."""

    def __init__(self, look: str, seed: int, col: Colors):
        rng = random.Random(seed)
        self.look = look if look in LOOKS else "man_casual"
        self.female = "woman" in self.look
        self.older = self.look.startswith("older")
        self.skin = SKIN[rng.randrange(len(SKIN))]
        self.hair = GREY if self.older else HAIR[rng.randrange(len(HAIR))]
        self.hair_style = (rng.choice(["long", "bun", "bob"]) if self.female
                           else rng.choice(["short", "short", "side", "bald"] if self.older else ["short", "side", "curly"]))
        if self.older and self.female:
            self.hair_style = rng.choice(["bob", "bun"])
        self.col = col
        self.glasses = self.older or rng.random() < 0.2
        if "suit" in self.look:
            self.top, self.jacket, self.tie = WHITE, col.suit, col.accent
        elif "doctor" in self.look:
            self.top, self.jacket, self.tie = (80, 180, 170), (250, 252, 252), None
        elif "workout" in self.look:
            self.top, self.jacket, self.tie = col.accent, None, None
        else:
            self.top, self.jacket, self.tie = col.shirt[rng.randrange(len(col.shirt))], None, None
        self.pants = (60, 60, 66) if "workout" in self.look else col.pants
        if self.older and not self.jacket:
            self.jacket = rng.choice([(120, 90, 70), (90, 100, 120)])

    def draw(self, img: Image.Image, x: float, feet: float, h: float, pose: dict, face: dict) -> None:
        """Draw at (x, feet) with height h. pose: joint angles in degrees (0 = straight down,
        positive = away from the body / forward up). face: mouth, eyes, brows, extras."""
        S = 2
        u = h / 100.0
        W = int(110 * u)
        Hh = int(118 * u)
        layer = Image.new("RGBA", (W * S, Hh * S), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        ox, oy = W / 2, Hh - 4 * u  # local feet point
        lean = pose.get("lean", 0.0)
        bob = pose.get("bob", 0.0) * u
        ol = self.col.outline + (255,)
        lw = max(2, int(1.6 * u * S))

        def P(px, py):
            return ((ox + px * u) * S, (oy + py * u - bob) * S)

        def limb(a, b, width, color):
            d.line([P(*a), P(*b)], fill=color + (255,), width=int(width * u * S))
            for q in (a, b):
                r = width * u * S / 2
                cx, cy = P(*q)
                d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=color + (255,))

        def seg(origin, ang, length):
            a = math.radians(ang)
            return origin[0] + length * math.sin(a), origin[1] + length * math.cos(a)

        # legs
        hip_y = -44
        shorts = "workout" in self.look
        for side in (-1, 1):
            hip = (side * 6 + lean * 0.2, hip_y)
            swing = pose.get("l_thigh" if side < 0 else "r_thigh", 0)
            lift = max(0.0, swing) * 0.35  # a stepping leg lifts its foot
            knee = seg(hip, side * 3 + swing * 0.15, 22 - lift * 0.4)
            foot = seg(knee, side * 2 - swing * 0.1, 21 - lift * 0.6)
            limb(hip, knee, 10.5, self.pants if not shorts else self.pants)
            limb(knee, foot, 9.5, self.pants if not shorts else self.skin)
            fx, fy = P(*foot)
            d.ellipse([fx - 7 * u * S + side * 3 * u * S, fy - 3.4 * u * S, fx + 7 * u * S + side * 3 * u * S,
                       fy + 3.4 * u * S], fill=(36, 36, 44, 255) if not shorts else (250, 250, 250, 255), outline=ol, width=lw)
        # torso
        sh_y = -76
        tx = lean
        torso = [P(tx - 15, sh_y), P(tx + 15, sh_y), P(tx + 12, hip_y + 2), P(tx - 12, hip_y + 2)]
        body_col = self.jacket or self.top
        d.polygon(torso, fill=body_col + (255,), outline=ol, width=lw)
        d.rounded_rectangle([*P(tx - 15.5, sh_y - 1), *P(tx + 15.5, sh_y + 8)], radius=int(5 * u * S), fill=body_col + (255,))
        if self.jacket and "doctor" not in self.look:  # shirt V and tie
            d.polygon([P(tx - 6, sh_y), P(tx + 6, sh_y), P(tx, sh_y + 16)], fill=self.top + (255,))
            if self.tie:
                d.polygon([P(tx - 2, sh_y + 2), P(tx + 2, sh_y + 2), P(tx + 3, sh_y + 20), P(tx, sh_y + 24),
                           P(tx - 3, sh_y + 20)], fill=self.tie + (255,))
            d.line([P(tx - 6, sh_y), P(tx - 2, hip_y)], fill=ol, width=lw)
            d.line([P(tx + 6, sh_y), P(tx + 2, hip_y)], fill=ol, width=lw)
        if "doctor" in self.look:
            d.polygon([P(tx - 7, sh_y), P(tx + 7, sh_y), P(tx + 5, hip_y), P(tx - 5, hip_y)], fill=self.top + (255,))
            d.arc([*P(tx - 9, sh_y - 2), *P(tx + 9, sh_y + 22)], 20, 160, fill=(60, 60, 70, 255), width=lw)
            cx, cy = P(tx, sh_y + 22)
            r = 2.2 * u * S
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(150, 150, 160, 255))
        if self.jacket is None and "workout" not in self.look:
            d.line([P(tx - 4, sh_y + 1), P(tx, sh_y + 6), P(tx + 4, sh_y + 1)], fill=ol, width=lw)
        # belt
        d.line([P(tx - 12, hip_y + 1), P(tx + 12, hip_y + 1)], fill=_mix(self.pants, (0, 0, 0), 0.3) + (255,), width=lw * 2)
        # arms (upper from shoulder, fore from elbow); hand item drawn by caller via face["hold"]
        hands = {}
        for side in (-1, 1):
            k = "l" if side < 0 else "r"
            sh = (tx + side * 15, sh_y + 4)
            up = pose.get(f"{k}_up", 8)
            fo = pose.get(f"{k}_fo", 8)
            elbow = seg(sh, side * up, 17)
            hand = seg(elbow, side * fo, 15)
            sleeve = body_col if not ("workout" in self.look) else self.skin
            limb(sh, elbow, 8.5, sleeve)
            limb(elbow, hand, 7.5, sleeve if self.jacket or self.look.startswith("doctor") else self.skin)
            hx, hy = P(*hand)
            r = 4.2 * u * S
            d.ellipse([hx - r, hy - r, hx + r, hy + r], fill=self.skin + (255,), outline=ol, width=lw)
            hands[k] = (x + hand[0] * u, feet + hand[1] * u - bob)
        # neck + head
        tilt = pose.get("tilt", 0.0)
        hx, hy = tx + tilt * 0.15, sh_y - 15 + pose.get("nod", 0)
        d.rectangle([*P(hx - 3.5, sh_y - 6), *P(hx + 3.5, sh_y + 1)], fill=_mix(self.skin, (0, 0, 0), 0.1) + (255,))
        R = 15.0
        if self.hair_style in ("long", "bob"):  # hair behind the head, down the sides
            low = R * (1.25 if self.hair_style == "long" else 0.7)
            d.ellipse([*P(hx - R * 1.08, hy - R * 1.1), *P(hx + R * 1.08, hy + R * 0.5)], fill=self.hair + (255,))
            for side in (-1, 1):
                d.rounded_rectangle([*P(hx + side * R * 1.08 - (R * 0.55 if side > 0 else 0), hy - R * 0.2),
                                     *P(hx + side * R * 1.08 + (R * 0.55 if side < 0 else 0), hy + low)],
                                    radius=int(5 * u * S), fill=self.hair + (255,))
        cx, cy = P(hx, hy)
        rr = R * u * S
        d.ellipse([cx - rr * 0.92, cy - rr, cx + rr * 0.92, cy + rr * 1.02], fill=self.skin + (255,), outline=ol, width=lw)
        for side in (-1, 1):  # ears
            ex, ey = P(hx + side * R * 0.92, hy + 1)
            d.ellipse([ex - 2.4 * u * S, ey - 3.4 * u * S, ex + 2.4 * u * S, ey + 3.4 * u * S], fill=self.skin + (255,),
                      outline=ol, width=lw)
        self._hair(d, P, hx, hy, R, u, S)
        self._face(d, P, hx, hy, R, u, S, face, lw, ol)
        small = layer.resize((W, Hh), Image.LANCZOS)
        img.paste(small, (int(x - ox), int(feet - oy)), small)
        self.hands = hands
        self.head = (x + hx * u, feet + hy * u - bob)
        self.head_r = R * u

    def _hair(self, d, P0, hx, hy, R, u, S):
        k = R / 12.5

        def P(px, py):
            return P0(hx + (px - hx) * k if abs(px - hx) < R * 0.6 else px, hy + (py - hy) * k if abs(py - hy) < R * 0.6 else py)
        c = self.hair + (255,)
        st = self.hair_style
        if st == "bald":
            for side in (-1, 1):
                d.pieslice([*P(hx + side * R * 0.95 - 4, hy - 4), *P(hx + side * R * 0.95 + 4, hy + 6)], 0, 360, fill=c)
            return
        if st == "curly":
            for i in range(7):
                a = math.pi + i * math.pi / 6
                x, y = hx + R * 0.82 * math.cos(a), hy - 3 + R * 0.75 * math.sin(a)
                d.ellipse([*P(x - 4.6, y - 4.6), *P(x + 4.6, y + 4.6)], fill=c)
            return
        d.chord([*P(hx - R * 0.98, hy - R * 1.08), *P(hx + R * 0.98, hy + R * 0.55)], 180, 360, fill=c)
        if st == "side":
            d.polygon([P(hx - R * 0.9, hy - 2), P(hx + R * 0.4, hy - R * 0.9), P(hx + R * 0.95, hy - 3)], fill=c)
        elif st == "short":
            d.rectangle([*P(hx - R * 0.95, hy - 5), *P(hx - R * 0.72, hy + 1)], fill=c)
            d.rectangle([*P(hx + R * 0.72, hy - 5), *P(hx + R * 0.95, hy + 1)], fill=c)
        elif st == "bun":
            d.ellipse([*P(hx - 5.5, hy - R - 9), *P(hx + 5.5, hy - R + 1)], fill=c)
        elif st in ("long", "bob"):
            d.pieslice([*P(hx - R * 1.02, hy - R * 1.1), *P(hx + R * 0.6, hy + R * 0.3)], 180, 300, fill=c)
            d.pieslice([*P(hx - R * 0.4, hy - R * 1.1), *P(hx + R * 1.02, hy + R * 0.3)], 240, 360, fill=c)

    def _face(self, d, P0, hx, hy, R, u, S, face, lw, ol):
        k_ = R / 12.5

        def P(px, py):
            return P0(hx + (px - hx) * k_, hy + (py - hy) * k_)
        look = face.get("look", 0.0)
        ink = (30, 26, 30, 255)
        blink = face.get("blink", False)
        eye_y = hy + 0.5
        for side in (-1, 1):
            ex = hx + side * 4.6 + look
            if blink or face.get("eyes") == "closed":
                d.arc([*P(ex - 2.4, eye_y - 1.6), *P(ex + 2.4, eye_y + 1.6)], 10, 170, fill=ink, width=lw)
            else:
                big = 1.35 if face.get("eyes") == "wide" else 1.0
                d.ellipse([*P(ex - 1.9 * big, eye_y - 2.4 * big), *P(ex + 1.9 * big, eye_y + 2.4 * big)], fill=ink)
                d.ellipse([*P(ex - 0.4, eye_y - 1.8), *P(ex + 0.9, eye_y - 0.5)], fill=(255, 255, 255, 255))
            brow = face.get("brows", "flat")
            by = eye_y - 5.2 - (1.4 if brow in ("up", "worried") else 0)
            inner = {"angry": 1.4, "worried": -1.6, "sad": -1.2}.get(brow, 0.0)
            d.line([P(ex + 2.8 * side, by), P(ex - 2.8 * side, by + inner)], fill=(60, 44, 40, 255), width=lw)
        if self.glasses:
            for side in (-1, 1):
                ex = hx + side * 4.6 + look
                d.rounded_rectangle([*P(ex - 3.6, eye_y - 3.2), *P(ex + 3.6, eye_y + 3.0)], radius=int(1.5 * u * S),
                                    outline=(40, 40, 48, 255), width=lw)
            d.line([P(hx - 1 + look, eye_y - 1), P(hx + 1 + look, eye_y - 1)], fill=(40, 40, 48, 255), width=lw)
        # nose
        d.arc([*P(hx - 1.4 + look, hy + 2.2), *P(hx + 1.4 + look, hy + 5.4)], 300, 80, fill=_mix(self.skin, (0, 0, 0), 0.35) + (255,),
              width=lw)
        # cheeks
        for side in (-1, 1) if sum(self.skin) > 520 else ():
            cx = hx + side * 7.4
            d.ellipse([*P(cx - 2.0, hy + 4.4), *P(cx + 2.0, hy + 6.2)], fill=(255, 140, 130, 55))
        m = face.get("mouth", "smile")
        my = hy + 7.6
        mc = (90, 30, 40, 255)
        if m == "open":
            k = face.get("open", 0.6)
            d.chord([*P(hx - 3.4, my - 1.6 - 1.6 * k), *P(hx + 3.4, my + 1.6 + 2.6 * k)], 0, 360, fill=mc)
            d.chord([*P(hx - 2.2, my + 0.6 + 1.6 * k), *P(hx + 2.2, my + 1.6 + 2.6 * k)], 180, 360, fill=(230, 110, 120, 255))
        elif m == "o":
            d.ellipse([*P(hx - 1.9, my - 1.4), *P(hx + 1.9, my + 3.2)], fill=mc)
        elif m == "frown":
            d.arc([*P(hx - 3.2, my + 0.6), *P(hx + 3.2, my + 5.0)], 200, 340, fill=mc, width=lw)
        elif m == "grin":
            d.chord([*P(hx - 4.2, my - 2.6), *P(hx + 4.2, my + 3.4)], 0, 180, fill=mc)
            d.rectangle([*P(hx - 3.4, my - 0.4), *P(hx + 3.4, my + 0.6)], fill=(255, 255, 255, 255))
        elif m == "flat":
            d.line([P(hx - 2.6, my + 0.6), P(hx + 2.6, my + 0.2)], fill=mc, width=lw)
        else:
            d.arc([*P(hx - 3.4, my - 3.2), *P(hx + 3.4, my + 1.8)], 20, 160, fill=mc, width=lw)
        if face.get("sweat"):
            sx, sy = hx + R * 0.95, hy - 6 + face["sweat"] * 6
            d.polygon([P(sx, sy - 3.2), P(sx - 1.8, sy + 0.6), P(sx + 1.8, sy + 0.6)], fill=(120, 190, 240, 230))
            d.ellipse([*P(sx - 1.8, sy - 0.8), *P(sx + 1.8, sy + 2.6)], fill=(120, 190, 240, 230))


def act(action: str, t: float, dur: float, seed: int = 0) -> tuple[dict, dict, float]:
    """(pose, face, x offset in body heights) for an action at time t."""
    pose: dict = {"l_up": 8, "l_fo": 6, "r_up": 8, "r_fo": 6}
    face: dict = {"mouth": "smile"}
    breathe = math.sin(t * 2.2 + seed) * 0.6
    pose["bob"] = breathe
    dx = 0.0
    face["blink"] = ((t + seed * 0.7) % 3.3) < 0.12
    talk = 0.5 + 0.5 * math.sin(t * 14 + seed) * math.sin(t * 5.3)
    if action == "walk_in" and t < 1.3:
        k = t / 1.3
        dx = -(1 - ease(k)) * 0.9
        sw = math.sin(t * 11) * 26
        pose.update(l_thigh=sw, r_thigh=-sw, l_shin=max(0, -sw) * 0.8, r_shin=max(0, sw) * 0.8,
                    l_up=-sw * 0.8 + 6, r_up=sw * 0.8 + 6, l_fo=10, r_fo=10, bob=abs(math.sin(t * 11)) * 1.8)
        return pose, face, dx
    if action == "walk_in":
        action = "talk"
    if action == "talk":
        g = math.sin(t * 3.1 + seed)
        pose.update(r_up=35 + 25 * max(g, 0), r_fo=70 + 30 * g, l_up=12 + 8 * max(-g, 0), l_fo=20 + 30 * max(-g, 0))
        face.update(mouth="open", open=talk)
    elif action == "point":
        pose.update(r_up=125 + 6 * math.sin(t * 3), r_fo=125, l_up=10, l_fo=30)
        face.update(mouth="open" if (t % 2.6) < 1.4 else "smile", open=talk, look=1.2)
    elif action == "wave":
        pose.update(r_up=150, r_fo=150 + 28 * math.sin(t * 9), l_up=8, l_fo=10)
        face.update(mouth="grin")
    elif action == "shrug":
        k = 0.5 + 0.5 * math.sin(t * 2.2)
        pose.update(l_up=40 + 15 * k, l_fo=110, r_up=40 + 15 * k, r_fo=110, tilt=8 * math.sin(t * 2.2), bob=breathe + 1.6 * k)
        face.update(mouth="flat", brows="up")
    elif action == "cheer":
        j = abs(math.sin(t * 5))
        pose.update(l_up=135, l_fo=150, r_up=135, r_fo=150, bob=j * 7, l_thigh=-8 * j, r_thigh=8 * j)
        face.update(mouth="grin", eyes="closed" if j > 0.8 else None)
    elif action == "think":
        pose.update(r_up=10, r_fo=-140, l_up=15, l_fo=-70, tilt=-8, nod=0)
        face.update(mouth="flat", look=-1.0 + 2 * ((t // 1.5) % 2), brows="up")
        face["thought"] = True
    elif action == "sad":
        pose.update(l_up=4, l_fo=2, r_up=4, r_fo=2, nod=2.5, lean=0, bob=breathe * 0.4)
        face.update(mouth="frown", brows="sad", look=0)
    elif action == "worried":
        pose.update(l_up=20, l_fo=-160, r_up=20, r_fo=-160, tilt=4 * math.sin(t * 16))
        face.update(mouth="o", brows="worried", eyes="wide", sweat=(t * 0.8) % 1.0)
    elif action == "surprised":
        j = math.exp(-((t - 0.4) ** 2) * 18)
        pose.update(l_up=70 + 40 * j, l_fo=70, r_up=70 + 40 * j, r_fo=70, bob=breathe + 6 * j)
        face.update(mouth="o", eyes="wide", brows="up")
    elif action == "typing":
        k = math.sin(t * 16)
        pose.update(l_up=15, l_fo=-70 + 8 * k, r_up=15, r_fo=-70 - 8 * k)
        face.update(mouth="flat" if (t % 3) < 2 else "smile", look=0.8)
    elif action == "count_money":
        k = math.sin(t * 10)
        pose.update(l_up=15, l_fo=-80, r_up=25 + 6 * k, r_fo=-100 + 14 * k)
        face.update(mouth="grin", eyes="closed" if (t % 2) < 0.25 else None)
    elif action == "lift":
        k = 0.5 + 0.5 * math.sin(t * 3.2)
        pose.update(l_up=12, l_fo=12 - 150 * k, r_up=12, r_fo=12 - 150 * k)
        face.update(mouth="flat" if k > 0.5 else "smile", brows="angry" if k > 0.6 else None)
    elif action == "eat":
        k = 0.5 + 0.5 * math.sin(t * 2.4)
        pose.update(r_up=10, r_fo=-60 - 80 * k, l_up=10, l_fo=10)
        face.update(mouth="open" if k > 0.7 else "smile", open=0.6)
    elif action == "run":
        sw = math.sin(t * 13) * 34
        pose.update(l_thigh=sw, r_thigh=-sw, l_shin=max(0, -sw) + 20, r_shin=max(0, sw) + 20,
                    l_up=-sw + 20, r_up=sw + 20, l_fo=80, r_fo=80, bob=abs(math.sin(t * 13)) * 3, lean=2)
        face.update(mouth="open", open=0.5)
    elif action == "sleepy":
        k = (t % 4.0)
        yawn = 1.0 < k < 2.2
        pose.update(r_up=10 if yawn else 8, r_fo=-150 if yawn else 6, nod=1.5 * math.sin(t))
        face.update(mouth="o" if yawn else "flat", eyes="closed")
    return pose, face, dx


# ---------- places ----------

def _windows(d, x0, y0, x1, y1, lit, rng, cols=4, rows=6):
    w = (x1 - x0) / (cols * 2 + 1)
    h = (y1 - y0) / (rows * 2 + 1)
    for c in range(cols):
        for r in range(rows):
            on = rng.random() < 0.55
            d.rectangle([x0 + w * (1 + 2 * c), y0 + h * (1 + 2 * r), x0 + w * (2 + 2 * c), y0 + h * (2 + 2 * r)],
                        fill=lit if on else _mix(lit, (0, 0, 0), 0.65))


def _skyline(d, W, base, top, col: Colors, rng, night):
    far = _mix(col.sky2, (0, 0, 0), 0.25) if night else _mix(col.sky, (120, 150, 170), 0.45)
    near = _mix(col.sky, (0, 0, 0), 0.45) if night else _mix(col.sky, (70, 100, 120), 0.55)
    lit = _mix(col.accent, WHITE, 0.25) if night else (230, 244, 250)
    for layer_c, hmin, hmax, wmin, wmax in ((far, 0.35, 0.75, 0.08, 0.14), (near, 0.2, 0.6, 0.12, 0.2)):
        x = -rng.uniform(0, 40)
        while x < W:
            bw = W * rng.uniform(wmin, wmax)
            bh = (base - top) * rng.uniform(hmin, hmax)
            d.rectangle([x, base - bh, x + bw - 6, base], fill=layer_c)
            if layer_c == near:
                _windows(d, x, base - bh, x + bw - 6, base, lit, rng, cols=3, rows=max(3, int(bh / 50)))
            x += bw


def draw_setting(name: str, W: int, H: int, th: dict) -> Image.Image:
    return _setting(name, W, H, tuple(sorted((k, v) for k, v in th.items() if isinstance(v, tuple))),
                    th.get("surface", "dark"))


@lru_cache(maxsize=24)
def _setting(name, W, H, th_items, surface):
    th = dict(th_items)
    th["surface"] = surface
    col = Colors(th)
    S = 2
    img = Image.new("RGB", (W * S, H * S), col.wall)
    d = ImageDraw.Draw(img)
    w, h = W * S, H * S
    floor = h * (0.62 if H > W else 0.84)
    rng = random.Random(hash(name) % 1000)
    night = not col.light
    s = min(W, H) / 1080 * S
    dk = Dusk(col)
    glows: list = []

    def wall_grad(top, bot):
        for y in range(int(floor)):
            d.line([(0, y), (w, y)], fill=_mix(top, bot, y / floor))

    def floor_fill(c1, c2, boards=True):
        d.rectangle([0, floor, w, h], fill=c1)
        if boards:
            for i in range(1, 14):
                y = floor + (h - floor) * (i / 14) ** 1.6
                d.line([(0, y), (w, y)], fill=c2, width=int(2 * s))
        d.rectangle([0, floor - 10 * s, w, floor], fill=col.trim)

    def window(x0, y0, x1, y1, scene="city"):
        d.rectangle([x0 - 14 * s, y0 - 14 * s, x1 + 14 * s, y1 + 14 * s], fill=col.trim)
        for y in range(int(y0), int(y1)):
            d.line([(x0, y), (x1, y)], fill=_mix(col.sky, col.sky2, (y - y0) / (y1 - y0)))
        sub = Image.new("RGB", (int(x1 - x0), int(y1 - y0)), col.sky)
        sd = ImageDraw.Draw(sub)
        for y in range(sub.height):
            k = y / sub.height
            sd.line([(0, y), (sub.width, y)], fill=_mix(dk.sky[0], dk.sky[1], k / 0.6) if k < 0.6
                    else _mix(dk.sky[1], dk.sky[2], (k - 0.6) / 0.4))
        glows.append(((x0 + x1) / 2, y1 - (y1 - y0) * 0.2, (x1 - x0) * 0.4, dk.glow, 30))
        if scene == "city":
            sub_glows: list = []
            _dusk_base(sd, sub, sub.width, sub.height, sub.height, dk, rng, s, sub_glows)
        elif scene == "moon":
            r = sub.width * 0.12
            sd.ellipse([sub.width * 0.6, sub.height * 0.2, sub.width * 0.6 + 2 * r, sub.height * 0.2 + 2 * r], fill=(250, 230, 160))
            for _ in range(20):
                x, y = rng.uniform(0, sub.width), rng.uniform(0, sub.height * 0.8)
                sd.ellipse([x - 3 * s, y - 3 * s, x + 3 * s, y + 3 * s], fill=(255, 250, 220))
        elif scene == "trees":
            sd.rectangle([0, sub.height * 0.7, sub.width, sub.height], fill=(120, 190, 120))
            for i in range(4):
                tx = sub.width * (0.1 + 0.27 * i)
                sd.ellipse([tx - 60 * s, sub.height * 0.35, tx + 60 * s, sub.height * 0.78], fill=(70, 150, 90))
        img.paste(sub, (int(x0), int(y0)))
        d.line([((x0 + x1) / 2, y0), ((x0 + x1) / 2, y1)], fill=col.trim, width=int(10 * s))
        d.line([(x0, (y0 + y1) / 2), (x1, (y0 + y1) / 2)], fill=col.trim, width=int(10 * s))
        d.rectangle([x0 - 24 * s, y1 + 10 * s, x1 + 24 * s, y1 + 26 * s], fill=_mix(col.trim, (0, 0, 0), 0.1))

    def plant(x, base, size=1.0):
        pw = 70 * s * size
        d.polygon([(x - pw * 0.6, base - pw * 1.1), (x + pw * 0.6, base - pw * 1.1), (x + pw * 0.45, base), (x - pw * 0.45, base)],
                  fill=(200, 110, 70))
        for i in range(7):
            a = -math.pi / 2 + (i - 3) * 0.38
            lx, ly = x + math.cos(a) * pw * 1.6, base - pw * 1.1 + math.sin(a) * pw * 1.8
            d.line([(x, base - pw * 1.1), (lx, ly)], fill=(40, 120, 70), width=int(5 * s))
            d.ellipse([lx - pw * 0.32, ly - pw * 0.55, lx + pw * 0.32, ly + pw * 0.2], fill=PLANT)

    def frame_pic(x0, y0, x1, y1, kind="chart"):
        d.rectangle([x0, y0, x1, y1], fill=col.trim)
        d.rectangle([x0 + 10 * s, y0 + 10 * s, x1 - 10 * s, y1 - 10 * s], fill=WHITE)
        if kind == "chart":
            pts = [(x0 + (x1 - x0) * k, y1 - 20 * s - (y1 - y0 - 50 * s) * v) for k, v in
                   ((0.15, 0.1), (0.35, 0.35), (0.55, 0.25), (0.85, 0.8))]
            d.line(pts, fill=col.good, width=int(8 * s), joint="curve")
        elif kind == "cross":
            cx, cy, r = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) * 0.22
            d.rectangle([cx - r / 3, cy - r, cx + r / 3, cy + r], fill=col.good)
            d.rectangle([cx - r, cy - r / 3, cx + r, cy + r / 3], fill=col.good)
        elif kind == "heart":
            cx, cy, r = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) * 0.25
            _heart(d, cx, cy, r, col.warn)

    if name in ("street", "city"):
        _dusk_base(d, img, w, h, floor, dk, rng, s, glows)
        if name == "city":  # a nearer, taller row of towers
            x = -rng.uniform(0, 80) * s
            near = _mix(dk.far, (0, 0, 0), 0.35)
            while x < w:
                bw = rng.uniform(140, 230) * s
                top = floor * rng.uniform(0.3, 0.6)
                d.rectangle([x, top, x + bw, floor], fill=near)
                for wy in range(int(top + 26 * s), int(floor - 60 * s), int(44 * s)):
                    for wx in range(int(x + 20 * s), int(x + bw - 26 * s), int(38 * s)):
                        if rng.random() < 0.45:
                            d.rectangle([wx, wy, wx + 16 * s, wy + 20 * s], fill=dk.win)
                            if rng.random() < 0.15:
                                glows.append((wx, wy, 40 * s, dk.win, 50))
                x += bw + rng.uniform(16, 50) * s
        _street(d, img, w, h, floor, dk, rng, s, glows, houses=(name == "street"))
    elif name == "park":
        _dusk_base(d, img, w, h, floor, dk, rng, s, glows)
        for i in range(5):
            tx = w * (0.05 + 0.23 * i)
            tc = _mix(dk.grass, (0, 0, 0), 0.2)
            d.rectangle([tx - 14 * s, floor * 0.7, tx + 14 * s, floor], fill=_mix(tc, (60, 40, 30), 0.5))
            d.ellipse([tx - 130 * s, floor * 0.45, tx + 130 * s, floor * 0.78], fill=tc)
        _street(d, img, w, h, floor, dk, rng, s, glows, houses=False)
    elif name == "city_old":
        for y in range(int(floor)):
            d.line([(0, y), (w, y)], fill=_mix(col.sky, col.sky2, y / floor))
        if name == "city":
            if night:
                for _ in range(40):
                    x, y = rng.uniform(0, w), rng.uniform(0, floor * 0.5)
                    d.ellipse([x - 2.5 * s, y - 2.5 * s, x + 2.5 * s, y + 2.5 * s], fill=(255, 250, 220))
                d.ellipse([w * 0.72, h * 0.08, w * 0.86, h * 0.08 + w * 0.14], fill=(250, 232, 170))
            else:
                d.ellipse([w * 0.72, h * 0.08, w * 0.88, h * 0.08 + w * 0.16], fill=(255, 220, 110))
            _skyline(d, w, floor, floor * 0.25, col, rng, night)
            floor_fill((70, 74, 84) if not col.light else (150, 156, 160), (90, 94, 104), boards=False)
            for i in range(8):  # road markings
                x = w * i / 7
                d.rectangle([x - 40 * s, floor + (h - floor) * 0.45, x + 40 * s, floor + (h - floor) * 0.45 + 12 * s],
                            fill=(240, 220, 120))
        else:
            d.ellipse([w * 0.7, h * 0.08, w * 0.86, h * 0.08 + w * 0.16], fill=(255, 220, 110))
            for i in range(3):
                hx = w * (i / 2)
                d.ellipse([hx - w * 0.5, floor - h * 0.1, hx + w * 0.5, floor + h * 0.1], fill=(110, 190, 120))
            for x in (0.08, 0.92):
                tx = w * x
                d.rectangle([tx - 18 * s, floor - h * 0.2, tx + 18 * s, floor], fill=(140, 96, 60))
                d.ellipse([tx - 150 * s, floor - h * 0.34, tx + 150 * s, floor - h * 0.14], fill=(60, 150, 90))
            floor_fill((120, 196, 120), (100, 176, 100), boards=False)
            d.polygon([(w * 0.4, floor), (w * 0.6, floor), (w * 0.9, h), (w * 0.1, h)], fill=(226, 206, 170))
    elif name == "trading_desk":
        wall_grad(_mix(col.wall, (0, 0, 0), 0.4), col.wall)
        floor_fill(col.floor, col.floor2)
        for i in range(3):
            for j in range(2):
                x0 = w * (0.08 + 0.29 * i)
                y0 = floor * (0.18 + 0.3 * j)
                d.rounded_rectangle([x0, y0, x0 + w * 0.26, y0 + floor * 0.25], radius=int(10 * s), fill=(20, 24, 32),
                                    outline=col.trim, width=int(5 * s))
                up = (i + j) % 2 == 0
                pts = [(x0 + w * 0.26 * k / 8, y0 + floor * 0.25 * (0.75 - (0.5 * k / 8 if up else -0.4 * k / 8)
                                                                      + 0.08 * math.sin(k * 2 + i)))
                       for k in range(1, 8)]
                d.line(pts, fill=col.good if up else col.warn, width=int(6 * s))
    else:
        wall_grad(col.wall, col.wall2)
        floor_fill(col.floor, col.floor2)
        if name == "office":
            window(w * 0.08, floor * 0.16, w * 0.56, floor * 0.72, "city")
            frame_pic(w * 0.68, floor * 0.22, w * 0.92, floor * 0.42, "chart")
            plant(w * 0.86, floor, 1.2)
        elif name == "home":
            window(w * 0.6, floor * 0.18, w * 0.92, floor * 0.62, "trees" if col.light else "moon")
            frame_pic(w * 0.1, floor * 0.25, w * 0.34, floor * 0.45, "chart" if not col.light else "heart")
            d.rounded_rectangle([w * 0.04, floor - h * 0.11, w * 0.5, floor - h * 0.02], radius=int(30 * s), fill=col.accent)
            d.rounded_rectangle([w * 0.06, floor - h * 0.15, w * 0.48, floor - h * 0.08], radius=int(30 * s),
                                fill=_mix(col.accent, (0, 0, 0), 0.15))
            plant(w * 0.92, floor, 1.0)
        elif name == "kitchen":
            for i in range(4):
                x0 = w * (0.04 + 0.24 * i)
                d.rounded_rectangle([x0, floor * 0.14, x0 + w * 0.22, floor * 0.42], radius=int(8 * s),
                                    fill=_mix(col.trim, WHITE, 0.4), outline=col.trim, width=int(4 * s))
            window(w * 0.3, floor * 0.5, w * 0.7, floor * 0.72, "trees" if col.light else "moon")
            d.rectangle([0, floor - h * 0.11, w, floor - h * 0.095], fill=_mix(col.trim, (0, 0, 0), 0.2))
            d.rectangle([0, floor - h * 0.095, w, floor], fill=_mix(col.trim, WHITE, 0.3))
            for i in range(4):
                x0 = w * (0.04 + 0.24 * i)
                d.rectangle([x0, floor - h * 0.08, x0 + w * 0.22, floor - h * 0.01], outline=col.trim, width=int(4 * s))
        elif name == "gym":
            d.rectangle([0, floor * 0.95, w, floor * 0.985], fill=col.accent)
            d.rectangle([w * 0.08, floor * 0.12, w * 0.6, floor * 0.42], fill=_mix(col.sky2, WHITE, 0.3),
                        outline=col.trim, width=int(8 * s))
            for i in range(4):  # weight rack
                y = floor * (0.6 + 0.09 * i)
                d.line([(w * 0.7, y), (w * 0.95, y)], fill=col.trim, width=int(8 * s))
                for k in (0.72, 0.93):
                    d.ellipse([w * k - 24 * s, y - 24 * s, w * k + 24 * s, y + 24 * s], fill=(50, 50, 56))
            d.rectangle([w * 0.05, floor + 30 * s, w * 0.6, floor + 60 * s], fill=col.accent)
        elif name == "bedroom":
            window(w * 0.55, floor * 0.14, w * 0.9, floor * 0.55, "moon")
            d.rounded_rectangle([w * 0.04, floor - h * 0.14, w * 0.14, floor], radius=int(10 * s), fill=WOOD)
            d.polygon([(w * 0.06, floor - h * 0.22), (w * 0.12, floor - h * 0.22), (w * 0.14, floor - h * 0.17),
                       (w * 0.04, floor - h * 0.17)], fill=(250, 220, 150))
            d.line([(w * 0.09, floor - h * 0.17), (w * 0.09, floor - h * 0.14)], fill=(80, 80, 80), width=int(5 * s))
        elif name == "clinic":
            frame_pic(w * 0.08, floor * 0.16, w * 0.34, floor * 0.4, "cross")
            frame_pic(w * 0.66, floor * 0.16, w * 0.92, floor * 0.4, "heart")
            d.rounded_rectangle([w * 0.72, floor - h * 0.2, w * 0.95, floor], radius=int(10 * s), fill=WHITE,
                                outline=col.trim, width=int(5 * s))
            for i in range(3):
                y = floor - h * 0.2 + h * 0.065 * (i + 0.5)
                d.line([(w * 0.8, y), (w * 0.87, y)], fill=col.trim, width=int(6 * s))
            plant(w * 0.1, floor, 1.0)
        elif name == "bank":
            for x in (0.1, 0.9):
                d.rectangle([w * x - 50 * s, floor * 0.15, w * x + 50 * s, floor], fill=_mix(col.trim, WHITE, 0.2))
                for k in range(-2, 3):
                    d.line([(w * x + k * 18 * s, floor * 0.17), (w * x + k * 18 * s, floor)], fill=col.trim, width=int(3 * s))
            cx, cy, r = w * 0.5, floor * 0.45, w * 0.26
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(150, 156, 168), outline=(90, 96, 110), width=int(14 * s))
            d.ellipse([cx - r * 0.7, cy - r * 0.7, cx + r * 0.7, cy + r * 0.7], outline=(110, 116, 130), width=int(10 * s))
            for k in range(6):
                a = k * math.pi / 3
                d.line([(cx, cy), (cx + r * 0.45 * math.cos(a), cy + r * 0.45 * math.sin(a))], fill=(80, 86, 100), width=int(12 * s))
            d.ellipse([cx - 28 * s, cy - 28 * s, cx + 28 * s, cy + 28 * s], fill=(232, 185, 70))
        elif name == "stage":
            for y in range(int(floor)):
                d.line([(0, y), (w, y)], fill=_mix(col.wall2, col.wall, y / floor))
            sp = Image.new("L", (w, h), 0)
            ImageDraw.Draw(sp).polygon([(w * 0.42, 0), (w * 0.58, 0), (w * 0.85, floor + h * 0.05), (w * 0.15, floor + h * 0.05)],
                                       fill=40)
            img.paste(_mix(col.accent, WHITE, 0.5), (0, 0), sp.filter(ImageFilter.GaussianBlur(30 * s)))
    if name not in ("street", "city", "park") and night:  # warm lamp light indoors
        glows.append((w * 0.5, floor * 0.3, w * 0.4, dk.glow, 22))
    if not night:  # light scenes: a soft hint of glow, not a wash
        glows = [(x, y, r, c, a * 0.4) for x, y, r, c, a in glows]
    img = _apply_glows(img, glows, s)
    img = _vignette(img, 0.5 if night else 0.18)
    return img.resize((W, H), Image.LANCZOS)


def _heart(d, cx, cy, r, fill, outline=None, width=1):
    pts = []
    for i in range(60):
        a = i / 60 * 2 * math.pi
        x = 16 * math.sin(a) ** 3
        y = -(13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a))
        pts.append((cx + x * r / 16, cy + y * r / 16))
    d.polygon(pts, fill=fill, outline=outline, width=width)


# ---------- props ----------

def draw_prop(img: Image.Image, name: str, cx: float, base: float, size: float, t: float, col: Colors,
              k: float = 1.0) -> None:
    """A big prop standing on `base`, centred on cx; size = its height in px; k = pop-in scale."""
    if k <= 0.02:
        return
    S = 2
    box = int(size * 1.7)
    layer = Image.new("RGBA", (box * S, box * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    u = size / 100 * S * k
    o = box * S / 2
    by = box * S * 0.8  # local base line

    def P(x, y):
        return (o + x * u, by + (y - 0) * u)

    def R(x0, y0, x1, y1):
        (a, b), (c, e) = P(x0, y0), P(x1, y1)
        return [min(a, c), min(b, e), max(a, c), max(b, e)]

    ol = col.outline + (255,)
    lw = max(2, int(2.6 * u))
    gold, gold2 = (240, 190, 70), (200, 150, 40)
    green, green2 = (110, 190, 110), (70, 150, 80)
    if name == "money_stack":
        for i in range(5):
            y = -i * 13
            d.rounded_rectangle(R(-55, y - 14, 55, y), radius=int(3 * u), fill=green + (255,), outline=ol, width=lw)
            d.rectangle(R(-12, y - 14, 12, y), fill=(240, 240, 220, 255))
        d.ellipse(R(-10, -70, 10, -54), outline=green2 + (255,), width=lw)
    elif name == "money_bag":
        d.ellipse(R(-48, -80, 48, 0), fill=(200, 160, 100, 255), outline=ol, width=lw)
        d.polygon([P(-16, -76), P(16, -76), P(26, -98), P(-26, -98)], fill=(200, 160, 100, 255), outline=ol)
        d.line([P(-20, -78), P(20, -78)], fill=ol, width=lw * 2)
        d.text(P(0, -38), "$", fill=(60, 110, 60, 255), anchor="mm", font=_font(44 * u))
    elif name == "gold_bars":
        for (x, y) in ((-46, 0), (0, 0), (46, 0), (-23, -24), (23, -24), (0, -48)):
            d.polygon([P(x - 22, y), P(x + 22, y), P(x + 16, y - 24), P(x - 16, y - 24)], fill=gold + (255,), outline=ol, width=lw)
            d.line([P(x - 12, y - 18), P(x + 4, y - 18)], fill=(255, 240, 180, 255), width=lw)
    elif name == "coins":
        for i in range(4):
            fall = back((t - 0.15 * i) / 0.4)
            if fall <= 0:
                continue
            y = -i * 12 - (1 - min(fall, 1)) * 120
            d.ellipse(R(-40, y - 16, 40, y + 4), fill=gold2 + (255,), outline=ol, width=lw)
            d.ellipse(R(-40, y - 24, 40, y - 4), fill=gold + (255,), outline=ol, width=lw)
    elif name == "piggy_bank":
        d.ellipse(R(-60, -82, 50, -10), fill=(246, 160, 180, 255), outline=ol, width=lw)
        d.ellipse(R(40, -58, 66, -34), fill=(240, 140, 160, 255), outline=ol, width=lw)
        for x in (-38, 22):
            d.rectangle(R(x, -18, x + 14, 0), fill=(240, 140, 160, 255), outline=ol, width=lw)
        d.polygon([P(-30, -78), P(-14, -96), P(-8, -76)], fill=(240, 140, 160, 255), outline=ol)
        d.line([P(-14, -82), P(10, -82)], fill=ol, width=lw * 2)
        d.ellipse(R(18, -64, 26, -56), fill=ol)
        drop = (t * 0.8) % 1.0
        d.ellipse(R(-8, -150 + drop * 70, 12, -130 + drop * 70), fill=gold + (int(255 * (1 - drop)),))
    elif name in ("chart_up", "chart_down"):
        d.line([P(0, 0), P(0, -40)], fill=ol, width=lw * 2)
        d.line([P(-30, 0), P(30, 0)], fill=ol, width=lw * 2)
        d.rounded_rectangle(R(-70, -120, 70, -36), radius=int(6 * u), fill=WHITE + (255,), outline=ol, width=lw)
        up = name == "chart_up"
        prog = clamp(t / 1.4)
        pts = [(-58, -50), (-30, -70), (-8, -60), (20, -88), (56, -108)] if up else \
              [(-58, -104), (-30, -88), (-8, -94), (20, -64), (56, -46)]
        n = 1 + prog * (len(pts) - 1)
        seg = [P(*pts[0])]
        for i in range(1, len(pts)):
            if i <= n:
                seg.append(P(*pts[i]))
            else:
                f = n - (i - 1)
                a, b = pts[i - 1], pts[i]
                seg.append(P(a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
                break
        c = (col.good if up else col.warn) + (255,)
        d.line(seg, fill=c, width=lw * 2, joint="curve")
        if prog >= 1:
            x, y = P(*pts[-1])
            r = 9 * u
            d.polygon([(x + r, y - r * (1 if up else -1)), (x - r * 0.9, y - r * 0.6 * (1 if up else -1)), (x + r * 0.2, y + r * 0.9 * (1 if up else -1))], fill=c)
    elif name == "phone":
        d.rounded_rectangle(R(-30, -110, 30, 0), radius=int(9 * u), fill=(30, 32, 40, 255), outline=ol, width=lw)
        d.rounded_rectangle(R(-25, -102, 25, -10), radius=int(5 * u), fill=(120, 180, 240, 255))
        ping = (t * 1.2) % 1.0
        d.rounded_rectangle(R(-21, -92 + 10 * ping, 21, -70 + 10 * ping), radius=int(5 * u), fill=(255, 255, 255, 230))
    elif name == "laptop":
        d.polygon([P(-70, 0), P(70, 0), P(58, -12), P(-58, -12)], fill=(180, 186, 196, 255), outline=ol)
        d.rounded_rectangle(R(-54, -80, 54, -12), radius=int(4 * u), fill=(40, 44, 54, 255), outline=ol, width=lw)
        for i in range(3):
            y = -66 + i * 16
            ln = 30 + 40 * ((math.sin(t * 2 + i) + 1) / 2)
            d.line([P(-44, y), P(-44 + ln, y)], fill=(120, 200, 160, 255), width=lw)
    elif name == "calendar":
        d.rounded_rectangle(R(-55, -110, 55, 0), radius=int(6 * u), fill=WHITE + (255,), outline=ol, width=lw)
        d.rectangle(R(-55, -110, 55, -84), fill=col.warn + (255,))
        day = int(t * 1.2) % 28 + 1
        d.text(P(0, -42), str(day), fill=ol, anchor="mm", font=_font(46 * u))
    elif name == "briefcase":
        d.rounded_rectangle(R(-60, -70, 60, 0), radius=int(8 * u), fill=(120, 80, 50, 255), outline=ol, width=lw)
        d.rounded_rectangle(R(-20, -86, 20, -66), radius=int(6 * u), outline=ol, width=lw * 2)
        d.rectangle(R(-8, -44, 8, -32), fill=gold + (255,))
    elif name == "house":
        d.rectangle(R(-55, -70, 55, 0), fill=(240, 226, 200, 255), outline=ol, width=lw)
        d.polygon([P(-70, -66), P(0, -120), P(70, -66)], fill=col.warn + (255,), outline=ol)
        d.rectangle(R(-14, -40, 14, 0), fill=(140, 96, 60, 255), outline=ol, width=lw)
        d.rectangle(R(24, -52, 44, -32), fill=(140, 200, 240, 255), outline=ol, width=lw)
    elif name == "receipt":
        d.polygon([P(-40, -120), P(40, -120), P(40, 0), P(26, -8), P(13, 0), P(0, -8), P(-13, 0), P(-26, -8), P(-40, 0)],
                  fill=WHITE + (255,), outline=ol)
        for i in range(5):
            d.line([P(-28, -102 + i * 18), P(14 if i % 2 else 28, -102 + i * 18)], fill=(150, 150, 160, 255), width=lw)
    elif name == "trophy":
        d.rectangle(R(-30, -16, 30, 0), fill=(120, 80, 50, 255), outline=ol, width=lw)
        d.rectangle(R(-6, -44, 6, -16), fill=gold + (255,))
        d.chord(R(-42, -120, 42, -36), 0, 180, fill=gold + (255,), outline=ol, width=lw)
        d.rectangle(R(-42, -120, 42, -78), fill=gold + (255,))
        for side in (-1, 1):
            d.arc(R(side * 42 - 18, -112, side * 42 + 18, -76), 0, 360, fill=ol, width=lw)
        sp = (t * 2) % 1
        d.text(P(46, -126 - sp * 10), "*", fill=(255, 240, 150, int(255 * (1 - sp))), anchor="mm", font=_font(30 * u))
    elif name == "warning":
        pulse = 1 + 0.06 * math.sin(t * 8)
        d.polygon([P(0, -120 * pulse), P(66 * pulse, 0), P(-66 * pulse, 0)], fill=(250, 200, 50, 255), outline=ol, width=lw)
        d.text(P(0, -40), "!", fill=ol, anchor="mm", font=_font(70 * u))
    elif name == "lightbulb":
        glow = 0.5 + 0.5 * math.sin(t * 4)
        for r in (80, 66):
            d.ellipse(R(-r, -60 - r, r, -60 + r), fill=(255, 240, 150, int(40 * glow)))
        d.ellipse(R(-40, -110, 40, -30), fill=(255, 230, 120, 255), outline=ol, width=lw)
        d.rectangle(R(-18, -34, 18, -6), fill=(170, 170, 180, 255), outline=ol, width=lw)
    elif name == "clock":
        d.ellipse(R(-55, -115, 55, -5), fill=WHITE + (255,), outline=ol, width=lw * 2)
        cy = -60
        for i in range(12):
            a = i * math.pi / 6
            d.line([P(46 * math.cos(a), cy + 46 * math.sin(a)), P(52 * math.cos(a), cy + 52 * math.sin(a))], fill=ol, width=lw)
        a1, a2 = t * 2.5 - math.pi / 2, t * 0.4 - math.pi / 2
        d.line([P(0, cy), P(40 * math.cos(a1), cy + 40 * math.sin(a1))], fill=col.warn + (255,), width=lw)
        d.line([P(0, cy), P(26 * math.cos(a2), cy + 26 * math.sin(a2))], fill=ol, width=lw * 2)
    elif name == "heart":
        beat = 1 + 0.12 * max(0, math.sin(t * 7)) ** 8
        hx_, hy_ = P(0, -58)
        _heart(d, hx_, hy_, 52 * u * beat, col.warn + (255,), ol, lw)
        d.ellipse([hx_ - 30 * u, hy_ - 26 * u, hx_ - 16 * u, hy_ - 12 * u], fill=(255, 255, 255, 140))
    elif name == "apple":
        d.ellipse(R(-48, -96, 4, 0), fill=col.warn + (255,), outline=ol, width=lw)
        d.ellipse(R(-4, -96, 48, 0), fill=col.warn + (255,), outline=ol, width=lw)
        d.line([P(0, -92), P(6, -116)], fill=ol, width=lw * 2)
        d.ellipse(R(8, -124, 40, -104), fill=(80, 170, 90, 255), outline=ol, width=lw)
        d.ellipse(R(-30, -78, -16, -60), fill=(255, 255, 255, 150))
    elif name == "salad":
        for x, y, c in ((-40, -44, (90, 180, 90)), (-12, -52, (120, 200, 100)), (20, -48, (90, 170, 80)),
                        (44, -42, (110, 190, 100)), (-24, -40, (230, 80, 70)), (10, -38, (250, 200, 60)),
                        (34, -36, (230, 80, 70)), (-2, -56, (240, 130, 60))):
            d.ellipse(R(x - 16, y - 14, x + 16, y + 14), fill=c + (255,), outline=ol, width=max(1, lw // 2))
        d.chord(R(-70, -70, 70, 10), 0, 180, fill=WHITE + (255,), outline=ol, width=lw)
        d.line([P(-70, -30), P(70, -30)], fill=ol, width=lw)
    elif name == "dumbbell":
        y = -50 - abs(math.sin(t * 2.6)) * 20
        d.line([P(-50, y), P(50, y)], fill=(80, 80, 90, 255), width=lw * 4)
        for x in (-60, 60):
            d.rounded_rectangle(R(x - 14, y - 34, x + 14, y + 34), radius=int(6 * u), fill=(50, 50, 60, 255), outline=ol, width=lw)
    elif name == "water":
        lvl = 0.65 + 0.05 * math.sin(t * 2)
        d.polygon([P(-36, -110), P(36, -110), P(28, 0), P(-28, 0)], fill=(230, 244, 250, 255))
        top = -110 * lvl
        d.polygon([P(-36 + 8 * (1 - lvl), top), P(36 - 8 * (1 - lvl), top), P(28, 0), P(-28, 0)], fill=(90, 180, 235, 255))
        d.polygon([P(-36, -110), P(36, -110), P(28, 0), P(-28, 0)], outline=ol, width=lw)
    elif name == "scale":
        d.rounded_rectangle(R(-60, -24, 60, 0), radius=int(8 * u), fill=WHITE + (255,), outline=ol, width=lw)
        d.rounded_rectangle(R(-22, -20, 22, -8), radius=int(3 * u), fill=(40, 44, 54, 255))
        d.text(P(0, -14), f"{60 + int(t * 3) % 20}", fill=(120, 220, 160, 255), anchor="mm", font=_font(10 * u))
    elif name == "bp_monitor":
        d.rounded_rectangle(R(-50, -100, 50, 0), radius=int(10 * u), fill=WHITE + (255,), outline=ol, width=lw)
        d.rounded_rectangle(R(-38, -88, 38, -40), radius=int(5 * u), fill=(40, 44, 54, 255))
        sys_ = 100 + int(clamp(t / 1.5) * 20)
        d.text(P(0, -64), f"{sys_}/80", fill=(120, 220, 160, 255), anchor="mm", font=_font(20 * u))
        d.ellipse(R(-14, -32, 14, -10), fill=col.good + (255,), outline=ol, width=lw)
    elif name == "coffee":
        d.rounded_rectangle(R(-34, -70, 34, 0), radius=int(10 * u), fill=WHITE + (255,), outline=ol, width=lw)
        d.arc(R(24, -56, 52, -24), 270, 90, fill=ol, width=lw * 2)
        for i in range(3):
            z = (t * 0.7 + i * 0.33) % 1
            x = -16 + i * 16 + math.sin(t * 3 + i) * 4
            d.line([P(x, -80 - z * 40), P(x + 4, -96 - z * 40)], fill=(200, 200, 210, int(200 * (1 - z))), width=lw)
    elif name == "shoe":
        step = math.sin(t * 5) * 6
        d.rounded_rectangle(R(-60, -36 + step, 64, 0 + step), radius=int(18 * u), fill=col.accent + (255,), outline=ol, width=lw)
        d.rounded_rectangle(R(-60, -70 + step, 6, -10 + step), radius=int(16 * u), fill=col.accent + (255,), outline=ol, width=lw)
        d.rectangle(R(-62, -6 + step, 66, 2 + step), fill=WHITE + (255,))
    elif name == "clipboard":
        d.rounded_rectangle(R(-46, -120, 46, 0), radius=int(6 * u), fill=WOOD + (255,), outline=ol, width=lw)
        d.rectangle(R(-36, -108, 36, -8), fill=WHITE + (255,))
        d.rounded_rectangle(R(-18, -126, 18, -110), radius=int(4 * u), fill=(170, 170, 180, 255))
        for i in range(4):
            y = -92 + i * 22
            done = t > 0.4 + i * 0.5
            d.rectangle(R(-28, y - 7, -16, y + 5), outline=ol, width=lw)
            if done:
                d.line([P(-28, y - 1), P(-23, y + 4), P(-14, y - 10)], fill=col.good + (255,), width=lw * 2)
            d.line([P(-8, y), P(26, y)], fill=(150, 150, 160, 255), width=lw)
    elif name == "moon":
        d.ellipse(R(-50, -110, 50, -10), fill=(250, 220, 120, 255))
        d.ellipse(R(-20, -126, 70, -36), fill=(0, 0, 0, 0))
        for i in range(3):
            z = (t * 0.7 + i * 0.33) % 1.0
            d.text(P(40 + z * 30, -100 - z * 60), "z", fill=(250, 250, 250, int(255 * (1 - z))), anchor="mm",
                   font=_font((18 + 8 * i) * u))
    small = layer.resize((box, box), Image.LANCZOS)
    img.paste(small, (int(cx - box / 2), int(base - box * 0.8)), small)


# ---------- the scene ----------

class StoryStage:
    """Draws story scenes for one renderer (keeps people stable across frames)."""

    def __init__(self, W: int, H: int, th: dict, seed: int = 3, people: str = "stick", banner: bool = False):
        self.W, self.H, self.th = W, H, th
        self.people_style = people
        self.show_banner = banner
        self.banner_bottom = H * 0.06
        self.col = Colors(th)
        self.portrait = H > W
        self.floor = int(H * (0.62 if self.portrait else 0.84))
        self.people: dict = {}
        self.seed = seed

    def person(self, key, look):
        if key not in self.people:
            seed = sum(ord(c) for c in look) * 31 + key[0] * 7 + self.seed
            cls = Person if self.people_style == "flat" else StickPerson
            self.people[key] = cls(look, seed=seed, col=self.col)
        return self.people[key]

    def frame(self, spec, headline: str, t: float, dur: float, idx: int, cue=None) -> Image.Image:
        W, H = self.W, self.H
        setting = spec.setting if spec.setting in SETTINGS else "street"
        img = draw_setting(setting, W, H, self.th).copy()
        self._ambient(img, setting, t)
        cast = list(spec.cast or [])[:2]
        props = [p for p in (spec.props or []) if p in PROPS][:3]
        ch = H * (0.25 if self.portrait else 0.42)
        n = len(cast)
        if self.portrait:
            xs = [W * 0.5] if n == 1 and not props else ([W * 0.33] if n == 1 else [W * 0.27, W * 0.73])
        else:
            xs = [W * 0.3] if n == 1 else [W * 0.25, W * 0.55]
        # props: on the floor beside / between the people, popping in one after another
        if props:
            if self.portrait:
                spots = ([W * 0.75] if n == 1 else [W * 0.5]) if len(props) == 1 else \
                        ([W * 0.72, W * 0.88] if n == 1 else [W * 0.5, W * 0.5])
                if len(props) == 3:
                    spots = [W * 0.68, W * 0.86, W * 0.5]
            else:
                spots = [W * (0.72 + 0.12 * i) for i in range(len(props))]
            psize = H * (0.12 if self.portrait else 0.2)
            for i, (p, x) in enumerate(zip(props, spots)):
                if self.portrait and n == 2 and i == 1:  # stack the second prop above the first between people
                    base = self.floor - psize * 1.05
                else:
                    base = self.floor + (0 if i < 2 else -psize * 1.2)
                k = back((t - 0.35 - 0.45 * i) / 0.5)
                if cue:
                    cue(0.35 + 0.45 * i)
                draw_prop(img, p, x, base, psize, t - 0.35 - 0.45 * i, self.col, k)
        # money rain for money props
        if any(p in ("money_stack", "money_bag", "coins", "gold_bars") for p in props) and t > 0.6:
            self._money_rain(img, t - 0.6)
        heads = []
        for i, (actor, x) in enumerate(zip(cast, xs)):
            # the same look in the same slot is the same person from scene to scene
            p = self.person((i, getattr(actor, "look", "man_casual")), getattr(actor, "look", "man_casual"))
            action = getattr(actor, "action", "talk")
            pose, face, dx = act(action, t, dur, seed=i * 3 + idx)
            if i == 1 and n == 2:
                face["look"] = -abs(face.get("look", 0) or 1.0)
            elif n == 2:
                face["look"] = abs(face.get("look", 0) or 1.0)
            # shadow
            sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
            ImageDraw.Draw(sh).ellipse([x + dx * ch - ch * 0.16, self.floor - ch * 0.025, x + dx * ch + ch * 0.16,
                                        self.floor + ch * 0.025], fill=(0, 0, 0, 60))
            img.paste(sh, (0, 0), sh)
            p.draw(img, x + dx * ch * (1 if i == 0 else -1), self.floor, ch, pose, face)
            heads.append((p, actor, face))
            if action == "count_money" and t > 0.3:
                self._bills(img, p.hands.get("r"), t, ch)
            if action == "lift":
                for hk in ("l", "r"):
                    hx, hy = p.hands[hk]
                    draw_prop(img, "dumbbell", hx, hy + ch * 0.06, ch * 0.13, 0, self.col)
            if action == "eat":
                hx, hy = p.hands["r"]
                draw_prop(img, "apple", hx, hy + ch * 0.03, ch * 0.09, 0, self.col)
            if face.get("thought"):
                self._thought(img, p.head, p.head_r, t)
            if action in ("sleepy",):
                self._zzz(img, p.head, p.head_r, t)
        self.banner_bottom = self.H * 0.06
        if headline and self.show_banner:
            self._banner(img, headline, t)
        headline = ""
        # speech bubbles (one at a time when two people talk)
        for i, (p, actor, face) in enumerate(heads):
            say = (getattr(actor, "say", "") or "").strip()
            if not say:
                continue
            t0 = 0.5 + i * max(1.2, dur * 0.4)
            if t < t0:
                continue
            if cue:
                cue(t0)
            self._bubble(img, p.head, p.head_r, say, back((t - t0) / 0.35), left=(xs[i] > W * 0.5))
        if headline:
            self._banner(img, headline, t)
        return img

    # ----- bits -----

    def _ambient(self, img, setting, t):
        self._dust(img, t)
        if setting in ("park",):
            layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
            d = ImageDraw.Draw(layer)
            for i in range(3):
                x = ((t * 25 + i * 400) % (self.W + 400)) - 200
                y = self.H * (0.12 + 0.07 * i)
                a = 150 if setting == "park" or self.col.light else 50
                for dx, dy, r in ((0, 0, 50), (50, -20, 60), (110, 0, 50)):
                    rr = r * self.W / 1080
                    d.ellipse([x + dx - rr, y + dy - rr, x + dx + rr, y + dy + rr], fill=(255, 255, 255, a))
            img.paste(layer, (0, 0), layer)

    def _dust(self, img, t):
        """Floating specks of light, drifting up slowly (the reference's dusty, filmic air)."""
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        rng = random.Random(21)
        s = self.W / 1080
        c = (255, 240, 210) if not self.col.light else (255, 255, 255)
        for i in range(26):
            x0, y0 = rng.uniform(0, self.W), rng.uniform(0, self.H)
            sp = rng.uniform(8, 26) * s
            x = x0 + math.sin(t * 0.7 + i) * 20 * s
            y = (y0 - sp * t) % self.H
            r = rng.uniform(1.5, 4.5) * s
            a = int(90 + 80 * math.sin(t * 1.5 + i))
            d.ellipse([x - r, y - r, x + r, y + r], fill=c + (max(0, a),))
        img.paste(layer, (0, 0), layer)

    def _money_rain(self, img, t):
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        rng = random.Random(9)
        s = self.W / 1080
        for i in range(14):
            x0 = rng.uniform(0.05, 0.95) * self.W
            sp = rng.uniform(0.18, 0.32) * self.H
            y = (-60 * s + sp * t + rng.uniform(0, 1) * self.H * 0.3) % (self.floor + 60 * s) - 30 * s
            x = x0 + math.sin(t * 3 + i) * 30 * s
            a = t * 2 + i
            w, h = 44 * s, 22 * s
            pts = [(x + w * math.cos(a) - h * math.sin(a) * 0.5, y + w * math.sin(a) * 0.3 + h * math.cos(a)),
                   (x - w * math.cos(a) - h * math.sin(a) * 0.5, y - w * math.sin(a) * 0.3 + h * math.cos(a)),
                   (x - w * math.cos(a) + h * math.sin(a) * 0.5, y - w * math.sin(a) * 0.3 - h * math.cos(a)),
                   (x + w * math.cos(a) + h * math.sin(a) * 0.5, y + w * math.sin(a) * 0.3 - h * math.cos(a))]
            d.polygon(pts, fill=(110, 190, 110, 230), outline=(60, 130, 70, 255))
        img.paste(layer, (0, 0), layer)

    def _bills(self, img, hand, t, ch):
        if not hand:
            return
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        for i in range(4):
            z = (t * 1.6 + i * 0.25) % 1.0
            x = hand[0] + z * ch * 0.4 * (1 if i % 2 else -0.6)
            y = hand[1] - math.sin(z * math.pi) * ch * 0.25
            w, h = ch * 0.07, ch * 0.035
            d.rectangle([x - w, y - h, x + w, y + h], fill=(110, 190, 110, int(255 * (1 - z * 0.6))), outline=(60, 130, 70, 255))
        img.paste(layer, (0, 0), layer)

    def _thought(self, img, head, r, t):
        d = ImageDraw.Draw(img)
        x, y = head[0] + r * 1.4, max(head[1] - r * 1.6, self.banner_bottom + r * 1.6)
        for i, k in enumerate((0.25, 0.4)):
            rr = r * k
            d.ellipse([x - r * 0.6 + i * r * 0.5 - rr, y + r * 0.9 - i * r * 0.6 - rr, x - r * 0.6 + i * r * 0.5 + rr,
                       y + r * 0.9 - i * r * 0.6 + rr], fill=WHITE, outline=self.col.outline, width=3)
        R = r * 1.1
        d.ellipse([x + r * 0.2 - R, y - r * 0.6 - R * 0.8, x + r * 0.2 + R, y - r * 0.6 + R * 0.8], fill=WHITE,
                  outline=self.col.outline, width=4)
        q = "?" if (t % 2) < 1.2 else "..."
        d.text((x + r * 0.2, y - r * 0.6), q, fill=self.col.outline, anchor="mm", font=_font(R * 1.0))

    def _zzz(self, img, head, r, t):
        d = ImageDraw.Draw(img)
        for i in range(3):
            z = (t * 0.6 + i * 0.33) % 1.0
            d.text((head[0] + r * (1.2 + z), head[1] - r * (1 + 2 * z)), "z", fill=self.col.outline,
                   anchor="mm", font=_font(r * (0.6 + 0.3 * i)))

    def _bubble(self, img, head, r, text, k, left=False):
        if k <= 0.02:
            return
        s = self.W / 1080
        f = _font(54 * s)
        d0 = ImageDraw.Draw(img)
        words, lines, cur = text.split(), [], ""
        maxw = self.W * 0.42
        for w_ in words:
            test = (cur + " " + w_).strip()
            if d0.textlength(test, font=f) <= maxw or not cur:
                cur = test
            else:
                lines.append(cur)
                cur = w_
        lines.append(cur)
        lines = lines[:3]
        tw = max(d0.textlength(l, font=f) for l in lines)
        bw, bh = tw + 60 * s, len(lines) * f.size * 1.2 + 40 * s
        cx = head[0] + (-1 if left else 1) * (bw * 0.35)
        cy = max(head[1] - r * 1.5 - bh / 2, self.banner_bottom + 30 * s + bh / 2)
        if cy + bh / 2 > head[1] - r * 1.1:  # no room above the head: beside it instead
            cx = head[0] + (-1 if left else 1) * (r * 1.3 + bw / 2)
            cy = max(head[1] - r * 0.6, self.banner_bottom + 30 * s + bh / 2)
        cx = min(max(cx, bw / 2 + 20 * s), self.W - bw / 2 - 20 * s)
        layer = Image.new("RGBA", (int(bw + 80 * s), int(bh + 80 * s)), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        o = 40 * s
        d.rounded_rectangle([o, o, o + bw, o + bh], radius=int(30 * s), fill=(255, 255, 255, 255),
                            outline=self.col.outline + (255,), width=max(3, int(5 * s)))
        tail_x = o + bw / 2 + (bw * 0.25 if left else -bw * 0.25)
        d.polygon([(tail_x - 18 * s, o + bh - 4), (tail_x + 18 * s, o + bh - 4), (tail_x + (20 if left else -20) * s, o + bh + 36 * s)],
                  fill=(255, 255, 255, 255))
        d.line([(tail_x - 18 * s, o + bh), (tail_x + (20 if left else -20) * s, o + bh + 36 * s), (tail_x + 18 * s, o + bh)],
               fill=self.col.outline + (255,), width=max(3, int(5 * s)))
        for i, line in enumerate(lines):
            d.text((o + bw / 2, o + 20 * s + i * f.size * 1.2), line, font=f, fill=(25, 25, 35, 255), anchor="mt")
        kk = max(0.05, min(k, 1.2))
        lw_, lh_ = max(1, int(layer.width * kk)), max(1, int(layer.height * kk))
        sm = layer.resize((lw_, lh_), Image.BILINEAR)
        img.paste(sm, (int(cx - lw_ / 2), int(cy - lh_ / 2)), sm)

    def _banner(self, img, text, t):
        s = self.W / 1080
        k = back(t / 0.45)
        if k <= 0.02:
            return
        f = _font((74 if self.portrait else 60) * s)
        d0 = ImageDraw.Draw(img)
        maxw = self.W * 0.84
        words, lines, cur = text.split(), [], ""
        for w_ in words:
            test = (cur + " " + w_).strip()
            if d0.textlength(test, font=f) <= maxw or not cur:
                cur = test
            else:
                lines.append(cur)
                cur = w_
        lines.append(cur)
        lines = lines[:2]
        tw = max(d0.textlength(l, font=f) for l in lines)
        bw, bh = tw + 70 * s, len(lines) * f.size * 1.15 + 40 * s
        layer = Image.new("RGBA", (int(bw + 40), int(bh + 40)), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        fill = self.col.accent if not self.col.light else self.col.ink
        txt = (16, 24, 44) if not self.col.light else WHITE
        d.rounded_rectangle([20, 20 + 8 * s, 20 + bw, 20 + bh + 8 * s], radius=int(24 * s), fill=(0, 0, 0, 70))
        d.rounded_rectangle([20, 20, 20 + bw, 20 + bh], radius=int(24 * s), fill=fill + (255,))
        for i, line in enumerate(lines):
            d.text((20 + bw / 2, 20 + 20 * s + i * f.size * 1.15), line, font=f, fill=txt + (255,), anchor="mt")
        kk = min(k, 1.15)
        nw, nh = max(1, int(layer.width * kk)), max(1, int(layer.height * kk))
        sm = layer.resize((nw, nh), Image.BILINEAR)
        cy = self.H * (0.12 if self.portrait else 0.1) + layer.height / 2
        self.banner_bottom = cy + layer.height / 2
        img.paste(sm, (int(self.W / 2 - nw / 2), int(cy - nh / 2)), sm)


# ---------- stick figures and dusk scenes (Andy's reference style, 2026-12-12) ----------

RIM = (246, 222, 180)   # warm rim light on the figures' edges
STICK = (14, 14, 18)


class StickPerson:
    """A stick figure: round black head with white features, thin black limbs with a warm rim
    light, and an optional coloured shirt. Same joint angles as Person (act())."""

    def __init__(self, look: str, seed: int, col: Colors):
        rng = random.Random(seed)
        self.look = look if look in LOOKS else "man_casual"
        self.col = col
        self.female = "woman" in self.look
        self.older = self.look.startswith("older")
        palette = [col.accent, (90, 180, 100), (230, 110, 90), (110, 160, 230), (240, 240, 240)]
        if "suit" in self.look:
            self.shirt, self.tie = (36, 40, 56), col.accent
        elif "doctor" in self.look:
            self.shirt, self.tie = (245, 248, 248), None
        elif "workout" in self.look:
            self.shirt, self.tie = col.accent, None
        else:
            self.shirt, self.tie = (palette[rng.randrange(len(palette))] if rng.random() < 0.7 else None), None
        self.hair = self.female  # a small bun or ponytail
        self.glasses = self.older
        self.cane = False

    def draw(self, img, x, feet, h, pose, face):
        S = 2
        u = h / 100.0
        W, Hh = int(120 * u), int(120 * u)
        layer = Image.new("RGBA", (W * S, Hh * S), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        ox, oy = W / 2, Hh - 5 * u
        bob = pose.get("bob", 0.0) * u
        lean = pose.get("lean", 0.0)

        def P(px, py):
            return ((ox + px * u) * S, (oy + py * u - bob) * S)

        def seg(origin, ang, length):
            a = math.radians(ang)
            return origin[0] + length * math.sin(a), origin[1] + length * math.cos(a)

        rim_dx = 0.9

        def limb(pts, width, color=STICK, rim=True):
            w = int(width * u * S)
            if rim:
                d.line([P(px + rim_dx, py - 0.3) for px, py in pts], fill=RIM + (255,), width=w, joint="curve")
                for px, py in pts:
                    cx, cy = P(px + rim_dx, py - 0.3)
                    d.ellipse([cx - w / 2, cy - w / 2, cx + w / 2, cy + w / 2], fill=RIM + (255,))
            d.line([P(*q) for q in pts], fill=color + (255,), width=w, joint="curve")
            for q in pts:
                cx, cy = P(*q)
                d.ellipse([cx - w / 2, cy - w / 2, cx + w / 2, cy + w / 2], fill=color + (255,))

        hip_y, sh_y = -42, -72
        tx = lean
        legs = []
        for side in (-1, 1):
            swing = pose.get("l_thigh" if side < 0 else "r_thigh", 0)
            lift = max(0.0, swing) * 0.35
            hip = (tx + side * 2.5, hip_y)
            knee = seg(hip, side * 4 + swing * 0.5, 21 - lift * 0.3)
            foot = seg(knee, side * 1 - swing * 0.25, 20 - lift * 0.5)
            legs.append((hip, knee, foot, side))
        for hip, knee, foot, side in legs:
            limb([hip, knee, foot], 4.2)
            fx, fy = foot
            limb([(fx, fy), (fx + side * 4.5, fy + 0.6)], 3.6)  # little foot hook
        # torso
        if self.shirt:
            body = [P(tx - 6.5, sh_y - 1), P(tx + 6.5, sh_y - 1), P(tx + 5.5, hip_y + 3), P(tx - 5.5, hip_y + 3)]
            rim = [(px + rim_dx * u * S, py) for px, py in body]
            d.polygon(rim, fill=RIM + (255,))
            d.polygon(body, fill=self.shirt + (255,))
            d.rounded_rectangle([*P(tx - 6.5, sh_y - 2), *P(tx + 6.5, sh_y + 4)], radius=int(3 * u * S), fill=self.shirt + (255,))
            if self.tie:
                d.polygon([P(tx - 1.4, sh_y), P(tx + 1.4, sh_y), P(tx + 2, sh_y + 16), P(tx, sh_y + 19), P(tx - 2, sh_y + 16)],
                          fill=self.tie + (255,))
            if "doctor" in self.look:
                d.arc([*P(tx - 5, sh_y - 1), *P(tx + 5, sh_y + 13)], 20, 160, fill=(70, 70, 80, 255), width=int(1.2 * u * S))
        else:
            limb([(tx, sh_y - 2), (tx, hip_y + 2)], 5.2)
        # arms
        hands = {}
        for side in (-1, 1):
            k = "l" if side < 0 else "r"
            sh = (tx + side * (5.5 if self.shirt else 2.5), sh_y + 1.5)
            elbow = seg(sh, side * pose.get(f"{k}_up", 8), 15.5)
            hand = seg(elbow, side * pose.get(f"{k}_fo", 8), 14)
            limb([sh, elbow, hand], 3.6, color=STICK)
            if self.shirt:  # short sleeve
                limb([sh, seg(sh, side * pose.get(f"{k}_up", 8), 5)], 5.6, color=self.shirt, rim=False)
            hands[k] = (x + hand[0] * u, feet + hand[1] * u - bob)
        # head
        tilt = pose.get("tilt", 0.0)
        hx, hy = tx + tilt * 0.15, sh_y - 12 + pose.get("nod", 0)
        R = 11.5
        limb([(tx, sh_y), (hx, hy + R * 0.6)], 3.6)
        if self.hair:
            cx, cy = P(hx - R * 0.75, hy - R * 0.55)
            rr = R * 0.42 * u * S
            d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=STICK + (255,))
        cx, cy = P(hx, hy)
        rr = R * u * S
        off = rim_dx * 1.4 * u * S
        d.ellipse([cx - rr + off, cy - rr - off * 0.3, cx + rr + off, cy + rr - off * 0.3], fill=RIM + (255,))
        d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=STICK + (255,))
        if self.older:  # a few grey strands on top
            d.arc([cx - rr * 0.7, cy - rr * 1.05, cx + rr * 0.7, cy - rr * 0.1], 200, 340, fill=(200, 200, 205, 255),
                  width=int(1.4 * u * S))
        self._face(d, P, hx, hy, R, u, S, face)
        small = layer.resize((W, Hh), Image.LANCZOS)
        img.paste(small, (int(x - ox), int(feet - oy)), small)
        self.hands = hands
        self.head = (x + hx * u, feet + hy * u - bob)
        self.head_r = R * u

    def _face(self, d, P, hx, hy, R, u, S, face):
        wc = (250, 250, 250, 255)
        lw = max(2, int(1.3 * u * S))
        look = face.get("look", 0.0) * 1.2
        ey = hy - 1.2
        brows = face.get("brows", "flat")
        for side in (-1, 1):
            ex = hx + side * 3.6 + look
            if face.get("blink") or face.get("eyes") == "closed":
                d.line([P(ex - 1.5, ey), P(ex + 1.5, ey)], fill=wc, width=lw)
            else:
                r = 1.25 * (1.45 if face.get("eyes") == "wide" else 1.0)
                d.ellipse([*P(ex - r, ey - r), *P(ex + r, ey + r)], fill=wc)
            if brows in ("angry", "worried", "sad", "up"):
                by = ey - 3.4 - (0.8 if brows == "up" else 0)
                inner = {"angry": 1.6, "worried": -1.4, "sad": -1.2, "up": 0}[brows]
                d.line([P(ex + side * 2.2, by), P(ex - side * 2.2, by + inner)], fill=wc, width=lw)
        if self.glasses:
            for side in (-1, 1):
                ex = hx + side * 3.6 + look
                d.ellipse([*P(ex - 2.6, ey - 2.6), *P(ex + 2.6, ey + 2.6)], outline=wc, width=max(1, lw // 2))
        m = face.get("mouth", "smile")
        mx, my = hx + look * 0.6, hy + 4.2
        if m == "open":
            k = face.get("open", 0.6)
            d.chord([*P(mx - 2.4, my - 1.2 - k), *P(mx + 2.4, my + 1.2 + 1.6 * k)], 0, 360, fill=wc)
        elif m == "o":
            d.ellipse([*P(mx - 1.4, my - 1.2), *P(mx + 1.4, my + 2.0)], outline=wc, width=lw)
        elif m == "frown":
            d.arc([*P(mx - 2.6, my), *P(mx + 2.6, my + 3.6)], 200, 340, fill=wc, width=lw)
        elif m == "grin":
            d.chord([*P(mx - 3.2, my - 2.2), *P(mx + 3.2, my + 2.6)], 0, 180, fill=wc)
        elif m == "flat":
            d.line([P(mx - 2.2, my + 0.5), P(mx + 2.0, my + 0.8)], fill=wc, width=lw)
        else:
            d.arc([*P(mx - 2.6, my - 2.4), *P(mx + 2.6, my + 1.4)], 20, 160, fill=wc, width=lw)
        if face.get("sweat"):
            sx, sy = hx + R * 1.05, hy - 5 + face["sweat"] * 5
            d.ellipse([*P(sx - 1.4, sy - 1.0), *P(sx + 1.4, sy + 2.2)], fill=(140, 200, 245, 240))


class Dusk:
    """Colours for the dusk look: the options channel's navy sky with a gold horizon glow, or Health
    Compounded's soft mint sky with a warm glow."""

    def __init__(self, col: Colors):
        if col.light:
            self.sky = [(176, 222, 212), (214, 238, 228), (252, 232, 208)]
            self.glow = (255, 214, 160)
            self.far = (128, 176, 166)
            self.far_win = (236, 246, 226)
            self.house = (246, 246, 238)
            self.house_shade = (214, 222, 214)
            self.roof = (34, 84, 80)
            self.win = (255, 236, 170)
            self.door = (30, 110, 96)
            self.grass = (110, 176, 130)
            self.fence = (250, 250, 246)
            self.walk = (196, 214, 208)
            self.road = (150, 172, 170)
            self.dash = (246, 246, 236)
            self.lamp = (60, 76, 80)
            self.dust = (255, 255, 255)
        else:
            self.sky = [(10, 16, 40), (44, 42, 92), (196, 132, 96)]
            self.glow = (240, 180, 96)
            self.far = (24, 30, 58)
            self.far_win = (232, 196, 120)
            self.house = (206, 200, 184)
            self.house_shade = (150, 146, 140)
            self.roof = (24, 24, 36)
            self.win = (250, 226, 150)
            self.door = (30, 84, 84)
            self.grass = (30, 56, 46)
            self.fence = (196, 192, 184)
            self.walk = (52, 52, 68)
            self.road = (36, 36, 50)
            self.dash = (150, 150, 160)
            self.lamp = (20, 20, 26)
            self.dust = (255, 236, 200)


def _dusk_base(d, img, w, h, floor, dk: Dusk, rng, s, glows, skyline=True):
    for y in range(int(floor)):
        k = y / floor
        c = _mix(dk.sky[0], dk.sky[1], min(1, k / 0.6)) if k < 0.6 else _mix(dk.sky[1], dk.sky[2], (k - 0.6) / 0.4)
        d.line([(0, y), (w, y)], fill=c)
    # the sunset glow lives in the sky only (buildings and the street are drawn over it)
    from PIL import ImageChops
    g = Image.new("RGB", (max(1, int(w) // 8), max(1, int(floor) // 8)), (0, 0, 0))
    gw, gh = g.size
    ImageDraw.Draw(g).ellipse([gw * 0.12, gh * 0.55, gw * 0.98, gh * 1.35], fill=tuple(int(v * 0.45) for v in dk.glow))
    g = g.filter(ImageFilter.GaussianBlur(gw * 0.08)).resize((int(w), int(floor)), Image.BILINEAR)
    img.paste(ImageChops.add(img.crop((0, 0, int(w), int(floor))), g), (0, 0))
    for _ in range(30):
        x, y = rng.uniform(0, w), rng.uniform(0, floor * 0.4)
        r = rng.uniform(1.2, 2.6) * s
        d.ellipse([x - r, y - r, x + r, y + r], fill=_mix(dk.sky[0], (255, 255, 255), rng.uniform(0.3, 0.7)))
    if skyline:
        x = -rng.uniform(0, 60) * s
        while x < w:
            bw = rng.uniform(80, 150) * s
            bh = floor * rng.uniform(0.25, 0.55)
            top = floor * 0.92 - bh
            d.rectangle([x, top, x + bw, floor], fill=dk.far)
            if rng.random() < 0.4:
                d.line([(x + bw * 0.6, top), (x + bw * 0.6, top - 40 * s)], fill=dk.far, width=int(5 * s))
            for wy in range(int(top + 20 * s), int(floor * 0.9), int(34 * s)):
                for wx in range(int(x + 16 * s), int(x + bw - 14 * s), int(28 * s)):
                    if rng.random() < 0.28:
                        d.rectangle([wx, wy, wx + 8 * s, wy + 12 * s], fill=dk.far_win)
            x += bw + rng.uniform(10, 60) * s


def _house(d, x0, base, hw, hh, dk: Dusk, s, glows, broken=False):
    roof_h = hh * 0.45
    d.rectangle([x0, base - hh, x0 + hw, base], fill=dk.house if not broken else (70, 70, 80))
    for i in range(1, 9):  # siding lines
        y = base - hh + hh * i / 9
        d.line([(x0, y), (x0 + hw, y)], fill=_mix(dk.house, (0, 0, 0), 0.06) if not broken else (60, 60, 70), width=int(2 * s))
    d.polygon([(x0 - 20 * s, base - hh), (x0 + hw / 2, base - hh - roof_h), (x0 + hw + 20 * s, base - hh)], fill=dk.roof)
    d.rectangle([x0 + hw * 0.7, base - hh - roof_h * 0.85, x0 + hw * 0.8, base - hh - roof_h * 0.35], fill=_mix(dk.roof, (140, 140, 140), 0.4))
    for (wx, wy) in ((0.14, 0.18), (0.6, 0.18), (0.14, 0.56)):
        x, y = x0 + hw * wx, base - hh + hh * wy
        ww, wh = hw * 0.26, hh * 0.26
        d.rectangle([x - 6 * s, y - 6 * s, x + ww + 6 * s, y + wh + 6 * s], fill=_mix(dk.house, (0, 0, 0), 0.4))
        d.rectangle([x, y, x + ww, y + wh], fill=dk.win if not broken else (30, 30, 36))
        d.line([(x + ww / 2, y), (x + ww / 2, y + wh)], fill=_mix(dk.house, (0, 0, 0), 0.4), width=int(4 * s))
        d.line([(x, y + wh / 2), (x + ww, y + wh / 2)], fill=_mix(dk.house, (0, 0, 0), 0.4), width=int(4 * s))
        if not broken:
            glows.append((x + ww / 2, y + wh / 2, ww * 0.75, dk.win, 34))
    if broken:
        for (wx, wy) in ((0.6, 0.18),):
            x, y = x0 + hw * wx, base - hh + hh * wy
            d.line([(x - 10 * s, y + 10 * s), (x + hw * 0.3, y + hh * 0.2)], fill=(150, 120, 70), width=int(14 * s))
            d.line([(x - 10 * s, y + hh * 0.2), (x + hw * 0.3, y + 10 * s)], fill=(150, 120, 70), width=int(14 * s))
    dx = x0 + hw * 0.58
    d.rectangle([dx, base - hh * 0.42, dx + hw * 0.2, base], fill=dk.door)
    d.ellipse([dx + hw * 0.15, base - hh * 0.22, dx + hw * 0.17, base - hh * 0.2], fill=(230, 220, 160))
    glows.append((dx + hw * 0.1, base - hh * 0.46, hw * 0.1, dk.glow, 60))


def _street(d, img, w, h, floor, dk: Dusk, rng, s, glows, houses=True):
    if houses:
        hw = w * 0.42
        x = -w * 0.12
        i = 0
        while x < w:
            _house(d, x, floor - (h - floor) * 0.06, hw * 0.9, floor * 0.36, dk, s, glows)
            x += hw
            i += 1
    yb = floor - (h - floor) * 0.06
    d.rectangle([0, yb - 50 * s, w, yb], fill=dk.grass)
    for fx in range(0, int(w), int(26 * s)):  # picket fence
        d.polygon([(fx, yb - 10 * s), (fx + 14 * s, yb - 10 * s), (fx + 14 * s, yb - 70 * s), (fx + 7 * s, yb - 80 * s),
                   (fx, yb - 70 * s)], fill=dk.fence)
    d.rectangle([0, yb - 60 * s, w, yb - 52 * s], fill=dk.fence)
    d.rectangle([0, yb - 30 * s, w, yb - 22 * s], fill=dk.fence)
    for lx in (w * 0.08, w * 0.62):  # street lamps
        d.rectangle([lx - 5 * s, floor * 0.56, lx + 5 * s, yb + 30 * s], fill=dk.lamp)
        d.line([(lx, floor * 0.56), (lx + 60 * s, floor * 0.56)], fill=dk.lamp, width=int(8 * s))
        d.rectangle([lx + 50 * s, floor * 0.56, lx + 74 * s, floor * 0.56 + 16 * s], fill=(255, 240, 200))
        glows.append((lx + 62 * s, floor * 0.56 + 14 * s, 70 * s, (255, 226, 160), 90))
    d.rectangle([0, yb, w, floor + (h - floor) * 0.05], fill=dk.walk)
    d.rectangle([0, floor + (h - floor) * 0.05, w, h], fill=dk.road)
    for i in range(6):
        x = w * (i / 5) - 60 * s
        y = floor + (h - floor) * 0.42
        d.rectangle([x, y, x + 110 * s, y + 9 * s], fill=dk.dash)


def _apply_glows(img, glows, s):
    if not glows:
        return img
    W, H = img.size
    small = 8
    layer = Image.new("RGB", (W // small, H // small), (0, 0, 0))
    gd = ImageDraw.Draw(layer)
    for x, y, r, c, a in glows:
        rr = r / small
        k = a / 255
        gd.ellipse([x / small - rr, y / small - rr, x / small + rr, y / small + rr], fill=tuple(int(v * k) for v in c))
    layer = layer.filter(ImageFilter.GaussianBlur(max(2, int(28 * s / small)))).resize((W, H), Image.BILINEAR)
    from PIL import ImageChops
    return ImageChops.add(img, layer)


def _vignette(img, strength=0.45):
    W, H = img.size
    m = Image.new("L", (W // 8, H // 8), 0)
    md = ImageDraw.Draw(m)
    md.ellipse([-W // 16, -H // 32, W // 8 + W // 16, H // 8 + H // 32], fill=255)
    m = m.filter(ImageFilter.GaussianBlur(W // 40)).resize((W, H), Image.BILINEAR)
    dark = Image.new("RGB", (W, H), (0, 0, 0))
    return Image.composite(img, Image.blend(img, dark, strength), m)


def end_wave(img: Image.Image, th: dict, t: float, look: str = "man_casual") -> None:
    """End card: a stick figure waves goodbye under the "Follow for more" text."""
    W, H = img.size
    col = Colors(th)
    p = StickPerson(look, seed=sum(ord(c) for c in look) * 31 + 3, col=col)
    pose, face, _ = act("wave", t, 3.0)
    hop = math.sin(clamp(t / 0.4) * math.pi) * H * 0.02
    feet = H * (0.82 if H > W else 0.92) - hop
    h = H * (0.2 if H > W else 0.3)
    sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).ellipse([W / 2 - h * 0.16, feet + hop - h * 0.025, W / 2 + h * 0.16, feet + hop + h * 0.025],
                               fill=(0, 0, 0, 60))
    img.paste(sh, (0, 0), sh)
    p.draw(img, W / 2, feet, h, pose, face)
