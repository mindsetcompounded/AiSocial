"""Download stock clips from Pexels (with a cache), or make placeholders offline."""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import requests

PEXELS_SEARCH = "https://api.pexels.com/videos/search"


def fetch_clip(query: str, dest_dir: Path, cfg: dict[str, Any], exclude: set[int]) -> tuple[Path, dict]:
    """Find and download one clip for `query`. Returns (path, credit info)."""
    from .config import require_env

    fmt = cfg["_format"]
    r = requests.get(
        PEXELS_SEARCH,
        headers={"Authorization": require_env("PEXELS_API_KEY")},
        params={"query": query, "orientation": fmt["orientation"], "per_page": 15, "size": "medium"},
        timeout=30,
    )
    r.raise_for_status()
    min_len = cfg["footage"].get("min_clip_seconds", 4)
    videos = [v for v in r.json().get("videos", [])
              if v["id"] not in exclude and v.get("duration", 0) >= min_len]
    if not videos:
        raise LookupError(f"No Pexels clips for {query!r}")
    video = videos[0]
    f = _best_file(video["video_files"], fmt["height"] if fmt["orientation"] == "portrait" else fmt["width"])
    dest_dir.mkdir(parents=True, exist_ok=True)
    path = dest_dir / f"pexels_{video['id']}.mp4"
    if not path.exists():
        with requests.get(f["link"], stream=True, timeout=120) as dl:
            dl.raise_for_status()
            with open(path, "wb") as out:
                for part in dl.iter_content(1 << 20):
                    out.write(part)
    credit = {"id": video["id"], "url": video["url"], "author": video["user"]["name"], "query": query}
    return path, credit


def _best_file(files: list[dict], target_long_side: int) -> dict:
    mp4s = [f for f in files if f.get("file_type") == "video/mp4" and f.get("width")]
    # Smallest file at or above target size; else the largest available.
    big = [f for f in mp4s if max(f["width"], f["height"]) >= target_long_side]
    if big:
        return min(big, key=lambda f: f["width"] * f["height"])
    return max(mp4s, key=lambda f: f["width"] * f["height"])


def placeholder_clip(label: str, path: Path, cfg: dict[str, Any], seconds: float, idx: int) -> Path:
    """For --offline runs: a coloured test clip instead of stock footage."""
    fmt = cfg["_format"]
    colours = ["0x1f4e79", "0x2e7d32", "0x6a1b9a", "0xb71c1c", "0xe65100", "0x00695c"]
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i",
         f"color=c={colours[idx % len(colours)]}:s={fmt['width']}x{fmt['height']}:r=30",
         "-t", f"{seconds:.2f}", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)],
        check=True,
    )
    return path
