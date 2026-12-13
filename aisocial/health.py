"""Health Compounded videos from Andy's kit: master prompt + fact bank + 730-day calendar.

Each run takes the next calendar rows (Shorts and long videos keep separate places), asks Claude
for a script that follows prompts/health/master.md and uses only prompts/health/fact-bank.md
numbers, checks the safety rules in code, and renders it: animated medical cards on a clinical
background, Pexels clips for people, food and exercise, the disclaimer (Shorts: on the end card
while it is spoken; long videos: on screen for 4 seconds right after the hook), burned-in captions
and a soft generated music bed. Nothing here publishes: YouTube gets
private drafts (the scheduler), Instagram posts the Shorts (its own workflow).
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from .dedupe import sentences, similar
from .storyspec import StorySpec

ROOT = Path(__file__).resolve().parent.parent
PROMPTS = ROOT / "prompts" / "health"
CALENDAR = ROOT / "config" / "health-calendar.csv"
PROGRESS = ROOT / "state" / "health-progress.json"

DISCLAIMER_SCREEN = "General information, not medical advice. Talk to your doctor."
# Andy 2026-12-08: said once, at the very end, at 2x speed; "your doctor" (not "your own doctor").
DISCLAIMER_SPOKEN = "This is general information, not medical advice. Talk to your doctor."
DISCLAIMER_TEMPO = 2.0
REPEAT_WARNING = re.compile(r"not medical advice|general information|talk to your (own )?doctor", re.I)
DISCLAIMER_DESC = ("For general awareness only, not medical advice. Always consult a qualified health "
                   "professional about your own health. In an emergency, call your local emergency number.")
EMERGENCY_LINE = "If you think it's an emergency, call your local emergency number."
# Andy 2026-12-08: inform, don't order. The viewer decides whether to call.
COMMAND_WORDS = re.compile(r"this is an emergency|call (911|999|112|your local emergency number) now|"
                           r"you must call|call immediately|immediately call", re.I)
CRISIS_LINE = ("If you're thinking about harming yourself, you're not alone. Reach out to your local "
               "crisis line or emergency number.")
# Andy 2026-12-08: neutral on geography, race and religion; the only group difference is women vs men.
NOT_NEUTRAL = re.compile(
    r"\b(U\.?S\.?A?|United States|Americans?|U\.?K\.?|Britain|British|England|Canada|Canadians?|India|Indians?|"
    r"Asians?|South Asians?|Hispanics?|Latinos?|Latinas?|Africans?|Europeans?|desi|Caucasians?|"
    r"Hindus?|Muslims?|Christians?|Sikhs?|Jewish|Buddhists?|temples?|churches|church|mosques?|Diwali|Ramadan|"
    r"Christmas|Eid|Easter|Hanukkah|thali|roti|paneer|dal|namkeen|chilla|paratha|gutka|paan|NHS|911|999|112|988)\b")

Kind = Literal["title", "stat", "range", "list", "compare", "myth_fact", "alert", "bars",
               "line_chart", "footage", "story"]


class HVisual(BaseModel):
    kind: Kind
    headline: str = Field("", description="Short heading, max 6 words.")
    value: str = Field("", description="stat: the number as shown, e.g. '120/80'.")
    band: Literal["", "green", "amber", "red"] = Field("", description="stat: colour band.")
    items: list[str] = Field(default_factory=list, description="Labels, tips or bands, max 8 words each.")
    numbers: list[float] = Field(default_factory=list, description="bars/line_chart data (fact-bank only).")
    note: str = Field("", description="Small footnote, e.g. the source organisation.")
    story: StorySpec | None = Field(None, description="story only: a full-screen cartoon scene acting the "
                                                      "line out (setting, 1-2 stick-figure people, 0-2 props).")


class HScene(BaseModel):
    voiceover: str = Field(description="What the narrator says in this scene, 1-3 short sentences.")
    on_screen_text: str = Field("", description="<= 8 words shown on screen.")
    visual: HVisual
    footage_query: str = Field("", description="For footage: 2-5 word Pexels search, e.g. 'older man walking park'.")
    photo_query: str = Field("", description=(
        "2-5 word free stock photo search (Pexels) for real photos shown behind this scene while it is "
        "said, e.g. 'woman 50s checking blood pressure', 'oatmeal berries breakfast', 'older man lifting "
        "dumbbells'. Concrete people, foods and objects; adults 40+; no brand names, logos or words."))
    music_mood: str = Field("", description="calm | hopeful | serious")
    chapter: str = Field("", description="LONG only: chapter name when this scene starts a new chapter.")


class SafetyCheck(BaseModel):
    no_medicine_advice: bool
    no_supplement_dose_or_cure_claims: bool
    only_fact_bank_numbers: bool
    no_exaggerated_habit_claims: bool
    emergency_or_crisis_rule_followed: bool
    exercise_or_food_safety_line_if_needed: bool
    disclaimer_present: bool
    in_scope: bool


class HealthScript(BaseModel):
    day: int
    pillar_code: str
    format: Literal["SHORT", "LONG"]
    topic: str
    angle: str
    title: str = Field(description="<= 60 characters, no ALL CAPS. Click-worthy and curiosity-driven, but true "
                                   "and about what the video actually covers (rule 14).")
    thumbnail_text: str = Field(description="<= 5 words.")
    hook: str = Field(description="First line spoken and on screen from frame one, under 2 seconds: the payoff "
                                  "or a catchy phrase (a question is optional). Never a disclaimer or caveat.")
    hook_number: str = Field("", description=(
        "SHORT: the one big number on frame one (sound off), as shown, e.g. '120/80', '30%', '7 hours'. "
        "It must be a number a scene shows. '' if none fits: frame one then shows the photo with hook_text."))
    hook_label: str = Field("", description="SHORT: 1-3 words under hook_number, e.g. 'blood pressure'. Or ''.")
    hook_text: str = Field("", description=(
        "SHORT: 2-6 punchy words on frame one with the number or photo, e.g. 'Check this after 40'. The "
        "voice still says the hook. Never a caveat."))
    scenes: list[HScene]
    disclaimer_spoken: str = Field(DISCLAIMER_SPOKEN, description="Leave as is: the fixed disclaimer is "
                                                                     "added at the very end automatically.")
    call_to_action: str = Field(description="One small action for today, e.g. 'Try it after dinner tonight.' "
                                            "Not follow/subscribe: that line is added automatically.")
    emergency_or_crisis_line: str = Field("", description="The exact emergency or crisis line used, or ''.")
    description: str = Field(description="2-4 sentences for YouTube/Instagram (the disclaimer is added for you).")
    hashtags: list[str] = Field(description="5-10 hashtags without #.")
    facts_used: list[str] = Field(description="Fact-bank IDs, e.g. ['BP2', 'EX3'].")
    sources_line: str = Field(description="Organisations behind the facts used, e.g. 'Sources: AHA, CDC'.")
    safety_notes: str = ""
    safety_check: SafetyCheck

    def narration_parts(self) -> list[str]:
        """Scene by scene as spoken: hook joins the first scene, disclaimer + CTA the last."""
        from .dedupe import drop_lead_repeat

        parts = [s.voiceover.strip() for s in self.scenes]
        # Don't say the hook twice: scene 1 often opens by restating it
        parts[0] = f"{self.hook.strip()} {drop_lead_repeat(parts[0], self.hook, 0.8)}".strip()
        parts[-1] = f"{parts[-1]} {self.call_to_action.strip()}".strip()
        return parts

    def full_narration(self) -> str:
        return " ".join(self.narration_parts() + [DISCLAIMER_SPOKEN])


# ---------------- calendar and progress ----------------

@dataclass
class Row:
    day: int
    phase: str
    pillar_code: str
    pillar: str
    format: str
    topic: str
    angle: str
    fact_groups: str


def load_calendar(path: Path = CALENDAR) -> list[Row]:
    with open(path, encoding="utf-8", newline="") as f:
        return [Row(int(r["day"]), r["phase"], r["pillar_code"], r["pillar"], r["format"], r["topic"],
                    r["angle"], r["fact_groups"]) for r in csv.DictReader(f)]


def load_progress(path: Path = PROGRESS) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"next_short": 0, "next_long": 0, "titles": [], "made": []}


def save_progress(p: dict, path: Path = PROGRESS) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    p["titles"] = p.get("titles", [])[-60:]
    p["made"] = p.get("made", [])[-800:]
    path.write_text(json.dumps(p, indent=2) + "\n", encoding="utf-8")


def next_rows(rows: list[Row], progress: dict, fmt: str, n: int) -> list[Row]:
    """The next n calendar rows of one format, in calendar order; wraps after the last."""
    pool = [r for r in rows if r.format == fmt]
    start = progress.get("next_short" if fmt == "SHORT" else "next_long", 0)
    return [pool[(start + i) % len(pool)] for i in range(n)] if pool else []


def advance(progress: dict, fmt: str, n: int = 1) -> None:
    key = "next_short" if fmt == "SHORT" else "next_long"
    progress[key] = progress.get(key, 0) + n


def todays_plan(cfg: dict, today: dt.date) -> dict:
    """What a scheduled run makes today: {'SHORT': n, 'LONG': n}, or {} before the start date."""
    h = cfg.get("health") or {}
    start = str(h.get("start_date") or "").strip()
    if not start or today < dt.date.fromisoformat(start):
        return {}
    long_days = [d.lower()[:3] for d in h.get("long_days", ["wed", "sat"])]
    plan = {"SHORT": int(h.get("shorts_per_day", 2))}
    if today.strftime("%a").lower() in long_days:
        plan["LONG"] = 1
    return plan


# ---------------- prompt, generation, checks ----------------

def fact_bank() -> str:
    return (PROMPTS / "fact-bank.md").read_text(encoding="utf-8")


def system_prompt() -> str:
    return ((PROMPTS / "master.md").read_text(encoding="utf-8") + "\n\n" + fact_bank()
            + "\n\n# Reply format\nReply with one JSON object and nothing else (no prose, no code fence). "
              "It must validate against this JSON schema:\n"
            + json.dumps(HealthScript.model_json_schema(), separators=(",", ":")))


def daily_request(row: Row, titles: list[str]) -> str:
    words = (f"{SHORT_WORDS[0]}-{SHORT_WORDS[1]} spoken words before the automatic follow line and disclaimer "
             "(a 20-35 second Short; up to 90 if a required safety line is needed), 3-5 scenes") \
        if row.format == "SHORT" else \
        "700-1,100 spoken words, 14-24 scenes, with 4-7 chapters (set 'chapter' on the first scene of each)"
    return (f"DAY {row.day} of 730\nPillar: {row.pillar_code} – {row.pillar}\nFormat: {row.format} ({words})\n"
            f"Topic: {row.topic}\nAngle: {row.angle}\n"
            f"Fact groups to draw from: {row.fact_groups} (plus EM1 and MH1 if needed)\n"
            "Geography: neutral (no countries, races or religions; only women vs men)\n"
            "Presenter: voice-over only (faceless channel)\n"
            "Say it once: scene 1 must not restate the hook or title (spoken or on screen)\n"
            f"Last 30 titles (do not repeat): {'; '.join(titles[-30:]) or 'none yet'}\n"
            "Follow every rule in the master prompt. Return only the JSON.")


# Retention (Andy 2026-12-12): 20-35 second Shorts at Shorts pace (~175 wpm), with the follow line and
# the 2x disclaimer added after these words
SHORT_WORDS = (50, 80)
# No caveat or disclaimer wording where the viewer decides to stay: the hook, title, thumbnail, first scene
CAVEAT = re.compile(r"\b(not (medical|financial) advice|general information|educational (only|purposes)|"
                    r"disclaimer|talk to your (own )?doctor|consult (a|your)|for (general )?awareness)\b", re.I)

DRUGS = ("metformin", "statin", "atorvastatin", "rosuvastatin", "aspirin", "ozempic", "wegovy", "mounjaro",
         "semaglutide", "tirzepatide", "levothyroxine", "ibuprofen", "paracetamol", "acetaminophen",
         "lisinopril", "amlodipine", "losartan", "warfarin", "viagra", "sildenafil")
CURE_WORDS = re.compile(r"\b(cures?|cured|detox\w*|flush(es|ing)?\b(?! out the)|melts?|burns? (belly )?fat|"
                        r"boosts? (your )?metabolism|miracle|doctors hate)\b", re.I)
EMERGENCY_WORDS = re.compile(r"chest pain|chest pressure|heart attack|cardiac arrest|stroke|collapse|faint|"
                             r"vomiting blood|black stools?|severe (belly|upper-belly) pain|180/120|"
                             r"severe breathless", re.I)
FOLLOW_WORDS = re.compile(r"\bfollow (us|me|this channel|the channel|for more)\b|\bsubscribe\b", re.I)
PROMISE_WORDS = re.compile(r"\bguarantee[sd]?\b|\bguaranteed\b|\bwill (definitely|always) (lower|fix|reverse)\b|"
                           r"\byou will (lose|drop|lower)\b", re.I)
MOOD_WORDS = re.compile(r"depress|anxiety|low mood|suicid|self-harm|hopeless|burnout", re.I)


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}


def check_script(s: HealthScript, row: Row) -> list[str]:
    """Problems that send the script back for a rewrite. Empty = passes."""
    problems = []
    bank = fact_bank()
    false = [k for k, v in s.safety_check.model_dump().items() if not v]
    if false:
        problems.append(f"safety_check is false for: {', '.join(false)}")
    spoken = s.full_narration()
    screen = " ".join([s.title, s.thumbnail_text] + [x.on_screen_text + " " + x.visual.headline + " " + x.visual.value
                                                    + " " + " ".join(x.visual.items)
                                                    + " " + " ".join(a.say for a in (x.visual.story.cast if x.visual.story else []))
                                                    for x in s.scenes])  # speech bubbles count as on-screen text
    allowed = _numbers(bank) | {str(i) for i in range(0, 11)} | {"40"}
    stray = sorted(n for n in _numbers(spoken + " " + screen) if n not in allowed)
    if stray:
        problems.append(f"numbers not in the fact bank (rule 4): {', '.join(stray)}")
    ids = set(re.findall(r"^([A-Z]{2}\d+)\s", bank, re.M))
    unknown = [f for f in s.facts_used if f not in ids]
    if unknown:
        problems.append(f"facts_used has IDs that aren't in the fact bank: {', '.join(unknown)}")
    first = s.scenes[0] if s.scenes else None
    if first and similar(sentences(first.voiceover)[0] if sentences(first.voiceover) else "", s.hook):
        problems.append("scene 1's voiceover repeats the hook; say it once and move on")
    for i, sc in enumerate(s.scenes, 1):
        if sc.on_screen_text and sc.visual.headline and similar(sc.on_screen_text, sc.visual.headline):
            problems.append(f"scene {i}: on_screen_text repeats the headline; make it add something or leave it ''")
    if len(s.title) > 60:
        problems.append(f"title is {len(s.title)} characters; max 60")
    said = REPEAT_WARNING.search(" ".join(s.narration_parts()))
    if said:
        problems.append(f"'{said.group(0)}' is in the script, but the disclaimer is added once at the end "
                        "automatically: remove it from the voiceover and call to action (rule 13)")
    low = (spoken + " " + screen).lower()
    named = [d for d in DRUGS if re.search(rf"\b{d}", low)]
    if named:
        problems.append(f"names a medicine (rule 1): {', '.join(named)}")
    for m in CURE_WORDS.finditer(spoken + " " + screen):
        problems.append(f"cure/detox/exaggeration wording (rules 2 and 5): '{m.group(0)}'")
        break
    m = NOT_NEUTRAL.search(" ".join([spoken, screen, s.description, s.sources_line, " ".join(s.hashtags)]))
    if m:
        problems.append(f"'{m.group(0)}' names a country, group, religion or country-specific number: stay "
                        "neutral and say 'your local emergency number' / 'your local crisis line' (rule 17)")
    if EMERGENCY_WORDS.search(spoken + " " + screen):
        if "local emergency number" not in spoken.lower():
            problems.append("mentions emergency signs: say \"If you think it's an emergency, call your local "
                            "emergency number\" (rule 6)")
        if not any(x.visual.kind == "alert" for x in s.scenes):
            problems.append("mentions emergency signs: add an 'alert' scene showing the emergency numbers (rule 6)")
    m = COMMAND_WORDS.search(spoken + " " + screen)
    if m:
        problems.append(f"'{m.group(0)}' orders the viewer: say \"If you think it's an emergency, call...\" "
                        "and leave the decision to them")
    if FOLLOW_WORDS.search(" ".join(x.voiceover for x in s.scenes) + " " + s.call_to_action):
        problems.append("don't ask viewers to follow or subscribe: 'Follow for more health tips after 40.' is "
                        "added automatically; end on one small action for today")
    m = PROMISE_WORDS.search(spoken + " " + screen)
    if m:
        problems.append(f"'{m.group(0)}' promises a result: say what research found and that results vary")
    if MOOD_WORDS.search(spoken) and "crisis line" not in spoken.lower():
        problems.append("mood topic: say \"Reach out to your local crisis line or emergency number\" (rule 10)")
    if row.pillar_code == "MOVE" or any(x.visual.kind == "footage" and re.search(
            r"squat|push-up|stretch|exercise|workout|yoga|balance", x.footage_query, re.I) for x in s.scenes):
        if "check with your doctor" not in low:
            problems.append("exercise video: say 'check with your doctor first' (rule 7)")
        if "chest pain" not in low:
            problems.append("exercise video: say 'stop and get help if you feel chest pain, severe breathlessness, "
                            "dizziness or faintness' (rule 7)")
    if row.format == "SHORT":
        n = len(" ".join(s.narration_parts()).split())  # the follow line and disclaimer are added after
        if not 40 <= n <= 95:
            problems.append(f"{n} spoken words; aim for {SHORT_WORDS[0]}-{SHORT_WORDS[1]} so the Short runs "
                            "20-35 seconds")
    else:
        n = len(spoken.split())
        if not 600 <= n <= 1250:
            problems.append(f"{n} spoken words; aim for 700-1,100")
    first = s.scenes[0] if s.scenes else None
    for where, text in [("hook", s.hook), ("first-frame text", f"{s.hook_text} {s.hook_label}"),
                        ("title", s.title), ("thumbnail text", s.thumbnail_text),
                        ("first scene", " ".join([first.on_screen_text, first.visual.headline, first.visual.note,
                                                  *first.visual.items]) if first else "")]:
        m = CAVEAT.search(text or "")
        if m:
            problems.append(f"'{m.group(0)}' in the {where}: open on the payoff or a catchy line; the disclaimer "
                            "is added at the end and in the description (rule 13)")
    if row.format == "LONG" and len([x for x in s.scenes if x.chapter.strip()]) < 3:
        problems.append("LONG: mark at least 3 chapters (set 'chapter' on the first scene of each)")
    return problems


def write_script(row: Row, cfg: dict, titles: list[str], log=print) -> HealthScript:
    import anthropic

    from .director import _call, _extract_json

    client = anthropic.Anthropic()
    llm = (cfg.get("health") or {}).get("llm") or cfg["llm"]
    model, effort = llm.get("model", "claude-opus-5-5"), llm.get("effort", "high")
    system = system_prompt()
    messages = [{"role": "user", "content": daily_request(row, titles)}]
    problems: list[str] = []
    for attempt in range(3):
        text = _call(client, model, effort, system, messages)
        try:
            script = HealthScript.model_validate_json(_extract_json(text))
        except ValueError as e:
            problems = [f"The reply is not valid JSON for the schema: {str(e)[:1500]}"]
        else:
            problems = check_script(script, row)
            # Repeats are tidied in code anyway (narration + captions), so they never sink a video
            if not problems or (attempt == 2 and all("repeats the" in p for p in problems)):
                return script
        log(f"   script attempt {attempt + 1} needs fixes: {'; '.join(problems)[:400]}")
        messages += [{"role": "assistant", "content": text},
                     {"role": "user", "content": "Fix these problems and return the whole JSON again:\n- "
                                                 + "\n- ".join(problems)}]
    raise RuntimeError("Script still breaks the rules after 3 tries: " + "; ".join(problems))


# ---------------- rendering ----------------

def channel_theme(cfg: dict) -> dict:
    from .looks import theme
    look = (cfg.get("channel") or {}).get("look") or {"background": "clinical ECG", "palette": "health teal"}
    return theme(look["background"], look["palette"])


def _scene_ns(sc: HScene, narration: str) -> SimpleNamespace:
    return SimpleNamespace(narration=narration, visual=sc.visual, footage_query=sc.footage_query,
                           photo_query=sc.photo_query,
                           on_screen_text=sc.on_screen_text, chapter=sc.chapter)


def _overlay_png(path: Path, W: int, H: int, th: dict, tag: str, watermark: str, editorial: bool = False) -> Path:
    """Transparent PNG for a stock clip: brand tag on top, plus the on-screen text. Editorial (the
    design system): the text is a headline band near the top, clear of the caption band and the app's
    buttons; otherwise a pill near the bottom of the visuals."""
    from PIL import Image, ImageDraw

    from .motion import fit_font, font, wrap
    s = min(W, H) / 1080
    ink = th["ink"] if th.get("surface") == "light" else th["bg_top"]
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, int(H * 0.09)], fill=ink + (110,))
    if watermark:
        d.text((W // 2, int(H * 0.045)), watermark, font=font(th, int(30 * s)), fill=(255, 255, 255, 235), anchor="mm")
    if tag and editorial:
        f = fit_font(d, th, tag, int(W * 0.8), 2, int(90 * s), min_size=int(60 * s))
        lines = wrap(d, tag, f, int(W * 0.8))
        lh = int(f.size * 1.15)
        top = int(H * 0.115)
        d.rounded_rectangle([W * 0.06, top, W * 0.94, top + len(lines) * lh + 50 * s], radius=int(28 * s),
                            fill=ink + (205,))
        for i, line in enumerate(lines):
            d.text((W / 2, top + 25 * s + i * lh + lh / 2), line, font=f, fill=(255, 255, 255, 255), anchor="mm")
    elif tag:
        f = font(th, int(48 * s))
        tw = d.textlength(tag, font=f)
        cy = int(H * (0.64 if H > W else 0.72))
        pad = 30 * s
        d.rounded_rectangle([W / 2 - tw / 2 - pad, cy - f.size * 0.85, W / 2 + tw / 2 + pad, cy + f.size * 0.85],
                            radius=int(f.size * 0.85), fill=th["accent"] + (240,))
        d.text((W / 2, cy), tag, font=f, fill=(255, 255, 255, 255), anchor="mm")
    img.save(path)
    return path


def _disclaimer_png(path: Path, W: int, H: int, th: dict) -> Path:
    from PIL import Image, ImageDraw

    from .motion import font, wrap
    s = min(W, H) / 1080
    ink = th["ink"] if th.get("surface") == "light" else th["bg_top"]
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = font(th, int(38 * s))
    lines = wrap(d, DISCLAIMER_SCREEN, f, int(W * 0.8))
    lh = int(f.size * 1.25)
    top = int(H * 0.022)  # over the brand line, above the headline
    box_h = len(lines) * lh + int(36 * s)
    d.rounded_rectangle([W * 0.06, top, W * 0.94, top + box_h], radius=int(24 * s), fill=ink + (225,))
    for i, line in enumerate(lines):
        d.text((W / 2, top + int(18 * s) + i * lh + lh / 2), line, font=f, fill=(255, 255, 255, 255), anchor="mm")
    img.save(path)
    return path


def end_card(th: dict, W: int, H: int, t: float, sub: str, watermark: str, bg=None):
    """Shorts end card ("Follow for more"), up while the follow line and the disclaimer are spoken.
    Everything sits above the caption band and the app's title/buttons (bottom ~30%)."""
    from PIL import ImageDraw

    from . import brand
    from .looks import draw_background
    from .motion import ease, fit_font, font, wrap
    s = min(W, H) / 1080
    img = (bg or draw_background(th["background"], W, H, th)).copy()
    d = ImageDraw.Draw(img)
    k = ease(t / 0.35)
    y = H * 0.12
    m = brand.mark(int(200 * s))
    if m:
        brand.paste(img, m, W / 2 - m.width / 2, y, k)
        y += m.height + 50 * s
    fh = font(th, int(100 * s))
    for line, col in (("Follow", th["accent"]), ("for more", th["ink"])):
        d.text((W / 2, y), line, font=fh, fill=col, anchor="mt")
        y += fh.size * 1.15
    y += 30 * s
    fs = fit_font(d, th, sub, int(W * 0.84), 2, int(65 * s), bold=False, min_size=36)
    for line in wrap(d, sub, fs, int(W * 0.84)):
        d.text((W / 2, y), line, font=fs, fill=th["muted"], anchor="mt")
        y += fs.size * 1.2
    fd = font(th, int(40 * s), bold=False)  # footnote level: the disclaimer being spoken
    yy = max(y + 40 * s, H * 0.5)
    for line in wrap(d, DISCLAIMER_SCREEN, fd, int(W * 0.8)):
        d.text((W / 2, yy), line, font=fd, fill=th["muted"], anchor="mt")
        yy += fd.size * 1.25
    if watermark:
        brand.tag(img, d, watermark, font(th, int(30 * s)), th["accent"], W / 2, int(H * 0.045))
    return img


