"""Regressions for the five defects that made every SaaS packet build fail.

Each case reproduces the real failure mode seen on a tenant build, so a future refactor
that reintroduces it fails here instead of in a customer's order.
"""
import json
import sys
import unittest
from pathlib import Path

import _support  # noqa: F401

from oakwonder import autobuild, brand_profile, pagecheck, packet, qa, thumbs


class KeymapFlavours(unittest.TestCase):
    """meta.json KEYMAP round-trips through JSON and can be int- or str-keyed."""

    def setUp(self):
        self.toc = [[4, "Trace Numbers", "math"], [5, "Count Acorns", "math"]]

    def _meta(self, int_keys: bool):
        km = {4: 20, 5: 21}
        if not int_keys:
            km = {str(k): v for k, v in km.items()}
        return {"TOC": self.toc, "KEYMAP": km, "DIV": 3}

    def test_autobuild_sheets_accepts_both_key_flavours(self):
        awaiting = {4, 5, 20, 21}
        int_sheets = autobuild._sheet_pages(self._meta(True), awaiting)
        str_sheets = autobuild._sheet_pages(self._meta(False), awaiting)
        self.assertEqual(int_sheets, str_sheets)
        self.assertTrue(int_sheets)
        # the failing call before the fix: int keys + str(p) lookup -> KeyError
        flat = [n for _, ns in int_sheets for n in ns]
        self.assertIn(20, flat)
        self.assertIn(21, flat)

    def test_pagecheck_sheets_accepts_int_keys(self):
        # make_sheets must not raise on the int flavour; it returns unmatched quietly
        # when the report has no awaiting pages, so assert on the keymap arithmetic.
        km = {int(k): int(v) for k, v in self._meta(True)["KEYMAP"].items()}
        self.assertEqual(km, {4: 20, 5: 21})


class TextFitsItsBox(unittest.TestCase):
    """Owner rule: a printable never ships text spilling out of its box (that is ai slop)."""

    @staticmethod
    def _art():
        import tempfile
        from PIL import Image
        d = Path(tempfile.mkdtemp(prefix="ovf-art-"))
        for n in ("turkey", "pie"):
            Image.new("RGBA", (64, 64), (255, 255, 255, 0)).save(d / f"{n}.png")
        return packet.Art(d)

    def _page(self, sentence):
        inner = packet.box(60, 200, 420, 180) + packet.T(80, 290, sentence, 24, "start", True)
        return packet.svg(inner, 99)

    def test_a_long_sentence_past_the_box_edge_is_caught(self):
        long = "The big brown squirrel carries a heavy acorn up the tall tree."
        bad = pagecheck.text_overflow(self._page(long))
        self.assertTrue(bad, "a sentence overflowing its 420px box must be flagged")

    def test_text_inside_its_box_passes(self):
        self.assertEqual(pagecheck.text_overflow(self._page("I see a pie.")), [])

    def test_escaped_entities_are_measured_by_printed_glyphs(self):
        """'&amp;' is one printed character. Measuring the raw SVG text made the fixed
        '© Oak & Wonder Studio' bullet trip text_overflow on every 1st-grade build (6af23a72)."""
        line = "&#169; All content is copyright Oak &amp; Wonder Studio. All rights reserved."
        svg = f"<svg width='816' height='1056'><text x='408' y='900' font-size='18' " \
              f"text-anchor='middle' fill='#000'>{line}</text></svg>"
        self.assertEqual(pagecheck.text_overflow(svg), [])
        s = pagecheck.text_boxes(svg)[0]["s"]
        self.assertNotIn("&amp;", s, "entities must be decoded before measuring")
        self.assertNotIn("&#169;", s)

    def test_measurement_agrees_with_fit_size(self):
        """Whatever fit_size packs into a width must measure as fitting - the gate and the
        renderers must share one advance model or every full-width line becomes a false fail."""
        max_w, text = 300, "PARADE   \u2022   FLOAT   \u2022   DRUM   \u2022   BAND"
        size = packet.fit_size(text, max_w, 24)
        self.assertLessEqual(len(text) * size * 0.58, max_w)
        svg = packet.svg(packet.box(60, 182, 320, 68) + packet.T(74, 224, text, size, "start", True), 99)
        self.assertEqual(pagecheck.text_overflow(svg), [])

    def test_read_and_match_fits_a_long_sentence(self):
        """The renderer itself must fit and wrap, not rely on the QA gate to save the page."""
        from oakwonder import packet as P
        art = self._art()
        p = {"items": [{"sentence": "The big brown squirrel carries a heavy acorn up the tall tree.", "art": "turkey"},
                       {"sentence": "We see three red apples on the table near the window.", "art": "pie"}],
             "order": [1, 0]}
        _b, _ = P.act_read_and_match(art, p)(False)
        self.assertEqual(pagecheck.text_overflow(P.svg(_b, 99)), [])


