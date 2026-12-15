"""The options-channel director: plan the run (code enforces the rules), ask Claude for the
14-section video package, check it, and retry once with the problems listed."""
from __future__ import annotations

import datetime as dt
import json
import logging
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from . import rules
from .config import ROOT
from .director_settings import load_settings
from .package import VideoPackage

log = logging.getLogger("director")
PROMPT = ROOT / "prompts" / "director.md"
EVENTS = ROOT / "config" / "market-events.yaml"
STATE = ROOT / "state" / "director-state.json"
CENTRAL = rules.CENTRAL


@dataclass
class Plan:
    today: dt.date
    now: dt.datetime
    run: str                 # morning | evening
    pillar: str
    playlist: str
    minutes: int
    wpm: int
    log: list[dict]
    look: dict[str, str]
    formats: list[str]
    hooks: list[str]
    tickers: list[dict]
    has_live_data: bool
    market: dict[str, Any] = field(default_factory=dict)
    backtest: dict | None = None
    earnings: dict | None = None
    analytics: dict | None = None
    idea: str | None = None
    clip_words: tuple[int, int] = (49, 93)   # hook + scenes of one Short (20-35 s at Shorts pace)
    clips: tuple[int, int] = (3, 3)          # Shorts cut from the long video
    short_only: bool = False                 # a Shorts day: one Short, no long video (weekly cadence)
    notes: list[str] = field(default_factory=list)   # for the reviewer (data gaps etc.)


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def save_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def macro_events(today: dt.date, days: int = 14) -> list[str]:
    try:
        ev = yaml.safe_load(EVENTS.read_text(encoding="utf-8")) or {}
    except OSError:
        return []
    names = {"fomc": "Fed decision (2 PM ET)", "cpi": "CPI report (8:30 AM ET)", "jobs": "Jobs report (8:30 AM ET)"}
    out = []
    for key, dates in ev.items():
        for d in dates or []:
            d = d if isinstance(d, dt.date) else dt.date.fromisoformat(str(d))
            if today <= d <= today + dt.timedelta(days=days):
                out.append(f"{d} {names.get(key, key)}")
    return sorted(out)


EARNINGS_ANGLES = [
    "What an earnings gap does to a cash-secured put, shown with real past gaps",
    "Implied move vs actual move: how often options over- or under-price earnings, with historical examples",
    "IV crush explained: why option sellers wait until after the report",
    "Covered calls through earnings: the upside you give up on a big gap, with past examples",
    "Why LEAP buyers often wait for the post-earnings IV drop",
    "What an earnings disaster does to a Wheel position, and when to stop wheeling",
]


def words_per_minute(cfg: dict | None) -> int:
    """~150 wpm at the original Kokoro speed 0.95; scales with the configured speed."""
    speed = float(((cfg or {}).get("voice") or {}).get("kokoro_speed", 0.95))
    return int(round(150 * speed / 0.95))


