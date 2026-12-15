"""The video package the director (Claude) returns: the brief's 14 output sections.

Sections the code owns are not asked of the model:
- 6 timestamps, 8 clip timestamps and 10 chapters are computed after the voiceover exists.
- 11 disclaimer cards and 12 upload settings are added by the code, the same every time.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from .storyspec import StorySpec

PILLARS = (
    "earnings_week_ahead", "basics", "taxes_accounts", "psychology", "market_conditions",
    "backtest", "csp", "covered_calls", "wheel", "leaps", "earnings_recap",
)
Pillar = Literal[
    "earnings_week_ahead", "basics", "taxes_accounts", "psychology", "market_conditions",
    "backtest", "csp", "covered_calls", "wheel", "leaps", "earnings_recap",
]

FORMATS = (
    "strategy_breakdown", "decision_tree", "side_by_side", "scenario_simulator", "backtest_reveal",
    "market_regime_map", "mistake_autopsy", "myth_vs_reality", "strike_picker_challenge",
    "greeks_visualized", "payoff_animation", "case_study", "rapid_fire_qa", "concept_deep_dive",
    "earnings_week_ahead", "earnings_recap",
)
Format = Literal[
    "strategy_breakdown", "decision_tree", "side_by_side", "scenario_simulator", "backtest_reveal",
    "market_regime_map", "mistake_autopsy", "myth_vs_reality", "strike_picker_challenge",
    "greeks_visualized", "payoff_animation", "case_study", "rapid_fire_qa", "concept_deep_dive",
    "earnings_week_ahead", "earnings_recap",
]

HOOKS = ("bold_number", "question", "mistake_warning", "contrarian_claim", "watch_this_trade",
         "before_after", "quick_quiz")
Hook = Literal["bold_number", "question", "mistake_warning", "contrarian_claim", "watch_this_trade",
               "before_after", "quick_quiz"]

PLAYLISTS = ("Basics", "Market Conditions", "Backtests", "CSP", "Covered Calls", "Wheel", "LEAPs",
             "Earnings Week Ahead", "Earnings Recap")
Playlist = Literal["Basics", "Market Conditions", "Backtests", "CSP", "Covered Calls", "Wheel", "LEAPs",
                   "Earnings Week Ahead", "Earnings Recap"]

VisualKind = Literal["title", "stat", "line_chart", "bars", "list", "compare", "table", "payoff",
                     "tree", "story"]


# ---------- 1-2: internal checks ----------

class Fingerprint(BaseModel):
    """1. Variety fingerprint (internal only). Theme, palette, music etc. are given in the
    inputs; copy them here. Format and hook type are the director's choice from the allowed lists."""
    format: Format
    pillar: Pillar
    ticker: str = Field(description="Headline ticker, or 'none' for a video without one.")
    theme: str
    palette: str
    music: str
    hook_type: Hook
    clash_check: str = Field(description="One line: why none of these clash with the log.")


class OriginalityCheck(BaseModel):
    """2. Confidentiality and originality check (internal only)."""
    reveals_selection: bool = Field(description="True if ANY viewer-facing line hints how tickers, "
                                                "strikes or expiries were chosen. Must be false.")
    confidentiality_note: str
    original_element: str = Field(description="What is new in this video: fresh backtest, new worked "
                                              "example, decision tree, case study or new angle.")


# ---------- 3-4: packaging ----------

class Titles(BaseModel):
    title: str = Field(description="Max 60 characters; main search phrase within the first 40.")
    search_phrase: str = Field(description="The search phrase used, e.g. 'cash secured puts'.")
    alternates: list[str] = Field(description="Exactly 3 alternate titles, same rules.")


class Thumbnail(BaseModel):
    text: str = Field(description="4 words max.")
    visual_idea: str
    palette: str


# ---------- 5: numbers ----------

class NumberUsed(BaseModel):
    label: str = Field(description="What the number is, e.g. 'QQQ last price'.")
    value: str
    kind: Literal["live", "historical", "example"]
    stamp: str = Field(description="live: data timestamp. historical: period and source. "
                                   "example: 'Example numbers'.")


