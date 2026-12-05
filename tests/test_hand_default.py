"""Owner rule (2026-11-28): the child's hand is never drawn in marketing art.

The hand was ON by default; it is now OFF, and only an explicit admin switch-on brings it back.
The empty-desk print pipeline has no hand to photograph, so a default-on rule only produced
"expected-missing" noise and vision QA failures.
"""
from __future__ import annotations

import unittest

import _support  # noqa: F401

from oakwonder import brand_profile as BP
from oakwonder import style_extract as SE


class HandDefault(unittest.TestCase):
    def test_analyzer_cannot_turn_the_hand_on(self):
        orig = SE.gemini
        SE.gemini = lambda paths, prefs, stats: {"hand_in_photo": True, "template": "band-top"}
        try:
            sig = SE.analyze([], prefs="clean minimal", use_gemini=True)["signature"]
        finally:
            SE.gemini = orig
        self.assertIs(sig["hand"], False)

    def test_clean_signature_defaults_false(self):
        self.assertIs(BP.clean_signature({"template": "band-top"})["hand"], False)
        self.assertIs(BP.clean_signature({"template": "band-top", "hand": True,
                                          "source": "analyzed"})["hand"], False)

    def test_admin_can_switch_it_on_explicitly(self):
        s = BP.clean_signature({"template": "band-top", "hand": True, "hand_on_by": "admin"})
        self.assertIs(s["hand"], True)
        self.assertEqual(s.get("hand_on_by"), "admin")

    def test_profile_default(self):
        self.assertIs(BP.normalise({})["hand_with_pencil"], True)


if __name__ == "__main__":
    unittest.main()
