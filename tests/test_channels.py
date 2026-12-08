"""Parent brand (config/channel.yaml) + child channels (config/channels/*.yaml)."""
import json

import pytest

from aisocial import config, topics
from aisocial.pipeline import channel_look, with_constant_tags
from aisocial.script import SYSTEM, system_prompt
from instagram.client import InstagramClient
from instagram.github import GitHub


def test_parent_is_default(monkeypatch):
    monkeypatch.delenv("AISOCIAL_CHANNEL", raising=False)
    cfg = config.load_config()
    assert cfg["channel"]["name"] == "Mindset Compounded"
    assert cfg["_channel_key"] == "main"
    assert system_prompt(cfg) == SYSTEM


def test_health_child_inherits_and_overrides(monkeypatch):
    monkeypatch.delenv("AISOCIAL_CHANNEL", raising=False)
    parent = config.load_config()
    cfg = config.load_config(channel="health")
    assert cfg["channel"]["name"] == "Health Compounded"
    assert cfg["_parent"] == "Mindset Compounded"
    assert cfg["topic_mix"] == {"health": 1}                    # lists/maps of topics replaced
    assert set(cfg["playlists"]) == {"health"}
    assert cfg["director"]["enabled"] is False
    assert cfg["llm"] == parent["llm"] and cfg["captions"]["font"] == parent["captions"]["font"]  # inherited
    assert cfg["voice"]["kokoro_speed"] == parent["voice"]["kokoro_speed"]
    assert cfg["channel"]["format"] == parent["channel"]["format"]  # nested keys merge
    assert cfg["output_dir"] != parent["output_dir"]
    assert cfg["review_queue_dir"] != parent["review_queue_dir"]
    assert "Health Compounded" in system_prompt(cfg) and "Rules:" in system_prompt(cfg)
    assert channel_look(cfg, "motion")["accent"]


def test_channel_from_env(monkeypatch):
    monkeypatch.setenv("AISOCIAL_CHANNEL", "health")
    assert config.load_config()["channel"]["name"] == "Health Compounded"


def test_unknown_channel():
    with pytest.raises(ValueError, match="health"):
        config.load_config(channel="nope")


def test_merge_replaces_lists():
    assert config.merge({"a": {"x": 1, "y": [1]}, "b": 2}, {"a": {"y": [3]}}) == {"a": {"x": 1, "y": [3]}, "b": 2}


def test_constant_tags():
    assert with_constant_tags(["sleep", "Health Compounded", "deep sleep"], ["HealthCompounded", "HealthOver40"]) == \
        ["sleep", "deepsleep", "HealthCompounded", "HealthOver40"]
    assert with_constant_tags(["a b"], []) == ["a b"]  # parent channel: unchanged


def test_idea_log_skips_used_ideas(tmp_path, monkeypatch):
    monkeypatch.setattr(topics, "idea_log_path", lambda cfg: tmp_path / "ideas.json")
    cfg = {"topic_mix": {"health": 1}, "output_dir": str(tmp_path / "out"), "idea_log": "x",
           "playlists": {"health": [{"name": "P", "ideas": ["one", "two"]}]}}
    topics.record_idea(cfg, {"idea": "one"})
    assert all(topics.pick_next(cfg).idea == "two" for _ in range(10))
    topics.record_idea(cfg, {"idea": "two"})
    assert topics.pick_next(cfg).idea is None
    assert json.loads((tmp_path / "ideas.json").read_text())[0]["idea"] == "one"


def test_child_configs_are_separate():
    sched = json.load(open(config.ROOT / "config" / "schedule-health.json"))
    main = json.load(open(config.ROOT / "config" / "schedule.json"))
    assert sched["channel_id"] and sched["channel_id"] != main["channel_id"]
    assert sched["queue_dir"] == config.load_config(channel="health")["review_queue_dir"]
    ig = json.load(open(config.ROOT / "config" / "instagram-health.json"))
    assert ig["artifact_prefix"] == "health-videos-" and ig["username"] != "mindsetcompounded"


class FakeSession:
    def __init__(self, routes):
        self.routes = routes

    def request(self, method, url, **kw):
        path = url.split("/v26.0/")[1]
        body = self.routes[path]

        class R:
            status_code = 200
            ok = True
            text = json.dumps(body)

            def json(self):
                return body
        return R()


@pytest.mark.parametrize("want,expect", [("healthcompounded", "2"), ("mindsetcompounded", "1")])
def test_one_token_picks_channel_account(want, expect):
    pages = {"data": [{"instagram_business_account": {"id": "1", "username": "mindsetcompounded"}},
                      {"instagram_business_account": {"id": "2", "username": "healthcompounded"}}]}
    s = FakeSession({"me/assigned_instagram_accounts": {"data": []}, "me/accounts": pages})
    ig = InstagramClient("EAAtoken", session=s, username=want)
    assert ig.me()[0] == expect


def test_artifacts_by_channel_prefix():
    gh = GitHub.__new__(GitHub)
    now = "2026-12-08T10:00:00Z"
    arts = [{"name": "videos-5", "created_at": now}, {"name": "health-videos-3", "created_at": now}]

    class R:
        def json(self):
            return {"artifacts": arts}
    gh._req = lambda *a, **k: R()
    from datetime import datetime, timezone
    t = datetime(2026, 12, 8, 11, tzinfo=timezone.utc)
    assert [a["name"] for a in gh.recent_video_artifacts(36, t)] == ["videos-5"]
    assert [a["name"] for a in gh.recent_video_artifacts(36, t, prefix="health-videos-")] == ["health-videos-3"]


def test_assigned_list_without_channel_falls_back_to_pages():
    pages = {"data": [{"instagram_business_account": {"id": "2", "username": "healthcompounded"}}]}
    s = FakeSession({"me/assigned_instagram_accounts": {"data": [{"id": "1", "username": "mindsetcompounded"}]},
                     "me/accounts": pages})
    assert InstagramClient("EAAtoken", session=s, username="healthcompounded").me()[0] == "2"
