"""Answer-key marks must stay inside the answer space.

Two real regressions from the gingerbread-man build (2026-11-28): the match key drew long crossing
lines that read as overlap, and the category-sort oval was wider than its pill, bleeding into the
other choice. These tests fail if either comes back.
"""
from __future__ import annotations

import re
import unittest

import _support  # noqa: F401

from oakwonder import packet as PK


class _Art:
    """Stand-in for the art provider: the tests only look at the overlay geometry."""

    def img(self, *a, **k):
        return ""


class MatchKeyStaysReadable(unittest.TestCase):
    def _overlay(self, n: int):
        items = [{"sentence": f"Sentence {i+1}.", "art": f"art{i}"} for i in range(n)]
        fn = PK.act_read_and_match(_Art(), {"items": items})
        return fn(False)[1]

    def test_key_uses_numbers_not_crossing_lines(self):
        for n in (2, 3, 4):      # the activity caps at 4 rows by design
            o = self._overlay(n)
            self.assertNotIn("<line", o, f"{n} items: the key still draws lines that can cross")
            self.assertEqual(len(re.findall(r"<ellipse", o)), 2 * n, f"{n} items: want a marker at each end")
            nums = re.findall(r">(\d+)</text>", o)
            self.assertEqual(sorted(set(nums)), sorted({str(i + 1) for i in range(n)}))

    def test_rows_are_capped_at_four(self):
        o = self._overlay(6)
        self.assertEqual(len(re.findall(r"<ellipse", o)), 8, "more than four rows rendered")

    def test_every_pair_is_numbered_once_per_side(self):
        o = self._overlay(4)
        nums = re.findall(r">(\d+)</text>", o)
        self.assertEqual(nums.count("1"), 2, "a number must appear exactly twice: sentence + picture")


class CategoryOvalFitsItsPill(unittest.TestCase):
    def test_oval_is_narrower_than_the_pill(self):
        items = [{"art": f"a{i}", "label": f"item{i}", "category": "Story Character" if i % 2 else "Kitchen Tool"}
                 for i in range(4)]
        fn = PK.act_category_sort(_Art(), {"categories": ["Story Character", "Kitchen Tool"], "items": items})
        o = fn(False)[1]
        rx = [float(v) for v in re.findall(r"rx='([\d.]+)'", o)]
        self.assertTrue(rx, "the key drew no ovals")
        for r in rx:
            self.assertLessEqual(r * 2, 142 - 8, "oval wider than its 142px pill: it bleeds into the other choice")


if __name__ == "__main__":
    unittest.main()
