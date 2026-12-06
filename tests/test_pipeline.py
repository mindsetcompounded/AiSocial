import random

from aisocial.captions import chunk_words
from aisocial.config import load_config
from aisocial.footage import _best_file
from aisocial.topics import pick_next
from aisocial.video import scene_spans
from aisocial.voice import Word, _chars_to_words


def words(text, per=0.4):
    return [Word(t, i * per, (i + 1) * per) for i, t in enumerate(text.split())]


def test_chunks_break_on_punctuation_and_size():
    chunks = chunk_words(words("Hello there. This is a quick test"), per_caption=3)
    assert [c[2] for c in chunks] == ["Hello there.", "This is a", "quick test"]


def test_scene_spans_cover_full_duration():
    w = words("a b c d e f g h i j")
    spans = scene_spans([4, 3, 3], w, total=4.0)
    assert len(spans) == 3
    assert abs(sum(spans) - 4.0) < 1e-6


def test_elevenlabs_chars_to_words():
    chars = list("hi you")
    starts = [0, .1, .2, .3, .4, .5]
    ends = [.1, .2, .3, .4, .5, .6]
    assert [(w.text, w.start, w.end) for w in _chars_to_words(chars, starts, ends)] == [
        ("hi", 0, .2), ("you", .3, .6)]


def test_best_file_prefers_smallest_big_enough():
    files = [
        {"file_type": "video/mp4", "width": 720, "height": 1280, "link": "a"},
        {"file_type": "video/mp4", "width": 1080, "height": 1920, "link": "b"},
        {"file_type": "video/mp4", "width": 2160, "height": 3840, "link": "c"},
    ]
    assert _best_file(files, 1920)["link"] == "b"


def test_pick_respects_topic(tmp_path):
    cfg = load_config()
    cfg["output_dir"] = str(tmp_path)
    p = pick_next(cfg, rng=random.Random(1), topic="health")
    assert p.topic == "health"
    assert p.playlist in {pl["name"] for pl in cfg["playlists"]["health"]}


def test_daily_topic_default_and_override(tmp_path, monkeypatch):
    import aisocial.__main__ as cli

    seen = []
    monkeypatch.setattr(cli, "make_video", lambda cfg, topic=None, log=print: seen.append(topic))
    cfg = {"output_dir": str(tmp_path), "topic_mix": {"trading": 0.4, "health": 0.35, "personality": 0.25},
           "daily": {"videos_per_run": 2, "topic": "trading"}}
    assert cli.run_daily(cfg) == 0
    assert seen == ["trading", "trading"]
    seen.clear()
    cli.run_daily(cfg, 1, "health")
    assert seen == ["health"]
    seen.clear()
    cli.run_daily(cfg, 1, "mix")
    assert seen == [None]
    import pytest
    with pytest.raises(SystemExit):
        cli.run_daily(cfg, 1, "crypto")


def test_hashtag_list_adds_brand_and_shorts_and_caps():
    from aisocial.pipeline import hashtag_list
    cfg = {"channel": {"format": "short"}, "seo": {"always_hashtags": ["MindsetCompounded"], "max_hashtags": 5}}
    tags = hashtag_list(["#Investing", "investing", "Stock Market", "ETFs", "Options", "Rates", "Bonds"], cfg)
    assert tags == ["Investing", "StockMarket", "ETFs", "MindsetCompounded", "Shorts"]
    assert hashtag_list(["A"], {"channel": {"format": "long"}}) == ["A"]
