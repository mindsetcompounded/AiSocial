"""Sample items so the page can be tried before the video pipeline exists."""

from .store import Store

SAMPLES = [
    dict(id="2026-12-06-200-day-average", topic="trading", playlist="Market Concepts", format="short",
         title="Why Smart Investors Watch the 200-Day Moving Average",
         description="What the 200-day moving average is, why big funds watch it, and how to read it "
                     "without overreacting.\n\nDisclaimer: educational only, not financial advice.",
         tags=["stock market", "moving average", "technical analysis", "investing"],
         sources=["https://www.investopedia.com/terms/m/movingaverage.asp"],
         script="One line on the chart gets more attention from big investors than almost any other.\n\n"
                "The 200-day moving average is the average closing price over the last 200 trading days. "
                "When price is above it, the long-term trend is usually up. Below it, caution.\n\n"
                "It is not a signal on its own. It is context. Follow for more market concepts."),
    dict(id="2026-12-06-walk-30-minutes", topic="health", playlist="Health After 40", format="short",
         title="What Happens to Your Body When You Walk 30 Minutes Every Day",
         description="Why a daily 30-minute walk is one of the best habits after 40.",
         tags=["health after 40", "walking", "heart health", "#longevity"],
         script="Thirty minutes. No gym. Here is what a daily walk does after 40.\n\n"
                "Your heart gets stronger and your resting blood pressure tends to drop. Walking after "
                "meals helps keep blood sugar steady. And it is a miracle for your mood.\n\n"
                "Start with ten minutes after dinner. Follow for more health after 40."),
    dict(id="2026-12-06-one-percent-rule", topic="personality", playlist="Discipline & Growth",
         format="short", title="",
         description="Why small daily improvements beat big bursts of motivation.",
         tags=["discipline", "habits", "self improvement"],
         script="Motivation fades. Systems stay.\n\n"
                "Get one percent better each day and in a year you are not 365 percent better. You are "
                "about 37 times better. That is the power of compounding habits.\n\n"
                "Pick one tiny habit today. Follow for more on discipline and growth."),
]


def seed(store: Store) -> int:
    n = 0
    for s in SAMPLES:
        s = dict(s)
        vid = s.pop("id")
        try:
            store.add(vid, **s)
            n += 1
        except Exception:
            pass
    return n