def _render_card(draw, seconds: float, out: Path, W: int, H: int) -> None:
    from .longform import _camera
    from .motion import FPS
    proc = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                             "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
                             "-crf", "18", "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    n = max(1, round(seconds * FPS))
    try:
        for f in range(n):
            proc.stdin.write(_camera(draw(f / FPS), "beats", f / n, seconds).tobytes())
    finally:
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg failed while rendering the end card")


from .audio import make_clicks, make_music  # noqa: E402  (shared with the options videos)


def _ff(args: list[str], cwd: Path | None = None) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True, cwd=cwd)


def short_parts(script: HealthScript, bridge: str) -> tuple[list[str], list[HScene]]:
    """A Short as spoken, part by part: the hook on its own card (on screen in full from the first
    frame), each scene, then the call to action and the follow line over the end card. Returns (parts, scenes): scenes has
    one entry per part except the follow line. When scene 1 is already a title showing the
    hook, it is the hook card and the hook joins it."""
    from .dedupe import drop_lead_repeat

    hook = script.hook.strip()
    said = [s.voiceover.strip() for s in script.scenes]
    said[0] = drop_lead_repeat(said[0], hook, 0.8)
    # The call to action joins the follow line on the end card, so the last scene's reveals keep pace
    # with its own words
    bridge = f"{script.call_to_action.strip()} {bridge}".strip()
    first = script.scenes[0].visual
    if first.kind == "title" and similar(first.headline, hook):
        return [f"{hook} {said[0]}".strip()] + said[1:] + [bridge], list(script.scenes)
    card = HScene(voiceover=hook, visual=HVisual(kind="title", headline=hook),
                  photo_query=script.scenes[0].photo_query)  # the hook shows the first scene's photos
    return [hook] + said + [bridge], [card] + list(script.scenes)


