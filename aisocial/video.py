"""Assemble clips + voiceover + burned-in captions into one MP4 with ffmpeg."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from .voice import Word

FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"


def _run(args: list[str], cwd: Path | None = None) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True, cwd=cwd)


def probe_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    return float(out)


def scene_spans(scene_word_counts: list[int], words: list[Word], total: float) -> list[float]:
    """Seconds each scene stays on screen, following when its words are spoken.

    scene_word_counts: number of narration words per scene (hook folded into the
    first, call to action into the last). TTS word boundaries can differ slightly
    from str.split(), so we map by proportion and clamp.
    """
    n_words = max(len(words), 1)
    total_counted = max(sum(scene_word_counts), 1)
    cuts, acc = [0.0], 0
    for count in scene_word_counts[:-1]:
        acc += count
        idx = min(round(acc / total_counted * n_words), n_words - 1)
        cuts.append(words[idx].start if words else total * acc / total_counted)
    cuts.append(total)
    return [max(cuts[i + 1] - cuts[i], 0.5) for i in range(len(cuts) - 1)]


def render_segment(clip: Path, seconds: float, out: Path, width: int, height: int) -> None:
    vf = (f"scale={width}:{height}:force_original_aspect_ratio=increase,"
          f"crop={width}:{height},fps=30,setsar=1,format=yuv420p")
    _run(["-stream_loop", "-1", "-i", str(clip), "-t", f"{seconds:.3f}", "-vf", vf,
          "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(out)])


def concat(segments: list[Path], joined: Path, work: Path) -> None:
    concat_list = work / "concat.txt"
    concat_list.write_text("".join(f"file '{s.name}'\n" for s in segments))
    _run(["-f", "concat", "-safe", "0", "-i", concat_list.name, "-c", "copy", str(joined.resolve())], cwd=work)


def finish(joined: Path, audio: Path, ass: Path, out: Path, work: Path, music: Path | None = None,
           music_volume: float = 0.35, sfx: Path | None = None) -> None:
    """Add the voice and burn in captions. Runs from `work` so the ass filter gets a
    plain relative filename (no escaping); captions use the bundled fonts.
    music: optional bed mixed at music_volume (generated beds peak near -20 dBFS, so 0.35 sits
    them about 25-30 dB under the voice). sfx: optional cue track mixed as is."""
    fonts = os.path.relpath(FONTS, work).replace("\\", "/")
    inputs = ["-i", str(joined.resolve()), "-i", str(audio.resolve())]
    mixes, labels = [], ["[1:a]"]
    for extra, vol in ((music, music_volume), (sfx, 1.0)):
        if extra:
            k = len(inputs) // 2
            inputs += ["-i", str(extra.resolve())]
            mixes.append(f"[{k}:a]volume={vol}[x{k}]")
            labels.append(f"[x{k}]")
    if mixes:
        filt = (f"[0:v]ass={ass.name}:fontsdir={fonts}[v];" + ";".join(mixes) + ";"
                + "".join(labels) + f"amix=inputs={len(labels)}:duration=first:normalize=0[a]")
        maps = ["-filter_complex", filt, "-map", "[v]", "-map", "[a]"]
    else:
        maps = ["-vf", f"ass={ass.name}:fontsdir={fonts}", "-map", "0:v", "-map", "1:a"]
    _run([*inputs, *maps, "-c:v", "libx264", "-preset", "medium", "-crf", "20",
          "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
          str(out.resolve())], cwd=work)
