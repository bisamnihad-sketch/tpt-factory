"""Activity-variety gate: content_check must refuse a packet that repeats mechanics.

Measured cause (corpus, Nov 2026): 147 activity pages across 13 packets, 65 of the
pages (44%) repeated a mechanic the same packet already used, four packets used only
4-5 distinct mechanics, and three same-grade packets opened with the identical
trace_numbers -> count_and_circle -> count_and_write. content_check validated types,
grade limits and page fill, but never repetition, so every one of those packets
passed every gate.

These tests pin the four rules and, most importantly, the legacy cutover: packets
written before variety.VARIETY_FROM must stay PASSING, or a rebuild of a real sold
product would be blocked by a rule that did not exist when it was made.

The page-fill and grade-limit gates are mocked out of the content_check integration
tests below: they are covered by test_content_fill and test_grade, and leaving them
on would make every fixture fail for a reason this file is not testing.
"""
from __future__ import annotations

import json
import os
import time
import unittest
from pathlib import Path
from unittest import mock

import _support  # noqa: F401  (sets up import paths + isolated env)

from oakwonder import content_check as CC, variety as VY

# Real packet.TYPES names. A fixture built from invented names fails the unknown-type
# check first, which hides whatever the test meant to prove.
MATH = ["count_and_circle", "count_and_write", "ten_frames", "addition_pictures",
        "subtraction_crossout", "number_bonds", "compare_quantities", "trace_numbers",
        "missing_numbers", "number_line_jumps"]
ELA = ["trace_words", "label_picture", "letter_sound_write", "read_and_match",
       "fill_in_the_blank", "syllable_clap", "category_sort", "trace_and_copy_words",
       "trace_sentences", "reading_comprehension", "list_writing", "sentence_starter",
       "sequence_123", "match_same", "word_search", "pattern_ab", "color_by_code"]


def _packet(pages, grades=("K",), slug="test-variety-k", term="variety test"):
    """A content dict with `pages` activity types and every field the graders require."""
    acts = []
    for i, t in enumerate(pages, 1):
        acts.append({
            "type": t, "title": f"Page {i} {t}", "instr": "Do it.",
            "skill": f"skill-{i}", "standard": "K.CC.A.1",
            "why_this_level": "Matches this grade.", "kind": "math",
            "params": {},
        })
    return {"slug": slug, "title": "Variety Test Packet", "term": term,
            "grade": grades[0], "grades": list(grades),
            "activity_pages": len(acts), "activities": acts}


