import datetime as dt
import json
import math
import random
from pathlib import Path

from aisocial import backtest, director, longform, optmath, rules
from aisocial.director_settings import load_settings
from aisocial.package import VideoPackage

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "samples" / "options-csp-demo.json"

SETTINGS = {
    "universe": {"core": ["SPY", "QQQ", "TQQQ"], "members": ["AAPL", "XOM"], "multi_expiry": ["SPY", "QQQ", "AAPL"],
                 "core_exempt_from_multi_expiry": True, "prefer": ["TQQQ"]},
    "rotation": {"window": 10, "max_in_window": 2, "no_back_to_back": True},
    "variety": {"look_window": 5, "format_window": 10, "format_max": 2},
    "earnings": {"block_days": 7},
    "schedule": {"morning": {"sun": "basics_rotation", "mon": "market_conditions", "tue": "csp", "wed": "backtest",
                             "thu": "cc_or_wheel", "fri": "leaps", "sat": "earnings_week_ahead"},
                 "evening": {"fri": "earnings_recap"}},
    "rotations": {"basics_rotation": ["basics", "taxes_accounts", "psychology"], "cc_or_wheel": ["covered_calls", "wheel"]},
    "lengths": {"default": 8},
}


def pkg():
    return VideoPackage.model_validate_json(SAMPLE.read_text())


def test_holidays_2026_2027():
    h26 = rules.nyse_holidays(2026)
    assert dt.date(2026, 4, 3) in h26          # Good Friday
    assert dt.date(2026, 7, 3) in h26          # July 4 is a Saturday: observed Friday
    assert dt.date(2026, 11, 26) in h26        # Thanksgiving
    assert dt.date(2027, 12, 24) in rules.nyse_holidays(2027)  # Christmas on Saturday
    assert dt.date(2026, 11, 27) in rules.half_days(2026)
    assert not rules.is_trading_day(dt.date(2026, 12, 25))
    assert rules.is_trading_day(dt.date(2026, 12, 11))


def test_slots_and_rotations():
    sat = dt.datetime(2026, 12, 12, 4)
    assert rules.slot_for(SETTINGS, sat) == "earnings_week_ahead"
    assert rules.slot_for(SETTINGS, dt.datetime(2026, 12, 11, 16), "evening") == "earnings_recap"
    thu1, thu2 = dt.datetime(2026, 12, 10, 4), dt.datetime(2026, 12, 17, 4)
    assert {rules.slot_for(SETTINGS, thu1), rules.slot_for(SETTINGS, thu2)} == {"covered_calls", "wheel"}


def test_universe_and_rotation():
    assert rules.universe(SETTINGS) == ["SPY", "QQQ", "TQQQ", "AAPL"]  # XOM: no multi-expiry
    log = [{"ticker": "QQQ"}, {"ticker": "SPY"}, {"ticker": "QQQ"}, {"ticker": "AAPL"}]
    assert not rules.rotation_ok("QQQ", log, SETTINGS)      # 2 of last 10
    assert not rules.rotation_ok("AAPL", log, SETTINGS)     # back to back
    assert rules.rotation_ok("SPY", log, SETTINGS)


def test_earnings_filter():
    today = dt.date(2026, 12, 7)
    info = rules.TickerInfo("AAPL", next_earnings=dt.date(2026, 12, 12), earnings_confirmed=True, earnings_known=True)
    assert not rules.earnings_rule("csp", info, today, SETTINGS)[0]          # within 7 days
    assert not rules.earnings_rule("leaps", info, today, SETTINGS)[0]
    assert rules.earnings_rule("backtest", info, today, SETTINGS)[0]          # exempt
    info.next_earnings = dt.date(2026, 12, 22)
    ok, latest, _ = rules.earnings_rule("csp", info, today, SETTINGS)
    assert ok and latest == dt.date(2026, 12, 21)                            # expiry before earnings
    info.earnings_confirmed = False
    assert not rules.earnings_rule("csp", info, today, SETTINGS)[0]          # unconfirmed -> skip
    assert not rules.earnings_rule("csp", rules.TickerInfo("SPY"), today, SETTINGS)[0]  # unknown -> skip


def test_look_never_repeats_theme_or_palette_within_5():
    log = []
    rng = random.Random(1)
    for _ in range(30):
        look = rules.pick_look(log, SETTINGS, rng)
        assert look["theme"] not in {e["theme"] for e in log[-5:]}
        assert look["palette"] not in {e["palette"] for e in log[-5:]}
        log.append(look)


