"""The blueprint rulebook: one table for every planning rule, and blueprints.py reading from it."""
import re
import unittest

import _support  # noqa: F401

from oakwonder import blueprints as BPL, gradeband as GB, packet as PK, rulebook as RB, variety as VY


class OneSource(unittest.TestCase):
    def test_blueprints_names_are_the_rulebook_objects(self):
        for name in ("BAND_TYPES", "PUZZLE_TYPES", "TRACING_TYPES", "ALIASES", "_TITLE", "_DESC", "_LIT", "_MATH",
                     "_FAMILY", "_KIND_PREF", "_ELA_EXCLUDED", "_MATH_EXCLUDED", "_PUZZLE_CANON",
                     "allowed_types", "want_distinct", "max_tracing", "max_puzzles", "is_puzzle", "puzzle_key",
                     "describe", "_subject_mode"):
            self.assertIs(getattr(BPL, name), getattr(RB, name), name)

    def test_blueprints_keeps_no_rule_tables_of_its_own(self):
        src = open(BPL.__file__, encoding="utf-8").read()
        for table in ("BAND_TYPES = {", "PUZZLE_TYPES = frozenset", "ALIASES = {", "_TITLE = {", "_DESC = {",
                      "_KIND_PREF = {", "TRACING_TYPES = frozenset"):
            self.assertNotIn(table, src, table)

    def test_limits_are_the_values_planning_always_used(self):
        self.assertEqual(RB.MAX_PER_TYPE, VY.MAX_PER_MECHANIC)
        self.assertEqual((RB.MAX_PER_TYPE, RB.MAX_PICTURE_PAGES, RB.MAX_SHARED_TYPES, RB.TRACING_CAP), (2, 2, 3, 3))
        self.assertEqual((RB.PUZZLE_SHARE_DIV, RB.PUZZLE_TERM_SHARE_DIV, RB.DISTINCT_SHARE), (4, 2, 0.6))
        self.assertEqual((RB.WRITING_MIN_SHARE, RB.WRITING_PAGE_FACTOR), (0.5, 2))
        self.assertEqual(RB.WRITING_PAGE_FACTOR, round(1 / RB.WRITING_MIN_SHARE))
        self.assertEqual((RB.PAGES_MIN, RB.PAGES_MAX, RB.BLUEPRINTS_PER_ORDER), (4, 30, 3))

    def test_planner_prompt_states_the_rulebook_numbers(self):
        p = BPL.PROMPT
        self.assertIn(f"never more than {RB.MAX_PER_TYPE} of one type", p)
        self.assertIn(f"no picture on more than {RB.MAX_PICTURE_PAGES} pages", p)
        self.assertIn(f"to at most {RB.TRACING_CAP} pages per packet", p)
        self.assertIn(f"shares at most {RB.MAX_SHARED_TYPES} page types", p)
        for t in RB.TRACING_TYPES:
            self.assertIn(t, p)
        listed = re.search(r"- puzzles \(([^)]*)\)", p).group(1)
        self.assertEqual({x.strip() for x in listed.split(",")}, {RB.puzzle_key(t) for t in RB.PUZZLE_TYPES})


class Catalogue(unittest.TestCase):
    def test_every_offered_type_has_a_renderer_and_passes_the_grade_gate(self):
        for b in RB.BANDS:
            for t in RB.allowed_types(b):
                self.assertIn(t, PK.TYPES, (b, t))
                self.assertNotIn(t, GB.banned_types(b), (b, t))

    def test_entry_describes_a_type(self):
        e = RB.entry("sudoku", sections=False)
        self.assertTrue(e["renderer"] and e["puzzle"] and e["ms_only"])
        self.assertEqual(e["puzzle_key"], "sudoku")
        self.assertIn("picture_sudoku", e["aliases"])
        self.assertEqual(e["max_per_packet"], 2)
        self.assertEqual(e["allowed_bands"], [])  # known to the catalogue, not buildable on iTPT
        e = RB.entry("match_same", sections=False)        # phase 2a: the grade gate wins, K no longer lists it
        self.assertNotIn("k", e["listed_bands"]); self.assertNotIn("k", e["allowed_bands"]); self.assertIn("k", e["banned"])
        e = RB.entry("trace_words", sections=False)
        self.assertTrue(e["tracing"]); self.assertEqual(e["title_subject"], "literacy"); self.assertEqual(e["packet_class"], "writing")

    def test_catalogue_covers_every_renderer_and_listed_type(self):
        cat = RB.catalog(sections=False)
        for b in RB.BANDS:
            for t in RB.BAND_TYPES[b]:
                self.assertIn(t, cat)
        for t in PK.TYPES:
            if t != "custom_svg":
                self.assertIn(t, cat)

    def test_sections_family_per_band(self):
        e = RB.entry("count_and_circle")
        self.assertEqual(set(e["sections"]), set(e["allowed_bands"]))
        self.assertEqual(e["sections"]["k"], "counting")

    def test_limits_dict(self):
        lim = RB.limits()
        self.assertEqual(lim["MAX_PER_TYPE"], 2); self.assertEqual(lim["PAGES_MAX"], 30)


