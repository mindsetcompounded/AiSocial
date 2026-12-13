"""Turn a VideoPackage into the finished videos:

- the long video (16:9) with intro sting, disclaimer cards, chapters (lower thirds), the
  recalculated key numbers card, and an end screen;
- 3 Shorts/Reels (9:16) of 20-35 seconds cut from the marked clips, each with its own spoken hook.

Each narration part is voiced separately, so scene timings, chapter times and clip cuts are exact.
"""
from __future__ import annotations

import math
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from . import audio as sound, brand, captions, video, voice
from .dedupe import drop_lead_repeat, similar
from .looks import draw_background, theme as look_theme
from .motion import FPS, HOOK_INDEX, Renderer, ease, fit_font, font, wrap
from .optmath import key_numbers
from .package import Scene, VideoPackage, Visual

INTRO_SECONDS = 2.0       # brand constant: intro sting, 2 seconds max
END_MIN_SECONDS = 10.0    # end screen needs room for YouTube's end-screen elements
SHORT_END_SECONDS = 2.0   # old silent end card; Shorts now end on the spoken bridge line
BEAT_SECONDS = 4.5        # Shorts: the camera steps to a new framing at least this often
SHORT_DEFAULTS = {        # overridden by `shorts:` in config/channel.yaml
    # ~175 spoken words a minute on our finance scripts: the top of the 150-175 wpm range
    # short-form creators aim for, with the dead air cut instead of talking faster.
    "voice": {"kokoro_speed": 1.0, "sentence_pause": 0.18, "trim_silence": True},
    "scene_gap": 0.08,
    # Retention (Andy 2026-12-12): 20-35 second Shorts, 3 of them from each long video
    "target_seconds": [20, 35],
    "clips_per_video": [3, 3],
    "bridge_line": "Follow for more options breakdowns like this.",
    # Caption band at about 64-68% of the height: above the Shorts/Reels title and buttons.
    # Semi-bold, sentence case, a touch smaller (Andy 2026-12-11): calmer, more premium, still readable.
    "captions": {"font": "Montserrat SemiBold", "bold": False, "uppercase": False, "font_size": 12,
                 "margin_bottom": 92, "margin_side": 18},
}
DISCLAIMER = ("Educational only. Not financial advice. Options involve risk, including assignment, "
              "gap risk and loss of the full amount invested.")
BRAND = look_theme("blueprint grid", "navy and gold")  # fixed look for brand cards, never rotates

SPELL = {"SPY", "QQQ", "TQQQ", "IWM", "CSP", "CSPS", "DTE", "IV", "ATM", "OTM", "ITM", "PMCC", "ETF", "ETFS",
         "EPS", "AMD", "IBM", "GE", "GM", "JPM", "UNH", "AVGO", "NVDA", "MSFT", "AAPL", "TSLA", "GOOGL", "GOOG",
         "IRA", "HV", "CC", "CCS", "SPX", "NDX", "CPI", "FOMC", "SMA", "AMZN", "PLTR", "META"}
SAY = {"SOXL": "socks L", "LEAPs": "leaps", "LEAPS": "leaps", "LEAP": "leap", "VIX": "vix", "AVGO": "Broadcom",
       "NVDA": "Nvidia", "MSFT": "Microsoft", "AAPL": "Apple", "TSLA": "Tesla", "GOOGL": "Google",
       "GOOG": "Google", "AMZN": "Amazon", "META": "Meta", "PLTR": "Palantir"}


def speakable(text: str) -> str:
    """What the TTS voice reads: tickers spelled out, symbols said as words."""
    def tok(m):
        w = m.group(0)
        if w in SAY:
            return SAY[w]
        base = w[:-1] if w.endswith("s") and w[:-1].isupper() else w
        if base.upper() in SPELL and base.isupper():
            return " ".join(base) + ("s" if base != w else "")
        return w
    text = re.sub(r"\b[A-Z]{2,5}s?\b|\bLEAPs\b", tok, text)
    text = re.sub(r"(\d)\s*%", r"\1 percent", text)
    return text.replace("&", " and ").replace("~", "about ")


