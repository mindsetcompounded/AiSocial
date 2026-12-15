"""Rules the code enforces instead of trusting the model: the video log, the weekly slot,
ticker rotation, the earnings filter, the market calendar and the variety rules.

Thresholds and lists come from the private director settings, not from this file.
"""
from __future__ import annotations

import datetime as dt
import json
import random
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import ROOT

LOG_PATH = ROOT / "state" / "video-log.json"

THEMES = [
    "dark trading terminal", "blueprint grid", "whiteboard sketch", "chalkboard", "neon city at night",
    "minimalist paper", "notebook doodles", "newspaper front page", "glass dashboard", "retro 8-bit chart",
    "isometric 3D city", "starfield", "top-down desk with coffee and charts", "blurred cinematic stock footage",
    "abstract gradient motion", "split-screen comparison board",
]
PALETTES = ["green on black", "navy and gold", "white and teal", "purple and magenta neon",
            "cream and charcoal", "orange and slate", "red/green heat map", "monochrome with one accent"]
MUSIC = ["lofi", "cinematic tension", "upbeat electronic", "minimal piano", "ambient"]
CAMERAS = ["zoom", "pan", "parallax", "static"]
TRANSITIONS = ["cut", "swipe", "glitch", "page_turn", "morph"]

PILLAR_PLAYLIST = {
    "earnings_week_ahead": "Earnings Week Ahead", "earnings_recap": "Earnings Recap",
    "basics": "Basics", "taxes_accounts": "Basics", "psychology": "Basics",
    "market_conditions": "Market Conditions", "backtest": "Backtests", "csp": "CSP",
    "covered_calls": "Covered Calls", "wheel": "Wheel", "leaps": "LEAPs",
}
# Search phrases that must appear in the first 40 characters of the title (any one of them).
SEARCH_PHRASES = {
    "csp": ["cash secured put", "cash-secured put", "selling puts", "sell puts", "csp"],
    "covered_calls": ["covered call"],
    "wheel": ["wheel strategy", "the wheel", "options wheel"],
    "leaps": ["leap", "poor man's covered call", "pmcc"],
    "backtest": ["backtest"],
    "market_conditions": ["market", "options", "vix", "volatility"],
    "earnings_week_ahead": ["earnings week ahead", "market week ahead", "earnings this week", "earnings"],
    "earnings_recap": ["earnings recap", "earnings"],
}
# Lines that would hint at how featured examples are chosen. Never allowed in viewer text.
REVEAL_PATTERNS = [
    r"\bour (scanner|system|screen|screener|criteria|filter|model|algorithm|process|rules|method)\b",
    r"\bwe (screen|scan|filter|rank|score)\b", r"\bpassed (our|the) (filter|screen|scan)\b",
    r"\bscreened\b", r"\bselection (rule|method|process|criteria)\b", r"\b(rotation|rotate) (rule|list)\b",
    r"\b(ai|artificial intelligence|automation|automated|bot)\b.{0,40}\b(pick|chose|select|found)",
    r"\b(pick|chose|select)\w*\b.{0,40}\b(by|using) (ai|an algorithm|a scanner|software)\b",
]
HYPE_PATTERNS = [r"free money", r"(?<!not )(?<!no )(?<!n't )(?<!never )\bguarantee", r"can'?t lose", r"risk[- ]free", r"easy money",
                 r"sure thing", r"get rich"]
# Retention (Andy 2026-12-12): no caveat or disclaimer wording in the first seconds of a video or Short,
# nor on a thumbnail/cover. The disclaimer is on the end card and in the description, added by code.
CAVEAT_PATTERN = (r"\b(not (financial|investment|medical|tax) advice|educational (only|purposes)|for education|"
                  r"disclaimer|not a (forecast|prediction|recommendation)|comparison tool|"
                  r"(example|illustration|hypothetical)s? only|past performance|not advice|"
                  r"general information)\b")
