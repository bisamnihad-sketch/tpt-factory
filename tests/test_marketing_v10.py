"""marketing_v10: the five images render to the pipeline's sizes/colours and the files mqa reads are written."""
import json
from pathlib import Path
import pytest
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(ROOT / "tools"))
from oakwonder import marketing_v10 as MV

pytestmark = pytest.mark.skipif(not (ROOT / "shared/scenes/cover-v10/photo_honey_clean_src.png").is_file(), reason="v10 assets not present")


def _page(path, n):
    im = Image.new("RGB", (1275, 1651), "white"); d = ImageDraw.Draw(im)
    d.rectangle([100, 300, 1175, 1400], outline="black", width=6); d.text((600, 100), "Page %d" % n, fill="black")
    im.save(path)


def _spec(tmp):
    (tmp / "hi").mkdir()
    for n in range(1, 8): _page(tmp / "hi" / ("p-%02d.png" % n), n)
    (tmp / "content.json").write_text(json.dumps({"slug": "t", "term": "winter math", "activities": []}))
    pg = lambda *a: ["hi/p-%02d.png" % x for x in a]
    S = {"grade_label": "K", "pages": 27, "out_dir": "marketing", "assets": [
        {"name": "cover", "title": "WINTER MATH|ACTIVITIES", "sub": "NO PREP K PACKET", "pages": pg(4)},
        {"name": "thumb-1", "title": "WHAT'S INCLUDED", "sub": "12 WINTER MATH ACTIVITIES + ANSWER KEYS", "pages": pg(2, 3)},
        {"name": "thumb-2", "title": "LOOK INSIDE", "sub": "12 ACTIVITY PAGES", "pages": pg(5, 6)},
        {"name": "thumb-3", "title": "ANSWER KEYS", "sub": "A KEY FOR EVERY ACTIVITY", "pages": pg(6, 7)},
        {"name": "thumb-4", "title": "SKILLS INSIDE", "sub": "NUMBERS", "pages": pg(7, 5)}]}
    sp = tmp / "marketing-coral.json"; sp.write_text(json.dumps(S)); return sp


def test_render_set(tmp_path, monkeypatch):
    monkeypatch.setenv("OAK_V10_COVER_PAGES", "5,6")
    out = tmp_path / "out"; MV.render(_spec(tmp_path), out, 800)
    for n in ("cover", "thumb-1", "thumb-2", "thumb-3", "thumb-4"):
        im = Image.open(out / (n + ".png")).convert("RGB"); assert im.size == (800, 800)
        assert abs(im.getpixel((400, 8))[0] - 255) < 8 and abs(im.getpixel((400, 8))[1] - 67) < 12      # #FF4316 band
        assert max(im.getpixel((10, 790))) > 245 and im.getpixel((790, 790))[0] < 60                      # footer white | charcoal
        assert (out / (n + "-820.png")).is_file()
    assert Image.open(out / "cover-page.png").size == (1632, 2112)
    qa = json.loads((out / "_qa.json").read_text())
    assert qa["brand"]["header"] == "#FF4316" and qa["cover"]["hand_expected"] is True
    assert set(qa["cover-page"]["pages"]) <= set(qa["cover-page"]["cover_pages"])
    boxes = [b for p in qa["thumb-1"]["panels"] for b in p["printed"]]
    assert len(boxes) == 3 and all(b[2] > 0 for b in boxes)


def test_switch(monkeypatch):
    monkeypatch.setenv("OAK_COVER_STYLE", "coral"); assert MV.use_v10() is False
    monkeypatch.setenv("OAK_COVER_STYLE", "v10"); assert isinstance(MV.assets_fingerprint(), str)


def test_thumbnails_have_three_cards_and_punchy_stickers(tmp_path, monkeypatch):
    monkeypatch.setenv("OAK_V10_COVER_PAGES", "5,6")
    out = tmp_path / "out"; MV.render(_spec(tmp_path), out, 800)
    qa = json.loads((out / "_qa.json").read_text())
    for n in ("thumb-1", "thumb-2", "thumb-3", "thumb-4"):
        boxes = [b for p in qa[n]["panels"] for b in p["printed"]]
        assert len(boxes) == 3, n
        assert qa[n]["strip"].endswith("!")
    assert qa["thumb-2"]["strip"] == "Peek at Every Page!"
    assert qa["cover"]["strip"] == "NO PREP K PACKET"          # the cover keeps the approved template pill
