"""The hand on the page must come from the scene's own pose; a guessed corner must fail, not smear."""
import unittest

from PIL import Image, ImageDraw

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from oakwonder import marketing_coral as MC      # noqa: E402


def _scene(hand: str | None = "bottom-left"):
    """A wooden desk, one white sheet, and a saturated 'hand' block on the given side."""
    im = Image.new("RGB", (800, 1000), (183, 121, 59))
    d = ImageDraw.Draw(im)
    d.rectangle([100, 100, 700, 900], fill=(250, 248, 244))
    if hand == "bottom-left":
        d.ellipse([110, 700, 300, 880], fill=(198, 140, 110))
    elif hand == "bottom-right":
        d.ellipse([500, 700, 690, 880], fill=(198, 140, 110))
    return im, [[(100, 100), (700, 100), (700, 900), (100, 900)]]


class HandMaskTest(unittest.TestCase):
    def test_the_matching_pose_finds_the_hand(self):
        scene, quads = _scene("bottom-left")
        asset = {"name": "thumb-3", "hand_side": "bottom-left"}
        occ = MC.hand_mask(scene, quads, asset)
        self.assertIsNotNone(occ)
        self.assertTrue(asset["_hand_share"] > 0.6, "the mask found something that is not skin")

    def test_a_guessed_pose_is_refused_instead_of_painting_the_page(self):
        scene, quads = _scene("bottom-left")
        for bad in ({"name": "thumb-3", "hand_side": "bottom-right"}, {"name": "thumb-3"}):
            with self.assertRaises(SystemExit):
                MC.hand_mask(scene, quads, dict(bad))

    def test_a_mask_on_bare_paper_is_refused(self):
        scene, quads = _scene(None)                     # sheet only: nothing to mask
        with self.assertRaises(SystemExit):
            MC.hand_mask(scene, quads, {"name": "thumb-3", "hand_side": "bottom-left"})


if __name__ == "__main__":
    unittest.main()