@dataclass
class Part:
    text: str              # caption text (as written)
    audio: Path
    seconds: float
    words: list = field(default_factory=list)  # Word with times relative to the part


def voice_part(text: str, path_dir: Path, cfg: dict, offline: bool) -> Part:
    path_dir.mkdir(parents=True, exist_ok=True)
    if not text.strip():
        return Part(text, _silence(path_dir / "silence.wav", 0.3), 0.3, [])
    spoken = speakable(text)
    audio, words = (voice.offline_voice(spoken, path_dir) if offline else voice.synthesize(spoken, path_dir, cfg))
    secs = video.probe_duration(audio)
    toks = text.split()
    if words and len(words) != len(toks):  # spelled tickers change the count: respread the written words
        a, b = words[0].start, words[-1].end
        weights = [len(t) + 2 for t in toks]
        tot, acc, out = sum(weights), 0, []
        for t, w in zip(toks, weights):
            s = a + (b - a) * acc / tot
            acc += w
            out.append(voice.Word(t, s, a + (b - a) * acc / tot))
        words = out
    return Part(text, audio, secs, words)


def _silence(path: Path, seconds: float) -> Path:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
                    "-t", f"{seconds:.3f}", str(path)], check=True)
    return path


def concat_audio(parts: list[tuple[Path, float]], out: Path, work: Path) -> None:
    """parts: (file, seconds it must fill). Each file is padded or trimmed to its slot."""
    inputs, filters = [], []
    for i, (p, secs) in enumerate(parts):
        inputs += ["-i", str(p)]
        filters.append(f"[{i}:a]aresample=24000,aformat=channel_layouts=mono,apad,atrim=0:{secs:.3f}[a{i}]")
    filt = ";".join(filters) + ";" + "".join(f"[a{i}]" for i in range(len(parts))) + f"concat=n={len(parts)}:v=0:a=1[out]"
    script = work / "audio_filter.txt"
    script.write_text(filt)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex_script", str(script),
                    "-map", "[out]", "-c:a", "pcm_s16le", str(out)], check=True)


# ---------- brand cards (never change) ----------

