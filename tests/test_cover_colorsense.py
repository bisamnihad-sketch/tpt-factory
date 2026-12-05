"""The PDF cover sells the same page as the listing cover; color-by-number keys match the real object."""
from __future__ import annotations

import os
import tempfile
import unittest

import _support  # noqa: F401

from oakwonder import colorsense as CS
from oakwonder import marketing_coral as MC

SPEC = {"assets": [
    {"name": "cover", "title": "A|B", "sub": "S", "pages": ["hi/p-04.png"]},
    {"name": "thumb-1", "title": "WHAT'S INCLUDED", "sub": "S", "pages": ["hi/p-04.png", "hi/p-02.png"]},
    {"name": "thumb-3", "title": "ANSWER KEYS", "sub": "A KEY FOR EVERY ACTIVITY", "pages": ["hi/p-05.png", "hi/p-15.png"]},
]}


class CoverPage(unittest.TestCase):
    def test_sells_the_same_page_as_the_cover(self):
        cov = SPEC["assets"][0]; cp = MC.cover_page_asset(SPEC, cov)
        self.assertEqual(cp["pages"], ["hi/p-04.png"], "the PDF cover promised a different page than the listing")
        self.assertEqual(cov["pages"], ["hi/p-04.png"])           # the cover asset itself is untouched

    def test_never_the_contents_page(self):
        # the cover must never fall back to p2: page 1 of the PDF would repeat packet page 2
        for spec in ({"assets": [SPEC["assets"][0]]}, {"assets": [SPEC["assets"][2], SPEC["assets"][0]]}):
            self.assertNotEqual(MC.cover_page_asset(spec, spec["assets"][-1])["pages"], ["hi/p-02.png"])

    def test_override_still_wins(self):
        spec = {"assets": [SPEC["assets"][0]], "cover_page_pages": ["hi/p-09.png"]}
        self.assertEqual(MC.cover_page_asset(spec, spec["assets"][0])["pages"], ["hi/p-09.png"])


class ColorSense(unittest.TestCase):
    CODE = {"1": ["orange", "#F28C28"], "2": ["green", "#4CAF50"], "3": ["brown", "#8B5A2B"]}

    def _img(self, parts):
        from PIL import Image
        im = Image.new("RGB", (100, 100), "white"); y = 0
        for hx, frac in parts:
            h = int(100 * frac); im.paste(Image.new("RGB", (100, h), hx), (0, y)); y += h
        f = tempfile.NamedTemporaryFile(suffix=".png", delete=False); im.save(f.name); f.close()
        self.addCleanup(os.unlink, f.name); return f.name

    def test_green_pumpkin_sides_fail(self):
        regs = [[0, 0, "1"]] * 5 + [[0, 0, "2"]] * 2 + [[0, 0, "3"]]
        png = self._img([("#F28C28", 0.6), ("#4CAF50", 0.3), ("#8B5A2B", 0.1)])
        self.assertTrue(any("green" in i for i in CS.check("pumpkin", self.CODE, regs, png)))

    def test_orange_pumpkin_passes(self):
        regs = [[0, 0, "1"]] * 6 + [[0, 0, "2"], [0, 0, "3"]]
        png = self._img([("#F28C28", 0.85), ("#4CAF50", 0.07), ("#8B5A2B", 0.08)])
        self.assertEqual(CS.check("pumpkin", self.CODE, regs, png), [])

    def test_blue_pumpkin_and_numbering(self):
        code = {"1": ["orange", "#F28C28"], "2": ["blue", "#2F6FE0"], "4": ["red", "#E03A2F"]}
        iss = CS.check("pumpkin", code, [[0, 0, "1"], [0, 0, "2"], [0, 0, "3"]])
        self.assertTrue(any("never blue" in i for i in iss))
        self.assertTrue(any("3" in i and "no colour" in i for i in iss))
        self.assertTrue(any("not used" in i for i in iss))

    def test_word_matches_swatch(self):
        iss = CS.check("house", {"1": ["green", "#E03A2F"]}, [[0, 0, "1"]])
        self.assertTrue(any("looks red" in i for i in iss))


if __name__ == "__main__":
    unittest.main()
