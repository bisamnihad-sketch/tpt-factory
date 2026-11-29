"""Guards for the rules that only existed as prose before they bit us.

Each test pins a failure that shipped: a cover that promised a skill the packet did not
teach, a listing whose "no crafts" promise read as craft content, and a stored vision
fail that could never be re-judged.
"""
import json
import tempfile
import unittest
from pathlib import Path

from tools.oakwonder import qa, thumbs


class PhraseTest(unittest.TestCase):
    def test_the_word_activities_appears_once_wherever_the_theme_puts_it(self):
        # "gratitude activities sel" used to render "GRATITUDE ACTIVITIES SEL ACTIVITIES"
        for theme in ("THANKSGIVING ACTIVITIES", "GRATITUDE ACTIVITIES SEL", "Thanksgiving activities preschool"):
            out = thumbs._phrase(theme)
            self.assertEqual(out.upper().count("ACTIVITIES"), 1, out)
            self.assertTrue(out.upper().endswith("ACTIVITIES"), out)

    def test_a_theme_without_the_word_gets_it(self):
        self.assertEqual(thumbs._phrase("Winter"), "Winter ACTIVITIES")


class NoCraftPromiseTest(unittest.TestCase):
    """A listing that promises no crafts must not fail the no-crafts rule."""

    def scan(self, text):
        scan = qa.NEGATED.sub(" ", text)
        return sorted({m.group(0) for m in __import__("re").finditer(qa.RULES["craft/cut-and-paste"], scan, __import__("re").I)})

    def test_a_no_crafts_promise_is_not_craft_content(self):
        for promise in ("Print and go. No crafts, no cutting, and no extra materials.",
                        "Zero cut-and-paste. No gluing.",
                        "Everything is pencil and paper, without scissors."):
            self.assertEqual(self.scan(promise), [], promise)

    def test_real_craft_content_is_still_caught(self):
        self.assertTrue(self.scan("Cut out the turkey and glue it to a paper plate."))


class RecheckOnceTest(unittest.TestCase):
    """A stored page fail gets exactly one fresh look, then it sticks."""

    def test_a_failed_page_is_reviewed_once_then_left_alone(self):
        from tools.oakwonder import autobuild
        b = Path(tempfile.mkdtemp())
        (b / "qa").mkdir()
        (b / "qa" / "pages.json").write_text(json.dumps({"pages": [
            {"n": 5, "kind": "activity", "sha": "abc", "vision": {"status": "fail", "note": "blank bottom"}}]}))
        rep = {"pages": [{"n": 5, "kind": "activity", "sha": "abc",
                          "vision": {"verdict": "fail", "note": "lower half blank"}}]}
        look, keep = autobuild.second_look(b, rep)
        self.assertIn(5, look)
        self.assertEqual(keep, [5])
        (b / "qa" / "rechecked.json").write_text(json.dumps(keep))
        again, _ = autobuild.second_look(b, rep)
        self.assertNotIn(5, again, "a page that had its second look must not be re-reviewed forever")

    def test_a_page_never_reviewed_is_still_picked_up(self):
        from tools.oakwonder import autobuild
        b = Path(tempfile.mkdtemp()); (b / "qa").mkdir()
        rep = {"awaiting_vision": [4, 6], "pages": [{"n": 1, "kind": "cover"}]}
        look, _ = autobuild.second_look(b, rep)
        self.assertEqual(look, [4, 6], "the draft cover must be skipped, the new pages are not")


if __name__ == "__main__":
    unittest.main()
