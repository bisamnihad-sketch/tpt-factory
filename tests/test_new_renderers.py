"""The four renderers built to close the declared curriculum gaps.

Each test pins the contract the answer key depends on: the activity page carries no
red marks, the key page carries them, and the key mark lands on the thing the child
was asked to produce. A renderer that draws a beautiful page but puts the key
somewhere else is worse than a missing page, because it sells.
"""
from __future__ import annotations

import unittest
from pathlib import Path

import _support  # noqa: F401

from oakwonder import packet as PK

WP = {"items": [
    {"story": "Mia has 6 snowballs. She finds 3 more. How many does she have now?",
     "answer": "9"},
    {"story": "There are 12 mittens on the line and 5 fall off.", "answer": "7"},
]}
RHYME = {"rows": [
    {"word": "cat", "choices": [{"word": "hat", "rhyme": True}, {"word": "dog"}, {"word": "sun"}]},
    {"word": "cake", "choices": [{"word": "dog"}, {"word": "lake", "rhyme": True}, {"word": "sun"}]},
]}
BLEND = {"bank": ["bl", "fl", "pl"], "items": [
    {"word": "flag", "answer": "fl"}, {"word": "plant", "answer": "pl"}]}
CVCE = {"mode": "cvce", "items": [{"word": "cake", "answer": "e"}, {"word": "bike", "answer": "e"}]}
VOWEL = {"items": [{"word": "rain", "misspell": "raen"}, {"word": "cake", "misspell": "caik"}]}


class NoArt:
    def img(self, *a, **k):
        return "<rect width='10' height='10'/>"


class Render(unittest.TestCase):
    def _both(self, typ, params):
        fn = PK.TYPES[typ](NoArt(), PK.normalise_params(params))
        return fn(False), fn(True)

    def test_all_four_are_registered(self):
        for t in ("word_problem", "rhyme", "blends_cvce", "vowel_teams"):
            self.assertIn(t, PK.TYPES)

    def test_activity_body_carries_no_red(self):
        # the caller renders fn(False) and keeps only the body, so the mark must live in
        # the overlay half only - never in the page itself
        for t, p in (("word_problem", WP), ("rhyme", RHYME), ("blends_cvce", BLEND),
                     ("vowel_teams", VOWEL)):
            (body, overlay), _ = self._both(t, p)
            self.assertTrue(body, t)
            self.assertNotIn(PK.ANSWER, body, f"{t} draws answers into the activity page")
            self.assertIn(PK.ANSWER, overlay, f"{t} key page has no answer marks")

    def test_key_page_marks_every_answer(self):
        marks = {
            "word_problem": lambda ov: ov.count("fill='" + PK.ANSWER + "'"),
            "rhyme": lambda ov: ov.count("<ellipse"),
            "blends_cvce": lambda ov: ov.count("fill='" + PK.ANSWER + "'"),
            "vowel_teams": lambda ov: ov.count("<ellipse"),
        }
        for t, p, n in (("word_problem", WP, 2), ("rhyme", RHYME, 2),
                        ("blends_cvce", BLEND, 2), ("vowel_teams", VOWEL, 2)):
            _, (body, ov) = self._both(t, p)
            self.assertEqual(marks[t](ov), n, f"{t} key marks {marks[t](ov)} answers, expected {n}")

    def test_rhyme_circles_exactly_one_choice_per_row(self):
        _, (_body, ov) = self._both("rhyme", RHYME)
        self.assertEqual(ov.count("<ellipse"), len(RHYME["rows"]))

    def test_blend_blank_width_follows_the_answer(self):
        body, _ = self._both("blends_cvce", {"bank": ["bl", "sn"], "items": [
            {"word": "snowball", "answer": "sn"}, {"word": "blizzard", "answer": "bl"}]})[0]
        self.assertIn("owball", body)

    def test_cvce_mode_writes_the_final_letter_only(self):
        (body, _), (_, ov) = self._both("blends_cvce", CVCE)
        self.assertIn("cak", body)
        self.assertEqual(ov.count("fill='" + PK.ANSWER + "'"), 2)

    def test_long_story_is_refused_not_clipped(self):
        bad = {"items": [{"story": "word " * 90, "answer": "1"}]}
        fn = PK.TYPES["word_problem"](NoArt(), PK.normalise_params(bad))
        with self.assertRaises(ValueError):
            fn(False)


class Preflight(unittest.TestCase):
    """The gate must catch bad params before art is spent, not during the render."""

    def _msgs(self, typ, params):
        return PK.preflight({"activities": [{"type": typ, "title": "T", "instr": "i", "params": params}]})

    def test_word_problem_needs_story_and_answer(self):
        msgs = self._msgs("word_problem", {"items": [{"story": "", "answer": ""}]})
        self.assertTrue(any("no story" in m for m in msgs), msgs)
        self.assertTrue(any("no answer" in m for m in msgs), msgs)

    def test_rhyme_needs_exactly_one_rhyme(self):
        two = {"rows": [{"word": "cat", "choices": [{"word": "hat", "rhyme": True},
                                                   {"word": "bat", "rhyme": True}, {"word": "sun"}]}]}
        self.assertTrue(any("exactly one rhyming" in m for m in self._msgs("rhyme", two)))
        same = {"rows": [{"word": "cat", "choices": [{"word": "cat", "rhyme": True}, {"word": "sun"}]}]}
        self.assertTrue(any("not a rhyme" in m for m in self._msgs("rhyme", same)))

    def test_blend_answer_must_be_a_prefix(self):
        msgs = self._msgs("blends_cvce", {"items": [{"word": "flag", "answer": "ag"}]})
        self.assertTrue(any("does not start" in m for m in msgs), msgs)

    def test_cvce_answer_must_be_the_final_letter(self):
        msgs = self._msgs("blends_cvce", {"mode": "cvce", "items": [{"word": "cake", "answer": "k"}]})
        self.assertTrue(any("final letter" in m for m in msgs), msgs)

    def test_vowel_teams_rejects_identical_spellings(self):
        msgs = self._msgs("vowel_teams", {"items": [{"word": "rain", "misspell": "rain"}]})
        self.assertTrue(any("same spelling" in m for m in msgs), msgs)

    def test_clean_params_produce_no_messages(self):
        self.assertEqual(self._msgs("word_problem", WP), [])
        self.assertEqual(self._msgs("rhyme", RHYME), [])
        self.assertEqual(self._msgs("blends_cvce", BLEND), [])
        self.assertEqual(self._msgs("vowel_teams", VOWEL), [])


class CurriculumWiring(unittest.TestCase):
    def test_new_types_teach_the_skills_they_were_built_for(self):
        from oakwonder import curriculum as CU
        self.assertIn("word_problem", CU.mechanics_for("operations.word_problem"))
        self.assertIn("rhyme", CU.mechanics_for("phonics.rhyme"))
        self.assertIn("blends_cvce", CU.mechanics_for("phonics.blends_cvce"))
        self.assertIn("vowel_teams", CU.mechanics_for("phonics.vowel_teams"))


if __name__ == "__main__":
    unittest.main()
