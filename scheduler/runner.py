"""One scheduler pass: take approved items, give each a publish slot, upload, add to playlist."""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone

from .config import Config
from .queue import QueueItem, load_queue, validate
from .slots import _parse, next_free_slots, taken_slots, to_rfc3339

log = logging.getLogger("scheduler")


class ChannelMismatch(RuntimeError):
    pass


def topic_of(item: QueueItem, cfg: Config):
    """The item's Topic config, or None when its topic isn't configured."""
    return cfg.topics.get((item.data.get("topic") or cfg.fallback_topic).lower())


def playlist_title(item: QueueItem, cfg: Config) -> str:
    # The reviewer's explicit playlist wins; otherwise the topic's playlist.
    return item.data.get("playlist") or topic_of(item, cfg).playlist_title


def _fit_tags(tags: list[str], limit: int = 500) -> list[str]:
    """YouTube rejects the upload if tags total more than 500 characters
    (a tag with a space counts its quotes, and tags are comma-separated)."""
    out, used = [], 0
    for t in (str(t).lstrip("#").strip() for t in tags):
        cost = len(t) + (2 if " " in t else 0) + (1 if out else 0)
        if t and used + cost <= limit:
            out.append(t)
            used += cost
    return out


def link_parent(item: QueueItem, items: list[QueueItem]) -> None:
    """Shorts cut from a long video carry {full_video_url} in their description: fill in the
    long video's link once it has been uploaded (it uploads first: its folder sorts first)."""
    desc = item.data.get("description", "")
    if "{full_video_url}" not in desc:
        return
    parent = next((p for p in items if p.name == item.data.get("parent")), None)
    vid = parent.data.get("video_id") if parent else None
    url = f"https://youtu.be/{vid}" if vid else "on the channel"
    item.data["description"] = desc.replace("{full_video_url}", url)


def build_video_body(item: QueueItem, cfg: Config, publish_at: str | None) -> dict:
    d = item.data
    topic = topic_of(item, cfg)
    tags = _fit_tags(list(dict.fromkeys([*d.get("tags", []), *(topic.tags if topic else [])])))  # dedupe, keep order
    body = {
        "snippet": {
            "title": d["title"],
            "description": d.get("description", ""),
            "tags": tags,
            "categoryId": str(d.get("category_id", cfg.default_category_id)),
            "defaultLanguage": d.get("language", cfg.default_language),
            "defaultAudioLanguage": d.get("language", cfg.default_language),
        },
        "status": {
            # Scheduled publishing: upload as private, YouTube flips it public at publishAt.
            "privacyStatus": "private",
            "publishAt": publish_at,
            "selfDeclaredMadeForKids": bool(d.get("made_for_kids", cfg.default_made_for_kids)),
            "containsSyntheticMedia": bool(d.get("contains_synthetic_media", cfg.default_contains_synthetic_media)),
        },
    }
    if publish_at is None:  # draft: stays private until someone schedules it in YouTube Studio
        del body["status"]["publishAt"]
    return body


class PlaylistResolver:
    """Maps a topic to a playlist id, creating the playlist the first time it's needed."""

    def __init__(self, yt, cfg: Config, dry_run: bool):
        self.yt, self.cfg, self.dry_run = yt, cfg, dry_run
        self._by_title: dict[str, str] | None = None

    def for_item(self, item: QueueItem) -> str:
        title = playlist_title(item, self.cfg)
        if self._by_title is None:
            self._by_title = {} if self.dry_run else self.yt.list_my_playlists()
        if title not in self._by_title:
            if self.dry_run:
                self._by_title[title] = f"<new playlist: {title}>"
            else:
                log.info("Creating playlist %r", title)
                self._by_title[title] = self.yt.create_playlist(title, self.cfg.playlist_privacy)
        return self._by_title[title]


