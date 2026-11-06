"""A bank scene owns its sheet corners, and the seller layouts grow the page to cover its sheet."""
import sys, tempfile, unittest
from pathlib import Path

from PIL import Image, ImageDraw

import _support  # noqa: F401  (sets OAK_BRAND before oakwonder imports it)

from oakwonder import layouts, marketing_coral as MC, scenebank as SB   # noqa: E402

DUMMY = [[[0, 0], [10, 0], [10, 10], [0, 10]]]


class BankCorners(unittest.TestCase):
    def test_spec_corners_lose_to_the_bank_scene(self):
        real = SB.corners("@bank/autumn/hero")
        self.assertTrue(real, "the autumn pack should keep calibrated corners")
        got = MC._bank_corners({"scene": "@bank/autumn/hero", "corners": DUMMY})
        self.assertEqual(got, real, "a stale spec quad was allowed to cut the second page out")

    def test_local_scene_keeps_its_own_corners(self):
        self.assertEqual(MC._bank_corners({"scene": "scenes/x.png", "corners": DUMMY}), DUMMY)


class SellerPhotoFitsTheSheet(unittest.TestCase):
    def test_photo_asks_the_fitter_before_compositing(self):
        tmp = Path(tempfile.mkdtemp(prefix="photo-")); (tmp / "hi").mkdir()
        Image.new("RGB", (612, 792), "white").save(tmp / "hi" / "p-01.png")
        sc = Image.new("RGB", (900, 700), (170, 110, 60))
        ImageDraw.Draw(sc).rectangle([250, 60, 650, 640], fill=(250, 248, 244)); sc.save(tmp / "scene.png")
        seen = {}
        real = MC.fit_sheets

        def spy(scene, quads, target=MC.GHOST_TARGET):
            seen["called"] = True; return real(scene, quads, target)

        MC.fit_sheets = spy
        try:
            layouts.photo({"scene": "scene.png", "pages": ["hi/p-01.png"],
                           "corners": [[[270, 80], [630, 80], [630, 620], [270, 620]]], "hand": False}, tmp, 600, 600)
        finally:
            MC.fit_sheets = real
        self.assertTrue(seen.get("called"), "the seller layout pasted the page without fitting it to the sheet")


if __name__ == "__main__":
    unittest.main()
