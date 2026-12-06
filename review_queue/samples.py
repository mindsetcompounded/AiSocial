"""Sample items so the page can be tried before the video pipeline exists."""

from .store import Store

SAMPLES = [
    dict(id="2026-12-06-emergency-fund", topic="finance", playlist="Money Basics",
         title="Why You Need an Emergency Fund (and How Big It Should Be)",
         description="A 60-second guide to emergency funds: what they are, how many months to save, "
                     "and where to keep them.\n\nDisclaimer: educational only, not financial advice.",
         tags=["personal finance", "emergency fund", "saving money", "money tips"],
         script="Most people are one surprise bill away from debt. An emergency fund fixes that.\n\n"
                "Aim for three to six months of essential expenses. Keep it in a high-yield savings "
                "account, separate from your spending money, so it is easy to reach but hard to raid.\n\n"
                "Start small: even one month is a big win. Follow for more money basics."),
    dict(id="2026-12-06-sleep-and-focus", topic="health", playlist="Everyday Health",
         title="3 Sleep Habits That Improve Focus",
         description="Simple, evidence-based sleep habits for sharper focus during the day.",
         tags=["sleep", "health tips", "focus", "#wellness"],
         script="Struggling to focus? Your sleep might be the reason.\n\n"
                "One: keep the same wake-up time, even on weekends. Two: get daylight in the first hour "
                "after waking. Three: stop caffeine eight hours before bed.\n\n"
                "Small changes, big difference. Save this for tonight."),
    dict(id="2026-12-06-compound-interest", topic="finance", playlist="Money Basics",
         title="",
         description="Compound interest explained in under a minute.",
         tags=["investing", "compound interest"],
         script="If you invest 200 dollars a month from age 25, you could have far more at 65 than "
                "someone who starts at 35 with double the amount. That is compound interest.\n\n"
                "Time in the market matters more than timing the market."),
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
