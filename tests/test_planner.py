"""Phase 2b: code picks every blueprint page; the model only writes the words (OW_BLUEPRINT_PLANNER=llm switches back)."""
import json
import os
import unittest
from unittest import mock

import _support  # noqa: F401

from oakwonder import blueprints as BPL, planner as PL, rulebook as RB


def _offline(url):
    raise RuntimeError("offline in tests")


def _no_model(prompt):
    raise RuntimeError("no model in tests")


CASES = [("thanksgiving activities", "PreK", 12), ("winter math", "K", 12), ("winter literacy", "K", 10),
         ("martin luther king reading comprehension", "1st", 14), ("groundhog day math", "2nd", 14),
         ("winter writing", "2nd", 12), ("winter puzzles", "1st", 12)]


@mock.patch.dict(os.environ, {"OW_BLUEPRINT_PLANNER": "code", "OW_TEST_RENDER": "0"})
class CodePlanner(unittest.TestCase):
    def test_every_plan_passes_validate_without_a_model(self):
        for term, grade, pages in CASES:
            g = BPL.generate(term, grade, pages, ask=_no_model, fetch=_offline)
            self.assertEqual(g["planner"], "code")
            self.assertEqual([b["key"] for b in g["blueprints"]], ["A", "B", "C"])
            for b in g["blueprints"]:
                self.assertEqual(b["problems"], [], (term, grade, b["key"]))
                self.assertEqual(len(b["activities"]), pages)
                for a in b["activities"]:
                    self.assertIn(a["type"], RB.allowed_types(BPL.band_of(grade), term))
                    self.assertTrue(a["standard"] and a["title"] and a["skill"] and a["why_this_level"])

    def test_plans_are_deterministic(self):
        a = PL.plan_mix("winter math", "K", 12, "primary")
        self.assertEqual(a, PL.plan_mix("winter math", "K", 12, "primary"))

    def test_opening_is_three_different_types(self):
        for term, grade, pages in CASES:
            for b in PL.skeletons(term, grade, pages):
                ty = [a["type"] for a in b["activities"]]
                self.assertEqual(len(set(ty[:3])), 3, (term, ty[:3]))

    def test_three_plans_differ(self):
        bps = PL.skeletons("thanksgiving activities", "PreK", 12)
        sets = [tuple(a["type"] for a in b["activities"]) for b in bps]
        self.assertEqual(len(set(sets)), 3)

    def test_model_words_are_used_but_never_the_types(self):
        bps = PL.skeletons("winter math", "K", 8)
        planned = [[a["type"] for a in b["activities"]] for b in bps]

        def ask(prompt):
            self.assertIn("FIXED", prompt)
            return json.dumps({"blueprints": [
                {"key": b["key"], "name": f"Snowy Math {b['key']}", "focus": "f", "why_it_wins": "w", "competitiveness": 8 - i,
                 "pages": [{"title": f"Snowy Page {b['key']}{j}", "type": "rhyme", "skill": "s", "standard": "K.CC.A.1",
                            "why_this_level": "y"} for j, _ in enumerate(b["activities"])],
                 "activities": [{"type": "rhyme"}]} for i, b in enumerate(bps)]})
        g = BPL.generate("winter math", "K", 8, ask=ask, fetch=_offline)
        got = {b["key"]: b for b in g["blueprints"]}
        for b in g["blueprints"]:
            self.assertNotIn("rhyme", [a["type"] for a in b["activities"]])
        self.assertEqual(sorted(sorted(a["type"] for a in b["activities"]) for b in got.values()),
                         sorted(sorted(p) for p in planned))
        self.assertTrue(any(b["name"].startswith("Snowy Math") for b in g["blueprints"]))

    def test_model_name_that_breaks_a_check_falls_back_to_code_words(self):
        def ask(prompt):
            return json.dumps({"blueprints": [{"key": k, "name": "Reading and Writing Mega Pack", "pages": []} for k in "ABC"]})
        g = BPL.generate("winter math", "K", 8, ask=ask, fetch=_offline)
        for b in g["blueprints"]:
            self.assertEqual(b["problems"], [], b["name"])

    def test_merge_creative_keeps_types_and_pictures(self):
        bps = PL.skeletons("winter literacy", "K", 6)
        before = [[(a["type"], a["art"]) for a in b["activities"]] for b in bps]
        PL.merge_creative(bps, {"blueprints": [{"key": "A", "pages": [{"title": "T", "type": "maze", "art": "x"}]}]})
        self.assertEqual(before, [[(a["type"], a["art"]) for a in b["activities"]] for b in bps])
        self.assertEqual(bps[0]["activities"][0]["title"], "T")

    def test_every_allowed_type_has_a_default_standard(self):
        for b in RB.BANDS:
            for t in RB.allowed_types(b):
                self.assertTrue(RB.standard_for(t, b), (b, t))

    def test_prohibited_holiday_still_refused(self):
        with self.assertRaises(ValueError):
            BPL.generate("valentines writing", "K", 12, ask=_no_model, fetch=_offline)


@mock.patch.dict(os.environ, {"OW_BLUEPRINT_PLANNER": "llm", "OW_TEST_RENDER": "0"})
class ModelPlannerFlag(unittest.TestCase):
    def test_llm_flag_uses_the_model_planned_path(self):
        calls = []

        def ask(prompt):
            calls.append(prompt)
            return json.dumps({"blueprints": [{"key": k, "name": f"P{k}", "activities": [
                {"type": "count_and_circle", "title": "Count", "skill": "s", "kind": "math", "standard": "PK.CC.1",
                 "why_this_level": "w", "art": "pie"}]} for k in "ABC"]})
        g = BPL.generate("thanksgiving activities", "PreK", 6, ask=ask, fetch=_offline)
        self.assertEqual(g["planner"], "llm")
        self.assertIn("Page types you may use", calls[0])


if __name__ == "__main__":
    unittest.main()
