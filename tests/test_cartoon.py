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
