"""A page must use its sheet: rows fill the work band, and sparse content is refused.

The defect this locks down: the PreK packet shipped with Count the Pies at 1 of 4 count sets
(23% of the printable area used), Turkey Patterns at 2 rows, Big Letter Tracing at 3 letters,
and every page passed every gate - the ink check only asked "is this page blank?", the grade
review only judged difficulty, and the canonical content template itself shipped 1-item pages.

Two guarantees are tested here:
  1. geometry - for every built-in type, fill_rows() spreads its rows across the whole band,
     so a page reads full instead of top-heavy with white underneath;
  2. policy   - grade.check_reps() refuses content too thin to fill the page, and the derived
     minimums agree with the live renderers (a layout change cannot silently loosen the gate).
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

import _support  # noqa: F401  (sets up import paths + isolated env)

from oakwonder import grade as GR
from oakwonder import packet as PK

SKIP_TYPES = {"maze", "color_by_code", "word_search", "custom_svg", "sentence_starter", "list_writing"}


def _art() -> PK.Art:
    from PIL import Image
    d = Path(tempfile.mkdtemp(prefix="fill-art-"))
    for n in ("turkey", "pie", "leaf", "acorn", "corn", "pumpkin"):
        Image.new("RGBA", (64, 64), (255, 255, 255, 0)).save(d / f"{n}.png")
    return PK.Art(d)


def _lowest_y(svg: str) -> float:
    """Lowest drawing coordinate in an SVG fragment (y, y1/y2, cy)."""
    import re
    vals = []
    for pat in (r"y='(-?[\d.]+)'", r"y[12]='(-?[\d.]+)'", r"cy='(-?[\d.]+)'"):
        vals += [float(m) for m in re.findall(pat, svg)]
    return max(vals) if vals else 0.0


# params with enough items to fill the page, per type
FULL = {
    "trace_numbers": {"numbers": [1, 2, 3, 4, 5, 6]},
    "count_and_circle": {"items": [{"art": "pie", "count": 3, "choices": [2, 3, 4]}] * 3},
    "count_and_write": {"items": [{"art": "pie", "count": 3}] * 4},
    "pattern_ab": {"rows": [{"seq": ["leaf", "acorn", "leaf", "acorn"],
                             "choices": ["leaf", "acorn"], "answer": "leaf"}] * 3},
    "match_same": {"art": ["turkey", "pie", "acorn"], "order": [2, 0, 1]},
    "trace_words": {"words": [{"word": "T", "art": "turkey"}] * 4},
    "trace_and_copy_words": {"words": [{"word": "leaf", "art": "leaf"}] * 3},
    "trace_sentences": {"sentences": [{"sentence": "I see a pie.", "art": "pie"}] * 3},
    "label_picture": {"items": [{"art": "pie", "word": "pie"}] * 6},
    "category_sort": {"categories": ["Round", "Pointy"], "cue_art": ["pie", "corn"],
                      "items": [{"art": "pie", "label": "pie", "category": "Round"}] * 4},
    "sequence_123": {"rows": [[["turkey", 1], ["pie", 2], ["acorn", 3]]] * 2},
    "ten_frames": {"items": [{"count": 4, "art": "turkey"}] * 3},
    "addition_pictures": {"items": [{"art": "turkey", "a": 2, "b": 3}] * 3},
    "subtraction_crossout": {"items": [{"art": "leaf", "total": 5, "take_away": 2}] * 3},
    "number_line_jumps": {"max_num": 10, "items": [{"a": 3, "b": 4, "op": "+", "art": "turkey"}] * 3},
    "number_bonds": {"items": [{"whole": 5, "part1": 2, "part2": 3, "missing": "whole", "art": "acorn"}] * 4},
    "compare_quantities": {"items": [{"left_art": "turkey", "left_count": 5,
                                      "right_art": "pie", "right_count": 3}] * 3},
    "missing_numbers": {"rows": [[1, 2, None, 4, 5]] * 3, "art": "acorn"},
    "syllable_clap": {"items": [{"art": "pie", "word": "pie", "syllables": 1}] * 4},
    "letter_sound_write": {"items": [{"art": "pie", "word": "pie", "answer": "p"}] * 4},
    "read_and_match": {"items": [{"sentence": "I see a pie.", "art": "pie"}] * 3},
    "fill_in_the_blank": {"items": [{"before": "I see a", "after": ".", "answer": "pie", "art": "pie"}] * 3},
    "picture_sentence": {"items": [{"art": "pie", "sample": "The pie is hot."}] * 3},
    "fix_sentence": {"items": [{"wrong": "i see a pie", "right": "I see a pie."}] * 4},
}


class RowsFillThePage(unittest.TestCase):
    def test_every_type_draws_into_the_bottom_half_of_the_band(self):
        """A full plan must reach the lower band, not stop a third of the way down."""
        art = _art()
        floor = PK.WORK_TOP + (PK.WORK_BOT - PK.WORK_TOP) * 0.75
        for t, params in FULL.items():
            with self.subTest(type=t):
                fn = PK.TYPES[t](art, params)
                body, _ = fn(False)
                self.assertGreaterEqual(_lowest_y(body), floor,
                                        f"{t} leaves the bottom of the page blank")

    def test_one_row_would_leave_the_page_blank(self):
        """The bug's shape: a single row covered only a quarter of the band."""
        self.assertLess(PK.rows_fill(1, 186), 0.45)
        self.assertGreaterEqual(PK.rows_fill(PK.min_rows(186), 186), 0.92)

    def test_rows_are_ordered_and_inside_the_band(self):
        for n in range(1, 7):
            rows = PK.fill_rows(n, 184)
            self.assertEqual(len(rows), n)
            self.assertGreaterEqual(rows[0][0], PK.WORK_TOP - 0.5)
            self.assertLessEqual(rows[-1][0] + rows[-1][1], PK.WORK_BOT + 0.5)
            for a, b in zip(rows, rows[1:]):
                self.assertLess(a[0] + a[1], b[0], "rows must not overlap")

    def test_min_rows_matches_the_rendered_capacity_table(self):
        """The gate's minimums are derived from this table; it must cover every layout."""
        for t in FULL:
            with self.subTest(type=t):
                self.assertIn(t, GR.REPS, f"{t} has no REPS entry, so check_reps ignores it")
        for t, (nominal, per) in GR.REPS.items():
            self.assertIn(t, PK.TYPES, f"REPS lists {t}, which no renderer implements")
            self.assertGreaterEqual(PK.min_rows(nominal) * per, 2,
                                    f"{t} would accept a single-row page")