class BrandCards:
    def __init__(self, W: int, H: int, watermark: str, tagline: str):
        self.W, self.H, self.s = W, H, min(W, H) / 1080
        self.t = BRAND
        self.bg = draw_background(BRAND["background"], W, H, BRAND)
        self.watermark, self.tagline = watermark, tagline

    def intro(self, t: float, dur: float) -> Image.Image:
        img = self.bg.copy()
        d = ImageDraw.Draw(img)
        k = ease(t / 0.5)
        f = fit_font(d, self.t, self.watermark, int(self.W * 0.8), 1, int(110 * self.s))
        cy = self.H // 2
        m = brand.mark(int(min(self.W, self.H) * 0.2))
        if m:  # logo above the name, fading in with it
            brand.paste(img, m, self.W / 2 - m.width / 2, cy - f.size * 0.8 - m.height, k)
        w = d.textlength(self.watermark, font=f)
        d.rectangle([self.W / 2 - w / 2 * k, cy + f.size * 0.7, self.W / 2 + w / 2 * k, cy + f.size * 0.7 + 8 * self.s],
                    fill=self.t["accent"])
        a = int(255 * k)
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        ld.text((self.W / 2, cy), self.watermark, font=f, fill=self.t["ink"] + (a,), anchor="mm")
        if t > 0.6:
            ft = font(self.t, int(44 * self.s), bold=False)
            ld.text((self.W / 2, cy + f.size * 1.3), self.tagline, font=ft,
                    fill=self.t["accent"] + (int(255 * ease((t - 0.6) / 0.4)),), anchor="mt")
        img.paste(layer, (0, 0), layer)
        if t > dur - 0.3:
            img = Image.blend(img, Image.new("RGB", img.size, self.t["bg_top"]), ease((t - dur + 0.3) / 0.3))
        return img

    def disclaimer(self, t: float, dur: float, extra: str = "") -> Image.Image:
        img = self.bg.copy()
        d = ImageDraw.Draw(img)
        fh = font(self.t, int(60 * self.s))
        fb = fit_font(d, self.t, DISCLAIMER, int(self.W * 0.8), 5, int(48 * self.s), bold=False, min_size=24)
        y = self.H * 0.3
        d.text((self.W / 2, y), "DISCLAIMER", font=fh, fill=self.t["accent"], anchor="mt")
        y += fh.size * 1.8
        for line in wrap(d, DISCLAIMER + (" " + extra if extra else ""), fb, int(self.W * 0.8)):
            d.text((self.W / 2, y), line, font=fb, fill=self.t["ink"], anchor="mt")
            y += fb.size * 1.3
        return img

    def end_screen(self, t: float, dur: float, cta: str, short: bool = False) -> Image.Image:
        if short:
            return self.short_end(t, dur, cta)
        img = self.bg.copy()
        d = ImageDraw.Draw(img)
        s = self.s
        f = fit_font(d, self.t, cta, int(self.W * 0.84), 3, int((70 if short else 64) * s))
        y = self.H * (0.18 if short else 0.1)
        for line in wrap(d, cta, f, int(self.W * 0.84)):
            d.text((self.W / 2, y), line, font=f, fill=self.t["ink"], anchor="mt")
            y += f.size * 1.2
        if not short:  # fixed slots for YouTube end-screen elements: video left, subscribe right
            bw, bh = self.W * 0.3, self.W * 0.3 * 9 / 16
            bx, by = self.W * 0.12, self.H * 0.33
            d.rounded_rectangle([bx, by, bx + bw, by + bh], radius=int(16 * s), outline=self.t["accent"], width=int(4 * s))
            d.text((bx + bw / 2, by + bh + 20 * s), "Watch next", font=font(self.t, int(36 * s)), fill=self.t["muted"], anchor="mt")
            cx, cy, r = self.W * 0.72, by + bh / 2, bh / 2
            d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=self.t["accent"], width=int(4 * s))
            d.text((cx, cy + r + 20 * s), "Subscribe", font=font(self.t, int(36 * s)), fill=self.t["muted"], anchor="mt")
        else:
            d.text((self.W / 2, self.H * 0.55), "Full video on the channel", font=font(self.t, int(56 * s)),
                   fill=self.t["accent"], anchor="mm")
        fs = fit_font(d, self.t, DISCLAIMER, int(self.W * 0.9), 3, int(30 * s), bold=False, min_size=18)
        yy = self.H * (0.86 if short else 0.78)
        for line in wrap(d, DISCLAIMER, fs, int(self.W * 0.9)):
            d.text((self.W / 2, yy), line, font=fs, fill=self.t["muted"], anchor="mt")
            yy += fs.size * 1.25
        brand.tag(img, d, self.watermark, font(self.t, int(30 * s)), self.t["accent"],
                  self.W / 2, int(self.H * 0.045))
        return img


    def short_end(self, t: float, dur: float, title: str) -> Image.Image:
        """Shorts end card ("Follow for more"), shown while the bridge line is spoken. Everything sits above the
        app's title/buttons zone (bottom ~28%)."""
        img = self.bg.copy()
        d = ImageDraw.Draw(img)
        s = self.s
        m = brand.mark(int(170 * s))
        k = ease(t / 0.35)
        y = self.H * 0.14
        if m:
            brand.paste(img, m, self.W / 2 - m.width / 2, y, k)
            y += m.height + 50 * s
        fh = font(self.t, int(100 * s))
        for line, col in (("Follow", self.t["accent"]), ("for more", self.t["ink"])):
            d.text((self.W / 2, y), line, font=fh, fill=col, anchor="mt")
            y += fh.size * 1.15
        y += 40 * s
        sub = "Full breakdowns on the channel"
        fs2 = fit_font(d, self.t, sub, int(self.W * 0.84), 1, int(65 * s), bold=False, min_size=36)
        d.text((self.W / 2, y), sub, font=fs2, fill=self.t["muted"], anchor="mt")
        fs = fit_font(d, self.t, DISCLAIMER, int(self.W * 0.84), 3, int(40 * s), bold=False, min_size=30)
        yy = y + fs2.size + 60 * s  # right under the subline, clear of the waving figure below
        for line in wrap(d, DISCLAIMER, fs, int(self.W * 0.84)):
            d.text((self.W / 2, yy), line, font=fs, fill=self.t["muted"], anchor="mt")
            yy += fs.size * 1.25
        brand.tag(img, d, self.watermark, font(self.t, int(30 * s)), self.t["accent"], self.W / 2, int(self.H * 0.045))
        return img