def test_formats_respect_log():
    log = [{"format": "decision_tree"}, {"format": "myth_vs_reality"}, {"format": "decision_tree"},
           {"format": "case_study"}]
    f = rules.allowed_formats("csp", log, SETTINGS)
    assert "case_study" not in f and "decision_tree" not in f and "earnings_recap" not in f
    assert rules.allowed_formats("earnings_recap", log, SETTINGS) == ["earnings_recap"]


def test_key_numbers_recalculated():
    card = optmath.key_numbers(pkg().key_numbers)
    rows = dict(card.rows)
    assert rows["Breakeven"] == "$476.80"
    assert rows["Capital required"] == "$48,000"
    assert rows["Yield / annualized"] == "0.67% / 11.6%"


def test_pmcc_rule_flagged():
    kn = pkg().key_numbers.model_copy(update={"strategy": "pmcc", "strike": 450, "premium": 3,
                                              "long_strike": 400, "long_premium": 60})
    assert any("must be above" in p for p in optmath.key_numbers(kn).problems)


def test_black_scholes_sane():
    c = optmath.bs_price("call", 100, 100, 1, 0.2, r=0)
    assert 7.9 < c < 8.0
    k = optmath.strike_for_delta("put", 500, 0.20, 21 / 365, 0.2)
    assert 470 < k < 490


def _plan(**kw):
    base = dict(today=dt.date(2026, 12, 8), now=dt.datetime(2026, 12, 8, 4), run="morning", pillar="csp",
                playlist="CSP", minutes=2, wpm=150, log=[], look={"theme": "a", "palette": "b", "music": "c", "camera": "zoom",
                                                        "transition": "cut", "font": "Montserrat"},
                formats=["decision_tree", "strategy_breakdown"], hooks=["question"], tickers=[{"ticker": "QQQ"}],
                has_live_data=False)
    base.update(kw)
    return director.Plan(**base)


def test_sample_package_passes_checks():
    problems, _ = rules.check_package(pkg(), _plan())
    assert problems == [] or all("words" in p or "chapters" in p for p in problems), problems


def test_check_catches_confidentiality_and_hype():
    p = pkg()
    p.scenes[0].voiceover += " This ticker passed our filter, so it is free money."
    problems, _ = rules.check_package(p, _plan())
    assert any("chosen" in x for x in problems)
    assert any("hype" in x for x in problems)


def test_check_catches_ticker_and_title():
    p = pkg()
    p.titles.title = "The one thing about puts nobody tells you about cash secured puts"
    problems, _ = rules.check_package(p, _plan(tickers=[{"ticker": "SPY"}]))
    assert any("not in the allowed list" in x for x in problems)
    assert any("max 60" in x for x in problems)


def test_title_skeleton_ignores_tickers_and_numbers():
    a = rules.title_skeleton("Cash secured puts on QQQ: 3 ways to roll")
    b = rules.title_skeleton("Covered calls on SPY: 5 ways to roll")
    assert a == b


def test_speakable():
    assert longform.speakable("Sell the QQQ put at 0.20 delta, 5% yield") == "Sell the Q Q Q put at 0.20 delta, 5 percent yield"
    assert "socks L" in longform.speakable("SOXL LEAPs")


def test_backtest_short_put_on_synthetic_data():
    days = [dt.date(2020, 1, 1) + dt.timedelta(days=i) for i in range(400) if (dt.date(2020, 1, 1) + dt.timedelta(days=i)).weekday() < 5]
    closes = [100 * math.exp(0.0004 * i + 0.02 * math.sin(i / 9)) for i in range(len(days))]
    vols = [20.0] * len(days)
    curve, trades = backtest.short_put(days, closes, vols, 0.2, 7, 5)
    st = backtest.stats(curve, trades, closes)
    assert st["trades"] > 40 and 0 <= st["win_rate_pct"] <= 100 and st["max_drawdown_pct"] <= 0


def test_backtest_rotation():
    assert backtest.next_test([]) == backtest.TESTS[0][0]
    assert backtest.next_test([{"backtest_id": backtest.TESTS[0][0]}]) == backtest.TESTS[1][0]


