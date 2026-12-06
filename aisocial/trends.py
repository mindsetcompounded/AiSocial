"""Trend discovery: find what people are paying attention to right now, then turn it
into evergreen, educational video ideas for the brand's pillars ("trends, not news").

Signals come from free sources that need no API key:
  - Google Trends daily trending searches (US)
  - Google News headlines for each pillar's search terms (last 7 days)
  - Reddit's top posts of the week in each pillar's communities
  - Sector ETF moves over the last week (market themes)
Any source that fails is skipped. Claude reads the signals and proposes ideas, each
tied to one of the channel's playlists.
"""
from __future__ import annotations

import urllib.parse
import xml.etree.ElementTree as ET
from typing import Any, Literal

from pydantic import BaseModel, Field

UA = "Mozilla/5.0 (compatible; MindsetCompounded-trends/1.0)"
TIMEOUT = 15

DEFAULTS: dict[str, Any] = {
    "google_trends": True,
    "news_queries": {
        "trading": ["stock market", "options trading", "ETF investing", "Federal Reserve rates",
                    "sector rotation stocks"],
        "health": ["heart health study", "blood sugar", "strength training over 40",
                   "sleep research", "longevity research"],
        "personality": ["productivity habits", "self discipline", "leadership skills",
                        "emotional intelligence"],
    },
    "reddit": {
        "trading": ["stocks", "investing", "options"],
        "health": ["fitness30plus", "nutrition", "longevity"],
        "personality": ["getdisciplined", "productivity", "selfimprovement"],
    },
    "market_tickers": {
        "SPY": "S&P 500", "QQQ": "Nasdaq 100", "SMH": "Semiconductors", "XLK": "Technology",
        "XLF": "Financials", "XLE": "Energy", "XLV": "Health care", "XLY": "Consumer discretionary",
        "XLP": "Consumer staples", "XLI": "Industrials", "XLU": "Utilities", "XLRE": "Real estate",
        "TLT": "Long-term Treasury bonds", "GLD": "Gold",
    },
}


def settings(cfg: dict[str, Any]) -> dict[str, Any]:
    out = dict(DEFAULTS)
    out.update((cfg.get("topic_sources", {}) or {}).get("trend_sources", {}) or {})
    return out


def _get(url: str):
    import requests
    r = requests.get(url, headers={"User-Agent": UA}, timeout=TIMEOUT)
    r.raise_for_status()
    return r


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def google_trends() -> list[str]:
    root = ET.fromstring(_get("https://trends.google.com/trending/rss?geo=US").content)
    out = []
    for item in root.iter("item"):
        fields: dict[str, list[str]] = {}
        for child in item.iter():
            fields.setdefault(_local(child.tag), []).append((child.text or "").strip())
        title = (fields.get("title") or [""])[0]
        traffic = (fields.get("approx_traffic") or [""])[0]
        news = (fields.get("news_item_title") or [""])[0]
        if title:
            out.append(f"{title} ({traffic} searches)" + (f" - {news}" if news else ""))
    return out[:25]


