"""Three blueprints per order: planning is checked, a build waits for a choice, the choice reaches the agent."""
import json, os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

import _support  # noqa: F401

from oakwonder import blueprints as BPL

PLAN = {"blueprints": [
    {"key": k, "name": f"Plan {k}", "focus": f"focus {k}", "why_it_wins": "no prep", "theme_art": ["pie"],
     "activities": [{"type": t, "title": f"{k} {t} {art}", "skill": "s", "kind": kind, "standard": "PK.CC.1",
                     "why_this_level": "fits PreK", "art": art}
                    for t, art, kind in rows]}
    for k, rows in (
        ("A", [("count_and_circle", "pie", "math"), ("trace_numbers", "corn", "math"), ("pattern_ab", "leaf", "math"),
               ("color_by_code", "turkey", "math"), ("match_same", "acorn", "readiness"), ("category_sort", "hat", "readiness")]),
        ("B", [("trace_words", "pie", "literacy"), ("match_same", "corn", "literacy"), ("category_sort", "leaf", "literacy"),
               ("sequence_123", "turkey", "readiness"), ("pattern_ab", "acorn", "math"), ("color_by_code", "hat", "math")]),
        ("C", [("number_tracing", "pie", "math"), ("letter_sort", "corn", "readiness"), ("sequence_123", "leaf", "readiness"),
               ("trace_words", "turkey", "literacy"), ("count_and_circle", "acorn", "math"), ("match_same", "hat", "readiness")]),
    )]}


@patch.dict(os.environ, {"OW_BLUEPRINT_PLANNER": "llm", "OW_TEST_RENDER": "0"})
def _gen(**kw):
    calls = []
    def ask(prompt):
        calls.append(prompt); return json.dumps(PLAN)
    def fetch(url):
        raise RuntimeError("offline in tests")
    g = BPL.generate("thanksgiving activities", "PreK", 6, ask=ask, fetch=fetch, **kw)
    return g, calls


