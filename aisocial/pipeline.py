"""Run the whole thing: pick topic -> script -> voice -> footage -> video -> review package."""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from typing import Any

from . import captions, footage, motion, script, video, voice
from .topics import Pick, Planner, pick_next


def drop_repeated_sentences(text: str, already: str) -> str:
    """Remove sentences of `text` that also appear in `already` (case/spacing ignored)."""
    norm = lambda x: re.sub(r"\W+", " ", x).strip().lower()  # noqa: E731
    seen = {norm(x) for x in re.split(r"(?<=[.!?])\s+", already) if norm(x)}
    kept = [x for x in re.split(r"(?<=[.!?])\s+", text.strip()) if norm(x) not in seen]
    return " ".join(kept)


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:50] or "video"


def make_video(cfg: dict[str, Any], offline: bool = False, topic: str | None = None,
               playlist: str | None = None, script_file: str | None = None, log=print,
               planner: Planner | None = None) -> Path:
    """offline: canned script, silent voice, no network. script_file: skip the LLM step.
    planner: shared across a run so trend discovery runs once; made here if not given."""
    import os

    fmt = cfg["_format"]
    if script_file:
        vs = script.load_script(script_file)
        meta_in = _sidecar(script_file)
        pick = Pick(topic=meta_in.get("topic") or topic or "trading",
                    playlist=meta_in.get("playlist") or playlist or "", idea=meta_in.get("idea"))
    elif offline or playlist:
        pick = pick_next(cfg, topic=topic, playlist=playlist)
    else:
        planner = planner or Planner(cfg, topic=topic, log=log)
        pick = planner.next()
    log(f"Topic: {pick.topic} | Playlist: {pick.playlist} | Idea: {pick.idea or '(new)'} "
        f"| From: {pick.source}" + (f"\n   Why now: {pick.angle}" if pick.angle else ""))

    log("1/5 Writing script...")
    if not script_file:
        vs = script.sample_script(pick) if offline else script.write_script(pick, cfg)
    disclaimer = cfg["channel"].get("disclaimer", {}).get(pick.topic, "")

    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = Path(cfg.get("output_dir", "output")) / f"{stamp}-{slugify(vs.title)}"
    work = out_dir / "work"
    work.mkdir(parents=True, exist_ok=True)
    (out_dir / "script.json").write_text(vs.model_dump_json(indent=2))

    log("2/5 Recording voiceover...")
    narration = vs.full_narration()
    audio, words = (voice.offline_voice(narration, work) if offline
                    else voice.synthesize(narration, work, cfg))
    duration = video.probe_duration(audio)

    style = cfg.get("styles", {}).get(pick.topic, "motion")
    if style == "footage" and (offline or not os.environ.get("PEXELS_API_KEY")):
        log("   No PEXELS_API_KEY (or offline): using motion graphics instead of stock footage.")
        style = "motion"
    log("3/5 Building captions...")
    chunks = captions.chunk_words(words, cfg["captions"].get("words_per_caption", 3))
    captions.write_srt(chunks, out_dir / "captions.srt")
    ass = work / "captions.ass"
    captions.write_ass(chunks, ass, cfg, fmt["width"], fmt["height"], style)

    counts = [len(s.narration.split()) for s in vs.scenes]
    counts[0] += len(vs.hook.split())
    counts[-1] += len(vs.call_to_action.split())
    spans = video.scene_spans(counts, words, duration)
    credits: list[dict] = []
    joined = work / "joined.mp4"
    if style in ("motion", "sketch"):
        log(f"4/5 Drawing {style} visuals...")
        motion.render_scenes(vs.scenes, spans, joined, style, fmt["width"], fmt["height"],
                             watermark=cfg["channel"].get("watermark", ""), look=channel_look(cfg, style))
    else:
        log("4/5 Getting stock footage...")
        cache = Path("cache/pexels")
        segments, used = [], set()
        for i, (scene, secs) in enumerate(zip(vs.scenes, spans)):
            clip, credit = footage.fetch_clip(scene.footage_query, cache, cfg, used)
            used.add(credit["id"])
            credits.append(credit)
            seg = work / f"seg_{i:02}.mp4"
            video.render_segment(clip, secs, seg, fmt["width"], fmt["height"])
            segments.append(seg)
        video.concat(segments, joined, work)

    log("5/5 Assembling video...")
    final = out_dir / "video.mp4"
    video.finish(joined, audio, ass, final, work)

    description = vs.description
    if disclaimer:  # the script often says part of it already; don't repeat it
        description = drop_repeated_sentences(description, disclaimer) + f"\n\n{disclaimer}"
    if credits:
        description += "\n\nFootage: Pexels (" + ", ".join(sorted({c["author"] for c in credits})) + ")"
    hashtags = with_constant_tags(vs.hashtags, cfg.get("constant_tags") or [])
    if hashtags:  # YouTube shows the first three above the title and makes them searchable
        description += "\n\n" + " ".join("#" + t for t in hashtags)
    meta = {
        "status": "pending_review",
        "created": dt.datetime.now().isoformat(timespec="seconds"),
        "channel": cfg["channel"]["name"],
        "format": cfg["channel"]["format"],
        "topic": pick.topic,
        "playlist": pick.playlist,
        "idea": pick.idea,
        "topic_source": pick.source,
        "trend": pick.angle,
        "title": vs.title,
        "description": description,
        "hashtags": hashtags,
        "keywords": vs.keywords,
        "duration_seconds": round(video.probe_duration(final), 2),
        "style": style,
        "voice": cfg["voice"].get("provider"),
        "script_source": "file" if script_file else ("sample" if offline else "claude-api"),
        "footage_credits": credits,
        "offline_test": offline,
    }
    (out_dir / "metadata.json").write_text(json.dumps(meta, indent=2))
    if not offline:
        from .topics import record_idea
        record_idea(cfg, {"date": meta["created"][:10], "playlist": pick.playlist,
                          "idea": pick.idea, "title": vs.title})
    if planner is not None and not offline and not script_file:
        planner.record(pick, vs.title)
    queue_dir = cfg.get("review_queue_dir")
    if queue_dir and not offline:
        item = enqueue_for_review(out_dir, meta, vs.full_narration(), Path(queue_dir))
        log(f"Added to review queue: {item}")
    log(f"Done: {final}  ({meta['duration_seconds']}s) - review, then run: "
        f"python -m aisocial approve {out_dir}")
    return out_dir


