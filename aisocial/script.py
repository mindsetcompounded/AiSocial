"""Write the video script with Claude (structured output)."""
from __future__ import annotations

from typing import Any

from typing import Literal

from pydantic import BaseModel, Field

from .topics import Pick


VisualKind = Literal["title", "stat", "line_chart", "bars", "list", "compare", "footage"]


class Visual(BaseModel):
    """What is on screen during a scene (drawn as motion graphics or pencil sketch)."""
    kind: VisualKind = Field(description=(
        "title: big headline text. stat: one big number with a label. "
        "line_chart: a line over time (numbers = the series; illustrative unless sourced). "
        "bars: labelled bars (items = labels, numbers = values). "
        "list: 2-4 short points that appear one by one (items). "
        "compare: two sides, items[0] vs items[1], with optional one-line notes in items[2], items[3]. "
        "footage: a stock video clip only."))
    headline: str = Field(description="Short on-screen heading, max 6 words. Empty for footage.")
    value: str = Field(description="For stat: the number as shown, e.g. '37x' or '3-8%'. Else empty.")
    items: list[str] = Field(description="Labels or points, each max 5 words. Empty if unused.")
    numbers: list[float] = Field(description="Data for line_chart or bars. Empty if unused.")
    note: str = Field(description="Small footnote, e.g. 'Illustrative data' or a source. Can be empty.")


class Scene(BaseModel):
    narration: str = Field(description="What the voice says in this scene, 1-3 short sentences.")
    visual: Visual
    footage_query: str = Field(
        description="2-4 word Pexels stock video search, concrete and visual, e.g. 'person jogging park'."
    )


class VideoScript(BaseModel):
    title: str = Field(description="Hooky title under 70 characters, no clickbait lies.")
    hook: str = Field(description="First sentence spoken; must grab attention in under 3 seconds.")
    scenes: list[Scene]
    call_to_action: str = Field(description="One short closing line, e.g. follow for more.")
    description: str = Field(description=(
        "2-3 sentence post description. The first sentence uses the main search phrase "
        "naturally, since it shows in search results."))
    hashtags: list[str] = Field(description=(
        "5-8 hashtags without the # sign, CamelCase, no spaces: 2-3 broad ones people follow "
        "(e.g. Investing, StockMarket, HealthyAging) and the rest specific to this video. "
        "Don't add Shorts or the channel name; those are added automatically."))
    keywords: list[str] = Field(default_factory=list, description=(
        "8-12 search phrases a viewer would type into YouTube or Instagram search to find this "
        "video, lowercase, 1-4 words each, most important first, e.g. 'sector rotation explained'."))

    def full_narration(self) -> str:
        parts = [self.hook] + [s.narration for s in self.scenes] + [self.call_to_action]
        return " ".join(p.strip() for p in parts if p.strip())


SYSTEM_INTRO = """You write scripts for Mindset Compounded, a faceless educational video brand \
("Knowledge. Discipline. Growth.") with three pillars: trading & financial intelligence, health & wellness for people 40+, \
and personality development."""

SYSTEM = SYSTEM_INTRO + """ Rules:
- Trends, not news: if the idea starts from a market move or a headline, explain the underlying \
concept so the video stays useful long after today.
- Voice: calm, confident, mature narrator. Spoken American English, short sentences, plain \
explanations of any jargon. No hype, no clickbait, no "this will change your life" promises.
- Educational only. Never give personal financial, investment, medical or legal advice; no \
guaranteed returns, no specific buy/sell calls, no dosages. Never invent statistics; only use \
well-established facts, and if something is debated, say so.
- Every scene gets a visual that teaches the point at a glance (a number, a simple chart, a \
short list, a comparison). Charts with made-up numbers must say 'Illustrative data' in the note.
- Footage queries describe generic stock footage (charts, city, gym, food, nature, people from \
behind or at a distance); no faces needed.
- No emojis or stage directions in narration; it is read aloud verbatim by a TTS voice."""


