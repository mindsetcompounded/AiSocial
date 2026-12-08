import json
from datetime import datetime, timezone

import pytest

from scheduler.config import Config, ConfigError, credentials_from_env
from scheduler.runner import run_once
from scheduler.slots import next_free_slots

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)  # Monday 07:00 New York


class FakeYT:
    def __init__(self, playlists=None, fail_upload=False, fail_playlist=False):
        self.playlists = dict(playlists or {})
        self.uploads, self.added, self.created = [], [], []
        self.fail_upload, self.fail_playlist = fail_upload, fail_playlist

    def upload_video(self, path, body):
        if self.fail_upload:
            raise RuntimeError("boom")
        self.uploads.append((path.name, body))
        return f"vid{len(self.uploads)}"

    channel = ("UC_test", "Test")

    def my_channel(self):
        return self.channel

    def set_thumbnail(self, vid, path):
        pass

    def list_my_playlists(self):
        return dict(self.playlists)

    def create_playlist(self, title, privacy):
        pid = f"PL_{title}"
        self.created.append(title)
        self.playlists[title] = pid
        return pid

    def add_to_playlist(self, pid, vid):
        if self.fail_playlist:
            raise RuntimeError("quota")
        self.added.append((pid, vid))


@pytest.fixture(autouse=True)
def no_retry_wait(monkeypatch):
    monkeypatch.setattr("scheduler.runner.PLAYLIST_RETRY_DELAYS", (0, 0, 0))


@pytest.fixture
def cfg(tmp_path):
    (tmp_path / "q").mkdir()
    conf = {
        "timezone": "America/New_York", "publish_times": ["17:00"], "min_lead_hours": 2,
        "max_uploads_per_run": 5,
        "topics": {"finance": {"playlist_title": "Money", "tags": ["finance"]},
                   "health": {"playlist_title": "Health", "tags": []}},
    }
    p = tmp_path / "schedule.json"
    p.write_text(json.dumps(conf))
    return Config.load(p, tmp_path / "q")


def add(cfg, name, **data):
    (cfg.queue_dir / f"{name}.mp4").write_bytes(b"x")
    d = {"video": f"{name}.mp4", "title": name, "topic": "finance", "status": "approved", **data}
    (cfg.queue_dir / f"{name}.json").write_text(json.dumps(d))


def read(cfg, name):
    return json.loads((cfg.queue_dir / f"{name}.json").read_text())


def test_uploads_only_approved_into_daily_slots(cfg):
    add(cfg, "a"); add(cfg, "b", topic="health"); add(cfg, "c", status="draft")
    yt = FakeYT(playlists={"Money": "PL_existing"})
    run_once(cfg, yt, now=NOW)
    assert [u[0] for u in yt.uploads] == ["a.mp4", "b.mp4"]
    # 17:00 New York = 22:00 UTC; one per day
    assert read(cfg, "a")["publish_at"] == "2026-12-07T22:00:00Z"
    assert read(cfg, "b")["publish_at"] == "2026-12-08T22:00:00Z"
    assert yt.uploads[0][1]["status"]["privacyStatus"] == "private"
    assert ("PL_existing", "vid1") in yt.added       # reuses existing playlist
    assert yt.created == ["Health"]                   # creates missing one
    assert read(cfg, "c")["status"] == "draft"


def test_skips_slots_already_taken(cfg):
    add(cfg, "old", status="uploaded", video_id="v0", playlist_id="p", publish_at="2026-12-07T22:00:00Z")
    add(cfg, "new")
    run_once(cfg, FakeYT(), now=NOW)
    assert read(cfg, "new")["publish_at"] == "2026-12-08T22:00:00Z"


def test_tags_merge_topic_tags(cfg):
    add(cfg, "a", tags=["etf", "finance"])
    yt = FakeYT()
    run_once(cfg, yt, now=NOW)
    assert yt.uploads[0][1]["snippet"]["tags"] == ["etf", "finance"]


def test_bad_items_marked_failed(cfg):
    add(cfg, "bad", topic="crypto")
    (cfg.queue_dir / "missing.json").write_text(json.dumps(
        {"video": "nope.mp4", "title": "t", "topic": "finance", "status": "approved"}))
    yt = FakeYT()
    run_once(cfg, yt, now=NOW)
    assert yt.uploads == []
    assert "unknown topic" in read(cfg, "bad")["error"]
    assert "not found" in read(cfg, "missing")["error"]


def test_upload_failure_recorded(cfg):
    add(cfg, "a")
    run_once(cfg, FakeYT(fail_upload=True), now=NOW)
    assert read(cfg, "a")["status"] == "failed"


