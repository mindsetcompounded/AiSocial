"""Minimal Instagram Graph API client for publishing Reels.

Works with both kinds of Meta token, picked automatically:
* Unified login (Meta dashboard "API setup with Unified login"): graph.facebook.com,
  account found via /me/assigned_instagram_accounts. No Facebook Page needed.
* Instagram login (older "business login" tokens, start with "IG"): graph.instagram.com.
The video has to be at a public URL while Instagram downloads it.
"""
from __future__ import annotations

import time

import requests


class InstagramError(RuntimeError):
    pass


class TokenExpired(InstagramError):
    pass


class InstagramClient:
    def __init__(self, token: str, version: str = "v26.0", session=None):
        if not token:
            raise InstagramError("INSTAGRAM_ACCESS_TOKEN is not set.")
        self.token = token
        self.instagram_login = token.startswith("IG")
        host = "graph.instagram.com" if self.instagram_login else "graph.facebook.com"
        self.base = f"https://{host}/{version}"
        self.http = session or requests.Session()

    def _call(self, method: str, path: str, **params) -> dict:
        url = path if path.startswith("http") else f"{self.base}/{path.lstrip('/')}"
        params["access_token"] = self.token
        kw = {"params": params} if method == "GET" else {"data": params}
        r = self.http.request(method, url, timeout=60, **kw)
        try:
            data = r.json()
        except ValueError:
            data = {}
        if r.status_code >= 400 or "error" in data:
            err = data.get("error", {}) if isinstance(data, dict) else {}
            msg = err.get("error_user_msg") or err.get("message") or f"HTTP {r.status_code}"
            if err.get("code") == 190:  # invalid / expired token
                raise TokenExpired(msg)
            raise InstagramError(msg)
        return data

    def me(self) -> tuple[str, str]:
        """(Instagram account id, username) the token can post to."""
        if self.instagram_login:
            d = self._call("GET", "me", fields="user_id,username")
            return str(d.get("user_id") or d.get("id")), d.get("username", "")
        accounts = self._call("GET", "me/assigned_instagram_accounts").get("data", [])
        if not accounts:
            raise InstagramError("This token has no Instagram account shared with it.")
        ig_id = str(accounts[0]["id"])
        return ig_id, self._call("GET", ig_id, fields="username").get("username", "")

    def refresh_token(self) -> tuple[str, int]:
        """Extend an Instagram-login token (allowed once it's 24 hours old). Returns (token, seconds left).
        Unified-login tokens are renewed in the Meta dashboard instead."""
        if not self.instagram_login:
            raise InstagramError("unified-login token; its expiry is set in the Meta dashboard")
        d = self._call("GET", "https://graph.instagram.com/refresh_access_token", grant_type="ig_refresh_token")
        return d["access_token"], int(d.get("expires_in", 0))

    def publishing_used(self, ig_id: str) -> int | None:
        try:
            d = self._call("GET", f"{ig_id}/content_publishing_limit", fields="quota_usage")
            return int(d["data"][0]["quota_usage"])
        except (InstagramError, KeyError, IndexError, ValueError):
            return None

    def create_reel(self, ig_id: str, video_url: str, caption: str, share_to_feed: bool = True) -> str:
        d = self._call("POST", f"{ig_id}/media", media_type="REELS", video_url=video_url,
                       caption=caption, share_to_feed="true" if share_to_feed else "false")
        return d["id"]

    def container_status(self, container_id: str) -> tuple[str, str]:
        d = self._call("GET", container_id, fields="status_code,status")
        return d.get("status_code", ""), d.get("status", "")

    def wait_until_ready(self, container_id: str, max_minutes: float = 10, every: float = 15,
                         sleep=time.sleep) -> None:
        deadline = time.monotonic() + max_minutes * 60
        while True:
            code, detail = self.container_status(container_id)
            if code == "FINISHED":
                return
            if code in ("ERROR", "EXPIRED"):
                raise InstagramError(f"Instagram couldn't process the video ({code}): {detail}")
            if time.monotonic() > deadline:
                raise InstagramError(f"Instagram was still processing after {max_minutes} minutes.")
            sleep(every)

    def publish(self, ig_id: str, container_id: str) -> str:
        return self._call("POST", f"{ig_id}/media_publish", creation_id=container_id)["id"]

    def permalink(self, media_id: str) -> str:
        try:
            return self._call("GET", media_id, fields="permalink").get("permalink", "")
        except InstagramError:
            return ""
