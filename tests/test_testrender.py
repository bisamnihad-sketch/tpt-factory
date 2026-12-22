"""Phase 3: the test render draws every page and key of each blueprint before approval, swaps failing pages and drops
plans that still fail (oakwonder.testrender)."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import _support  # noqa: F401

from oakwonder import blueprints as BPL, testrender as TR


def _offline(url):
    raise RuntimeError("offline in tests")


def _no_model(prompt):
    raise RuntimeError("no model in tests")


def _plans(term="winter math", grade="K", pages=8):
    with mock.patch.dict(os.environ, {"OW_BLUEPRINT_PLANNER": "code", "OW_TEST_RENDER": "0"}):
        return BPL.generate(term, grade, pages, ask=_no_model, fetch=_offline)


class FakeRenderer:
    """Fails every page of a type in "bad" (and any page whose title is in bad_titles); draws the rest."""

    def __init__(self, bad=(), clock_minutes=None):
        self.bad = set(bad); self.renders = 0; self.clock_minutes = clock_minutes

    def page(self, a, ctx, i, thumb=True):
        self.renders += 2
        if a.get("type") in self.bad:
            return None, [f"page layout: {a.get('type')} overflows"], ""
        secs = [{"type": "count", "num": 1}]
        if self.clock_minutes is not None and a.get("type") == "clock_time":
            secs = [{"type": "clock_read", "num": 1, "items": [{"h": 3, "m": m} for m in self.clock_minutes]}]
        return {"rows": [{"sections": secs}]}, [], "data:image/jpeg;base64,AAAA"


class TestRender(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"OW_TEST_RENDER_LOG_DIR": self.tmp.name})
        self.env.start()

    def tearDown(self):
        self.env.stop(); self.tmp.cleanup()

    def logged(self):
        p = Path(self.tmp.name) / "testrender.jsonl"
        return [json.loads(x) for x in p.read_text().splitlines()] if p.exists() else []

    def test_passing_plans_keep_order_and_get_thumbnails(self):
        g = _plans()
        names = [b["name"] for b in g["blueprints"]]
        summ = TR.run(g, FakeRenderer())
        self.assertEqual(summ["state"], "passed"); self.assertEqual(summ["dropped"], 0)
        self.assertEqual([b["name"] for b in g["blueprints"]], names)
        self.assertEqual([b["key"] for b in g["blueprints"]], ["A", "B", "C"])
        for b in g["blueprints"]:
            self.assertEqual(b["render"]["state"], "passed")
            self.assertTrue(all(a["thumb"].startswith("data:image/jpeg") for a in b["activities"]))
        self.assertEqual(g["dropped"], [])
        self.assertEqual(self.logged()[-1]["event"], "run")

    def test_failing_page_is_swapped_for_a_valid_type(self):
        g = _plans()
        b = g["blueprints"][0]
        victim = b["activities"][0]["type"]
        summ = TR.run(g, FakeRenderer(bad={victim}))
        kept = [x for x in g["blueprints"] if x["name"] == b["name"]]
        self.assertTrue(kept, g["dropped"] and g["dropped"][0]["render"])
        b = kept[0]
        self.assertEqual(b["render"]["state"], "passed")
        self.assertNotIn(victim, [a["type"] for a in b["activities"]])
        self.assertTrue(any(s["from"] == victim and s["ok"] for s in b["render"]["swaps"]))
        self.assertEqual(BPL.validate(b, g["term"], g["grade"], g["pages"]), b["problems"])
        self.assertGreaterEqual(summ["swaps"], 1)

    def test_plan_that_still_fails_is_dropped_and_logged(self):
        g = _plans()
        every = {a["type"] for b in g["blueprints"] for a in b["activities"]} | set(BPL.allowed_types("k", "winter math"))
        with mock.patch.dict(os.environ, {"OW_TEST_RENDER_SWAPS": "2"}):
            summ = TR.run(g, FakeRenderer(bad=every))
        self.assertEqual(summ["state"], "failed")
        self.assertEqual(g["blueprints"], [])
        self.assertEqual(len(g["dropped"]), 3)
        self.assertTrue(all(len(b["render"]["swaps"]) <= 2 for b in g["dropped"]))
        self.assertTrue(all("thumb" not in a for b in g["dropped"] for a in b["activities"]))
        ev = [x for x in self.logged() if x["event"] == "dropped"]
        self.assertEqual(len(ev), 3); self.assertTrue(ev[0]["problems"])

    def test_survivors_are_rekeyed(self):
        g = _plans()
        only_b = {a["type"] for a in g["blueprints"][1]["activities"]} - {a["type"] for x in (0, 2) for a in g["blueprints"][x]["activities"]}
        if not only_b:
            self.skipTest("plans share every type")
        with mock.patch.dict(os.environ, {"OW_TEST_RENDER_SWAPS": "0"}):
            TR.run(g, FakeRenderer(bad=only_b))
        self.assertEqual([b["key"] for b in g["blueprints"]], ["A", "B"])
        self.assertEqual(g["dropped"][0]["dropped_key"], "B")

    def test_second_grade_clock_check_reads_rendered_times(self):
        b = {"name": "Clock Plan", "activities": [{"type": "clock_time", "title": "Spring Clocks", "standard": "2.MD.C.7",
                                                   "skill": "time", "kind": "math", "why_this_level": "x", "art": "sun"}]}
        hours = {0: {"rows": [{"sections": [{"type": "clock_read", "items": [{"h": 3, "m": 0}, {"h": 4, "m": 30}]}]}]}}
        fives = {0: {"rows": [{"sections": [{"type": "clock_read", "items": [{"h": 3, "m": 5}, {"h": 4, "m": 45}]}]}]}}
        self.assertTrue(any("hours/half hours" in m for m in TR.grade_problems(b, hours, "spring math", "2nd", 1).get(0, [])))
        self.assertFalse(any("hours/half hours" in m for m in TR.grade_problems(b, fives, "spring math", "2nd", 1).get(0, [])))
        self.assertEqual(TR.grade_problems(b, {}, "spring math", "2nd", 1).get(0, []), [])   # unrendered: no times to judge

    def test_flag_turns_the_step_off_and_errors_fail_open(self):
        g = {"term": "winter math", "grade": "K", "pages": 8, "blueprints": [{"key": "A"}]}
        with mock.patch.dict(os.environ, {"OW_TEST_RENDER": "0"}):
            BPL.test_render(g)
        self.assertEqual(g["render"], {"state": "off"})
        with mock.patch.dict(os.environ, {"OW_TEST_RENDER": "1"}), mock.patch.object(TR, "run", side_effect=RuntimeError("no chromium")):
            BPL.test_render(g)
        self.assertEqual(g["render"]["state"], "error"); self.assertEqual(g["blueprints"], [{"key": "A"}])

    def test_sections_names_are_not_fed_back_to_msplan(self):
        seen = {}

        class R(TR.Renderer):
            def __init__(self):
                self.renders = 0

        class P:
            @staticmethod
            def plan(a, ctx, i, brand=None, salt=0):
                seen["a"] = a
                return None
        r = R(); r.MSP = P; r.brand = "x"; r.tmp = Path(self.tmp.name)
        r.page({"type": "maze", "sections": ["count_write"], "thumb": "data:"}, {}, 0)
        self.assertNotIn("sections", seen["a"]); self.assertNotIn("thumb", seen["a"])


class RealRender(unittest.TestCase):
    """One small plan through msplan, the multi-section renderer and Chromium."""

    def test_real_pages_render_with_thumbnails(self):
        g = _plans("winter math", "K", 4)
        g["blueprints"] = g["blueprints"][:1]
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"OW_TEST_RENDER_LOG_DIR": d}):
            summ = TR.run(g)
            out = TR.contact_sheet(g, Path(d) / "sheet.png")
            self.assertTrue(out.exists())
        b = (g["blueprints"] or g["dropped"])[0]
        self.assertGreaterEqual(summ["renders"], 8)
        if b["render"]["state"] == "passed":
            self.assertTrue(all(a.get("thumb", "").startswith("data:image/jpeg") for a in b["activities"]))
            self.assertTrue(all(a.get("sections") for a in b["activities"]))


if __name__ == "__main__":
    unittest.main()