class Rules(unittest.TestCase):
    def test_puzzle_cap(self):
        self.assertEqual(RB.max_puzzles(12), 3); self.assertEqual(RB.max_puzzles(13), 4); self.assertEqual(RB.max_puzzles(2), 1)
        self.assertEqual(RB.max_puzzles(12, "winter puzzles"), 6)

    def test_tracing_cap(self):
        self.assertEqual(RB.max_tracing("k", 12), 3)
        self.assertIsNone(RB.max_tracing("k", 12, "handwriting practice"))
        self.assertIsNone(RB.max_tracing("prek", 12, "writing"))

    def test_distinct(self):
        self.assertEqual(RB.want_distinct(12, "k"), 8)
        self.assertEqual(RB.want_distinct(4, "k"), 3)

    def test_subject_mode_filters(self):
        self.assertTrue(all(t not in RB.ELA_EXCLUDED for t in RB.allowed_types("k", "reading comprehension")))
        self.assertTrue(all(t not in RB.MATH_EXCLUDED for t in RB.allowed_types("k", "math")))


class NoContradictions(unittest.TestCase):
    """Phase 1 recorded 25 places where two rule tables disagreed; phase 2a resolved them (gradeband wins for grade
    lists, mqa wins for subjects, puzzle title subjects declared in PUZZLE_TITLE_SUBJECT). A new one fails here."""

    def test_audit_is_clean(self):
        self.assertEqual(RB.audit(), [])

    def test_band_lists_hold_only_what_the_gate_accepts(self):
        for b in RB.BANDS:
            self.assertEqual(sorted(RB.BAND_TYPES[b]), sorted(GB.filter_allowed(b, RB.BAND_TYPES[b])), b)

    def test_title_subjects_follow_mqa(self):
        from oakwonder import mqa as MQA
        for t in ("blends_cvce", "vowel_teams", "rhyme", "reading_comprehension"):
            self.assertIn(t, RB.LIT_TYPES)
        for t in MQA.MATH_TYPES:
            self.assertIn(t, RB.MATH_TITLE_TYPES)


class RepairOutputPassesTitleCheck(unittest.TestCase):
    def test_every_fallback_title_fits_its_page(self):
        for b in RB.BANDS:
            for t in RB.allowed_types(b):
                for art in ("drum", "star", "book", ""):
                    a = {"type": t, "art": art}
                    BPL._retitle(a, set())
                    self.assertEqual(BPL.title_fits(a), "", (b, t, a["title"], a["skill"]))

    def test_word_problem_has_a_title(self):
        self.assertIn("word_problem", RB.TITLE_TEMPLATES)


def _plan(rows, name="Plan"):
    return {"key": "A", "name": name, "theme_art": ["drum", "star", "book"],
            "activities": [{"type": t, "title": f"{t} {i}", "skill": "s", "kind": BPL.kind_of(t), "standard": "K.CC.1",
                            "why_this_level": "fits", "art": art} for i, (t, art) in enumerate(rows)]}


class Settle(unittest.TestCase):
    def _cats(self, bp, term, grade, pages):
        return " | ".join(BPL.validate(bp, term, grade, pages))

    def test_page_count_is_made_exact(self):
        rows = [(t, "drum") for t in ("count_and_circle", "ten_frames", "addition_pictures", "trace_words", "rhyme",
                                       "label_picture", "maze", "word_search", "picture_graph", "shape_hunt")]
        bp = _plan(rows); BPL.settle(bp, "winter activities", "K", 8)
        self.assertEqual(len(bp["activities"]), 8)
        bp = _plan(rows[:6]); BPL.settle(bp, "winter activities", "K", 8)
        self.assertEqual(len(bp["activities"]), 8)
        self.assertNotIn("needs exactly", self._cats(bp, "winter activities", "K", 8))

    def test_no_picture_on_more_than_two_pages(self):
        rows = [(t, "drum") for t in ("count_and_circle", "ten_frames", "addition_pictures", "trace_words", "rhyme", "label_picture")]
        bp = _plan(rows); BPL.settle(bp, "winter activities", "K", 6)
        arts = [a["art"] for a in bp["activities"] if a.get("art")]
        self.assertLessEqual(max(arts.count(x) for x in arts), RB.MAX_PICTURE_PAGES)

    def test_math_term_gets_no_literacy_pages(self):
        rows = [(t, a) for t, a in (("count_and_circle", "drum"), ("ten_frames", "star"), ("rhyme", "book"),
                                    ("trace_words", "drum"), ("addition_pictures", "star"), ("label_picture", "book"))]
        bp = _plan(rows, "Winter Math"); BPL.settle(bp, "winter math", "K", 6)
        self.assertNotIn("contains ELA", self._cats(bp, "winter math", "K", 6))

    def test_reading_term_gets_its_share(self):
        rows = [(t, a) for t, a in (("count_and_write", "drum"), ("ten_frames", "star"), ("maze", "book"),
                                    ("sudoku", "drum"), ("addition_pictures", "star"), ("word_search", "book"),
                                    ("reading_comprehension", "drum"), ("category_sort", "star"))]
        bp = _plan(rows, "Winter Reading"); BPL.settle(bp, "winter reading comprehension", "1st", 8)
        self.assertNotIn("promises reading", self._cats(bp, "winter reading comprehension", "1st", 8))

    def test_secret_code_keeps_its_title_after_settle(self):
        rows = [(t, a) for t, a in (("secret_code", "bell"), ("rhyme", "star"), ("label_picture", "book"),
                                    ("read_and_match", "drum"), ("trace_words", "bell"), ("beginning_sound", "star"))]
        bp = _plan(rows, "Winter Words"); BPL.settle(bp, "winter literacy", "K", 6)
        self.assertNotIn("promises number work", self._cats(bp, "winter literacy", "K", 6))


if __name__ == "__main__":
    unittest.main()
