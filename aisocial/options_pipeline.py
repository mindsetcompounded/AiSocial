"""Options channel: plan -> director package -> long video + Shorts -> review queue + log."""
from __future__ import annotations

import datetime as dt
import json
import re
import shutil
from pathlib import Path
from typing import Any

from . import director, longform, rules
from .director_settings import is_example, load_settings
from .package import VideoPackage
from .pipeline import slugify

STATUS = "NEEDS HUMAN REVIEW"


DEFAULT_CONSTANT_TAGS = ["MindsetCompounded", "OptionsTrading"]


def _clean(tag: str) -> str:
    return re.sub(r"[^\w]", "", str(tag).lstrip("#"))


def video_tags(pkg: VideoPackage, constant: list[str] | None = None, limit: int = 12) -> list[str]:
    """The video's own topic tags (from the package), then the channel's constant tags. No duplicates."""
    constant = [_clean(t) for t in (DEFAULT_CONSTANT_TAGS if constant is None else constant) if _clean(t)]
    seen = {t.lower() for t in constant}
    topic = []
    for h in pkg.publishing.hashtags:
        t = _clean(h)
        if t and t.lower() not in seen:
            seen.add(t.lower())
            topic.append(t)
    return topic[: max(limit - len(constant), 0)] + constant


def with_tags(text: str, tags: list[str]) -> str:
    """Adds any of the tags the text doesn't already carry, as hashtags at the end."""
    missing = [t for t in tags if not re.search(r"#" + re.escape(t) + r"\b", text, re.I)]
    return (text.rstrip() + " " + " ".join("#" + t for t in missing)).strip() if missing else text


def youtube_description(pkg: VideoPackage, chapters: list[tuple[float, str]], disclaimer: str,
                        constant: list[str] | None = None) -> str:
    body = pkg.publishing.description.strip()
    lines = [body, "", "Chapters:"] + [f"{longform.fmt_ts(t)} {name}" for t, name in chapters]
    lines += ["", disclaimer, "", " ".join("#" + t for t in video_tags(pkg, constant, 12))]
    return "\n".join(lines).strip()


def short_description(pkg: VideoPackage, hook: str, disclaimer: str, constant: list[str] | None = None,
                      standalone: bool = False) -> str:
    """standalone: a Shorts-day Short with no long video to link to."""
    tags = video_tags(pkg, constant, 7) + ["shorts"]
    link = "" if standalone else "Full video: {full_video_url}\n\n"
    return f"{hook}\n\n{link}{disclaimer}\n\n" + " ".join("#" + t for t in tags)


def with_photo_credits(desc: str, out_dir: Path) -> str:
    """Adds where the topic photos came from (Wikimedia Commons licences ask for credit) before the
    hashtags at the end."""
    from .photos import credit_line, credits_for
    line = credit_line(credits_for(out_dir))
    if not line:
        return desc
    head, sep, tags = desc.rpartition("\n\n")
    return f"{head}\n\n{line}\n\n{tags}" if sep and tags.lstrip().startswith("#") else f"{desc}\n\n{line}"