def test_playlist_failure_retried_next_run(cfg):
    add(cfg, "a")
    run_once(cfg, FakeYT(fail_playlist=True), now=NOW)
    d = read(cfg, "a")
    assert d["status"] == "uploaded" and d["video_id"] == "vid1" and "playlist_id" not in d
    yt = FakeYT()
    run_once(cfg, yt, now=NOW)
    assert yt.uploads == []                       # no duplicate upload
    assert read(cfg, "a")["playlist_id"] == "PL_Money"


def test_dry_run_changes_nothing(cfg):
    add(cfg, "a")
    rows = run_once(cfg, None, dry_run=True, now=NOW)
    assert rows[0]["result"] == "would upload"
    assert read(cfg, "a")["status"] == "approved"


def test_pinned_publish_time_in_past_fails(cfg):
    add(cfg, "a", publish_at="2026-01-01T00:00:00Z")
    run_once(cfg, FakeYT(), now=NOW)
    assert "in the past" in read(cfg, "a")["error"]


def test_max_uploads_per_run(cfg):
    cfg.max_uploads_per_run = 1
    add(cfg, "a"); add(cfg, "b")
    yt = FakeYT()
    run_once(cfg, yt, now=NOW)
    assert len(yt.uploads) == 1


def test_slot_respects_lead_time_and_days():
    # Monday 21:00 UTC = 16:00 NY; with 2h lead, Monday 17:00 NY is too soon.
    now = datetime(2026, 12, 7, 21, 0, tzinfo=timezone.utc)
    s = next_free_slots(now, 1, set(), timezone="America/New_York", publish_days=["wed"],
                        publish_times=["17:00"], min_lead_hours=2)
    assert s[0] == datetime(2026, 12, 9, 22, 0, tzinfo=timezone.utc)


def test_missing_env_vars_named(monkeypatch):
    for k in ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(ConfigError, match="YOUTUBE_REFRESH_TOKEN"):
        credentials_from_env()


# --- review-queue layout: data/queue/<id>/item.json + video.<ext> -------------

def add_rq(cfg, ident, ext="mp4", **data):
    d = cfg.queue_dir / ident
    d.mkdir()
    (d / f"video.{ext}").write_bytes(b"x")
    item = {"title": ident, "topic": "health", "status": "approved", "tags": [],
            "review_note": "looks good", "history": [{"status": "approved", "by": "reviewer"}], **data}
    (d / "item.json").write_text(json.dumps(item))


def read_rq(cfg, ident):
    return json.loads((cfg.queue_dir / ident / "item.json").read_text())


def test_review_queue_layout_uploads_and_keeps_foreign_keys(cfg):
    add_rq(cfg, "abc123", ext="mov")
    yt = FakeYT()
    rows = run_once(cfg, yt, now=NOW)
    assert yt.uploads[0][0] == "video.mov"
    assert rows[0]["item"] == "abc123"
    d = read_rq(cfg, "abc123")
    assert d["status"] == "uploaded" and d["review_note"] == "looks good"
    assert [h["status"] for h in d["history"]] == ["approved", "uploaded"]
    assert d["history"][-1]["by"] == "scheduler"
    assert yt.uploads[0][1]["status"]["containsSyntheticMedia"] is True  # config default


def test_review_queue_pending_and_rejected_ignored(cfg):
    add_rq(cfg, "p", status="pending"); add_rq(cfg, "r", status="rejected")
    yt = FakeYT()
    run_once(cfg, yt, now=NOW)
    assert yt.uploads == []


def test_explicit_playlist_name_wins(cfg):
    add_rq(cfg, "x", playlist="Special Series")
    yt = FakeYT()
    run_once(cfg, yt, now=NOW)
    assert yt.created == ["Special Series"]


def test_empty_topic_uses_fallback_and_free_topic_with_playlist_ok(cfg):
    cfg.topics["other"] = cfg.topics["health"].__class__(playlist_title="Misc")
    add_rq(cfg, "e", topic="")
    add_rq(cfg, "f", topic="travel", playlist="Trips")
    add_rq(cfg, "g", topic="travel")
    yt = FakeYT()
    run_once(cfg, yt, now=NOW)
    assert sorted(yt.created) == ["Misc", "Trips"]
    assert read_rq(cfg, "g")["status"] == "failed"


def test_folder_without_video_fails(cfg):
    add_rq(cfg, "nov")
    (cfg.queue_dir / "nov" / "video.mp4").unlink()
    run_once(cfg, FakeYT(), now=NOW)
    d = read_rq(cfg, "nov")
    assert d["status"] == "failed" and "no video file" in d["error"]


