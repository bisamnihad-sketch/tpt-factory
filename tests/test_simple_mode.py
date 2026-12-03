"""Simple mode: only objective problems stop a build; opinions are notes; a stubborn page is replaced."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import _support  # noqa: F401,E402
import oakwonder.autobuild as AB   # noqa: E402
import oakwonder.content_check as CC   # noqa: E402
import oakwonder.heal as HL        # noqa: E402
import oakwonder.packet as PK      # noqa: E402


def act(t, title, **params):
    return {"type": t, "title": title, "skill": "s", "standard": "x", "why_this_level": "w", "params": params,
            "instr": "do it", "kind": "math"}


def content(acts, grade="PreK"):
    return {"title": f"T {grade}", "term": "t", "grade": grade, "grades": [grade], "slug": "t", "activity_pages": len(acts),
            "activities": acts, "thanks_line": "Thanks!"}


def run_check(c):
    d = Path(tempfile.mkdtemp(prefix="sm-")); (d / "content.json").write_text(json.dumps(c))
    return CC.check_content(d / "content.json")


class LenientChecksTest(unittest.TestCase):
    def dup(self):
        return content([act("trace_numbers", "Trace Numbers", numbers=[1, 2]), act("trace_numbers", "Trace Numbers", numbers=[1, 2])])

    def test_repeats_are_advice_by_default_and_errors_in_strict_mode(self):
        with mock.patch.dict(os.environ, {"TPT_STRICT_CHECKS": "0"}):
            r = run_check(self.dup())
            self.assertFalse([e for e in r["errors"] if "repeats the title" in e])
            self.assertTrue([w for w in r["warnings"] if "repeats the title" in w])
        with mock.patch.dict(os.environ, {"TPT_STRICT_CHECKS": "1"}):
            self.assertTrue([e for e in run_check(self.dup())["errors"] if "repeats the title" in e])

    def test_objective_problems_still_stop_the_build(self):
        bad = content([act("trace_numbers", "No numbers")])          # the renderer has nothing to draw
        bad["activity_pages"] = 3                                     # and the page count is wrong
        with mock.patch.dict(os.environ, {"TPT_STRICT_CHECKS": "0"}):
            errs = run_check(bad)["errors"]
        self.assertTrue(any("needs params.numbers" in e for e in errs))
        self.assertTrue(any("activities but activity_pages" in e for e in errs))

    def test_grade_label_opinions_do_not_stop_a_k_packet_with_prek_work(self):
        c = content([act("trace_numbers", "Trace 1", numbers=[1, 2, 3])], grade="K")
        with mock.patch.dict(os.environ, {"TPT_STRICT_CHECKS": "0"}):
            r = run_check(c)
        self.assertEqual([e for e in r["errors"] if "Kindergarten" in e or "PreK" in e], [])


class SimplePageTest(unittest.TestCase):
    def test_replacement_pages_pass_the_hard_checks_for_every_grade(self):
        for grade in ("PreK", "K", "1st", "2nd"):
            c = content([act("category_sort", f"Sort {i}", items=[]) for i in range(3)], grade=grade)
            msg = HL.simple_page(c, 2)
            self.assertIn("replaced activity #2", msg)
            self.assertEqual(PK.preflight(c), [], grade)
            self.assertIn(c["activities"][1]["type"], PK.TYPES)
            with mock.patch.dict(os.environ, {"TPT_STRICT_CHECKS": "0"}):
                errs = run_check(c)["errors"]
            self.assertFalse([e for e in errs if "#2" in e or "p2" in e], (grade, errs))

    def test_out_of_range_page_is_left_alone(self):
        c = content([act("trace_numbers", "A", numbers=[1])])
        self.assertEqual(HL.simple_page(c, 5), "")


class NotesTest(unittest.TestCase):
    def test_opinions_become_notes_and_pass(self):
        d = Path(tempfile.mkdtemp(prefix="sm-"))
        out = AB._advisory(d, "page look", [(3, "fail", "the sort needs reading labels"), (4, "pass", "fine")])
        self.assertEqual([v[1] for v in out], ["pass", "pass"])
        self.assertIn("advisory", out[0][2])
        notes = json.loads((d / "qa" / "notes.json").read_text())
        self.assertEqual(notes[0]["kind"], "page look")
        AB._note(d, "page look", "3: the sort needs reading labels")       # no duplicates
        self.assertEqual(len(json.loads((d / "qa" / "notes.json").read_text())), 1)


if __name__ == "__main__":
    unittest.main()
