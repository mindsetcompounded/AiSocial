"""Settings: secrets come only from environment variables, the rest from config/schedule.json."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

REQUIRED_ENV = ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN")


class ConfigError(RuntimeError):
    pass


@dataclass
class Topic:
    playlist_title: str
    tags: list[str] = field(default_factory=list)
    aliases: list[str] = field(default_factory=list)


@dataclass
class Config:
    timezone: str
    publish_days: list[str]
    publish_times: list[str]
    min_lead_hours: float
    max_uploads_per_run: int
    default_category_id: str
    default_language: str
    playlist_privacy: str
    topics: dict[str, Topic]
    queue_dir: Path
    channel_id: str | None = None
    fallback_topic: str = "other"
    default_contains_synthetic_media: bool = True
    default_made_for_kids: bool = False

    @classmethod
    def load(cls, path: str | os.PathLike | None = None, queue_dir: str | None = None) -> "Config":
        path = Path(path or os.environ.get("SCHEDULER_CONFIG", "config/schedule.json"))
        if not path.exists():
            raise ConfigError(f"Config file not found: {path}")
        raw = json.loads(path.read_text())
        topics: dict[str, Topic] = {}
        for name, t in raw.get("topics", {}).items():
            topic = Topic(**t)
            # Aliases point at the same Topic, so "trading" files into the finance playlist.
            for key in [name, *topic.aliases]:
                topics[key.lower()] = topic
        if not topics:
            raise ConfigError("Config needs at least one topic under 'topics'.")
        return cls(
            timezone=raw.get("timezone", "UTC"),
            publish_days=[d.lower()[:3] for d in raw.get("publish_days", ["mon", "tue", "wed", "thu", "fri", "sat", "sun"])],
            publish_times=raw.get("publish_times", ["17:00"]),
            min_lead_hours=float(raw.get("min_lead_hours", 2)),
            max_uploads_per_run=int(raw.get("max_uploads_per_run", 3)),
            default_category_id=str(raw.get("default_category_id", "22")),
            default_language=raw.get("default_language", "en"),
            playlist_privacy=raw.get("playlist_privacy", "public"),
            topics=topics,
            queue_dir=Path(queue_dir or os.environ.get("SCHEDULER_QUEUE_DIR", raw.get("queue_dir", "data/queue"))),
            channel_id=raw.get("channel_id") or None,
            fallback_topic=raw.get("fallback_topic", "other").lower(),
            default_contains_synthetic_media=bool(raw.get("default_contains_synthetic_media", True)),
            default_made_for_kids=bool(raw.get("default_made_for_kids", False)),
        )


def credentials_from_env() -> dict[str, str]:
    """Return the OAuth values, or raise naming every missing variable."""
    missing = [k for k in REQUIRED_ENV if not os.environ.get(k)]
    if missing:
        raise ConfigError("Missing environment variables: " + ", ".join(missing))
    return {k: os.environ[k] for k in REQUIRED_ENV}
