from types import SimpleNamespace

from PIL import Image

from aisocial import photos
from aisocial.looks import theme


def test_settings_follow_config():
    assert photos.settings({}, "short")["seconds_per_photo"] == 2.5
    assert photos.settings({"photos": {"enabled": False}}, "short") is None
    assert photos.settings({"photos": {"formats": ["short"]}}, "long") is None


def test_parse_sources():
    px = photos.parse_pexels({"photos": [{"id": 1, "url": "u", "photographer": "A", "src": {"large2x": "img"}}]})
    assert px == [{"source": "pexels", "id": 1, "image": "img", "page": "u", "author": "A",
                   "licence": "Pexels License", "words": ""}]
    pb = photos.parse_pixabay({"hits": [{"id": 2, "largeImageURL": "i", "pageURL": "p", "user": "B"}]})
    assert pb[0]["source"] == "pixabay" and pb[0]["image"] == "i"


def _commons(lic, mime="image/jpeg", w=2000, h=1500, cats="Walking in parks", artist="Jo Doe", date="2019-05-01"):
    return {"pageid": 5, "index": 1, "imageinfo": [{
        "mime": mime, "width": w, "height": h, "thumburl": "t", "descriptionurl": "d",
        "extmetadata": {"LicenseShortName": {"value": lic}, "Artist": {"value": f"<a href='x'>{artist}</a>"},
                        "Categories": {"value": cats}, "DateTimeOriginal": {"value": date}}}]}


def test_wikimedia_keeps_only_reusable_photos():
    ok = photos.parse_wikimedia({"query": {"pages": {"5": _commons("CC BY-SA 4.0")}}}, "portrait")
    assert ok[0]["author"] == "Jo Doe" and ok[0]["licence"] == "CC BY-SA 4.0"
    assert photos.parse_wikimedia({"query": {"pages": {"5": _commons("Public domain")}}}, "portrait")
    for bad in [_commons("CC BY-NC 2.0"), _commons("Fair use"), _commons("CC0", mime="image/png"),
                _commons("CC0", w=600, h=400), _commons("CC0", cats="Engravings by Baron|Prints"),
                _commons("CC0", artist="Gunn, Thomas Butler, 1826-1903"), _commons("CC0", date="1890")]:
        assert photos.parse_wikimedia({"query": {"pages": {"5": bad}}}, "portrait") == []


def test_query_and_count():
    sc = SimpleNamespace(photo_query="", footage_query="", on_screen_text="",
                         visual=SimpleNamespace(headline="Why sellers love high IV", kind="stat"))
    assert photos.query_for(sc) == "sellers love high"
    assert photos.query_for(SimpleNamespace(photo_query="trader desk", visual=None)) == "trader desk"
    empty = SimpleNamespace(photo_query="", visual=SimpleNamespace(headline="$142", kind="stat"))
    assert photos.query_for(empty, "stock market") == "stock market"
    p = photos.settings({}, "short")
    assert [photos.count_for(s, p) for s in (1.0, 5.0, 7.5, 20.0)] == [1, 2, 3, 3]


def test_credit_line():
    line = photos.credit_line([
        {"source": "pexels", "author": "A", "licence": "Pexels License"},
        {"source": "wikimedia", "author": "Jo Doe", "licence": "CC BY 4.0"},
        {"source": "wikimedia", "author": "Jo Doe", "licence": "CC BY 4.0"}])
    assert line == "Photos: Pexels, Wikimedia Commons: Jo Doe (CC BY 4.0)"
    assert photos.credit_line([]) == ""


def test_backdrop_switches_photos(tmp_path):
    paths = []
    for i, c in enumerate([(250, 0, 0), (0, 250, 0)]):
        paths.append(tmp_path / f"{i}.jpg")
        Image.new("RGB", (900, 1400), c).save(paths[-1])
    bd = photos.Backdrop(paths, 108, 192, theme("blueprint grid", "navy and gold"))
    a, b = bd.frame(0.5, 5.0), bd.frame(4.5, 5.0)
    assert a.size == (108, 192)
    assert a.getpixel((54, 96))[0] > a.getpixel((54, 96))[1]   # red photo first
    assert b.getpixel((54, 96))[1] > b.getpixel((54, 96))[0]   # then the green one



def test_finder_never_repeats(tmp_path, monkeypatch):
    hits = [{"source": "pexels", "id": i, "image": f"img{i}"} for i in range(3)]
    monkeypatch.setattr(photos, "PROVIDERS", {"pexels": lambda q, o: hits})
    f = photos.Finder({"providers": ["pexels"], "cache_dir": str(tmp_path)}, "portrait", log=lambda m: None)
    monkeypatch.setattr(f, "_download", lambda h: photos.Photo(tmp_path / "x.jpg", h["source"], str(h["id"]), ""))
    assert [p.id for p in f.find("a", 2)] == ["0", "1"]
    assert [p.id for p in f.find("b", 2)] == ["2"]
    assert len(f.credits) == 3


def test_attach_offline_adds_nothing(tmp_path):
    r = SimpleNamespace(W=108, H=192, t={}, photos={})
    assert photos.attach(r, [(0, None, 3.0)], {}, "short", tmp_path, offline=True) == []
    assert r.photos == {}


def test_trade_ticket_carries_numbers_in_place():
    from aisocial.pro import tickets
    out = tickets([["Stock: $100", "Strike: $95", "Premium: $0.57", "DTE: 7"], [],
                   ["Premium: $0.60"], ["Breakeven: $94.40"], ["bad row"]], max_rows=4)
    assert out[0][0] == [("Stock", "$100"), ("Strike", "$95"), ("Premium", "$0.57"), ("DTE", "7")]
    assert out[1] == (out[0][0], set())
    assert out[2][0][2] == ("Premium", "$0.60") and out[2][1] == {"Premium"}
    assert [r[0] for r in out[3][0]] == ["Strike", "Premium", "DTE", "Breakeven"]  # oldest unmentioned drops
    assert out[4][0] == out[3][0]


def test_photos_closest_to_the_line_come_first():
    hits = [{"id": 1, "words": "beach, sunset"}, {"id": 2, "words": "laptop, stock chart, trader"},
            {"id": 3, "words": "chart, office"}, {"id": 4}]
    assert [h["id"] for h in photos.rank(hits, "trader stock chart laptop")] == [2, 3, 4]
    assert photos.simpler("man looking at stock chart laptop") == ["chart laptop", "man looking"]
    assert photos.simpler("cash envelope") == []
