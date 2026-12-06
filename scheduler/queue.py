"""The review queue. Two layouts are read:

* Review-queue layout (default): data/queue/<id>/item.json, video is the first
  .mp4/.mov/.webm/.m4v in that folder. Written by the review_queue tool.
* Sidecar layout: any <name>.json with a "video" key naming the file next to it.

Status: pending/draft -> approved (a human, after review) -> uploaded.
Any failure -> failed (with "error"); send it back to approved to retry.
Keys the scheduler doesn't own (history, review_note, ...) are always kept.
"""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path


VIDEO_EXTS = (".mp4", ".mov", ".webm", ".m4v")


def _find_video(folder: Path) -> str | None:
    for p in sorted(folder.iterdir()):
        if p.suffix.lower() in VIDEO_EXTS and p.is_file():
            return p.name
    return None


@dataclass
class QueueItem:
    path: Path  # the .json sidecar
    data: dict

    @property
    def status(self) -> str:
        return self.data.get("status", "draft")

    @property
    def name(self) -> str:
        return self.path.parent.name if self.path.name == "item.json" else self.path.name

    @property
    def video_file(self) -> str | None:
        return self.data.get("video") or (_find_video(self.path.parent) if self.path.name == "item.json" else None)

    @property
    def video_path(self) -> Path:
        return self.path.parent / (self.video_file or "")

    def set_status(self, status: str, note: str = "", now: str | None = None) -> None:
        """Change status and log it the way the review queue does."""
        self.data["status"] = status
        if now:
            self.data["updated_at"] = now
        if isinstance(self.data.get("history"), list) or self.path.name == "item.json":
            self.data.setdefault("history", []).append(
                {"status": status, "note": note, "at": now, "by": "scheduler"})

    def thumbnail_path(self) -> Path | None:
        t = self.data.get("thumbnail")
        return self.path.parent / t if t else None

    def save(self) -> None:
        # Write atomically so a crash never leaves a half-written sidecar.
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
        with os.fdopen(fd, "w") as f:
            json.dump(self.data, f, indent=2)
            f.write("\n")
        os.replace(tmp, self.path)


def load_queue(queue_dir: Path) -> list[QueueItem]:
    items = []
    for p in sorted(Path(queue_dir).rglob("*.json")):
        try:
            data = json.loads(p.read_text())
        except json.JSONDecodeError as e:
            raise ValueError(f"Bad JSON in {p}: {e}") from e
        if isinstance(data, dict) and ("video" in data or p.name == "item.json"):
            items.append(QueueItem(p, data))
    return items


def validate(item: QueueItem, known_topics: set[str], fallback_topic: str) -> list[str]:
    problems = [] if item.data.get("title") else ["missing 'title'"]
    topic = (item.data.get("topic") or "").lower()
    if topic and topic not in known_topics and not item.data.get("playlist"):
        problems.append(f"unknown topic '{item.data['topic']}' (add it to config topics or set 'playlist')")
    if not topic and fallback_topic not in known_topics and not item.data.get("playlist"):
        problems.append("no topic or playlist")
    if not item.video_file:
        problems.append(f"no video file in {item.path.parent}")
    elif not item.video_path.exists():
        problems.append(f"video file not found: {item.video_path}")
    thumb = item.thumbnail_path()
    if thumb and not thumb.exists():
        problems.append(f"thumbnail not found: {thumb}")
    if len(item.data.get("title", "")) > 100:
        problems.append("title over 100 characters")
    if len(item.data.get("description", "")) > 5000:
        problems.append("description over 5000 characters")
    return problems
