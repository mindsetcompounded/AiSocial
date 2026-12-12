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


def synthesize(text: str, out_dir: Path, cfg: dict[str, Any]) -> tuple[Path, list[Word]]:
    """Write the voiceover into out_dir. Returns (audio file, word timings)."""
    provider = cfg["voice"].get("provider", "kokoro")
    if provider == "kokoro":
        path = out_dir / "voice.wav"
        return path, _kokoro(text, path, cfg["voice"])
    out_path = out_dir / "voice.mp3"
    return out_path, _synth_mp3(provider, text, out_path, cfg)


def _synth_mp3(provider: str, text: str, out_path: Path, cfg: dict[str, Any]) -> list[Word]:
    if provider == "edge":
        return _edge(text, out_path, cfg["voice"])
    if provider == "elevenlabs":
        return _elevenlabs(text, out_path, cfg["voice"])
    if provider == "google":
        return _google(text, out_path, cfg["voice"])
    raise ValueError(f"Unknown voice.provider {provider!r}")


KOKORO_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
KOKORO_FILES = ("kokoro-v1.0.onnx", "voices-v1.0.bin")


def ensure_kokoro(model_dir: Path) -> tuple[Path, Path]:
    """Download the free Kokoro voice model (~350 MB, once) if it isn't there yet."""
    model_dir.mkdir(parents=True, exist_ok=True)
    for name in KOKORO_FILES:
        dest = model_dir / name
        if dest.exists() and dest.stat().st_size > 1_000_000:
            continue
        print(f"Downloading {name} (one time)...")
        with requests.get(KOKORO_URL + name, stream=True, timeout=600) as r:
            r.raise_for_status()
            tmp = dest.with_suffix(".part")
            with open(tmp, "wb") as f:
                for part in r.iter_content(1 << 20):
                    f.write(part)
            tmp.rename(dest)
    return model_dir / KOKORO_FILES[0], model_dir / KOKORO_FILES[1]


_kokoro_instance = None


def kokoro_style(kokoro, spec: str):
    """A voice name ("am_fenrir"), or a mix of voices with weights ("am_fenrir:0.6+bm_fable:0.4"),
    which blends their styles into one voice."""
    if ":" not in spec and "+" not in spec:
        return spec
    parts = []
    for item in spec.split("+"):
        name, _, w = item.strip().partition(":")
        parts.append((name.strip(), float(w or 1)))
    total = sum(w for _, w in parts)
    return sum(kokoro.get_voice_style(n) * (w / total) for n, w in parts)


def _kokoro(text: str, out_path: Path, vcfg: dict[str, Any]) -> list[Word]:
    """Kokoro: free, local, good quality. No word timings from the model, so we
    synthesize sentence by sentence and spread each sentence's words over its
    spoken span by length (close enough for 2-3 word captions)."""
    global _kokoro_instance
    import re

    import numpy as np
    import soundfile as sf
    from kokoro_onnx import Kokoro

    from .config import ROOT

    if _kokoro_instance is None:
        model, voices = ensure_kokoro(ROOT / vcfg.get("kokoro_model_dir", "models"))
        _kokoro_instance = Kokoro(str(model), str(voices))
    voice_name = kokoro_style(_kokoro_instance, vcfg.get("kokoro_voice", "am_michael"))
    lang = vcfg.get("kokoro_lang", "en-us")  # en-gb = British pronunciation
    speed = float(vcfg.get("kokoro_speed", 0.95))
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]
    pause = float(vcfg.get("sentence_pause", 0.28))
    trim = bool(vcfg.get("trim_silence", False))  # cut the model's own lead-in/tail silence
    chunks, words, cursor, sr = [], [], 0.0, 24000
    for sent in sentences:
        audio, sr = _kokoro_instance.create(sent, voice=voice_name, speed=speed, lang=lang)
        audio = np.asarray(audio, dtype=np.float32)
        loud = np.where(np.abs(audio) > 0.02)[0]
        a, b = (loud[0], loud[-1]) if len(loud) else (0, len(audio))
        if trim and len(loud):  # keep 40 ms either side so consonants aren't clipped
            keep = int(0.04 * sr)
            audio = audio[max(0, a - keep):min(len(audio), b + keep)]
            a, b = min(a, keep), min(a, keep) + (b - a)
        start, end = cursor + a / sr, cursor + b / sr
        toks = sent.split()
        weights = [len(t) + 2 for t in toks]
        total, acc = sum(weights), 0
        for tok, w in zip(toks, weights):
            ws = start + (end - start) * acc / total
            acc += w
            words.append(Word(tok, ws, start + (end - start) * acc / total))
        chunks += [audio, np.zeros(int(pause * sr), dtype=np.float32)]
        cursor += len(audio) / sr + pause
    sf.write(out_path, np.concatenate(chunks), sr)
    return words


