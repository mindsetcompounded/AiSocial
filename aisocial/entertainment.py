"""Tamil entertainment channel (config/channels/tamil.yaml): Shorts from a script file.

For now this renders hand-written or reviewed scripts (samples/tamil/*.json); the daily writer and
trend sources come later. Each script goes through check_script, the channel's legal guard rails,
before anything is rendered: a script that breaks a rule is refused, not "fixed".

    python -m aisocial --channel tamil ent samples/tamil/*.json [--offline]
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from .health import HScene, render


class Source(BaseModel):
    name: str = Field(description="Who reported it, e.g. 'Sacnilk' or 'Neelam Productions (official)'.")
    url: str = ""


class EntScript(BaseModel):
    format: Literal["SHORT"] = "SHORT"
    kind: Literal["hype", "box_office", "serial", "announcement", "report"] = Field(
        description="hype/box_office/serial/announcement: facts from named sources. report: a rumor, "
                    "always spoken as 'reports say' with the outlet named.")
    title: str = Field(description="<= 60 characters, Tamil with film names as people search for them.")
    hook: str
    scenes: list[HScene]
    call_to_action: str
    description: str
    hashtags: list[str] = Field(default_factory=list)
    sources: list[Source] = Field(description="Every fact traces to one of these. At least one.")

    def spoken(self) -> str:
        return " ".join([self.hook] + [s.voiceover for s in self.scenes] + [self.call_to_action])


# Legal guard rails (Andy 2026-12-12: "shouldn't get into legal issues"). Topics that bring
# defamation and privacy cases: never in a script, as fact or as rumor. Tamil and English words.
OFF_LIMITS = {
    "private life": r"divorce|affair|dating|relationship|breakup|pregnan|marriage|wedding|girlfriend|boyfriend|"
                    r"விவாகரத்து|காதலி|காதலன்|கர்ப்ப|திருமண|கள்ளக்|டேட்டிங்",
    "health": r"hospital|illness|cancer|surgery|rehab|மருத்துவமனை|நோய்|அறுவை|உடல்நலக்",
    "crime or courts": r"arrest|police|case filed|court|fraud|scam|cheat|harass|லஞ்ச|கைது|காவல்|வழக்கு|நீதிமன்ற|மோசடி|ஏமாற்",
    "money troubles": r"debt|bankrupt|tax raid|கடன்|வருமான வரி சோதனை",
    "caste, religion or politics": r"caste|religion|சாதி|மதம்|கட்சி|தேர்தல்",
    "insults": r"flop star|ugly|fat|loser|அசிங்க|குண்டு|மொக்கை",
}
# A rumor must be framed as a report, with who reported it
REPORT_WORDS = r"செய்திகள்|தகவல்கள்|கூறப்படுகிறது|சொல்கின்றன|தெரிவிக்கின்றன|படி|reports?|according"


def check_script(s: EntScript) -> list[str]:
    """Problems that stop the script from being made. Empty list = OK."""
    problems = []
    text = " ".join([s.title, s.spoken(), s.description] +
                    [f"{sc.on_screen_text} {sc.visual.headline} {' '.join(sc.visual.items)}" for sc in s.scenes])
    for what, pat in OFF_LIMITS.items():
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            problems.append(f"off-limits ({what}): {m.group(0)!r}")
    if not s.sources:
        problems.append("no sources: every fact needs a named source")
    if s.kind == "report" and not re.search(REPORT_WORDS, s.spoken(), re.IGNORECASE):
        problems.append("rumor not framed as a report: say 'reports say' and who reported it")
    if any(sc.visual.kind == "footage" for sc in s.scenes):
        problems.append("footage scene: this channel uses no film clips or stills")
    return problems


def description(s: EntScript, tx: dict, tags: list[str]) -> str:
    src = "\n".join(f"- {x.name}" + (f": {x.url}" if x.url else "") for x in s.sources)
    hashtags = " ".join("#" + t.lstrip("#") for t in tags)
    return f"{tx['disclaimer_screen']}\n\n{s.description}\n\nஆதாரங்கள் / Sources:\n{src}\n\n{hashtags}"


def make_from_file(cfg: dict, path: Path, offline: bool = False, log=print) -> Path:
    from .health import channel_texts
    from .pipeline import with_constant_tags

    s = EntScript.model_validate_json(path.read_text(encoding="utf-8"))
    problems = check_script(s)
    if problems:
        raise SystemExit(f"{path.name} refused:\n  " + "\n  ".join(problems))
    out = Path(cfg.get("output_dir", "output/tamil")) / path.stem
    out.mkdir(parents=True, exist_ok=True)
    log(f"{path.name}: {s.title}")
    info = render(s, cfg, out, offline=offline, log=log)
    tags = with_constant_tags(s.hashtags, cfg.get("constant_tags") or [])
    meta = {"title": s.title, "description": description(s, channel_texts(cfg), tags), "tags": tags,
            "format": "short", "kind": s.kind, "duration": info["duration"],
            "sources": [x.model_dump() for x in s.sources], "narration": s.spoken()}
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"   done: {out / 'video.mp4'} ({info['duration']:.1f} s)")
    return out


def run(cfg: dict, files: list[str], offline: bool = False) -> int:
    for f in files:
        make_from_file(cfg, Path(f), offline=offline)
    return 0
