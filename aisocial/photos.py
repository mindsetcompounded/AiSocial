"""Topic photos behind the scenes (Andy 2026-12-13): real photos from the web that match what the
narrator is saying, switching every ~2.5 seconds with a slow zoom, behind the graphics and captions.

Free-licence sources only, never random search-engine images:
  - Pexels (PEXELS_API_KEY, already used for health footage): free to use, no attribution needed
  - Pixabay (PIXABAY_API_KEY, optional): free to use, no attribution needed
  - Wikimedia Commons (no key): only public domain, CC0, CC BY and CC BY-SA files, credited in
    the description as their licence asks

Each scene gets 2-3 photos (fewer for short scenes), never the same photo twice in one video.
Photos are tinted with the channel's colours (navy for Mindset Compounded, mint for Health
Compounded) so the white/gold or teal graphics and the captions stay readable on top.
"""
from __future__ import annotations

import io
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import requests
from PIL import Image, ImageFilter

UA = "AiSocial/1.0 (https://github.com/mindsetcompounded/aisocial)"
PEXELS = "https://api.pexels.com/v1/search"
PIXABAY = "https://pixabay.com/api/"
COMMONS = "https://commons.wikimedia.org/w/api.php"
# Commons files we may use without asking: public domain, CC0, CC BY, CC BY-SA (no NC/ND)
NOT_PHOTO = re.compile(r"painting|print|engraving|etching|lithograph|manuscript|letter|drawing|illustration|"
                       r"map|document|scan|book|newspaper|poster|logo|diagram|chart|sculpture|museum|"
                       r"artwork|portrait|coin|stamp|text|screenshot|x-ray|surgery|wound|nude", re.I)
OK_LICENCE = re.compile(r"^(cc0|public domain|pd\b|pd-|cc[- ]by(-sa)?[- ]\d)", re.I)

DEFAULTS: dict[str, Any] = {
    "enabled": True,
    "formats": ["short", "long"],
    "providers": ["pexels", "pixabay"],  # "wikimedia" is opt-in: its search is often off-topic
    "seconds_per_photo": 2.5,   # a new photo about every 2-3 seconds while the narrator talks
    "max_per_scene": 3,
    "story_scenes": False,      # story scenes keep their full cartoon (the 2D look Andy picked)
    "tint": 0.58,               # how much of the channel colour lies over a photo on dark looks
    "tint_light": 0.74,         # on light looks (Health's mint), so the deep teal text reads
    "story_tint": 0.34,         # professional look: photo scenes, where the photo is the picture
    "fade": 0.35,               # crossfade between photos, seconds
    "zoom": 0.08,               # slow push-in over each photo (8%)
    "fallback_query": "",       # used when a scene has no photo query and its words give none
    "cache_dir": "cache/photos",
}

STOP = set("""a an and are as at be but by for from has have how i if in into is it its of on or our so
than that the their them then there these they this to was we what when where which who why will with
you your yours not no do does did just more most very can could would should about over after before
up down out off again here all any each few other some such only own same too s t don now day days
year years one two three four five six seven eight nine ten percent""".split())


def settings(cfg: dict, fmt: str) -> dict | None:
    """The photo settings for this format ('short' | 'long'), or None when photos are off."""
    p = {**DEFAULTS, **((cfg or {}).get("photos") or {})}
    if not p.get("enabled") or fmt not in p.get("formats", []):
        return None
    return p


@dataclass
class Photo:
    path: Path
    source: str            # pexels | pixabay | wikimedia
    id: str
    url: str               # the photo's page
    author: str = ""
    licence: str = ""

    def credit(self) -> dict:
        return {"source": self.source, "id": self.id, "url": self.url, "author": self.author,
                "licence": self.licence}