class EarningsCheck(BaseModel):
    """Internal only."""
    ticker: str
    next_earnings: str = Field(description="Date as given in the inputs, or 'unknown'.")
    passes_filter: bool


# ---------- 6: script ----------

class PayoffLeg(BaseModel):
    kind: Literal["put", "call", "stock"]
    side: Literal["long", "short"]
    strike: float = Field(description="Strike; for stock, the purchase price.")
    premium: float = Field(description="Per-share premium; 0 for stock.")
    qty: int = Field(description="Contracts (or 1 for 100 shares).")


class Visual(BaseModel):
    kind: VisualKind = Field(description=(
        "title: big headline text. stat: one big number (value) with a label (items[0]). "
        "line_chart: series in numbers (and optional second series in numbers2); items = legend "
        "labels. Use for equity curves, drawdowns, theta decay, price paths. "
        "bars: items = labels, numbers = values. list: 2-4 points in items. "
        "compare: items[0] vs items[1], notes in items[2], items[3]. "
        "table: rows (first row = header), max 6 rows x 4 columns, for calendars, scoreboards, "
        "key numbers cards, DTE tables. payoff: P&L at expiry drawn from legs and spot. "
        "tree: decision tree, items[0] = the question, then 2-4 branches as 'choice: result'. "
        "story: a full-screen cartoon scene that acts the line out with stick-figure people in a "
        "place (fill story; headline is not shown)."))
    headline: str = Field(description="On-screen heading, max 7 words.")
    value: str = Field(description="stat only, e.g. '1.8%'. Else empty.")
    items: list[str]
    numbers: list[float]
    numbers2: list[float]
    rows: list[list[str]]
    legs: list[PayoffLeg]
    spot: float = Field(description="payoff only: current underlying price. Else 0.")
    note: str = Field(description="Footnote shown small: data timestamp, 'Period: 2018-2025, "
                                  "source: ...', 'Example numbers' or 'Simplified illustration'.")
    story: StorySpec | None = Field(None, description="story only: setting, 1-2 people and 0-2 props. Else null.")


class Scene(BaseModel):
    chapter: str = Field(description="Chapter title if a new chapter starts at this scene, else ''. "
                                     "The first scene must start a chapter.")
    voiceover: str = Field(description="Exactly what the narrator says. Read verbatim by TTS: "
                                       "no stage directions, no emojis, write numbers as spoken.")
    on_screen_text: str = Field(description="Short text overlay, max 8 words, or ''. Not shown on the options channel: leave ''.")
    background: str = Field(description="Background and visual description for this scene.")
    photo_query: str = Field("", description=(
        "2-5 word free stock photo search (Pexels) for real photos shown behind this scene while it "
        "is said, e.g. 'retiree reading financial news', 'trader desk monitors night', 'calendar "
        "deadline'. Concrete people, places and objects; no tickers, brand names, logos or words."))
    visual: Visual
    ticket: list[str] = Field(default_factory=list, description=(
        "The worked example's numbers in play once this scene is said, as 'Label: value', max 4, short "
        "labels: ['Stock: $100', 'Strike: $95', 'Premium: $0.57', 'DTE: 7']. Pinned top-right so viewers "
        "don't have to remember them. Repeat numbers that still apply; change one when the voiceover "
        "does. [] when the scene has no worked example."))
    camera: Literal["zoom", "pan", "parallax", "static"]
    transition: Literal["cut", "swipe", "glitch", "page_turn", "morph"]
    planned_seconds: float


# ---------- 7: key numbers ----------