def _edge(text: str, out_path: Path, vcfg: dict[str, Any]) -> list[Word]:
    import edge_tts

    async def run() -> list[Word]:
        comm = edge_tts.Communicate(
            text, vcfg.get("edge_voice", "en-US-AndrewNeural"),
            rate=vcfg.get("rate", "+0%"), pitch=vcfg.get("pitch", "+0Hz"), boundary="WordBoundary",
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


GOOGLE_TTS = "https://texttospeech.googleapis.com/v1/text:synthesize"


def google_tts(text: str, vcfg: dict[str, Any]) -> bytes:
    """Google Cloud Text-to-Speech (Chirp 3 HD voices: 1M characters a month free). Returns WAV bytes."""
    import base64

    from .config import require_env
    name = vcfg.get("google_voice", "ta-IN-Chirp3-HD-Aoede")
    body = {"input": {"text": text},
            "voice": {"languageCode": vcfg.get("google_lang", "-".join(name.split("-")[:2])), "name": name},
            "audioConfig": {"audioEncoding": "LINEAR16", "sampleRateHertz": 24000,
                            "speakingRate": float(vcfg.get("google_rate", 1.0))}}
    r = requests.post(GOOGLE_TTS, params={"key": require_env("GOOGLE_TTS_API_KEY")}, json=body, timeout=120)
    if r.status_code != 200:
        raise RuntimeError(f"Google TTS {r.status_code}: {r.text[:300]}")
    return base64.b64decode(r.json()["audioContent"])


def _google(text: str, out_path: Path, vcfg: dict[str, Any]) -> list[Word]:
    """Chirp 3 HD gives no word timings: voice sentence by sentence and spread each sentence's
    words over its spoken span by length (as for Kokoro). Writes an MP3."""
    import io
    import re

    import numpy as np
    import soundfile as sf

    sentences = [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]
    pause = float(vcfg.get("sentence_pause", 0.18))
    chunks, words, cursor, sr = [], [], 0.0, 24000
    for sent in sentences:
        audio, sr = sf.read(io.BytesIO(google_tts(sent, vcfg)), dtype="float32")
        loud = np.where(np.abs(audio) > 0.02)[0]
        if len(loud):  # trim the model's lead-in and tail, keep 40 ms either side
            keep = int(0.04 * sr)
            audio = audio[max(0, loud[0] - keep):min(len(audio), loud[-1] + keep)]
        start, end = cursor, cursor + len(audio) / sr
        toks = sent.split()
        weights = [len(t) + 2 for t in toks]
        total, acc = sum(weights), 0
        for tok, w in zip(toks, weights):
            ws = start + (end - start) * acc / total
            acc += w
            words.append(Word(tok, ws, start + (end - start) * acc / total))
        chunks += [audio, np.zeros(int(pause * sr), dtype=np.float32)]
        cursor = end + pause
    wav = out_path.with_suffix(".wav")
    sf.write(wav, np.concatenate(chunks), sr)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-b:a", "192k", str(out_path)], check=True)
    return words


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


def offline_voice(text: str, out_dir: Path, wpm: int = 150) -> tuple[Path, list[Word]]:
    """For --offline runs: silent track with evenly spaced word timings."""
    tokens = text.split()
    per = 60.0 / wpm
    words = [Word(t, i * per, (i + 1) * per - 0.05) for i, t in enumerate(tokens)]
    duration = len(tokens) * per + 0.5
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
         "anullsrc=r=44100:cl=mono", "-t", f"{duration:.2f}", "-q:a", "9", str(out_dir / "voice.mp3")],
        check=True,
    )
    return out_dir / "voice.mp3", words
