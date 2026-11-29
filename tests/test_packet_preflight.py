"""Unrenderable content must fail before anything is drawn.

The old failure path was: render → vision rejects → writer regenerates → same page → loop
until the time cap. `packet.preflight` moves that discovery in front of the renderer and
names the activity and the fix.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from oakwonder import packet as PK  # noqa: E402


def _content(**act):
    base = {"slug": "t", "activity_pages": 1, "pages": 4,
            "activities": [dict({"type": "sentence_starter", "title": "Starters",
                                 "instr": "Write three sentences.",
                                 "params": {"starter": "I am thankful for ",
                                            "words": ["family", "friends", "food"]}}, **act)]}
    return base


class Preflight(unittest.TestCase):
    def test_a_normal_page_passes(self):
        self.assertEqual(PK.preflight(_content()), [])

    def test_too_many_bank_words_is_named(self):
        words = ["thanksgiving", "grandparents", "cornucopia", "celebration", "harvest", "family", "autumn"]
        probs = PK.preflight(_content(params={"starter": "x", "words": words}))
        self.assertTrue(any("band holds 6" in p for p in probs), probs)

    def test_unfittable_words_are_named(self):
        words = ["supercalifragilisticexpialidocious", "uncharacteristically",
                 "counterrevolutionaries", "internationalization",
                 "institutionalization", "mischaracterization"]
        probs = PK.preflight(_content(params={"starter": "x", "words": words}))
        self.assertTrue(any("will not fit" in p for p in probs), probs)

    def test_instruction_count_must_match_the_lines(self):
        probs = PK.preflight(_content(instr="Write five thankful sentences."))
        self.assertTrue(any("has 3 lines" in p for p in probs), probs)

    def test_list_writing_lines_follow_the_instruction(self):
        c = _content(type="list_writing", instr="Write six foods you ate.",
                     params={"bank": ["turkey", "pie"], "lines": 4})
        probs = PK.preflight(c)
        self.assertTrue(any("set params.lines to 6" in p for p in probs), probs)

    def test_overlong_choice_is_named(self):
        c = _content(type="reading_comprehension", instr="Read.",
                     params={"questions": [{"q": "Why?", "choices": ["because the pilgrims were hungry and cold", "b", "c"]}]})
        probs = PK.preflight(c)
        self.assertTrue(any("172 px box even at 14px" in p for p in probs), probs)

    def test_build_raises_before_rendering(self):
        words = ["a"] * 8
        c = _content(params={"starter": "x", "words": words})
        d = Path(tempfile.mkdtemp(prefix="preflight-"))     # never rely on a stale scratch file
        (d / "bad.json").write_text(json.dumps(c), encoding="utf-8")
        with self.assertRaises(PK.ContentError) as ctx:
            PK.build(d / "bad.json", d / "out-raises")
        self.assertTrue(ctx.exception.problems)


class Count(unittest.TestCase):
    def test_word_and_digit_forms(self):
        self.assertEqual(PK._asked_count("Write six sentences."), 6)
        self.assertEqual(PK._asked_count("Draw 4 things"), 4)
        self.assertIsNone(PK._asked_count("Draw your favourite part"))


if __name__ == "__main__":
    unittest.main()
