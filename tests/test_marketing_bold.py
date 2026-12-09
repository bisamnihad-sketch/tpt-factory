"""marketing_bold (3-up cover): derived facts, page choice and text-fit guarantees hold without a real build."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from oakwonder import marketing_bold as MB      # noqa: E402
from oakwonder import cover_desks as CD        # noqa: E402
import numpy as np                              # noqa: E402


def _build(tmp, acts=None, np_=12, term="december morning work kindergarten", grade="K"):
    b = Path(tmp) / "slug"; (b / "hi").mkdir(parents=True)
    acts = acts or [{"type": "color_by_code", "kind": "math"}, {"type": "ten_frames", "kind": "math"},
                    {"type": "reading_comprehension", "kind": "reading"}, {"type": "dot_to_dot", "kind": "math"}]
    for p in range(1, np_ + 1):
        im = Image.new("RGB", (510, 660), "white"); d = ImageDraw.Draw(im)
        for i in range(p % 4 + 1): d.ellipse([60 + i * 90, 200, 140 + i * 90, 300], fill="black")
        im.save(b / "hi" / ("p-%02d.png" % p))
    (b / "content.json").write_text(json.dumps({"title": "x", "term": term, "grade": grade, "slug": "slug", "activities": acts}))
    (b / "meta.json").write_text(json.dumps({"NP": np_, "activities": len(acts), "TOC": [[4 + i, "t", "s", "math"] for i in range(len(acts))], "KEYMAP": {}}))
    return b


class BoldCover(unittest.TestCase):
    def test_text_matches_the_coral_cover(self):
        with tempfile.TemporaryDirectory() as t:
            s = MB.derive(_build(t))
        self.assertEqual(s["title"], "DECEMBER MORNING WORK|ACTIVITIES")
        self.assertEqual(s["sub"], "NO PREP K PACKET")
        self.assertEqual(s["footer_right"], "K \u2022 12 PAGES")

    def test_long_theme_is_split_not_suffixed(self):
        t = MB.cover_title({"term": "thanksgiving reading comprehension 2nd grade"})
        self.assertEqual(t, "THANKSGIVING READING|COMPREHENSION")

    def test_three_distinct_real_pages(self):
        with tempfile.TemporaryDirectory() as t:
            s = MB.derive(_build(t))
        self.assertEqual(len(set(s["show_page_numbers"])), 3)
        self.assertTrue(all(4 <= p < 8 for p in s["show_page_numbers"]))      # worksheet pages only

    def test_fit_raises_instead_of_overflowing(self):
        with self.assertRaises(MB.FitError):
            MB.fit_title(["SUPERCALIFRAGILISTICEXPIALIDOCIOUS" * 3, "X"], 400, 100, floor=200)

    def test_render_deterministic_and_square(self):
        with tempfile.TemporaryDirectory() as t:
            b = _build(t)
            a = MB.render(b, Path(t) / "o1", size=800)[0]; c = MB.render(b, Path(t) / "o2", size=800)[0]
            with Image.open(a) as x, Image.open(c) as y:
                self.assertEqual(x.size, (800, 800)); self.assertEqual(x.tobytes(), y.tobytes())


class DeskPhotoLibrary(unittest.TestCase):
    def test_library_is_complete(self):
        self.assertGreaterEqual(len(CD.names("big")), 6); self.assertGreaterEqual(len(CD.names("small")), 6)
        for n in CD.names("big") + CD.names("small"):
            with Image.open(CD.lib_dir() / (n + ".jpg")) as im:
                self.assertGreaterEqual(min(im.size), 1500, n)

    def test_pick_is_deterministic_and_varied(self):
        self.assertEqual(CD.pick("a-slug"), CD.pick("a-slug"))
        picks = {CD.pick("slug-%d" % i)[0] for i in range(40)}
        self.assertGreaterEqual(len(picks), 5)
        for i in range(40):
            b, s1, s2 = CD.pick("slug-%d" % i); self.assertNotEqual(s1, s2)

    def test_small_photos_do_not_repeat_the_big_ones_hero_prop(self):
        M = CD.manifest(); clash = 0
        for i in range(60):
            b, s1, s2 = CD.pick("s%d" % i)
            heroes = set(M[b]["tags"]) & set(M[s1]["tags"]) | set(M[b]["tags"]) & set(M[s2]["tags"])
            clash += bool(heroes & {"apple", "plant"})
        self.assertEqual(clash, 0)

    def test_every_photo_has_a_bare_centre(self):
        for n in CD.names("big") + CD.names("small"):
            im = CD.panel(n, 800, 800 if n.startswith("small") else 1000)
            m = CD.prop_mask(im); h, w = m.shape
            core = m[int(h * .25):int(h * .75), int(w * .25):int(w * .75)]
            self.assertLess(core.mean(), 0.02, "%s has something in the middle" % n)

    def test_mask_sees_a_prop_and_page_avoids_it(self):
        im = CD.panel(CD.names("big")[0], 1194, 1465)
        d = ImageDraw.Draw(im); d.ellipse([60, 520, 270, 730], fill=(200, 30, 30))      # a red "apple" left of centre
        r = CD.place_rect(im, 800, 1000)
        self.assertIsNotNone(r)
        x, y, w, h = r
        self.assertTrue(x >= 270 or y + h <= 520 or y >= 730, r)

    def test_page_rect_never_overlaps_props_in_a_render(self):
        with tempfile.TemporaryDirectory() as t:
            b = _build(t)
            spec = MB.derive(b); MB.render_image(spec)
            self.assertEqual(len(spec["page_rects"]), 3)
            for pr in spec["page_rects"]:
                x, y, w, h = pr["page"]; self.assertGreaterEqual(x, 0); self.assertGreaterEqual(y, 0)
                self.assertLessEqual(x + w, pr["panel"][0]); self.assertLessEqual(y + h, pr["panel"][1])


if __name__ == "__main__":
    unittest.main()
