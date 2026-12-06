"""Pick what the next video is about from the topic mix and playlists."""
from __future__ import annotations

import json
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class Pick:
    topic: str          # a topic_mix key, e.g. trading | health | personality
    playlist: str
    idea: str | None    # None = let the writer invent one for the playlist


def _used_ideas(output_dir: Path) -> set[str]:
    used = set()
    for meta in output_dir.glob("*/metadata.json"):
        try:
            meta_data = json.loads(meta.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        idea = meta_data.get("idea")
        # Offline test runs and rejected videos don't use up an idea.
        if idea and not meta_data.get("offline_test") and meta_data.get("status") != "rejected":
            used.add(idea)
    return used


def pick_next(cfg: dict[str, Any], rng: random.Random | None = None,
              topic: str | None = None, playlist: str | None = None) -> Pick:
    rng = rng or random.Random()
    mix = cfg["topic_mix"]
    if topic is None:
        topics = [t for t, w in mix.items() if w > 0 and cfg["playlists"].get(t)]
        topic = rng.choices(topics, weights=[mix[t] for t in topics])[0]
    if topic not in cfg["playlists"]:
        raise ValueError(f"Unknown topic {topic!r}; choose from {list(cfg['playlists'])}")
    lists = cfg["playlists"][topic]
    if playlist:
        lists = [p for p in lists if p["name"] == playlist] or lists
    chosen = rng.choice(lists)
    used = _used_ideas(Path(cfg.get("output_dir", "output")))
    fresh = [i for i in chosen.get("ideas", []) if i not in used]
    return Pick(topic=topic, playlist=chosen["name"], idea=rng.choice(fresh) if fresh else None)
