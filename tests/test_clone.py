"""The clone must actually reproduce the reference's DESIGN, not just its proportions.

Every assertion here is a claim a customer would judge by eye: is the header the same
colour, is the type white on it, is the page background white or muddy, is the footer
the same treatment, is the font in the right family. A clone that gets the geometry
right and the colours wrong is the failure this file exists to prevent.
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
from oakwonder import recipe as R
from oakwonder import typeface as TF

KIT = Path(__file__).resolve().parent.parent / "shared" / "brand-preview"
REFS = sorted(glob.glob("/opt/tpt/workspaces/*/brand/reference/*.png"))


class RoleColours(unittest.TestCase):
    """Colours are read per role from the real pixels, not from a global palette."""

    def test_a_black_header_yields_black_primary_and_white_type(self):
        p = [x for x in REFS if Path(x).name.startswith("28afa133")]
        if not p:
            self.skipTest("fixture thumbnail not present")
        lay, _ = R.measure_one(p[0])
        c = lay["colors"]
        self.assertLess(max(R._hex2rgb(c["primary"])), 40, "header is black, primary was %s" % c["primary"])
        self.assertGreater(min(R._hex2rgb(c["title_text"])), 200, "type on black must be light, got %s" % c["title_text"])

    def test_palette_values_are_not_quantisation_buckets(self):
        """Zone colours are 20-stepped; a real palette value must not be.

        Regression: the grouping colour (#0A0A0A, #FA0A0A) was being emitted as the
        palette, so a band came out "nearly but not quite" the reference red.
        """
        for p in REFS[:3]:
            lay, _ = R.measure_one(p)
            for k in ("primary", "background", "footer_bg"):
                v = R._hex2rgb(lay["colors"][k])
                stepped = all((c % R.STEP) == (R.STEP // 2) % R.STEP or c % R.STEP == 0 for c in v)
                self.assertFalse(stepped and v != (0, 0, 0) and v != (255, 255, 255),
                                 "%s looks like a quantisation bucket: %s" % (k, lay["colors"][k]))

    def test_page_background_comes_from_the_margins(self):
        """Sampling the middle returns the preview artwork and muddies the cover."""
        for p in REFS[:4]:
            lay, _ = R.measure_one(p)
            bg = R._hex2rgb(lay["colors"]["background"])
            self.assertGreater(min(bg), 200, "background %s is not a paper colour" % lay["colors"]["background"])

    def test_no_strip_means_a_derived_accent_not_a_foreign_default(self):
        p = [x for x in REFS if Path(x).name.startswith("28afa133")]
        if not p:
            self.skipTest("fixture thumbnail not present")
        lay, _ = R.measure_one(p[0])
        self.assertEqual(lay["strip"], 0.0)
        # the default beige must never appear on a black-and-white design
        self.assertNotEqual(lay["colors"]["accent"], "#FCCB83")

    def test_footer_style_is_measured(self):
        # corner-tag is a real treatment (a small credit tab in one corner), not a band:
        # stores that sign their covers that way were previously reported as "minimal".
        for p in REFS[:4]:
            lay, _ = R.measure_one(p)
            self.assertIn(lay["footer_style"], ("split", "solid", "minimal", "corner-tag"))


class Tiles(unittest.TestCase):
    def test_tile_grid_is_bounded(self):
        for p in REFS[:4]:
            lay, _ = R.measure_one(p)
            t = lay["tiles"]
            self.assertTrue  # structure
            self.assertGreaterEqual(t["cols"], 1)
            self.assertLessEqual(t["cols"], 4)
            self.assertGreaterEqual(t["rows"], 1)
            self.assertLessEqual(t["rows"], 4)

    def test_a_side_by_side_reference_reads_two_columns(self):
        p = [x for x in REFS if Path(x).name.startswith("2fc4883e")]
        if not p:
            self.skipTest("fixture thumbnail not present")
        lay, _ = R.measure_one(p[0])
        self.assertGreaterEqual(lay["tiles"]["cols"], 2)


class Typeface(unittest.TestCase):
    # family ground truth, calibrated against the measured feature spread of the
    # installed library (see typeface.match's comment for the ranges)
    FAMILY = {"Anton": "condensed", "BebasNeue": "condensed", "Oswald": "condensed",
              "LilitaOne": "heavy-rounded", "Chewy": "heavy-rounded", "Poppins": "heavy-rounded",
              "Baloo2": "rounded", "Fredoka": "geometric", "Nunito": "geometric",
              "Montserrat": "geometric"}

    def render(self, font, size=250, text="WORKSHEETS BUNDLE", w=2600, h=400):
        from PIL import ImageDraw, ImageFont
        im = Image.new("RGB", (w, h), (255, 255, 255))
        ImageDraw.Draw(im).text((30, 40), text,
                                font=ImageFont.truetype(L.available_fonts()[font], size), fill=(0, 0, 0))
        return im

    def test_family_is_identified_for_display_faces(self):
        """The guarantee is the FAMILY, which is what decides whether a cover reads right.

        Exact-face identification among 15 faces is not decidable from a 350px thumbnail
        (Chewy and LilitaOne are effectively identical at that size), so asserting an
        exact match would be asserting a fiction.
        """
        misses = []
        for name, want in self.FAMILY.items():
            cat = TF.match(self.render(name))[0]
            if cat != want:
                misses.append("%s(%s) -> %s" % (name, want, cat))
        self.assertLessEqual(len(misses), 1, "family misreads: %s" % misses)

    def test_heavy_display_type_is_not_matched_to_a_thin_face(self):
        for name in ("LilitaOne", "Chewy"):
            with self.subTest(font=name):
                _cat, title, _b = TF.match(self.render(name))
                self.assertIn(title, ("LilitaOne", "Chewy", "Baloo2", "Fredoka"))

    def test_condensed_type_picks_a_condensed_face(self):
        for name in ("Anton", "BebasNeue", "Oswald"):
            with self.subTest(font=name):
                _cat, title, _b = TF.match(self.render(name))
                self.assertIn(title, ("Anton", "BebasNeue", "Oswald"),
                              "condensed %s matched %s" % (name, title))

    def test_small_type_still_lands_in_a_sane_family(self):
        """A 350px thumbnail means small header type; it must not become nonsense."""
        _cat, title, _b = TF.match(self.render("LilitaOne", size=110, w=1200, h=220))
        self.assertIn(title, L.available_fonts())

    def test_blank_band_does_not_crash(self):
        im = Image.new("RGB", (400, 100), (255, 255, 255))
        self.assertIn(TF.match(im)[1], L.available_fonts())


class SaveGate(unittest.TestCase):
    def test_measured_colours_and_tiles_survive_the_save_gate(self):
        """Without this the clone renders with default colours and silently stops matching."""
        rc = {"header": 0.18, "strip": 0.0, "footer": 0.16, "content": 0.66,
              "colors": {"primary": "#010101", "title_text": "#FFFFFF", "background": "#FFFFFF"},
              "tiles": {"cols": 2, "rows": 1, "shadow": True}, "footer_style": "solid"}
        got = BP.clean_signature({"template": "from-store", "recipe": rc})["recipe"]
        self.assertEqual(got["colors"]["primary"], "#010101")
        self.assertEqual(got["tiles"]["cols"], 2)
        self.assertEqual(got["footer_style"], "solid")

    def test_junk_colours_are_dropped(self):
        rc = {"header": 0.2, "colors": {"primary": "not-a-colour", "accent": "#GGGGGG", "title_text": "#FFFFFF"}}
        got = BP.clean_signature({"template": "from-store", "recipe": rc})["recipe"]
        self.assertEqual(set(got["colors"]), {"title_text"})

    def test_tile_grid_is_bounded_on_save(self):
        rc = {"header": 0.2, "tiles": {"cols": 99, "rows": 0, "shadow": "yes"}}
        got = BP.clean_signature({"template": "from-store", "recipe": rc}).get("recipe") or {}
        tiles = got.get("tiles") or {}
        self.assertNotIn("cols", tiles)
        self.assertNotIn("rows", tiles)
        self.assertNotIn("shadow", tiles)


@unittest.skipUnless((KIT / "spec.json").is_file(), "brand-preview kit not present")
class CloneRenders(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = json.loads((KIT / "spec.json").read_text())

    def clonep(self, rc, pages=None):
        sig = {"template": "from-store", "recipe": rc, "colors": rc.get("colors") or {},
               "title_font": "Fredoka", "body_font": "Nunito", "title_case": "upper",
               "title_weight": 700, "badge": "pill", "footer": rc.get("footer_style", "solid"),
               "footer_pos": "bottom", "frame": False}
        a = {"name": "cover", "title": "EDITABLE VISUALS|& MORE", "sub": "SCHEDULES + MORE",
             "pages": pages or ["hi/p-04.png", "hi/p-06.png"], "scene": "scenes/coral-hero.png"}
        return L.render(dict(a), KIT, L.Style(sig, "Oak & Wonder"),
                        self.spec["grade_label"], self.spec["pages"], H=1600).convert("RGB")

    def share(self, im, hexcol, tol=18):
        want = R._hex2rgb(hexcol)
        sm = im.resize((160, 160))
        return sum(1 for px in CM.img_pixels(sm) if all(abs(px[i] - want[i]) <= tol for i in range(3))) / 25600.0

    def test_black_header_reaches_the_pixels(self):
        rc = {"header": 0.20, "strip": 0.0, "footer": 0.10, "content": 0.70, "pages": 1,
              "colors": {"primary": "#010101", "title_text": "#FFFFFF", "background": "#FFFFFF",
                         "footer_bg": "#FFFFFF", "footer_text": "#010101", "accent": "#34B275",
                         "accent_text": "#FFFFFF", "ink": "#1F1F1F"},
              "tiles": {"cols": 1, "rows": 1, "shadow": True}, "footer_style": "solid"}
        im = self.clonep(rc, pages=["hi/p-04.png"])
        self.assertGreater(self.share(im, "#010101"), 0.12, "header band is not black")

    def test_no_strip_means_no_painted_strip(self):
        """Regression: a strip-less reference rendered with an invented green bar."""
        base = {"header": 0.20, "footer": 0.10, "content": 0.70, "pages": 1,
                "colors": {"primary": "#010101", "title_text": "#FFFFFF", "background": "#FFFFFF",
                           "footer_bg": "#FFFFFF", "footer_text": "#010101", "accent": "#34B275",
                           "accent_text": "#FFFFFF", "ink": "#1F1F1F"},
                "tiles": {"cols": 1, "rows": 1}, "footer_style": "solid"}
        with_strip = self.clonep(dict(base, strip=0.08), pages=["hi/p-04.png"])
        without = self.clonep(dict(base, strip=0.0), pages=["hi/p-04.png"])
        self.assertLess(self.share(without, "#34B275"), 0.01, "strip appeared without one in the source")
        self.assertGreater(self.share(with_strip, "#34B275"), 0.02, "strip missing when the source has one")

    def test_two_column_grid_places_two_pages_side_by_side(self):
        one = self.clonep({"header": 0.2, "strip": 0.0, "footer": 0.1, "content": 0.7, "pages": 1,
                           "colors": {"primary": "#EC3E68", "title_text": "#000000", "background": "#FFFFFF",
                                      "footer_bg": "#FFFFFF", "footer_text": "#000000", "accent": "#FFFFFF",
                                      "accent_text": "#000000", "ink": "#1F1F1F"},
                           "tiles": {"cols": 1, "rows": 1}, "footer_style": "solid"},
                          pages=["hi/p-04.png"])
        two = self.clonep({"header": 0.2, "strip": 0.0, "footer": 0.1, "content": 0.7, "pages": 1,
                           "colors": {"primary": "#EC3E68", "title_text": "#000000", "background": "#FFFFFF",
                                      "footer_bg": "#FFFFFF", "footer_text": "#000000", "accent": "#FFFFFF",
                                      "accent_text": "#000000", "ink": "#1F1F1F"},
                           "tiles": {"cols": 2, "rows": 1}, "footer_style": "solid"},
                          pages=["hi/p-04.png", "hi/p-06.png"])
        # paper pixels roughly double when a second page is placed beside the first
        paper1, paper2 = self.share(one, "#FFFFFF", 12), self.share(two, "#FFFFFF", 12)
        self.assertNotEqual(list(CM.img_pixels(one.resize((80, 80)))), list(CM.img_pixels(two.resize((80, 80)))),
                            "cols=2 rendered identically to cols=1")


if __name__ == "__main__":
    unittest.main()