class SparseContentIsRefused(unittest.TestCase):
    def _content(self, **acts):
        return {"slug": "t", "title": "T", "term": "t", "grade": "PreK", "grades": ["PreK"],
                "activities": [{"type": t, "title": t, "params": p} for t, p in acts.items()]}

    def test_the_shipped_defect_is_caught(self):
        """Exactly the pages the owner flagged: 1 count set, 2 pattern rows, 3 letters."""
        c = self._content(
            count_and_circle={"items": [{"art": "pie", "count": 3, "choices": [2, 3, 4]}]},
            pattern_ab={"rows": [{"seq": ["leaf", "acorn", "leaf", "acorn"],
                                  "choices": ["leaf", "acorn"], "answer": "leaf"}] * 2},
            trace_words={"words": [{"word": "T", "art": "turkey"},
                                   {"word": "P", "art": "pie"},
                                   {"word": "L", "art": "leaf"}]},
        )
        errs = GR.check_reps(c)
        self.assertEqual(len(errs), 3, errs)
        for e in errs:
            self.assertIn("print blank", e)

    def test_filled_content_passes(self):
        c = self._content(
            count_and_circle={"items": [{"art": "pie", "count": 3, "choices": [2, 3, 4]}] * 3},
            pattern_ab={"rows": [{"seq": ["leaf", "acorn", "leaf", "acorn"],
                                  "choices": ["leaf", "acorn"], "answer": "leaf"}] * 3},
            trace_words={"words": [{"word": w, "art": "turkey"} for w in "TPLA"]},
            trace_numbers={"numbers": [1, 2, 3, 4, 5]},
            category_sort={"categories": ["Round", "Pointy"], "cue_art": ["pie", "corn"],
                           "items": [{"art": "pie", "label": "pie", "category": "Round"}] * 4},
        )
        self.assertEqual(GR.check_reps(c), [])

    def test_prek_tracing_may_stop_at_five(self):
        """PreK traces 1-5, so a 5-numeral page is full and must not be refused."""
        c = self._content(trace_numbers={"numbers": [1, 2, 3, 4, 5]})
        self.assertEqual(GR.check_reps(c), [])

    def test_content_check_and_qa_both_enforce_it(self):
        from oakwonder import content_check as CC
        c = self._content(count_and_circle={"items": [{"art": "pie", "count": 3, "choices": [2, 3, 4]}]})
        c["activity_pages"] = 1
        c["activities"][0].update({"skill": "counting", "standard": "K.CC.B.5",
                                   "why_this_level": "Counts to 5."})
        p = Path(_support.tmpdir("reps")) / "content.json"
        p.write_text(json.dumps(c), encoding="utf-8")
        res = CC.check_content(p)
        self.assertFalse(res["ok"])
        self.assertTrue(any("print blank" in e for e in res["errors"]), res["errors"])

    def test_overlong_sentence_and_missing_sequence_rows_are_caught_before_render(self):
        """A sentence that cannot fit its box, or a sequence page with no rows, must fail in
        content_check with a clear message - not crash the renderer with a KeyError or overflow."""
        from oakwonder import content_check as CC
        c = self._content(
            read_and_match={"items": [{"sentence": "The big brown squirrel carries a heavy acorn up the tall "
                                                   "tree and then looks for another one to hide.", "art": "pie"}]},
            sequence_123={},
        )
        c["activity_pages"] = 2
        for a in c["activities"]:
            a.update({"skill": "reading", "standard": "K.RF.1", "why_this_level": "Fits PreK."})
        p = Path(_support.tmpdir("reps-overflow")) / "content.json"
        p.write_text(json.dumps(c), encoding="utf-8")
        res = CC.check_content(p)
        self.assertFalse(res["ok"])
        self.assertTrue(any("will not fit its box" in e for e in res["errors"]), res["errors"])
        self.assertTrue(any("needs params.rows" in e for e in res["errors"]), res["errors"])


if __name__ == "__main__":
    unittest.main()