def test_prompt_fills_placeholders():
    s = director.system_prompt({"internal_rules": "RULES", "style_reference": "STYLE"})
    assert "RULES" in s and "STYLE" in s and "{" + "internal_rules}" not in s


def test_example_settings_load(monkeypatch):
    monkeypatch.delenv("DIRECTOR_SETTINGS", raising=False)
    s = load_settings()
    assert s["universe"]["core"]
    monkeypatch.setenv("DIRECTOR_SETTINGS", "universe: {core: [XYZ]}\n")
    assert load_settings()["universe"]["core"] == ["XYZ"]


def test_public_files_hold_no_confidential_rules():
    text = (ROOT / "prompts" / "director.md").read_text() + (ROOT / "config" / "director.example.yaml").read_text()
    for phrase in ("more than 2 of the last 10", "within the next 7 days", "Lean toward names known for high IV"):
        assert phrase not in text


def test_instagram_uses_written_caption():
    from instagram.caption import build_caption
    cap = build_caption({"instagram_caption": "Hook\n\nline\n\n#options", "title": "x"},
                        {"caption_footer": "Educational content, not financial advice.", "extra_hashtags": ["mindsetcompounded"]})
    assert cap.startswith("Hook") and "#mindsetcompounded" in cap and "Educational" in cap


def test_short_description_links_parent(tmp_path):
    from scheduler.queue import load_queue
    from scheduler.runner import link_parent
    for name, data in (("a", {"title": "long", "status": "uploaded", "video_id": "VID1"}),
                       ("a-short1", {"title": "s", "status": "approved", "parent": "a",
                                     "description": "Full video: {full_video_url}"})):
        (tmp_path / name).mkdir()
        (tmp_path / name / "item.json").write_text(json.dumps(data))
        (tmp_path / name / "video.mp4").write_bytes(b"x")
    items = load_queue(tmp_path)
    short = next(i for i in items if i.name == "a-short1")
    link_parent(short, items)
    assert short.data["description"] == "Full video: https://youtu.be/VID1"


def test_words_per_minute_follows_voice_speed():
    assert director.words_per_minute({"voice": {"kokoro_speed": 0.95}}) == 150
    assert director.words_per_minute({"voice": {"kokoro_speed": 1.19}}) == 188


def test_no_live_data_swaps_earnings_slot(monkeypatch, tmp_path):
    monkeypatch.setattr(rules, "LOG_PATH", tmp_path / "log.json")
    cfg = {"director": {"live_data": False}, "voice": {"kokoro_speed": 1.19}}
    plan = director.make_plan(SETTINGS, when=dt.datetime(2026, 12, 12, 4), offline=True, cfg=cfg)
    assert plan.pillar == "basics" and plan.idea in director.EARNINGS_ANGLES
    assert plan.wpm == 188


def test_no_live_data_skips_evening_run():
    from aisocial.options_pipeline import make_options_video
    assert make_options_video({"director": {"live_data": False}}, run="evening", log=lambda m: None) is None


def test_live_label_rejected_without_live_data():
    p = pkg()
    p.key_numbers.numbers_kind = "live"
    problems, _ = rules.check_package(p, _plan())
    assert any("live" in x for x in problems)


def test_parse_package_accepts_fenced_json_and_rejects_bad():
    import json
    import pytest
    from aisocial.director import parse_package
    data = json.loads(Path("samples/options-csp-demo.json").read_text())
    assert parse_package("```json\n" + json.dumps(data) + "\n```").titles
    with pytest.raises(ValueError):
        parse_package('{"titles": 1}')


def test_thumbnail_is_1280x720_jpg_under_2mb(tmp_path):
    from PIL import Image
    from aisocial.thumbnail import render_thumbnail
    for theme in ("chalkboard", "blueprint grid"):
        out = render_thumbnail("Wheel Beats Holding?", {"theme": theme, "palette": "navy and gold"},
                               tmp_path / f"{theme}.jpg", ticker="QQQ", brand="Mindset Compounded")
        assert Image.open(out).size == (1280, 720) and out.stat().st_size < 2 * 1024 * 1024


def test_reel_cover_is_1080x1920_jpg(tmp_path):
    from PIL import Image
    from aisocial.thumbnail import render_cover
    for theme in ("chalkboard", "blueprint grid"):
        out = render_cover("Most traders sell covered calls at the wrong strike #shorts",
                           {"theme": theme, "palette": "navy and gold"}, tmp_path / f"{theme}.jpg",
                           ticker="SPY", brand="Mindset Compounded")
        assert Image.open(out).size == (1080, 1920)


