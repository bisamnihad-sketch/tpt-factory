"""A TpT store URL becomes a tenant's signature look.

Two halves, tested together because the failure that matters is the seam:
the importer hands back validated PNGs, and every one of them must go through
ref_upload (which re-validates, re-hashes and caps the slot count) rather than
being written to the reference folder directly.
"""
from __future__ import annotations

import base64
import io
import unittest

import _support

import server
from oakwonder import brand_profile as BP
from oakwonder import store_import as SI
from oakwonder import style_extract as SX

WS = _support.workspace_base(_support.tmpdir("ws-store"))
ACTOR = {"id": "0" * 32, "email": "owner@example.com"}


def png(color=(30, 90, 60), size=(600, 600)) -> bytes:
    from PIL import Image, ImageDraw
    im = Image.new("RGB", size, (250, 248, 240))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, size[0], size[1] // 3], fill=color)
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def store_html(*pids, extra=""):
    rows = "".join(
        '<img src="https://ecdn.teacherspayteachers.com/cdn-cgi/image/width=525/'
        'thumbitem/Some-Product-{p}-1784000000/original-{p}-1.jpg">'
        '<img src="https://ecdn.teacherspayteachers.com/thumbitem/Some-Product-{p}-1784000000/'
        'original-{p}-1.jpg"><img src="https://ecdn.teacherspayteachers.com/thumbuserbig/'
        'Store-1784117137/{p}.jpg">'.format(p=p) for p in pids)
    return '<html><body>%s%s</body></html>' % (rows, extra)


class StoreUrl(unittest.TestCase):
    def test_parses_store_urls(self):
        for raw in ("https://www.teacherspayteachers.com/store/oak-wonder-studio",
                    "www.teacherspayteachers.com/store/oak-wonder-studio",
                    "https://www.teacherspayteachers.com/store/oak-wonder-studio?ref=x"):
            url, slug = SI.parse_store_url(raw)
            self.assertEqual(slug, "oak-wonder-studio")
            self.assertEqual(url, "https://www.teacherspayteachers.com/store/oak-wonder-studio")

    def test_refuses_non_tpt_and_lookalike_hosts(self):
        for bad in ("", "https://teacherspayteachers.com.evil.tld/store/x",
                    "https://evil.tld/store/x", "https://www.teacherspayteachers.com/product/x",
                    "http://www.teacherspayteachers.com/store/x"):
            with self.assertRaises(SI.StoreImportError):
                SI.parse_store_url(bad)

    def test_one_thumb_per_product(self):
        # the cdn-cgi variant, the plain variant and the store avatar all appear;
        # only the original-size per-product URL is taken, once per product id
        urls = SI.thumb_urls(store_html(111, 222))
        self.assertEqual(len(urls), 2)
        self.assertEqual([u.rsplit("-", 1)[-1] for u in urls], ["1.jpg", "1.jpg"])
        self.assertTrue(urls[0].endswith("original-111-1.jpg"))
        self.assertTrue(urls[1].endswith("original-222-1.jpg"))

    def test_thumb_cap(self):
        self.assertEqual(len(SI.thumb_urls(store_html(*range(10, 20)), 5)), 5)

    def test_empty_page_is_an_error(self):
        self.assertEqual(SI.thumb_urls("<html>nothing here</html>"), [])


