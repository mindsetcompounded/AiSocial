"""Health Compounded: calendar, schedule and the safety checks on scripts."""
import datetime as dt

from aisocial import health
from aisocial.config import load_config


def row(fmt="SHORT", code="HRT"):
    return health.Row(1, "Launch", code, "Heart", fmt, "Blood pressure basics", "Explainer", "BP")


def test_calendar_is_clean():
    rows = health.load_calendar()
    assert len(rows) == 730
    assert sum(r.format == "LONG" for r in rows) == 105
    assert not [r for r in rows if "pregnan" in r.topic.lower()]


def test_next_rows_keep_separate_places():
    rows = health.load_calendar()
    p = {"next_short": 0, "next_long": 0}
    s = health.next_rows(rows, p, "SHORT", 2)
    assert [r.day for r in s] == [1, 2]
    assert health.next_rows(rows, p, "LONG", 1)[0].day == 6
    health.advance(p, "SHORT", 2)
    assert health.next_rows(rows, p, "SHORT", 1)[0].day == 3


def test_schedule_waits_for_start_date():
    cfg = load_config(channel="health")
    cfg["health"]["start_date"] = ""
    assert health.todays_plan(cfg, dt.date(2026, 12, 9)) == {}
    cfg["health"]["start_date"] = "2026-12-09"
    assert health.todays_plan(cfg, dt.date(2026, 12, 8)) == {}
    assert health.todays_plan(cfg, dt.date(2026, 12, 9)) == {"SHORT": 2, "LONG": 1}   # Wednesday
    assert health.todays_plan(cfg, dt.date(2026, 12, 10)) == {"SHORT": 2}              # Thursday


def test_sample_script_passes_checks():
    assert health.check_script(health.sample_script(row()), row()) == []


def test_checks_catch_rule_breaks():
    s = health.sample_script(row())
    s.scenes[0].voiceover = "Take metformin and this tea cures it. 73% of people agree."
    s.scenes[4].visual.kind = "title"
    s.call_to_action = "This is not medical advice, so talk to your own doctor."
    s.facts_used.append("ZZ9")
    out = " | ".join(health.check_script(s, row()))
    for want in ("metformin", "cure", "73", "ZZ9", "rule 13", "alert"):
        assert want in out, want


def test_exercise_and_mood_rules():
    s = health.sample_script(row(code="MOVE"))
    out = " | ".join(health.check_script(s, row(code="MOVE")))
    assert "check with your doctor" in out
    s = health.sample_script(row())
    s.scenes[3].voiceover += " Low mood can follow."
    assert any("crisis line" in p for p in health.check_script(s, row()))


def test_prompt_has_rules_and_facts():
    sp = health.system_prompt()
    assert "Health Compounded" in sp and "BP2" in sp and "HARD RULES" in sp
    assert "[A]" not in health.fact_bank()  # every added fact has been checked


def test_no_ordering_viewers():
    s = health.sample_script(row())
    s.scenes[4].visual.headline = "This is an emergency"
    assert any("orders the viewer" in p for p in health.check_script(s, row()))


def test_neutral_geography_race_religion():
    for bad in ("In the US, adults", "South Asians are at risk", "Call 911 now", "after temple visits",
                "Try a desi breakfast"):
        s = health.sample_script(row())
        s.scenes[1].voiceover = bad
        assert any("rule 17" in p for p in health.check_script(s, row())), bad
    s = health.sample_script(row())
    s.scenes[1].voiceover = "Women and men can feel different signs. Use white rice less often."
    assert not [p for p in health.check_script(s, row()) if "rule 17" in p]


def test_kit_files_are_neutral():
    text = health.system_prompt() + " ".join(f"{r.topic} {r.angle}" for r in health.load_calendar())
    rule17 = text.split("17. Neutral on geography")[1].split("18. When a rule")[0]
    hits = {m.group(0) for m in health.NOT_NEUTRAL.finditer(text.replace(rule17, ""))}
    assert not hits, hits


def test_disclaimer_spoken_once_at_the_end():
    s = health.sample_script(row())
    assert health.REPEAT_WARNING.search(" ".join(s.narration_parts())) is None
    assert s.full_narration().endswith(health.DISCLAIMER_SPOKEN)
    assert "your own doctor" not in health.DISCLAIMER_SPOKEN


def test_hook_is_said_once():
    from aisocial.dedupe import drop_lead_repeat, similar

    assert similar("Nearly half of adults have high blood pressure and feel fine",
                   "Nearly half of adults have high blood pressure, and feel fine.")
    assert not similar("Know your number", "Measure at home")
    assert drop_lead_repeat("Nearly half of adults have high blood pressure and feel fine. Here's why.",
                            "Nearly half of adults have high blood pressure and feel fine.") == "Here's why."
    s = health.sample_script(row())
    s.scenes[0].voiceover = s.hook + " " + s.scenes[0].voiceover
    assert s.narration_parts()[0].count(s.hook) == 1
    assert any("repeats the hook" in p for p in health.check_script(s, row()))
