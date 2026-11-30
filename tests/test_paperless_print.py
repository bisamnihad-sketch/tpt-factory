"""A page is never printed onto a photo that already holds paper.

The old guard fell back to the overlay path when a scene showed paper, which is precisely
how Simply Wonder's covers ended up with our worksheet laid over the photograph's own
printed sheet (2026-11-28). The rule is now: swap to the paperless desk for that slot, or
refuse the asset. There is no path in which two interiors meet.
"""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from PIL import Image  # noqa: E402

from oakwonder import layouts, pageprint  # noqa: E402

PACKS = ROOT / "shared" / "scenes" / "packs"


class PaperlessStandIn(unittest.TestCase):
    def test_known_slot_maps_to_the_bare_desk(self):
        # Owner rule (2026-11-29): the page prints on a bare desk. desk-empty keeps notebooks at
        # its edges, so a themed scene now maps to desk-bare.
        alt = layouts._paperless_scene(PACKS / "neutral" / "hero.jpg")
        self.assertIsNotNone(alt)
        self.assertEqual(alt.parent.name, "desk-bare")
        self.assertFalse(pageprint.has_paper(Image.open(alt)))

    def test_slots_without_their_own_scene_borrow_one(self):
        for slot in ("two-b", "two-c"):
            alt = layouts._paperless_scene(PACKS / "neutral" / f"{slot}.png")
            self.assertIsNotNone(alt, slot)
            self.assertFalse(pageprint.has_paper(Image.open(alt)), slot)

    def test_unknown_scene_still_gets_the_clean_desk(self):
        alt = layouts._paperless_scene(PACKS / "neutral" / "does-not-exist.png")
        self.assertIsNotNone(alt)
        self.assertEqual(alt.name, "hero.png")

    def test_no_clean_desk_at_all_is_refused(self):
        import tempfile
        tmp = Path(tempfile.mkdtemp()) / "scenes" / "packs" / "neutral"
        tmp.mkdir(parents=True)
        real, layouts._GLOBAL_PACK = layouts._GLOBAL_PACK, tmp / "no-such-pack"
        real_shared, layouts._SHARED_PACKS = layouts._SHARED_PACKS, tmp
        try:
            self.assertIsNone(layouts._paperless_scene(tmp / "two-b.png"))
        finally:
            layouts._GLOBAL_PACK = real
            layouts._SHARED_PACKS = real_shared
            layouts._SHARED_PACKS = real_shared


class PhotoUsesTheStandIn(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "p.png").write_bytes(b"")
        Image.new("RGB", (1275, 1651), "white").save(self.tmp / "p.png")
        d = self.tmp / "scenes" / "packs" / "neutral"
        d.mkdir(parents=True)
        shutil.copyfile(PACKS / "neutral" / "hero.jpg", d / "hero.jpg")
        e = self.tmp / "scenes" / "packs" / "desk-empty"
        e.mkdir(parents=True)
        shutil.copyfile(PACKS / "desk-empty" / "hero.png", e / "hero.png")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_paper_scene_is_swapped_not_overlaid(self):
        asset = {"scene": "scenes/packs/neutral/hero.jpg", "pages": ["p.png"]}
        out = layouts.photo(asset, self.tmp, 600, 400)
        self.assertEqual(out.size, (600, 400))
        printed = asset.get("_printed_boxes") or []
        self.assertEqual(len(printed), 1, "the page should be PRINTED, not overlayed")
        # and the scene it printed on is the paperless one, not the photo's own sheet
        self.assertEqual(asset["_scene_swapped_from"], "scenes/packs/neutral/hero.jpg")
        self.assertFalse(pageprint.has_paper(Image.open(asset["_paperless_scene"])))

    def test_scene_that_looks_empty_but_is_not_in_the_pack_is_still_swapped(self):
        # neutral/two-d has big blank pads yet pageprint.has_paper() says False; detection is
        # not trusted, the pack is
        src = PACKS / "neutral" / "two-d.jpg"
        shutil.copyfile(src, self.tmp / "scenes" / "packs" / "neutral" / "two-d.jpg")
        shutil.copyfile(PACKS / "desk-empty" / "two-d.png",
                        self.tmp / "scenes" / "packs" / "desk-empty" / "two-d.png")
        asset = {"scene": "scenes/packs/neutral/two-d.jpg", "pages": ["p.png"]}
        out = layouts.photo(asset, self.tmp, 960, 640)
        self.assertEqual(out.size, (960, 640))
        self.assertEqual(asset["_scene_swapped_from"], "scenes/packs/neutral/two-d.jpg")
        # the kit desk's hero is the one slot whose middle is clear, so the swap lands there
        self.assertTrue(asset["_paperless_scene"].endswith("desk-empty/hero.png"),
                        asset["_paperless_scene"])

    def test_bank_scene_without_a_clean_desk_is_refused(self):
        shutil.rmtree(self.tmp / "scenes" / "packs" / "desk-empty")
        real, layouts._GLOBAL_PACK = layouts._GLOBAL_PACK, self.tmp / "no-such-pack"
        real_shared, layouts._SHARED_PACKS = layouts._SHARED_PACKS, self.tmp
        try:
            asset = {"scene": "scenes/packs/neutral/hero.jpg", "pages": ["p.png"]}
            with self.assertRaises(RuntimeError):
                layouts.photo(asset, self.tmp, 600, 400)
        finally:
            layouts._GLOBAL_PACK = real
            layouts._SHARED_PACKS = real_shared
            layouts._SHARED_PACKS = real_shared


class CoverIsBigger(unittest.TestCase):
    """Owner's rule: the cover shows the interior at least 20% larger than a normal panel."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        Image.new("RGB", (1275, 1651), "white").save(self.tmp / "p.png")
        d = self.tmp / "scenes" / "packs" / "desk-empty"
        d.mkdir(parents=True)
        shutil.copyfile(PACKS / "desk-empty" / "hero.png", d / "hero.png")
        self.base = "scenes/packs/desk-empty/hero.png"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _width(self, name):
        asset = {"name": name, "scene": self.base, "pages": ["p.png"]}
        layouts.photo(asset, self.tmp, 960, 1440)
        (x, y, w, h), = asset["_printed_boxes"]
        return w

    def test_cover_grows_at_least_20_percent(self):
        thumb, cover = self._width("thumb-1"), self._width("cover")
        self.assertGreaterEqual(cover / thumb, 1.20, "cover %d vs thumb %d" % (cover, thumb))

    def test_band_top_panel_still_gains_20_percent(self):
        # 1600x996 is the tightest panel in the set; the 0.96 cap must not eat the growth
        base = pageprint.rects((1600, 996), 1, dict(pageprint.DEFAULTS))[0][2]
        big = pageprint.rects((1600, 996), 1, dict(pageprint.DEFAULTS,
                                                   scale=pageprint.DEFAULTS["cover_scale"]))[0][2]
        self.assertGreaterEqual(big / base, 1.20)


if __name__ == "__main__":
    unittest.main()
