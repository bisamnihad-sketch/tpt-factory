"""Marketing composites print on the studio kit desk, never on an empty prop-less one.

A 2026-11-29 rule pushed every product onto `desk-bare` (nothing on the desk) to stop
page-on-page. Real builds then shipped covers the owner rejected: "wrong mockup background".
The kit pack (`desk-empty`: supplies at the edges, clear middle) is the Oak & Wonder look;
it may be printed on, a pack whose photos already carry paper may not.
"""
import unittest
from pathlib import Path

import _support
from oakwonder import layouts as L
from oakwonder import marketing_coral as MC


class MarketingPackPolicy(unittest.TestCase):
    def test_kit_desk_is_honoured(self):
        self.assertIn("desk-empty", L._APPROVED_PACKS)
        self.assertEqual(MC.BARE_PACK, "desk-empty")

    def test_a_paper_bearing_pack_is_redirected_to_the_kit_desk(self):
        paper_pack = Path(L._SHARED_PACKS) / "desk-bare-sheets" / "hero.png"
        if not paper_pack.is_file():
            self.skipTest("paper pack fixture is not in this checkout")
        got = L._paperless_scene(paper_pack, "desk-empty")
        self.assertIsNotNone(got)
        self.assertEqual(Path(got).parent.name, "desk-empty")

    def test_the_kit_desk_itself_is_returned_unchanged(self):
        kit = Path(L._SHARED_PACKS) / "desk-empty" / "hero.png"
        if not kit.is_file():
            self.skipTest("kit pack is not in this checkout")
        self.assertEqual(Path(L._paperless_scene(kit, "desk-empty")), kit)


if __name__ == '__main__':
    unittest.main()