def test_topic_alias_maps_to_same_playlist(tmp_path):
    (tmp_path / "q").mkdir()
    conf = {"topics": {"finance": {"playlist_title": "Money", "aliases": ["Trading"]}}}
    (tmp_path / "s.json").write_text(json.dumps(conf))
    c = Config.load(tmp_path / "s.json", tmp_path / "q")
    add(c, "t", topic="trading")
    yt = FakeYT()
    run_once(c, yt, now=NOW)
    assert yt.created == ["Money"]


def test_shipped_config_loads():
    c = Config.load("config/schedule.json")
    assert c.timezone == "America/Chicago"
    assert c.topics["personality"].playlist_title == c.topics["growth"].playlist_title


def test_wrong_channel_stops_before_upload(cfg):
    from scheduler.runner import ChannelMismatch
    cfg.channel_id = "UC_brand"
    add(cfg, "a")
    yt = FakeYT()
    with pytest.raises(ChannelMismatch):
        run_once(cfg, yt, now=NOW)
    assert yt.uploads == []
    yt.channel = ("UC_brand", "Brand")
    run_once(cfg, yt, now=NOW)
    assert len(yt.uploads) == 1


def test_drafts_upload_private_without_publish_time(cfg):
    add(cfg, "a"); add(cfg, "b")
    yt = FakeYT()
    run_once(cfg, yt, now=NOW, drafts=True)
    assert len(yt.uploads) == 2
    for _, body in yt.uploads:
        assert body["status"]["privacyStatus"] == "private"
        assert "publishAt" not in body["status"]
    assert read(cfg, "a")["status"] == "uploaded"
    assert "publish_at" not in read(cfg, "a")


def test_all_pending_requires_drafts(cfg, tmp_path):
    from scheduler.__main__ import main
    add(cfg, "a", status="pending")
    assert main(["--config", str(tmp_path / "schedule.json"), "--queue", str(cfg.queue_dir),
                 "run", "--all-pending", "--dry-run"]) == 2
    assert read(cfg, "a")["status"] == "pending"


def test_expired_sign_in_stops_with_clear_message(cfg, tmp_path, monkeypatch, capsys):
    import scheduler.youtube
    from scheduler.__main__ import main

    class RefreshError(Exception):
        pass

    class ExpiredYT(FakeYT):
        def __init__(self, **_):
            super().__init__()

        def my_channel(self):
            raise RefreshError("invalid_grant: Token has been expired or revoked.")

        def upload_video(self, path, body):
            raise RefreshError("invalid_grant: Token has been expired or revoked.")

    monkeypatch.setattr(scheduler.youtube, "YouTubeClient", ExpiredYT)
    for k in ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN"):
        monkeypatch.setenv(k, "x")
    add(cfg, "a")
    assert main(["--config", str(tmp_path / "schedule.json"), "--queue", str(cfg.queue_dir), "run"]) == 4
    err = capsys.readouterr().err
    assert "::error::YouTube sign-in expired" in err
    assert read(cfg, "a")["status"] == "approved"


def test_fit_tags_stays_under_youtube_limit():
    from scheduler.runner import _fit_tags
    tags = _fit_tags([f"long search phrase number {i}" for i in range(40)] + ["#Shorts"])
    assert sum(len(t) + (2 if " " in t else 0) for t in tags) + len(tags) - 1 <= 500
    assert all(not t.startswith("#") for t in tags)
def test_upload_limit_defers_rest_without_failing(cfg):
    for n in ("a", "b", "c"):
        add(cfg, n)

    class Capped(FakeYT):
        def upload_video(self, path, body):
            if self.uploads:
                raise RuntimeError("uploadLimitExceeded: The user has exceeded the number of videos")
            return super().upload_video(path, body)

    yt = Capped()
    rows = run_once(cfg, yt, now=NOW, drafts=True)
    assert [r["result"] for r in rows] == ["uploaded", "deferred", "deferred"]
    assert len(yt.uploads) == 1                       # stopped trying after the cap
    assert read(cfg, "b")["status"] == "approved" and read(cfg, "c")["status"] == "approved"


def test_playlist_add_retried_within_run(cfg):
    add(cfg, "a")

    class Flaky(FakeYT):
        tries = 0

        def add_to_playlist(self, pid, vid):
            self.tries += 1
            if self.tries < 3:
                raise RuntimeError("409 SERVICE_UNAVAILABLE")
            super().add_to_playlist(pid, vid)

    yt = Flaky()
    rows = run_once(cfg, yt, now=NOW, drafts=True)
    assert rows[0]["result"] == "uploaded" and yt.added == [("PL_Money", "vid1")]
