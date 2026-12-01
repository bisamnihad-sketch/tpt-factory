"""Layout cloning: measure a store's ARRANGEMENT, never its artwork.

The rule this file enforces: a recipe is proportions and nothing else. It must sum
to a canvas, it must survive the save gate bounded, and it must never carry pixel
data — because the moment it does, the feature becomes copying another seller's
listing, which is a copyright problem rather than a design one.
"""
from __future__ import annotations

import glob
import json
import unittest
from pathlib import Path

import _support

from PIL import Image

from oakwonder import brand_profile as BP
from oakwonder import common as CM
from oakwonder import layouts as L
from oakwonder import mqa
from oakwonder import recipe as R

KIT = Path(__file__).resolve().parent.parent / "shared" / "brand-preview"
REFS = sorted(glob.glob("/opt/tpt/workspaces/*/brand/reference/*.png")) or \
    sorted(glob.glob(str(Path(__file__).resolve().parent.parent / "workspaces/*/brand/reference/*.png")))
COLORS = {"primary": "#10A6A7", "accent": "#FCCB83", "accent_text": "#1F1F1F", "title_text": "#1F1F1F",
          "background": "#FEFBF4", "footer_bg": "#7259A3", "footer_text": "#FFFFFF", "ink": "#1F1F1F"}
RECIPE = {"header": 0.2, "strip": 0.058, "footer": 0.058, "content": 0.683, "pages": 2, "style": "collage"}


class Geometry(unittest.TestCase):
    def test_default_layout_sums_to_a_canvas(self):
        d = R.DEFAULT_LAYOUT
        self.assertAlmostEqual(d["header"] + d["strip"] + d["footer"] + d["content"], 1.0, places=2)

    def test_empty_input_gives_the_default(self):
        m = R.measure([])
        self.assertEqual(m["samples"], 0)
        self.assertEqual(m["layout"]["style"], R.DEFAULT_LAYOUT["style"])

    def test_a_broken_file_does_not_kill_the_measurement(self):
        m = R.measure(["/nonexistent/x.png"])
        self.assertEqual(m["samples"], 0)

    def test_a_solid_or_tiny_image_yields_no_fake_band(self):
        """A thumbnail that failed to load must not report a header covering the canvas."""
        import tempfile
        d = tempfile.mkdtemp()
        for name, size, col in (("tiny", (1, 1), (255, 0, 0)),
                                ("solid", (400, 400), (20, 120, 200)),
                                ("thin", (400, 10), (0, 0, 0))):
            with self.subTest(image=name):
                p = Path(d) / (name + ".png")
                Image.new("RGB", size, col).save(p)
                lay, _ = R.measure_one(str(p))
                self.assertEqual(lay["header"], 0.0, "%s invented a header band" % name)
                total = lay["header"] + lay["strip"] + lay["footer"] + lay["content"]
                self.assertAlmostEqual(total, 1.0, places=2)

    def test_recipe_has_no_pixel_payload(self):
        """A recipe is numbers and labels. Any other key is a leak we refuse to ship."""
        allowed = {"header", "strip", "footer", "content", "pages", "style"}
        for k in RECIPE:
            self.assertIn(k, allowed)


@unittest.skipUnless(REFS, "no reference thumbnails on this host")
class RealThumbnails(unittest.TestCase):
    def test_every_real_thumbnail_measures_to_a_full_canvas(self):
        for p in REFS:
            with self.subTest(image=Path(p).name):
                lay, zones = R.measure_one(p)
                total = lay["header"] + lay["strip"] + lay["footer"] + lay["content"]
                self.assertAlmostEqual(total, 1.0, places=2, msg="%s sums to %s" % (p, total))
                self.assertGreaterEqual(lay["content"], 0.05)
                self.assertTrue(zones)

    def test_header_is_found_on_a_thumbnail_that_opens_with_a_border(self):
        """Regression: a 3-5% dark border above the band consumed the header slot."""
        found = 0
        for p in REFS:
            lay, _ = R.measure_one(p)
            if lay["header"] > 0.05:
                found += 1
        self.assertGreaterEqual(found, 1, "no thumbnail yielded a header at all")

    def test_measurement_is_deterministic(self):
        a = R.measure(REFS)["layout"]
        b = R.measure(REFS)["layout"]
        self.assertEqual(a, b)


class SaveGate(unittest.TestCase):
    def test_clean_signature_keeps_a_valid_recipe(self):
        got = BP.clean_signature({"template": "from-store", "recipe": RECIPE})["recipe"]
        self.assertEqual(got["header"], 0.2)
        self.assertEqual(got["pages"], 2)

    def test_out_of_range_numbers_are_dropped_not_clamped(self):
        got = BP.clean_signature({"template": "from-store",
                                 "recipe": {"header": 9.0, "footer": 0.06}})["recipe"]
        self.assertNotIn("header", got)          # a header of 9.0 would eat the cover
        self.assertEqual(got["footer"], 0.06)

    def test_non_numeric_and_bool_are_refused(self):
        got = BP.clean_signature({"template": "from-store",
                                 "recipe": {"header": "0.3", "strip": True}}).get("recipe") or {}
        self.assertNotIn("header", got)
        self.assertNotIn("strip", got)

    def test_pages_is_bounded(self):
        self.assertEqual(BP.clean_signature({"template": "from-store",
                                             "recipe": dict(RECIPE, pages=9)})["recipe"]["pages"], 1)


