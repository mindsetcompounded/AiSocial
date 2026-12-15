"""Weekly cadence shared by every channel (Andy 2026-12-15, to keep API spend down):
one Short a day for six days, one long video on the seventh. config: cadence (children inherit it)."""
from __future__ import annotations

import datetime as dt

DEFAULT = {"long_days": ["sun"], "shorts_per_day": 1, "shorts_on_long_days": False}


def settings(cfg: dict) -> dict:
    c = {**DEFAULT, **(cfg.get("cadence") or {})}
    c["long_days"] = [str(d).lower()[:3] for d in c["long_days"]]
    return c


def is_long_day(cfg: dict, today: dt.date) -> bool:
    return today.strftime("%a").lower() in settings(cfg)["long_days"]


def todays_plan(cfg: dict, today: dt.date) -> dict:
    """{'SHORT': n} on a Shorts day; {'LONG': 1} on a long day (plus Shorts if shorts_on_long_days)."""
    c = settings(cfg)
    if is_long_day(cfg, today):
        plan = {"LONG": 1}
        if c["shorts_on_long_days"]:
            plan["SHORT"] = int(c["shorts_per_day"])
        return plan
    return {"SHORT": int(c["shorts_per_day"])}