@patch.dict(os.environ, {"OW_BLUEPRINT_PLANNER": "llm", "OW_TEST_RENDER": "0"})
class Generate(unittest.TestCase):
    def test_three_plans_with_market_note_when_offline(self):
        g, calls = _gen()
        self.assertEqual([b["key"] for b in g["blueprints"]], ["A", "B", "C"])
        self.assertIn("competitor scan unavailable", calls[0])
        self.assertIn("offline", g["market"]["error"])

    def test_invented_types_are_mapped_to_real_ones(self):
        g, _ = _gen()
        c = g["blueprints"][2]
        self.assertIn("trace_numbers", c["types"]); self.assertIn("category_sort", c["types"])
        self.assertEqual(len(c["retyped"]), 2)
        self.assertTrue(all(a["type"] in BPL.allowed_types("prek") for a in c["activities"]))

    def test_prek_plans_never_offer_kindergarten_types(self):
        self.assertNotIn("count_and_write", BPL.allowed_types("prek"))
        self.assertNotIn("addition_pictures", BPL.allowed_types("prek"))

    def test_validate_reports_what_a_build_would_reject(self):
        bp = json.loads(json.dumps(PLAN["blueprints"][0]))
        bp["activities"][0]["type"] = "count_and_write"
        errs = BPL.validate(bp, "thanksgiving", "PreK", 6)
        self.assertTrue(any("not allowed for PreK" in e for e in errs))
        bp["activities"] = bp["activities"][:4]
        self.assertTrue(any("needs exactly 6" in e for e in BPL.validate(bp, "thanksgiving", "PreK", 6)))

    def test_brief_lists_every_page(self):
        g, _ = _gen()
        txt = BPL.as_brief(g["blueprints"][0], g)
        self.assertIn("APPROVED BLUEPRINT A", txt)
        self.assertEqual(sum(1 for line in txt.splitlines() if line[:2].rstrip(".").isdigit()), 6)

    def test_strongest_competitive_plan_becomes_plan_a(self):
        """Owner rule: A is the variant with the best chance to compete, ordered by the planner's score."""
        plan = json.loads(json.dumps(PLAN))
        for bp, score in zip(plan["blueprints"], (4, 9, 7)):
            bp["competitiveness"] = score
        def ask(prompt):
            return json.dumps(plan)
        def fetch(url):
            raise RuntimeError("offline in tests")
        g = BPL.generate("thanksgiving activities", "PreK", 6, ask=ask, fetch=fetch)
        self.assertEqual([b["key"] for b in g["blueprints"]], ["A", "B", "C"])
        self.assertEqual([b["name"] for b in g["blueprints"]], ["Plan B", "Plan C", "Plan A"])

    def test_invalid_plan_never_becomes_plan_a(self):
        """A high score cannot outrank a plan that would fail the build checks."""
        plan = json.loads(json.dumps(PLAN))
        for bp, score in zip(plan["blueprints"], (10, 9, 8)):
            bp["competitiveness"] = score
        # make the top scorer build-invalid in a way the retyper/repair cannot fix: no standard
        plan["blueprints"][0]["activities"][0]["standard"] = ""
        def ask(prompt):
            return json.dumps(plan)
        def fetch(url):
            raise RuntimeError("offline in tests")
        g = BPL.generate("thanksgiving activities", "PreK", 6, ask=ask, fetch=fetch)
        self.assertTrue(g["blueprints"][0]["ok"], g["blueprints"][0]["problems"])
        self.assertNotEqual(g["blueprints"][0]["name"], "Plan A")

    def test_plan_with_missing_or_repeated_art_does_not_crash_repair(self):
        """A model that drops an 'art' key or repeats one picture must be repaired, never crash planning."""
        plan = json.loads(json.dumps(PLAN))
        acts = plan["blueprints"][0]["activities"]
        acts[0].pop("art")                                  # missing picture
        for a in acts[1:5]:
            a["art"] = "pie"                                # four pages on one picture (max 2)
        plan["blueprints"][0]["theme_art"] = ["pie", "corn", "leaf", "hat"]
        def ask(prompt):
            return json.dumps(plan)
        def fetch(url):
            raise RuntimeError("offline in tests")
        g = BPL.generate("thanksgiving activities", "PreK", 6, ask=ask, fetch=fetch)
        arts = [a.get("art") for a in g["blueprints"][0]["activities"]]
        self.assertGreaterEqual(sum(1 for x in arts if x), 4)
        self.assertTrue(all(arts.count(x) <= 2 for x in arts if x))


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["TPT_AUTH"] = "1"
        import server
        cls.S = server
        _support.workspace_base(_support.tmpdir("ws-bp"))
        cls.u = _support.make_user("bp-%d@example.com" % os.getpid(), "BP Store")

    def _order(self, **extra):
        o = {"id": os.urandom(4).hex(), "term": "thanksgiving activities", "grades": ["PreK"], "pages": 6,
             "notes": "", "status": "New", "created": "2026-11-17T09:00:00", **extra}
        self.S.save_orders(self.u, self.S.orders_of(self.u) + [o])
        return o

    def test_new_order_needs_a_blueprint_rebuild_and_old_orders_do_not(self):
        self.assertTrue(self.S.bp_required(self._order()))
        self.assertFalse(self.S.bp_required(self._order(output_slug="x-v2", rebuild_of="x")))
        self.assertFalse(self.S.bp_required(self._order(notes="BUNDLE ORDER: a b")))
        self.assertFalse(self.S.bp_required(self._order(created="2026-11-10T09:00:00")))

    def test_choose_saves_the_plan_and_the_prompt_carries_it(self):
        o = self._order()
        g, _ = _gen()
        self.S.wj(self.S.bp_path(self.u, o["id"]), dict(g, state="ready", order_id=o["id"]))
        self.assertEqual(self.S.bp_choose(self.u, o, "Z")[0], 404)
        self.assertEqual(self.S.bp_choose(self.u, o, "B")[0], 200)
        o2 = next(x for x in self.S.orders_of(self.u) if x["id"] == o["id"])
        self.assertEqual(o2["chosen_blueprint"], "B"); self.assertFalse(self.S.bp_required(o2))
        prompt = self.S.build_prompt(self.S.hcfg(), o2["id"], self.u, order=o2)
        self.assertIn("APPROVED BLUEPRINT B", prompt)
        self.assertIn("Skip step 2 planning", prompt)

    def test_choose_before_planning_is_refused(self):
        self.assertEqual(self.S.bp_choose(self.u, self._order(), "A")[0], 409)

    def test_rebuild_cannot_be_planned(self):
        self.assertEqual(self.S.bp_start(self.u, self._order(output_slug="x-v2"))[0], 400)

    def test_order_ids_cannot_escape_the_folder(self):
        with self.assertRaises(self.S._BadRequest):
            self.S.bp_path(self.u, "../../etc")

    def test_pages_are_clamped(self):
        self.assertEqual(self.S._pages(5000), 30); self.assertEqual(self.S._pages(0), 20)
        self.assertEqual(self.S._pages(-4), 1)

    def test_auto_build_fires_immediately_and_uses_preferred(self):
        """Owner rule (2026-11-29): no review delay — auto-build goes to the preferred plan as soon as it is ready."""
        import time
        o = self._order(bp_auto=True, bp_preferred="B", bp_started=time.time() - 300)
        g, _ = _gen()
        self.S.wj(self.S.bp_path(self.u, o["id"]), dict(g, state="ready", order_id=o["id"]))
        calls = []
        orig = self.S.BU.enqueue
        self.S.BU.enqueue = lambda user, order, **kw: calls.append(order.get("chosen_blueprint")) or (200, {"ok": True})
        try:
            fresh = self._order(bp_auto=True, bp_preferred="A", bp_started=time.time())
            self.S.wj(self.S.bp_path(self.u, fresh["id"]), dict(g, state="ready", order_id=fresh["id"]))
            r0 = self.S.bp_autobuild(self.u, fresh["id"])
            self.assertTrue(r0.get("ok"), r0)          # ready plans build at once, no wait flag
            self.assertFalse(r0.get("wait"))
            self.assertEqual(calls, ["A"])
            off = self._order(bp_auto=False, bp_preferred="A", bp_started=time.time() - 300)
            self.S.wj(self.S.bp_path(self.u, off["id"]), dict(g, state="ready", order_id=off["id"]))
            self.assertTrue(self.S.bp_autobuild(self.u, off["id"]).get("skipped"))
            self.assertEqual(calls, ["A"])
            r = self.S.bp_autobuild(self.u, o["id"])
        finally:
            self.S.BU.enqueue = orig
            self.S.bp_cancel(self.u, o["id"])
        self.assertTrue(r.get("ok"))
        self.assertEqual(calls, ["A", "B"])
        saved = next(x for x in self.S.orders_of(self.u) if x["id"] == o["id"])
        self.assertEqual(saved["chosen_blueprint"], "B")
        self.assertEqual(saved["status"], "Queued for build")
        self.assertFalse(saved["bp_auto"])


