"""Load config/channel.yaml and .env.

Mindset Compounded is the parent brand: config/channel.yaml holds its settings, and every other
channel (Health Compounded, future ones) is a child in config/channels/<key>.yaml that lists only
what differs. A child inherits everything else from the parent (accounts, LLM, captions...).
Pick a child with --channel <key> or AISOCIAL_CHANNEL=<key>; no channel = the parent itself.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config" / "channel.yaml"
CHANNELS_DIR = ROOT / "config" / "channels"

FORMATS = {
    "short": {"width": 1080, "height": 1920, "orientation": "portrait"},
    "long": {"width": 1920, "height": 1080, "orientation": "landscape"},
}


def load_env() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:  # optional dependency
        return
    load_dotenv(ROOT / ".env")


# A child that sets these gets exactly its own topics, not the parent's plus its own.
REPLACE_WHOLE = {"topic_mix", "playlists"}


def merge(base: dict, over: dict, top: bool = True) -> dict:
    """Child settings over the parent's: dicts merge key by key, anything else (lists too) replaces."""
    out = dict(base)
    for k, v in over.items():
        deep = isinstance(v, dict) and isinstance(out.get(k), dict) and not (top and k in REPLACE_WHOLE)
        out[k] = merge(out[k], v, top=False) if deep else v
    return out


def channel_keys() -> list[str]:
    return sorted(p.stem for p in CHANNELS_DIR.glob("*.yaml"))


def load_config(path: str | Path | None = None, channel: str | None = None) -> dict[str, Any]:
    with open(path or DEFAULT_CONFIG, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    parent_name = cfg["channel"]["name"]
    channel = channel if channel is not None else os.environ.get("AISOCIAL_CHANNEL", "").strip()
    if channel:
        child = CHANNELS_DIR / f"{channel}.yaml"
        if not child.exists():
            raise ValueError(f"Unknown channel {channel!r}. Known: {', '.join(channel_keys()) or 'none'}")
        with open(child, encoding="utf-8") as f:
            cfg = merge(cfg, yaml.safe_load(f) or {})
        cfg["_parent"] = parent_name
    cfg["_channel_key"] = channel or "main"
    from . import brand
    brand.use_mark(cfg["channel"].get("logo"))
    fmt = cfg["channel"].get("format", "short")
    if fmt not in FORMATS:
        raise ValueError(f"channel.format must be one of {list(FORMATS)}, got {fmt!r}")
    cfg["_format"] = FORMATS[fmt]
    return cfg


def require_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is not set. Copy .env.example to .env and fill it in.")
    return value
