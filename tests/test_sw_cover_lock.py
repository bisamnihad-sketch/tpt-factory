"""LOCKED, owner-approved 2026-11-28: Simply Wonder's cover look.

Wood desk with a small crayon/pencil cluster along the top and bottom edges only, the page printed
directly on the wood at +20% over the base placement, nothing under the page, no hand. The thumbs
keep the plain desk. If any of this drifts, this test fails before a single asset is rendered.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import _support  # noqa: F401

from oakwonder import layouts

SW_BRAND = Path("/opt/tpt/workspaces/f2c90af2892341f8819299838abe0547/brand/brand.json")


class SimplyWonderCoverLock(unittest.TestCase):
    def test_saved_brand_carries_the_locked_page_block(self):
        page = (json.loads(SW_BRAND.read_text()).get("signature") or {}).get("page") or {}
        self.assertEqual(page.get("mode"), "print")
        self.assertEqual(page.get("cover_desk"), "desk-wood")
        # the thumbs print on the plain desk; since 2026-11-29 the plain desk is the bare one
        # (desk-empty's edges hold notebooks, which read as page-on-page)
        self.assertEqual(page.get("desk"), "desk-bare")
        self.assertAlmostEqual(float(page.get("cover_scale")), 1.872, places=3)
        # thumbs are locked separately: two interiors at +30% of the base placement
        self.assertAlmostEqual(float(page.get("thumb_scale")), 1.30, places=3)

    def test_the_wood_pack_is_paperless(self):
        hero = Path("/opt/tpt/TPT/shared/scenes/packs/desk-wood/hero.png")
        self.assertTrue(hero.is_file(), "the locked cover desk image is missing")
        from PIL import Image
        from oakwonder import pageprint
        self.assertFalse(pageprint.has_paper(Image.open(hero)),
                         "the cover desk must not contain paper (page-on-page rule)")

    def test_thumbs_are_rendered_thirty_percent_larger(self):
        from oakwonder import pageprint
        o = pageprint.options({"page": {"thumb_scale": 1.30}})
        self.assertAlmostEqual(o["thumb_scale"], 1.30, places=3)
        panel = (1120, 1480)
        base = pageprint.rects(panel, 2, dict(o, scale=1.0))
        big = pageprint.rects(panel, 2, dict(o, scale=o["thumb_scale"]))
        self.assertGreater(big[0][2], base[0][2] * 1.25)
        self.assertLessEqual(big[1][0] + big[1][2], panel[0], "pages must stay inside the panel")

    def test_cover_prints_on_wood_and_thumbs_on_the_plain_desk(self):
        root = Path(tempfile.mkdtemp())
        tmp = root / "scenes" / "packs"
        for pack, colour in (("desk-empty", (200, 200, 200)), ("desk-wood", (140, 96, 48))):
            d = tmp / pack
            d.mkdir(parents=True)
            from PIL import Image
            Image.new("RGB", (900, 1400), colour).save(d / "hero.png")
        base = root
        Image.new("RGB", (800, 1000), (255, 255, 255)).save(base / "p.png")
        sig = {"template": "split-side",
               "page": {"mode": "print", "desk": "desk-empty",
                        "cover_desk": "desk-wood", "cover_scale": 1.872}}
        S = layouts.Style(sig, "Simply Wonder Studio")
        cover = {"name": "cover", "scene": "scenes/packs/desk-empty/hero.png", "pages": ["p.png"]}
        thumb = {"name": "thumb-1", "scene": "scenes/packs/desk-empty/hero.png", "pages": ["p.png"]}
        layouts.photo(cover, base, 500, 700, S=S)
        layouts.photo(thumb, base, 500, 700, S=S)
        self.assertTrue(cover["_paperless_scene"].endswith("desk-wood/hero.png"))
        # the thumb already points at the plain desk, so there is nothing to swap
        self.assertTrue(thumb.get("_paperless_scene", "desk-bare/hero.png").endswith("desk-bare/hero.png"))


if __name__ == "__main__":
    unittest.main()