def render(script: HealthScript, cfg: dict, out_dir: Path, offline: bool = False, log=print) -> dict:
    """Builds out_dir/video.mp4 (+ captions.srt). Returns {duration, chapters, credits}.

    Both formats use the design system (type scale, one idea revealed at a time with the active item
    highlighted, soft click cues). Shorts also get the Shorts pace (voice re-timed, dead air cut), the
    hook on screen from frame one, captions above the app's buttons, and a spoken follow line over an
    end card instead of the last scene running on."""
    import os

    from . import captions, footage, motion, video, voice
    from .config import FORMATS
    from .longform import short_settings
    from .motion import HOOK_INDEX

    short = script.format == "SHORT"
    fmt = FORMATS["short" if short else "long"]
    W, H = fmt["width"], fmt["height"]
    ccfg = {**cfg, "_format": fmt}
    th = channel_theme(cfg)
    work = out_dir / "work"
    work.mkdir(parents=True, exist_ok=True)
    watermark = cfg["channel"].get("watermark", "")
    sc_cfg = short_settings(cfg)
    vcfg = {**cfg, "voice": {**cfg["voice"], **sc_cfg["voice"]}} if short else cfg

    if short:
        parts, scenes = short_parts(script, sc_cfg["bridge_line"])
    else:
        parts, scenes = script.narration_parts(), list(script.scenes)
    narration = " ".join(parts)
    log("   voice...")
    (work / "main").mkdir(exist_ok=True)
    (work / "disc").mkdir(exist_ok=True)
    say = voice.offline_voice if offline else (lambda text, d: voice.synthesize(text, d, vcfg))
    main_audio, words = say(narration, work / "main")
    main_dur = video.probe_duration(main_audio)
    disc_raw, dwords = say(DISCLAIMER_SPOKEN, work / "disc")
    # The disclaimer, sped up, at the very end; captions follow it
    audio = work / "voice_all.wav"
    fmt_a = "aformat=sample_rates=24000:channel_layouts=mono"
    _ff(["-i", str(main_audio), "-i", str(disc_raw), "-filter_complex",
         f"[0:a]{fmt_a}[a0];[1:a]atempo={DISCLAIMER_TEMPO},{fmt_a}[a1];[a0][a1]concat=n=2:v=0:a=1[a]",
         "-map", "[a]", str(audio)])
    words = list(words) + [voice.Word(w.text, main_dur + w.start / DISCLAIMER_TEMPO,
                                      main_dur + w.end / DISCLAIMER_TEMPO) for w in dwords]
    duration = video.probe_duration(audio)
    chunks = captions.chunk_words(words, cfg["captions"].get("words_per_caption", 3))
    captions.write_srt(chunks, out_dir / "captions.srt")
    spans = video.scene_spans([len(p.split()) for p in parts], words[: len(words) - len(dwords)], main_dur)
    spans[-1] += max(duration - main_dur, 0)  # the last part stays up through the disclaimer
    starts = [sum(spans[:i]) for i in range(len(spans))]
    cap = cfg
    if short:
        # The hook card and the end card show their words in big type: caption only the scenes
        chunks = [c for c in chunks if starts[1] - 0.05 <= c[0] < starts[-1] - 0.05]
        cap = {**cfg, "captions": {**cfg["captions"], **sc_cfg["captions"]}}
    else:
        first = script.scenes[0].visual
        if first.kind in ("title", "footage") and similar(first.headline, script.hook):
            # The opening card already shows the hook in big type: don't caption it a second time
            n = len(script.hook.split())
            hook_end = words[n - 1].end if len(words) >= n else 0
            chunks = [c for c in chunks if c[0] >= hook_end - 0.05]
    ass = work / "captions.ass"
    # Light clinical background: dark words with a white outline (the "sketch" caption colours)
    captions.write_ass(chunks, ass, cap, W, H, "sketch" if th.get("surface") == "light" else "motion")

    from . import hook as hookmod
    from .cartoon import Cast, settings as anim_settings
    anim = anim_settings(cfg, "short" if short else "long")
    first_frame = hookmod.settings(cfg) if short else None
    log(f"   {len(scenes)} scenes..." + (" (2D animated style)" if anim else ""))
    use_stock = not offline and bool(os.environ.get("PEXELS_API_KEY"))
    segments, credits, used, cues = [], [], set(), []
    # Topic photos (aisocial/photos.py) behind every drawn scene, 2-3 per scene, switching as it's said
    from . import photos as ph
    pset = ph.settings(cfg, "short" if short else "long")
    photo_map: dict = {}
    if pset and not offline:
        finder = ph.Finder(pset, "portrait" if H > W else "landscape", log=log)
        wanted = [(i, sc, secs) for i, (sc, secs) in enumerate(zip(scenes, spans))
                  if (pset.get("story_scenes") or sc.visual.kind != "story")
                  and not (sc.visual.kind == "footage" and use_stock and sc.footage_query)]
        photo_map = ph.fetch_scene_photos(finder, wanted, pset, pset.get("fallback_query", ""))
        ph.write_credits(out_dir, finder.credits)
    for i, (sc, secs) in enumerate(zip(scenes, spans)):
        seg = work / f"seg_{i:02}.mp4"
        ns = _scene_ns(sc, parts[i])
        idx = HOOK_INDEX if short and i == 0 else i
        if W > H:  # 16:9: the text pill would sit on the captions; the headline carries it
            ns.on_screen_text = ""
        if sc.visual.kind == "footage" and use_stock and sc.footage_query:
            try:
                clip, credit = footage.fetch_clip(sc.footage_query, Path("cache/pexels"), ccfg, used)
                used.add(credit["id"])
                credits.append(credit)
                raw = work / f"raw_{i:02}.mp4"
                video.render_segment(clip, secs, raw, W, H)
                png = _overlay_png(work / f"ov_{i:02}.png", W, H, th, sc.on_screen_text or sc.visual.headline,
                                   watermark, editorial=True)
                _ff(["-i", str(raw), "-i", str(png), "-filter_complex", "[0:v][1:v]overlay=0:0,format=yuv420p",
                     "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-r", "30", str(seg)])
                segments.append(seg)
                cues.append(starts[i])
                continue
            except Exception as e:  # noqa: BLE001  no clip found: draw the scene instead
                log(f"   scene {i + 1}: stock clip failed ({e}); drawing it instead")
        if sc.visual.kind == "footage":  # drawn fallback: the on-screen text as a title card
            ns.visual = HVisual(kind="title", headline=sc.on_screen_text or sc.visual.headline or script.title)
        pset_i = pset
        if short and i == 0 and first_frame:  # frame one: the big number or a striking photo (hook.py)
            ns.visual = hookmod.visual(HVisual(kind="title"), hookmod.health_card(script, int(first_frame["max_words"])))
            ns.on_screen_text = ""
            pset_i = hookmod.photo_settings(pset, cfg)
        got = motion.render_scenes([ns], [secs], seg, "motion", W, H, watermark=watermark, look=th,
                                   editorial=True, index=idx, animation=anim, channel="health",
                                   progress=(i, len(scenes) - 1) if short and i > 0 else None,
                                   photos=photo_map.get(i), photo_settings=pset_i)
        cues += [starts[i] + c for cs in got.values() for c in cs]
        segments.append(seg)
    if short:  # follow line + disclaimer over the end card
        seg = work / "seg_end.mp4"
        sub = sc_cfg.get("end_card_line") or "Health tips after 40"
        from .looks import draw_background
        bg = draw_background(th["background"], W, H, th)
        end_cast = Cast(W, H, th, channel="health") if anim else None

        def end_frame(t):
            img = end_card(th, W, H, t, sub, watermark, bg)
            if end_cast and anim.get('guide', True):
                end_cast.end_wave(img, t)
            elif anim:
                from .story import end_wave
                end_wave(img, th, t)
            return img
        _render_card(end_frame, spans[-1], seg, W, H)
        segments.append(seg)
        cues.append(starts[-1])

    joined = work / "joined.mp4"
    (work / "concat.txt").write_text("".join(f"file '{p.name}'\n" for p in segments))
    _ff(["-f", "concat", "-safe", "0", "-i", "concat.txt", "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "18", "-r", "30", "-pix_fmt", "yuv420p", str(joined.resolve())], cwd=work)

    log("   disclaimer, captions, music, clicks...")
    banner = _disclaimer_png(work / "disclaimer.png", W, H, th)
    # Retention (Andy 2026-12-12): never on the first frame. Shorts show it on the end card while it is
    # spoken (no banner); long videos show the banner for 4 seconds right after the hook is said.
    nh = len(script.hook.split())
    hook_end = words[nh - 1].end if 0 < nh <= len(words) else 3.0
    show = "0" if short else f"between(t,{hook_end + 0.3:.2f},{hook_end + 4.3:.2f})"
    mood = next((sc.music_mood for sc in script.scenes if sc.music_mood), "calm")
    music = make_music(duration + 0.5, work / "music.wav", mood)
    snd = {"clicks": True, **(cfg.get("sound") or {})}
    clicks = make_clicks([c for c in cues if c > 0.15], duration + 0.5, work / "clicks.wav") \
        if snd["clicks"] and cues else None
    fonts = os.path.relpath(video.FONTS, work).replace("\\", "/")
    vol = float((cfg.get("health") or {}).get("music_volume", 0.35))
    inputs = ["-i", str(joined.resolve()), "-i", str(audio.resolve()), "-i", str(music.resolve()),
              "-i", str(banner.resolve())]
    mix = f"[2:a]volume={vol}[m];[1:a][m]amix=inputs=2:duration=first:normalize=0[a]"
    if clicks:
        inputs += ["-i", str(clicks.resolve())]
        mix = f"[2:a]volume={vol}[m];[1:a][m][4:a]amix=inputs=3:duration=first:normalize=0[a]"
    _ff([*inputs, "-filter_complex",
         f"[0:v][3:v]overlay=0:0:enable='{show}'[v1];[v1]ass={ass.name}:fontsdir={fonts}[v];{mix}",
         "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "medium", "-crf", "20",
         "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
         str((out_dir / "video.mp4").resolve())], cwd=work)

    chapters, t0 = [], 0.0
    for sc, secs in zip(scenes, spans):
        if sc.chapter.strip():
            chapters.append((t0, sc.chapter.strip()))
        t0 += secs
    if chapters:
        chapters[0] = (0.0, chapters[0][1])
    return {"duration": video.probe_duration(out_dir / "video.mp4"), "chapters": chapters, "credits": credits}


def fmt_ts(sec: float) -> str:
    sec = int(sec)
    return f"{sec // 3600}:{sec % 3600 // 60:02}:{sec % 60:02}" if sec >= 3600 else f"{sec // 60}:{sec % 60:02}"


def description(script: HealthScript, chapters: list, credits: list, tags: list[str],
                photo_credits: list | None = None) -> str:
    from .pipeline import drop_repeated_sentences

    body = drop_repeated_sentences(script.description.strip(), DISCLAIMER_DESC + " " + DISCLAIMER_SPOKEN)
    parts = [DISCLAIMER_DESC, body]
    if script.sources_line.strip():
        parts.append(script.sources_line.strip())
    if len(chapters) >= 3:
        parts.append("\n".join(f"{fmt_ts(t)} {name}" for t, name in chapters))
    if credits:
        parts.append("Footage: Pexels (" + ", ".join(sorted({c["author"] for c in credits})) + ")")
    if photo_credits:
        from .photos import credit_line
        parts.append(credit_line(photo_credits))
    parts.append(" ".join("#" + t for t in tags))
    return "\n\n".join(p for p in parts if p)


# ---------------- one video, and the daily run ----------------

def make_health_video(cfg: dict, row: Row, titles: list[str], offline: bool = False, test: bool = False,
                      script: HealthScript | None = None, log=print) -> Path:
    from .pipeline import slugify, with_constant_tags
    from .thumbnail import render_cover, render_thumbnail

    log(f"Day {row.day} {row.format} [{row.pillar_code}] {row.topic} ({row.angle})")
    if script is None:
        script = sample_script(row) if offline else write_script(row, cfg, titles, log=log)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    item_id = f"{stamp}-d{row.day}-{slugify(script.title)}"
    out_dir = Path(cfg.get("output_dir", "output")) / item_id
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "script.json").write_text(script.model_dump_json(indent=2), encoding="utf-8")
    r = render(script, cfg, out_dir, offline=offline, log=log)

    look = {"theme": channel_theme(cfg)["background"], "palette": channel_theme(cfg)["palette"]}
    brand = cfg["channel"]["name"]
    is_long = script.format == "LONG"
    if is_long:
        render_thumbnail(script.thumbnail_text, look, out_dir / "thumbnail.jpg", brand=brand)
    else:
        render_cover(script.thumbnail_text or script.hook, look, out_dir / "cover.jpg", brand=brand)
    tags = with_constant_tags(script.hashtags, cfg.get("constant_tags") or [], limit=12 if is_long else 10)
    from .photos import credits_for
    desc = description(script, r["chapters"], r["credits"], tags, credits_for(out_dir))
    title = script.title if is_long else (script.title + " #shorts")[:100]
    meta = {
        "status": "pending_review", "created": dt.datetime.now().isoformat(timespec="seconds"),
        "channel": brand, "format": "long" if is_long else "short", "topic": "health",
        "pillar": row.pillar_code, "playlist": row.pillar, "calendar_day": row.day, "angle": row.angle,
        "title": title, "description": desc, "hashtags": tags,
        "instagram_caption": f"{script.title}\n\n{DISCLAIMER_DESC}\n\n{script.description.strip()}\n\n"
                             + " ".join("#" + t for t in tags[:10]),
        "chapters": [[fmt_ts(t), n] for t, n in r["chapters"]], "facts_used": script.facts_used,
        "safety_notes": script.safety_notes, "duration_seconds": round(r["duration"], 2),
        "style": f"{channel_theme(cfg)['background']} / {channel_theme(cfg)['palette']}", "voice": cfg["voice"].get("provider"),
        "contains_synthetic_media": True, "footage_credits": r["credits"],
        "script_source": "offline" if offline else "claude-api", "offline_test": offline,
        "test": test, "instagram": (not is_long) and not test, "item_id": item_id,
    }
    (out_dir / "metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    shutil.rmtree(out_dir / "work", ignore_errors=True)
    queue_dir = cfg.get("review_queue_dir")
    if queue_dir and not offline:
        enqueue(out_dir, Path(queue_dir), script, meta)
    log(f"Done: {out_dir / 'video.mp4'} ({meta['duration_seconds']:.0f}s)")
    return out_dir


def enqueue(out_dir: Path, queue_dir: Path, script: HealthScript, meta: dict) -> Path:
    dest = queue_dir / out_dir.name
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy2(out_dir / "video.mp4", dest / "video.mp4")
    item = {"title": meta["title"], "description": meta["description"], "script": script.full_narration(),
            "tags": meta["hashtags"], "topic": "health", "playlist": meta["playlist"], "format": meta["format"],
            "contains_synthetic_media": True, "sources": [script.sources_line] if script.sources_line else [],
            "status": "pending", "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
    if (out_dir / "thumbnail.jpg").exists():
        shutil.copy2(out_dir / "thumbnail.jpg", dest / "thumbnail.jpg")
        item["thumbnail"] = "thumbnail.jpg"
    (dest / "item.json").write_text(json.dumps(item, indent=2), encoding="utf-8")
    return dest


def run(cfg: dict, test: bool = False, formats: list[str] | None = None, offline: bool = False,
        day: int | None = None, today: dt.date | None = None, log=print) -> int:
    """Scheduled: today's plan from the calendar (nothing before health.start_date).
    test: one video per format from the next rows (or --day), without moving the calendar on."""
    rows = load_calendar()
    progress = load_progress()
    tz = ZoneInfo(cfg["channel"].get("timezone", "America/Chicago"))
    today = today or dt.datetime.now(tz).date()
    if test or formats or day:
        plan = {f: 1 for f in (formats or ["SHORT"])}
    else:
        plan = todays_plan(cfg, today)
        if not plan:
            log(f"Health Compounded hasn't started yet (health.start_date is "
                f"'{(cfg.get('health') or {}).get('start_date') or 'not set'}'). Nothing made.")
            return 0
    failures = made = 0
    for fmt, n in plan.items():
        todo = [r for r in rows if r.day == day and r.format == fmt][:1] if day else next_rows(rows, progress, fmt, n)
        for row in todo:
            try:
                out = make_health_video(cfg, row, progress.get("titles", []), offline=offline, test=test, log=log)
                made += 1
            except Exception as e:  # noqa: BLE001  one bad video shouldn't stop the others
                import traceback
                failures += 1
                log(f"FAILED day {row.day} {fmt}: {e}")
                traceback.print_exc()
                continue
            if not test and not offline and not day:
                title = json.loads((out / "metadata.json").read_text())["title"]
                advance(progress, fmt)
                progress.setdefault("titles", []).append(title)
                progress.setdefault("made", []).append({"date": today.isoformat(), "day": row.day,
                                                        "format": fmt, "id": out.name, "title": title})
                save_progress(progress)
    log(f"health run done: {made} made, {failures} failed")
    return 1 if failures and not made else 0


def sample_script(row: Row) -> HealthScript:
    """Canned script for --offline runs (no API): shows every card kind."""
    v = HVisual
    long = row.format == "LONG"
    scenes = [
        HScene(voiceover="Nearly half of adults have high blood pressure, and most feel completely fine.",
               on_screen_text="Often no symptoms", visual=v(kind="stat", headline="Adults with high BP",
                                                             value="45.4%", band="red", items=["CDC"]),
               music_mood="calm", chapter="Why it matters" if long else "",
               photo_query="older man checking blood pressure"),
        HScene(voiceover="Normal is under 120 over 80. 130 over 80 or more counts as high.",
               visual=v(kind="range", headline="Know your number",
                        items=["Normal: under 120/80", "Elevated: 120-129 top", "High: 130/80 or more"]),
               chapter="The numbers" if long else "", photo_query="blood pressure monitor arm"),
        HScene(voiceover="Measure at home: sit quietly for 5 minutes, feet flat, arm at heart level.",
               on_screen_text="Sit quietly 5 minutes", footage_query="older woman blood pressure monitor home",
               visual=v(kind="footage", headline="Measure at home")),
        HScene(voiceover="Myth: you'd feel it if your pressure was high. Fact: measuring is the only way to know.",
               visual=v(kind="myth_fact", headline="Myth vs fact",
                        items=["You'd feel high blood pressure", "Measuring is the only way to know"])),
        HScene(voiceover="180 over 120 with chest pain or trouble speaking can be an emergency. If you think it "
                         "is, call your local emergency number.",
               visual=v(kind="alert", headline="If you think it's an emergency",
                        items=["Call your local", "emergency number"]),
               chapter="When to get help" if long else "", photo_query="ambulance emergency night"),
        HScene(voiceover="Try one home reading this week, and write it down.",
               visual=v(kind="list", headline="Do this today",
                        items=["Measure once at home", "Write it down", "Share it with your doctor"]),
               photo_query="woman writing notebook kitchen table"),
    ]
    if not long:  # a 20-35 second Short: skip the footage and myth scenes
        scenes = [sc for i, sc in enumerate(scenes) if i not in (2, 3)]
    return HealthScript(
        day=row.day, pillar_code=row.pillar_code, format=row.format, topic=row.topic, angle=row.angle,
        title="High blood pressure: why you can feel fine", thumbnail_text="Feel fine? Check it",
        hook="Feeling fine tells you nothing about this number.", scenes=scenes,

        call_to_action="Share this with someone over 40.", emergency_or_crisis_line=EMERGENCY_LINE,
        description="High blood pressure is common and usually silent. Here is what the numbers mean and how to "
                    "check yours at home.",
        hashtags=["bloodpressure", "hearthealth", "hypertension", "healthyaging"],
        facts_used=["BP1", "BP2", "BP3", "BP4", "BP5", "EM1"], sources_line="Sources: CDC, AHA",
        safety_check=SafetyCheck(**{k: True for k in SafetyCheck.model_fields}))
