"""The GitHub side of auto-posting: find the newest daily videos, host one briefly.

* Videos come from the daily workflow's run downloads (artifacts named videos-<n>,
  laid out as <id>/video.mp4 + <id>/metadata.json).
* A git tag ig-<id> marks a video as posted, so it is never posted twice.
* Instagram downloads the video from a public link: a temporary release asset that is
  deleted right after posting.
"""
from __future__ import annotations

import io
import re
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

API = "https://api.github.com"
TAG_PREFIX = "ig-"


def tag_for(item_id: str) -> str:
    """A tag GitHub accepts: letters, digits and single dashes, no dash at the end
    (video ids are cut at 60 characters and can end in '-', which GitHub releases reject)."""
    return TAG_PREFIX + re.sub(r"-{2,}", "-", re.sub(r"[^A-Za-z0-9-]", "-", item_id)).strip("-")[:60].rstrip("-")


class GitHub:
    def __init__(self, token: str, repo: str, session=None):
        self.repo = repo
        self.http = session or requests.Session()
        self.http.headers.update({"Authorization": f"Bearer {token}",
                                  "Accept": "application/vnd.github+json",
                                  "X-GitHub-Api-Version": "2022-11-28"})

    def _req(self, method: str, path: str, ok=(200, 201, 204), **kw):
        url = path if path.startswith("http") else f"{API}/repos/{self.repo}/{path.lstrip('/')}"
        r = self.http.request(method, url, timeout=120, **kw)
        if r.status_code not in ok:
            raise RuntimeError(f"GitHub {method} {path}: HTTP {r.status_code} {r.text[:200]}")
        return r

    # --- the daily videos ---
    def recent_video_artifacts(self, max_age_hours: float, now: datetime | None = None,
                               prefix: str = "videos-") -> list[dict]:
        """prefix: which channel's run downloads (videos-<n> = Mindset Compounded, health-videos-<n>...)."""
        now = now or datetime.now(timezone.utc)
        data = self._req("GET", "actions/artifacts", params={"per_page": 50}).json()
        out = []
        for a in data.get("artifacts", []):
            if a.get("expired") or not a.get("name", "").startswith(prefix):
                continue
            created = datetime.fromisoformat(a["created_at"].replace("Z", "+00:00"))
            if now - created <= timedelta(hours=max_age_hours):
                out.append(a)
        # Newest run first, so Instagram keeps up with today's videos instead of a backlog.
        return sorted(out, key=lambda a: a["created_at"], reverse=True)

    def download_artifact(self, artifact: dict, dest: Path) -> Path:
        r = self._req("GET", f"actions/artifacts/{artifact['id']}/zip")
        target = dest / artifact["name"]
        target.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            for member in z.namelist():  # no paths outside the folder
                p = (target / member).resolve()
                if not str(p).startswith(str(target.resolve())):
                    raise RuntimeError(f"Unsafe path in download: {member}")
            z.extractall(target)
        return target

    # --- "already posted" markers ---
    def is_posted(self, item_id: str) -> bool:
        r = self._req("GET", f"git/ref/tags/{tag_for(item_id)}", ok=(200, 404))
        return r.status_code == 200

    def claim(self, item_id: str, sha: str) -> None:
        """Create the tag first, so two runs can't post the same video."""
        self._req("POST", "git/refs", json={"ref": f"refs/tags/{tag_for(item_id)}", "sha": sha})

    def unclaim(self, item_id: str) -> None:
        self._req("DELETE", f"git/refs/tags/{tag_for(item_id)}", ok=(204, 404, 422))

    # --- temporary public link ---
    def host_video(self, item_id: str, video: Path) -> tuple[int, str]:
        rel = self._req("POST", "releases", json={
            "tag_name": tag_for(item_id), "name": f"Instagram upload {item_id} (temporary)",
            "body": "Temporary copy for Instagram to download. Deleted automatically after posting.",
            "prerelease": True, "make_latest": "false"}).json()
        upload = rel["upload_url"].split("{")[0]
        with open(video, "rb") as f:
            asset = self._req("POST", upload, params={"name": "video.mp4"},
                              headers={"Content-Type": "video/mp4"}, data=f).json()
        return rel["id"], asset["browser_download_url"]

    def host_file(self, release_id: int, path: Path, name: str, content_type: str) -> str:
        """Add another file (e.g. the cover image) to the temporary release."""
        rel = self._req("GET", f"releases/{release_id}").json()
        with open(path, "rb") as f:
            asset = self._req("POST", rel["upload_url"].split("{")[0], params={"name": name},
                              headers={"Content-Type": content_type}, data=f).json()
        return asset["browser_download_url"]

    def remove_release(self, release_id: int) -> None:
        self._req("DELETE", f"releases/{release_id}", ok=(204, 404))

    def direct_link(self, url: str) -> str:
        """The storage URL the public download link redirects to (short-lived)."""
        r = requests.head(url, allow_redirects=False, timeout=60)
        return r.headers.get("Location") or url
