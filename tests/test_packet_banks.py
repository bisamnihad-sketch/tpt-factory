"""Word-bank layout must never overlap, whatever the writer puts in it.

Builds d1671e04 / 0a48401a burned their whole time cap in a page-check loop because
`act_sentence_starter` spaced bank words on a fixed 560/n grid and ignored their width:
six words at 22px landed on top of each other, vision rejected the page, the agent
regenerated it, and the cycle repeated until the cap killed the build.
"""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from oakwonder import packet as PK  # noqa: E402

LONG = ["thanksgiving", "grandparents", "cornucopia", "celebration", "harvest", "family"]


def _texts(svg):
    """(string, left, right, baseline_y, size) for every <text> in the body."""
    out = []
    for x, y, fs, anchor, s in re.findall(
            r"<text x='([-0-9.]+)' y='([-0-9.]+)'[^>]*font-size='(\d+)'[^>]*"
            r"text-anchor='(\w+)'[^>]*>([^<]*)</text>", svg):
        x, fs = float(x), int(fs)
        w = PK._tw(s, fs)
        left = x if anchor == "start" else x - w / 2.0
        out.append((s, left, left + w, float(y), fs))
    return out


class FitRows(unittest.TestCase):
    def test_long_bank_stays_inside_and_never_overlaps_on_a_row(self):
        rows, size = PK._fit_rows(LONG, 524)
        self.assertLessEqual(len(rows), 2)
        for row in rows:
            self.assertLessEqual(sum(w for _, _, w in row), 524 + 1e-6)
            for i, (wa, xa, ww) in enumerate(row):
                self.assertGreaterEqual(xa - ww / 2.0, -1e-6)
                for wb, xb, wwb in row[i + 1:]:
                    self.assertLessEqual(xa + ww / 2.0, xb - wwb / 2.0,
                                         "%r overlaps %r" % (wa, wb))

    def test_short_bank_stays_on_one_row_at_full_size(self):
        rows, size = PK._fit_rows(["cat", "dog", "sun"], 524)
        self.assertEqual(len(rows), 1)
        self.assertEqual(size, 22)

    def test_many_words_wrap_before_they_shrink_below_readable(self):
        rows, size = PK._fit_rows(["snowman", "mittens", "cocoa", "sled", "scarf", "boots"], 524)
        self.assertLessEqual(len(rows), 2)
        self.assertGreaterEqual(size, 14)

    def test_absurd_input_is_squeezed_not_dropped(self):
        words = ["supercalifragilistic"] * 6
        rows, size = PK._fit_rows(words, 300)
        self.assertEqual(sum(len(r) for r in rows), 6)
        self.assertGreaterEqual(size, 14)


class FitSize(unittest.TestCase):
    def test_short_string_keeps_its_size(self):
        self.assertEqual(PK._fit_size("cat", 24, 664), 24)

    def test_long_string_shrinks_until_it_fits(self):
        s = "   \u2022   ".join(LONG)
        size = PK._fit_size(s, 24, 664)
        self.assertLessEqual(PK._tw(s, size), 664)
        self.assertLess(size, 24)


class SentenceStarterPage(unittest.TestCase):
    class _Art:
        def img(self, *a, **k):
            return ""

    def _svg(self, words):
        p = {"starter": "In November I am thankful for ", "words": words}
        body, _key = PK.act_sentence_starter(self._Art(), p)(False)
        return _texts(body)

    def test_no_two_words_collide(self):
        body = self._svg(LONG)
        words = [t for t in body if t[0] in LONG]
        self.assertEqual(len(words), len(LONG))
        for i, (sa, la, ra, ya, _) in enumerate(words):
            self.assertGreaterEqual(la, 214 - 1)
            self.assertLessEqual(ra, 738 + 1)
            for sb, lb, rb, yb, _ in words[i + 1:]:
                same_row = abs(ya - yb) < 1
                if same_row:
                    self.assertFalse(ra > lb and rb > la, "%r overlaps %r" % (sa, sb))

    def test_label_is_clear_of_the_words(self):
        body = self._svg(LONG)
        label = [t for t in body if t[0] == "Word Bank"][0]
        for t in body:
            if t[0] in LONG:
                self.assertGreaterEqual(t[1], label[2])

    def test_single_word_bank_still_renders(self):
        body = self._svg(["harvest"])
        self.assertEqual([t[0] for t in body if t[0] == "harvest"], ["harvest"])


if __name__ == "__main__":
    unittest.main()