# ---------- timeline rendering ----------

@dataclass
class Segment:
    seconds: float
    draw: Any                  # callable(t, dur) -> Image
    camera: str = "static"
    transition: str = "cut"


BEAT_ZOOMS = [1.0, 1.05, 1.025, 1.065]


def _camera(img: Image.Image, camera: str, k: float, seconds: float = 0.0) -> Image.Image:
    W, H = img.size
    if camera == "static":
        return img
    if camera == "beats":  # a new framing every BEAT_SECONDS, eased over 0.5 s, plus a slow push-in
        t = k * seconds
        b = int(t // BEAT_SECONDS)
        prev, cur = BEAT_ZOOMS[(b - 1) % 4] if b else BEAT_ZOOMS[0], BEAT_ZOOMS[b % 4]
        z = prev + (cur - prev) * ease((t - b * BEAT_SECONDS) / 0.5) + 0.004 * t
        cw, ch = W / z, H / z
        cy = H * 0.36  # zoom toward the visual, not the caption band
        top = min(max(cy - ch * 0.36, 0), H - ch)
        return img.resize((W, H), Image.BILINEAR, box=((W - cw) / 2, top, (W + cw) / 2, top + ch))
    if camera == "zoom":
        z = 1 + 0.05 * k
        cw, ch = W / z, H / z
        box = ((W - cw) / 2, (H - ch) / 2, (W + cw) / 2, (H + ch) / 2)
    else:  # pan / parallax: slow horizontal drift on a slightly enlarged frame
        z = 1.06
        cw, ch = W / z, H / z
        dx = (W - cw) * (k if camera == "pan" else 0.5 + 0.5 * math.sin(k * math.pi - math.pi / 2))
        box = (dx, (H - ch) / 2, dx + cw, (H + ch) / 2)
    return img.resize((W, H), Image.BILINEAR, box=box)


def _transition(prev: Image.Image | None, img: Image.Image, kind: str, t: float) -> Image.Image:
    dur = 0.35
    if prev is None or kind == "cut" or t >= dur:
        return img
    k = ease(t / dur)
    W, H = img.size
    if kind == "morph":
        return Image.blend(prev, img, k)
    if kind == "swipe":
        out = prev.copy()
        x = int(W * (1 - k))
        out.paste(img.crop((0, 0, W - x, H)), (x, 0))
        return out
    if kind == "page_turn":
        out = img.copy()
        x = int(W * k)
        out.paste(prev.crop((x, 0, W, H)), (x, 0))
        ImageDraw.Draw(out).line([(x, 0), (x, H)], fill=(0, 0, 0), width=6)
        return out
    if kind == "glitch":
        r, g, b = img.split()
        off = int(18 * (1 - k))
        return Image.merge("RGB", (r.transform(img.size, Image.AFFINE, (1, 0, off, 0, 1, 0)), g,
                                   b.transform(img.size, Image.AFFINE, (1, 0, -off, 0, 1, 0))))
    return img


def render_timeline(segments: list[Segment], out: Path, W: int, H: int, fps: int = FPS) -> None:
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
         "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    prev_last = None
    frames_done, t_total = 0, 0.0
    try:
        for seg in segments:
            t_total += seg.seconds
            n = max(1, round(t_total * fps) - frames_done)  # no drift against the audio
            last = None
            for f in range(n):
                t = f / fps
                img = seg.draw(t, seg.seconds)
                img = _camera(img, seg.camera, f / n, seg.seconds)
                img = _transition(prev_last, img, seg.transition, t)
                proc.stdin.write(img.tobytes())
                last = img
            frames_done += n
            prev_last = last
    finally:
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg failed while rendering the video")


# ---------- packaging helpers ----------

def apply_key_numbers(pkg: VideoPackage) -> tuple[list[tuple[str, str]], list[str]]:
    """Recalculate the key numbers card and put it on the 'Key numbers' table scene."""
    card = key_numbers(pkg.key_numbers)
    if not card:
        return [], []
    if card.rows:
        label = {"live": "", "historical": "Historical data", "example": "Example numbers"}[pkg.key_numbers.numbers_kind]
        for s in pkg.scenes:
            if s.visual.kind == "table" and "key number" in s.visual.headline.lower():
                s.visual.rows = [["Key number", "Value"]] + [[a, b] for a, b in card.rows][:8]
                if label and label.lower() not in s.visual.note.lower():
                    s.visual.note = (s.visual.note + " · " + label).strip(" ·")
                break
    return card.rows, card.problems


def fmt_ts(seconds: float) -> str:
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02}:{s:02}" if h else f"{m}:{s:02}"


