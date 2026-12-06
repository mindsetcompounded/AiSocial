"""The review queue: each video has a JSON sidecar next to it.

Lifecycle of the sidecar's "status":
  draft -> approved (a human sets this after review) -> uploaded
  any failure -> failed (with "error"); set it back to "approved" to retry.
"""
from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path


@dataclass
class QueueItem:
    path: Path  # the .json sidecar
    data: dict

    @property
    def status(self) -> str:
        return self.data.get("status", "draft")

    @property
    def video_path(self) -> Path:
        return self.path.parent / self.data["video"]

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
        if isinstance(data, dict) and "video" in data:
            items.append(QueueItem(p, data))
    return items


REQUIRED_FIELDS = ("video", "title", "topic")


def validate(item: QueueItem, known_topics: set[str]) -> list[str]:
    problems = [f"missing '{f}'" for f in REQUIRED_FIELDS if not item.data.get(f)]
    if item.data.get("topic") and item.data["topic"].lower() not in known_topics:
        problems.append(f"unknown topic '{item.data['topic']}' (add it to config topics)")
    if item.data.get("video") and not item.video_path.exists():
        problems.append(f"video file not found: {item.video_path}")
    thumb = item.thumbnail_path()
    if thumb and not thumb.exists():
        problems.append(f"thumbnail not found: {thumb}")
    if len(item.data.get("title", "")) > 100:
        problems.append("title over 100 characters")
    if len(item.data.get("description", "")) > 5000:
        problems.append("description over 5000 characters")
    return problems
