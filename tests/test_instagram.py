import json

import pytest

from instagram.caption import build_caption
from instagram.client import InstagramClient, InstagramError, TokenExpired
from instagram.poster import WrongAccount, run_auto, videos_in

CFG = {"username": "mindsetcompounded", "max_hashtags": 5, "extra_hashtags": ["mindsetcompounded"],
       "caption_footer": "Educational content, not financial or medical advice.", "max_wait_minutes": 1}


def test_caption_has_title_description_footer_and_tags():
    cap = build_caption({"title": "Why Muscle Matters", "description": "Muscle helps blood sugar.\n#old",
                         "hashtags": ["health", "#Fitness Over 40", "health"]}, CFG)
    assert cap.startswith("Why Muscle Matters\n\nMuscle helps blood sugar.")
    assert "#old" not in cap and "not financial or medical advice" in cap
    assert cap.endswith("#health #fitnessover40 #mindsetcompounded")


def test_caption_skips_footer_when_already_disclaimed_and_caps_tags():
    cap = build_caption({"title": "T", "description": "Educational only.",
                         "hashtags": [f"t{i}" for i in range(20)]}, CFG)
    assert "Educational content" not in cap
    tags = cap.split("\n\n")[-1].split()
    assert len(tags) == 5 and tags[-1] == "#mindsetcompounded"


def test_caption_fits_instagram_limit():
    assert len(build_caption({"title": "T", "description": "x" * 5000, "hashtags": ["a"]}, CFG)) <= 2200


class Resp:
    def __init__(self, status, data):
        self.status_code, self._d = status, data

    def json(self):
        return self._d


class Session:
    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []

    def request(self, method, url, timeout=None, **kw):
        self.calls.append((method, url, kw))
        return self.responses.pop(0)


def test_client_errors():
    ig = InstagramClient("tok", session=Session(Resp(400, {"error": {"code": 190, "message": "expired"}})))
    with pytest.raises(TokenExpired):
        ig.me()
    ig = InstagramClient("tok", session=Session(Resp(200, {"status_code": "ERROR", "status": "bad"})))
    with pytest.raises(InstagramError):
        ig.wait_until_ready("c1", sleep=lambda s: None)


def test_create_reel_sends_reels_params():
    s = Session(Resp(200, {"id": "c1"}))
    assert InstagramClient("tok", session=s).create_reel("42", "https://x/v.mp4", "cap") == "c1"
    method, url, kw = s.calls[0]
    assert method == "POST" and url.endswith("/42/media")
    assert kw["data"]["media_type"] == "REELS" and kw["data"]["video_url"] == "https://x/v.mp4"


def make_run(tmp_path, *ids, **extra):
    for i in ids:
        d = tmp_path / "videos-1" / i
        d.mkdir(parents=True)
        (d / "video.mp4").write_bytes(b"v")
        (d / "metadata.json").write_text(json.dumps({"title": f"Title {i}", "hashtags": [], **extra.get(i, {})}))
    return tmp_path / "videos-1"


class FakeIG:
    def __init__(self, username="mindsetcompounded", fail_urls=()):
        self.username, self.fail_urls, self.created, self.published = username, fail_urls, [], []

    def me(self):
        return "42", self.username

    def create_reel(self, ig_id, url, caption, share_to_feed=True, cover_url=None, thumb_offset_ms=None):
        self.created.append(url)
        self.covers = getattr(self, "covers", []) + [cover_url or thumb_offset_ms]
        return url

    def wait_until_ready(self, container, max_minutes=10):
        if container in self.fail_urls:
            raise InstagramError("ERROR")

    def publish(self, ig_id, container):
        self.published.append(container)
        return "m1"

    def permalink(self, media_id):
        return "https://instagram.com/reel/x"


class FakeGH:
    def __init__(self, folder, posted=()):
        self.folder, self.tags, self.releases = folder, set(posted), []

    def recent_video_artifacts(self, max_age_hours, prefix="videos-"):
        return [{"name": prefix + "1"}]

    def download_artifact(self, art, dest):
        return self.folder

    def is_posted(self, i):
        return i in self.tags

    def claim(self, i, sha):
        assert i not in self.tags
        self.tags.add(i)

    def unclaim(self, i):
        self.tags.discard(i)

    def host_video(self, i, video):
        self.releases.append(i)
        return 7, f"https://github.com/r/releases/download/ig-{i}/video.mp4"

    def remove_release(self, rid):
        self.releases.pop()

    def host_file(self, rid, path, name, ctype):
        return f"https://github.com/r/releases/download/x/{name}"

    def direct_link(self, url):
        return url + "?signed"


def test_posts_next_unposted_and_cleans_up(tmp_path):
    folder = make_run(tmp_path, "a", "b", "c", b={"status": "rejected"})
    gh, ig = FakeGH(folder, posted={"a"}), FakeIG()
    posted = run_auto(ig, gh, CFG, "sha", count=2)
    assert [v.item_id for v, _ in posted] == ["c"]  # a already posted, b rejected
    assert gh.tags == {"a", "c"} and gh.releases == []