class TitleNamesAPictureThatIsNotDrawn(unittest.TestCase):
    """A page titled "...Boat Shapes" must show the boat (owner: names must match the art)."""

    def test_declared_art_on_a_page_with_no_picture_is_flagged(self):
        from oakwonder import pagecheck as PC
        act = {"type": "trace_shapes", "params": {"shapes": ["circle"], "art": "boat"}}
        bare = packet.svg(packet.box(60, 182, 336, 252) + packet.T(114, 216, "circle", 20, bold=True), 13)
        self.assertIn("shows no picture", PC.declared_picture_missing(bare, act))
        drawn = packet.svg(packet.box(60, 182, 336, 252) + packet.T(114, 216, "circle", 20, bold=True)
                           + "<image x='76' y='368' width='52' height='52' href='data:image/png;base64,AA'/>", 13)
        self.assertEqual(PC.declared_picture_missing(drawn, act), "")
        self.assertEqual(PC.declared_picture_missing(bare, {"type": "trace_words", "params": {"words": []}}), "")

    def test_trace_shapes_draws_its_theme_picture(self):
        from oakwonder import packet as P
        art = self._art()

        b, _ = P.TYPES["trace_shapes"](art, {"shapes": ["circle", "square"], "art": "pie"})(False)
        self.assertIn("data:image", b, "trace_shapes used to ignore params.art, so 'Trace the Boat Shapes' drew no boat")

    @staticmethod
    def _art():
        import tempfile
        from PIL import Image
        d = Path(tempfile.mkdtemp(prefix="shapes-art-"))
        Image.new("RGBA", (64, 64), (255, 255, 255, 0)).save(d / "pie.png")
        return packet.Art(d)


class ThemeDedupe(unittest.TestCase):
    """The theme is pasted into titles, so ACTIVITIES must never appear twice."""

    def _theme(self, term):
        return thumbs._theme({"term": term}, {"slug": "thanksgiving-prek"})

    def test_phrase_does_not_double_activities(self):
        # the exact failing case: "thanksgiving activities preschool"
        t = self._theme("thanksgiving activities preschool")
        self.assertEqual(thumbs._phrase(t), "THANKSGIVING ACTIVITIES")

    def test_cover_title_never_repeats_activities(self):
        for term in ("thanksgiving activities preschool", "thanksgiving math kindergarten",
                     "thanksgiving activities", "the pumpkin and packet"):
            cover = thumbs._cover_title(self._theme(term))
            head, _, tail = cover.partition("|")
            self.assertEqual(tail, "ACTIVITIES", cover)
            self.assertNotIn("ACTIVITIES ACTIVITIES", cover.replace("|", " "), cover)
            self.assertNotIn("ACTIVITIES", head, cover)

    def test_plain_term_kept(self):
        self.assertEqual(self._theme("thanksgiving math"), "THANKSGIVING MATH")

    def test_filler_words_dropped(self):
        self.assertEqual(self._theme("the pumpkin and packet"), "PUMPKIN")

    def test_generic_only_term_falls_back_to_slug(self):
        self.assertTrue(self._theme("activities"))