@dataclass
class Finder:
    """Searches the free sources in order and downloads photos into a cache, never one twice."""
    cfg: dict
    orientation: str                        # portrait | landscape
    log: Callable[[str], None] = print
    used: set[str] = field(default_factory=set)
    credits: list[dict] = field(default_factory=list)
    _warned: set[str] = field(default_factory=set)

    def find(self, query: str, n: int) -> list[Photo]:
        out: list[Photo] = []
        if not query.strip() or n <= 0:
            return out
        for name in self.cfg.get("providers", DEFAULTS["providers"]):
            if len(out) >= n:
                break
            search = PROVIDERS.get(name)
            if not search:
                continue
            try:
                hits = search(query, self.orientation)
            except Exception as e:  # noqa: BLE001  one source down shouldn't stop the video
                if name not in self._warned:
                    self._warned.add(name)
                    self.log(f"   photos: {name} search failed ({str(e)[:120]})")
                continue
            for hit in rank(hits, query):
                if len(out) >= n:
                    break
                key = f"{hit['source']}:{hit['id']}"
                if key in self.used:
                    continue
                try:
                    photo = self._download(hit)
                except Exception:  # noqa: BLE001  try the next hit
                    continue
                self.used.add(key)
                self.credits.append(photo.credit())
                out.append(photo)
        return out

    def _download(self, hit: dict) -> Photo:
        cache = Path(self.cfg.get("cache_dir", DEFAULTS["cache_dir"]))
        cache.mkdir(parents=True, exist_ok=True)
        name = re.sub(r"[^\w-]", "_", f"{hit['source']}_{hit['id']}")[:80]
        path = cache / f"{name}.jpg"
        if not path.exists():
            r = requests.get(hit["image"], headers={"User-Agent": UA}, timeout=60)
            r.raise_for_status()
            img = Image.open(io.BytesIO(r.content)).convert("RGB")
            if min(img.size) < 500:
                raise ValueError("too small")
            img.thumbnail((2400, 2400))
            img.save(path, quality=90)
        return Photo(path, hit["source"], str(hit["id"]), hit.get("page", ""), hit.get("author", ""),
                     hit.get("licence", ""))


# ---------- sources ----------

def search_pexels(query: str, orientation: str) -> list[dict]:
    key = os.environ.get("PEXELS_API_KEY")
    if not key:
        return []
    r = requests.get(PEXELS, headers={"Authorization": key, "User-Agent": UA}, timeout=30,
                     params={"query": query, "orientation": orientation, "per_page": 30})
    r.raise_for_status()
    return parse_pexels(r.json())


def parse_pexels(data: dict) -> list[dict]:
    out = []
    for p in data.get("photos", []):
        src = p.get("src") or {}
        img = src.get("large2x") or src.get("original") or src.get("large")
        if img:
            out.append({"source": "pexels", "id": p["id"], "image": img, "page": p.get("url", ""),
                        "author": p.get("photographer", ""), "licence": "Pexels License",
                        "words": p.get("alt", "")})
    return out


def search_pixabay(query: str, orientation: str) -> list[dict]:
    key = os.environ.get("PIXABAY_API_KEY")
    if not key:
        return []
    r = requests.get(PIXABAY, timeout=30, headers={"User-Agent": UA},
                     params={"key": key, "q": query[:100], "image_type": "photo", "safesearch": "true",
                             "orientation": "vertical" if orientation == "portrait" else "horizontal",
                             "per_page": 40})
    r.raise_for_status()
    return parse_pixabay(r.json())


def parse_pixabay(data: dict) -> list[dict]:
    out = []
    for p in data.get("hits", []):
        img = p.get("largeImageURL") or p.get("webformatURL")
        if img:
            out.append({"source": "pixabay", "id": p["id"], "image": img, "page": p.get("pageURL", ""),
                        "author": p.get("user", ""), "licence": "Pixabay Content License",
                        "words": p.get("tags", "")})
    return out