def make_options_video(cfg: dict[str, Any], run: str = "morning", pillar: str | None = None,
                       package_file: str | None = None, offline: bool = False, shorts: bool = True,
                       idea: str | None = None, short_only: bool = False, log=print) -> Path | None:
    """One long video for the slot plus its Shorts. short_only: a Shorts day of the weekly cadence,
    one Short and no long video (a much smaller script request). shorts=False: the long video only."""
    if run == "evening" and not cfg.get("director", {}).get("live_data", True) and not pillar:
        log("Evening run skipped: the Earnings Recap needs live data (director.live_data is false).")
        return None
    settings = load_settings()
    if is_example(settings) and not offline:
        log("   WARNING: using example director settings; add the DIRECTOR_SETTINGS secret.")
    plan = director.make_plan(settings, run=run, pillar=pillar, offline=offline or bool(package_file), idea=idea, cfg=cfg,
                             short_only=short_only, long_shorts=shorts)
    log(f"Slot: {plan.pillar} ({plan.playlist}) | look: {plan.look['theme']} / {plan.look['palette']} | "
        f"{len(plan.tickers)} ticker(s) allowed | live data: {plan.has_live_data}")
    for n in plan.notes:
        log(f"   note: {n}")

    log("1/4 Writing the video package...")
    warnings: list[str] = []
    if package_file:
        pkg = VideoPackage.model_validate_json(Path(package_file).read_text(encoding="utf-8"))
        problems, warnings = rules.check_package(pkg, plan)
        warnings = [f"(hand-written package) {p}" for p in problems] + warnings
    else:
        pkg, warnings = director.write_package(plan, cfg, settings, logf=log)
    card_rows, card_problems = longform.apply_key_numbers(pkg)
    warnings += card_problems

    stamp = plan.now.strftime("%Y%m%d-%H%M%S")
    item_id = f"{stamp}-{slugify(pkg.titles.title)}"
    out_root = Path(cfg.get("output_dir", "output"))
    out_dir = out_root / item_id
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "package.json").write_text(pkg.model_dump_json(indent=2), encoding="utf-8")

    disclaimer = longform.DISCLAIMER
    if plan.pillar == "taxes_accounts":
        disclaimer += " General information, not tax advice. Check with a tax professional."
    constant = (cfg.get("director") or {}).get("constant_tags", DEFAULT_CONSTANT_TAGS)
    long = None
    if short_only:
        log("2/4 Shorts day: no long video")
        desc = pkg.publishing.description.strip()
    else:
        log("2/4 Making the long video...")
        long = longform.render_long(pkg, plan.look, cfg, out_dir, offline=offline, log=log)
        desc = youtube_description(pkg, long.chapters, disclaimer, constant)
        desc = with_photo_credits(desc, out_dir)
        from .thumbnail import render_thumbnail
        render_thumbnail(pkg.thumbnail.text, plan.look, out_dir / "thumbnail.jpg",
                         ticker=pkg.fingerprint.ticker, brand=cfg["channel"]["name"])

    internal = {  # never uploaded: sections 1, 2, 5 (earnings checks), 13, 14 and the rule checks
        "status": STATUS, "fingerprint": pkg.fingerprint.model_dump(), "originality": pkg.originality.model_dump(),
        "earnings_checks": [e.model_dump() for e in pkg.earnings_checks], "accuracy": pkg.accuracy.model_dump(),
        "log_entry": pkg.log_entry.model_dump(), "reviewer_warnings": warnings, "data_notes": plan.notes,
        "key_numbers_card": card_rows, "numbers_used": [n.model_dump() for n in pkg.numbers_used],
        "settings_source": settings.get("_source"),
    }
    (out_dir / "internal.json").write_text(json.dumps(internal, indent=2), encoding="utf-8")
    meta = {
        "status": "pending_review", "review_label": STATUS,
        "created": dt.datetime.now().isoformat(timespec="seconds"), "channel": cfg["channel"]["name"],
        "format": "long", "topic": "finance", "pillar": plan.pillar, "playlist": pkg.publishing.playlist,
        "title": pkg.titles.title, "alternate_titles": pkg.titles.alternates,
        "thumbnail": pkg.thumbnail.model_dump(), "description": desc,
        "pinned_comment": pkg.publishing.pinned_comment, "hashtags": video_tags(pkg, constant, 15),
        "chapters": [[longform.fmt_ts(t), n] for t, n in long.chapters] if long else [],
        "duration_seconds": round(long.duration, 2) if long else 0, "style": f"{plan.look['theme']} / {plan.look['palette']}",
        "voice": cfg["voice"].get("provider"), "contains_synthetic_media": True,
        "script_source": "file" if package_file else ("offline" if offline else "claude-api"),
        "instagram": False, "offline_test": offline, "item_id": item_id,
    }
    (out_dir / "metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    short_ids = []
    if shorts:
        log(f"3/4 Cutting {len(pkg.clips)} Shorts...")
        for i, clip in enumerate(pkg.clips):
            sid = f"{item_id}-short{i + 1}"
            sdir = out_root / sid
            sdir.mkdir(parents=True, exist_ok=True)
            try:
                path = longform.render_short(pkg, i, plan.look, cfg, sdir, long.scene_parts if long else None,
                                             offline=offline,
                                             log=log)
            except Exception as e:  # one bad clip shouldn't lose the long video
                log(f"   Short {i + 1} failed: {e}")
                continue
            try:  # Instagram Reel cover; without one Instagram picks a random frame
                from .thumbnail import render_cover
                render_cover(clip.hook_line, plan.look, sdir / "cover.jpg",
                             ticker=pkg.fingerprint.ticker, brand=cfg["channel"]["name"])
            except Exception as e:  # noqa: BLE001  a missing cover shouldn't lose the Short
                log(f"   Short {i + 1} cover failed: {e}")
            from .video import probe_duration
            smeta = {**meta, "format": "short", "title": _short_title(clip.hook_line, pkg),
                     "description": with_photo_credits(short_description(pkg, clip.hook_line, disclaimer,
                                                                         constant, standalone=short_only), sdir),
                     "hashtags": video_tags(pkg, constant, 7) + ["shorts"], "instagram": True,
                     "instagram_caption": with_tags(pkg.publishing.instagram_caption, video_tags(pkg, constant, 8)),
                     "duration_seconds": round(probe_duration(path), 2),
                     "parent": None if short_only else item_id, "item_id": sid,
                     "chapters": [], "clip": clip.model_dump()}
            (sdir / "metadata.json").write_text(json.dumps(smeta, indent=2), encoding="utf-8")
            short_ids.append(sid)

    log("4/4 Queueing for review and updating the log...")
    queue_dir = cfg.get("review_queue_dir")
    if queue_dir and not offline:
        for d in ([] if short_only else [item_id]) + short_ids:
            enqueue(out_root / d, Path(queue_dir), pkg)
    if not offline:
        entry = rules.log_entry(pkg, plan, item_id)
        if plan.backtest:
            entry["backtest_id"] = plan.backtest["id"]
        entry["shorts"] = short_ids
        vlog = rules.load_log()
        vlog.append(entry)
        rules.save_log(vlog)
    long_txt = f"({long.duration:.0f}s) + " if long else "(Shorts day, no long video) "
    log(f"Done: {out_dir}  {long_txt}{len(short_ids)} Short(s) - {STATUS}")
    return out_dir


def _short_title(hook: str, pkg: VideoPackage) -> str:
    t = hook.strip().rstrip(".")
    return (t if len(t) <= 90 else t[:87] + "...") + " #shorts"


def enqueue(out_dir: Path, queue_dir: Path, pkg: VideoPackage) -> Path:
    meta = json.loads((out_dir / "metadata.json").read_text(encoding="utf-8"))
    dest = queue_dir / out_dir.name
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy2(out_dir / "video.mp4", dest / "video.mp4")
    has_thumb = (out_dir / "thumbnail.jpg").exists()
    if has_thumb:
        shutil.copy2(out_dir / "thumbnail.jpg", dest / "thumbnail.jpg")
    item = {
        "title": meta["title"], "description": meta["description"],
        "script": " ".join(pkg.narration_parts()) if meta["format"] == "long" else meta.get("clip", {}).get("hook_line", ""),
        "tags": meta["hashtags"], "topic": "finance", "playlist": meta["playlist"], "format": meta["format"],
        "contains_synthetic_media": True, "review_label": STATUS, "parent": meta.get("parent"),
        "pinned_comment": meta.get("pinned_comment"), "sources": [], "status": "pending",
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    }
    if has_thumb:
        item["thumbnail"] = "thumbnail.jpg"  # the scheduler sets it as the YouTube thumbnail
    (dest / "item.json").write_text(json.dumps(item, indent=2), encoding="utf-8")
    return dest


def sync_log_video_ids(queue_dir: Path) -> int:
    """After uploads: copy YouTube video ids into the log (for analytics). Returns entries updated."""
    vlog = rules.load_log()
    by_id = {e.get("id"): e for e in vlog}
    n = 0
    for item in Path(queue_dir).glob("*/item.json"):
        data = json.loads(item.read_text(encoding="utf-8"))
        e = by_id.get(item.parent.name)
        if e and data.get("video_id") and e.get("video_id") != data["video_id"]:
            e["video_id"] = data["video_id"]
            n += 1
    if n:
        rules.save_log(vlog)
    return n
