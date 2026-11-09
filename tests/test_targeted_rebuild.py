"""Tests for targeted page rebuilds (tools/ow rebuild_prep + pagecheck verdict preservation)."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

import _support

from oakwonder import rebuild_prep


class TargetedRebuildTest(unittest.TestCase):
    def _make_sample_project(self, root: Path, old_slug: str = "nov-writing-k"):
        b = root / "build" / old_slug
        p = root / "products" / old_slug
        (b / "art" / "clean").mkdir(parents=True, exist_ok=True)
        (b / "qa" / "pages").mkdir(parents=True, exist_ok=True)
        (b / "marketing").mkdir(parents=True, exist_ok=True)
        p.mkdir(parents=True, exist_ok=True)

        from PIL import Image
        for art_name in ("leaf", "pie", "turkey"):
            Image.new("RGBA", (48, 48), (0, 0, 0, 255)).save(b / "art" / "clean" / f"{art_name}.png")

        content = {
            "slug": old_slug,
            "title": "November Writing Activities Kindergarten",
            "term": "november writing activities",
            "grade": "Kindergarten",
            "grades": ["K"],
            "activity_pages": 4,
            "activities": [
                {"type": "trace_and_copy_words", "title": "Trace and Copy", "instr": "Trace and copy.",
                 "skill": "writing words", "kind": "writing", "params": {"words": [{"word": "leaf", "art": "leaf"}]}},
                {"type": "count_and_write", "title": "Count the Pies", "instr": "Count.",
                 "skill": "counting to 5", "kind": "math", "params": {"items": [{"art": "pie", "count": 3}]}},
                {"type": "maze", "title": "Turkey Maze", "instr": "Follow the path.",
                 "skill": "fine motor", "kind": "readiness", "params": {"start_art": "turkey", "end_art": "pie"}},
                {"type": "count_and_circle", "title": "Count and Circle", "instr": "Circle how many.",
                 "skill": "counting to 5", "kind": "math", "params": {"items": [{"art": "leaf", "count": 2, "choices": [1, 2, 3]}]}},
            ],
        }
        (b / "content.json").write_text(json.dumps(content, indent=1), encoding="utf-8")

        meta = {
            "slug": old_slug,
            "NP": 12,
            "activities": 4,
            "DIV": 8,
            "TOC": [
                [4, "Trace and Copy", "writing words", "writing"],
                [5, "Count the Pies", "counting to 5", "math"],
                [6, "Turkey Maze", "fine motor", "readiness"],
                [7, "Count and Circle", "counting to 5", "math"],
            ],
            "KEYMAP": {"4": 9, "5": 10, "6": 11, "7": 12},
        }
        (b / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")

        pages_qa = {
            "slug": old_slug,
            "status": "fail",
            "pages": [
                {"n": 4, "kind": "activity", "title": "Trace and Copy", "ok": True,
                 "auto": [{"check": "inside margins", "ok": True}],
                 "vision": {"verdict": "pass", "note": "clean layout, no overlap", "sha": "sha-p4"}},
                {"n": 5, "kind": "activity", "title": "Count the Pies", "ok": False,
                 "auto": [{"check": "inside margins", "ok": False, "detail": "85 px outside margin"}],
                 "vision": {"verdict": "fail", "note": "box clipped on right", "sha": "sha-p5"}},
                {"n": 6, "kind": "activity", "title": "Turkey Maze", "ok": True,
                 "auto": [{"check": "inside margins", "ok": True}],
                 "vision": {"verdict": "pass", "note": "maze clean", "sha": "sha-p6"}},
                {"n": 7, "kind": "activity", "title": "Count and Circle", "ok": True,
                 "auto": [{"check": "inside margins", "ok": True}],
                 "vision": {"verdict": "pass", "note": "numbers clear", "sha": "sha-p7"}},
                {"n": 9, "kind": "key", "title": "key for p4", "ok": True,
                 "auto": [{"check": "key has answers", "ok": True}],
                 "vision": {"verdict": "pass", "note": "red answers clear", "sha": "sha-p9"}},
                {"n": 10, "kind": "key", "title": "key for p5", "ok": True,
                 "auto": [{"check": "key has answers", "ok": True}],
                 "vision": {"verdict": "pass", "note": "red answers clear", "sha": "sha-p10"}},
            ],
        }
        (b / "qa" / "pages.json").write_text(json.dumps(pages_qa, indent=1), encoding="utf-8")
        (p / "listing.md").write_text("# Listing\n**Title**\nNovember Writing Activities Kindergarten\n", encoding="utf-8")

    def test_prepare_clones_art_verdicts_and_diagnoses_corrupted_pages(self):
        root = Path(_support.tmpdir("targeted-rebuild"))
        self._make_sample_project(root, "nov-writing-k")

        plan = rebuild_prep.prepare("nov-writing-k", "nov-writing-k-v2", order_id="ord999", root=root)
        dst = root / "build" / "nov-writing-k-v2"

        # 1. Art and listing copied
        self.assertTrue((dst / "art" / "clean" / "leaf.png").is_file())
        self.assertTrue((dst / "listing.md").is_file())

        # 2. Slug and order_id updated
        c2 = json.loads((dst / "content.json").read_text(encoding="utf-8"))
        self.assertEqual(c2["slug"], "nov-writing-k-v2")
        self.assertEqual(c2["rebuild_of"], "nov-writing-k")
        self.assertEqual(c2["order_id"], "ord999")

        # 3. Corrupted page p5 (activity 2) detected; passing activities (1, 3, 4) marked intact
        self.assertEqual(len(plan["corrupted_pdf_pages"]), 1)
        self.assertEqual(plan["corrupted_pdf_pages"][0]["page"], 5)
        self.assertEqual(plan["corrupted_pdf_pages"][0]["activity_index"], 2)
        self.assertEqual(plan["intact_activities"], [1, 3, 4])

        # 4. Title rule mismatch detected (only 1 of 4 pages is writing, so 3 non-writing activities listed)
        self.assertTrue(plan["title_rule_issues"])
        self.assertEqual([x["activity_index"] for x in plan["non_writing_activities"]], [2, 3, 4])

        # 5. Existing vision verdicts preserved in cloned qa/pages.json
        pq2 = json.loads((dst / "qa" / "pages.json").read_text(encoding="utf-8"))
        p4_entry = next(e for e in pq2["pages"] if e["n"] == 4)
        self.assertEqual(p4_entry["vision"]["verdict"], "pass")
        self.assertEqual(p4_entry["vision"]["sha"], "sha-p4")


if __name__ == "__main__":
    unittest.main()
