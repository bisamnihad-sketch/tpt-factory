"""marketing_bold: the data-derived facts and the text-fit guarantees hold without a real build."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from oakwonder import marketing_bold as MB      # noqa: E402


def _build(tmp, acts=None, np_=12, keys=True, title="December Addition Practice No Prep Math Packet for 1st Grade"):
    b = Path(tmp) / "slug"; (b / "hi").mkdir(parents=True)
    acts = acts or [{"type": "color_by_code", "kind": "math"}, {"type": "ten_frames", "kind": "math"},
                    {"type": "number_bonds", "kind": "math"}, {"type": "ten_frames", "kind": "math"},
                    {"type": "missing_numbers", "kind": "math"}]
    n = len(acts)
    for p in range(1, np_ + 1):
        im = Image.new("RGB", (510, 660), "white"); ImageDraw.Draw(im).text((20, 20), "page %d" % p, fill="black"); im.save(b / "hi" / ("p-%02d.png" % p))
    (b / "content.json").write_text(json.dumps({"title": title, "grade": "1st", "slug": "slug", "activities": acts}))
    toc = [[4 + i, "t", "s", "math"] for i in range(n)]
    km = {str(4 + i): 4 + n + i for i in range(n)} if keys else {}
    (b / "meta.json").write_text(json.dumps({"NP": np_, "activities": n, "TOC": toc, "KEYMAP": km}))
    return b


class BoldCover(unittest.TestCase):
    def test_title_drops_grade_and_filler(self):
        self.assertEqual(MB.clean_title({"title": "December Addition Practice No Prep Math Packet for 1st Grade"}),
                         "DECEMBER ADDITION PRACTICE MATH")
        self.assertEqual(MB.clean_title({"title": "Winter Counting, Words and Tracing Packet"}), "WINTER COUNTING, WORDS & TRACING")

    def test_facts_come_from_the_packet(self):
        with tempfile.TemporaryDirectory() as t:
            s = MB.derive(_build(t))
        self.assertEqual((s["pages"], s["activities"], s["answer_keys"]), (12, 5, 5))
        self.assertIn("12 PAGES", s["strip"]["mosaic"]); self.assertIn("ANSWER KEYS", s["strip"]["mosaic"])
        texts = [x[0] for x in s["pills"]]
        self.assertIn("12 PRINTABLE PAGES", texts); self.assertIn("COLOR BY CODE FUN", texts)
        self.assertTrue(all("REVIEW" not in x and "ALIGNED" not in x for x in texts))
        self.assertEqual(len(set(texts)), len(texts)); self.assertLessEqual(len(texts), 6)

    def test_no_keys_means_no_key_claim(self):
        with tempfile.TemporaryDirectory() as t:
            s = MB.derive(_build(t, keys=False))
        self.assertNotIn("ANSWER KEYS", s["strip"]["mosaic"])
        self.assertFalse(any("ANSWER" in x[0] for x in s["pills"]))

    def test_no_orphan_number_line(self):
        lines, *_ = MB.wrap_best("32 PRINTABLE PAGES", 520, 150, 62, 30, max_lines=2)
        self.assertFalse(any(l.isdigit() for l in lines))

    def test_fit_raises_instead_of_overflowing(self):
        with self.assertRaises(MB.FitError):
            MB.wrap_best("SUPERCALIFRAGILISTICEXPIALIDOCIOUS " * 3, 300, 60, 62, 40, max_lines=2)

    def test_subject_mixed(self):
        acts = [{"kind": "math"}] * 6 + [{"kind": "literacy"}] * 5 + [{"kind": "readiness"}]
        self.assertEqual(MB.subject_label(acts), "MATH & LITERACY")
        self.assertEqual(MB.subject_label([{"kind": "math"}] * 4), "MATH")

    def test_render_both_layouts_deterministic(self):
        with tempfile.TemporaryDirectory() as t:
            b = _build(t)
            a = MB.render(b, "both", Path(t) / "o1", size=800)
            c = MB.render(b, "both", Path(t) / "o2", size=800)
            self.assertEqual([p.name for p in a], ["cover-bold-pills.png", "cover-bold-mosaic.png"])
            for x, y in zip(a, c):
                self.assertEqual(Image.open(x).tobytes(), Image.open(y).tobytes())
                self.assertEqual(Image.open(x).size, (800, 800))


if __name__ == "__main__":
    unittest.main()