def google_news(query: str, limit: int = 6) -> list[str]:
    q = urllib.parse.quote_plus(f"{query} when:7d")
    root = ET.fromstring(_get(f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en").content)
    return [(i.findtext("title") or "").strip() for i in root.iter("item")][:limit]


def reddit_top(sub: str, limit: int = 8) -> list[str]:
    data = _get(f"https://www.reddit.com/r/{sub}/top.json?t=week&limit={limit}").json()
    return [c["data"]["title"] for c in data["data"]["children"] if not c["data"].get("stickied")]


def week_change(ticker: str) -> float:
    """Percent change over the last 5 trading days (Yahoo chart data)."""
    data = _get(f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range=1mo&interval=1d").json()
    closes = [c for c in data["chart"]["result"][0]["indicators"]["quote"][0]["close"] if c]
    if len(closes) < 6:
        raise ValueError("not enough data")
    return (closes[-1] / closes[-6] - 1) * 100


def gather_signals(cfg: dict[str, Any], pillars: list[str], log=print) -> dict[str, list[str]]:
    """{source label: [signal lines]}. Failed sources are logged and skipped."""
    s = settings(cfg)
    signals: dict[str, list[str]] = {}

    def attempt(label, fn):
        try:
            lines = [x for x in fn() if x]
            if lines:
                signals[label] = lines
        except Exception as e:  # any network/parse error: skip this source
            log(f"   trend source skipped: {label} ({type(e).__name__}: {str(e)[:80]})")

    if s.get("google_trends"):
        attempt("Google Trends: top US searches today", google_trends)
    for pillar in pillars:
        for q in s.get("news_queries", {}).get(pillar, []):
            attempt(f"Google News, last 7 days, '{q}' ({pillar})", lambda q=q: google_news(q))
        for sub in s.get("reddit", {}).get(pillar, []):
            attempt(f"Reddit r/{sub}, top this week ({pillar})", lambda sub=sub: reddit_top(sub))
    if "trading" in pillars and s.get("market_tickers"):
        def market():
            moves = []
            for t, name in s["market_tickers"].items():
                try:
                    moves.append((week_change(t), t, name))
                except Exception:
                    continue
            moves.sort(reverse=True)
            return [f"{name} ({t}): {chg:+.1f}% over the last 5 trading days" for chg, t, name in moves]
        attempt("Market themes: sector ETF moves this week", market)
    return signals


class TrendIdea(BaseModel):
    pillar: Literal["trading", "health", "personality"]
    playlist: str = Field(description="Exactly one of the playlist names given for this pillar.")
    idea: str = Field(description="The evergreen video idea as a working title, under 90 characters.")
    trend: str = Field(description="Which signal(s) it comes from and why it's timely, one sentence.")
    score: int = Field(description="1-10: rising interest x lasting educational value x brand fit.")


class TrendIdeas(BaseModel):
    ideas: list[TrendIdea]


SYSTEM = """You plan topics for Mindset Compounded, a faceless educational short-video brand \
("Knowledge. Discipline. Growth.") for US adults 25-55. Pillars: trading (trading & financial \
intelligence: stocks, options, flows, sector rotation, ETFs, trading psychology, indicators), health \
(health & wellness for people 40+: heart, blood sugar, lipids, nutrition, strength, sleep, longevity), \
personality (discipline, habits, leadership, emotional intelligence, productivity).

Trends, not news: use the signals to see what people are curious about right now, then propose a \
video that explains the underlying, lasting concept. Good: semiconductors jumped -> "Why chip stocks \
move together, and what sector rotation is". Bad: "Nvidia up 6% today". Skip celebrity, sports, \
politics, crime, tragedies and anything that can't become a calm educational explainer. Never \
propose buy/sell calls, price predictions, miracle cures or dosages. Each idea must be clearly \
different from the others and from the topics already made."""


def propose(cfg: dict[str, Any], signals: dict[str, list[str]], pillars: list[str],
            used: list[str], per_pillar: int = 4) -> list[TrendIdea]:
    import anthropic

    playlists = {p: [pl["name"] for pl in cfg["playlists"].get(p, [])] for p in pillars}
    lines = []
    for label, items in signals.items():
        lines.append(f"## {label}")
        lines += [f"- {x}" for x in items]
    prompt = (
        f"Propose {per_pillar} ideas for each of these pillars: {', '.join(pillars)}.\n\n"
        "Playlists per pillar (use one of these names exactly):\n"
        + "\n".join(f"- {p}: {', '.join(names)}" for p, names in playlists.items())
        + "\n\nTopics already made (don't repeat these or close variants):\n"
        + ("\n".join(f"- {u}" for u in used[-150:]) or "- (none yet)")
        + "\n\nToday's signals:\n" + "\n".join(lines)
    )
    llm = cfg["llm"]
    response = anthropic.Anthropic().beta.messages.parse(
        model=llm.get("model", "claude-opus-5-5"),
        max_tokens=8000,
        system=SYSTEM,
        messages=[{"role": "user", "content": prompt}],
        output_format=TrendIdeas,
        output_config={"effort": "low"},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if response.parsed_output is None:
        raise RuntimeError(f"No trend ideas returned (stop_reason={response.stop_reason})")
    ideas = []
    for i in response.parsed_output.ideas:
        if i.pillar not in playlists or not playlists[i.pillar]:
            continue
        if i.playlist not in playlists[i.pillar]:
            i.playlist = playlists[i.pillar][0]
        ideas.append(i)
    return ideas


class Placement(BaseModel):
    text: str = Field(description="The topic exactly as given.")
    pillar: Literal["trading", "health", "personality"]
    playlist: str = Field(description="Exactly one of the playlist names given for that pillar.")


class Placements(BaseModel):
    items: list[Placement]


def place(cfg: dict[str, Any], texts: list[str]) -> dict[str, tuple[str, str]]:
    """Pick a pillar and playlist for topics written without a 'health:'-style prefix."""
    import anthropic

    playlists = {p: [pl["name"] for pl in pls] for p, pls in cfg["playlists"].items()}
    prompt = ("Put each video topic in the best pillar and playlist.\n\nPlaylists per pillar:\n"
              + "\n".join(f"- {p}: {', '.join(n)}" for p, n in playlists.items())
              + "\n\nTopics:\n" + "\n".join(f"- {t}" for t in texts))
    response = anthropic.Anthropic().beta.messages.parse(
        model=cfg["llm"].get("model", "claude-opus-5-5"),
        max_tokens=4000,
        messages=[{"role": "user", "content": prompt}],
        output_format=Placements,
        output_config={"effort": "low"},
    )
    out = {}
    for item in (response.parsed_output.items if response.parsed_output else []):
        names = playlists.get(item.pillar) or []
        if names:
            out[item.text] = (item.pillar, item.playlist if item.playlist in names else names[0])
    return out
