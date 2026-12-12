from types import SimpleNamespace as N

from aisocial import cartoon
from aisocial.looks import theme
from aisocial.motion import HOOK_INDEX, Renderer


def _scene(kind, **k):
    v = dict(kind=kind, headline="Premium collected", value="$240", items=["A: one", "B: two"], numbers=[1, 2],
             numbers2=[], rows=[], legs=[], spot=0, note="Example numbers")
    v.update(k)
    return N(chapter="", voiceover="You collect premium", on_screen_text="", visual=N(**v))


def test_settings_per_format():
    assert cartoon.settings({}) is None
    assert cartoon.settings({"animation": {"enabled": False}}) is None
    assert cartoon.settings({"animation": {"enabled": True}}, "short")
    assert cartoon.settings({"animation": {"enabled": True}}, "long") is None
    assert cartoon.settings({"animation": {"enabled": True, "formats": ["short", "long"]}}, "long")


def test_props_follow_the_words():
    assert cartoon.pick_prop("collect the premium", "finance", 0) == "coins"
    assert cartoon.pick_prop("sleep better at night", "health", 0) == "moon"
    assert cartoon.pick_prop("zzz", "health", 0) in cartoon.FALLBACK["health"]


def test_animated_frames_render_for_both_channels():
    for look, ch in ((theme("blueprint grid", "navy and gold"), "finance"),
                     (theme("clinical ECG", "health teal"), "health")):
        r = Renderer("motion", 540, 960, look=look, editorial=True, animation={"enabled": True}, channel=ch)
        for kind, idx in (("title", HOOK_INDEX), ("stat", 1), ("list", 2), ("tree", 3), ("myth_fact", 4)):
            for t in (0.0, 0.4, 2.0):
                img = r.frame(_scene(kind), t, 4.0, idx)
                assert img.size == (540, 960)
        c = cartoon.Cast(540, 960, look, ch)
        img = r.bg.copy()
        c.end_wave(img, 0.5)


def test_story_scenes_render_in_both_formats():
    from aisocial.storyspec import StorySpec
    spec = StorySpec.model_validate({"setting": "street", "cast": [
        {"look": "man_casual", "action": "walk_in", "say": "I'd buy at $45"},
        {"look": "woman_suit", "action": "talk"}], "props": ["money_stack", "chart_up"]})
    for look in (theme("blueprint grid", "navy and gold"), theme("clinical ECG", "health teal")):
        for W, H in ((540, 960), (960, 540)):
            r = Renderer("motion", W, H, look=look, editorial=True, animation={"enabled": True, "guide": False})
            sc = _scene("story", story=spec)
            for t in (0.0, 1.0, 3.0):
                assert r.frame(sc, t, 4.0, 1).size == (W, H)


def test_story_package_sample_validates():
    from pathlib import Path

    from aisocial.package import VideoPackage
    pkg = VideoPackage.model_validate_json(Path("samples/options-story-demo.json").read_text())
    assert any(s.visual.kind == "story" for s in pkg.scenes)


def test_health_checks_read_speech_bubbles():
    from aisocial import health
    from aisocial.storyspec import StorySpec
    row = next(r for r in health.load_calendar() if r.format == "SHORT")
    s = health.sample_script(row)
    sc = s.scenes[0].model_copy(update={"visual": health.HVisual(kind="story", story=StorySpec.model_validate(
        {"setting": "street", "cast": [{"look": "older_man", "action": "talk", "say": "Only 9876 steps"}]}))})
    s = s.model_copy(update={"scenes": [sc] + s.scenes[1:]})
    assert any("9876" in p for p in health.check_script(s, row))
