"""Grade fit: justification is required, the review is recorded, and a stale review is caught."""
import json, os, sys, tempfile, time, unittest
from pathlib import Path

import _support  # noqa: F401

from oakwonder import grade

GOOD = """{"label_ok": true, "label_note": "Kindergarten fits.",
 "activities": [{"i": 1, "title": "Trace the Numbers", "verdict": "keep", "why": "numbers 1-10 with dots"}]}"""
BAD = """{"label_ok": false, "label_note": "This is first grade work.",
 "activities": [{"i": 1, "title": "Trace the Numbers", "verdict": "adjust", "why": "traces to 20 and writes the word"}]}"""


def _build(tmp: Path, content: dict | None = None) -> Path:
    (tmp / "qa").mkdir(parents=True, exist_ok=True)
    (tmp / "meta.json").write_text(json.dumps({"slug": "t", "grade": "Kindergarten", "grades": ["K"]}))
    (tmp / "content.json").write_text(json.dumps(content or {
        "title": "T", "grade": "Kindergarten",
        "activities": [{"type": "trace_numbers", "title": "Trace the Numbers", "skill": "numbers 1-10",
                        "standard": "K.CC.A.3", "why_this_level": "counts to ten with dots"}]}))
    return tmp


class Justification(unittest.TestCase):
    def test_reports_the_fields_a_page_owes(self):
        c = {"activities": [{"type": "maze", "title": "Maze", "skill": "fine motor"},
                            {"type": "trace_numbers", "title": "N", "skill": "s", "standard": "K.CC.A.3",
                             "why_this_level": "fits"}]}
        lack = grade.missing_fields(c)
        self.assertEqual([x["i"] for x in lack], [1])
        self.assertEqual(sorted(lack[0]["missing"]), ["standard", "why_this_level"])

    def test_only_adjust_and_relabel_count_as_offenders(self):
        rep = {"activities": [{"verdict": "keep"}, {"verdict": "adjust"}, {"verdict": "relabel"}]}
        self.assertEqual([a["verdict"] for a in grade.offenders(rep)], ["adjust", "relabel"])

    def test_old_content_is_legacy_and_new_content_is_not(self):
        tmp = Path(tempfile.mkdtemp(prefix="grade-")); _build(tmp)
        self.assertFalse(grade.is_legacy(tmp), "content written now must be held to the contract")
        old = time.mktime((2026, 11, 1, 9, 0, 0, 0, 0, -1))
        os.utime(tmp / "content.json", (old, old))
        self.assertTrue(grade.is_legacy(tmp))


class Condense(unittest.TestCase):
    def test_list_of_dicts_keeps_words_counts_and_questions(self):
        a = {"type": "reading_comprehension", "title": "Read", "params": {
            "words": [{"word": "leaf", "art": "leaf"}, {"word": "pie", "art": "pie"}],
            "sentences": [{"sentence": "I see a red leaf."}, {"sentence": "The turkey is big."}],
            "items": [{"art": "dot", "count": 3}, {"art": "dot", "count": 5}],
            "questions": [{"q": "What is big?", "choices": ["turkey", "leaf"], "answer": "turkey"}]}}
        keep = grade._condense(a)
        self.assertEqual(keep["words"], [{"word": "leaf", "art": "leaf"}, {"word": "pie", "art": "pie"}])
        self.assertEqual(keep["sentences"][1]["sentence"], "The turkey is big.")
        self.assertEqual(keep["items"][1]["count"], 5)
        self.assertEqual(keep["questions"][0]["answer"], "turkey")

    def test_only_the_first_six_entries_are_kept(self):
        a = {"params": {"words": [{"word": f"w{i}"} for i in range(9)]}}
        self.assertEqual(len(grade._condense(a)["words"]), 6)

    def test_svg_keys_and_long_strings_are_stripped_inside_entries(self):
        a = {"params": {"questions": [{"q": "x" * 200, "base_svg": "<path/>", "answer": "a"}]}}
        q = grade._condense(a)["questions"][0]
        self.assertNotIn("base_svg", q)
        self.assertEqual(len(q["q"]), 83)          # 80 chars + "..."
        self.assertTrue(q["q"].endswith("..."))


