"""Curriculum map + coverage gate.

Why these tests exist: the map is now the only place that says what a packet
teaches. If a renderer name in the map is not a real renderer, the planner is
told to use a page that cannot be drawn. If the gate lets a one-strand packet
through, "math and literacy" is a label again. And if the legacy cutover stops
working, rebuilding a sold packet fails on a rule that did not exist when it
was made.
"""
from __future__ import annotations

import json
import os
import time
import unittest
from pathlib import Path
from unittest import mock

import _support  # noqa: F401  (import paths + isolated env)

from oakwonder import curriculum as CU, packet as PK


def _act(type_, code=None, title="Page", instr="Do the task.", standard=""):
    return {"type": type_, "title": title, "instr": instr, "skill": "x",
            "kind": "math", "standard": standard, "why_this_level": "y",
            "skill_code": code, "params": {}}


K_SET = [
    ("count_and_circle", "number.count_sets"), ("count_and_write", "number.count_sets"),
    ("ten_frames", "number.count_sets"), ("number_bonds", "operations.part_whole"),
    ("subtraction_crossout", "operations.take_away"), ("shape_hunt", "geometry.shapes"),
    ("picture_graph", "data.picture_graph"), ("syllable_clap", "phonics.syllables"),
    ("label_picture", "comp.vocab"), ("trace_words", "writing.trace_words"),
]


def _packet(acts, grade="K", title="Winter Math and Literacy Packet", **kw):
    return {"title": title, "term": "winter activities kindergarten", "grade": grade,
            "grades": [grade], "activity_pages": len(acts), "activities": acts, **kw}


class MapIntegrity(unittest.TestCase):
    def test_every_mechanic_is_a_real_renderer(self):
        bad = {c: [m for m in r.get("mechanics") or [] if m not in PK.TYPES]
               for c, r in CU.skills().items()}
        bad = {c: m for c, m in bad.items() if m}
        self.assertEqual(bad, {}, "curriculum.json names renderers that do not exist")

    def test_every_skill_has_a_real_strand_and_grade(self):
        for code, row in CU.skills().items():
            self.assertIn(row.get("strand"), CU.strands(), f"{code} has an unknown strand")
            self.assertTrue(row.get("grades"), f"{code} has no grades")
            for g in row["grades"]:
                self.assertIn(g, CU.load()["grades"], f"{code} names grade {g}")

    def test_declared_gaps_have_no_mechanics_and_a_note(self):
        # gaps may legitimately be zero now that the four core holes were built; what
        # must never happen is a gap that hides why it is empty
        for code, row in CU.skills().items():
            if not row.get("mechanics"):
                self.assertTrue(row.get("note"), f"{code} is a gap with no explanation")

    def test_the_four_built_skills_are_no_longer_gaps(self):
        for code in ("operations.word_problem", "phonics.rhyme",
                     "phonics.blends_cvce", "phonics.vowel_teams"):
            self.assertTrue(CU.mechanics_for(code), f"{code} still has no renderer")

    def test_standards_are_canonical(self):
        for code, row in CU.skills().items():
            for g, std in (row.get("standards") or {}).items():
                self.assertEqual(CU.normalise_standard(std), std, f"{code}/{g} is not canonical")


class Normalise(unittest.TestCase):
    def test_standard_spellings_collapse(self):
        want = "L.K.1a"
        for s in ("L.K.1a", "L.K.1.A", "CCSS.ELA-LITERACY.L.K.1A", "l.k.1a"):
            self.assertEqual(CU.normalise_standard(s), want, s)

    def test_grades(self):
        for raw, want in (("PreK", "prek"), ("preschool", "prek"), ("K", "k"),
                          ("Kindergarten", "k"), ("1st", "1"), ("First Grade", "1"), ("2", "2")):
            self.assertEqual(CU.normalise_grade(raw), want, raw)


class Infer(unittest.TestCase):
    def test_standard_beats_renderer(self):
        # trace_words can teach writing.trace_words and phonics.cvc; the standard decides
        a = _act("trace_words", standard="RF.K.2d")
        self.assertEqual(CU.infer_code(a, "k"), "phonics.cvc")

    def test_renderer_and_grade(self):
        self.assertEqual(CU.infer_code(_act("count_and_circle"), "k"), "number.count_sets")

    def test_unknown_renderer_has_no_code(self):
        self.assertIsNone(CU.infer_code(_act("not_a_renderer"), "k"))