def short_settings(cfg: dict) -> dict:
    out = {**SHORT_DEFAULTS, **(cfg.get("shorts") or {})}
    out["voice"] = {**SHORT_DEFAULTS["voice"], **((cfg.get("shorts") or {}).get("voice") or {})}
    out["captions"] = {**SHORT_DEFAULTS["captions"], **((cfg.get("shorts") or {}).get("captions") or {})}
    return out


SHORTS_WPM = 175          # measured Shorts pace (kokoro_speed 1.0 + trimmed silence)
SHORT_END_ALLOWANCE = 3.0  # the spoken follow line over the end card, plus the gaps


def short_word_range(cfg: dict | None) -> tuple[int, int]:
    """Words for a Short's hook + scenes so the whole Short lands in shorts.target_seconds."""
    lo_s, hi_s = short_settings(cfg or {})["target_seconds"]
    wps = SHORTS_WPM / 60
    return int((lo_s - SHORT_END_ALLOWANCE) * wps), int((hi_s - SHORT_END_ALLOWANCE) * wps)


def clips_range(cfg: dict | None) -> tuple[int, int]:
    lo, hi = short_settings(cfg or {})["clips_per_video"]
    return int(lo), int(hi)


def _cues(r: Renderer, offsets: dict[int, float]) -> list[float]:
    """Sound cues on the video's timeline: each scene's reveal times plus its start offset."""
    return sorted(offsets[i] + c for i, cs in r.cues.items() if i in offsets for c in cs)


def _sound(cfg: dict, look: dict, cues: list[float], seconds: float, work: Path) -> dict:
    """Music bed and click track for video.finish(). config: sound.music / sound.clicks."""
    scfg = {"music": True, "clicks": True, "music_volume": 0.35, **(cfg.get("sound") or {})}
    out: dict = {}
    if scfg["music"]:
        mood = sound.MOODS.get(str(look.get("music", "")).lower(), "calm")
        out["music"] = sound.make_music(seconds + 0.5, work / "music.wav", mood)
        out["music_volume"] = float(scfg["music_volume"])
    if scfg["clicks"] and cues:
        out["sfx"] = sound.make_clicks([c for c in cues if c > 0.15], seconds + 0.5, work / "clicks.wav")
    return out