if __name__ == "__main__":
    unittest.main()


class Repair(unittest.TestCase):
    def test_titles_must_describe_the_page(self):
        self.assertTrue(BPL.title_fits({"type": "trace_numbers", "title": "Thanksgiving Letter Hunt"}))
        self.assertTrue(BPL.title_fits({"type": "count_and_circle", "title": "Turkey AB Patterns"}))
        self.assertEqual(BPL.title_fits({"type": "pattern_ab", "title": "Turkey Patterns"}), "")
        for t, tpl in BPL._TITLE.items():
            self.assertEqual(BPL.title_fits({"type": t, "title": tpl.replace("{A}", "Pie")}), "", t)

    def test_repair_spreads_a_type_used_seven_times(self):
        bp = {"theme_art": ["pie", "leaf", "corn", "hat", "acorn"], "activities": [
            {"type": "pattern_ab", "title": f"Pattern {i}", "kind": "math", "art": a}
            for i, a in enumerate(["pie", "leaf", "corn", "hat", "acorn", "pie", "leaf", "corn"])]}
        notes = BPL.repair(bp, "prek", 8)
        self.assertTrue(notes)
        types = [a["type"] for a in bp["activities"]]
        self.assertLessEqual(max(types.count(t) for t in types), 2)
        self.assertGreaterEqual(len(set(types)), BPL.want_distinct(8, "prek"))
        self.assertTrue(all(a["type"] in BPL.allowed_types("prek") for a in bp["activities"]))

    def test_ela_term_filters_math_and_caps_want_distinct(self):
        from oakwonder import mqa as MQA

        prek_ela = BPL.allowed_types("prek", "december writing activities preschool")
        # The admin planner's opt-in renderer adds three age-appropriate picture puzzles.
        self.assertEqual(set(prek_ela), {"match_same", "category_sort", "trace_words", "find_and_color",
                         "sequence_123", "trace_and_copy_words", "trace_sentences", "label_picture", "rhyme",
                         "sudoku", "hidden_picture", "spot_the_difference"})
        self.assertFalse(any(t in MQA.MATH_TYPES for t in prek_ela))
        self.assertNotIn("dot_to_dot", prek_ela)
        self.assertNotIn("color_by_code", prek_ela)
        self.assertEqual(BPL.want_distinct(18, "2", "december writing activities 2nd grade"), 11)

    def test_fix_and_repair_strip_stray_math_in_ela_order(self):
        from oakwonder import mqa as MQA

        term = "december writing activities preschool"
        bp = {
            "name": "December Trace and Write",
            "theme_art": ["hat", "sled", "mitten", "cookie", "bell", "reindeer"],
            "activities": [
                {"type": "trace_words", "title": "Trace Sled Words", "skill": "trace words", "kind": "writing", "standard": "PK.W.1", "why_this_level": "Dotted words.", "art": "sled"},
                {"type": "trace_words", "title": "Trace Hat Words", "skill": "trace words", "kind": "writing", "standard": "PK.W.1", "why_this_level": "Dotted words.", "art": "hat"},
                {"type": "trace_and_copy_words", "title": "Trace and Copy Mitten Words", "skill": "trace words", "kind": "writing", "standard": "PK.W.1", "why_this_level": "Dotted words.", "art": "mitten"},
                {"type": "trace_and_copy_words", "title": "Trace and Copy Cookie Words", "skill": "trace words", "kind": "writing", "standard": "PK.W.1", "why_this_level": "Dotted words.", "art": "cookie"},
                {"type": "trace_sentences", "title": "Bell Sentence Trace", "skill": "trace sentence", "kind": "writing", "standard": "PK.W.1", "why_this_level": "Dotted sentence.", "art": "bell"},
                {"type": "trace_sentences", "title": "Reindeer Sentence Trace", "skill": "trace sentence", "kind": "writing", "standard": "PK.W.1", "why_this_level": "Dotted sentence.", "art": "reindeer"},
                {"type": "label_picture", "title": "Label the Sled", "skill": "label pictures", "kind": "writing", "standard": "PK.W.1", "why_this_level": "Word bank.", "art": "sled"},
                {"type": "match_same", "title": "Mitten Picture Match", "skill": "visual match", "kind": "readiness", "standard": "PK.PD.1", "why_this_level": "Matching.", "art": "mitten"},
                {"type": "category_sort", "title": "Hat Sort", "skill": "sort pictures", "kind": "readiness", "standard": "PK.MD.1", "why_this_level": "Sorting.", "art": "hat"},
                {"type": "find_and_color", "title": "Find the Bells", "skill": "visual scan", "kind": "readiness", "standard": "PK.PD.1", "why_this_level": "Find pictures.", "art": "bell"},
                {"type": "count_and_circle", "title": "Count the Stockings", "skill": "count 1-5", "kind": "math", "standard": "PK.CC.1", "why_this_level": "Counting.", "art": "cookie"},
                {"type": "sequence_123", "title": "Cookie Number 1-2-3", "skill": "order 1-2-3", "kind": "math", "standard": "PK.CC.2", "why_this_level": "Sequencing.", "art": "cookie"},
            ],
        }
        BPL.fix_types(bp, "prek", term)
        BPL.repair(bp, "prek", 12, term)
        types = [a["type"] for a in bp["activities"]]
        self.assertNotIn("count_and_circle", types)
        self.assertTrue(all(t in BPL.allowed_types("prek", term) for t in types))
        self.assertFalse(any(MQA._is_math(a) for a in bp["activities"]))

    def test_repair_rebalances_18p_2nd_grade_ela_overused_types(self):
        term = "december writing activities 2nd grade"
        # All 9 allowed 2nd-grade ELA types appear, with list_writing overused (4x)
        types_18 = [
            "sentence_starter", "sentence_starter",
            "label_picture", "label_picture",
            "list_writing", "list_writing", "list_writing", "list_writing",
            "reading_comprehension", "reading_comprehension",
            "fill_in_the_blank", "fill_in_the_blank",
            "word_search", "word_search",
            "digraph_sort",
            "compound_words", "compound_words",
            "sequence_123",
        ]
        arts = ["sled", "hat", "mitten", "cookie", "bell", "reindeer", "candle", "scarf", "tree"]
        bp = {
            "name": "December Writing Practice",
            "theme_art": arts,
            "activities": [
                {
                    "type": t,
                    "title": f"{t.replace('_', ' ').title()} {i}",
                    "skill": "writing",
                    "kind": "writing" if t in ("sentence_starter", "label_picture", "list_writing") else "literacy",
                    "standard": "2.W.2",
                    "why_this_level": "On grade.",
                    "art": arts[i % len(arts)],
                }
                for i, t in enumerate(types_18)
            ],
        }
        BPL.repair(bp, "2", 18, term)
        repaired_types = [a["type"] for a in bp["activities"]]
        self.assertTrue(all(t in BPL.allowed_types("2", term) for t in repaired_types))
        self.assertLessEqual(max(repaired_types.count(t) for t in repaired_types), 2)

    def test_capacity_for_2nd_grade_writing_and_prek_limit(self):
        c2 = BPL.capacity_for("december writing activities 2nd grade", ["2nd"], 18)
        self.assertTrue(c2["ok"], c2)
        self.assertEqual(c2["writing_types"], 8)
        # word_problem, blends_cvce and vowel_teams raised 2nd-grade capacity 28 -> 32
        self.assertEqual(c2["max_pages"], 32)

        cpk = BPL.capacity_for("december writing activities preschool", ["PreK"], 20)
        self.assertFalse(cpk["ok"])
        self.assertEqual(cpk["max_pages"], 16)
        self.assertIn("writing", cpk["warning"])

    def test_tracing_cap_validates_repairs_and_exempts_tracing_terms(self):
        self.assertIsNone(BPL.max_tracing("k", 12, "kindergarten tracing practice"))
        self.assertIsNone(BPL.max_tracing("prek", 12, "december writing activities preschool"))
        self.assertEqual(BPL.max_tracing("k", 12, "december worksheets kindergarten"), 3)

        arts = ["pie", "leaf", "corn", "acorn", "hat", "star", "sled", "bell", "tree", "sun", "cat", "dog"]
        bp = {
            "name": "Winter Fun Pack",
            "theme_art": arts,
            "activities": [
                {"type": t, "title": f"Page {i}", "skill": "s", "kind": "literacy", "standard": "K.RF.1",
                 "why_this_level": "Fits K.", "art": arts[i]}
                for i, t in enumerate([
                    "trace_words", "trace_words", "trace_and_copy_words", "trace_and_copy_words",
                    "trace_sentences", "trace_numbers",
                    "count_and_write", "ten_frames", "beginning_sound", "label_picture", "picture_graph", "shape_hunt"
                ])
            ],
        }
        errs = BPL.validate(bp, "winter activities kindergarten", "K", 12)
        self.assertTrue(any("max 3 unless the term asks for tracing" in e for e in errs), errs)

        bp_tracing = json.loads(json.dumps(bp))
        notes = BPL.repair(bp, "k", 12, "winter activities kindergarten")
        self.assertTrue(notes)
        n_trace = sum(1 for a in bp["activities"] if a["type"] in BPL.TRACING_TYPES)
        self.assertLessEqual(n_trace, 3)

        # If the search term asks for tracing, 6 tracing pages pass the tracing rule
        errs_tr = BPL.validate(bp_tracing, "winter tracing activities kindergarten", "K", 12)
        self.assertFalse(any("unless the term asks for tracing" in e for e in errs_tr), errs_tr)
        self.assertFalse(errs_tr, errs_tr)