def channel_look(cfg: dict[str, Any], style: str) -> dict | None:
    """A channel's fixed look (channel.look: background + palette) for motion videos, else the default."""
    look = (cfg.get("channel") or {}).get("look")
    if not look or style != "motion":
        return None
    from .looks import theme
    return theme(look["background"], look["palette"])


def with_constant_tags(tags: list[str], constant: list[str], limit: int = 10) -> list[str]:
    """The script's own tags, then the channel's constant tags (always kept). No duplicates."""
    if not constant:
        return list(tags)
    clean = lambda t: re.sub(r"[^A-Za-z0-9]", "", str(t))  # noqa: E731
    const = [clean(t) for t in constant if clean(t)]
    seen = {t.lower() for t in const}
    own = []
    for t in tags:
        c = clean(t)
        if c and c.lower() not in seen:
            seen.add(c.lower())
            own.append(c)
    return own[: max(limit - len(const), 0)] + const


def _sidecar(script_file: str) -> dict:
    """Optional topic/playlist/idea stored next to a hand-written script (key "_meta")."""
    try:
        return json.loads(Path(script_file).read_text(encoding="utf-8")).get("_meta", {})
    except (OSError, json.JSONDecodeError, AttributeError):
        return {}


def enqueue_for_review(out_dir: Path, meta: dict, narration: str, queue_dir: Path) -> Path:
    """Hand the video to the review queue app (data/queue/<id>/video.mp4 + item.json)."""
    import shutil

    item_id = out_dir.name  # already letters, digits and dashes
    dest = queue_dir / item_id
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy2(out_dir / "video.mp4", dest / "video.mp4")
    item = {
        "title": meta["title"],
        "description": meta["description"],
        "script": narration,
        # YouTube tags: search phrases first, then the hashtags as words.
        "tags": list(dict.fromkeys([*meta.get("keywords", []), *meta["hashtags"]])),
        "hashtags": meta["hashtags"],
        "topic": meta["topic"],
        "playlist": meta["playlist"],
        "format": meta["format"],
        # Research/fact-check step isn't built yet, so no sources: the review
        # queue will flag trading/health items for a manual check.
        "sources": meta.get("sources", []),
        "status": "pending",
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    }
    (dest / "item.json").write_text(json.dumps(item, indent=2))
    return dest


def list_pending(cfg: dict[str, Any]) -> list[tuple[Path, dict]]:
    out = []
    for meta_path in sorted(Path(cfg.get("output_dir", "output")).glob("*/metadata.json")):
        meta = json.loads(meta_path.read_text())
        if meta.get("status") == "pending_review":
            out.append((meta_path.parent, meta))
    return out


def set_status(out_dir: Path, status: str, note: str | None = None) -> None:
    meta_path = Path(out_dir) / "metadata.json"
    meta = json.loads(meta_path.read_text())
    meta["status"] = status
    meta["reviewed"] = dt.datetime.now().isoformat(timespec="seconds")
    if note:
        meta["review_note"] = note
    meta_path.write_text(json.dumps(meta, indent=2))