@dataclass
class LongResult:
    video: Path
    duration: float
    chapters: list[tuple[float, str]]
    scene_starts: list[float]
    scene_parts: list[Part]
    srt: Path


def _set_tickets(r: Renderer, pkg: VideoPackage, idxs: list[int], max_rows: int) -> None:
    """The trade ticket per scene (aisocial/pro.py): the example's numbers so far, pinned top-right."""
    from .pro import tickets
    prev = None
    for i, (rows, new) in zip(idxs, tickets([getattr(pkg.scenes[i], "ticket", []) for i in idxs], max_rows)):
        if rows:
            r.tickets[i] = (rows, new, not prev)
        prev = rows


def render_long(pkg: VideoPackage, look: dict, cfg: dict, out_dir: Path, offline: bool = False,
                log=print) -> LongResult:
    W, H = 1920, 1080
    work = out_dir / "work"
    work.mkdir(parents=True, exist_ok=True)
    ch = cfg["channel"]
    watermark = ch.get("watermark", "MINDSET COMPOUNDED")
    cards = BrandCards(W, H, watermark, ch.get("tagline", ""))
    th = look_theme(look["theme"], look["palette"])
    from . import pro
    r = Renderer("motion", W, H, watermark=watermark, look=th, editorial=True, pro=pro.enabled(cfg))
    _set_tickets(r, pkg, list(range(len(pkg.scenes))), max_rows=5)
    r.no_fade.add(0)  # cold open: the first scene is on screen from frame one

    log("   voicing narration...")
    opening = voice_part(pkg.opening_line, work / "p_open", cfg, offline)
    # Say it once: the first scene often opens by restating the opening line
    texts = [s.voiceover for s in pkg.scenes]
    texts[0] = drop_lead_repeat(texts[0], pkg.opening_line)
    parts = [voice_part(t, work / f"p_{i:02}", cfg, offline) for i, t in enumerate(texts)]
    cta_text = f"{pkg.call_to_action.line} {pkg.call_to_action.comment_question}".strip()
    cta = voice_part(cta_text, work / "p_cta", cfg, offline)
    outro = voice_part(pkg.outro_line, work / "p_outro", cfg, offline)

    gap = 0.25
    # Cold open (Andy 2026-12-12, retention): the opening line and first scene play from frame one,
    # then the 2-second brand sting. The disclaimer is on the end screen and in the description,
    # not on a card before the content.
    scene_secs = [p.seconds + gap for p in parts]
    scene_secs[0] += opening.seconds + gap
    end_secs = max(END_MIN_SECONDS, cta.seconds + outro.seconds + 1.0)
    sting = _silence(work / "sting.wav", 0.1)

    slots = [(opening, opening.seconds + gap), (parts[0], parts[0].seconds + gap), (None, INTRO_SECONDS)]
    slots += [(p, p.seconds + gap) for p in parts[1:]]
    slots += [(cta, cta.seconds + 0.4), (outro, end_secs - cta.seconds - 0.4)]
    audio_parts = [(p.audio if p else sting, secs) for p, secs in slots]
    audio = work / "voice_full.wav"
    concat_audio(audio_parts, audio, work)

    # word timings on the full timeline
    words, cursor = [], 0.0
    for p, slot in slots:
        if p:
            words += [voice.Word(w.text, cursor + w.start, cursor + w.end) for w in p.words]
        cursor += slot

    scene_starts, acc = [], 0.0
    for i, s in enumerate(scene_secs):
        if i == 1:
            acc += INTRO_SECONDS
        scene_starts.append(acc)
        acc += s
    if len(scene_secs) == 1:
        acc += INTRO_SECONDS
    # YouTube chapters: first at 0:00, then each marked scene.
    chapters = [(scene_starts[i] if i else 0.0, s.chapter) for i, s in enumerate(pkg.scenes) if s.chapter]
    if not chapters or chapters[0][0] > 0:
        chapters.insert(0, (0.0, "Intro"))

    from . import photos
    photos.attach(r, [(i, sc, secs) for i, (sc, secs) in enumerate(zip(pkg.scenes, scene_secs))],
                  cfg, "long", out_dir, offline=offline, log=log)
    segs = []
    for i, (scene, secs) in enumerate(zip(pkg.scenes, scene_secs)):
        segs.append(Segment(secs, (lambda sc, idx: (lambda t, d: r.frame(sc, t, d, idx)))(scene, i),
                            camera=scene.camera, transition=scene.transition))
        if i == 0:
            segs.append(Segment(INTRO_SECONDS, cards.intro, transition="morph"))
    segs.append(Segment(end_secs, lambda t, d: cards.end_screen(t, d, pkg.call_to_action.line), transition="morph"))
    joined = work / "joined.mp4"
    log(f"   drawing {len(segs)} segments ({acc + end_secs:.0f}s, {look['theme']} / {look['palette']})...")
    render_timeline(segs, joined, W, H)

    chunks = captions.chunk_words(words, cfg["captions"].get("words_per_caption", 3) + 2)
    v0 = pkg.scenes[0].visual
    if v0.kind == "title" and similar(v0.headline, pkg.opening_line):  # the card shows it: no second copy
        chunks = [c for c in chunks if not c[0] < opening.seconds - 0.05]
    srt = out_dir / "captions.srt"
    captions.write_srt(chunks, srt)
    ass = work / "captions.ass"
    ccfg = {**cfg, "captions": {**cfg["captions"], "font_size": 8, "margin_bottom": 16}}  # 60% of 13 (Andy 2026-12-08)
    captions.write_ass(chunks, ass, ccfg, W, H, "sketch" if th["surface"] == "light" else "motion")
    final = out_dir / "video.mp4"
    extras = _sound(cfg, look, _cues(r, dict(enumerate(scene_starts))),
                    acc + end_secs, work)
    video.finish(joined, audio, ass, final, work, **extras)
    return LongResult(final, video.probe_duration(final), chapters, scene_starts, parts, srt)


