"""One grade table, duplicate-page rules, title/cover fixers, cost honesty, healing visibility."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import _support  # noqa: F401,E402
import oakwonder.blueprints as BPL            # noqa: E402
import oakwonder.content_check as CC          # noqa: E402
import oakwonder.draft as DR                  # noqa: E402
import oakwonder.grade as GR                  # noqa: E402
import oakwonder.gradeband as GB              # noqa: E402
import oakwonder.heal as HL                   # noqa: E402
import oakwonder.progress as PRG              # noqa: E402
import lib.generate as G                      # noqa: E402


def act(t, title, **params):
    return {"type": t, "title": title, "skill": "s", "standard": "x", "why_this_level": "w", "params": params}


def check(acts, **top):
    c = {"title": "T PreK", "term": "t", "grade": "PreK", "grades": ["PreK"], "slug": "t-prek",
         "activity_pages": len(acts), "activities": acts, "thanks_line": "Thanks!", **top}
    d = Path(tempfile.mkdtemp(prefix="gb-"))
    (d / "content.json").write_text(json.dumps(c))
    return CC.check_content(d / "content.json")


class OneTableTest(unittest.TestCase):
    def test_no_blueprint_offers_a_banned_type(self):
        for band in ("prek", "k"):
            allowed = set(BPL.allowed_types(band))
            self.assertFalse(allowed & set(GB.banned_types(band)), (band, allowed & set(GB.banned_types(band))))

    def test_k_blueprints_lost_prek_mechanics_but_keep_enough_variety(self):
        k = BPL.allowed_types("k")
        for t in ("dot_to_dot", "match_same", "pattern_ab", "sequence_123", "order_by_size", "bigger_smaller", "find_and_color"):
            self.assertNotIn(t, k)
        self.assertGreaterEqual(len(k), 15)

    def test_prek_blueprints_never_get_beginning_sound(self):
        self.assertNotIn("beginning_sound", BPL.allowed_types("prek"))
        self.assertIn("beginning_sound", GB.PREK_NOT_ON_GRADE)

    def test_grade_module_reads_the_table(self):
        self.assertIs(GR.PREK_NOT_ON_GRADE, GB.PREK_NOT_ON_GRADE)
        self.assertIs(GR.K_NOT_ON_GRADE, GB.K_NOT_ON_GRADE)
        self.assertEqual(GR.K_MAX, GB.BANDS["k"]["max_number"])

    def test_k_cap_tiers_are_one_rule_not_two_conflicting_ones(self):
        c = {"grade": "K", "grades": ["K"], "activities": [act("count_and_circle", "A", items=[{"count": 12}])]}
        self.assertTrue(GR.check_bands(c))                    # new K page: over the band (10)
        self.assertFalse(GR.check_limits(c))                  # but not over the hard stop (20)
        c["activities"][0]["params"]["items"][0]["count"] = 25
        self.assertTrue(any("K hard max" in m for m in GR.check_limits(c)))

    def test_anchor_text_matches_the_table(self):
        self.assertIn(f"numbers to {GB.BANDS['k']['max_number']}", GR.ANCHORS["k"])
        self.assertIn(f"numbers to {GB.BANDS['prek']['max_number']}", GR.ANCHORS["prek"])

    def test_planner_prompt_lines_come_from_the_table(self):
        lines = " ".join(GB.prompt_lines("prek"))
        self.assertIn("NEVER use", lines)
        self.assertIn("kite", lines)
        self.assertIn("within 5", lines)


class DotToDotTest(unittest.TestCase):
    def test_star_for_prek_becomes_the_picture_the_band_can_count(self):
        c = {"grade": "PreK", "grades": ["PreK"], "activities": [act("dot_to_dot", "Winter Star Dot to Dot", picture="star", max_num=10)]}
        ch = HL.apply_deterministic(c)
        p = c["activities"][0]
        self.assertEqual((p["params"]["picture"], p["params"]["max_num"]), ("kite", 5))
        self.assertIn("Kite", p["title"])
        self.assertTrue(any("dot_to_dot" in x for x in ch))
        self.assertFalse(GR.check_bands(c))

    def test_k_keeps_a_star(self):
        self.assertIn("star", GB.dot_pictures("k"))
        self.assertNotIn("star", GB.dot_pictures("prek"))

    def test_rebuilds_of_sold_packets_are_not_rewritten(self):
        c = {"grade": "PreK", "grades": ["PreK"], "rebuild_of": "x",
             "activities": [act("dot_to_dot", "Star", picture="star", max_num=10)]}
        HL.apply_deterministic(c)
        self.assertEqual(c["activities"][0]["params"]["picture"], "star")


class SecondGradeTest(unittest.TestCase):
    def test_tens_ones_is_not_offered_to_second_grade_and_is_flagged_if_present(self):
        self.assertNotIn("tens_ones", BPL.allowed_types("2"))
        self.assertIn("tens_ones", BPL.allowed_types("1"))
        c = {"grade": "2nd", "grades": ["2nd"], "activities": [act("tens_ones", "Basket Base-Ten Count", items=[{"number": 34}])]}
        self.assertTrue(any("tens_ones" in m for m in GR.check_bands(c)))
        f = HL.classify(["Second grade activity p1 'Basket' is tens_ones (x); replace this page's mechanic with an on-grade "
                         "2nd-grade one (which the reviewer treats as below grade otherwise)."], 2)
        self.assertEqual(len(f), 1)
        self.assertTrue(f[0].swap)


class StandardsTest(unittest.TestCase):
    def test_tens_ones_cannot_claim_a_three_digit_standard(self):
        a = act("tens_ones", "Tens and Ones", items=[{"number": 34}])
        a["standard"] = "2.NBT.A.1"
        a["why_this_level"] = "Reads three-digit numbers with hundreds."
        c = {"grade": "1", "grades": ["1"], "activities": [a]}
        HL.apply_deterministic(c)
        self.assertEqual(a["standard"], "1.NBT.B.2")
        self.assertNotIn("three-digit", a["why_this_level"])


class DuplicatePageTest(unittest.TestCase):
    def errs(self, acts, **kw):
        return check(acts, **kw)["errors"]

    def test_same_type_and_same_entries_inside_items_is_one_page_twice(self):
        items = [{"art": "hat", "count": 3}, {"art": "mitten", "count": 4}, {"art": "sled", "count": 2}]
        e = self.errs([act("count_and_circle", "Count the Winter Gear", items=items),
                       act("count_and_circle", "How Many Things Are There", items=[dict(i) for i in items])])
        self.assertTrue(any("same entries as activity #1" in x for x in e), e)

    def test_different_entries_are_fine(self):
        e = self.errs([act("count_and_circle", "Count the Winter Gear", items=[{"art": "hat", "count": 3}, {"art": "mitten", "count": 4}]),
                       act("count_and_circle", "How Many Things Are There", items=[{"art": "sled", "count": 2}, {"art": "igloo", "count": 5}])])
        self.assertFalse(any("same entries" in x for x in e), e)

    def test_bare_numerals_do_not_make_two_pages_the_same(self):
        e = self.errs([act("trace_numbers", "Snowy Numbers", items=[1, 2, 3, 4, 5]),
                       act("trace_numbers", "Mitten Numbers", items=[1, 2, 3, 4, 5])])
        self.assertFalse(any("same entries" in x for x in e), e)

    def test_lightly_renamed_title_of_the_same_type_is_caught(self):
        e = self.errs([act("trace_words", "Trace the Winter Words", words=[{"word": "hat"}]),
                       act("trace_words", "Winter Words Tracing", words=[{"word": "cat"}])])
        self.assertTrue(any("nearly the same title" in x for x in e), e)

    def test_numbered_titles_are_distinct(self):
        e = self.errs([act("count_and_circle", "Page 2 count", items=[{"art": "a", "count": 1}]),
                       act("count_and_circle", "Page 3 count", items=[{"art": "b", "count": 2}])])
        self.assertFalse(any("nearly the same title" in x for x in e), e)

    def test_same_item_twice_in_one_list_is_a_warning(self):
        r = check([act("count_and_circle", "Count", items=[{"art": "hat", "count": 3}, {"art": "hat", "count": 3}])])
        self.assertTrue(any("same item more than once" in w for w in r["warnings"]))
        self.assertFalse(any("same item more than once" in x for x in r["errors"]))

    def test_thanks_line_cap(self):
        r = check([act("count_and_circle", "Count", items=[{"art": "hat", "count": 3}])], thanks_line="x " * 60)
        self.assertTrue(any("thanks_line" in w for w in r["warnings"]))


class TitleFixTest(unittest.TestCase):
    TITLE = "Winter Fine Motor PreK: 12 No-Prep Trace and Color Pages"
    ERR = ("'Winter Fine Motor PreK: 12 No-Prep Trace and Color Pages' promises coloring pages, but only 4 of 12 "
           "activities are coloring pages (needs 50%). Rename it or rebalance the activities.")

    def test_the_d3a14dba_claim_is_fixed_without_a_model(self):
        c = {"title": self.TITLE, "activities": []}
        ch = HL.fix_title_claims(c, [self.ERR])
        self.assertTrue(ch)
        self.assertNotIn("Color", c["title"])
        self.assertIn("PreK", c["title"])
        self.assertTrue(c["title"].lower().endswith(("pages", "activities")))

    def test_an_error_about_another_text_is_left_alone(self):
        c = {"title": "Something Else PreK", "activities": []}
        self.assertEqual(HL.fix_title_claims(c, [self.ERR]), [])

    def test_rebalance_picks_the_pages_that_do_not_deliver_the_claim(self):
        acts = [{"type": "color_by_code", "title": "Color it"}] * 2 + [{"type": "trace_words", "title": "Trace"}] * 6
        msgs = HL.claim_swap_messages({"activities": acts}, [self.ERR])
        self.assertEqual(len(msgs), 2)                                       # 8 pages need 4 coloring, has 2
        self.assertIn("activity #8", msgs[0])

    def test_cover_title_is_shortened_keeping_the_grade(self):
        t = "Winter Fine Motor Skills and Early Finisher Printable Activities for PreK Learners: Trace, Find and Color"
        for lim in HL._TITLE_LIMITS:
            s = HL.shorten_title(t, lim)
            self.assertLessEqual(len(s), lim + 6)
            self.assertIn("PreK", s)
        self.assertEqual(HL.shorten_title("Short PreK", 60), "Short PreK")

    def test_a_subtitle_goes_before_words_do(self):
        s = HL.shorten_title("Winter Fine Motor PreK: 12 No-Prep Pencil and Crayon Pages", 30)
        self.assertTrue(s.startswith("Winter Fine Motor PreK"))


class HealerNewFixesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.b = Path(self.tmp.name)
        self.repairs = []

    def healer(self, content):
        (self.b / "content.json").write_text(json.dumps(content))

        def rf(e, sw):
            self.repairs.append((list(e), sw)); return True
        return HL.Healer(self.b, rf, sleep=lambda s: None, deadline=lambda: 5000.0, log=lambda m: None)

    def test_title_claim_heals_with_no_model_call(self):
        h = self.healer({"title": TitleFixTest.TITLE, "grade": "PreK", "grades": ["PreK"], "thanks_line": "Hi!", "activities": []})
        res = h.heal(3, ["title_rule: " + TitleFixTest.ERR], "7 Marketing")
        self.assertTrue(res.progress)
        self.assertEqual(self.repairs, [])
        self.assertNotIn("Color", json.loads((self.b / "content.json").read_text())["title"])

    def test_title_claim_that_cannot_be_reworded_rebalances_pages(self):
        acts = [{"type": "trace_words", "title": "Trace"}] * 8
        h = self.healer({"title": "Coloring Pages", "grade": "PreK", "grades": ["PreK"], "thanks_line": "Hi!", "activities": acts})
        err = "'Coloring Pages' promises coloring pages, but only 0 of 8 activities are coloring pages (needs 50%). Rename it or rebalance the activities."
        res = h.heal(3, ["title_rule: " + err], "7")
        self.assertTrue(res.progress)
        self.assertTrue(self.repairs and self.repairs[0][1] is True)

    def test_subject_mix_goes_straight_to_a_swap(self):
        h = self.healer({"title": "Writing PreK", "grade": "PreK", "grades": ["PreK"], "thanks_line": "Hi!", "activities": []})
        res = h.heal(3, ["title_rule: ELA/Reading/Writing packet ('november writing activities') contains math activity "
                         "page(s): activity #5 (pdf p8) 'Count the Leaves'. Replace all math pages with ELA/reading/writing activities."], "7")
        self.assertTrue(res.progress)
        self.assertEqual([sw for _e, sw in self.repairs], [True])
        self.assertIn("activity #5", self.repairs[0][0][0])

    def test_banned_type_swaps_immediately_with_no_wasted_rewrite(self):
        h = self.healer({"title": "T PreK", "grade": "PreK", "grades": ["PreK"], "thanks_line": "Hi!", "activities": []})
        res = h.heal(2, ["PreK activity p7 'Christmas Beginning Sounds' is beginning_sound (letter-sound work), which the "
                         "reviewer treats as Kindergarten; PreK answers are circled"], "3")
        self.assertTrue(res.progress)
        self.assertEqual([sw for _e, sw in self.repairs], [True])

    def test_dot_count_conflict_heals_deterministically(self):
        h = self.healer({"title": "T PreK", "grade": "PreK", "grades": ["PreK"], "thanks_line": "Hi!",
                         "activities": [act("dot_to_dot", "Winter Star Dot to Dot", picture="star", max_num=10)]})
        res = h.heal(2, ["p1 'Winter Star Dot to Dot': The max_num of 10 exceeds the PreK range of numbers to 5"], "3")
        self.assertTrue(res.progress)
        self.assertEqual(self.repairs, [])
        self.assertEqual(json.loads((self.b / "content.json").read_text())["activities"][0]["params"]["picture"], "kite")

    def test_cover_overflow_shortens_the_title(self):
        long_t = "Winter Fine Motor Skills and Early Finisher Printable Activities for PreK Learners: Trace, Find and Color"
        h = self.healer({"title": long_t, "grade": "PreK", "grades": ["PreK"], "thanks_line": "Hi!", "activities": []})
        res = h.heal(3, ["pdf p1 (cover): title overflow, text outside the page"], "5b")
        self.assertTrue(res.progress)
        t = json.loads((self.b / "content.json").read_text())["title"]
        self.assertLess(len(t), len(long_t))
        self.assertIn("PreK", t)

    def test_named_pages_still_aim_at_activities_for_title_rule(self):
        self.assertEqual(DR._named_pages(["title_rule: ELA packet contains math activity page(s): activity #5 (pdf p8) 'x'"], 12), [5])


class CostAndVisibilityTest(unittest.TestCase):
    def test_magnific_is_unknown_cache_is_free_others_priced(self):
        d = Path(tempfile.mkdtemp())
        log = G.GenerationLog("s", root=d)
        log.record("a", "p", model="gpt-2-mini", image_size="1K")
        log.record("b", "p", model="cache", image_size="1K")
        log.record("c", "p", model="gemini-nano-banana-2.1", image_size="1K")
        log.record("d", "p", model="magnific:gpt-2-mini (fallback)", image_size="1K")
        r = log.cost_report()
        self.assertEqual((r["unknown"], r["cached"], r["images"]), (2, 1, 4))
        self.assertAlmostEqual(r["usd"], 0.0336, places=4)
        self.assertAlmostEqual(log.cost_estimate(), 0.0336, places=4)

    def test_heal_note_lands_in_the_progress_file(self):
        oid = "heal-vis-test"
        import oakwonder.common as CM
        saved = CM.ROOT
        d = Path(tempfile.mkdtemp())
        (d / "orders").mkdir()
        try:
            PRG.ROOT = d
            PRG.init(oid, 2, "slug")
            PRG.heal_note(oid, "fixed page text: thanks_line shortened")
            PRG.heal_note(oid, "fixed page text: thanks_line shortened")      # no duplicate lines
            self.assertEqual(PRG.load(oid)["healed"], ["fixed page text: thanks_line shortened"])
            PRG.heal_note("no-such-order", "x")                                   # never raises
        finally:
            PRG.ROOT = saved


if __name__ == "__main__":
    unittest.main()


class StuckPageTest(unittest.TestCase):
    def test_same_page_reworded_by_reviewer_gets_a_swap_on_second_hit(self):
        import tempfile, json as _j
        from pathlib import Path
        d = Path(tempfile.mkdtemp()); (d / "content.json").write_text(_j.dumps({"grade": "PreK", "activities": [act("trace_numbers", f"T{i}", numbers=[1, 2]) for i in range(11)]}))
        calls = []
        h = HL.Healer(d, lambda e, sw: calls.append(sw) or True, sleep=lambda s: None, deadline=lambda: 9999, log=lambda m: None)
        h.heal(2, ["p11 'Winter Clothing Sort': text labels need reading"], "3 Content & Grade Check")
        h.heal(2, ["p11 'Winter Clothes Sort': category pills are text-only"], "3 Content & Grade Check")
        self.assertEqual(calls, [False])          # second hit: the page is replaced, not re-argued
        cc = _j.loads((d / "content.json").read_text())
        self.assertEqual(cc["activities"][10]["type"], "trace_shapes")
        self.assertEqual(len(cc["activities"]), 11)

    def test_exit_4_before_the_art_step_is_not_an_image_outage(self):
        import tempfile, json as _j
        from pathlib import Path
        d = Path(tempfile.mkdtemp()); (d / "art_plan.json").write_text(_j.dumps({"items": [{"name": "sled"}]}))
        f = HL.classify([], 4, "", d)
        self.assertNotIn(HL.ART_MISSING, [x.kind for x in f])
        (d / "art").mkdir()
        self.assertIn(HL.ART_MISSING, [x.kind for x in HL.classify([], 4, "", d)])