class ImportSeam(unittest.TestCase):
    """fetch_store -> style_import: the importer's blobs must land through
    ref_upload, so the slot cap, hash and validation are the same as a manual
    upload. Stubs replace the network, never the server-side pipeline."""

    def setUp(self):
        self.u = _support.make_user("imp-%s@example.com" % self._testMethodName, "Imp Store")
        self._g = SX.gemini
        SX.gemini = lambda paths, prefs, stats: {}
        self._fetch = SI.fetch_store

    def tearDown(self):
        SX.gemini = self._g
        SI.fetch_store = self._fetch

    def test_import_stores_references_and_signature(self):
        SI.fetch_store = lambda url, limit=5: {"store_url": "https://www.teacherspayteachers.com/store/x",
                                               "slug": "x", "thumbs": [png((30, 90, 60)), png((200, 40, 60))],
                                               "skipped": []}
        code, out = server.style_import(self.u, {"url": "https://www.teacherspayteachers.com/store/x"}, ACTOR, "")
        self.assertEqual(code, 200, out)
        self.assertEqual(out["imported"], 2)
        self.assertEqual(len(server.ref_list(self.u)), 2)
        # the import now derives BOTH a palette and a measured layout, and points the
        # signature at the from-store template that consumes that layout
        self.assertEqual(out["signature"]["template"], "from-store")
        self.assertIn("recipe", out["signature"])
        for k in ("header", "strip", "footer", "content"):
            self.assertGreaterEqual(out["signature"]["recipe"][k], 0.0)
            self.assertLessEqual(out["signature"]["recipe"][k], 1.0)
        # import derives a look; it does not commit one. Saving stays an explicit
        # operator step (same contract as Analyze), so a bad read never lands unseen.
        self.assertFalse(BP.load(server.brand_file(self.u)).get("signature"))
        code, saved = server.style_save(self.u, {"signature": out["signature"]}, ACTOR, "")
        self.assertEqual(code, 200)
        saved_sig = BP.load(server.brand_file(self.u))["signature"]
        self.assertEqual(saved_sig["template"], "from-store")
        # the measured layout survives the save gate — without this the template has
        # no proportions to render and silently falls back to defaults.
        # Compare the geometry values only: the gate also normalises types (0.0 -> 0)
        # and fills defaults, which is correct but not what this asserts.
        for k in ("header", "strip", "footer", "content"):
            self.assertAlmostEqual(float(saved_sig["recipe"][k]),
                                   float(out["signature"]["recipe"][k]), places=3)
        # and the palette must come through, or the clone loses its colours
        self.assertEqual(saved_sig["recipe"].get("colors", {}).get("primary"),
                         out["signature"]["recipe"].get("colors", {}).get("primary"))

    def test_import_is_capped_at_the_reference_limit(self):
        # a store with more thumbs than slots must not push the profile past REF_MAX
        SI.fetch_store = lambda url, limit=5: {"store_url": "https://www.teacherspayteachers.com/store/x",
                                               "slug": "x", "thumbs": [png((i * 40, 90, 60)) for i in range(8)],
                                               "skipped": []}
        code, out = server.style_import(self.u, {"url": "https://www.teacherspayteachers.com/store/x"}, ACTOR, "")
        self.assertEqual(code, 200, out)
        self.assertLessEqual(len(server.ref_list(self.u)), server.REF_MAX)

    def test_import_replaces_previous_references(self):
        # a store's palette read from its thumbnails blended with leftovers is not
        # that store's palette: the default is replace, and it must actually clear
        server.ref_upload(self.u, {"name": "old.png", "data": base64.b64encode(png((1, 2, 3))).decode()})
        self.assertEqual(len(server.ref_list(self.u)), 1)
        SI.fetch_store = lambda url, limit=5: {"store_url": "https://www.teacherspayteachers.com/store/x",
                                               "slug": "x", "thumbs": [png((30, 90, 60))], "skipped": []}
        code, out = server.style_import(self.u, {"url": "https://www.teacherspayteachers.com/store/x"}, ACTOR, "")
        self.assertEqual(code, 200, out)
        self.assertEqual(out["replaced"], 1)
        self.assertEqual(len(server.ref_list(self.u)), 1)

    def test_import_keeps_references_when_replace_is_false(self):
        server.ref_upload(self.u, {"name": "old.png", "data": base64.b64encode(png((1, 2, 3))).decode()})
        SI.fetch_store = lambda url, limit=5: {"store_url": "https://www.teacherspayteachers.com/store/x",
                                               "slug": "x", "thumbs": [png((30, 90, 60))], "skipped": []}
        code, out = server.style_import(self.u, {"url": "https://www.teacherspayteachers.com/store/x",
                                                 "replace": False}, ACTOR, "")
        self.assertEqual(code, 200, out)
        self.assertEqual(len(server.ref_list(self.u)), 2)

    def test_import_needs_a_url(self):
        code, out = server.style_import(self.u, {}, ACTOR, "")
        self.assertEqual(code, 400)

    def test_fetch_failure_is_a_400_not_a_500(self):
        def boom(url, limit=5):
            raise SI.StoreImportError("No product thumbnails found on that store page.")
        SI.fetch_store = boom
        code, out = server.style_import(self.u, {"url": "https://www.teacherspayteachers.com/store/x"}, ACTOR, "")
        self.assertEqual(code, 400)
        self.assertIn("thumbnails", out["error"])
