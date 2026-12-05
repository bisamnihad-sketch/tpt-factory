"""Answer-key marks must stay inside the answer space.

Owner rule (gingerbread-man build, 2026-11-28): the match-the-sentences key stays exactly as it
shipped - one line per pair, none of it reworked. The written-word keys are the ones that must not
spill: their answers are typed text, so a long word can run past the line it belongs to.
"""
from __future__ import annotations

import re
import unittest

import _support  # noqa: F401

from oakwonder import packet as PK


class _Art:
    """Stand-in for the art provider: these tests only look at overlay geometry."""

    def img(self, *a, **k):
        return ""


class MatchKeyIsFrozen(unittest.TestCase):
    """The owner reviewed this key and wants it left alone - pin it so nobody 'improves' it again."""

    def test_one_line_per_pair(self):
        for n in (2, 3, 4):
            items = [{"sentence": f"S{i}.", "art": f"a{i}"} for i in range(n)]
            o = PK.act_read_and_match(_Art(), {"items": items})(False)[1]
            self.assertEqual(len(re.findall(r"<line", o)), n, f"{n} items: expected one answer line each")
            self.assertNotIn("<ellipse", o, "the match key must draw lines, not numbered markers")


class WrittenAnswerFitsItsLine(unittest.TestCase):
    """The owner's complaint: written answers ("Story Character") did not respect the answer area."""

    def _overlay(self, answer):
        items = [{"before": "This is a", "after": "of the story.", "answer": answer, "art": "gingerbread"}]
        return PK.act_fill_in_the_blank(_Art(), {"items": items})(False)[1]

    def test_a_long_answer_is_shrunk_to_the_blank(self):
        o = self._overlay("Story Character")
        sizes = [int(v) for v in re.findall(r"font-size='(\d+)'", o)]
        self.assertTrue(sizes)
        self.assertLessEqual(min(sizes), 22, "a 15-letter answer still renders too large for a 160px blank")

    def test_a_short_answer_keeps_the_house_size(self):
        o = self._overlay("pan")
        self.assertIn("font-size='44'", o, "short answers should not be shrunk for no reason")
