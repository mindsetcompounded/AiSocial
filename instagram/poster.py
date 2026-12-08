"""Pick the next unposted daily video and publish it as a Reel."""
from __future__ import annotations

import json
import logging
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .caption import build_caption
from .client import InstagramClient, InstagramError

log = logging.getLogger("instagram")


class WrongAccount(InstagramError):
    pass


@dataclass
class Video:
    item_id: str
    path: Path
    meta: dict


def videos_in(folder: Path) -> list[Video]:
    out = []
    for meta_path in sorted(folder.glob("*/metadata.json")):
        video = meta_path.parent / "video.mp4"
        if not video.exists():
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if meta.get("offline_test") or meta.get("status") == "rejected" or meta.get("instagram") is False:
            continue
        out.append(Video(meta_path.parent.name, video, meta))
    return out


def check_account(ig: InstagramClient, cfg: dict) -> str:
    ig_id, username = ig.me()
    want = cfg.get("username", "").lower()
    if want and username.lower() != want:
        raise WrongAccount(f"The Instagram token belongs to @{username}, not @{want}. Nothing was posted.")
    return ig_id


def publish_video(ig: InstagramClient, gh, ig_id: str, video: Video, cfg: dict, sha: str) -> str:
    """Post one video. Returns the Reel's link. Leaves the posted marker only on success."""
    caption = build_caption(video.meta, cfg)
    gh.claim(video.item_id, sha)
    release_id = None
    published = False
    try:
        release_id, url = gh.host_video(video.item_id, video.path)
        cover = video.path.parent / "cover.jpg"
        cover_url = gh.host_file(release_id, cover, "cover.jpg", "image/jpeg") if cover.exists() else None
        last = None
        for attempt_url in (url, None):  # second try: the direct storage link
            if attempt_url is None:
                attempt_url = gh.direct_link(url)
            try:
                container = ig.create_reel(ig_id, attempt_url, caption, cfg.get("share_to_feed", True),
                                           cover_url=cover_url,
                                           thumb_offset_ms=cfg.get("cover_frame_ms", 2500))
                ig.wait_until_ready(container, cfg.get("max_wait_minutes", 10))
                break
            except InstagramError as e:
                last = e
                log.warning("Instagram couldn't use the link (%s)", e)
        else:
            raise last
        media_id = ig.publish(ig_id, container)
        published = True
        return ig.permalink(media_id) or f"media {media_id}"
    finally:
        if release_id is not None:
            gh.remove_release(release_id)
        if not published:
            gh.unclaim(video.item_id)


def run_auto(ig: InstagramClient, gh, cfg: dict, sha: str, count: int = 1) -> list[tuple[Video, str]]:
    ig_id = check_account(ig, cfg)
    posted = []
    with tempfile.TemporaryDirectory() as tmp:
        for art in gh.recent_video_artifacts(cfg.get("max_age_hours", 36),
                                               prefix=cfg.get("artifact_prefix", "videos-")):
            if len(posted) >= count:
                break
            folder = gh.download_artifact(art, Path(tmp))
            for v in videos_in(folder):
                if len(posted) >= count:
                    break
                if gh.is_posted(v.item_id):
                    continue
                log.info("Posting %s: %s", v.item_id, v.meta.get("title"))
                posted.append((v, publish_video(ig, gh, ig_id, v, cfg, sha)))
    return posted
