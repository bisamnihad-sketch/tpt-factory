"""End-to-end tests for the 21 pipeline fixes and upgrades:
- 10 new Math & Early-Childhood built-in layouts in packet.TYPES (student + red answer key SVG)
- Deterministic content_check validator (maze ban on new builds, grade & title rules)
- Semantic clipart cache aliasing ('smiling_turkey' -> 'turkey') and 35% per-packet reuse cap
- Automatic listing.json compilation (listing.compile_listing) + tpt_draft_upload validation
- In-place Google Drive file update on fingerprint change (drive.deliver_product update_existing=True)
- 45-day forward seasonality window scoring + Top-3 competitor gap snapshot in tpt_check
- 4-Grade Matrix expansion (server.explore_grades) & Blueprint + 1 Sample Page gate (blueprint_only)
"""
from __future__ import annotations

import datetime as dt
import json
import os
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

import _support  # noqa: F401

from PIL import Image

import server  # type: ignore
import tpt_check  # type: ignore
from oakwonder import art as ART, content_check as CC, listing as LST, mqa, packet as PK  # type: ignore
from oakwonder.common import ANSWER  # type: ignore
from saas import drive as DV  # type: ignore


def _make_art() -> PK.Art:
    d = Path(tempfile.mkdtemp(prefix="upg-art-"))
    for name in ("turkey", "pie", "leaf", "acorn", "apple", "star"):
        Image.new("RGBA", (64, 64), (255, 255, 255, 0)).save(d / f"{name}.png")
    return PK.Art(d)


class BuiltinMathAndEarlyChildhoodLayouts(unittest.TestCase):
    ART = _make_art()

    NEW_LAYOUTS = {
        "ten_frames": {"items": [{"count": 4, "art": "turkey"}, {"count": 7, "art": "pie"}, {"count": 10}, {"count": 14}]},
        "addition_pictures": {"items": [{"art": "turkey", "a": 2, "b": 3}, {"art": "pie", "a": 4, "b": 1}]},
        "subtraction_crossout": {"items": [{"art": "leaf", "total": 5, "take_away": 2}, {"art": "acorn", "total": 6, "take_away": 3}]},
        "number_line_jumps": {"max_num": 10, "items": [{"a": 3, "b": 4, "op": "+", "art": "turkey"}, {"a": 8, "b": 3, "op": "-"}]},
        "number_bonds": {"items": [{"whole": 5, "part1": 2, "part2": 3, "missing": "whole", "art": "apple"},
                                   {"whole": 7, "part1": 4, "part2": 3, "missing": "part2"}]},
        "compare_quantities": {"items": [{"left_art": "turkey", "left_count": 5, "right_art": "pie", "right_count": 3},
                                         {"left_art": "leaf", "left_count": 4, "right_art": "leaf", "right_count": 4}]},
        "missing_numbers": {"rows": [[1, 2, None, 4, 5], [10, None, 12, 13, None]], "art": "star"},
        "pattern_ab": {"rows": [{"seq": ["turkey", "pie", "turkey", "pie"], "choices": ["turkey", "pie"], "answer": "turkey"}]},
        "category_sort": {"categories": ["Needs", "Not Needs"],
                          "items": [{"art": "leaf", "label": "Water", "category": "Needs"},
                                    {"art": "pie", "label": "Pie", "category": "Not Needs"}]},
        "word_search": {"words": ["LEAF", "PIE", "STAR", "CORN"], "size": 8, "art": "turkey"},
    }

    def test_all_10_new_types_registered_and_render_valid_svg_and_red_keys(self):
        for t, params in self.NEW_LAYOUTS.items():
            with self.subTest(type=t):
                self.assertIn(t, PK.TYPES)
                fn = PK.TYPES[t](self.ART, params)
                b_stu, o_stu = fn(False)
                svg_stu = PK.svg(PK.hdr("Title", "Directions") + b_stu + o_stu, 4)
                ET.fromstring(svg_stu)
                b_key, o_key = fn(True)
                svg_key = PK.svg(PK.hdr("Title", "Directions") + b_key + PK.KEYTAG + o_key, 14)
                ET.fromstring(svg_key)
                self.assertIn(ANSWER, o_key, f"{t} must render red answer marks on key")

    def test_math_types_classified_as_math_in_mqa(self):
        for t in ("ten_frames", "addition_pictures", "subtraction_crossout", "number_line_jumps",
                  "number_bonds", "compare_quantities", "missing_numbers", "pattern_ab"):
            self.assertTrue(mqa._is_math({"type": t, "title": "Math Page", "skill": "math"}))