def run_once(cfg: Config, yt, *, dry_run: bool = False, now: datetime | None = None,
             drafts: bool = False) -> list[dict]:
    """Returns a summary row per item it touched.

    drafts=True: upload as private with no publish time, so a person watches each
    video in YouTube Studio and schedules or publishes it there (that is the review).
    """
    now = now or datetime.now(timezone.utc)
    if cfg.channel_id and not dry_run:
        # Refuse to upload if the token was made for a different channel.
        actual, title = yt.my_channel()
        if actual != cfg.channel_id:
            raise ChannelMismatch(f"Signed in to channel {actual} ({title}), "
                                  f"but config channel_id is {cfg.channel_id}. Re-run 'auth' with the brand account.")
    items = load_queue(cfg.queue_dir)
    playlists = PlaylistResolver(yt, cfg, dry_run)
    summary: list[dict] = []

    # 1. Finish half-done items: uploaded but the playlist step failed last time.
    for it in items:
        if it.status == "uploaded" and it.data.get("video_id") and not it.data.get("playlist_id"):
            summary.append(_add_playlist(it, yt, playlists, dry_run))

    # 2. New uploads.
    approved = [it for it in items if it.status == "approved"][: cfg.max_uploads_per_run]
    taken = taken_slots([it for it in items if it.status == "uploaded"])
    need_slot = [it for it in approved if not it.data.get("publish_at")]
    free = iter(next_free_slots(now, len(need_slot), taken, timezone=cfg.timezone,
                                publish_days=cfg.publish_days, publish_times=cfg.publish_times,
                                min_lead_hours=cfg.min_lead_hours))

    capped = False  # YouTube's daily upload limit was hit: no point trying more today
    for it in approved:
        name = it.name
        if capped:
            summary.append(_defer(it, dry_run, now))
            continue
        problems = validate(it, set(cfg.topics), cfg.fallback_topic)
        if problems:
            summary.append(_fail(it, "; ".join(problems), dry_run, now))
            continue
        if drafts:
            publish_dt = None
        elif it.data.get("publish_at"):
            publish_dt = _parse(it.data["publish_at"])
            if publish_dt <= now:
                summary.append(_fail(it, f"publish_at {it.data['publish_at']} is in the past", dry_run, now))
                continue
        else:
            publish_dt = next(free, None)
            if publish_dt is None:
                summary.append({"item": name, "result": "skipped", "detail": "no free slot in horizon"})
                continue
        publish_at = to_rfc3339(publish_dt) if publish_dt else None
        link_parent(it, items)
        body = build_video_body(it, cfg, publish_at)

        if dry_run:
            pid = playlists.for_item(it)
            summary.append({"item": name, "result": "would upload" + (" as draft" if drafts else ""),
                            "publish_at": publish_at, "playlist": pid})
            continue

        try:
            log.info("Uploading %s for %s", name, publish_at)
            video_id = yt.upload_video(it.video_path, body)
        except Exception as e:  # noqa: BLE001 - record any failure on the item and move on
            if type(e).__name__ == "RefreshError":
                raise  # sign-in expired: stop the run, the item stays approved
            if is_upload_limit(e):
                capped = True
                log.warning("YouTube's upload limit was reached; leaving %s and the rest for the next run", name)
                summary.append(_defer(it, dry_run, now))
                continue
            summary.append(_fail(it, f"upload failed: {e}", dry_run, now))
            continue
        # Save the id at once so a later crash can't cause a duplicate upload.
        it.data.update(video_id=video_id, uploaded_at=to_rfc3339(now))
        if publish_at:
            it.data["publish_at"] = publish_at
        it.data.pop("error", None)
        it.set_status("uploaded", f"video {video_id}, " + (f"publishes {publish_at}" if publish_at
                      else "private draft for review in YouTube Studio"), to_rfc3339(now))
        it.save()

        thumb = it.thumbnail_path()
        thumb_result = None
        if thumb:
            try:
                yt.set_thumbnail(video_id, thumb)
                thumb_result = "set"
            except Exception as e:  # noqa: BLE001
                log.warning("Thumbnail failed for %s: %s (needs a verified channel)", name, e)
                it.data["thumbnail_error"] = str(e)
                it.save()
                thumb_result = "failed"
        row = _add_playlist(it, yt, playlists, dry_run)
        row.update(publish_at=publish_at, video_id=video_id)
        if thumb_result:
            row["thumbnail"] = thumb_result
        summary.append(row)
    return summary


def is_upload_limit(e: Exception) -> bool:
    """YouTube's per-channel upload cap ("uploadLimitExceeded"). It resets within a day."""
    return "uploadLimitExceeded" in str(e)


# A playlist made a moment ago often answers 409 SERVICE_UNAVAILABLE at first.
PLAYLIST_RETRY_DELAYS = (5, 15, 45)


def _with_retries(fn, what: str):
    for delay in (*PLAYLIST_RETRY_DELAYS, None):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            if delay is None:
                raise
            log.warning("%s failed (%s); trying again in %ss", what, e, delay)
            time.sleep(delay)


def _defer(it: QueueItem, dry_run: bool, now: datetime) -> dict:
    reason = "YouTube's daily upload limit was reached; will upload on a later run"
    if not dry_run:
        it.data["error"] = reason
        it.save()  # status stays "approved"
    return {"item": it.name, "result": "deferred", "detail": reason}


def _add_playlist(it: QueueItem, yt, playlists: PlaylistResolver, dry_run: bool) -> dict:
    try:
        pid = playlists.for_item(it)
        if not dry_run:
            _with_retries(lambda: yt.add_to_playlist(pid, it.data["video_id"]), f"Adding {it.name} to a playlist")
            it.data["playlist_id"] = pid
            it.data.pop("playlist_error", None)
            it.save()
        return {"item": it.name, "result": "uploaded", "playlist": pid}
    except Exception as e:  # noqa: BLE001
        it.data["playlist_error"] = str(e)
        if not dry_run:
            it.save()
        return {"item": it.name, "result": "uploaded, playlist failed (will retry)", "detail": str(e)}


def _fail(it: QueueItem, reason: str, dry_run: bool, now: datetime) -> dict:
    log.error("%s: %s", it.name, reason)
    if not dry_run:
        it.data["error"] = reason
        it.set_status("failed", reason, to_rfc3339(now))
        it.save()
    return {"item": it.name, "result": "failed", "detail": reason}
