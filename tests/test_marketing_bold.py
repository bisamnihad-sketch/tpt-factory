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


if __name__ == "__main__":
    unittest.main()