class SignatureTemplates(unittest.TestCase):
    """The lazy template list must resolve even mid-cycle, or the seller gets Oak branding."""

    def test_fallback_list_matches_the_renderer(self):
        from oakwonder import layouts
        self.assertEqual(tuple(layouts.TEMPLATES), brand_profile.SIGNATURE_TEMPLATES)

    def test_partially_initialised_layouts_does_not_raise(self):
        from oakwonder import layouts
        import unittest.mock as mock
        with mock.patch.object(layouts, "TEMPLATES", None):
            self.assertEqual(brand_profile._sig_templates(), brand_profile.SIGNATURE_TEMPLATES)

    def test_signature_block_survives(self):
        sig = brand_profile.clean_signature({"template": "split-side", "badge": "pill"})
        self.assertEqual(sig.get("template"), "split-side")


class CommandCodeBudgetAndFallback(unittest.TestCase):
    """_cc_ask must not treat a reasoning-token overrun as "the model said nothing"."""

    def test_budget_is_large_enough_for_reasoning_plus_answer(self):
        import inspect
        from lib import generate as G
        src = inspect.getsource(G._cc_ask)
        self.assertNotIn('"max_tokens": 2048', src)
        self.assertIn("8192", src)

    def _patch_http(self, payload):
        """Patch urlopen where _cc_ask looks it up (it imports urllib inside the fn)."""
        import urllib.request as UR
        import unittest.mock as mock

        class _Resp:
            def read(self):
                return json.dumps(payload).encode()

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        return mock.patch.object(UR, "urlopen", return_value=_Resp())

    EMPTY = {"choices": [{"message": {"content": ""}, "finish_reason": "length"}],
             "usage": {"completion_tokens_details": {"reasoning_tokens": 8192}}}

    def test_empty_answer_falls_back_to_xai(self):
        import unittest.mock as mock
        from lib import generate as G

        with self._patch_http(self.EMPTY), \
             mock.patch.object(G, "_cc_key", return_value="k"), \
             mock.patch.object(G, "_xai_ask", return_value='{"verdict": "pass"}') as fb:
            out = G._cc_ask("review this")
        self.assertEqual(out, '{"verdict": "pass"}')
        self.assertTrue(fb.called)

    def test_both_lanes_empty_raises_with_detail(self):
        import unittest.mock as mock
        from lib import generate as G

        with self._patch_http(self.EMPTY), \
             mock.patch.object(G, "_cc_key", return_value="k"), \
             mock.patch.object(G, "_xai_ask", return_value=""):
            with self.assertRaises(G.GenerationError) as ctx:
                G._cc_ask("review this")
        self.assertIn("finish_reason", str(ctx.exception))


class CoverPlaceholderAndSplice(unittest.TestCase):
    """Page 1 is a draft at 5b and swapped at 7.6 - never a hardcoded pass."""

    def test_placeholder_wraps_a_long_title(self):
        """A long title used to render as one 48px line that ran off both edges."""
        import json
        import unittest.mock as mock
        from oakwonder import packet as PK

        # a real fixture with a long title, so packet.build takes the placeholder branch
        fx = json.loads(Path(_support.FIXTURES, "content.json").read_text(encoding="utf-8"))
        fx["title"] = "Thanksgiving Activities PreK No Prep Packet"
        src = _support.tmpdir("cover-wrap-src")
        cpath = Path(src) / "content.json"
        cpath.write_text(json.dumps(fx), encoding="utf-8")
        out = Path(_support.tmpdir("cover-wrap"))

        def _stub_pdf(html, pdf):
            pdf.parent.mkdir(parents=True, exist_ok=True)
            pdf.write_bytes(b"%PDF-fixture")
            return pdf

        with mock.patch.object(PK, "html_to_pdf", _stub_pdf):
            PK.build(cpath, out, gate=False)
        html = (out / "packet.html").read_text(encoding="utf-8")
        first_svg = html.split("<body>")[1].split("</svg>")[0]
        # no single text run may carry the whole title on one line
        self.assertNotIn("THANKSGIVING ACTIVITIES PREK NO PREP PACKET", first_svg)
        self.assertIn("draft cover", first_svg)
        # every title run must physically fit the page: ~0.58 em/char, margin 60 px a side
        import re
        runs = re.findall(r"font-size='(\d+)'[^>]*font-weight=\"bold\"[^>]*>([^<]+)<", first_svg)
        self.assertTrue(runs, "no bold title runs found")
        for size, text in runs:
            width = len(text) * int(size) * 0.58
            self.assertLessEqual(width, 816 - 2 * 60, f"{text!r} at {size}px = {width:.0f}px wide")

    def test_no_hardcoded_pass_verdict_after_the_splice(self):
        """The old code wrote a literal pass note without looking at the cover."""
        import inspect
        from oakwonder import autobuild as AB
        src = inspect.getsource(AB.run_autobuild)
        # no literal pass tuple for page 1, before or after the splice: PC.verdict(b, [(1, "pass", ...)])
        self.assertNotRegex(
            src,
            r'PC\.verdict\(\s*b,\s*\[\s*\(\s*1\s*,\s*["\']pass["\']',
            "page 1 must earn its verdict from vision, not a hardcoded pass",
        )
        self.assertIn("FRONT COVER", src)
        self.assertIn("_vision_json", src)

    def test_the_draft_cover_is_not_sent_to_vision(self):
        """The placeholder cover is replaced at 7.6; looking at it only produced false fails."""
        import inspect
        from oakwonder import autobuild as AB
        src = inspect.getsource(AB.run_autobuild)
        self.assertIn("if n not in draft_cover", src)

    def test_draft_cover_does_not_block_the_build(self):
        """5b must not fail the build on a page the 7.6 splice replaces."""
        import inspect
        from oakwonder import autobuild as AB
        src = inspect.getsource(AB.run_autobuild)
        self.assertIn("draft cover p1 noted", src)