TRADE_INSTRUCTION = [r"\byou should (buy|sell|open|place)\b", r"\b(buy|sell) (this|it) now\b",
                     r"\bplace (this|the) trade\b"]

CENTRAL = dt.timezone(dt.timedelta(hours=-6))  # good enough for weekday/date decisions


# ---------- market calendar ----------

def _nth_weekday(year, month, weekday, n):
    d = dt.date(year, month, 1)
    d += dt.timedelta(days=(weekday - d.weekday()) % 7)
    return d + dt.timedelta(weeks=n - 1)


def _last_weekday(year, month, weekday):
    d = dt.date(year, month + 1, 1) - dt.timedelta(days=1) if month < 12 else dt.date(year, 12, 31)
    return d - dt.timedelta(days=(d.weekday() - weekday) % 7)


def _easter(year):
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month = (h + l_ - 7 * m + 114) // 31
    day = ((h + l_ - 7 * m + 114) % 31) + 1
    return dt.date(year, month, day)


def _observed(d):
    if d.weekday() == 5:
        return d - dt.timedelta(days=1)
    if d.weekday() == 6:
        return d + dt.timedelta(days=1)
    return d


def nyse_holidays(year: int) -> dict[dt.date, str]:
    h = {
        _observed(dt.date(year, 1, 1)): "New Year's Day",
        _nth_weekday(year, 1, 0, 3): "Martin Luther King Jr. Day",
        _nth_weekday(year, 2, 0, 3): "Presidents' Day",
        _easter(year) - dt.timedelta(days=2): "Good Friday",
        _last_weekday(year, 5, 0): "Memorial Day",
        _observed(dt.date(year, 6, 19)): "Juneteenth",
        _observed(dt.date(year, 7, 4)): "Independence Day",
        _nth_weekday(year, 9, 0, 1): "Labor Day",
        _nth_weekday(year, 11, 3, 4): "Thanksgiving",
        _observed(dt.date(year, 12, 25)): "Christmas",
    }
    # New Year's on a Saturday is not observed on the prior Friday (NYSE rule).
    return {d: n for d, n in h.items() if d.year == year}


def half_days(year: int) -> dict[dt.date, str]:
    out = {}
    jul3 = dt.date(year, 7, 3)
    if jul3.weekday() < 5 and jul3 not in nyse_holidays(year):
        out[jul3] = "Early close (1 PM ET) before Independence Day"
    out[_nth_weekday(year, 11, 3, 4) + dt.timedelta(days=1)] = "Early close (1 PM ET) after Thanksgiving"
    dec24 = dt.date(year, 12, 24)
    if dec24.weekday() < 5:
        out[dec24] = "Early close (1 PM ET) on Christmas Eve"
    return out


def is_trading_day(d: dt.date) -> bool:
    return d.weekday() < 5 and d not in nyse_holidays(d.year)


def market_week(start: dt.date) -> dict[str, Any]:
    """Holidays and half days from start through the next 4 weeks (for the prompt)."""
    days = [start + dt.timedelta(days=i) for i in range(29)]
    hol = {**nyse_holidays(start.year), **nyse_holidays(start.year + 1)}
    half = {**half_days(start.year), **half_days(start.year + 1)}
    return {
        "holidays": [f"{d} {hol[d]}" for d in days if d in hol],
        "half_days": [f"{d} {half[d]}" for d in days if d in half],
    }


# ---------- log ----------

def load_log(path: Path = LOG_PATH) -> list[dict]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []


def save_log(entries: list[dict], path: Path = LOG_PATH, keep: int = 60) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(entries[-keep:], indent=2) + "\n", encoding="utf-8")


def title_skeleton(title: str) -> str:
    """Title with tickers, numbers and the topic words removed: the 'structure' to compare."""
    t = re.sub(r"\b[A-Z]{2,5}\b", "T", title)
    t = re.sub(r"[$]?\d[\d,.]*\s*%?", "N", t)
    t = t.lower()
    t = re.sub(r"\b(cash[- ]secured puts?|covered calls?|wheel( strategy)?|leaps?|poor man'?s covered call|"
               r"options?|puts?|calls?|backtest(ed)?|earnings)\b", "X", t)
    return re.sub(r"\s+", " ", re.sub(r"[^a-zx tn?:|-]", "", t)).strip()