class Gate(unittest.TestCase):
    def test_good_packet_passes(self):
        res = CU.audit(_packet([_act(t, c, title=f"Page {i}") for i, (t, c) in enumerate(K_SET, 1)]))
        self.assertTrue(res["ok"], res["errors"])
        self.assertEqual(res["inferred"], [])

    def test_short_packet_allows_fewer_skills(self):
        acts = [_act(t, c, title=f"P{i}") for i, (t, c) in enumerate(K_SET[:6], 1)]
        res = CU.audit(_packet(acts, title="Winter Packet"))
        self.assertTrue(res["ok"], res["errors"])

    def test_one_strand_packet_fails(self):
        acts = [_act("count_and_circle", "number.count_sets", title=f"P{i}") for i in range(10)]
        res = CU.audit(_packet(acts))
        self.assertFalse(res["ok"])
        self.assertTrue(any("strand" in e for e in res["errors"]), res["errors"])

    def test_wrong_renderer_for_skill_fails(self):
        acts = [_act(t, c, title=f"P{i}") for i, (t, c) in enumerate(K_SET, 1)]
        acts[0] = _act("clock_time", "number.count_sets", title="P1")
        res = CU.audit(_packet(acts))
        self.assertFalse(res["ok"])
        self.assertTrue(any("cannot teach" in e for e in res["errors"]), res["errors"])

    def test_unknown_code_fails(self):
        acts = [_act(t, c, title=f"P{i}") for i, (t, c) in enumerate(K_SET, 1)]
        acts[3] = _act("number_bonds", "operations.not_real", title="P4")
        res = CU.audit(_packet(acts))
        self.assertFalse(res["ok"])
        self.assertTrue(any("unknown skill_code" in e for e in res["errors"]), res["errors"])

    def test_grade_mismatch_fails(self):
        acts = [_act(t, c, title=f"P{i}") for i, (t, c) in enumerate(K_SET, 1)]
        acts[0] = _act("count_and_circle", "number.count_sets", title="P1")
        res = CU.audit(_packet(acts, grade="2"))
        self.assertFalse(res["ok"])
        self.assertTrue(any("not a 2 skill" in e for e in res["errors"]), res["errors"])

    def test_missing_code_is_inferred_not_blocked(self):
        acts = [{"type": t, "title": f"P{i}"} for i, (t, c) in enumerate(K_SET, 1)]
        res = CU.audit(_packet(acts))
        self.assertTrue(res["ok"], res["errors"])
        self.assertEqual(len(res["inferred"]), 10)

    def test_reason_is_advice_in_grade_one(self):
        pairs = [("tens_ones", "number.place_value"), ("trace_numbers", "number.write_numerals"),
                 ("missing_numbers", "number.number_order"), ("addition_pictures", "number.fluency_facts"),
                 ("subtraction_crossout", "operations.take_away"), ("number_bonds", "operations.part_whole"),
                 ("number_line_jumps", "operations.number_line"), ("shape_hunt", "geometry.shapes"),
                 ("trace_words", "phonics.cvc"), ("digraph_sort", "phonics.digraphs")]
        acts = [_act(t, c, title=f"P{i}") for i, (t, c) in enumerate(pairs, 1)]
        res = CU.audit(_packet(acts, grade="1", title="Winter Math and Literacy Packet"))
        self.assertTrue(res["ok"], res["errors"])
        self.assertTrue(any("reasoning" in e for e in res["advice"]), res["advice"])


class Cutover(unittest.TestCase):
    def _write(self, tmp: Path, age_days: float, acts):
        c = _packet(acts)
        (tmp / "content.json").write_text(json.dumps(c), encoding="utf-8")
        old = time.time() - age_days * 86400
        os.utime(tmp / "content.json", (old, old))
        return c

    def test_old_packet_is_exempt(self):
        acts = [_act("count_and_circle", "number.count_sets", title=f"P{i}") for i in range(10)]
        with mock.patch.dict(os.environ, {}, clear=False):
            import tempfile
            with tempfile.TemporaryDirectory() as d:
                tmp = Path(d)
                c = self._write(tmp, age_days=30, acts=acts)
                res = CU.audit_path(tmp, c)
        self.assertTrue(res["ok"])
        self.assertTrue(res.get("informational_errors"))
        self.assertTrue(res.get("exempt"))

    def test_new_packet_is_not_exempt(self):
        acts = [_act("count_and_circle", "number.count_sets", title=f"P{i}") for i in range(10)]
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            tmp = Path(d)
            c = self._write(tmp, age_days=0, acts=acts)
            res = CU.audit_path(tmp, c)
        self.assertFalse(res["ok"])


class Prompt(unittest.TestCase):
    def test_prompt_offers_codes_and_names_gaps(self):
        block = CU.prompt_block({"grade": "1", "activity_pages": 10})
        self.assertIn("number.place_value", block)
        self.assertIn("operations.word_problem", block)     # declared gap is named
        self.assertNotIn("phonics.rhyme", block.split("declared gaps")[0])  # not offered as a choice


if __name__ == "__main__":
    unittest.main()