def test_falls_back_to_direct_link(tmp_path):
    gh = FakeGH(make_run(tmp_path, "a"))
    ig = FakeIG(fail_urls={"https://github.com/r/releases/download/ig-a/video.mp4"})
    run_auto(ig, gh, CFG, "sha")
    assert ig.published == ["https://github.com/r/releases/download/ig-a/video.mp4?signed"]


def test_failure_removes_marker_so_it_retries(tmp_path):
    gh = FakeGH(make_run(tmp_path, "a"))
    url = "https://github.com/r/releases/download/ig-a/video.mp4"
    with pytest.raises(InstagramError):
        run_auto(FakeIG(fail_urls={url, url + "?signed"}), gh, CFG, "sha")
    assert gh.tags == set() and gh.releases == []


def test_refuses_other_account(tmp_path):
    gh = FakeGH(make_run(tmp_path, "a"))
    with pytest.raises(WrongAccount):
        run_auto(FakeIG(username="someone"), gh, CFG, "sha")
    assert gh.tags == set()


def test_videos_in_skips_offline_tests(tmp_path):
    folder = make_run(tmp_path, "a", "b", b={"offline_test": True})
    assert [v.item_id for v in videos_in(folder)] == ["a"]


def test_unified_login_token_uses_facebook_host_and_assigned_accounts():
    s = Session(Resp(200, {"data": [{"id": "1784"}]}), Resp(200, {"username": "mindsetcompounded"}))
    ig = InstagramClient("EAAtoken", session=s)
    assert ig.me() == ("1784", "mindsetcompounded")
    assert s.calls[0][1] == "https://graph.facebook.com/v26.0/me/assigned_instagram_accounts"
    with pytest.raises(InstagramError):
        ig.refresh_token()


def test_instagram_login_token_uses_instagram_host():
    s = Session(Resp(200, {"user_id": "9", "username": "mindsetcompounded"}))
    assert InstagramClient("IGAAtoken", session=s).me() == ("9", "mindsetcompounded")
    assert s.calls[0][1].startswith("https://graph.instagram.com/")


def test_system_user_token_finds_account_through_page():
    s = Session(Resp(200, {"data": []}),
                Resp(200, {"data": [{"id": "p1"}, {"id": "p2", "instagram_business_account":
                                                   {"id": "1784", "username": "mindsetcompounded"}}]}))
    assert InstagramClient("EAAtoken", session=s).me() == ("1784", "mindsetcompounded")
    assert "me/accounts" in s.calls[1][1]


def test_caption_uses_at_most_five_hashtags_and_skips_shorts():
    cap = build_caption({"title": "T", "description": "D", "tags": ["sector rotation explained"],
                         "hashtags": ["Investing", "Shorts", "StockMarket", "ETFs", "Options", "Bonds", "Rates"]},
                        {"extra_hashtags": ["mindsetcompounded"], "max_hashtags": 8})
    tags = cap.split("\n\n")[-1].split()
    assert len(tags) == 5 and "#shorts" not in tags and tags[-1] == "#mindsetcompounded"
    assert tags[0] == "#investing"
def test_caption_drops_repeated_disclaimer_sentence():
    desc = ("Covered calls cap your upside. Educational only, not financial advice.\n\n"
            "Educational only, not financial advice. Trading involves risk.")
    cap = build_caption({"title": "T", "description": desc, "hashtags": []}, CFG)
    assert cap.count("not financial advice") == 1 and "Trading involves risk." in cap


def test_tag_for_drops_trailing_dash():
    from instagram.github import tag_for
    t = tag_for("20261206-174201-covered-calls-explained-the-income-and-the-hidden-")
    assert t.startswith("ig-20261206-174201-covered-calls") and not t.endswith("-") and len(t) <= 63
    assert not tag_for("a--b c-").endswith("-") and tag_for("a--b c-") == "ig-a-b-c"


def test_access_blocked_is_its_own_error_with_trace_id():
    from instagram.client import AccessBlocked
    ig = InstagramClient("EAAtoken", session=Session(Resp(400, {"error": {
        "message": "API access blocked.", "type": "OAuthException", "code": 200, "fbtrace_id": "Abc"}})))
    with pytest.raises(AccessBlocked, match="fbtrace_id Abc"):
        ig.me()


def test_cover_jpg_is_sent_as_cover_url(tmp_path):
    folder = make_run(tmp_path, "a", "b")
    (folder / "a" / "cover.jpg").write_bytes(b"jpg")
    ig = FakeIG()
    run_auto(ig, FakeGH(folder), CFG, "sha", count=2)
    assert ig.covers == ["https://github.com/r/releases/download/x/cover.jpg", 2500]


def test_create_reel_sends_cover_or_frame():
    s = Session(Resp(200, {"id": "c1"}), Resp(200, {"id": "c2"}))
    ig = InstagramClient("tok", session=s)
    ig.create_reel("42", "v", "cap", cover_url="https://x/c.jpg")
    ig.create_reel("42", "v", "cap", thumb_offset_ms=2500)
    assert s.calls[0][2]["data"]["cover_url"] == "https://x/c.jpg" and "thumb_offset" not in s.calls[0][2]["data"]
    assert s.calls[1][2]["data"]["thumb_offset"] == "2500"