# ---------- slot ----------

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def slot_for(settings: dict, when: dt.datetime, run: str = "morning") -> str:
    day = DAYS[when.weekday()]
    slot = settings.get("schedule", {}).get(run, {}).get(day)
    if not slot:
        raise ValueError(f"No {run} slot scheduled for {day}")
    rot = settings.get("rotations", {}).get(slot)
    if rot:
        week = when.isocalendar()[1]
        slot = rot[week % len(rot)]
    return slot


# ---------- tickers ----------

@dataclass
class TickerInfo:
    ticker: str
    price: float | None = None
    price_time: str = ""
    next_earnings: dt.date | None = None
    earnings_confirmed: bool = False
    earnings_known: bool = False   # True when a source answered for this ticker
    iv: float | None = None
    extra: dict = field(default_factory=dict)


def universe(settings: dict) -> list[str]:
    u = settings.get("universe", {})
    core = list(u.get("core", []))
    multi = set(u.get("multi_expiry", []))
    members = [t for t in u.get("members", []) if t in multi]
    if not u.get("core_exempt_from_multi_expiry", True):
        core = [t for t in core if t in multi]
    return list(dict.fromkeys(core + members))


def rotation_ok(ticker: str, log: list[dict], settings: dict) -> bool:
    r = settings.get("rotation", {})
    window = r.get("window", 10)
    recent = [e.get("ticker", "").upper() for e in log[-window:]]
    if r.get("no_back_to_back", True) and recent and recent[-1] == ticker.upper():
        return False
    return recent.count(ticker.upper()) < r.get("max_in_window", 2)


EARNINGS_EXEMPT = {"backtest", "earnings_week_ahead", "earnings_recap", "basics", "taxes_accounts",
                   "psychology", "market_conditions"}


def earnings_rule(pillar: str, info: TickerInfo, today: dt.date, settings: dict) -> tuple[bool, dt.date | None, str]:
    """(allowed, latest expiry allowed for a short option, reason).

    Short-option pillars: blocked if earnings within block_days; expiry must be before earnings.
    LEAPs: blocked if earnings within block_days. Unknown or unconfirmed date: blocked.
    """
    if pillar in EARNINGS_EXEMPT:
        return True, None, "exempt"
    block = settings.get("earnings", {}).get("block_days", 7)
    if not info.earnings_known or info.next_earnings is None:
        return False, None, "earnings date unknown"
    if not info.earnings_confirmed:
        return False, None, f"earnings {info.next_earnings} not confirmed"
    days = (info.next_earnings - today).days
    if days <= block:
        return False, None, f"earnings in {days} days"
    if pillar == "leaps":
        return True, None, f"earnings in {days} days"
    latest = info.next_earnings - dt.timedelta(days=1)
    while not is_trading_day(latest):
        latest -= dt.timedelta(days=1)
    latest = min(latest, today + dt.timedelta(days=25))
    return True, latest, f"earnings {info.next_earnings}; expiry must be on or before {latest}"


def allowed_tickers(pillar: str, infos: dict[str, TickerInfo], log: list[dict], settings: dict,
                    today: dt.date) -> list[dict]:
    out = []
    for t in universe(settings):
        if not rotation_ok(t, log, settings):
            continue
        info = infos.get(t) or TickerInfo(t)
        ok, latest, why = earnings_rule(pillar, info, today, settings)
        if not ok:
            continue
        row = {"ticker": t}
        if info.price:
            row["price"] = round(info.price, 2)
            row["price_time"] = info.price_time
        if info.iv:
            row["atm_iv"] = round(info.iv, 3)
        if info.next_earnings:
            row["next_earnings"] = f"{info.next_earnings} ({'confirmed' if info.earnings_confirmed else 'estimated'})"
        if latest:
            row["latest_short_expiry"] = str(latest)
        row.update(info.extra)
        out.append(row)
    prefer = set(settings.get("universe", {}).get("prefer", []))
    out.sort(key=lambda r: (r["ticker"] not in prefer))
    return out