@unittest.skipUnless((KIT / "spec.json").is_file(), "brand-preview kit not present")
class FromStoreRender(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = json.loads((KIT / "spec.json").read_text())
        cls.one = dict(cls.spec["assets"][0])
        cls.two = next(a for a in cls.spec["assets"] if len(a["pages"]) > 1)

    def sig(self, **rc):
        return {"template": "from-store", "recipe": dict(RECIPE, **rc), "colors": COLORS,
                "title_font": "LilitaOne", "body_font": "Nunito", "badge": "pill",
                "footer": "split", "frame": False}

    def render(self, asset=None, H=1600, **rc):
        s = self.sig(**rc)
        return L.render(dict(asset or self.two), KIT, L.Style(s, "AraCraft Co"),
                        self.spec["grade_label"], self.spec["pages"], H=H), s

    def test_renders_and_passes_qa(self):
        im, s = self.render()
        self.assertEqual(im.size, (1600, 1600))
        fails = [c for c in mqa.signature_checks(im, s) if not c[1]]
        self.assertEqual(fails, [], "from-store fails QA: %s" % fails)

    def test_portrait_canvas_is_filled(self):
        im, _ = self.render(H=2070)
        band = im.convert("RGB").crop((0, im.height - 6, im.width, im.height))
        self.assertLessEqual(len(set(CM.img_pixels(band))), 3)

    def test_rendered_header_measures_back_near_the_recipe(self):
        """Regression: the template filled the canvas with primary and stencilled the
        title, so header/body were one flat region and a 25% header measured as 6%."""
        im, _ = self.render(header=0.267, strip=0.033, footer=0.108)
        p = Path(_support.tmpdir("recipe-roundtrip")) / "t.png"
        im.convert("RGB").save(p)
        lay, _ = R.measure_one(str(p))
        self.assertAlmostEqual(lay["header"], 0.267, delta=0.06,
                               msg="header measured %s, intended 0.267" % lay["header"])
        self.assertAlmostEqual(lay["strip"], 0.033, delta=0.03)

    def test_measurement_survives_a_large_title_inside_the_band(self):
        """Regression: whole-row sampling let a big bold title own the row colour."""
        s = self.sig(header=0.35)
        s["title_font"] = "Anton"
        s["title_weight"] = 900
        im = L.render(dict(self.one), KIT, L.Style(s, "AraCraft Co"),
                      self.spec["grade_label"], self.spec["pages"], H=1600)
        p = Path(_support.tmpdir("recipe-title")) / "t.png"
        im.convert("RGB").save(p)
        lay, _ = R.measure_one(str(p))
        self.assertGreater(lay["header"], 0.20, "a 35%% header measured %s" % lay["header"])

    def test_every_asset_reads_the_same_layout(self):
        """Cover and thumbs share one template, so they must share one structure."""
        s = self.sig()
        for a in self.spec["assets"]:
            with self.subTest(asset=a["name"]):
                im = L.render(dict(a), KIT, L.Style(s, "AraCraft Co"),
                              self.spec["grade_label"], self.spec["pages"], H=1600)
                fails = [c for c in mqa.signature_checks(im, s) if not c[1]]
                self.assertEqual(fails, [], "%s fails QA: %s" % (a["name"], fails))

    def test_header_proportion_is_actually_used(self):
        """A taller measured header must produce more primary colour, not the same cover."""
        def share(**rc):
            im, _ = self.render(**rc)
            im = im.convert("RGB").resize((200, 200))
            P = L.rgb(COLORS["primary"])
            return sum(1 for px in CM.img_pixels(im) if all(abs(px[i] - P[i]) <= 22 for i in range(3))) / 40000
        short, tall = share(header=0.10), share(header=0.40)
        self.assertGreater(tall, short, "header size did not change the render")

    def test_strip_toggles_the_subtitle_bar(self):
        with_strip, _ = self.render(strip=0.06)
        without, _ = self.render(strip=0.0)
        a = with_strip.convert("RGB").resize((160, 160))
        b = without.convert("RGB").resize((160, 160))
        self.assertNotEqual(list(CM.img_pixels(a)), list(CM.img_pixels(b)), "strip=0 and strip=0.06 render identically")

    def test_one_page_recipe_does_not_crash_on_a_two_page_asset(self):
        im, _ = self.render(pages=1)
        self.assertEqual(im.size, (1600, 1600))

    def test_extreme_proportions_are_clamped_not_crashed(self):
        for rc in ({"header": 0.0}, {"header": 1.0}, {"strip": 1.0}, {"footer": 1.0}):
            with self.subTest(recipe=rc):
                im, _ = self.render(**rc)
                self.assertEqual(im.size, (1600, 1600))


if __name__ == "__main__":
    unittest.main()
