"""Load the director settings. The real file is private: the brief's internal rules are
confidential and the repo is public. See config/director.example.yaml."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

from .config import ROOT

PRIVATE = ROOT / "config" / "private" / "director.yaml"
EXAMPLE = ROOT / "config" / "director.example.yaml"


def load_settings(path: str | Path | None = None) -> dict[str, Any]:
    if path:
        text, source = Path(path).read_text(encoding="utf-8"), str(path)
    elif os.environ.get("DIRECTOR_SETTINGS", "").strip():
        text, source = os.environ["DIRECTOR_SETTINGS"], "DIRECTOR_SETTINGS secret"
    elif PRIVATE.exists():
        text, source = PRIVATE.read_text(encoding="utf-8"), str(PRIVATE)
    else:
        text, source = EXAMPLE.read_text(encoding="utf-8"), "example settings"
    data = yaml.safe_load(text) or {}
    data["_source"] = source
    return data


def is_example(settings: dict) -> bool:
    return settings.get("_source") == "example settings"
