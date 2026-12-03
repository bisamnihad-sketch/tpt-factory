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


class ColourByNumberPlacementTest(unittest.TestCase):
    def art_dir(self):
        from PIL import Image, ImageDraw
        d = Path(tempfile.mkdtemp(prefix="cbn-")); (d / "art" / "clean").mkdir(parents=True)
        im = Image.new("RGBA", (400, 300), (255, 255, 255, 0)); dr = ImageDraw.Draw(im)
        dr.rectangle([10, 10, 390, 290], fill=(255, 255, 255, 255), outline=(0, 0, 0, 255), width=8)
        for x0 in (20, 150, 280):
            dr.rectangle([x0, 60, x0 + 100, 240], outline=(0, 0, 0, 255), width=8)
        im.save(d / "art" / "clean" / "pic.png")
        return d

    PARAMS = {"art": "pic", "code": {"1": ["red", "#E03A2F"], "2": ["blue", "#2E6FD8"], "3": ["yellow", "#F2C230"]},
              "regions": [[2, 50, "1"]]}         # one seed, written as a percentage, for a three-colour key

    def test_every_key_number_is_used_inside_a_real_region_and_the_key_colours_match(self):
        import oakwonder.packet as PKG
        import oakwonder.pagecheck as PCK
        from PIL import Image
        d = self.art_dir(); art = PKG.Art(d / "art" / "clean")
        p = PKG.normalise_params(self.PARAMS)
        L = PKG.cbc_layout(art, p)
        self.assertEqual({lb["code"] for lb in L["labels"]}, {"1", "2", "3"})
        ids = {c["id"] for c in L["comps"]}
        iw, ih = L["size"]; ox, oy, dw, dh = L["box"]
        for lb in L["labels"]:
            ax, ay = int((lb["x"] - ox) / dw * iw), int((lb["y"] - oy) / dh * ih)
            self.assertIn(int(L["lab"][ay, ax]), ids)
        # the key painted from the layout passes the objective check; a swapped fill fails it
        colored = PKG.lineart.paint_regions(art.path("pic"), d / "k.png", L["lab"], L["fills"])
        W, H = 850, 1100
        page = Image.new("RGB", (W, H), "white")
        sc = 100 / 96
        k = Image.open(colored).convert("RGBA"); k = k.resize((int(dw * sc), int(dh * sc)))
        bg = Image.new("RGBA", k.size, "white"); bg.alpha_composite(k)
        page.paste(bg.convert("RGB"), (int(ox * sc), int(oy * sc)))
        act = {"type": "color_by_code", "params": self.PARAMS}
        self.assertEqual(PCK.cbc_issues(act, d / "art" / "clean", "", page), [])
        red = L["code"]["1"][1]
        wrong = {k_: ("#00AA00" if v == red else v) for k_, v in L["fills"].items()}
        bad = PKG.lineart.paint_regions(art.path("pic"), d / "k2.png", L["lab"], wrong)
        k2 = Image.open(bad).convert("RGBA").resize((int(dw * sc), int(dh * sc)))
        bg2 = Image.new("RGBA", k2.size, "white"); bg2.alpha_composite(k2)
        page2 = Image.new("RGB", (W, H), "white"); page2.paste(bg2.convert("RGB"), (int(ox * sc), int(oy * sc)))
        self.assertTrue(PCK.cbc_issues(act, d / "art" / "clean", "", page2))

    def test_a_missing_key_number_and_a_numeral_in_the_margin_are_caught(self):
        import oakwonder.packet as PKG
        import oakwonder.pagecheck as PCK
        d = self.art_dir(); art = PKG.Art(d / "art" / "clean")
        L = PKG.cbc_layout(art, PKG.normalise_params(self.PARAMS)); ox, oy, dw, dh = L["box"]
        T = lambda x, y, s: f"<text x='{x}' y='{y}' font-size='26' fill='#000'>{s}</text>"
        legend = "".join(f"<text x='120' y='{200 + i * 32}' font-size='18'>({n}) c</text>" for i, n in enumerate("123"))
        act = {"type": "color_by_code", "params": self.PARAMS}
        svg_missing = f"<svg>{legend}{T(L['labels'][0]['x'], L['labels'][0]['y'], '1')}</svg>"
        msgs = PCK.cbc_issues(act, d / "art" / "clean", svg_missing)
        self.assertTrue(any("never appear" in m for m in msgs), msgs)
        svg_margin = f"<svg>{legend}{T(ox + 2, oy + 6, '2')}</svg>"
        self.assertTrue(any("not inside" in m for m in PCK.cbc_issues(act, d / "art" / "clean", svg_margin)))


