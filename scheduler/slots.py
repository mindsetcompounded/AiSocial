"""Pick publish times from the weekly slot pattern in config."""
from __future__ import annotations

from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def next_free_slots(now: datetime, count: int, taken: set[datetime], *, timezone: str,
                    publish_days: list[str], publish_times: list[str], min_lead_hours: float,
                    horizon_days: int = 120) -> list[datetime]:
    """Return `count` upcoming slot times (UTC) that are not in `taken`."""
    tz = ZoneInfo(timezone)
    earliest = now + timedelta(hours=min_lead_hours)
    times = sorted(time.fromisoformat(t) for t in publish_times)
    taken_utc = {t.astimezone(ZoneInfo("UTC")).replace(second=0, microsecond=0) for t in taken}
    out: list[datetime] = []
    day = now.astimezone(tz).date()
    for _ in range(horizon_days):
        if DAYS[day.weekday()] in publish_days:
            for t in times:
                slot = datetime.combine(day, t, tzinfo=tz).astimezone(ZoneInfo("UTC"))
                if slot >= earliest and slot not in taken_utc:
                    out.append(slot)
                    if len(out) == count:
                        return out
        day += timedelta(days=1)
    return out


def taken_slots(items) -> set[datetime]:
    """Publish times already claimed by uploaded or pinned items."""
    taken = set()
    for it in items:
        ts = it.data.get("publish_at")
        if ts and it.status in ("uploaded", "approved"):
            taken.add(_parse(ts))
    return taken


def to_rfc3339(dt: datetime) -> str:
    return dt.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")
