"""The content gate must never be written around: commit() accepts only a passing file."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from oakwonder import contentrepair as CR   # noqa: E402


def gate(path: Path) -> dict:
    """Stand-in gate: content carries its own verdict in `_ok`."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    ok = bool(data.get("_ok"))
    return {"ok": ok, "errors": [] if ok else [f"problem in {data.get('tag')}"], "warnings": []}


class CommitTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.cpath = self.dir / "content.json"
        self.cpath.write_text(json.dumps({"tag": "original", "_ok": True}), encoding="utf-8")

    def _commit(self, candidate, repairs, extra=None, rounds=2):
        calls = []

        def fake_repair(content, errors, ask, model, allow_swap=False):
            calls.append(list(errors))
            return repairs.pop(0) if repairs else None

        with mock.patch.object(CR.CC, "check_content", gate), \
             mock.patch.object(CR.DR, "_repair", fake_repair), \
             mock.patch.object(CR, "forbidden_pairs", lambda c, f: ["HINT"]):
            result = CR.commit(self.cpath, candidate, ask=lambda *a, **k: "", model="m",
                               rounds=rounds, extra_errors=extra)
        return result, calls

    def test_a_repair_that_never_passes_is_not_written(self):
        result, calls = self._commit({"tag": "bad", "_ok": False},
                                     [{"tag": "still-bad", "_ok": False}] * 3)
        self.assertIsNone(result)
        self.assertEqual(json.loads(self.cpath.read_text())["tag"], "original")
        self.assertFalse((self.dir / "content.json.candidate").exists())
        self.assertEqual(len(calls), 2)          # one repair per round; the last check ends it

    def test_a_passing_repair_is_the_only_thing_written(self):
        result, _ = self._commit({"tag": "bad", "_ok": False},
                                 [{"tag": "good", "_ok": True}])
        self.assertIsNotNone(result)
        self.assertEqual(json.loads(self.cpath.read_text())["tag"], "good")

    def test_grade_objections_ride_along_with_the_first_repair(self):
        _, calls = self._commit({"tag": "bad", "_ok": False},
                                [{"tag": "good", "_ok": True}],
                                extra=["p4 'Stocking Word Trace': too hard for K"])
        self.assertTrue(any("too hard for K" in e for e in calls[0]))
        self.assertIn("HINT", calls[0])

    def test_catalogue_hints_repeat_on_later_rounds(self):
        _, calls = self._commit({"tag": "bad", "_ok": False},
                                [{"tag": "mid", "_ok": False}, {"tag": "good", "_ok": True}])
        self.assertIn("HINT", calls[1])
        self.assertFalse(any("too hard" in e for e in calls[1]))


class EnforceTest(unittest.TestCase):
    def test_a_passing_file_is_left_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "content.json"
            p.write_text(json.dumps({"tag": "ok", "_ok": True}), encoding="utf-8")
            with mock.patch.object(CR.CC, "check_content", gate), \
                 mock.patch.object(CR.DR, "_repair", side_effect=AssertionError("no repair needed")):
                self.assertIsNotNone(CR.enforce(p, ask=lambda *a, **k: "", model="m"))

    def test_a_blocked_file_is_repaired_in_place(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "content.json"
            p.write_text(json.dumps({"tag": "blocked", "_ok": False}), encoding="utf-8")
            with mock.patch.object(CR.CC, "check_content", gate), \
                 mock.patch.object(CR.DR, "_repair",
                                   lambda *a, **k: {"tag": "fixed", "_ok": True}), \
                 mock.patch.object(CR, "forbidden_pairs", lambda c, f: []):
                self.assertIsNotNone(CR.enforce(p, ask=lambda *a, **k: "", model="m"))
            self.assertEqual(json.loads(p.read_text())["tag"], "fixed")


class ForbiddenHintTest(unittest.TestCase):
    def test_hint_names_each_pair_and_how_many_to_change(self):
        rows = [{"i": 1, "why": "type+art", "type": "trace_and_copy_words", "art": "bell"},
                {"i": 7, "why": "type+art", "type": "trace_and_copy_words", "art": "gift"},
                {"i": 11, "why": "type+art", "type": "read_and_match", "art": "bell"},
                {"i": 2, "why": "title", "type": "", "art": ""}]
        with mock.patch.object(CR.COR, "repeats", lambda content, folder: rows):
            hints = CR.forbidden_pairs({"activities": []}, None)
        text = "\n".join(hints)
        self.assertIn("do not use 'trace_and_copy_words' with picture 'bell'", text)
        self.assertIn("do not use 'read_and_match' with picture 'bell'", text)
        self.assertIn("Change at least 1", text)


class NamedPagesTest(unittest.TestCase):
    """A validator error the repair cannot read is a build that dies on a fixable defect."""

    def test_a_mechanic_cap_error_is_read(self):
        from oakwonder import draft as DR
        err = "3 pages use 'count_and_circle' (max 2 per packet): pages [1, 2, 10]"
        self.assertEqual(DR._named_pages([err], 12), [1, 2, 10])

    def test_the_activity_form_wins_over_stray_p_numbers(self):
        from oakwonder import draft as DR
        err = "activity #3 (pdf p19 'Kitchen Sort'): page check failed"
        self.assertEqual(DR._named_pages([err], 12), [3])

    def test_pages_outside_the_packet_are_dropped(self):
        from oakwonder import draft as DR
        self.assertEqual(DR._named_pages(["pages [1, 40]"], 10), [1])

    def test_the_gate_message_speaks_the_repair_language(self):
        from oakwonder import variety as VA
        acts = [{"type": "count_and_circle"} for _ in range(3)] + [{"type": "match_same"}] * 3
        rep = VA.audit({"activities": acts}, peer_list=[], pages=len(acts))
        text = " ".join(rep["errors"])
        self.assertIn("activity #1, activity #2, activity #3", text)
        self.assertIn("change at least 1", text)


if __name__ == "__main__":
    unittest.main()
