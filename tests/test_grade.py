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


class Review(unittest.TestCase):
    def _review(self, raw):
        from oakwonder import text
        self._real = text.ask
        text.ask = lambda prompt: raw
        self.addCleanup(setattr, text, "ask", self._real)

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

    def test_malformed_json_is_parsed_when_it_is_only_a_trailing_comma(self):
        tmp = Path(tempfile.mkdtemp(prefix="grade-")); b = _build(tmp)
        self._review(GOOD.replace('"keep", "why": "numbers 1-10 with dots"}', '"keep", "why": "numbers 1-10 with dots"},'))
        self.assertTrue(grade.review(b)["label_ok"])


if __name__ == "__main__":
    unittest.main()