def make_plan(settings: dict | None = None, when: dt.datetime | None = None, run: str = "morning",
              pillar: str | None = None, offline: bool = False, idea: str | None = None,
              rng: random.Random | None = None, cfg: dict | None = None, short_only: bool = False,
              long_shorts: bool = True) -> Plan:
    """short_only: a Shorts day (one Short, no long video). long_shorts=False: the long video
    comes without Shorts cut from it."""
    settings = settings or load_settings()
    now = when or dt.datetime.now(CENTRAL)
    today = now.date()
    pillar = pillar or rules.slot_for(settings, now, run)
    live = (cfg or {}).get("director", {}).get("live_data", True)
    if not live and pillar in ("earnings_week_ahead", "earnings_recap"):
        # No earnings calendar: teach earnings concepts with historical examples instead.
        idea = idea or EARNINGS_ANGLES[now.isocalendar()[1] % len(EARNINGS_ANGLES)]
        pillar = "basics"
    vlog = rules.load_log()
    brand = (cfg or {}).get("director", {}).get("brand_look", True)
    look = rules.pick_look(vlog, settings, rng, brand=brand)
    minutes = settings.get("lengths", {}).get(pillar, settings.get("lengths", {}).get("default", 8))
    plan = Plan(today=today, now=now, run=run, pillar=pillar, playlist=rules.PILLAR_PLAYLIST[pillar],
                minutes=int(minutes), wpm=words_per_minute(cfg), log=vlog, look=look, formats=rules.allowed_formats(pillar, vlog, settings),
                hooks=rules.allowed_hooks(vlog), tickers=[], has_live_data=False, idea=idea)
    from .longform import clips_range, short_word_range
    plan.clip_words, plan.clips = short_word_range(cfg), clips_range(cfg)
    if short_only:
        plan.short_only, plan.clips = True, (1, 1)
    elif not long_shorts:
        plan.clips = (0, 0)
    plan.market = {**rules.market_week(today), "macro_events": macro_events(today)}
    if not live and not offline:
        # No live data: universe + rotation only; numbers must be example or historical.
        plan.tickers = [{"ticker": t, "numbers": "example or historical only"} for t in rules.universe(settings)
                        if rules.rotation_ok(t, vlog, settings)]
        plan.notes.append("No live market data this run: use rounded numbers labelled 'Example numbers' or "
                          "real historical data with period and source. Present no current trade, and do not "
                          "state current prices, dates of upcoming earnings or live IV.")
        from . import marketdata
        if pillar == "market_conditions":
            plan.market["snapshot"] = marketdata.market_snapshot(today)  # historical closes, labelled
        if pillar == "backtest":
            from . import backtest
            try:
                plan.backtest = backtest.run_test(backtest.next_test(vlog), marketdata.Yahoo().history, today)
            except Exception as e:
                plan.notes.append(f"Backtest data failed ({e}); use a simplified illustration.")
    elif rules.universe(settings) and not offline:
        from . import marketdata
        infos, live = marketdata.gather_tickers(rules.universe(settings), today)
        plan.has_live_data = live
        allowed = rules.allowed_tickers(pillar, infos, vlog, settings, today)
        if pillar in ("csp", "covered_calls", "wheel", "leaps"):
            marketdata.add_chains(infos, [r["ticker"] for r in allowed[:6]], pillar, today)
            allowed = rules.allowed_tickers(pillar, infos, vlog, settings, today)
        plan.tickers = allowed
        if not live:
            plan.notes.append("No live prices were available: the video uses historical or example numbers.")
        if pillar == "market_conditions":
            plan.market["snapshot"] = marketdata.market_snapshot(today)
        if pillar in ("earnings_week_ahead", "earnings_recap"):
            state = load_state()
            plan.earnings = marketdata.earnings_week(pillar, today, set(settings.get("universe", {}).get("members", [])), state)
            save_state(state)
            plan.notes += plan.earnings.get("source_notes", [])
        if pillar == "backtest":
            from . import backtest
            tid = backtest.next_test(vlog)
            try:
                plan.backtest = backtest.run_test(tid, marketdata.Yahoo().history, today)
            except Exception as e:  # network or data gap: the director makes a non-backtest angle
                plan.notes.append(f"Backtest data failed ({e}); video falls back to a simplified illustration.")
        from . import analytics
        plan.analytics = analytics.recent(vlog, today)
    elif offline:
        plan.tickers = [{"ticker": t} for t in rules.universe(settings)
                        if rules.rotation_ok(t, vlog, settings)
                        and rules.earnings_rule(pillar, rules.TickerInfo(t), today, settings)[0]]
    if pillar in ("csp", "covered_calls", "wheel", "leaps") and not plan.tickers:
        plan.notes.append("No ticker passed the earnings and rotation rules: the video must use a "
                          "historical case study instead of a current example.")
    return plan


def system_prompt(settings: dict) -> str:
    return (PROMPT.read_text(encoding="utf-8")
            .replace("{internal_rules}", settings.get("internal_rules", "").strip())
            .replace("{style_reference}", settings.get("style_reference", "").strip()))


def target_words(plan: Plan) -> int:
    """Spoken words for the whole package: the long video, or on a Shorts day one Short plus the
    short opening, call to action and outro lines."""
    return plan.clip_words[1] + 40 if plan.short_only else plan.minutes * plan.wpm


SHORT_ONLY_NOTE = (
    "SHORTS DAY: no long video is made today, only ONE Short. Write a compact package: the opening "
    "line, 2-4 scenes for that one Short (at least 1 chapter), the call to action and outro each one "
    "short sentence, and exactly 1 clip covering those scenes (clip_words). Keep every other field "
    "brief. Ignore the long-video length, chapter-count and 3-clip instructions for today; all other "
    "rules still apply.")


def user_message(plan: Plan) -> str:
    def slim(e):
        keep = ("date", "pillar", "format", "ticker", "theme", "palette", "music", "hook_type",
                "title", "title_skeleton", "opening_line", "outro_line", "analytics_change")
        return {k: e.get(k) for k in keep}
    data = {
        "run": {"now": plan.now.strftime("%A %Y-%m-%d %H:%M CT"), "slot": plan.pillar, "playlist": plan.playlist,
                "target_minutes": None if plan.short_only else plan.minutes, "target_words": target_words(plan),
                "short_only": plan.short_only,
                "clip_words": list(plan.clip_words), "clips": list(plan.clips), "live_data": plan.has_live_data},
        "log": [slim(e) for e in plan.log[-10:]],
        "look": plan.look,
        "allowed": {"formats": plan.formats, "hook_types": plan.hooks, "tickers": plan.tickers},
        "market": plan.market,
    }
    if plan.backtest:
        data["backtest"] = plan.backtest
    if plan.earnings:
        data["earnings"] = plan.earnings
    if plan.analytics:
        data["analytics"] = plan.analytics
    if plan.idea:
        data["idea"] = plan.idea
    if plan.notes:
        data["data_gaps"] = plan.notes
    head = "Make today's video package from these inputs.\n\n"
    if plan.short_only:
        head += SHORT_ONLY_NOTE + "\n\n"
    elif plan.clips == (0, 0):
        head += "No Shorts are cut from today's long video: leave clips empty.\n\n"
    return (head + "```json\n"
            + json.dumps(data, indent=1, default=str) + "\n```")


