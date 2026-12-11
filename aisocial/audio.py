"""Sound under the voice, generated here so no licence is needed: a soft ambient music bed and
quiet click/pop cues for when something new appears on screen."""
from __future__ import annotations

import wave
from pathlib import Path

# The options channel's rotating music moods -> the bed's chord colour
MOODS = {"lofi": "calm", "ambient": "calm", "minimal piano": "calm", "upbeat electronic": "hopeful",
         "cinematic tension": "serious"}


def make_music(seconds: float, out: Path, mood: str = "calm", sr: int = 44100) -> Path:
    """Soft ambient pad, generated here (no licence needed): slow chords, gentle fades."""
    import wave

    import numpy as np

    chords = {  # Hz, low and warm
        "calm": [(130.81, 164.81, 196.0, 246.94), (110.0, 130.81, 164.81, 196.0),
                 (87.31, 130.81, 174.61, 220.0), (98.0, 146.83, 196.0, 246.94)],
        "hopeful": [(130.81, 196.0, 261.63, 329.63), (98.0, 146.83, 196.0, 246.94),
                    (110.0, 164.81, 220.0, 261.63), (87.31, 130.81, 174.61, 220.0)],
        "serious": [(110.0, 130.81, 164.81, 220.0), (87.31, 110.0, 130.81, 174.61),
                    (73.42, 110.0, 146.83, 174.61), (82.41, 123.47, 164.81, 207.65)],
    }
    prog = chords.get(next((k for k in chords if k in (mood or "").lower()), "calm"))
    seg = 5.0
    n = int(seconds * sr) + sr
    t = np.arange(n) / sr
    out_l = np.zeros(n)
    out_r = np.zeros(n)
    for i in range(int(seconds // seg) + 2):
        start = int(i * seg * sr)
        if start >= n:
            break
        length = min(int((seg + 2.0) * sr), n - start)  # 2 s overlap between chords
        tt = t[:length]
        env = np.minimum(1, tt / 1.8) * np.minimum(1, (length / sr - tt) / 1.8)
        for j, f0 in enumerate(prog[i % len(prog)]):
            tone = np.sin(2 * np.pi * f0 * tt) + 0.25 * np.sin(2 * np.pi * 2 * f0 * tt + j)
            trem = 1 + 0.15 * np.sin(2 * np.pi * (0.1 + 0.03 * j) * tt)
            pan = 0.35 + 0.1 * j
            out_l[start:start + length] += tone * env * trem * (1 - pan)
            out_r[start:start + length] += tone * env * trem * pan
    mix = np.stack([out_l, out_r], axis=1)[: int(seconds * sr)]
    fade = int(min(2.0, seconds / 4) * sr)
    if fade:
        ramp = np.linspace(0, 1, fade)[:, None]
        mix[:fade] *= ramp
        mix[-fade:] *= ramp[::-1]
    mix *= 0.1 / (np.max(np.abs(mix)) or 1)  # about -20 dBFS peak; mixed lower under the voice
    with wave.open(str(out), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((mix * 32767).astype("<i2").tobytes())
    return out


def _write(path: Path, mix, sr: int) -> Path:
    import numpy as np
    mix = np.clip(mix, -1, 1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((mix * 32767).astype("<i2").tobytes())
    return path


def make_clicks(cues: list[float], seconds: float, out: Path, sr: int = 44100, min_gap: float = 0.35) -> Path:
    """Soft wooden 'tick' (a short decaying tone with a little noise) at each cue time."""
    import numpy as np

    n = int(seconds * sr) + 1
    mix = np.zeros((n, 2))
    L = int(0.07 * sr)
    tt = np.arange(L) / sr
    rng = np.random.default_rng(5)
    tick = (np.sin(2 * np.pi * 1450 * tt) * 0.6 + np.sin(2 * np.pi * 720 * tt) * 0.4) * np.exp(-tt * 70)
    tick += rng.normal(0, 1, L) * np.exp(-tt * 300) * 0.25
    tick *= 0.18 / np.max(np.abs(tick))  # about -15 dBFS peak: under the voice, but audible
    last = -9.0
    for c in sorted(cues):
        if c - last < min_gap or c < 0 or c >= seconds:
            continue
        last = c
        i = int(c * sr)
        seg = tick[: max(0, min(L, n - i))]
        mix[i:i + len(seg), 0] += seg
        mix[i:i + len(seg), 1] += seg
    return _write(out, mix, sr)
