"""Text-to-speech. Returns the audio file and word timings for captions."""
from __future__ import annotations

import asyncio
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests


@dataclass
class Word:
    text: str
    start: float  # seconds
    end: float


def synthesize(text: str, out_path: Path, cfg: dict[str, Any]) -> list[Word]:
    provider = cfg["voice"].get("provider", "edge")
    if provider == "edge":
        return _edge(text, out_path, cfg["voice"])
    if provider == "elevenlabs":
        return _elevenlabs(text, out_path, cfg["voice"])
    raise ValueError(f"Unknown voice.provider {provider!r}")


def _edge(text: str, out_path: Path, vcfg: dict[str, Any]) -> list[Word]:
    import edge_tts

    async def run() -> list[Word]:
        comm = edge_tts.Communicate(
            text, vcfg.get("edge_voice", "en-US-AndrewNeural"),
            rate=vcfg.get("rate", "+0%"), boundary="WordBoundary",
        )
        words: list[Word] = []
        with open(out_path, "wb") as f:
            async for chunk in comm.stream():
                if chunk["type"] == "audio":
                    f.write(chunk["data"])
                elif chunk["type"] == "WordBoundary":
                    start = chunk["offset"] / 1e7  # 100-ns ticks
                    words.append(Word(chunk["text"], start, start + chunk["duration"] / 1e7))
        return words

    return asyncio.run(run())


def _elevenlabs(text: str, out_path: Path, vcfg: dict[str, Any]) -> list[Word]:
    from .config import require_env

    voice_id = vcfg.get("elevenlabs_voice_id") or ""
    if not voice_id:
        raise RuntimeError("voice.elevenlabs_voice_id is empty in config/channel.yaml")
    r = requests.post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/with-timestamps",
        headers={"xi-api-key": require_env("ELEVENLABS_API_KEY")},
        json={"text": text, "model_id": "eleven_multilingual_v2"},
        timeout=120,
    )
    r.raise_for_status()
    data = r.json()
    import base64
    out_path.write_bytes(base64.b64decode(data["audio_base64"]))
    al = data["alignment"]
    return _chars_to_words(al["characters"], al["character_start_times_seconds"],
                           al["character_end_times_seconds"])


def _chars_to_words(chars: list[str], starts: list[float], ends: list[float]) -> list[Word]:
    words, buf, s = [], "", 0.0
    for ch, st, en in zip(chars, starts, ends):
        if ch.isspace():
            if buf:
                words.append(Word(buf, s, prev_end))
                buf = ""
            continue
        if not buf:
            s = st
        buf += ch
        prev_end = en
    if buf:
        words.append(Word(buf, s, prev_end))
    return words


def offline_voice(text: str, out_path: Path, wpm: int = 150) -> list[Word]:
    """For --offline runs: silent track with evenly spaced word timings."""
    tokens = text.split()
    per = 60.0 / wpm
    words = [Word(t, i * per, (i + 1) * per - 0.05) for i, t in enumerate(tokens)]
    duration = len(tokens) * per + 0.5
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
         "anullsrc=r=44100:cl=mono", "-t", f"{duration:.2f}", "-q:a", "9", str(out_path)],
        check=True,
    )
    return words
