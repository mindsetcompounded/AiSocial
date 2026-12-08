"""Turn a video's item.json / metadata.json into an Instagram caption."""
from __future__ import annotations

import re

MAX_CAPTION = 2200  # Instagram's limit
MAX_HASHTAGS_IG = 5  # Instagram allows at most 5 hashtags per post (since Dec 2025)


def _tag(t: str) -> str:
    return "#" + re.sub(r"[^\w]", "", str(t).lstrip("#")).lower()


def build_caption(item: dict, cfg: dict) -> str:
    if item.get("instagram_caption"):  # written for Instagram already (hook, short lines, hashtags)
        body = item["instagram_caption"].strip()
        footer = (cfg.get("caption_footer") or "").strip()
        if footer and not re.search(r"\b(advice|educational)\b", body, re.I):
            body += "\n\n" + footer
        for t in cfg.get("extra_hashtags", []):
            if _tag(t) not in body.lower():
                body += " " + _tag(t)
        return body[:MAX_CAPTION]
    title = (item.get("title") or "").strip()
    desc = (item.get("description") or "").strip()
    # YouTube descriptions sometimes carry their own hashtag lines; keep the prose only.
    desc = "\n".join(l for l in desc.splitlines() if not l.strip().startswith("#")).strip()

    tags: list[str] = []
    for t in [*(item.get("hashtags") or item.get("tags") or []), *cfg.get("extra_hashtags", [])]:
        tag = _tag(t)
        if len(tag) > 1 and tag not in tags and tag != "#shorts":  # #shorts is YouTube-only
            tags.append(tag)
    limit = min(int(cfg.get("max_hashtags", 8)), MAX_HASHTAGS_IG)
    if len(tags) > limit:  # keep the brand tag (last) and the first ones
        brand = [_tag(t) for t in cfg.get("extra_hashtags", [])]
        tags = [t for t in tags if t not in brand][: max(limit - len(brand), 0)] + brand[:limit]

    # Drop sentences said twice (e.g. a disclaimer in the script and again appended).
    seen, paras = set(), []
    for para in desc.split("\n\n"):
        kept = []
        for sent in re.split(r"(?<=[.!?])\s+", para.strip()):
            key = re.sub(r"\W+", " ", sent).strip().lower()
            if key and key not in seen:
                seen.add(key)
                kept.append(sent)
        if kept:
            paras.append(" ".join(kept))
    desc = "\n\n".join(paras)
    parts = [p for p in (title, desc) if p]
    footer = (cfg.get("caption_footer") or "").strip()
    if footer and not re.search(r"\b(advice|educational)\b", desc, re.I):
        parts.append(footer)
    body = "\n\n".join(parts)
    hashtags = " ".join(tags)
    room = MAX_CAPTION - (len(hashtags) + 2 if hashtags else 0)
    if len(body) > room:
        body = body[: max(room - 1, 0)].rstrip() + "…"
    return f"{body}\n\n{hashtags}".strip() if hashtags else body