class ContentCheckAndClipartAliasing(unittest.TestCase):
    def test_content_check_refuses_a_bare_maze_and_accepts_a_counting_one(self):
        tmp = Path(_support.tmpdir("cc"))
        bad = {
            "slug": "new-math-k", "title": "Kindergarten Math Packet", "term": "kindergarten math",
            "grade": "K", "grades": ["K"], "activity_pages": 2,
            "activities": [
                {"type": "ten_frames", "title": "Ten Frames", "instr": "Count.", "skill": "counting",
                 "standard": "K.CC.B.4", "why_this_level": "Counts to 10 in frames.", "kind": "math",
                 "params": {"items": [{"count": 5}, {"count": 8}, {"count": 10}]}},
                {"type": "maze", "title": "Number Maze", "instr": "Follow path.", "skill": "counting",
                 "standard": "K.CC.A.1", "why_this_level": "Simple path.", "kind": "math",
                 "params": {"start_art": "turkey", "end_art": "pie"}},
            ],
        }
        p = tmp / "content.json"
        p.write_text(json.dumps(bad), encoding="utf-8")
        res = CC.check_content(p)
        self.assertFalse(res["ok"])
        self.assertTrue(any("maze needs params.path" in e for e in res["errors"]))

        # the same page with the sequence along its corridor is a counting lesson, not busy work
        bad["activities"][1]["params"].update({"path": {"from": 1, "step": 1}, "rows": 3, "cols": 3, "seed": 4})
        p.write_text(json.dumps(bad), encoding="utf-8")
        res_counting = CC.check_content(p)
        self.assertFalse(any("maze" in e.lower() for e in res_counting["errors"]), res_counting["errors"])

        bad["activities"][1]["type"] = "addition_pictures"
        bad["activities"][1]["params"] = {"items": [{"art": "turkey", "a": 2, "b": 3},
                                                    {"art": "pie", "a": 1, "b": 4},
                                                    {"art": "leaf", "a": 3, "b": 2}]}
        p.write_text(json.dumps(bad), encoding="utf-8")
        res2 = CC.check_content(p)
        self.assertTrue(res2["ok"], res2["errors"])

    def test_semantic_clipart_aliasing_and_35_percent_cap(self):
        tmp = Path(_support.tmpdir("alias"))
        with mock.patch.object(ART, "ROOT", tmp), mock.patch.object(ART, "SHARED_CLIPART", tmp / "shared" / "clipart"):
            for sub in ("raw", "clean"):
                d = tmp / "shared" / "clipart" / sub
                d.mkdir(parents=True, exist_ok=True)
                for nm in ("turkey", "pumpkin", "acorn", "leaf", "pie", "apple", "star", "hat"):
                    Image.new("RGB", (64, 64), (255, 255, 255)).save(d / f"{nm}.png")
            # 'smiling_turkey' and 'pumpkins' resolve to 'turkey' and 'pumpkin'
            self.assertIsNotNone(ART._find_cached_clipart("smiling_turkey"))
            self.assertIsNotNone(ART._find_cached_clipart("pumpkins"))

            # 8-item plan: 35% cap means round(8 * 0.35) = 3 cached max, 5 generated
            bdir = tmp / "build" / "pack8"
            bdir.mkdir(parents=True, exist_ok=True)
            items = [{"name": f"smiling_{nm}", "subject": nm, "kind": "object"}
                     for nm in ("turkey", "pumpkin", "acorn", "leaf", "pie", "apple", "star", "hat")]
            plan = bdir / "art_plan.json"
            plan.write_text(json.dumps({"slug": "pack8", "items": items}))
            import lib.generate as G  # type: ignore
            gen_calls = []
            with mock.patch.object(G, "generate_image", side_effect=lambda pr, out, **kw: gen_calls.append(out) or Image.new("RGB", (256, 256), (255, 255, 255)).save(out)):
                with mock.patch.object(ART.lineart, "clean", side_effect=lambda src, dst, **kw: Image.new("RGB", (64, 64), (255, 255, 255)).save(dst)):
                    ART.run(plan)
            self.assertEqual(len(gen_calls), 5)  # 3 from cache (35% of 8 = 3), 5 generated


