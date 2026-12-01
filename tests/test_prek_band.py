"""PreK plans may not use letter-sound pages.

A real PreK order was approved with two beginning_sound pages and died at the grade gate
after content and art were already paid for. The planner's allowed list, the plan validator
and the content checker now agree with grade.ANCHORS: letter sounds are Kindergarten.
"""
import unittest

import _support
from oakwonder import blueprints as BP
from oakwonder import grade as GR


def bp_with(t):
    return {"key": "A", "name": "PreK plan", "activities": [
        {"type": t, "title": "First Sounds", "skill": "phonics", "kind": "literacy",
         "standard": "PK.ELA", "why_this_level": "sound work", "art": "gift"}]}


class PrekBand(unittest.TestCase):
    def test_beginning_sound_is_not_a_prek_page(self):
        self.assertNotIn("beginning_sound", BP.allowed_types("prek"))
        self.assertIn("beginning_sound", BP.allowed_types("k"))

    def test_prek_writing_types_are_dotted_model_only(self):
        # A "writing activities preschool" order needs >=50% writing pages, and the
        # band is the ceiling for that: PreK writing is tracing a dotted model or
        # labeling from a bank, never independent writing. Band and checker agree.
        for t in ("trace_words", "trace_and_copy_words", "trace_sentences", "label_picture"):
            self.assertIn(t, BP.allowed_types("prek"), t)
            content = {"slug": "x", "term": "december writing activities preschool",
                       "grade": "PreK",
                       "activities": [{"type": t, "title": "Write It", "skill": "writing",
                                       "kind": "writing", "params": {}}]}
            self.assertEqual(GR.check_bands(content), [], (t, GR.check_bands(content)))

    def test_repair_retypes_it(self):
        bp = bp_with("beginning_sound")
        notes = BP.fix_types(bp, "prek")
        self.assertTrue(notes)
        self.assertNotEqual(bp["activities"][0]["type"], "beginning_sound")
        self.assertIn(bp["activities"][0]["type"], BP.allowed_types("prek"))

    def test_content_check_flags_it_on_a_prek_packet(self):
        content = {"slug": "x", "term": "gifts", "grade": "PreK",
                   "activities": [{"type": "beginning_sound", "title": "First Sounds",
                                   "skill": "phonics", "params": {}}]}
        issues = GR.check_bands(content)
        self.assertTrue(any("Kindergarten" in s for s in issues), issues)


if __name__ == '__main__':
    unittest.main()
