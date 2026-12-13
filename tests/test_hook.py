"""First frame of a Short (aisocial/hook.py): the big number or the photo, never an unshown number."""
import json
from pathlib import Path

from PIL import Image

from aisocial import hook
from aisocial.package import VideoPackage

ROOT = Path(__file__).resolve().parents[1]


def test_number_must_be_in_the_clip():
    c = hook.plan("Paid to wait.", "Premium: $1.50 Collected: $150", hook_text="Paid to wait",
                  hook_number="$999", hook_label="made up")
    assert c.number == "" and c.label == ""  # never a number the Short doesn't show


def test_script_number_kept_with_label():
    c = hook.plan("Get paid to wait.", "Collected: $150", hook_text="Paid to wait", hook_number="$150",
                  hook_label="collected today")
    assert (c.text, c.number, c.label) == ("Paid to wait", "$150", "collected today")


def test_empty_number_with_text_means_photo():
    c = hook.plan("Your put is in the money.", "Strike: $45", hook_text="Your put is in the money",
                  fallbacks=[("$45", "Strike")])
    assert c.number == ""


def test_older_scripts_borrow_the_stat_card():
    c = hook.plan("Feeling fine tells you nothing.", "45.4% Adults with high BP",
                  fallbacks=[("45.4%", "Adults with high BP")])
    assert c.number == "45.4%" and c.label == "Adults with high BP"


def test_number_in_hook_line_wins():
    assert hook.plan("Three trades made 40% this year.", "").number == "40%"
    assert hook.first_number("Since 2020 it fell 12 points") == "12"


def test_long_hook_text_falls_back_to_hook_line():
    c = hook.plan("Short line.", "", hook_text="one two three four five six seven eight nine")
    assert c.text == "Short line"


def test_options_sample_cards_and_draw():
    pkg = VideoPackage.model_validate(json.loads((ROOT / "samples/options-pro-demo.json").read_text()))
    cards = [hook.options_card(pkg, c) for c in pkg.clips]
    assert cards[0].number == "$150" and cards[2].number == ""
    from aisocial.longform import look_theme
    from aisocial.motion import HOOK_INDEX, Renderer
    th = look_theme("dark trading terminal", "green on black")
    for card in cards[:1] + cards[2:]:
        r = Renderer("motion", 540, 960, look=th, editorial=True, pro=True)
        sc = pkg.scenes[0].model_copy(update={"visual": hook.visual(pkg.scenes[0].visual, card)})
        img = r.frame(sc, 0.0, 2.0, HOOK_INDEX)
        assert isinstance(img, Image.Image) and img.size == (540, 960)


def test_settings_can_switch_it_off():
    assert hook.settings({"shorts": {"first_frame": {"enabled": False}}}) is None
    assert hook.settings({})["photo_tint"] < 0.58
