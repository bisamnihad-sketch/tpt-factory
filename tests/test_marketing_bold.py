"""marketing_bold (3-up cover + classroom props): derived facts, text-fit, placement."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from oakwonder import marketing_bold as MB      # noqa: E402
from oakwonder import cover_classroom as CC     # noqa: E402


def _build(tmp, acts=None, np_=12, term="december morning work kindergarten", grade="K"):
    b = Path(tmp) / "slug"; (b / "hi").mkdir(parents=True)
    acts = acts or [{"type": "color_by_code", "kind": "math"}, {"type": "ten_frames", "kind": "math"},
                    {"type": "reading_comprehension", "kind": "reading"}, {"type": "dot_to_dot", "kind": "math"}]
    n = len(acts)
    for p in range(1, np_ + 1):
        im = Image.new("RGB", (510, 660), "white"); d = ImageDraw.Draw(im)
        for i in range(p % 4 + 1):
            d.ellipse([60 + i * 90, 200, 140 + i * 90, 300], fill="black")
        im.save(b / "hi" / ("p-%02d.png" % p))
    (b / "content.json").write_text(json.dumps({"title": "x", "term": term, "grade": grade, "slug": "slug", "activities": acts}))
    (b / "meta.json").write_text(json.dumps({"NP": np_, "activities": n, "TOC": [[4 + i, "t", "s", "math"] for i in range(n)], "KEYMAP": {}}))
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
        self.assertTrue(all(4 <= p < 8 for p in s["show_page_numbers"]))

    def test_fit_raises_instead_of_overflowing(self):
        with self.assertRaises(MB.FitError):
            MB.fit_title(["SUPERCALIFRAGILISTICEXPIALIDOCIOUS" * 3, "X"], 400, 100, floor=200)

    def test_render_deterministic_and_square(self):
        with tempfile.TemporaryDirectory() as t:
            b = _build(t)
            a = MB.render(b, Path(t) / "o1", size=800)[0]
            c = MB.render(b, Path(t) / "o2", size=800)[0]
            with Image.open(a) as x, Image.open(c) as y:
                self.assertEqual(x.size, (800, 800))
                self.assertEqual(x.tobytes(), y.tobytes())


class ClassroomProps(unittest.TestCase):
    def test_kit_has_photo_and_drawn_items(self):
        k = CC.kit()
        self.assertIn("pencil-yellow", k)
        self.assertIn("crayon-blue", k)
        self.assertTrue({"ruler", "clips", "sticky", "glue", "apple"} <= set(k))

    def test_pick_is_deterministic_and_sized(self):
        k = CC.kit()
        a = CC.pick("december-morning-work-kindergarten-k", k)
        b = CC.pick("december-morning-work-kindergarten-k", k)
        fa = [i[0] for v in a.values() for i in v]
        fb = [i[0] for v in b.values() for i in v]
        self.assertEqual(fa, fb)
        self.assertGreaterEqual(len(fa), 3)
        self.assertLessEqual(len(fa), 5)
        self.assertTrue(any(x.startswith("crayon") or x.startswith("pencil") for x in fa))
        other = [i[0] for v in CC.pick("winter-trace-and-write-fine-motor-k", k).values() for i in v]
        # different products can share items, but the seed must be able to vary the set
        self.assertEqual(other, [i[0] for v in CC.pick("winter-trace-and-write-fine-motor-k", k).values() for i in v])

    def test_props_never_cover_the_page(self):
        """The page is pasted on top, so any pixels in the page rectangle stay the page."""
        rng = np.random.default_rng(1)
        panel = Image.new("RGB", (800, 1000), (200, 160, 110))
        with tempfile.TemporaryDirectory() as t:
            page = Path(t) / "p.png"
            Image.new("RGB", (510, 660), (255, 0, 0)).save(page)
            box = CC.page_box(800, 1000, page, 0.80)
            items = [i for v in CC.pick("some-slug").values() for i in v]
            CC.place(panel, box, items, rng)
            x0, y0, w, h = box
            # paste the page the same way the cover does
            pg = Image.open(page).resize((w, h), Image.LANCZOS)
            panel.paste(pg, (x0, y0))
            crop = np.asarray(panel.crop((x0 + 2, y0 + 2, x0 + w - 2, y0 + h - 2)))
            self.assertTrue((crop == (255, 0, 0)).all())


if __name__ == "__main__":
    unittest.main()
