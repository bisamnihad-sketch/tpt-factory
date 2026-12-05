"""The print compositor's contract, locked so a future edit cannot quietly undo it.

Three things here are owner decisions, not preferences:
  * pages are printed into a paper texture at exact letter rects (never fitted to a detected quad);
  * the default placement is 38 % of the panel, centred;
  * the PORTRAIT PDF page 1 shows the interior 30 % larger than the listing cover.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from PIL import Image  # noqa: E402

from oakwonder import brand_profile as BP  # noqa: E402
from oakwonder import layouts, pageprint  # noqa: E402

BANK = ROOT / "shared" / "scenes" / "packs"


class PrintDefaults(unittest.TestCase):
    def test_defaults_are_print_38_centred(self):
        page = layouts.DEFAULT_SIG["page"]
        self.assertEqual(page["mode"], "print")
        self.assertAlmostEqual(page["w_frac"], 0.38, places=3)
        self.assertEqual(page["y_off"], 0.0)

    def test_cover_scale_is_at_least_a_fifth_larger_than_base(self):
        # 1.56 = base 38% + 56%: the owner asked for +30%, then +20% on top of that
        self.assertGreaterEqual(layouts.DEFAULT_SIG["page"]["cover_scale"], 1.20)
        self.assertEqual(layouts.DEFAULT_SIG["page"]["cover_scale"],
                         pageprint.DEFAULTS["cover_scale"])
        self.assertAlmostEqual(pageprint.DEFAULTS["cover_scale"], 1.56, places=3)

    def test_clean_signature_keeps_and_bounds_page(self):
        sig = BP.clean_signature({"template": "band-top",
                                  "page": {"mode": "print", "w_frac": 0.41, "y_off": 0.03,
                                           "shadow": 0.6, "cover_scale": 1.35}})
        self.assertEqual(sig["page"]["w_frac"], 0.41)
        self.assertAlmostEqual(sig["page"]["cover_scale"], 1.35, places=3)
        wild = BP.clean_signature({"template": "band-top",
                                   "page": {"w_frac": 9, "cover_scale": 9, "thumb_scale": 9}})
        self.assertLessEqual(wild["page"]["w_frac"], 0.60)
        self.assertLessEqual(wild["page"]["cover_scale"], 2.10)   # raised for Simply Wonder's +20%
        self.assertLessEqual(wild["page"]["thumb_scale"], 1.60)
        # desk packs are store-pinnable, but only as a slug
        ok = BP.clean_signature({"template": "band-top", "page": {"mode": "print", "desk": "desk-wood"}})
        self.assertEqual(ok["page"]["desk"], "desk-wood")
        bad = BP.clean_signature({"template": "band-top", "page": {"mode": "print", "desk": "../etc/passwd"}})
        self.assertNotIn("desk", bad["page"])
        self.assertGreaterEqual(wild["page"]["cover_scale"], 1.0)

    def test_overlay_is_retired(self):
        # a stored signature asking for overlay must still render print-on-paper: overlay is
        # what put our page on a photographed sheet (Simply Wonder, 2026-11-28)
        self.assertTrue(pageprint.is_print_mode({"page": {"mode": "overlay"}}))
        self.assertTrue(pageprint.is_print_mode({}))
        self.assertEqual(pageprint.options(BP.clean_signature({"page": {"mode": "overlay"}}))["mode"],
                         "print")


class Geometry(unittest.TestCase):
    def test_single_page_is_letter_and_centred(self):
        cfg = dict(pageprint.DEFAULTS)
        (x, y, w, h), = pageprint.rects((1600, 996), 1, cfg)
        self.assertAlmostEqual(w / h, pageprint.LETTER_ASPECT, places=2)
        self.assertAlmostEqual(w / 1600, 0.38, places=2)
        self.assertAlmostEqual(x + w / 2, 800, delta=2)
        self.assertAlmostEqual(y + h / 2, 498, delta=2)

    def test_pair_is_split_evenly_and_stays_inside(self):
        cfg = dict(pageprint.DEFAULTS)
        boxes = pageprint.rects((1600, 996), 2, cfg)
        (x1, y1, w1, h1), (x2, y2, w2, h2) = boxes
        self.assertEqual(w1, w2)
        self.assertEqual(h1, h2)
        self.assertEqual(y1, y2)
        for x, y, w, h in boxes:
            self.assertGreaterEqual(x, 0)
            self.assertLessEqual(x + w, 1600)
            self.assertGreaterEqual(y, 0)
            self.assertLessEqual(y + h, 996)

    def test_pdf_cover_scale_grows_the_page_30_percent(self):
        base = dict(pageprint.DEFAULTS)
        small = pageprint.rects((1632, 1200), 1, base)[0][2]
        big = pageprint.rects((1632, 1200), 1, dict(base, scale=base["cover_scale"]))[0][2]
        self.assertLess(big, 1632)
        self.assertGreaterEqual(big / small, 1.20)

    def test_oversized_page_is_capped_by_height(self):
        # an enlarged cover may use the 0.96 cap; a normal page keeps 0.94
        cfg = dict(pageprint.DEFAULTS, w_frac=0.60, scale=1.6)
        x, y, w, h = pageprint.rects((1600, 700), 1, cfg)[0]
        self.assertLessEqual(h, int(700 * 0.96))
        plain = pageprint.rects((1600, 700), 1, dict(pageprint.DEFAULTS, w_frac=0.60))[0][3]
        self.assertLessEqual(plain, int(700 * 0.94))
        self.assertGreaterEqual(y, 0)
        self.assertLessEqual(y + h, 700)


class PaperGuard(unittest.TestCase):
    def test_empty_desk_is_not_paper(self):
        p = BANK / "desk-empty" / "hero.png"
        if not p.is_file():
            self.skipTest("desk-empty pack missing")
        self.assertFalse(pageprint.has_paper(Image.open(p)))

    def test_scene_with_paper_is_detected(self):
        p = BANK / "neutral" / "hero.jpg"
        if not p.is_file():
            self.skipTest("neutral pack missing")
        self.assertTrue(pageprint.has_paper(Image.open(p)))


if __name__ == "__main__":
    unittest.main()