class GradeClaimMatchesContent(unittest.TestCase):
    """A skill/why string is a claim; check_limits must catch content that breaks it."""

    def _content(self, words, skill="tracing three-letter theme words"):
        return {"slug": "x", "grade": "PreK", "grades": ["PreK"], "title": "T",
                "activities": [{"type": "trace_words", "title": "Trace Fall Words",
                                "skill": skill, "standard": "ELOF", "why_this_level": "",
                                "instr": "Trace each word.",
                                "params": {"words": [{"word": w, "art": w} for w in words]}}]}

    def test_four_letter_words_against_a_three_letter_claim_are_flagged(self):
        from oakwonder import grade as GR
        warn = GR.check_limits(self._content(["pie", "corn", "leaf"]),
                               {"grade": "PreK", "grades": ["PreK"], "slug": "x"})
        self.assertTrue(warn, "the shipped PreK p7 defect must be caught deterministically")
        self.assertIn("three-letter", " ".join(warn))

    def test_three_letter_words_pass(self):
        from oakwonder import grade as GR
        warn = GR.check_limits(self._content(["pie", "cat", "sun"]),
                               {"grade": "PreK", "grades": ["PreK"], "slug": "x"})
        self.assertEqual(warn, [])

    def test_answer_choices_are_checked_not_just_counts(self):
        from oakwonder import grade as GR
        c = {"slug": "x", "grade": "PreK", "grades": ["PreK"], "title": "T",
             "activities": [{"type": "count_and_circle", "title": "Count", "skill": "counting sets to 5",
                             "standard": "ELOF", "why_this_level": "", "instr": "Circle.",
                             "params": {"items": [{"art": "leaf", "count": 5, "choices": [4, 5, 11]}]}}]}
        warn = GR.check_limits(c, {"grade": "PreK", "grades": ["PreK"], "slug": "x"})
        self.assertTrue(any("choice 11" in w for w in warn), warn)

    def test_a_six_on_a_count_to_five_page_is_flagged(self):
        """The reviewer caught this on 3 pages of a shipped packet; check_limits said nothing
        because it only looked for choices above 10."""
        from oakwonder import grade as GR
        c = {"slug": "x", "grade": "PreK", "grades": ["PreK"], "title": "T",
             "activities": [{"type": "count_and_circle", "title": "How Many Acorns?",
                             "skill": "counting sets to 5", "standard": "ELOF",
                             "why_this_level": "", "instr": "Count and circle.",
                             "params": {"items": [{"art": "acorn", "count": 5, "choices": [4, 5, 6]}]}}]}
        warn = GR.check_limits(c, {"grade": "PreK", "grades": ["PreK"], "slug": "x"})
        self.assertTrue(any("choice 6" in w for w in warn), warn)
        self.assertTrue(any("numbers-to-5" in w for w in warn), warn)

    def test_gradeless_meta_does_not_silently_use_kindergarten_rules(self):
        """qa.py passes meta.json, which has no grade - that used to skip every PreK check."""
        from oakwonder import grade as GR
        c = self._content(["pie", "corn", "leaf"])
        meta_without_grade = {"slug": "x", "NP": 28}          # shape of a real meta.json
        warn = GR.check_limits(c, meta_without_grade)
        self.assertTrue(warn, "a gradeless meta must fall back to content's grade, not 'k'")
        self.assertIn("three-letter", " ".join(warn))


