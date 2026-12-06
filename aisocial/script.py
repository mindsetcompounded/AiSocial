"""Write the video script with Claude (structured output)."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from .topics import Pick


class Scene(BaseModel):
    narration: str = Field(description="What the voice says in this scene, 1-3 short sentences.")
    footage_query: str = Field(
        description="2-4 word Pexels stock video search, concrete and visual, e.g. 'person jogging park'."
    )


class VideoScript(BaseModel):
    title: str = Field(description="Hooky title under 70 characters, no clickbait lies.")
    hook: str = Field(description="First sentence spoken; must grab attention in under 3 seconds.")
    scenes: list[Scene]
    call_to_action: str = Field(description="One short closing line, e.g. follow for more.")
    description: str = Field(description="2-3 sentence post description.")
    hashtags: list[str] = Field(description="5-8 hashtags without the # sign.")

    def full_narration(self) -> str:
        parts = [self.hook] + [s.narration for s in self.scenes] + [self.call_to_action]
        return " ".join(p.strip() for p in parts if p.strip())


SYSTEM = """You write scripts for a faceless educational video brand ("Knowledge. Discipline. \
Growth.") with three pillars: trading & financial intelligence, health & wellness for people 40+, \
and personality development. Rules:
- Trends, not news: if the idea starts from a market move or a headline, explain the underlying \
concept so the video stays useful long after today.
- Voice: calm, confident, mature narrator. Spoken American English, short sentences, plain \
explanations of any jargon. No hype, no clickbait, no "this will change your life" promises.
- Educational only. Never give personal financial, investment, medical or legal advice; no \
guaranteed returns, no specific buy/sell calls, no dosages. Never invent statistics; only use \
well-established facts, and if something is debated, say so.
- Footage queries describe generic stock footage (charts, city, gym, food, nature, people from \
behind or at a distance); no faces needed.
- No emojis or stage directions in narration; it is read aloud verbatim by a TTS voice."""


def build_prompt(pick: Pick, cfg: dict[str, Any]) -> str:
    ch = cfg["channel"]
    seconds = ch.get("target_seconds", 50)
    words = int(seconds * 2.5)  # ~150 wpm
    idea = pick.idea or f"(invent a fresh idea that fits the playlist '{pick.playlist}')"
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
        system=SYSTEM,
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


def sample_script(pick: Pick) -> VideoScript:
    """Canned script for --offline runs (no API calls)."""
    return VideoScript(
        title="The 50/30/20 Rule in 30 Seconds",
        hook="Here is the simplest budget you will ever use.",
        scenes=[
            Scene(narration="Take your monthly take-home pay and split it three ways.",
                  footage_query="calculator money desk"),
            Scene(narration="Fifty percent goes to needs, like rent, groceries and bills.",
                  footage_query="grocery shopping cart"),
            Scene(narration="Thirty percent is for wants, the fun stuff.",
                  footage_query="friends cafe coffee"),
            Scene(narration="And twenty percent goes to savings or paying down debt.",
                  footage_query="piggy bank coins"),
        ],
        call_to_action="Follow for more money basics in under a minute.",
        description="A quick look at the 50/30/20 budgeting rule. Educational only.",
        hashtags=["budgeting", "personalfinance", "moneytips", "shorts"],
    )