class KeyNumbers(BaseModel):
    """Inputs only: the code recalculates breakeven, yield, annualized return, capital and max loss."""
    strategy: Literal["csp", "covered_call", "leap", "pmcc", "backtest", "none"]
    ticker: str
    underlying_price: float
    strike: float
    expiry: str = Field(description="YYYY-MM-DD or ''.")
    dte: int
    delta: float
    premium: float = Field(description="Per share. For pmcc: the short call's premium.")
    long_strike: float = Field(description="pmcc only: the LEAP's strike. Else 0.")
    long_premium: float = Field(description="pmcc only: the LEAP's premium. Else 0.")
    win_rate_pct: float = Field(description="backtest only. Else 0.")
    total_return_pct: float
    buy_hold_return_pct: float
    max_drawdown_pct: float
    numbers_kind: Literal["live", "historical", "example"]


# ---------- 8-14 ----------

class Clip(BaseModel):
    first_scene: int = Field(description="0-based index of the first scene in the clip.")
    last_scene: int
    hook_line: str = Field(description="Spoken in the first 2 seconds of the Short and used as its title: "
                                         "a catchy, true payoff line about this clip. Never a caveat.")
    hook_number: str = Field("", description=(
        "Frame one of the Short (sound off): the one big number to show, as shown, e.g. '$3.20', '40%', "
        "'21 days'. It must be a number this clip's visuals or ticket show. '' if no number fits: "
        "frame one then shows the topic photo with hook_text."))
    hook_label: str = Field("", description="1-3 words under hook_number, e.g. 'premium collected'. Or ''.")
    hook_text: str = Field("", description=(
        "2-6 punchy words on frame one with the number or photo, e.g. 'Paid to wait'. The voice still says "
        "hook_line. Not a caveat; true to the clip."))


class CallToAction(BaseModel):
    line: str
    comment_question: str


class Publishing(BaseModel):
    description: str = Field(description="YouTube description body. No chapters, hashtags or "
                                         "disclaimer: the code adds those.")
    hashtags: list[str] = Field(description="8-12, without #.")
    pinned_comment: str
    playlist: Playlist
    instagram_caption: str = Field(description="Hook line, 3-5 short lines, hashtags at the end.")


class Accuracy(BaseModel):
    """13. Internal only."""
    recalculated: list[str] = Field(description="Each number you recomputed, with the math.")
    unverified: list[str]


class LogEntry(BaseModel):
    """14. Internal only."""
    summary: str
    analytics_change: str = Field(description="What you changed because of analytics, or 'none'.")


class VideoPackage(BaseModel):
    fingerprint: Fingerprint
    originality: OriginalityCheck
    titles: Titles
    thumbnail: Thumbnail
    numbers_used: list[NumberUsed]
    earnings_checks: list[EarningsCheck]
    opening_line: str = Field(description="First spoken line, on screen from frame one: the payoff or a "
                                            "catchy line, under 2 seconds. Never a caveat.")
    scenes: list[Scene]
    key_numbers: KeyNumbers
    clips: list[Clip] = Field(description="Shorts clips, each 20-35 seconds: as many as 'clips' and 'clip_words' in the run input say (usually 3).")
    call_to_action: CallToAction
    outro_line: str = Field(description="Last spoken line after the call to action.")
    publishing: Publishing
    accuracy: Accuracy
    log_entry: LogEntry

    def narration_parts(self) -> list[str]:
        """Spoken text in order: opening line, each scene, call to action + question, outro."""
        cta = f"{self.call_to_action.line} {self.call_to_action.comment_question}".strip()
        return [self.opening_line, *[s.voiceover for s in self.scenes], cta, self.outro_line]

    def viewer_text(self) -> list[str]:
        """Everything a viewer can see or hear (for confidentiality and hype checks)."""
        out = [self.titles.title, *self.titles.alternates, self.thumbnail.text, self.opening_line,
               self.call_to_action.line, self.call_to_action.comment_question, self.outro_line,
               self.publishing.description, self.publishing.pinned_comment,
               self.publishing.instagram_caption, *[c.hook_line for c in self.clips]]
        for s in self.scenes:
            v = s.visual
            out += [s.chapter, s.voiceover, s.on_screen_text, v.headline, v.value, v.note, *v.items,
                    *[c for r in v.rows for c in r]]
        return [t for t in out if t]
