"""Every signature layout renders, fills its canvas, and passes signature QA.

The registries are the real hazard here: `layouts.TEMPLATES` drives the renderer,
`brand_profile.clean_signature` accepts what a tenant may save, and `mqa` grades
the result. A layout present in one and missing from another fails silently —
clean_signature quietly drops it and the tenant just never gets that layout — so
the first test is equivalence, not rendering.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

import _support

from PIL import Image

from oakwonder import brand_profile as BP
from oakwonder import common as CM
from oakwonder import layouts as L
from oakwonder import mqa

KIT = Path(__file__).resolve().parent.parent / "shared" / "brand-preview"
COLORS = {"primary": "#10A6A7", "accent": "#FCCB83", "accent_text": "#1F1F1F", "title_text": "#1F1F1F",
          "background": "#FEFBF4", "footer_bg": "#7259A3", "footer_text": "#FFFFFF", "ink": "#1F1F1F"}


def sig(template="band-top", frame=None):
    s = {"template": template, "colors": COLORS, "title_font": "LilitaOne", "body_font": "Nunito",
         "title_case": "upper", "title_weight": 700, "badge": "pill", "footer": "split", "hand": True}
    if frame is not None:
        s["frame"] = frame
    return s


class Registries(unittest.TestCase):
    def test_render_table_covers_every_template(self):
        self.assertEqual(set(L.RENDER), set(L.TEMPLATES))

    def test_signature_accepts_every_template(self):
        # clean_signature is the save-side gate; a template missing there is dropped
        # without an error and the operator just sees their choice not stick
        for t in L.TEMPLATES:
            with self.subTest(template=t):
                self.assertEqual(BP.clean_signature(sig(t)).get("template"), t)

    def test_unknown_template_is_still_refused(self):
        self.assertNotIn("template", BP.clean_signature({"template": "copy-someone"}))

    def test_style_falls_back_to_band_top_for_unknown(self):
        s = sig("nope-not-real")
        self.assertEqual(L.Style(s, "A Store").template, "band-top")


class ColourIsHonoured(unittest.TestCase):
    """The operator's chosen colour must reach the pixels.

    Regression: `Style` passed `title_text` through `on()`, which keeps a colour
    only when it clears 4.5:1 and otherwise silently substitutes white/ink. On a
    mid-tone primary (teal #10A6A7 is 2.99:1 against white) *every* explicit title
    colour collapsed to ink, so changing the title colour appeared to do nothing.
    """

    def style(self, **colors):
        return L.Style({"template": "band-top", "colors": dict(COLORS, **colors)}, "A Store")

    def test_explicit_title_colour_is_used_verbatim(self):
        for hx in ("#FFFFFF", "#FF0000", "#FFFF00", "#8B0000", "#10A6A7"):
            with self.subTest(title_text=hx):
                self.assertEqual(self.style(title_text=hx).title_on_primary, L.rgb(hx))

    def test_explicit_badge_text_colour_is_used_verbatim(self):
        self.assertEqual(self.style(accent_text="#123456").accent_text, L.rgb("#123456"))

    def test_contrast_warning_reports_the_real_ratio(self):
        w = self.style(title_text="#FFFFFF").contrast_warnings()
        self.assertEqual(len(w), 1)
        self.assertEqual(w[0]["pair"], "title on main")
        self.assertEqual(w[0]["fg"], "#FFFFFF")
        self.assertEqual(w[0]["bg"], "#10A6A7")
        self.assertAlmostEqual(w[0]["ratio"], 2.99, places=1)

    def test_readable_pairs_do_not_warn(self):
        self.assertEqual(self.style(title_text="#000000").contrast_warnings(), [])

    def test_default_signature_is_clean(self):
        self.assertEqual(L.Style(dict(L.DEFAULT_SIG), "A Store").contrast_warnings(), [])

    def test_warning_is_a_warning_not_a_refusal(self):
        # a low-contrast pick must still render; the operator may want it
        s = self.style(title_text="#FF0000")
        self.assertEqual(s.title_on_primary, L.rgb("#FF0000"))
        self.assertTrue(s.contrast_warnings())


class FooterPosition(unittest.TestCase):
    """Footer at the top or bottom, for every layout.

    Implemented as a translation in `render`, so no template knows about it — which
    means the risk is silent partial application, not a crash. These tests pin the
    translation, the QA gate, and the save gate.
    """

    def style(self, **kw):
        s = {"template": "band-top", "colors": dict(COLORS), "title_font": "LilitaOne",
             "body_font": "Nunito", "badge": "pill", "footer": "split", "frame": False}
        s.update(kw)
        return L.Style(s, "A Store")

    def test_default_is_bottom(self):
        self.assertEqual(self.style().footer_pos, "bottom")

    def test_top_is_honoured(self):
        self.assertEqual(self.style(footer_pos="top").footer_pos, "top")

    def test_junk_falls_back_to_bottom(self):
        for junk in ("TOP", "middle", "", None, 1, "top\n"):
            with self.subTest(v=junk):
                self.assertEqual(self.style(footer_pos=junk).footer_pos, "bottom")

    def test_clean_signature_keeps_the_position(self):
        self.assertEqual(BP.clean_signature({"template": "band-top", "footer_pos": "top"})["footer_pos"], "top")
        self.assertEqual(BP.clean_signature({"template": "band-top", "footer_pos": "bottom"})["footer_pos"], "bottom")

    def test_clean_signature_drops_junk(self):
        self.assertNotIn("footer_pos", BP.clean_signature({"template": "band-top", "footer_pos": "middle"}))


@unittest.skipUnless((KIT / "spec.json").is_file(), "brand-preview kit not present")
class Interior3UpPropCoverage(unittest.TestCase):
    """The props must not become the subject. Measured on a real render.

    The reference covers roughly 5-10% of the big left page, only clipping its edges. An earlier
    version put them across the middle: 30% coverage reaching 66% down the page, which buried the
    product sample. This asserts the ratio so that failure can never ship silently again.
    """

    MAX_COVER = 0.12

    def test_props_do_not_bury_the_sample_page(self):
        import json, sys, tempfile
        from pathlib import Path
        ROOT = Path(__file__).resolve().parents[1]
        sys.path.insert(0, str(ROOT / "tools")); sys.path.insert(0, str(ROOT))
        import numpy as np
        import oakwonder.layouts as L
        spec = json.loads(Path("/tmp/desk-match-spec.json").read_text())
        S = L.Style({}, "Oak & Wonder Studio"); S.template = "interior-3up"
        im = L.render(dict(spec["assets"][0]), ROOT, S, spec["grade_label"], spec["pages"], H=1600)
        a = np.asarray(im.convert("RGB")).astype(int)
        h, w, _ = a.shape
        x0, y0, x1, y1 = L.SLOTS_3UP[0]
        crop = a[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)]
        mx, mn = crop.max(axis=2), crop.min(axis=2)
        cover = float(((mx - mn) > 70).mean())
        self.assertLessEqual(cover, self.MAX_COVER,
                             "props cover %.1f%% of the sample page (max %.0f%%)"
                             % (cover * 100, self.MAX_COVER * 100))


class EveryLayout(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = json.loads((KIT / "spec.json").read_text())
        cls.spec = spec
        cls.one = dict(spec["assets"][0])
        cls.two = next(a for a in spec["assets"] if len(a["pages"]) > 1)

    def render(self, template, H=1600, asset=None):
        return L.render(dict(asset or self.one), KIT, L.Style(sig(template), "AraCraft Co"),
                        self.spec["grade_label"], self.spec["pages"], H=H)

    def render_pos(self, template, pos, H=1600):
        s = sig(template, frame=False)
        s["footer_pos"] = pos
        return L.render(dict(self.one), KIT, L.Style(s, "AraCraft Co"),
                        self.spec["grade_label"], self.spec["pages"], H=H)

    def footer_side(self, im, fh=120):
        """Where the footer band was drawn: the split footer puts footer_bg on the right."""
        want = L.rgb(COLORS["footer_bg"])
        top = im.getpixel((im.width - 14, fh // 2))
        bot = im.getpixel((im.width - 14, im.height - fh // 2))
        near = lambda p: all(abs(p[i] - want[i]) <= 14 for i in range(3))
        return "top" if near(top) and not near(bot) else ("bottom" if near(bot) else "?")

    def test_every_layout_moves_its_footer_to_the_top(self):
        for t in L.TEMPLATES:
            with self.subTest(template=t):
                self.assertEqual(self.footer_side(self.render_pos(t, "bottom")), "bottom")
                self.assertEqual(self.footer_side(self.render_pos(t, "top")), "top")

    def test_top_footer_is_a_translation_not_a_crop(self):
        """The content must be shifted, not rescaled: same size, same pixels, offset by FH."""
        import numpy as np
        for t in ("minimal-clean", "stacked-cards"):        # no photo panel -> deterministic
            with self.subTest(template=t):
                bot = np.asarray(self.render_pos(t, "bottom").convert("RGB"), dtype=np.int16)
                top = np.asarray(self.render_pos(t, "top").convert("RGB"), dtype=np.int16)
                H = bot.shape[0]
                delta = np.abs(bot[0:H - L.FH] - top[L.FH:H])
                self.assertEqual(int(delta.max()), 0, "%s content changed under the shift" % t)

    def test_top_footer_still_passes_qa(self):
        for t in L.TEMPLATES:
            with self.subTest(template=t):
                s = sig(t, frame=t in mqa.FRAMED)
                s["footer_pos"] = "top"
                im = L.render(dict(self.one), KIT, L.Style(s, "AraCraft Co"),
                              self.spec["grade_label"], self.spec["pages"], H=1600)
                fails = [c for c in mqa.signature_checks(im, s) if not c[1]]
                self.assertEqual(fails, [], "%s fails QA with a top footer: %s" % (t, fails))

    def test_qa_actually_notices_a_wrong_footer_side(self):
        """Otherwise the top-footer QA test above would pass trivially."""
        s = sig("band-top", frame=False)
        s["footer_pos"] = "top"
        im = L.render(dict(self.one), KIT, L.Style(s, "AraCraft Co"),
                      self.spec["grade_label"], self.spec["pages"], H=1600)
        wrong = dict(s, footer_pos="bottom")
        fails = [c for c in mqa.signature_checks(im, wrong) if not c[1]]
        self.assertTrue(fails, "QA graded a top footer as bottom and saw nothing wrong")

    def test_top_footer_renders_at_portrait_size_too(self):
        for t in ("band-top", "badge-hero", "diagonal-split"):
            with self.subTest(template=t):
                self.assertEqual(self.render_pos(t, "top", H=2070).size, (1600, 2070))
                self.assertEqual(self.footer_side(self.render_pos(t, "top", H=2070)), "top")

    def test_all_render_at_cover_and_portrait_size(self):
        for t in L.TEMPLATES:
            with self.subTest(template=t):
                self.assertEqual(self.render(t, 1600).size, (1600, 1600))
                self.assertEqual(self.render(t, 2070).size, (1600, 2070))

    def test_none_leave_a_blank_strip_at_the_bottom(self):
        """A template that sizes itself by width leaves the last rows bare.

        The portrait cover-page is rendered at H=2070 then resized to 1632x2112, so
        a width-only layout produces a visible blank band on the PDF page.
        """
        for t in L.TEMPLATES:
            with self.subTest(template=t):
                im = self.render(t, 2070).convert("RGB")
                band = im.crop((0, im.height - 6, im.width, im.height))
                self.assertLessEqual(len(set(CM.img_pixels(band))), 3, "%s leaves a varied bottom edge" % t)

    def test_all_pass_signature_qa(self):
        for t in L.TEMPLATES:
            with self.subTest(template=t):
                s = sig(t, frame=t in mqa.FRAMED)
                im = L.render(dict(self.one), KIT, L.Style(s, "AraCraft Co"),
                              self.spec["grade_label"], self.spec["pages"], H=1600)
                fails = [c for c in mqa.signature_checks(im, s) if not c[1]]
                self.assertEqual(fails, [], "%s fails QA: %s" % (t, fails))

    def test_full_photo_overlay_shows_the_store_colour(self):
        """Regression: an outline-only title card left 0% primary and failed QA."""
        im = self.render("full-photo-overlay").convert("RGB").resize((200, 200))
        P = (0x10, 0xA6, 0xA7)
        share = sum(1 for px in CM.img_pixels(im) if all(abs(px[i] - P[i]) <= 22 for i in range(3))) / 40000
        self.assertGreaterEqual(share, 0.03)

    def test_chosen_title_colour_reaches_the_pixels(self):
        """The unit test proves the value; this proves the renderer uses it."""
        for hx in ("#FFFFFF", "#FF0000"):
            with self.subTest(title_text=hx):
                s = dict(sig("band-top", frame=False))
                s["colors"] = dict(COLORS, title_text=hx)
                im = L.render(dict(self.one), KIT, L.Style(s, "AraCraft Co"),
                              self.spec["grade_label"], self.spec["pages"], H=1600).convert("RGB")
                want = L.rgb(hx)
                hits = sum(1 for px in CM.img_pixels(im) if all(abs(px[i] - want[i]) <= 26 for i in range(3)))
                self.assertGreater(hits, 2000, "%s appears in only %d pixels" % (hx, hits))

    def test_two_page_templates_show_both_pages(self):
        # stacked-cards is the "two cards" read; with a one-page asset it must still
        # render (one card) rather than crash on pgs[1]
        self.assertEqual(self.render("stacked-cards", asset=self.one).size, (1600, 1600))
        self.assertEqual(self.render("stacked-cards", asset=self.two).size, (1600, 1600))

    def test_rotation_keeps_pages_inside_the_canvas(self):
        im = self.render("stacked-cards", asset=self.two).convert("RGB")
        # nothing but the footer may touch the very bottom rows
        self.assertLessEqual(len(set(CM.img_pixels(im.crop((0, im.height - 6, im.width, im.height))))), 3)

    def test_interior_3up_is_one_desk_big_left_two_right(self):
        """One big page on the left, two stacked on the right. Not three equal cards."""
        import tempfile
        td = Path(tempfile.mkdtemp())
        (td / "hi").mkdir()
        colors = [(220, 30, 30), (30, 160, 40), (30, 60, 200)]
        pages = []
        for i, col in enumerate(colors):
            rel = "hi/p-%d.png" % i
            Image.new("RGB", (700, 900), col).save(td / rel)
            pages.append(rel)
        asset = {"name": "cover", "title": "A|B", "sub": "NO PREP", "pages": pages, "hand": False}
        im = L.render(asset, td, L.Style(sig("interior-3up", frame=False), "Store"),
                      "2ND", 12).convert("RGB")
        left = im.crop((80, 500, 700, 1200)).resize((40, 40))
        right_top = im.crop((980, 430, 1500, 800)).resize((40, 40))
        right_bot = im.crop((980, 900, 1500, 1350)).resize((40, 40))
        def hits(band, col):
            return sum(1 for px in CM.img_pixels(band) if all(abs(px[j] - col[j]) <= 36 for j in range(3)))
        self.assertGreater(hits(left, colors[0]), 80, "big left page missing")
        self.assertGreater(hits(right_top, colors[1]), 40, "top-right page missing")
        self.assertGreater(hits(right_bot, colors[2]), 40, "bottom-right page missing")


if __name__ == "__main__":
    unittest.main()