class VarietyRules(unittest.TestCase):
    def test_mechanic_used_more_than_cap_is_an_error(self):
        res = VY.audit(_packet(["count_and_circle"] * 3 + MATH[1:7]))
        self.assertFalse(res["ok"])
        self.assertTrue(any("3 pages use 'count_and_circle'" in e for e in res["errors"]),
                        res["errors"])

    def test_two_pages_of_one_mechanic_is_allowed(self):
        """Purposeful repetition (introduce then practice) is legal; filler is not."""
        res = VY.audit(_packet(["count_and_circle", "count_and_circle"] + MATH[1:7]))
        self.assertNotIn("count_and_circle", " ".join(res["errors"]))

    def test_too_few_distinct_mechanics_is_an_error(self):
        res = VY.audit(_packet(["count_and_circle"] * 2 + ["trace_numbers"] * 2
                               + ["ten_frames"] * 2 + ["pattern_ab"] * 2))
        self.assertFalse(res["ok"])
        self.assertEqual(res["distinct"], 4)
        self.assertLess(res["distinct"], res["need_distinct"])
        self.assertTrue(any("distinct mechanic" in e for e in res["errors"]), res["errors"])

    def test_custom_svg_is_capped_and_counted_as_one_mechanic(self):
        res = VY.audit(_packet(["custom_svg"] * 3 + MATH[1:6]))
        self.assertFalse(res["ok"])
        self.assertEqual(res["custom_svg"], 3)
        self.assertTrue(any("custom_svg" in e for e in res["errors"]), res["errors"])

    def test_identical_opening_as_a_same_band_peer_is_an_error(self):
        peer = {"slug": "other-k", "grades": ["k"],
                "mechanics": ["trace_numbers", "count_and_circle", "count_and_write"]}
        mine = _packet(["trace_numbers", "count_and_circle", "count_and_write"] + MATH[3:7])
        res = VY.audit(mine, [peer])
        self.assertFalse(res["ok"])
        self.assertEqual(res["opening_clash"], ["other-k"])
        self.assertTrue(any("opening" in e for e in res["errors"]), res["errors"])

    def test_a_different_grade_band_peer_does_not_clash(self):
        peer = {"slug": "other-prek", "grades": ["prek"],
                "mechanics": ["trace_numbers", "count_and_circle", "count_and_write"]}
        mine = _packet(["trace_numbers", "count_and_circle", "count_and_write"] + MATH[3:7])
        peers_in_band = [p for p in [peer] if VY.grades_of(mine) & set(p["grades"])]
        self.assertEqual(peers_in_band, [])
        self.assertTrue(VY.audit(mine, peers_in_band)["ok"])

    def test_short_packets_are_not_held_to_the_six_mechanic_floor(self):
        """A 4-page packet cannot hold six mechanics; the floor scales with pages."""
        self.assertEqual(VY.min_distinct(12), 6)
        self.assertEqual(VY.min_distinct(9), 5)
        self.assertEqual(VY.min_distinct(6), 4)
        self.assertEqual(VY.min_distinct(4), 0)
        res = VY.audit(_packet(MATH[:4]))
        self.assertTrue(res["ok"], res["errors"])

    def test_grade_labels_normalise_to_bands(self):
        self.assertEqual(VY._norm_band(["PreK"]), {"prek"})
        self.assertEqual(VY._norm_band(["Preschool"]), {"prek"})
        self.assertEqual(VY._norm_band(["Kindergarten"]), {"k"})
        self.assertEqual(VY._norm_band(["K"]), {"k"})
        self.assertEqual(VY._norm_band(["1st Grade"]), {"1"})
        self.assertEqual(VY._norm_band(["prek", "K"]), {"prek", "k"})


