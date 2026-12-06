"""File-based storage for the review queue.

GUESS: each finished video lives in its own folder under the queue directory:

    data/queue/<video_id>/
        video.mp4        the rendered video (any .mp4/.mov/.webm name works)
        item.json        script, title, description, tags and review status

The video pipeline drops a folder in; the scheduler later picks up items whose
status is "approved". Plain files keep the first version free of a database.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

# "uploaded" and "failed" are written by the scheduler after an upload attempt.
STATUSES = ("pending", "approved", "rejected", "uploaded", "failed")
VIDEO_EXTS = (".mp4", ".mov", ".webm", ".m4v")
EDITABLE = ("title", "description", "tags", "script", "playlist")
# Optional keys the pipeline may add: sources (list of URLs or citations), format ("short" or "long").
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,99}$")

# Limits taken from YouTube's documented upload limits (title 100 chars,
# description 5000 chars, tags 500 chars total). GUESS: YouTube is channel #1.
LIMITS = {"title": 100, "description": 5000, "tags_total": 500}


# Pillars: trading/finance, health (40+), personality. Trading and health need a
# disclaimer and sources; the brand guidelines rule out guaranteed returns and hype.
ADVICE_TOPICS = ("trading", "finance", "health")
HYPE_PHRASES = ("guaranteed", "guarantee you", "risk-free", "risk free", "can't lose",
                "cannot lose", "get rich", "100% safe", "miracle", "cure ", "cures ")


class NotFound(Exception):
    pass


class InvalidInput(ValueError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _clean_tags(tags) -> list[str]:
    if isinstance(tags, str):
        tags = tags.split(",")
    if not isinstance(tags, list):
        raise InvalidInput("tags must be a list or a comma-separated string")
    out: list[str] = []
    for t in tags:
        t = str(t).strip().lstrip("#")
        if t and t.lower() not in (x.lower() for x in out):
            out.append(t)
    return out


def warnings_for(item: dict) -> list[str]:
    """Soft checks shown to the reviewer; they do not block approval."""
    w = []
    if not item.get("title", "").strip():
        w.append("Title is empty")
    if len(item.get("title", "")) > LIMITS["title"]:
        w.append(f"Title is over {LIMITS['title']} characters")
    if len(item.get("description", "")) > LIMITS["description"]:
        w.append(f"Description is over {LIMITS['description']} characters")
    if len(",".join(item.get("tags", []))) > LIMITS["tags_total"]:
        w.append(f"Tags are over {LIMITS['tags_total']} characters in total")
    if not item.get("video_file"):
        w.append("No video file found in the folder")
    text = (item.get("description", "") + " " + item.get("script", "")).lower()
    topic = (item.get("topic") or "").lower()
    if topic in ADVICE_TOPICS and "disclaimer" not in text and "not financial advice" not in text \
            and "not medical advice" not in text:
        w.append(f"{topic.title()} video with no disclaimer in script or description")
    hype = [p for p in HYPE_PHRASES if p in text]
    if hype:
        # Brand guideline: no guaranteed returns or miracle claims.
        w.append("Check wording: " + ", ".join(f'"{p}"' for p in hype))
    if topic in ADVICE_TOPICS and not item.get("sources"):
        w.append("No sources listed for fact-checking")
    return w


class Store:
    def __init__(self, root: str | os.PathLike):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    # -- paths -------------------------------------------------------------
    def _dir(self, video_id: str) -> Path:
        if not ID_RE.match(video_id or ""):
            raise NotFound(video_id)
        d = self.root / video_id
        if not (d / "item.json").is_file():
            raise NotFound(video_id)
        return d

    def video_path(self, video_id: str) -> Path | None:
        d = self._dir(video_id)
        for p in sorted(d.iterdir()):
            if p.suffix.lower() in VIDEO_EXTS and p.is_file():
                return p
        return None

    # -- read --------------------------------------------------------------
    def get(self, video_id: str) -> dict:
        d = self._dir(video_id)
        item = json.loads((d / "item.json").read_text(encoding="utf-8"))
        item["id"] = video_id
        item.setdefault("status", "pending")
        item.setdefault("tags", [])
        item.setdefault("sources", [])
        for k in ("title", "description", "script", "topic", "playlist"):
            item.setdefault(k, "")
        vp = self.video_path(video_id)
        item["video_file"] = vp.name if vp else None
        item["warnings"] = warnings_for(item)
        return item

    def list(self, status: str | None = None) -> list[dict]:
        items = []
        for d in self.root.iterdir():
            if d.is_dir() and ID_RE.match(d.name) and (d / "item.json").is_file():
                try:
                    item = self.get(d.name)
                except (json.JSONDecodeError, OSError):
                    continue
                if status in (None, "", "all") or item["status"] == status:
                    items.append(item)
        # Oldest first, so the queue is worked in order.
        items.sort(key=lambda i: (i.get("created_at", ""), i["id"]))
        return items

    def counts(self) -> dict:
        c = {s: 0 for s in STATUSES}
        for i in self.list():
            c[i["status"]] = c.get(i["status"], 0) + 1
        return c

    # -- write -------------------------------------------------------------
    def _save(self, video_id: str, item: dict) -> dict:
        d = self._dir(video_id)
        data = {k: v for k, v in item.items() if k not in ("id", "video_file", "warnings")}
        fd, tmp = tempfile.mkstemp(dir=d, suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.write("\n")
        os.replace(tmp, d / "item.json")
        return self.get(video_id)

    def update(self, video_id: str, fields: dict) -> dict:
        item = self.get(video_id)
        if item["status"] != "pending":
            raise InvalidInput("Only pending videos can be edited. Send it back to pending first.")
        for k, v in fields.items():
            if k not in EDITABLE:
                raise InvalidInput(f"Field '{k}' cannot be edited")
            item[k] = _clean_tags(v) if k == "tags" else str(v)
        item["updated_at"] = _now()
        return self._save(video_id, item)

    def _decide(self, video_id: str, status: str, note: str = "", reviewer: str = "") -> dict:
        item = self.get(video_id)
        item["status"] = status
        item["review_note"] = note.strip()
        item["reviewed_by"] = reviewer.strip()
        item["reviewed_at"] = _now() if status != "pending" else None
        item.setdefault("history", []).append(
            {"status": status, "note": note.strip(), "at": _now(), "by": reviewer.strip()}
        )
        return self._save(video_id, item)

    def approve(self, video_id: str, note: str = "", reviewer: str = "", edits: dict | None = None) -> dict:
        if self.get(video_id)["status"] != "pending":
            raise InvalidInput("This video has already been reviewed")
        if edits:
            self.update(video_id, edits)
        return self._decide(video_id, "approved", note, reviewer)

    def reject(self, video_id: str, note: str = "", reviewer: str = "") -> dict:
        if self.get(video_id)["status"] != "pending":
            raise InvalidInput("This video has already been reviewed")
        if not note.strip():
            # GUESS: a reason is required so the script/voice step can learn from it.
            raise InvalidInput("Please give a reason for rejecting")
        return self._decide(video_id, "rejected", note, reviewer)

    def reopen(self, video_id: str, reviewer: str = "") -> dict:
        if self.get(video_id)["status"] == "uploaded":
            raise InvalidInput("This video is already uploaded")
        return self._decide(video_id, "pending", "Sent back to review", reviewer)

    # -- enqueue (used by the video pipeline) ------------------------------
    def add(self, video_id: str, *, title: str, script: str, description: str = "",
            tags=None, topic: str = "", playlist: str = "", video: str | None = None,
            sources=None, format: str = "") -> dict:
        if not ID_RE.match(video_id):
            raise InvalidInput("id may only use letters, numbers, '-' and '_'")
        d = self.root / video_id
        if (d / "item.json").exists():
            raise InvalidInput(f"'{video_id}' is already in the queue")
        d.mkdir(parents=True, exist_ok=True)
        if video:
            src = Path(video)
            if src.suffix.lower() not in VIDEO_EXTS:
                raise InvalidInput(f"Video must be one of {', '.join(VIDEO_EXTS)}")
            shutil.copy2(src, d / ("video" + src.suffix.lower()))
        item = {
            "title": title, "description": description, "script": script,
            "tags": _clean_tags(tags or []), "topic": topic, "playlist": playlist,
            "sources": list(sources or []), "format": format, "status": "pending", "created_at": _now(),
        }
        (d / "item.json").write_text(json.dumps(item, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return self.get(video_id)