# ---------- variety ----------

def pick_look(log: list[dict], settings: dict, rng: random.Random | None = None,
              brand: bool = False) -> dict[str, str]:
    """brand=True: fixed navy and gold palette on the brand's dark backgrounds (looks.BRAND_THEMES)."""
    from .looks import BRAND_PALETTE, BRAND_THEMES
    rng = rng or random.Random()
    w = settings.get("variety", {}).get("look_window", 5)
    all_themes, all_palettes = (BRAND_THEMES, [BRAND_PALETTE]) if brand else (THEMES, PALETTES)
    recent = log[-min(w, len(all_themes) - 1):] if brand else log[-w:]
    used_themes = {e.get("theme") for e in recent}
    used_palettes = {e.get("palette") for e in recent}
    combos = {(e.get("theme"), e.get("palette"), e.get("music")) for e in log}
    themes = [t for t in all_themes if t not in used_themes] or all_themes
    palettes = [p for p in all_palettes if p not in used_palettes] or all_palettes
    for _ in range(50):
        look = {"theme": rng.choice(themes), "palette": rng.choice(palettes), "music": rng.choice(MUSIC)}
        if (look["theme"], look["palette"], look["music"]) not in combos:
            break
    last = log[-1] if log else {}
    look["camera"] = rng.choice([c for c in CAMERAS if c != last.get("camera")])
    look["transition"] = rng.choice([t for t in TRANSITIONS if t != last.get("transition")])
    from .looks import font_name
    look["font"] = font_name(look["theme"])  # handwritten on sketch themes, clean sans elsewhere
    return look


def allowed_formats(pillar: str, log: list[dict], settings: dict) -> list[str]:
    from .package import FORMATS
    if pillar in ("earnings_week_ahead", "earnings_recap"):
        return [pillar]
    v = settings.get("variety", {})
    recent = [e.get("format") for e in log[-v.get("format_window", 10):]]
    last = log[-1].get("format") if log else None
    out = [f for f in FORMATS if f not in ("earnings_week_ahead", "earnings_recap")
           and f != last and recent.count(f) < v.get("format_max", 2)]
    if pillar == "backtest":
        out = [f for f in out if f in ("backtest_reveal", "side_by_side", "case_study", "myth_vs_reality",
                                       "concept_deep_dive")] or out
    return out


def allowed_hooks(log: list[dict]) -> list[str]:
    from .package import HOOKS
    last = log[-1].get("hook_type") if log else None
    return [h for h in HOOKS if h != last]


# ---------- validation of the director's package ----------

def caveat_problems(pkg) -> list[str]:
    """Caveats belong at the end and in the description: not in the hook, the opening, the first scene
    of the long video or of any Short, the title or the thumbnail (they read as a disclaimer and lose
    the viewer in the first 2 seconds)."""
    out = []

    def scene_text(i: int) -> str:
        if not 0 <= i < len(pkg.scenes):
            return ""
        sc = pkg.scenes[i]
        v = sc.visual
        return " ".join([sc.voiceover, sc.on_screen_text, v.headline, v.value, v.note, *v.items,
                         *[c for r in v.rows for c in r]])
    spots = [("opening line", pkg.opening_line), ("title", pkg.titles.title),
             ("thumbnail text", pkg.thumbnail.text), ("first scene", scene_text(0))]
    for c in pkg.clips:
        spots += [(f"hook line '{c.hook_line}'", c.hook_line),
                  (f"first-frame text of the Short '{c.hook_line}'", f"{c.hook_text} {c.hook_label}"),
                  (f"first scene of the Short starting at scene {c.first_scene}", scene_text(c.first_scene))]
    for where, text in spots:
        m = re.search(CAVEAT_PATTERN, text or "", re.I)
        if m:
            out.append(f"'{m.group(0)}' in the {where}: open on the payoff or a catchy line; caveats go in "
                       "later scenes (the disclaimer is added at the end and in the description)")
    return out