def test_every_video_gets_topic_tags_plus_two_constant_tags():
    from aisocial.options_pipeline import short_description, video_tags, with_tags, youtube_description
    from aisocial.package import VideoPackage
    pkg = VideoPackage.model_validate_json(Path("samples/options-csp-demo.json").read_text())
    tags = video_tags(pkg, ["MindsetCompounded", "OptionsTrading"], 12)
    assert tags[-2:] == ["MindsetCompounded", "OptionsTrading"] and len(tags) >= 5
    assert len({t.lower() for t in tags}) == len(tags)
    assert "#OptionsTrading" in youtube_description(pkg, [(0, "Intro")], "d")
    assert "#MindsetCompounded" in short_description(pkg, "hook", "d")
    cap = with_tags("Hook line #optionstrading", tags)
    assert cap.lower().count("#optionstrading") == 1 and "#MindsetCompounded" in cap


def test_brand_look_is_navy_and_gold_and_still_rotates_backgrounds():
    from aisocial.looks import BRAND_THEMES
    log = []
    rng = random.Random(2)
    for _ in range(20):
        look = rules.pick_look(log, SETTINGS, rng, brand=True)
        assert look["palette"] == "navy and gold"
        assert look["theme"] in BRAND_THEMES
        assert look["theme"] not in {e["theme"] for e in log[-(len(BRAND_THEMES) - 1):]}
        assert look["font"] == "Montserrat"
        log.append(look)


def test_short_settings_merge_config_over_defaults():
    s = longform.short_settings({"shorts": {"voice": {"kokoro_speed": 1.05}, "captions": {"font_size": 12}}})
    assert s["voice"]["kokoro_speed"] == 1.05 and s["voice"]["trim_silence"] is True
    assert s["captions"]["font_size"] == 12 and s["captions"]["margin_bottom"] == 92
    assert s["captions"]["uppercase"] is False and s["captions"]["font"] == "Montserrat SemiBold"
    assert s["bridge_line"]


def test_shorts_captions_sit_above_the_app_buttons(tmp_path):
    from aisocial import captions
    s = longform.short_settings({})
    ass = tmp_path / "c.ass"
    captions.write_ass([(0.0, 1.0, "hello")], ass, {"captions": {"font": "Montserrat", **s["captions"]}}, 1080, 1920)
    style = next(l for l in ass.read_text().splitlines() if l.startswith("Style:")).split(",")
    margin_l, margin_r, margin_v = int(style[-4]), int(style[-3]), int(style[-2])
    assert margin_v / 288 >= 0.28  # bottom ~28% of a Short is the app's title/description/buttons
    assert margin_l >= 15 and margin_r >= 15


def test_editorial_renderer_reveals_one_thing_at_a_time_and_logs_cues():
    from aisocial.looks import theme
    from aisocial.motion import Renderer
    p = pkg()
    longform.apply_key_numbers(p)
    scene = next(s for s in p.scenes if s.visual.kind in ("list", "tree", "table"))
    r = Renderer("motion", 540, 960, look=theme("blueprint grid", "navy and gold"), editorial=True)
    for t in (0.0, 2.0, 5.0, 9.0):
        r.frame(scene, t, 12.0, 3)
    cues = sorted(r.cues[3])
    assert len(cues) >= 3
    assert max(b - a for a, b in zip(cues, cues[1:])) <= 4.6  # something new at least every ~4.5 s


def test_click_track_and_music_bed(tmp_path):
    from aisocial import audio
    from aisocial.video import probe_duration
    clicks = audio.make_clicks([0.5, 0.6, 2.0], 3.0, tmp_path / "c.wav")
    music = audio.make_music(3.0, tmp_path / "m.wav", audio.MOODS["ambient"])
    assert abs(probe_duration(clicks) - 3.0) < 0.1 and abs(probe_duration(music) - 3.0) < 0.1


def test_prompt_targets_income_seekers_and_script_rules():
    text = (ROOT / "prompts" / "director.md").read_text()
    assert "want steady income from options" in text
    assert "Problem first" in text and "never present a hypothetical".lower() in text.lower()


