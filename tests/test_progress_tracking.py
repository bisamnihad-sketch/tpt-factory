import json
import tempfile
import unittest
from pathlib import Path

import _support  # noqa: F401

import server as S  # noqa: E402
from oakwonder import autobuild as AB, progress as PRG  # noqa: E402


class ProgressTrackingTests(unittest.TestCase):
    def test_autobuild_step_does_not_duplicate_same_stage_timings(self):
        orig_root = PRG.ROOT
        try:
            with tempfile.TemporaryDirectory() as tmp:
                PRG.ROOT = Path(tmp)
                oid = "t1234567"
                PRG.init(oid, 6, slug="test-slug")
                AB._step(oid, "4 Art", "1/6 clipart (sled)")
                AB._step(oid, "4 Art", "2/6 clipart (hat)")
                AB._step(oid, "4 Art", "3/6 clipart (mitten)")
                d = PRG.load(oid)
                self.assertEqual(d["current_step"], "4 Art")
                self.assertEqual(d["current_item"], "3/6 clipart (mitten)")
                self.assertEqual(len(d.get("timings") or []), 0)

                AB._step(oid, "5 Layout & Page Check", "rendering draft PDF")
                AB._step(oid, "5 Layout & Page Check", "page 8/16")
                d2 = PRG.load(oid)
                self.assertEqual(len(d2["timings"]), 1)
                self.assertEqual(d2["timings"][0]["stage"], "4 Art")
        finally:
            PRG.ROOT = orig_root

    def test_progress_inferred_does_not_jump_to_75_on_meta_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp)
            slug = "winter-test-k"
            bdir = troot / "build" / slug
            (bdir / "art" / "clean").mkdir(parents=True)
            (bdir / "qa").mkdir(parents=True)
            (bdir / "content.json").write_text("{}", encoding="utf-8")
            (bdir / "qa" / "grade.json").write_text(json.dumps({"stale": False}), encoding="utf-8")
            (bdir / "art_plan.json").write_text(json.dumps({"items": [{"name": "sled"}, {"name": "hat"}]}), encoding="utf-8")
            (bdir / "art" / "clean" / "sled.png").write_bytes(b"png")
            (bdir / "art" / "clean" / "hat.png").write_bytes(b"png")
            # Even if meta.json is written during draft layout, before qa/pages.json + final PDF
            (bdir / "meta.json").write_text(json.dumps({"NP": 16}), encoding="utf-8")
            (bdir / "qa" / "draft.pdf").write_bytes(b"pdf")

            orig_project_dir = S.project_dir
            try:
                S.project_dir = lambda: str(troot)
                o = {"id": "o1", "pages": 6, "term": "winter test", "hermes_pid": 99999}
                r = S.progress_inferred(o, user=None, slug_hint=slug)
                self.assertLess(r["percent"], 60)
                self.assertEqual(r["stage_index"], 3)
                self.assertEqual(len(r["stages"]), 6)
                self.assertEqual(r["stages"][0]["status"], "done")
                self.assertEqual(r["stages"][1]["status"], "done")
                self.assertEqual(r["stages"][2]["status"], "active")
            finally:
                S.project_dir = orig_project_dir

    def test_progress_never_clobbers_newer_explicit_step_backwards(self):
        with tempfile.TemporaryDirectory() as tmp:
            troot = Path(tmp)
            slug = "christmas-test-prek"
            bdir = troot / "build" / slug
            (bdir / "art" / "clean").mkdir(parents=True)
            (bdir / "qa").mkdir(parents=True)
            (troot / "orders").mkdir(parents=True)
            (bdir / "content.json").write_text("{}", encoding="utf-8")
            (bdir / "qa" / "grade.json").write_text(json.dumps({"stale": False}), encoding="utf-8")
            (bdir / "art_plan.json").write_text(json.dumps({"items": [{"name": "tree"}]}), encoding="utf-8")
            (bdir / "art" / "clean" / "tree.png").write_bytes(b"png")

            orig_root = PRG.ROOT
            orig_project_dir = S.project_dir
            try:
                PRG.ROOT = troot
                S.project_dir = lambda: str(troot)
                oid = "p1234567"
                PRG.init(oid, 6, slug=slug)
                AB._step(oid, "5b Page Check (Vision)", "sheet 2/4 (8/16 pages)")
                o = {
                    "id": oid,
                    "pages": 6,
                    "term": "christmas test",
                    "status": "Building (Hermes)",
                    "hermes_pid": 99999,
                    "hermes_started": "2026-12-02T20:00:00+00:00",
                }
                r = S.progress(o, user=None)
                self.assertEqual(r["current_step"], "5b Page Check (Vision)")
                self.assertEqual(r["current_item"], "sheet 2/4 (8/16 pages)")
                self.assertEqual(r["stage_index"], 4)
                self.assertGreaterEqual(r["percent"], 55)
                self.assertEqual(r["stages"][3]["status"], "active")
            finally:
                PRG.ROOT = orig_root
                S.project_dir = orig_project_dir


if __name__ == "__main__":
    unittest.main()