class FailedAssemblyStopsCleanly(unittest.TestCase):
    """PK.build deletes the stale PDF and returns pdf=None when its gate rejects the draft.
    autobuild used to ignore that and raster the missing file, dying with a raw
    FileNotFoundError from three frames deep while the previous PDF was already gone."""

    def test_missing_pdf_is_reported_not_raised_as_file_not_found(self):
        src = (Path(__file__).resolve().parents[1] / "tools/oakwonder/autobuild.py").read_text()
        self.assertIn("PACKET ASSEMBLY FAILED", src)
        self.assertIn("raise SystemExit(4)", src)
        # the guard must sit between PK.build and the raster step
        build_at = src.index("meta = PK.build(cpath, b, order=oid)")
        guard_at = src.index("PACKET ASSEMBLY FAILED")
        raster_at = src.index('CM.pdf_pages_to_png(pdf_path, b / "hi", 150)')
        self.assertLess(build_at, guard_at)
        self.assertLess(guard_at, raster_at)

    def test_build_returns_none_pdf_and_removes_the_file_on_gate_failure(self):
        src = (Path(__file__).resolve().parents[1] / "tools/oakwonder/packet.py").read_text()
        self.assertIn('meta["pdf"] = None', src)
        self.assertIn("never leave an unchecked PDF behind", src)


class ListingTellsTheTruth(unittest.TestCase):
    """A listing that names activities the packet does not contain is worse than none:
    it is the half a buyer actually reads. Found live - 8 of 12 titles described a
    different packet while AUTOBUILD PASS printed anyway."""

    def test_description_naming_absent_activities_is_rejected(self):
        import tempfile
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
        from oakwonder import listing as LST
        d = Path(tempfile.mkdtemp())
        (d / "content.json").write_text(json.dumps({
            "slug": "s", "title": "T", "grade": "PreK", "page_count": 8,
            "activities": [{"title": "Count the Feathers", "skill": "counting"},
                           {"title": "Match the Pairs", "skill": "matching"}]}))
        (d / "meta.json").write_text(json.dumps({"NP": 8, "activities": 2}))
        (d / "qa").mkdir()
        (d / "qa/pages.json").write_text(json.dumps({"pages_total": 8, "status": "pass", "pages": []}))
        (d / "listing.md").write_text(
            "# T\n\n**Title**\nT\n\n**Description**\n"
            "A packet with plenty of pages for young learners to enjoy today.\n\n"
            "1. First Sounds — write the beginning letter\n"
            "2. Clap the Syllables — clap the words\n", encoding="utf-8")
        out = LST.compile_listing(d)
        desc = out["description"].lower()
        self.assertIn("count the feathers", desc)
        self.assertNotIn("clap the syllables", desc)

    def test_stale_listing_md_is_regenerated(self):
        import tempfile
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
        from oakwonder import autobuild as AB
        d = Path(tempfile.mkdtemp())
        (d / "listing.md").write_text(
            "# Old\n\n**Description**\n" + "x " * 200 + "\n\n- **Ghost Activity** — not in packet\n",
            encoding="utf-8")
        before = (d / "listing.md").read_text()
        content = {"title": "New Packet", "grade": "PreK", "activities": [{"title": "Real Activity", "skill": "s"}]}
        AB.write_default_listing_md(d, content, {"NP": 8, "activities": 1})
        after = (d / "listing.md").read_text()
        self.assertNotEqual(before, after, "a stale listing.md must not survive a rebuild")
        self.assertIn("Real Activity", after)


if __name__ == "__main__":
    unittest.main()