def test_banner_is_2560x1440(tmp_path):
    from PIL import Image
    from aisocial.banner import render_banner
    out = render_banner(tmp_path / "b.png")
    assert Image.open(out).size == (2560, 1440)


def test_caveats_stay_out_of_the_first_seconds():
    """Retention (2026-12-12): no disclaimer-style wording in hooks, the opening or a Short's first scene."""
    p = pkg()
    assert rules.caveat_problems(p) == []
    first = p.clips[0].first_scene
    p.scenes[first].visual.note = "A comparison tool only. Annualized, not a forecast."
    p.clips[1].hook_line = "Educational only: rolling explained"
    probs = rules.caveat_problems(p)
    assert any("comparison tool" in x for x in probs) and any("Educational only" in x for x in probs)
    p.scenes[first].visual.note = "Example numbers"   # the required label is fine
    p.clips[1].hook_line = "Your put is losing. Here are four ways out."
    assert rules.caveat_problems(p) == []


def test_shorts_are_20_to_35_seconds():
    from aisocial.config import load_config
    cfg = load_config()
    lo, hi = longform.short_word_range(cfg)
    assert 45 <= lo <= 55 and 85 <= hi <= 100
    assert longform.clips_range(cfg) == (3, 3)
    long_clip = pkg().model_copy(deep=True)
    long_clip.clips[0].last_scene = 7
    problems, _ = rules.check_package(long_clip, _plan(clip_words=(lo, hi)))
    assert any("20-35 second Short" in x for x in problems)


def test_cut_off_reply_retries_at_lower_effort(monkeypatch):
    calls = []

    def fake_call(client, model, effort, system, messages):
        calls.append(effort)
        if effort != "low":
            raise director.CutOff("cut off")
        return "{}"

    monkeypatch.setattr(director, "_call", fake_call)
    assert director._call_fitting(None, "m", "high", "s", [], logf=lambda m: None) == "{}"
    assert calls == ["high", "medium", "low"]

    def always_cut(client, model, effort, system, messages):
        raise director.CutOff("cut off")

    monkeypatch.setattr(director, "_call", always_cut)
    import pytest
    with pytest.raises(director.CutOff):
        director._call_fitting(None, "m", "high", "s", [], logf=lambda m: None)


def test_weekly_cadence_six_shorts_one_long():
    from aisocial import cadence
    from aisocial.config import load_config
    for channel in (None, "health"):
        cfg = load_config(channel=channel)
        week = [cadence.todays_plan(cfg, dt.date(2026, 12, 14) + dt.timedelta(days=i)) for i in range(7)]
        assert week.count({"SHORT": 1}) == 6 and week[-1] == {"LONG": 1}   # Mon-Sat Shorts, Sunday long
    cfg = {"cadence": {"long_days": ["Sun"], "shorts_on_long_days": True}}
    assert cadence.todays_plan(cfg, dt.date(2026, 12, 20)) == {"LONG": 1, "SHORT": 1}


def test_shorts_day_plan_and_checks(monkeypatch, tmp_path):
    monkeypatch.setattr(rules, "LOG_PATH", tmp_path / "log.json")
    cfg = {"director": {"live_data": False}, "voice": {"kokoro_speed": 1.14}}
    plan = director.make_plan(SETTINGS, when=dt.datetime(2026, 12, 15, 4), offline=True, cfg=cfg, short_only=True)
    assert plan.short_only and plan.clips == (1, 1)
    msg = director.user_message(plan)
    assert "SHORTS DAY" in msg and '"short_only": true' in msg
    assert director.target_words(plan) < 200
    p = pkg()
    p.clips = p.clips[:1]
    problems, _ = rules.check_package(p, _plan(short_only=True, clips=(1, 1)))
    assert not any("chapters" in x or "clips" in x for x in problems), problems
    long_only = director.make_plan(SETTINGS, when=dt.datetime(2026, 12, 20, 4), offline=True, cfg=cfg,
                                   long_shorts=False)
    assert long_only.clips == (0, 0) and "leave clips empty" in director.user_message(long_only)


def test_shorts_day_uses_short_llm():
    from aisocial.config import load_config
    for channel, key in ((None, "director"), ("health", "health")):
        sec = load_config(channel=channel)[key]
        assert sec["short_llm"]["effort"] == "medium" and sec["llm"]["effort"] == "high"