def system_prompt(cfg: dict[str, Any]) -> str:
    """The parent brand's intro, or a child channel's own (channel.about), then the shared rules."""
    about = (cfg.get("channel") or {}).get("about", "").strip()
    return SYSTEM.replace(SYSTEM_INTRO, about, 1) if about else SYSTEM


def build_prompt(pick: Pick, cfg: dict[str, Any]) -> str:
    ch = cfg["channel"]
    seconds = ch.get("target_seconds", 50)
    words = int(seconds * 2.5)  # ~150 wpm
    idea = pick.idea or f"(invent a fresh idea that fits the playlist '{pick.playlist}')"
    if getattr(pick, "angle", ""):
        idea += (f"\nWhy it's timely: {pick.angle}\n(Use this only as a hook; the video must "
                 "explain the lasting concept, not report the news.)")
    return (
        f"Channel: {ch['name']}\nAudience: {ch.get('audience', '')}\nTopic: {pick.topic}\nPlaylist: {pick.playlist}\nIdea: {idea}\n\n"
        f"Write a script of about {words} spoken words (~{seconds}s) in "
        f"{cfg['footage']['clips_per_video']} scenes. The hook comes first, then the scenes, "
        "then the call to action."
    )


def write_script(pick: Pick, cfg: dict[str, Any]) -> VideoScript:
    import anthropic

    client = anthropic.Anthropic()  # ANTHROPIC_API_KEY or `ant auth login`
    llm = cfg["llm"]
    response = client.beta.messages.parse(
        model=llm.get("model", "claude-opus-5-5"),
        max_tokens=16000,
        system=system_prompt(cfg),
        messages=[{"role": "user", "content": build_prompt(pick, cfg)}],
        output_format=VideoScript,
        output_config={"effort": llm.get("effort", "medium")},
        # If the model declines (e.g. a health topic trips a safety filter),
        # let the API retry on a fallback model instead of failing.
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if response.stop_reason == "refusal":
        raise RuntimeError(f"Script request was declined: {response.stop_details}")
    if response.parsed_output is None:
        raise RuntimeError(f"No script returned (stop_reason={response.stop_reason})")
    return response.parsed_output


def load_script(path: str) -> VideoScript:
    """Use a hand-written or previously generated script.json instead of calling the API."""
    from pathlib import Path
    return VideoScript.model_validate_json(Path(path).read_text(encoding="utf-8"))


def _v(kind, headline="", value="", items=None, numbers=None, note=""):
    return Visual(kind=kind, headline=headline, value=value, items=items or [],
                  numbers=numbers or [], note=note)


def sample_script(pick: Pick) -> VideoScript:
    """Canned script for --offline runs (no API calls)."""
    return VideoScript(
        title="The 50/30/20 Rule in 30 Seconds",
        hook="Here is the simplest budget you will ever use.",
        scenes=[
            Scene(narration="Take your monthly take-home pay and split it three ways.",
                  visual=_v("title", "Split your pay 3 ways"), footage_query="calculator money desk"),
            Scene(narration="Fifty percent goes to needs, like rent, groceries and bills.",
                  visual=_v("bars", "Where it goes", items=["Needs", "Wants", "Savings"],
                            numbers=[50, 30, 20]), footage_query="grocery shopping cart"),
            Scene(narration="Thirty percent is for wants, the fun stuff.",
                  visual=_v("stat", "Wants", value="30%"), footage_query="friends cafe coffee"),
            Scene(narration="And twenty percent goes to savings or paying down debt.",
                  visual=_v("list", "The last 20%", items=["Emergency fund", "Pay down debt", "Invest"]),
                  footage_query="piggy bank coins"),
        ],
        call_to_action="Follow for more money basics in under a minute.",
        description="A quick look at the 50/30/20 budgeting rule. Educational only.",
        hashtags=["Budgeting", "PersonalFinance", "MoneyTips"],
        keywords=["50/30/20 rule", "budgeting for beginners", "how to budget"],
    )
