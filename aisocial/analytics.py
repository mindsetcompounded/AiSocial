"""Last 4 weeks of YouTube analytics per video vs the channel median, for the director.

Needs the YouTube refresh token to include the yt-analytics.readonly scope. Without it (or
on any error) the director simply gets no analytics.
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import statistics

log = logging.getLogger("analytics")
SCOPE = "https://www.googleapis.com/auth/yt-analytics.readonly"


def recent(log_entries: list[dict], today: dt.date) -> dict | None:
    cid, secret, refresh = (os.environ.get(k, "").strip() for k in
                            ("YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN"))
    if not (cid and secret and refresh):
        return None
    try:
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        creds = Credentials(token=None, refresh_token=refresh, client_id=cid, client_secret=secret,
                            token_uri="https://oauth2.googleapis.com/token")
        api = build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)
        start = today - dt.timedelta(days=28)
        resp = api.reports().query(
            ids="channel==MINE", startDate=str(start), endDate=str(today),
            metrics="views,averageViewDuration,averageViewPercentage",
            dimensions="video", sort="-views", maxResults=50).execute()
    except Exception as e:  # missing scope, quota, network: run without analytics
        log.warning("YouTube analytics unavailable: %s", e)
        return None
    rows = resp.get("rows") or []
    if not rows:
        return {"note": "no views in the last 4 weeks yet"}
    by_vid = {e.get("video_id"): e for e in log_entries if e.get("video_id")}
    vids = []
    for vid, views, avd, avp in rows:
        e = by_vid.get(vid, {})
        vids.append({"video_id": vid, "views": views, "avg_view_seconds": avd, "avg_view_pct": avp,
                     "format": e.get("format"), "pillar": e.get("pillar"), "hook_type": e.get("hook_type"),
                     "title": e.get("title")})
    med = {k: statistics.median(v[k] for v in vids) for k in ("views", "avg_view_seconds", "avg_view_pct")}
    for v in vids:
        v["beats_median"] = {k: v[k] > med[k] for k in med}
    return {"period": f"{today - dt.timedelta(days=28)} to {today}", "median": med, "videos": vids,
            "note": "CTR and per-second retention need YouTube Studio exports; not included."}
