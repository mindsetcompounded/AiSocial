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


def idea_log_path(cfg: dict[str, Any]) -> Path | None:
    """state/<file>: seed ideas already used, committed by the workflow so later runs skip them."""
    name = cfg.get("idea_log")
    return Path(__file__).resolve().parent.parent / "state" / name if name else None


def load_idea_log(cfg: dict[str, Any]) -> list[dict]:
    path = idea_log_path(cfg)
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path else []
    except (OSError, json.JSONDecodeError):
        return []


def record_idea(cfg: dict[str, Any], entry: dict) -> None:
    path = idea_log_path(cfg)
    if not path:
        return
    log = load_idea_log(cfg) + [entry]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(log[-500:], indent=2), encoding="utf-8")


def _used_ideas(output_dir: Path, cfg: dict[str, Any] | None = None) -> set[str]:
    used = {e["idea"] for e in load_idea_log(cfg or {}) if e.get("idea")}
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
    used = _used_ideas(Path(cfg.get("output_dir", "output")), cfg)
    fresh = [i for i in chosen.get("ideas", []) if i not in used]
    return Pick(topic=topic, playlist=chosen["name"], idea=rng.choice(fresh) if fresh else None)