def check_package(pkg, plan) -> tuple[list[str], list[str]]:
    """(problems that must be fixed, warnings for the reviewer)."""
    problems, warnings = [], []
    fp = pkg.fingerprint
    log = plan.log
    if fp.pillar != plan.pillar:
        problems.append(f"fingerprint.pillar is {fp.pillar}, the slot is {plan.pillar}")
    if fp.format not in plan.formats:
        problems.append(f"format {fp.format} is not allowed now; choose from {plan.formats}")
    if fp.hook_type not in plan.hooks:
        problems.append(f"hook type {fp.hook_type} was used last time; choose from {plan.hooks}")
    allowed = {r["ticker"] for r in plan.tickers}
    tick = fp.ticker.upper()
    if tick not in ("", "NONE") and plan.pillar not in ("earnings_week_ahead", "earnings_recap", "backtest") \
            and tick not in allowed:
        problems.append(f"ticker {fp.ticker} is not in the allowed list")
    if pkg.publishing.playlist != PILLAR_PLAYLIST[plan.pillar]:
        problems.append(f"playlist must be {PILLAR_PLAYLIST[plan.pillar]}")
    title = pkg.titles.title
    if len(title) > 60:
        problems.append(f"title is {len(title)} characters; max 60")
    phrases = SEARCH_PHRASES.get(plan.pillar)
    if phrases and not any(p in title[:40].lower() for p in phrases):
        problems.append(f"title needs one of {phrases} in its first 40 characters")
    if len(pkg.titles.alternates) != 3:
        warnings.append("expected 3 alternate titles")
    if len(pkg.thumbnail.text.split()) > 4:
        problems.append("thumbnail text is more than 4 words")
    skel = title_skeleton(title)
    if any(e.get("title_skeleton") == skel for e in log[-10:]):
        problems.append(f"title structure '{skel}' was used in the last 10 videos")
    if log and pkg.opening_line.strip().lower() == (log[-1].get("opening_line") or "").strip().lower():
        problems.append("opening line repeats the last video's")
    if log and pkg.outro_line.strip().lower() == (log[-1].get("outro_line") or "").strip().lower():
        problems.append("outro line repeats the last video's")
    text = "\n".join(pkg.viewer_text())
    for pat in REVEAL_PATTERNS:
        m = re.search(pat, text, re.I)
        if m:
            problems.append(f"viewer-facing text hints at how examples were chosen: '{m.group(0)}'")
    for pat in HYPE_PATTERNS + TRADE_INSTRUCTION:
        m = re.search(pat, text, re.I)
        if m:
            problems.append(f"hype or trade instruction in viewer text: '{m.group(0)}'")
    if pkg.originality.reveals_selection:
        problems.append("the package says a line reveals selection; remove it")
    if not pkg.scenes or not pkg.scenes[0].chapter:
        problems.append("the first scene must start a chapter")
    short_only = getattr(plan, "short_only", False)
    chapters = sum(1 for s in pkg.scenes if s.chapter)
    if chapters < 4 and not short_only:
        problems.append(f"only {chapters} chapters; need at least 4")
    words = sum(len(p.split()) for p in pkg.narration_parts())
    wpm = getattr(plan, "wpm", 150)
    if short_only:  # a Shorts day: the clip's own word check below does the real work
        hi = (getattr(plan, "clip_words", (49, 93))[1] + 40) * 1.5
        if words > hi:
            problems.append(f"voiceover is {words} words; today is a Shorts day, keep the whole "
                            f"package under {int(hi)} words")
    else:
        lo, hi = plan.minutes * wpm * 0.75, plan.minutes * wpm * 1.3
        if not lo <= words <= hi:
            problems.append(f"voiceover is {words} words; aim for about {plan.minutes * wpm} "
                            f"({plan.minutes} minutes at {wpm} wpm)")
    lo_c, hi_c = getattr(plan, "clips", (3, 3))
    if not lo_c <= len(pkg.clips) <= hi_c:
        problems.append(f"mark {lo_c} clips" if lo_c == hi_c else f"mark {lo_c}-{hi_c} clips")
    lo_w, hi_w = getattr(plan, "clip_words", (49, 93))
    for c in pkg.clips:
        if not (0 <= c.first_scene <= c.last_scene < len(pkg.scenes)):
            problems.append(f"clip scenes {c.first_scene}-{c.last_scene} out of range")
            continue
        n = sum(len(pkg.scenes[i].voiceover.split()) for i in range(c.first_scene, c.last_scene + 1))
        n += len(c.hook_line.split())
        if not lo_w * 0.85 <= n <= hi_w * 1.1:
            problems.append(f"clip {c.first_scene}-{c.last_scene} has {n} words; needs {lo_w}-{hi_w} "
                            "(a 20-35 second Short)")
    problems += caveat_problems(pkg)
    if any(n.kind == "example" for n in pkg.numbers_used) and \
            not any("example" in s.visual.note.lower() for s in pkg.scenes):
        problems.append("example numbers are used but no scene note says 'Example numbers'")
    if (any(n.kind == "live" for n in pkg.numbers_used) or pkg.key_numbers.numbers_kind == "live") \
            and not plan.has_live_data:
        problems.append("numbers are labelled live but no live data was provided")
    ht = pkg.publishing.hashtags
    if not 8 <= len(ht) <= 12:
        warnings.append(f"{len(ht)} hashtags; brief asks for 8-12")
    for chk in pkg.earnings_checks:
        if not chk.passes_filter and chk.ticker.upper() == tick:
            problems.append(f"{chk.ticker} fails the earnings filter")
    # Expiry sanity on the trade card.
    kn = pkg.key_numbers
    if kn.expiry:
        try:
            exp = dt.date.fromisoformat(kn.expiry)
        except ValueError:
            problems.append(f"key_numbers.expiry '{kn.expiry}' is not YYYY-MM-DD")
        else:
            if not is_trading_day(exp):
                problems.append(f"expiry {exp} is not a trading day")
            if exp in half_days(exp.year):
                warnings.append(f"expiry {exp} is a half day")
            row = next((r for r in plan.tickers if r["ticker"] == kn.ticker.upper()), None)
            if row and row.get("latest_short_expiry") and kn.strategy in ("csp", "covered_call", "pmcc") \
                    and exp > dt.date.fromisoformat(row["latest_short_expiry"]):
                problems.append(f"expiry {exp} is on or after {kn.ticker}'s earnings")
            if kn.numbers_kind == "live" and kn.dte != (exp - plan.today).days:
                problems.append(f"DTE {kn.dte} doesn't match expiry {exp} (should be {(exp - plan.today).days})")
    return problems, warnings


def log_entry(pkg, plan, item_id: str) -> dict:
    fp = pkg.fingerprint
    return {
        "id": item_id, "date": str(plan.today), "pillar": fp.pillar, "format": fp.format,
        "ticker": fp.ticker.upper() if fp.ticker.lower() != "none" else "",
        "theme": plan.look["theme"], "palette": plan.look["palette"], "music": plan.look["music"],
        "camera": plan.look["camera"], "transition": plan.look["transition"], "font": plan.look["font"],
        "hook_type": fp.hook_type, "title": pkg.titles.title, "title_skeleton": title_skeleton(pkg.titles.title),
        "opening_line": pkg.opening_line, "outro_line": pkg.outro_line,
        "original": pkg.originality.original_element, "summary": pkg.log_entry.summary,
        "analytics_change": pkg.log_entry.analytics_change,
    }
