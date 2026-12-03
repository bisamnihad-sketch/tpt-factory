"""Simple mode: only objective problems stop a build; opinions are notes; a stubborn page is replaced."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import _support  # noqa: F401,E402
import oakwonder.autobuild as AB   # noqa: E402
import oakwonder.content_check as CC   # noqa: E402
import oakwonder.heal as HL        # noqa: E402
import oakwonder.packet as PK      # noqa: E402


def act(t, title, **params):
    return {"type": t, "title": title, "skill": "s", "standard": "x", "why_this_level": "w", "params": params,
            "instr": "do it", "kind": "math"}


def content(acts, grade="PreK"):
    return {"title": f"T {grade}", "term": "t", "grade": grade, "grades": [grade], "slug": "t", "activity_pages": len(acts),
            "activities": acts, "thanks_line": "Thanks!"}


def run_check(c):
    d = Path(tempfile.mkdtemp(prefix="sm-")); (d / "content.json").write_text(json.dumps(c))
    return CC.check_content(d / "content.json")


class LenientChecksTest(unittest.TestCase):
    def dup(self):
        return content([act("trace_numbers", "Trace Numbers", numbers=[1, 2]), act("trace_numbers", "Trace Numbers", numbers=[1, 2])])

    def test_repeats_are_advice_by_default_and_errors_in_strict_mode(self):
        with mock.patch.dict(os.environ, {"TPT_STRICT_CHECKS": "0"}):
            r = run_check(self.dup())
            self.assertFalse([e for e in r["errors"] if "repeats the title" in e])
            self.assertTrue([w for w in r["warnings"] if "repeats the title" in w])
        with mock.patch.dict(os.environ, {"TPT_STRICT_CHECKS": "1"}):
            self.assertTrue([e for e in run_check(self.dup())["errors"] if "repeats the title" in e])

    def test_objective_problems_still_stop_the_build(self):
        bad = content([act("trace_numbers", "No numbers")])          # the renderer has nothing to draw
        bad["activity_pages"] = 3                                     # and the page count is wrong
        with mock.patch.dict(os.environ, {"TPT_STRICT_CHECKS": "0"}):
            errs = run_check(bad)["errors"]
        self.assertTrue(any("needs params.numbers" in e for e in errs))
        self.assertTrue(any("activities but activity_pages" in e for e in errs))

    def test_grade_label_opinions_do_not_stop_a_k_packet_with_prek_work(self):
        c = content([act("trace_numbers", "Trace 1", numbers=[1, 2, 3])], grade="K")
        with mock.patch.dict(os.environ, {"TPT_STRICT_CHECKS": "0"}):
            r = run_check(c)
        self.assertEqual([e for e in r["errors"] if "Kindergarten" in e or "PreK" in e], [])


class SimplePageTest(unittest.TestCase):
    def test_replacement_pages_pass_the_hard_checks_for_every_grade(self):
        for grade in ("PreK", "K", "1st", "2nd"):
            c = content([act("category_sort", f"Sort {i}", items=[]) for i in range(3)], grade=grade)
            msg = HL.simple_page(c, 2)
            self.assertIn("replaced activity #2", msg)
            self.assertEqual(PK.preflight(c), [], grade)
            self.assertIn(c["activities"][1]["type"], PK.TYPES)
            with mock.patch.dict(os.environ, {"TPT_STRICT_CHECKS": "0"}):
                errs = run_check(c)["errors"]
            self.assertFalse([e for e in errs if "#2" in e or "p2" in e], (grade, errs))

    def test_out_of_range_page_is_left_alone(self):
        c = content([act("trace_numbers", "A", numbers=[1])])
        self.assertEqual(HL.simple_page(c, 5), "")


class NotesTest(unittest.TestCase):
    def test_opinions_become_notes_and_pass(self):
        d = Path(tempfile.mkdtemp(prefix="sm-"))
        out = AB._advisory(d, "page look", [(3, "fail", "the sort needs reading labels"), (4, "pass", "fine")])
        self.assertEqual([v[1] for v in out], ["pass", "pass"])
        self.assertIn("advisory", out[0][2])
        notes = json.loads((d / "qa" / "notes.json").read_text())
        self.assertEqual(notes[0]["kind"], "page look")
        AB._note(d, "page look", "3: the sort needs reading labels")       # no duplicates
        self.assertEqual(len(json.loads((d / "qa" / "notes.json").read_text())), 1)


if __name__ == "__main__":
    unittest.main()


class LayoutRefusalTest(unittest.TestCase):
    def test_a_page_the_renderer_refuses_is_replaced_on_the_first_heal(self):
        d = Path(tempfile.mkdtemp(prefix="sm-"))
        c = content([act("trace_numbers", f"T{i}", numbers=[1, 2]) for i in range(8)])
        c["activities"][6]["type"] = "color_by_code"
        (d / "content.json").write_text(json.dumps(c))
        calls = []
        h = HL.Healer(d, lambda e, sw: calls.append(e) or True, sleep=lambda s: None, deadline=lambda: 9999, log=lambda m: None)
        msg = 'activity #7 "Color the Penguin by Number" (color_by_code): image index out of range — fix this page\'s params and build again.'
        self.assertEqual([f.kind for f in HL.classify([msg], 3)], [HL.LAYOUT])
        res = h.heal(3, [msg], "5 Layout & Page Check")
        self.assertTrue(res.progress)
        self.assertEqual(calls, [])                      # no further model argument
        self.assertNotEqual(json.loads((d / "content.json").read_text())["activities"][6]["type"], "color_by_code")


class TitleWinsTest(unittest.TestCase):
    def test_the_quoted_title_picks_the_page_when_the_number_disagrees(self):
        c = content([act("trace_numbers", f"T{i}", numbers=[1]) for i in range(8)])
        c["activities"][3]["title"] = "Color the Penguin by Number"
        msgs = ['activity #7 "Color the Penguin by Number" (color_by_code): image index out of range']
        self.assertEqual(HL.resolve_index(c, 7, msgs), 4)
        self.assertEqual(HL.resolve_index(c, 2, ["activity #2 'T1': x"]), 2)


class ColourRegionsTest(unittest.TestCase):
    def test_percent_regions_become_fractions_and_everything_is_clamped(self):
        import oakwonder.lineart as LA
        self.assertEqual(LA.norm_regions([[20, 80, "1"], [0.5, 0.5, "2"], [1.0, -0.2, "3"]]),
                         [[0.2, 0.8, "1"], [0.5, 0.5, "2"], [1.0, 0.0, "3"]])

    def test_a_percent_colour_page_draws_instead_of_being_refused(self):
        from PIL import Image, ImageDraw
        import oakwonder.packet as PKG
        d = Path(tempfile.mkdtemp(prefix="cbc-")); (d / "art" / "clean").mkdir(parents=True)
        im = Image.new("RGBA", (200, 200), (255, 255, 255, 255)); ImageDraw.Draw(im).rectangle([20, 20, 180, 180], outline="black", width=6)
        im.save(d / "art" / "clean" / "sled_code.png")
        p = PKG.normalise_params({"art": "sled_code", "code": {"1": ["red", "#E03A2F"]}, "regions": [[50, 50, "1"], [80, 80, "1"]]})
        fn = PKG.act_color_by_code(PKG.Art(d / "art" / "clean"), p, d)
        body, _ = fn(True)
        self.assertIn("<", body)

    def test_content_writes_fix_the_regions_and_the_refusal_names_the_activity_not_the_pdf_page(self):
        c = content([act("color_by_code", "Sled", art="s", code={"1": ["red", "#E03A2F"]}, regions=[[20, 20, "1"]])])
        self.assertTrue(HL.normalize_content(c))
        self.assertEqual(c["activities"][0]["params"]["regions"], [[0.2, 0.2, "1"]])


class KeyFillTest(unittest.TestCase):
    def test_a_thin_enclosed_pocket_is_coloured_without_a_seed(self):
        from PIL import Image, ImageDraw
        import oakwonder.lineart as LA
        import oakwonder.pagecheck as PCK
        d = Path(tempfile.mkdtemp(prefix="key-"))
        im = Image.new("RGBA", (300, 300), (255, 255, 255, 0))
        dr = ImageDraw.Draw(im)
        dr.rectangle([10, 10, 290, 290], fill=(255, 255, 255, 255), outline=(0, 0, 0, 255), width=6)
        dr.rectangle([100, 100, 200, 200], outline=(0, 0, 0, 255), width=6)        # an enclosed box
        im.save(d / "a.png")
        key = d / "key.png"
        Image.open(d / "a.png").save(key)
        LA.finish_key(d / "a.png", key)
        out = Image.open(key).convert("RGBA")
        bg = Image.new("RGBA", out.size, "white"); bg.alpha_composite(out)
        self.assertEqual(PCK.uncolored_holes(bg.convert("RGB"), (0, 0, 300, 300), min_px=300), [])
