"""Repair the named activity, never an unrelated page; draft for the actual grade."""
import json
import unittest
from pathlib import Path
from unittest.mock import patch
import _support
from oakwonder import draft as DR, grade as GR, content_check as CC, blueprints as BPL


class ConfiguredBuildLane(unittest.TestCase):
    def test_next_build_uses_single_call_draft_without_changing_agent_lane(self):
        config = json.loads((Path(_support.ROOT) / "control-center/config.json").read_text())
        prompt = config["hermes"].get("prompt", "")
        self.assertIn("tools/ow draft {id}", prompt)
        self.assertIn("--repair", prompt)
        self.assertIn("blueprint_only", prompt)
        self.assertIn("output_slug", prompt)
        self.assertIn("configured", prompt)
        self.assertIn("never publish or upload", prompt)
        self.assertIn("summary must be a plain string", prompt)


class DraftGrade(unittest.TestCase):
    def test_second_grade_draft_uses_reviewer_anchor_and_supported_types(self):
        prompt = DR._prompt({"term": "fall math", "grades": ["2nd"], "activity_pages": 12}, "PLAN", None)
        self.assertIn(GR.ANCHORS["2"], prompt)
        self.assertNotIn("one PreK/K printable", prompt)
        self.assertNotIn("trace_shapes,", prompt)
        self.assertIn("nearest five minutes", prompt)
        self.assertIn("general/seasonal", prompt)
        self.assertNotIn("A packet is ONE subject area", prompt)
        self.assertIn("three-digit", prompt)

    def test_blueprint_clock_description_exposes_supported_difficulty(self):
        self.assertIn("five minutes", BPL.describe("clock_time"))

    def test_second_grade_standard_mismatches_fail_before_model_review(self):
        c = {"grade": "2nd", "activities": [
            {"type": "clock_time", "title": "Clock", "standard": "2.MD.C.7",
             "params": {"items": [{"hour": 3, "minute": 0}, {"hour": 7, "minute": 30}]}},
            {"type": "compare_quantities", "title": "Groups", "standard": "2.NBT.A.4",
             "params": {"items": [{"left_count": 4, "right_count": 7}]}}]}
        errors = GR.check_bands(c)
        self.assertTrue(any("activity p1" in e and "five-minute" in e for e in errors), errors)
        self.assertTrue(any("activity p2" in e and "three-digit" in e for e in errors), errors)
        c["activities"][0]["params"]["items"][0]["minute"] = 5
        self.assertFalse(any("activity p1" in e for e in GR.check_bands(c)))

    def test_full_packet_uses_banked_marketing_not_new_scene_jobs(self):
        _, plan = DR._assemble({"grades": ["2nd"], "term": "fall"}, "test", "fall-2nd",
                              {"content": {"activities": []}, "art": [{"name": "leaf", "subject": "a leaf"}]})
        self.assertEqual(plan.get("scenes", []), [])
        self.assertEqual(plan["items"][0]["name"], "leaf")


class RepairTargets(unittest.TestCase):
    def _content(self):
        return {"grade": "2nd", "activities": [
            {"type": "clock_time", "title": f"Clock {i}", "params": {"items": [{"hour": 3, "minute": 17}]}}
            for i in range(1, 5)]}

    def test_validator_uses_activity_indices_not_pdf_folio(self):
        b = Path(_support.tmpdir("repair-target"))
        p = b / "content.json"
        c = self._content()
        c.update({"slug": "repair", "activity_pages": 4, "rebuild_of": "old"})
        p.write_text(json.dumps(c))
        with patch.object(CC.VY, "check", return_value={"errors": [], "warnings": []}), \
             patch.object(CC.CO, "check", return_value={"errors": [], "warnings": []}):
            errors = CC.check_content(p)["errors"]
        clock_error = next(e for e in errors if "Clock 1" in e and "clock_time:" in e)
        self.assertIn("activity p1", clock_error)
        captured = []
        def ask(prompt, **kw):
            captured.append(prompt)
            return json.dumps({"activities": {"1": {"type": "clock_time", "title": "Fixed"}}})
        fixed = DR._repair(c, [clock_error], ask, "test")
        self.assertIsNotNone(fixed)
        self.assertEqual(fixed["activities"][0]["title"], "Fixed")
        self.assertEqual(fixed["activities"][3], c["activities"][3])

    def test_fill_errors_use_the_same_activity_index(self):
        errors = GR.check_reps(self._content())
        self.assertTrue(any("activity p1" in e for e in errors), errors)

    def test_missing_field_errors_can_be_repaired(self):
        c = self._content()
        fixed = DR._repair(c, ["activity #1 missing skill"],
                           lambda *a, **kw: '{"activities":{"1":{"type":"clock_time","title":"Fixed"}}}', "test")
        self.assertIsNotNone(fixed)
        self.assertEqual(fixed["activities"][0]["title"], "Fixed")

    def test_model_cannot_modify_an_unflagged_activity(self):
        c = self._content()
        reply = {"activities": {"1": {"type": "clock_time", "title": "Fixed"},
                                "4": {"type": "clock_time", "title": "Unrequested"}}}
        fixed = DR._repair(c, ["activity p1 needs adjustment"], lambda *a, **kw: json.dumps(reply), "test")
        self.assertEqual(fixed["activities"][3], c["activities"][3])


if __name__ == "__main__":
    unittest.main()
