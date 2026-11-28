"""LOCKED, owner-approved 2026-11-28: Oak & Wonder Studio's marketing look, as shipped.

The owner reviewed the band-top set (cover + four thumbs) on math-winter-activities-k and said it
is good as it stands. So this pins what exists rather than inventing a new style: band-top, the
studio palette, cover interiors at 1.56x, thumbs at their base size, pages printed on the plain
desk, no hand. Any drift fails here before an asset is rendered.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

import _support  # noqa: F401

from oakwonder import pageprint

BRAND = Path("/opt/tpt/TPT/control-center/data/brand.json")
FIXTURE = Path(__file__).with_name("fixtures") / "ow_brand_lock.json"
LOCKED_KEYS = ("template", "colors", "title_font", "body_font", "title_case", "badge",
               "badge_pos", "footer", "footer_pos", "frame", "hand", "page")


class OakWonderLock(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sig = json.loads(BRAND.read_text()).get("signature") or {}

    def test_live_brand_still_matches_the_approved_fixture(self):
        """The studio brand file lives in gitignored runtime data, so the approved copy is kept
        under tests/fixtures and compared field by field. A UI save cannot drift past this."""
        locked = json.loads(FIXTURE.read_text())
        for key in LOCKED_KEYS:
            self.assertEqual(self.sig.get(key), locked.get(key), f"{key} drifted from the lock")

    def test_template_and_palette_are_frozen(self):
        self.assertEqual(self.sig.get("template"), "band-top")
        colours = self.sig.get("colors") or {}
        self.assertEqual(colours.get("primary", "").upper(), "#FF4015")
        self.assertEqual(colours.get("accent", "").upper(), "#E8FF1A")

    def test_page_placement_is_frozen(self):
        page = self.sig.get("page") or {}
        self.assertEqual(page.get("mode"), "print")
        self.assertEqual(page.get("desk"), "desk-empty")
        self.assertFalse(page.get("cover_desk"), "the studio cover keeps the plain desk")
        self.assertAlmostEqual(float(page.get("cover_scale")), 1.56, places=3)
        self.assertAlmostEqual(float(page.get("thumb_scale")), 1.0, places=3)

    def test_no_hand(self):
        self.assertIs(self.sig.get("hand"), False)

    def test_placement_resolves_to_the_frozen_numbers(self):
        o = pageprint.options(self.sig)
        self.assertAlmostEqual(o["cover_scale"], 1.56, places=3)
        self.assertAlmostEqual(o["thumb_scale"], 1.0, places=3)
        self.assertEqual(o["desk"], "desk-empty")


if __name__ == "__main__":
    unittest.main()
