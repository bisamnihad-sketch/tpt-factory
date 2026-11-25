"""Regression coverage for accurate build profiling and reviewer retry cost."""
import copy
import unittest
from unittest.mock import patch
import _support
from oakwonder import autobuild as AB


class StageTiming(unittest.TestCase):
    def test_transition_attributes_elapsed_time_to_previous_stage(self):
        state = {"current_step": "4 Art", "stage_started_at": 100.0, "pages": []}
        saved = []
        with patch.object(AB.PRG, "load", return_value=state), \
             patch.object(AB.PRG, "save", side_effect=lambda oid, d: saved.append(copy.deepcopy(d))), \
             patch.object(AB.time, "time", return_value=125.0):
            AB._step("test", "5 Layout", "rendering")
        self.assertEqual(saved[0]["timings"], [{"stage": "4 Art", "elapsed_s": 25.0}])
        self.assertEqual(saved[0]["current_step"], "5 Layout")
        self.assertEqual(saved[0]["stage_started_at"], 125.0)

    def test_first_stage_does_not_invent_elapsed_time(self):
        state = {"current_step": "Planning", "pages": []}
        with patch.object(AB.PRG, "load", return_value=state), patch.object(AB.PRG, "save"):
            AB._step("test", "3 Content")
        self.assertNotIn("timings", state)


class ReviewerRetry(unittest.TestCase):
    def test_no_sleep_after_last_failed_attempt(self):
        from oakwonder import grade
        from lib import generate
        from pathlib import Path
        import tempfile
        import json
        with tempfile.TemporaryDirectory() as tmp:
            b = Path(tmp)
            (b / "content.json").write_text(json.dumps({"slug": "t", "grade": "K", "activities": []}))
            with patch.object(generate, "_cc_ask", return_value="") as ask, patch("time.sleep") as sleep:
                with self.assertRaises(SystemExit):
                    grade.review(b)
            self.assertEqual(ask.call_count, 3)
            self.assertEqual([x.args[0] for x in sleep.call_args_list], [10, 20])


if __name__ == "__main__":
    unittest.main()