def _schema_text() -> str:
    """The package's JSON schema, given to Claude as text.

    Strict structured output can't be used: the package schema is too big for the API's
    grammar compiler ("compiled grammar is too large"), so Claude writes plain JSON and
    pydantic checks it here."""
    return json.dumps(VideoPackage.model_json_schema(), separators=(",", ":"))


def _extract_json(text: str) -> str:
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else text[3:]
        if text.rstrip().endswith("```"):
            text = text.rstrip()[:-3]
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end < start:
        raise ValueError("no JSON object in the reply")
    return text[start:end + 1]


class CutOff(RuntimeError):
    """The reply ran out of room (max_tokens): thinking plus the package didn't fit."""


LOWER_EFFORT = {"max": "high", "xhigh": "high", "high": "medium", "medium": "low"}


def _call_fitting(client, model, effort, system, messages, logf=print) -> str:
    """_call, and when the reply is cut off at the token limit, again at a lower thinking level
    (less thinking leaves more room for the package) until it fits or there is no lower level."""
    while True:
        try:
            return _call(client, model, effort, system, messages)
        except CutOff:
            lower = LOWER_EFFORT.get(effort)
            if not lower:
                raise
            logf(f"   Package reply was cut off at the token limit; retrying at effort {lower}")
            effort = lower


def _call(client, model, effort, system, messages) -> str:
    # Long output (a 6-12 minute script): stream so the request never hits the HTTP timeout.
    # Server-side fallback re-runs a declined request on another model instead of failing.
    # cache_control: a fix-up retry resends the same long system prompt, which is then read from cache.
    with client.beta.messages.stream(
        model=model, max_tokens=64000, system=system, messages=messages,
        cache_control={"type": "ephemeral"},
        output_config={"effort": effort},
        betas=["server-side-fallback-2026-07-01"], fallbacks="default",
    ) as stream:
        response = stream.get_final_message()
    if response.stop_reason == "refusal":
        raise RuntimeError(f"Package request was declined: {getattr(response, 'stop_details', '')}")
    text = "".join(b.text for b in response.content if getattr(b, "type", "") == "text")
    if not text.strip():
        raise RuntimeError(f"No package returned (stop_reason={response.stop_reason})")
    if response.stop_reason == "max_tokens":
        raise CutOff("Package reply was cut off at the token limit")
    return text


def parse_package(text: str) -> VideoPackage:
    """Raises ValueError (pydantic's ValidationError is one) when the reply isn't a valid package."""
    return VideoPackage.model_validate_json(_extract_json(text))


def write_package(plan: Plan, cfg: dict, settings: dict | None = None, logf=print) -> tuple[VideoPackage, list[str]]:
    """Returns (package, warnings for the reviewer). Raises if the rules still fail after retries."""
    import anthropic

    settings = settings or load_settings()
    client = anthropic.Anthropic()
    d = cfg.get("director", {})
    llm = (d.get("short_llm") if plan.short_only else None) or d.get("llm", cfg["llm"])
    model, effort = llm.get("model", "claude-opus-5-5"), llm.get("effort", "high")
    system = (system_prompt(settings)
              + "\n\n# Reply format\nReply with one JSON object and nothing else (no prose, no code fence). "
                "It must validate against this JSON schema:\n" + _schema_text())
    messages = [{"role": "user", "content": user_message(plan)}]
    problems: list[str] = []
    for attempt in range(3):
        text = _call_fitting(client, model, effort, system, messages, logf)
        try:
            pkg = parse_package(text)
        except ValueError as e:
            problems = [f"The reply is not valid JSON for the schema: {str(e)[:2000]}"]
        else:
            problems, warnings = rules.check_package(pkg, plan)
            if not problems:
                return pkg, warnings
        logf(f"   Package check found {len(problems)} problem(s); asking for a fix: {problems}")
        messages += [{"role": "assistant", "content": text},
                     {"role": "user", "content": "Fix these problems and return the whole package again, "
                                                 "as one JSON object only:\n- " + "\n- ".join(problems)}]
    raise RuntimeError(f"Package still breaks the rules after retries: {problems}")