class CheckLimits(unittest.TestCase):
    def test_prek_sentence_reading_and_writing_is_flagged(self):
        for t in ("reading_comprehension", "read_and_match", "fill_in_the_blank", "trace_sentences"):
            c = {"grade": "PreK", "activities": [{"type": t, "title": "Read It", "params": {}}]}
            w = grade.check_limits(c)
            self.assertEqual(len(w), 1, t)
            self.assertIn(f"PreK activity p1 'Read It' requires sentence reading/writing ({t})", w[0])

    def test_prek_count_over_10_is_flagged(self):
        c = {"grade": "PreK", "activities": [{"type": "count_and_write", "title": "Count", "params": {"items": [{"art": "dot", "count": 12}]}}]}
        w = grade.check_limits(c)
        self.assertEqual(len(w), 1)
        self.assertIn("uses number/count 12 > 10", w[0])

    def test_prek_number_list_over_10_is_flagged(self):
        c = {"grade": "PreK", "activities": [{"type": "trace_numbers", "title": "Trace", "params": {"numbers": [2, 5, 11]}}]}
        self.assertIn("uses number/count 11 > 10", grade.check_limits(c)[0])

    def test_prek_within_the_limits_is_clean(self):
        c = {"grade": "PreK", "activities": [
            {"type": "trace_numbers", "title": "Trace 1-5", "params": {"numbers": [1, 2, 3, 4, 5]}},
            {"type": "count_and_write", "title": "Count", "params": {"items": [{"art": "dot", "count": 5}, {"art": "dot", "count": 10}]}}]}
        self.assertEqual(grade.check_limits(c), [])

    def test_k_trace_sentences_with_copy_is_flagged(self):
        c = {"grade": "Kindergarten", "activities": [{"type": "trace_sentences", "title": "Copy It", "params": {"copy": True, "sentences": [{"sentence": "I see a leaf."}]}}]}
        w = grade.check_limits(c)
        self.assertEqual(len(w), 1)
        self.assertIn("has trace_sentences copy=True", w[0])
        self.assertIn("belongs to 1st grade", w[0])

    def test_k_trace_only_is_fine_but_a_count_over_20_is_not(self):
        c = {"grade": "Kindergarten", "activities": [
            {"type": "trace_sentences", "title": "Trace It", "params": {"sentences": [{"sentence": "I see a leaf."}]}},
            {"type": "count_and_write", "title": "Count", "params": {"items": [{"art": "dot", "count": 21}]}}]}
        w = grade.check_limits(c)
        self.assertEqual(len(w), 1)
        self.assertIn("p2 'Count' uses number/count 21 > 20", w[0])
        c["activities"][1]["params"]["items"][0]["count"] = 20
        self.assertEqual(grade.check_limits(c), [])

    def test_first_grade_copy_is_not_flagged(self):
        c = {"grade": "1st Grade", "activities": [{"type": "trace_sentences", "title": "Copy It", "params": {"copy": True, "sentences": [{"sentence": "I see a leaf."}]}}]}
        self.assertEqual(grade.check_limits(c), [])

    def test_warnings_reach_the_reviewer_prompt(self):
        c = {"title": "T", "grade": "Kindergarten", "activities": [
            {"type": "trace_sentences", "title": "Copy It", "params": {"copy": True, "sentences": []}}]}
        prompt = grade.build_prompt(c, {"grade": "Kindergarten"})
        self.assertIn("Deterministic checks", prompt)
        self.assertIn("has trace_sentences copy=True", prompt)


class Review(unittest.TestCase):
    def _review(self, raw):
        """Patch the lane grade.review() actually calls.

        grade.review uses lib.generate._cc_ask (it moved off oakwonder.text when vision
        and QA were switched to CommandCode), so patching text.ask left this test hitting
        the live network and asserting on a real model's opinion.
        """
        from lib import generate as G
        self.addCleanup(setattr, G, "_cc_ask", G._cc_ask)
        G._cc_ask = lambda prompt, *a, **k: raw

    def test_records_verdicts_and_notices_a_changed_content(self):
        tmp = Path(tempfile.mkdtemp(prefix="grade-")); b = _build(tmp)
        self._review(GOOD)
        rep = grade.review(b)
        self.assertTrue(rep["label_ok"])
        self.assertEqual(rep["activities"][0]["verdict"], "keep")
        self.assertFalse(grade.load(b)["stale"])
        c = json.loads((b / "content.json").read_text())
        c["activities"][0]["title"] = "Trace the Numbers Again"
        (b / "content.json").write_text(json.dumps(c))
        self.assertTrue(grade.load(b)["stale"], "a review must not survive a content change")

    def test_bad_review_is_reported_not_hidden(self):
        tmp = Path(tempfile.mkdtemp(prefix="grade-")); b = _build(tmp)
        self._review(BAD)
        rep = grade.review(b)
        self.assertFalse(rep["label_ok"])
        self.assertEqual(len(grade.offenders(rep)), 1)
        self.assertIn("needs work", grade.summary(rep))

    def test_review_runs_before_meta_json_exists(self):
        """Step 3.3: grade right after content.json is written, before the PDF render makes meta.json."""
        tmp = Path(tempfile.mkdtemp(prefix="grade-")); b = _build(tmp)
        (b / "meta.json").unlink()
        self._review(GOOD)
        rep = grade.review(b)
        self.assertTrue(rep["label_ok"])
        self.assertEqual(rep["grade"], "Kindergarten")     # fell back to the content's own grade
        self.assertFalse(grade.load(b)["stale"])

    def test_malformed_json_is_parsed_when_it_is_only_a_trailing_comma(self):
        tmp = Path(tempfile.mkdtemp(prefix="grade-")); b = _build(tmp)
        self._review(GOOD.replace('"keep", "why": "numbers 1-10 with dots"}', '"keep", "why": "numbers 1-10 with dots"},'))
        self.assertTrue(grade.review(b)["label_ok"])


if __name__ == "__main__":
    unittest.main()