class ColourByNumberReadabilityTest(unittest.TestCase):
    """The key's numerals must be readable on their fill, and every colourable part needs a numeral."""

    def setUp(self):
        from PIL import Image, ImageDraw
        import oakwonder.packet as PKG
        d = Path(tempfile.mkdtemp(prefix="cbr-")); (d / "art" / "clean").mkdir(parents=True)
        im = Image.new("RGBA", (500, 300), (255, 255, 255, 0)); dr = ImageDraw.Draw(im)
        dr.rectangle([10, 10, 490, 290], fill=(255, 255, 255, 255), outline=(0, 0, 0, 255), width=8)
        dr.rectangle([150, 60, 350, 240], outline=(0, 0, 0, 255), width=8)       # a hole: the ring round it is one long region
        im.save(d / "art" / "clean" / "pic.png")
        self.d = d; self.art = d / "art" / "clean"
        self.params = {"art": "pic", "code": {"1": ["black", "#1A1A1A"], "2": ["orange", "#F58A1F"]},
                       "regions": [[2, 20, "2"]]}
        self.L = PKG.cbc_layout(PKG.Art(self.art), PKG.normalise_params(self.params))
        self.act = {"type": "color_by_code", "params": self.params}

    def svg(self, labels, ink=None):
        out = []
        for lb in labels:
            c = ink(lb) if ink else lb["ink"]
            out.append(f'<text x="{lb["x"]}" y="{lb["y"] + lb["fs"] * .35}" font-size="{lb["fs"]}" text-anchor="middle" '
                       f'font-weight="700" fill="{c}">{lb["code"]}</text>')
        return '<svg xmlns="http://www.w3.org/2000/svg" width="816" height="1056">' + "".join(out) + "</svg>"

    def test_ink_is_white_on_black_and_black_on_orange(self):
        import oakwonder.packet as PKG
        self.assertEqual(PKG.ink_for("#1A1A1A"), "#ffffff")
        self.assertEqual(PKG.ink_for("#F58A1F"), "#000000")
        self.assertEqual(PKG.ink_for("#000000"), "#ffffff")

    def test_a_ring_gets_few_numerals_and_a_lobed_region_one_per_lobe(self):
        by_id = {}
        for lb in self.L["labels"]:
            by_id.setdefault(lb["id"], []).append(lb)
        self.assertTrue(all(len(v) <= 2 for v in by_id.values()), by_id)
        import numpy as np
        import oakwonder.lineart as LA
        lab = np.zeros((200, 400), int); lab[60:140, 20:120] = 1; lab[60:140, 280:380] = 1; lab[95:105, 120:280] = 1
        comps = [{"id": 1, "x": .1, "y": .5, "r": 40.0, "area": 1}]
        pts, _ = LA.place_labels(lab, comps, (400, 200), 6.0)
        self.assertEqual(len(pts[1]), 2)                 # two blobs joined by a thin neck: one numeral each

    def test_good_page_passes_black_on_black_and_a_missing_part_fail(self):
        import oakwonder.pagecheck as PCK
        self.assertEqual(PCK.cbc_issues(self.act, self.art, self.svg(self.L["labels"]), None, is_key=True), [])
        # a black numeral on the black fill is caught on the key, but is fine on the student page
        dark = lambda lb: "#000000"
        bad = PCK.cbc_issues(self.act, self.art, self.svg(self.L["labels"], dark), None, is_key=True)
        self.assertTrue(any("unreadable" in m for m in bad), bad)
        self.assertEqual(PCK.cbc_issues(self.act, self.art, self.svg(self.L["labels"], dark), None, is_key=False), [])
        # drop one numeral: that region has none
        kept = self.L["labels"][:-1]
        miss = PCK.cbc_issues(self.act, self.art, self.svg(kept), None, is_key=False)
        self.assertTrue(any("no numeral" in m for m in miss), miss)
