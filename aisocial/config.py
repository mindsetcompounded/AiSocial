"""Load config/channel.yaml and .env."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config" / "channel.yaml"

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


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    with open(path or DEFAULT_CONFIG, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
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
