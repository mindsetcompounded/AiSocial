import json
import random

from aisocial import topics, trends
from aisocial.config import load_config
from aisocial.topics import DONE_MARKER, Planner, mark_done, parse_line, read_list


def cfg_in(tmp_path, list_text="", trends_on=True):
    cfg = load_config()
    cfg["output_dir"] = str(tmp_path / "output")
    (tmp_path / "my-topics.txt").write_text(list_text)
    cfg["topic_sources"] = {"list_file": str(tmp_path / "my-topics.txt"),
                            "used_file": str(tmp_path / "used.json"), "trends": trends_on}
    return cfg


def no_network(monkeypatch, ideas=None, signals=None):
    monkeypatch.setattr(trends, "place", lambda cfg, texts: {})
    monkeypatch.setattr(trends, "gather_signals",
                        lambda cfg, pillars, log=print: signals if signals is not None else {"x": ["y"]})
    monkeypatch.setattr(trends, "propose", lambda cfg, s, pillars, used, per_pillar=4: list(ideas or []))


def idea(pillar, text, score=5, playlist=None):
    cfg = load_config()
    return trends.TrendIdea(pillar=pillar, playlist=playlist or cfg["playlists"][pillar][0]["name"],
                            idea=text, trend="because", score=score)


def test_parse_line_prefixes():
    assert parse_line("health: Creatine after 40") == ("health", "Creatine after 40")
    assert parse_line("Finance: Bond yields") == ("trading", "Bond yields")
    assert parse_line("- Why habits stick") == (None, "Why habits stick")
    assert parse_line("Note: this has a colon") == (None, "Note: this has a colon")


def test_list_comes_first_then_trends(tmp_path, monkeypatch):
    cfg = cfg_in(tmp_path, "# notes\n\nhealth: Creatine after 40\nWhy habits stick\n")
    no_network(monkeypatch, ideas=[idea("trading", "Why chip stocks move together", 9)])
    planner = Planner(cfg, topic="trading", log=lambda m: None)
    a, b, c = planner.next(), planner.next(), planner.next()
    assert (a.source, a.topic, a.idea) == ("list", "health", "Creatine after 40")
    assert (b.source, b.idea) == ("list", "Why habits stick")
    assert b.topic == "trading"  # no prefix, no placement: the run's category
    assert (c.source, c.idea, c.angle) == ("trends", "Why chip stocks move together", "because")


def test_trends_default_respects_category_and_score(tmp_path, monkeypatch):
    cfg = cfg_in(tmp_path)
    no_network(monkeypatch, ideas=[idea("health", "Sleep and blood sugar", 10),
                                   idea("trading", "What sector rotation is", 6),
                                   idea("trading", "Why bond yields matter", 8)])
    planner = Planner(cfg, topic="trading", log=lambda m: None)
    assert planner.next().idea == "Why bond yields matter"
    assert planner.next().idea == "What sector rotation is"
    assert planner.next().source == "seed"  # trend ideas used up -> seed fallback


def test_trend_failure_falls_back_to_seeds(tmp_path, monkeypatch):
    cfg = cfg_in(tmp_path)
    no_network(monkeypatch, signals={})
    p = Planner(cfg, topic="health", log=lambda m: None).next()
    assert p.source == "seed" and p.topic == "health"


def test_trends_off_uses_seeds(tmp_path, monkeypatch):
    cfg = cfg_in(tmp_path, trends_on=False)
    monkeypatch.setattr(trends, "gather_signals", lambda *a, **k: 1 / 0)
    assert Planner(cfg, topic="trading", log=lambda m: None).next().source == "seed"


def test_record_ticks_off_list_and_blocks_repeats(tmp_path, monkeypatch):
    cfg = cfg_in(tmp_path, "# notes\nhealth: Creatine after 40\nWhy habits stick\n")
    no_network(monkeypatch, ideas=[idea("trading", "Creatine after 40!", 9)])
    planner = Planner(cfg, topic="trading", log=lambda m: None)
    first = planner.next()
    planner.record(first, "Creatine After 40: What Research Says")
    text = (tmp_path / "my-topics.txt").read_text()
    assert DONE_MARKER in text and "health: Creatine after 40" in text.split(DONE_MARKER)[1]
    assert read_list(tmp_path / "my-topics.txt") == [(None, "Why habits stick")]
    used = json.loads((tmp_path / "used.json").read_text())
    assert used[0]["idea"] == "Creatine after 40" and used[0]["source"] == "list"
    run = json.loads((tmp_path / "output" / "topics-run.json").read_text())
    assert run == used
    # A new run: the trend idea that repeats a made topic is skipped
    nxt = Planner(cfg, topic="trading", log=lambda m: None)
    nxt.next()  # list entry
    assert nxt.next().source == "seed"


def test_apply_record_is_idempotent(tmp_path):
    cfg = cfg_in(tmp_path, "Why habits stick\n")
    rec = tmp_path / "run.json"
    rec.write_text(json.dumps([{"date": "2026-12-07", "idea": "Why habits stick", "source": "list",
                                "title": "T", "topic": "personality", "playlist": "P"}]))
    topics.apply_record(cfg, rec)
    topics.apply_record(cfg, rec)
    assert len(json.loads((tmp_path / "used.json").read_text())) == 1
    assert read_list(tmp_path / "my-topics.txt") == []


def test_mark_done_missing_line(tmp_path):
    f = tmp_path / "t.txt"
    f.write_text("A topic\n")
    assert not mark_done(f, "Something else", "2026-12-07")


def test_seed_pick_skips_used(tmp_path):
    cfg = cfg_in(tmp_path)
    seeds = [i for pl in cfg["playlists"]["health"] for i in pl["ideas"]]
    (tmp_path / "used.json").write_text(json.dumps([{"idea": s} for s in seeds[:-1]]))
    cfg["playlists"]["health"] = [{"name": "All", "ideas": seeds}]
    assert topics.pick_next(cfg, rng=random.Random(0), topic="health").idea == seeds[-1]


def test_gather_signals_skips_failing_sources(monkeypatch):
    monkeypatch.setattr(trends, "google_trends", lambda: ["AI stocks (500K+ searches)"])
    monkeypatch.setattr(trends, "google_news", lambda q: 1 / 0)
    monkeypatch.setattr(trends, "reddit_top", lambda s: ["Post"])
    monkeypatch.setattr(trends, "week_change", lambda t: 1.5)
    logs = []
    s = trends.gather_signals(load_config(), ["trading"], log=logs.append)
    assert "Google Trends: top US searches today" in s
    assert any(k.startswith("Reddit r/stocks") for k in s)
    assert any("Market themes" in k for k in s)
    assert any("skipped" in m for m in logs)