def render_short(pkg: VideoPackage, clip_idx: int, look: dict, cfg: dict, out_dir: Path,
                 parts: list[Part] | None = None, offline: bool = False, log=print) -> Path:
    """One Short (9:16). Re-voiced at Shorts pace with the dead air cut (`parts` from the long video
    is only used offline), the hook on screen from frame one, scenes that change every few seconds,
    and the voice running to the end over the "full breakdown" card. No silent ending."""
    W, H = 1080, 1920
    clip = pkg.clips[clip_idx]
    sc_cfg = short_settings(cfg)
    vcfg = {**cfg, "voice": {**cfg["voice"], **sc_cfg["voice"]}}
    work = out_dir / "work"
    work.mkdir(parents=True, exist_ok=True)
    ch = cfg["channel"]
    watermark = ch.get("watermark", "MINDSET COMPOUNDED")
    cards = BrandCards(W, H, watermark, ch.get("tagline", ""))
    th = look_theme(look["theme"], look["palette"])
    from .cartoon import Cast, settings as anim_settings
    anim = anim_settings(cfg, "short")
    channel = "health" if cfg.get("_channel_key") == "health" else "finance"
    from . import pro
    is_pro = pro.enabled(cfg)
    if is_pro:  # professional look: no cartoon cast, confetti or stick figures (Andy 2026-12-13)
        anim = None
    r = Renderer("motion", W, H, watermark=watermark, look=th, editorial=True, animation=anim, channel=channel,
                 pro=is_pro)
    gap = float(sc_cfg["scene_gap"])
    hook = voice_part(clip.hook_line, work / "p_hook", vcfg, offline)
    idxs = list(range(clip.first_scene, clip.last_scene + 1))
    r.progress = {i: (j + 1, len(idxs)) for j, i in enumerate(idxs)}  # "2 / 4" pill (2D style)
    _set_tickets(r, pkg, idxs, max_rows=4)
    if parts is not None and offline:
        scene_parts = [parts[i] for i in idxs]
    else:
        scene_parts = [voice_part(pkg.scenes[i].voiceover, work / f"p_{i:02}", vcfg, offline) for i in idxs]
    bridge = voice_part(sc_cfg["bridge_line"], work / "p_bridge", vcfg, offline)

    hook_scene = Scene(chapter="", voiceover=clip.hook_line, on_screen_text="", background="",
                       visual=Visual(kind="title", headline=clip.hook_line, value="", items=[], numbers=[],
                                     numbers2=[], rows=[], legs=[], spot=0, note=""),
                       camera="zoom", transition="cut", planned_seconds=hook.seconds)
    from . import hook as hookmod
    first_frame = hookmod.settings(cfg)
    if first_frame:  # frame one: the big number or a striking photo, not a plain title card
        card = hookmod.options_card(pkg, clip, int(first_frame["max_words"]))
        hook_scene = hook_scene.model_copy(update={"visual": hookmod.visual(hook_scene.visual, card)})
    hook_secs = hook.seconds + gap
    segs = [Segment(hook_secs, lambda t, d: r.frame(hook_scene, t, d, HOOK_INDEX), camera="beats")]
    audio_parts = [(hook.audio, hook_secs)]
    words = [voice.Word(w.text, w.start, w.end) for w in hook.words]
    cursor, offsets = hook_secs, {HOOK_INDEX: 0.0}
    for i, p in zip(idxs, scene_parts):
        sc = pkg.scenes[i].model_copy(update={"chapter": ""})
        secs = p.seconds + gap
        offsets[i] = cursor
        segs.append(Segment(secs, (lambda s_, k: (lambda t, d: r.frame(s_, t, d, k)))(sc, i),
                            camera="beats", transition=sc.transition))
        audio_parts.append((p.audio, secs))
        words += [voice.Word(w.text, cursor + w.start, cursor + w.end) for w in p.words]
        cursor += secs
    # Topic photos behind the hook and each scene (the hook borrows the first scene's search)
    from . import photos
    first = pkg.scenes[idxs[0]]
    hook_like = first.model_copy(update={"visual": hook_scene.visual})
    photos.attach(r, [(HOOK_INDEX, hook_like, hook_secs)]
                  + [(i, pkg.scenes[i], p.seconds + gap) for i, p in zip(idxs, scene_parts)],
                  cfg, "short", out_dir, offline=offline, log=log)
    end_secs = bridge.seconds + 0.35  # the voice runs to the last moment
    end_cast = Cast(W, H, th, channel=channel) if anim else None

    def end_frame(t, d):
        img = cards.short_end(t, d, pkg.titles.title)
        if end_cast and anim.get('guide', True):
            end_cast.end_wave(img, t)
        elif anim:
            from .story import end_wave
            end_wave(img, th, t)
        return img
    segs.append(Segment(end_secs, end_frame, camera="beats", transition="morph"))
    audio_parts.append((bridge.audio, end_secs))
    words += [voice.Word(w.text, cursor + w.start, cursor + w.end) for w in bridge.words]
    total = cursor + end_secs
    audio = work / "voice.wav"
    concat_audio(audio_parts, audio, work)
    joined = work / "joined.mp4"
    render_timeline(segs, joined, W, H)
    chunks = captions.chunk_words(words, cfg["captions"].get("words_per_caption", 3))
    # The hook card and the end card show their words in big type: caption only the scenes
    chunks = [c for c in chunks if hook.seconds - 0.05 <= c[0] < cursor - 0.05]
    ass = work / "captions.ass"
    captions.write_ass(chunks, ass, {**cfg, "captions": {**cfg["captions"], **sc_cfg["captions"]}}, W, H,
                       "sketch" if th["surface"] == "light" else "motion")
    final = out_dir / "video.mp4"
    extras = _sound(cfg, look, _cues(r, offsets) + [cursor], total, work)
    video.finish(joined, audio, ass, final, work, **extras)
    return final
