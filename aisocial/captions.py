"""Turn word timings into short caption chunks (SRT) and a styled ASS file."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .voice import Word


def chunk_words(words: list[Word], per_caption: int = 3) -> list[tuple[float, float, str]]:
    chunks: list[tuple[float, float, str]] = []
    buf: list[Word] = []
    for w in words:
        buf.append(w)
        ends_sentence = w.text.rstrip()[-1:] in ".!?,;:"
        if len(buf) >= per_caption or ends_sentence:
            chunks.append((buf[0].start, buf[-1].end, " ".join(x.text for x in buf)))
            buf = []
    if buf:
        chunks.append((buf[0].start, buf[-1].end, " ".join(x.text for x in buf)))
    # Close small gaps so captions don't flicker between words.
    out = []
    for i, (s, e, t) in enumerate(chunks):
        if i + 1 < len(chunks) and chunks[i + 1][0] - e < 0.3:
            e = chunks[i + 1][0]
        out.append((s, e, t))
    return out


def _srt_time(t: float) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def _ass_time(t: float) -> str:
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360_000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02}:{s:02}.{cs:02}"


def write_srt(chunks: list[tuple[float, float, str]], path: Path) -> None:
    lines = []
    for i, (s, e, t) in enumerate(chunks, 1):
        lines += [str(i), f"{_srt_time(s)} --> {_srt_time(e)}", t, ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def write_ass(chunks: list[tuple[float, float, str]], path: Path,
              cfg: dict[str, Any], width: int, height: int, style: str = "motion") -> None:
    c = dict(cfg["captions"])
    if style == "sketch":  # dark ink on paper reads better than white
        c.setdefault("primary_colour", "&H00343030")
        c["primary_colour"] = c.get("sketch_primary_colour", "&H00343030")
        c["outline_colour"] = c.get("sketch_outline_colour", "&H00E2EEF3")
    # PlayResY 288 is libass's default scale; font_size is relative to it.
    play_y = 288
    play_x = round(play_y * width / height)
    align, margin_v = (2, int(c.get("margin_bottom", 44))) if c.get("position", "lower_middle") == "lower_middle" else (5, 0)
    side = int(c.get("margin_side", 10))
    bold = -1 if c.get("bold", True) else 0  # font can also name a weight, e.g. "Montserrat SemiBold"
    upper = c.get("uppercase", True)  # keeps captions clear of the app's side buttons
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {play_x}
PlayResY: {play_y}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{c.get('font', 'Arial')},{c.get('font_size', 18)},{c.get('primary_colour', '&H00FFFFFF')},&H000000FF,{c.get('outline_colour', '&H00000000')},&H64000000,{bold},0,0,0,100,100,0,0,1,2,1,{align},{side},{side},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    hl = c.get("highlight_colour")  # e.g. "&H0046B9E8" (gold): the word being spoken lights up
    events = []
    for s, e, t in chunks:
        text = t.upper() if upper else t
        words = text.split()
        if not hl or len(words) < 2:
            events.append(f"Dialogue: 0,{_ass_time(s)},{_ass_time(e)},Default,,0,0,0,,{text}")
            continue
        # word timings aren't kept per chunk: share the chunk's time by word length
        weights = [len(w) + 2 for w in words]
        total, t0 = sum(weights), s
        for i, wgt in enumerate(weights):
            t1 = e if i == len(words) - 1 else t0 + (e - s) * wgt / total
            line = " ".join(("{\\c" + hl + "&}" + w + "{\\r}") if j == i else w for j, w in enumerate(words))
            events.append(f"Dialogue: 0,{_ass_time(t0)},{_ass_time(t1)},Default,,0,0,0,,{line}")
            t0 = t1
    path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