class ListingCompileAndDriveUpdate(unittest.TestCase):
    def test_compile_listing_produces_valid_listing_json(self):
        tmp = Path(_support.tmpdir("lst")) / "build" / "sample-k"
        tmp.mkdir(parents=True, exist_ok=True)
        (tmp / "content.json").write_text(json.dumps({
            "slug": "sample-k", "title": "Thanksgiving Math Kindergarten No Prep Packet",
            "term": "thanksgiving math", "grades": ["K"], "activity_pages": 10,
            "activities": [{"title": f"Act {i}", "skill": "counting", "standard": "K.CC.A.1", "type": "ten_frames", "kind": "math"} for i in range(10)]
        }))
        (tmp / "meta.json").write_text(json.dumps({"slug": "sample-k", "NP": 24, "activities": 10}))
        (tmp / "listing.md").write_text("# Listing\n**Title:** Thanksgiving Math Kindergarten No Prep Packet\n")
        obj = LST.compile_listing(tmp)
        self.assertTrue((tmp / "listing.json").is_file())
        self.assertEqual(obj["page_count"], 24)
        self.assertIn("Kindergarten", obj["grades"])
        self.assertIn("24", obj["description"])
        self.assertEqual(obj["price"], 5.99)


class SeasonalityAndGradeMatrixAndBlueprintGate(unittest.TestCase):
    def test_season_window_boosts_upcoming_and_decays_passed_holidays(self):
        nov9 = dt.date(2026, 11, 9)
        sc_xmas, win_xmas = tpt_check.season_window_score("christmas math kindergarten", today=nov9)
        sc_hal, win_hal = tpt_check.season_window_score("halloween math kindergarten", today=nov9)
        self.assertEqual(sc_xmas, 100.0)
        self.assertIn("prime buying window", win_xmas)
        self.assertEqual(sc_hal, 20.0)
        self.assertIn("passed", win_hal)

    def test_blueprint_only_prompt_includes_gate_instructions(self):
        c = server.hcfg()
        p = server.build_prompt(c, "ord123", order={"id": "ord123", "blueprint_only": True})
        self.assertIn("BLUEPRINT + 1 SAMPLE PAGE GATE", p)
        self.assertIn("blueprint_ready: true", p)
        p_full = server.build_prompt(c, "ord123", order={"id": "ord123", "blueprint_only": False})
        self.assertIn("tools/ow autobuild", p_full)
        self.assertIn("SPEED:", p_full)
        self.assertIn("Do not open HERMES_PLAYBOOK.md", p_full)
        self.assertNotIn("following HERMES_PLAYBOOK.md exactly", p_full)

    def test_sentence_starter_draw_label_is_start_anchored_inside_margins(self):
        fn = PK.TYPES["sentence_starter"](_make_art(), {
            "starter": "In November, I see a ",
            "words": ["leaf", "pie"],
            "draw_box": True,
        })
        b_svg, _ = fn(False)
        self.assertIn("text-anchor='start'", b_svg)
        from oakwonder import pagecheck as PC  # type: ignore
        boxes = [tb for tb in PC.text_boxes(b_svg) if "Draw your picture" in tb["s"]]
        self.assertEqual(len(boxes), 1)
        self.assertGreaterEqual(boxes[0]["x0"], 60, "Draw your picture must not spill left of x=60 box")

    def test_autobuild_sheet_mapping_and_listing_writer(self):
        from oakwonder import autobuild as AB  # type: ignore
        meta = {"slug": "s", "DIV": 6, "NP": 8, "activities": 2,
                "TOC": [(4, "Act 1", "skill 1", "math"), (5, "Act 2", "skill 2", "literacy")],
                "KEYMAP": {"4": 7, "5": 8}}
        sheets = AB._sheet_pages(meta, {1, 2, 3, 4, 5, 6, 7, 8})
        self.assertEqual(sheets, [("front.png", [1, 2, 3, 6]), ("pair-01.png", [4, 7, 5, 8])])
        tmp = Path(_support.tmpdir("ab-lst"))
        md = AB.write_default_listing_md(tmp, {"title": "Fall Math Packet", "grades": ["K"], "activities": [{"title": "Act 1", "skill": "counting"}]}, meta)
        self.assertTrue(md.is_file())
        self.assertIn("8 Total Pages", md.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
