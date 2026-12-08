"""Pick what the next video is about.

Order (see docs/topics.md):
  1. topics/my-topics.txt - anything Andy writes there is made first, top to bottom.
  2. Trend discovery (aisocial/trends.py) - the default when the list is empty.
  3. Seed ideas from config/channel.yaml - fallback if trend discovery is off or fails.
Every topic that becomes a video is recorded in topics/used.json so it isn't repeated.
"""
from __future__ import annotations

import datetime as dt
import json
import random
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import ROOT


@dataclass
class Pick:
    topic: str          # a topic_mix key, e.g. trading | health | personality
    playlist: str
    idea: str | None    # None = let the writer invent one for the playlist
    source: str = "seed"   # list | trends | seed
    angle: str = ""        # why it's timely (trend discovery), passed to the writer


DONE_MARKER = "# ---- Already made (moved here automatically, ignored) ----"
PREFIXES = {
    "finance": "trading", "trading": "trading", "money": "trading", "investing": "trading",
    "health": "health",
    "personality": "personality", "mindset": "personality", "discipline": "personality",
}


def norm(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", (text or "").lower()))


def _sources(cfg: dict[str, Any]) -> dict[str, Any]:
    # A channel config without a topic_sources section (e.g. Health Compounded) uses seed ideas only.
    if "topic_sources" not in cfg:
        return {"use_list": False, "trends": False}
    return cfg.get("topic_sources") or {}


def _path(cfg: dict[str, Any], key: str, default: str) -> Path:
    p = Path(_sources(cfg).get(key, default))
    return p if p.is_absolute() else ROOT / p


def list_path(cfg) -> Path:
    return _path(cfg, "list_file", "topics/my-topics.txt")


def used_path(cfg) -> Path:
    return _path(cfg, "used_file", "topics/used.json")


# ---------------------------------------------------------------- the topic list

def parse_line(line: str) -> tuple[str | None, str]:
    """'health: Creatine after 40' -> ('health', 'Creatine after 40'). No prefix -> (None, line)."""
    line = line.strip().lstrip("-*•").strip()
    m = re.match(r"^([A-Za-z]+)\s*:\s*(.+)$", line)
    if m and m.group(1).lower() in PREFIXES:
        return PREFIXES[m.group(1).lower()], m.group(2).strip()
    return None, line


def read_list(path: Path) -> list[tuple[str | None, str]]:
    """Open entries of the list file, top to bottom. Comments and the done section are skipped."""
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip() == DONE_MARKER:
            break
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        pillar, text = parse_line(line)
        if text:
            out.append((pillar, text))
    return out


def mark_done(path: Path, text: str, date: str) -> bool:
    """Move the line for `text` into the 'Already made' section at the bottom."""
    if not path.exists():
        return False
    lines = path.read_text(encoding="utf-8").splitlines()
    end = lines.index(DONE_MARKER) if DONE_MARKER in lines else len(lines)
    for i in range(end):
        if lines[i].strip() and not lines[i].lstrip().startswith("#") \
                and norm(parse_line(lines[i])[1]) == norm(text):
            original = lines.pop(i).strip()
            end -= 1
            if DONE_MARKER not in lines:
                while lines and not lines[-1].strip():
                    lines.pop()
                lines += ["", DONE_MARKER]
            lines.append(f"# {date}  {original}")
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            return True
    return False


# ---------------------------------------------------------------- used topics

def load_used(cfg) -> list[dict]:
    try:
        return json.loads(used_path(cfg).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []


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


def used_set(cfg) -> set[str]:
    out = {norm(u.get("idea", "")) for u in load_used(cfg)}
    out |= {norm(u.get("title", "")) for u in load_used(cfg)}
    out |= {norm(i) for i in _used_ideas(Path(cfg.get("output_dir", "output")), cfg)}
    out.discard("")
    return out


def record_used(cfg, entry: dict) -> None:
    """Add a made video's topic to topics/used.json and tick it off the list file."""
    used = load_used(cfg)
    if not any(norm(u.get("idea", "")) == norm(entry.get("idea", "")) for u in used):
        used.append(entry)
        p = used_path(cfg)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(used, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    if entry.get("source") == "list":
        mark_done(list_path(cfg), entry["idea"], entry.get("date", ""))


def apply_record(cfg, record_file: Path) -> int:
    """Re-apply a run's used topics (topics-run.json) onto fresh copies of the topic files."""
    entries = json.loads(record_file.read_text(encoding="utf-8"))
    for e in entries:
        record_used(cfg, e)
    return len(entries)


# ---------------------------------------------------------------- picking

def pick_next(cfg: dict[str, Any], rng: random.Random | None = None,
              topic: str | None = None, playlist: str | None = None,
              exclude: set[str] | None = None) -> Pick:
    """Seed idea from config/channel.yaml for a pillar (random by topic_mix if not given)."""
    rng = rng or random.Random()
    if topic is None:
        topic = _choose_pillar(cfg, rng)
    if topic not in cfg["playlists"]:
        raise ValueError(f"Unknown topic {topic!r}; choose from {list(cfg['playlists'])}")
    lists = cfg["playlists"][topic]
    if playlist:
        lists = [p for p in lists if p["name"] == playlist] or lists
    chosen = rng.choice(lists)
    used = used_set(cfg) | (exclude or set())
    fresh = [i for i in chosen.get("ideas", []) if norm(i) not in used]
    return Pick(topic=topic, playlist=chosen["name"], idea=rng.choice(fresh) if fresh else None)


def _choose_pillar(cfg, rng, among: list[str] | None = None) -> str:
    mix = cfg["topic_mix"]
    topics = [t for t, w in mix.items() if w > 0 and cfg["playlists"].get(t)
              and (among is None or t in among)]
    return rng.choices(topics, weights=[mix[t] for t in topics])[0]


class Planner:
    """Hands out picks for one run: topic list first, then trends, then seed ideas."""

    def __init__(self, cfg: dict[str, Any], topic: str | None = None, log=print,
                 rng: random.Random | None = None):
        self.cfg, self.topic, self.log = cfg, topic, log
        self.rng = rng or random.Random()
        self.taken: set[str] = set()          # handed out this run (not yet recorded)
        self._trend_ideas = None              # fetched once, on first need
        self.made: list[dict] = []            # what this run used, for topics-run.json

    @property
    def pillars(self) -> list[str]:
        return [self.topic] if self.topic else [t for t, w in self.cfg["topic_mix"].items() if w > 0]

    def _fresh(self, idea: str) -> bool:
        n = norm(idea)
        return bool(n) and n not in self.taken and n not in used_set(self.cfg)

    def from_list(self) -> Pick | None:
        if _sources(self.cfg).get("use_list", True) is False:
            return None
        entries = [(p, t) for p, t in read_list(list_path(self.cfg)) if self._fresh(t)]
        if not entries:
            return None
        pillar, text = entries[0]
        playlists = self.cfg["playlists"]
        place = None
        try:
            from . import trends
            place = trends.place(self.cfg, [text]).get(text)
        except Exception as e:
            self.log(f"   couldn't sort '{text}' into a playlist automatically ({e})")
        if pillar is None:
            pillar = place[0] if place else (self.topic or self.cfg.get("daily", {}).get("topic", "trading"))
            if pillar not in playlists:
                pillar = "trading"
        names = [pl["name"] for pl in playlists[pillar]]
        playlist = place[1] if place and place[0] == pillar and place[1] in names else names[0]
        return Pick(topic=pillar, playlist=playlist, idea=text, source="list")

    def from_trends(self) -> Pick | None:
        if _sources(self.cfg).get("trends", True) is False:
            return None
        if self._trend_ideas is None:
            self._trend_ideas = []
            try:
                from . import trends
                self.log("   Looking for trending topics...")
                signals = trends.gather_signals(self.cfg, self.pillars, log=self.log)
                if not signals:
                    self.log("   No trend sources answered; using seed ideas.")
                    return None
                self.log(f"   {sum(map(len, signals.values()))} signals from {len(signals)} sources")
                used = [u.get("idea", "") for u in load_used(self.cfg)]
                ideas = trends.propose(self.cfg, signals, self.pillars, used)
                self._trend_ideas = sorted(ideas, key=lambda i: -i.score)
            except Exception as e:
                self.log(f"   Trend discovery failed ({type(e).__name__}: {e}); using seed ideas.")
                return None
        pool = [i for i in self._trend_ideas if self._fresh(i.idea) and i.pillar in self.pillars]
        if not pool:
            return None
        if not self.topic:  # mix: pick a pillar by the topic_mix weights, among those with ideas
            pillar = _choose_pillar(self.cfg, self.rng, among=sorted({i.pillar for i in pool}))
            pool = [i for i in pool if i.pillar == pillar]
        best = pool[0]
        return Pick(topic=best.pillar, playlist=best.playlist, idea=best.idea,
                    source="trends", angle=best.trend)

    def next(self) -> Pick:
        pick = self.from_list() or self.from_trends()
        if pick is None:
            pick = pick_next(self.cfg, rng=self.rng, topic=self.topic, exclude=self.taken)
        if pick.idea:
            self.taken.add(norm(pick.idea))
        return pick

    def record(self, pick: Pick, title: str) -> None:
        entry = {"date": dt.date.today().isoformat(), "topic": pick.topic, "playlist": pick.playlist,
                 "idea": pick.idea or title, "title": title, "source": pick.source}
        if pick.angle:
            entry["trend"] = pick.angle
        record_used(self.cfg, entry)
        self.made.append(entry)
        run_file = Path(self.cfg.get("output_dir", "output")) / "topics-run.json"
        run_file.parent.mkdir(parents=True, exist_ok=True)
        run_file.write_text(json.dumps(self.made, indent=1, ensure_ascii=False), encoding="utf-8")