class LegacyCutover(unittest.TestCase):
    """Packets written before VARIETY_FROM must keep passing content_check."""

    def _write(self, tmp: Path, content: dict, mtime: str) -> Path:
        b = tmp / content["slug"]
        b.mkdir(parents=True, exist_ok=True)
        p = b / "content.json"
        p.write_text(json.dumps(content), encoding="utf-8")
        ts = time.mktime(time.strptime(mtime, "%Y-%m-%dT%H:%M:%S"))
        os.utime(p, (ts, ts))
        return p

    def _check(self, p: Path, legacy: bool) -> dict:
        with mock.patch.object(CC.GR, "is_legacy", return_value=legacy), \
             mock.patch.object(CC.GR, "check_limits", return_value=[]), \
             mock.patch.object(CC.GR, "check_reps", return_value=[]):
            return CC.check_content(p)

    def test_packet_before_cutover_still_passes_with_bad_variety(self):
        tmp = Path(_support.tmpdir("variety-legacy"))
        bad = _packet(["count_and_circle"] * 6 + MATH[1:5])
        p = self._write(tmp, bad, "2026-11-01T00:00:00")
        self.assertTrue(VY.exempt(p.parent)[0])
        res = self._check(p, legacy=True)
        self.assertTrue(res["ok"], res["errors"])

    def test_packet_after_cutover_fails_on_bad_variety(self):
        tmp = Path(_support.tmpdir("variety-new"))
        bad = _packet(["count_and_circle"] * 6 + MATH[1:5])
        p = self._write(tmp, bad, "2026-12-01T00:00:00")
        self.assertFalse(VY.exempt(p.parent)[0])
        res = self._check(p, legacy=False)
        self.assertFalse(res["ok"])
        self.assertTrue(any("count_and_circle" in e for e in res["errors"]), res["errors"])

    def test_rebuild_is_informational_not_blocking(self):
        tmp = Path(_support.tmpdir("variety-rebuild"))
        bad = _packet(["count_and_circle"] * 6 + MATH[1:5])
        bad["rebuild_of"] = "some-sold-product"
        p = self._write(tmp, bad, "2026-12-01T00:00:00")
        res = self._check(p, legacy=False)
        self.assertTrue(res["ok"], res["errors"])
        self.assertTrue(any("rebuild" in w for w in res["warnings"]), res["warnings"])

    def test_gate_uses_the_corpus_on_disk_not_the_json_log(self):
        """A packet built but not recorded in activity_log.json is still a peer."""
        tmp = Path(_support.tmpdir("variety-peers"))
        for parent in ("build", "products"):
            (tmp / parent).mkdir(parents=True, exist_ok=True)
        opening = ["trace_numbers", "count_and_circle", "count_and_write"]
        old = _packet(opening + MATH[3:7], slug="already-built-k")
        ob = tmp / "build" / "already-built-k"
        ob.mkdir(parents=True, exist_ok=True)
        (ob / "content.json").write_text(json.dumps(old), encoding="utf-8")
        new = _packet(opening + MATH[4:8], slug="new-k")
        nb = tmp / "build" / "new-k"
        nb.mkdir(parents=True, exist_ok=True)
        (nb / "content.json").write_text(json.dumps(new), encoding="utf-8")
        # peers come from the whole catalogue (every account); point it at this tree
        import os
        old_env = os.environ.get("TPT_CORPUS_ROOTS"); os.environ["TPT_CORPUS_ROOTS"] = str(tmp)
        try:
            res = VY.check(nb)
        finally:
            os.environ["TPT_CORPUS_ROOTS"] = old_env or ""
        self.assertEqual(res["opening_clash"], ["already-built-k"])
        self.assertFalse(res["ok"])

    def test_cutover_date_is_not_in_the_future(self):
        """A future VARIETY_FROM silently disables the gate for everything built
        between now and then, and every packet still passes — the exact failure this
        file exists to prevent."""
        import datetime as dt
        cut = dt.datetime.fromisoformat(VY.VARIETY_FROM)
        self.assertLessEqual(cut, dt.datetime.now() + dt.timedelta(minutes=5))


class PlannerPromptCarriesTheRules(unittest.TestCase):
    """A rule the planner cannot see is not enforceable. The prompt must name the
    concrete openers already taken in this grade band, not just say 'be varied'."""

    def test_variety_block_lists_taken_openers_and_an_allowed_menu(self):
        from oakwonder import text as TX
        tmp = Path(_support.tmpdir("variety-prompt"))
        nd = tmp / "build" / "new-k"
        nd.mkdir(parents=True)
        brief = nd / "brief.json"
        brief.write_text(json.dumps({"term": "december math kindergarten", "grades": ["K"],
                                     "activity_pages": 10}), encoding="utf-8")
        taken = [{"slug": "november-activities-kindergarten",
                  "opening": ["trace_numbers", "count_and_circle", "count_and_write"]}]
        with mock.patch.object(TX, "_corpus_peers", return_value=taken):
            block = TX.variety_block(brief)
        self.assertIn("november-activities-kindergarten", block)
        self.assertIn("trace_numbers -> count_and_circle -> count_and_write", block)
        menus = block.split("must match one of these sequences instead")[1]
        self.assertNotIn("trace_numbers -> count_and_circle -> count_and_write\n    ", menus)
        # the menu must be math for a math brief and must offer real sequences
        self.assertIn("ten_frames", menus)

    def test_variety_block_survives_an_unreadable_brief(self):
        from oakwonder import text as TX
        tmp = Path(_support.tmpdir("variety-prompt-bad"))
        brief = tmp / "brief.json"
        brief.write_text("not json", encoding="utf-8")
        block = TX.variety_block(brief)          # must not raise
        self.assertIn("ACTIVITY VARIETY", block)

    def test_prompt_template_has_the_placeholder(self):
        tpl = (Path(_support.ROOT) / "shared/prompts/content_writing.txt").read_text(encoding="utf-8")
        self.assertIn("{VARIETY_RULES}", tpl)


if __name__ == "__main__":
    unittest.main()
