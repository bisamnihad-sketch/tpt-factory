"""Fix 1: the child's hand is on by default; only an explicit admin switch-off sticks."""
from __future__ import annotations

import unittest

import _support  # noqa: F401

from oakwonder import brand_profile as BP
from oakwonder import style_extract as SE


class HandDefault(unittest.TestCase):
    def test_analyzer_never_turns_hand_off(self):
        orig = SE.gemini
        SE.gemini = lambda paths, prefs, stats: {"hand_in_photo": False, "template": "band-top"}
        try:
            sig = SE.analyze([], prefs="clean minimal", use_gemini=True)["signature"]
        finally:
            SE.gemini = orig
        self.assertIs(sig["hand"], True)

    def test_clean_signature_defaults_true(self):
        self.assertIs(BP.clean_signature({"template": "band-top"})["hand"], True)
        # an analyzer False without the admin marker is reset to True
        self.assertIs(BP.clean_signature({"template": "band-top", "hand": False, "source": "analyzed"})["hand"], True)

    def test_admin_can_switch_off(self):
        s = BP.clean_signature({"template": "band-top", "hand": False, "hand_off_by": "admin"})
        self.assertIs(s["hand"], False)
        self.assertEqual(s.get("hand_off_by"), "admin")

    def test_profile_default(self):
        self.assertIs(BP.normalise({})["hand_with_pencil"], True)


if __name__ == "__main__":
    unittest.main()