def search_wikimedia(query: str, orientation: str) -> list[dict]:
    r = requests.get(COMMONS, headers={"User-Agent": UA}, timeout=30, params={
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
        "gsrsearch": f"{query} filetype:bitmap filemime:image/jpeg -painting -engraving -drawing", "gsrlimit": 20, "prop": "imageinfo",
        "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 1600})
    r.raise_for_status()
    return parse_wikimedia(r.json(), orientation)


def _plain(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", html or "")).strip()


def parse_wikimedia(data: dict, orientation: str) -> list[dict]:
    pages = sorted((data.get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 0))
    out = []
    for p in pages:
        info = (p.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata") or {}
        lic = _plain((meta.get("LicenseShortName") or {}).get("value", ""))
        if info.get("mime") != "image/jpeg" or not OK_LICENCE.match(lic):
            continue  # photos only (no diagrams/logos), and only licences we may reuse
        cats = _plain((meta.get("Categories") or {}).get("value", "")).lower()
        artist = _plain((meta.get("Artist") or {}).get("value", ""))
        when = re.search(r"\b(1[5-9]\d\d|20\d\d)\b", _plain((meta.get("DateTimeOriginal") or {}).get("value", "")))
        if (NOT_PHOTO.search(cats) or re.search(r"\b1[5-9]\d\d\s*[-\u2013]\s*1[5-9]\d\d\b", artist)
                or (when and int(when.group(1)) < 1990)):
            continue  # old artworks, prints, letters, maps, diagrams: not the modern photos we want
        w, h = info.get("width", 0), info.get("height", 0)
        if min(w, h) < 900 or (orientation == "portrait" and w > 2.2 * h):
            continue
        out.append({"source": "wikimedia", "id": p.get("pageid"), "image": info.get("thumburl") or info.get("url"),
                    "page": info.get("descriptionurl", ""), "licence": lic,
                    "author": _plain((meta.get("Artist") or {}).get("value", ""))[:80]})
    return out


PROVIDERS = {"pexels": search_pexels, "pixabay": search_pixabay, "wikimedia": search_wikimedia}


def _stem(w: str) -> str:
    w = w.lower()
    for suf in ("ing", "es", "s"):
        if len(w) > 4 and w.endswith(suf):
            return w[: -len(suf)]
    return w


def match(hit: dict, query: str) -> int:
    """How many of the query's words the photo's own tags/description carry (Andy 2026-12-13: keep
    the pictures close to what is being said)."""
    want = {_stem(w) for w in re.findall(r"[A-Za-z]+", query) if w.lower() not in STOP and len(w) > 2}
    have = {_stem(w) for w in re.findall(r"[A-Za-z]+", hit.get("words", ""))}
    return len(want & have)


def rank(hits: list[dict], query: str) -> list[dict]:
    """Best-matching photos first; the source's own order breaks ties. With 3+ query words, photos
    that match none of them are dropped."""
    nwords = len([w for w in re.findall(r"[A-Za-z]+", query) if w.lower() not in STOP and len(w) > 2])
    scored = [(match(h, query), i, h) for i, h in enumerate(hits)]
    if nwords >= 2:
        scored = [x for x in scored if x[0] > 0 or not x[2].get("words")]
    return [h for _, _, h in sorted(scored, key=lambda x: (-x[0], x[1]))]


def simpler(query: str) -> list[str]:
    """Shorter searches to try when a specific one finds too little: the last two content words
    (usually the subject: 'trader placing order computer' -> 'order computer'), then the first two."""
    words = [w for w in query.split() if w.lower() not in STOP]
    out = []
    for q in (" ".join(words[-2:]), " ".join(words[:2])):
        if q and q != query and q not in out and len(words) > 2:
            out.append(q)
    return out


# ---------- what to search for ----------

def query_for(scene: Any, fallback: str = "") -> str:
    """The scene's photo search: the writer's photo_query, else key words from what is on screen
    and said, else the channel's fallback."""
    q = (getattr(scene, "photo_query", "") or getattr(scene, "footage_query", "") or "").strip()
    if q:
        return q
    v = getattr(scene, "visual", None)
    text = " ".join(x for x in [getattr(v, "headline", "") if v else "", getattr(scene, "on_screen_text", "") or ""]
                    if x)
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z'-]+", text) if w.lower() not in STOP and len(w) > 2]
    return " ".join(words[:4]) or fallback


def count_for(seconds: float, p: dict) -> int:
    per = float(p.get("seconds_per_photo", 2.5))
    return max(1, min(int(p.get("max_per_scene", 3)), round(seconds / per)))


# ---------- drawing ----------

class Backdrop:
    """Photos for one scene: each fills the frame (cover fit), tinted with the look's colours,
    with a slow alternating push-in, and a short crossfade to the next one."""

    def __init__(self, paths: list[Path], W: int, H: int, look: dict, p: dict | None = None):
        p = {**DEFAULTS, **(p or {})}
        self.W, self.H = W, H
        self.zoom = float(p["zoom"])
        self.fade = float(p["fade"])
        light = look.get("surface") == "light"
        tint = float(p["tint_light"] if light else p["tint"])
        self.images = [self._prepare(Path(x), look, tint, light) for x in paths]

    def _prepare(self, path: Path, look: dict, tint: float, light: bool) -> Image.Image:
        """Cover-fit with room to zoom, then the channel tint: a top-to-bottom wash in the look's
        background colours, a little stronger behind the headline (top) and the captions (lower
        middle) than in between, so the photo reads in the middle of the frame."""
        W, H = self.W, self.H
        img = Image.open(path).convert("RGB")
        k = max(W / img.width, H / img.height) * (1 + self.zoom) * 1.01
        img = img.resize((max(W, math.ceil(img.width * k)), max(H, math.ceil(img.height * k))), Image.LANCZOS)
        if light:  # light looks: soften detail so it never fights the dark text
            img = img.filter(ImageFilter.GaussianBlur(1.2))
        top, bot = look["bg_top"], look["bg_bottom"]
        grad = Image.new("RGB", (1, 256))
        mask = Image.new("L", (1, 256))
        for y in range(256):
            f = y / 255
            grad.putpixel((0, y), tuple(int(a + (b - a) * f) for a, b in zip(top, bot)))
            bump = 0.10 * math.exp(-((f - 0.12) / 0.12) ** 2) + 0.12 * math.exp(-((f - 0.68) / 0.10) ** 2)
            mask.putpixel((0, y), int(255 * min(0.95, tint + bump)))
        grad = grad.resize(img.size, Image.BILINEAR)
        mask = mask.resize(img.size, Image.BILINEAR)
        return Image.composite(grad, img, mask)

    def frame(self, t: float, dur: float) -> Image.Image:
        n = len(self.images)
        slot = max(dur, 0.1) / n
        i = min(int(t / slot), n - 1)
        img = self._view(i, (t - i * slot) / slot)
        if i + 1 < n:  # crossfade into the next photo just before its slot starts
            into = (t - ((i + 1) * slot - self.fade)) / self.fade
            if into > 0:
                img = Image.blend(img, self._view(i + 1, 0.0), min(into, 1.0))
        return img

    def _view(self, i: int, k: float) -> Image.Image:
        """Photo i at progress k (0..1) through its slot: push in (even) or pull out (odd)."""
        k = min(max(k, 0.0), 1.0)
        src = self.images[i]
        z = 1 + self.zoom * (k if i % 2 == 0 else 1 - k)
        bw = min(src.width, src.height * self.W / self.H)  # the biggest frame-shaped box
        cw, ch = bw / z, bw / z * self.H / self.W
        side = (0, 0.6, -0.6)[i % 3]  # some photos drift sideways as they zoom
        x0 = (src.width - cw) / 2 + (k - 0.5) * (bw - cw + (src.width - bw)) * side
        x0 = min(max(x0, 0), src.width - cw)
        y0 = (src.height - ch) / 2
        return src.resize((self.W, self.H), Image.BILINEAR, box=(x0, y0, x0 + cw, y0 + ch))


def fetch_scene_photos(finder: Finder, scenes: list[tuple[Any, Any, float]], p: dict,
                       fallback: str = "") -> dict[Any, list[Path]]:
    """scenes: (key, scene, seconds). Returns key -> photo paths (missing keys get no photos)."""
    out: dict[Any, list[Path]] = {}
    for key, scene, secs in scenes:
        q = query_for(scene, fallback)
        n = count_for(secs, p)
        got = finder.find(q, n)
        for q2 in simpler(q):  # too specific: a shorter search on the same subject
            if len(got) >= n:
                break
            got += finder.find(q2, n - len(got))
        if not got and fallback and q != fallback:  # nothing at all: the channel's theme, one photo
            got = finder.find(fallback, 1)
        if got:
            out[key] = [g.path for g in got]
        finder.log(f"   photos: scene {key}: {len(got)}/{n} for {q!r}")
    return out


def credit_line(credits: list[dict]) -> str:
    """One description line: where the photos came from, with the attribution Commons licences need."""
    if not credits:
        return ""
    srcs = []
    for name, label in (("pexels", "Pexels"), ("pixabay", "Pixabay")):
        if any(c["source"] == name for c in credits):
            srcs.append(label)
    commons = [c for c in credits if c["source"] == "wikimedia"]
    if commons:
        seen, parts = set(), []
        for c in commons:
            k = (c["author"], c["licence"])
            if k not in seen:
                seen.add(k)
                parts.append(f"{c['author'] or 'unknown'} ({c['licence']})")
        srcs.append("Wikimedia Commons: " + "; ".join(parts))
    return "Photos: " + ", ".join(srcs)



def attach(renderer: Any, scenes: list[tuple[Any, Any, float]], cfg: dict, fmt: str, out_dir: Path,
           offline: bool = False, log: Callable[[str], None] = print) -> list[dict]:
    """Find photos for (scene index, scene, seconds) and put them behind those scenes in `renderer`
    (a motion.Renderer). Story scenes are skipped unless photos.story_scenes is on. Writes the
    credits to out_dir/photos.json (read by credits_for) and returns them."""
    p = settings(cfg, fmt)
    if p is None or offline:
        return []
    pro = bool(getattr(renderer, "pro", False))  # professional look: story scenes ARE photo scenes
    keep = [(k, s, secs) for k, s, secs in scenes
            if pro or p.get("story_scenes") or getattr(getattr(s, "visual", None), "kind", "") != "story"]
    finder = Finder(p, "portrait" if renderer.H > renderer.W else "landscape", log=log)
    found = fetch_scene_photos(finder, keep, p, p.get("fallback_query", ""))
    for k, paths in found.items():
        try:
            story = getattr(getattr(dict((a, b) for a, b, _ in keep).get(k), "visual", None), "kind", "") == "story"
            bp = {**p, "tint": p.get("story_tint", 0.34)} if pro and story else p  # the photo is the hero
            if getattr(getattr(dict((a, b) for a, b, _ in keep).get(k), "visual", None), "kind", "") == "hook":
                from .hook import photo_settings
                bp = photo_settings(p, cfg)  # a Short's first frame: the photo comes through brighter
            renderer.photos[k] = Backdrop(paths, renderer.W, renderer.H, renderer.t, bp)
        except Exception as e:  # noqa: BLE001  a broken file: that scene keeps its plain background
            log(f"   photos: scene {k}: {e}")
    write_credits(out_dir, finder.credits)
    return finder.credits


def write_credits(out_dir: Path, credits: list[dict]) -> None:
    import json
    if credits:
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        (Path(out_dir) / "photos.json").write_text(json.dumps(credits, indent=2), encoding="utf-8")


def credits_for(out_dir: Path) -> list[dict]:
    import json
    f = Path(out_dir) / "photos.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else []
