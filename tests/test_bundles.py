"""Bundles: suggestion grouping (with -vN dedupe) and the build_bundle assembler.

The assembler runs on a temporary workspace with 2 mock member packets; the two
external renderers (playwright cover page, scene-bank marketing set) are mocked,
everything else — member validation, merged PDF, zip, listing, qa reports,
products/<slug>/ deliverables — is real.
"""
from __future__ import annotations

import json
import os
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import _support  # noqa: F401

from pypdf import PdfReader, PdfWriter

from oakwonder import bundles as B


def blank_pdf(path: Path, pages: int = 4):
    path.parent.mkdir(parents=True, exist_ok=True)
    w = PdfWriter()
    for _ in range(pages):
        w.add_blank_page(width=612, height=792)
    with open(path, "wb") as fh:
        w.write(fh)
    return path


def make_product(root: Path, slug: str, *, grade_word="kindergarten", pages=28, acts=12,
                 qa="pass", version=None):
    """A minimal finished packet: listing.md, qa/pages.json, a small real packet PDF."""
    slug = slug + (f"-v{version}" if version else "")
    d = root / "products" / slug
    (d / "qa" / "pages").mkdir(parents=True, exist_ok=True)
    kinds = (["cover", "front", "front"] + ["activity"] * acts + ["key"] * acts)
    rep = {"slug": slug, "status": qa, "pages_total": pages, "pages": [
        {"n": i + 1, "kind": k, "title": f"P{i + 1}", "png": None, "auto": [], "auto_ok": True,
         "vision": None, "ok": k in ("activity", "key")} for i, k in enumerate(kinds[:pages])]}
    (d / "qa" / "pages.json").write_text(json.dumps(rep), encoding="utf-8")
    (d / "listing.md").write_text(
        f"# {slug.replace('-', ' ').title()} No Prep Packet\n\n**Grades**: {'PreK' if grade_word == 'prek' else 'Kindergarten'}\n",
        encoding="utf-8")
    blank_pdf(d / f"{slug}-packet.pdf", pages=6)
    return d


def fake_marketing(b: Path):
    """A stand-in for marketing_coral.render + mqa.run: fake 1600x1600 assets + reports."""
    from PIL import Image
    m = b / "marketing"
    m.mkdir(parents=True, exist_ok=True)
    for name in ("cover", "cover-page", "thumb-1", "thumb-2", "thumb-3", "thumb-4"):
        Image.new("RGB", (1632, 2112) if name == "cover-page" else (1600, 1600), (222, 82, 52)).save(m / f"{name}.png")
    for name in ("cover", "thumb-1", "thumb-2", "thumb-3", "thumb-4"):
        Image.new("RGB", (820, 820), (222, 82, 52)).save(m / f"{name}-820.png")
    qa = {name: {"title": "T", "strip": "S", "style": "coral", "header_h": 410,
                 "hand": "on", "hand_expected": True, "frame": [0.0], "panels": [{"scene": "x", "pages": [], "ghost": [0.0]}]}
          for name in ("cover", "thumb-1", "thumb-2", "thumb-3", "thumb-4")}
    (m / "_qa.json").write_text(json.dumps(qa), encoding="utf-8")
    rep = {"slug": b.name, "status": "awaiting_vision",
           "assets": [{"asset": a, "file": f"marketing/{a}.png", "auto_ok": True, "ok": False,
                       "vision": None} for a in ("cover", "thumb-1", "thumb-2", "thumb-3", "thumb-4")]}
    (b / "qa").mkdir(parents=True, exist_ok=True)
    (b / "qa" / "marketing.json").write_text(json.dumps(rep), encoding="utf-8")
    return rep


def fake_cover(png, store, out_pdf):
    w = PdfWriter()
    w.add_blank_page(width=612, height=792)
    with open(out_pdf, "wb") as fh:
        w.write(fh)
    return out_pdf


class BundlePrice(unittest.TestCase):
    def test_price_table(self):
        self.assertEqual(B.bundle_price(2), 8.99)
        self.assertEqual(B.bundle_price(3), 12.99)
        self.assertEqual(B.bundle_price(4), 17.99)
        self.assertEqual(B.bundle_price(7), 30.99)


class SuggestBundles(unittest.TestCase):
    def setUp(self):
        self.root = Path(_support.tmpdir("bundles-suggest"))
        # K + november/thanksgiving, with a superseded v1 that must be ignored
        make_product(self.root, "november-activities-kindergarten")
        make_product(self.root, "thanksgiving-ela-activities-prek", grade_word="prek")
        make_product(self.root, "thanksgiving-ela-activities-prek", grade_word="prek", version=2)
        make_product(self.root, "veterans-day-kindergarten", version=1)
        make_product(self.root, "veterans-day-kindergarten", version=2)
        make_product(self.root, "some-bundle-kindergarten-bundle")   # an existing bundle: never a member

    def test_dedupes_versions_and_skips_bundles(self):
        prods = B.scan_products(self.root)
        slugs = [p["slug"] for p in prods]
        self.assertIn("thanksgiving-ela-activities-prek-v2", slugs)
        self.assertNotIn("thanksgiving-ela-activities-prek", slugs)
        self.assertIn("veterans-day-kindergarten-v2", slugs)
        self.assertNotIn("veterans-day-kindergarten", slugs)
        self.assertNotIn("some-bundle-kindergarten-bundle", slugs)

    def test_groups_by_grade_and_season(self):
        out = B.suggest_bundles(self.root)
        season = next(c for c in out if c["slug"] == "november-fall-kindergarten-bundle")
        self.assertEqual(season["grades"], ["K"])
        slugs = [p["slug"] for p in season["products"]]
        self.assertIn("november-activities-kindergarten", slugs)
        self.assertIn("veterans-day-kindergarten-v2", slugs)          # latest version only
        self.assertTrue(season["ready"])
        self.assertEqual(season["bundle_price"], 8.99)                # 2 packets
        self.assertEqual(season["regular_price"], 11.98)

    def test_prek_thanksgiving_group_is_small_with_suggestions(self):
        out = B.suggest_bundles(self.root)
        prek = next(c for c in out if c["slug"] == "november-fall-prek-bundle")
        self.assertEqual([p["slug"] for p in prek["products"]], ["thanksgiving-ela-activities-prek-v2"])
        self.assertFalse(prek["ready"])
        self.assertTrue(prek["missing_suggestions"])

    def test_single_packet_is_not_ready_but_listed(self):
        root = Path(_support.tmpdir("bundles-one"))
        make_product(root, "november-activities-kindergarten")
        out = B.suggest_bundles(root)
        season = next(c for c in out if c["slug"] == "november-fall-kindergarten-bundle")
        self.assertFalse(season["ready"])
        self.assertEqual(len(season["products"]), 1)


class BuildBundle(unittest.TestCase):
    def setUp(self):
        self.root = Path(_support.tmpdir("bundles-build"))
        make_product(self.root, "thanksgiving-activities-preschool", grade_word="prek")
        make_product(self.root, "thanksgiving-ela-activities-prek", grade_word="prek", version=2)
        self._patches = [
            mock.patch.object(B, "_cover_page_pdf", side_effect=fake_cover),
            mock.patch.object(B, "render_marketing", side_effect=lambda b, *a, **k: fake_marketing(b)),
            mock.patch("oakwonder.mqa.run", side_effect=lambda b: json.loads((b / "qa" / "marketing.json").read_text())),
            mock.patch("oakwonder.mqa.summary", return_value="marketing check: AWAITING_VISION"),
        ]
        for p in self._patches:
            p.start()
            self.addCleanup(p.stop)

    def test_build_creates_every_deliverable(self):
        out = B.build_bundle("thanksgiving-prek", ["thanksgiving-activities-preschool",
                                                   "thanksgiving-ela-activities-prek-v2"],
                             title="Thanksgiving PreK No Prep Bundle", grades=["PreK"],
                             root=self.root)
        slug = out["slug"]
        self.assertEqual(slug, "thanksgiving-prek-bundle")
        p = self.root / "products" / slug
        for name in (f"{slug}-packet.pdf", f"{slug}-bundle.zip", "cover.png", "cover-page.png",
                     "thumb-1.png", "thumb-2.png", "thumb-3.png", "thumb-4.png",
                     "listing.md", "listing.json", "product.json", "qa/pages.json", "qa/marketing.json"):
            self.assertTrue((p / name).is_file(), f"missing {name}")
        # merged PDF: 1 bundle cover + both member packets complete
        self.assertEqual(len(PdfReader(str(p / f"{slug}-packet.pdf")).pages), 1 + 6 + 6)
        # the zip holds the individual packet PDFs
        with zipfile.ZipFile(p / f"{slug}-bundle.zip") as z:
            self.assertEqual(sorted(z.namelist()),
                             ["thanksgiving-activities-preschool-packet.pdf",
                              "thanksgiving-ela-activities-prek-v2-packet.pdf"])
        # the individual PDFs are also copied as files
        self.assertTrue((p / "packets" / "thanksgiving-ela-activities-prek-v2-packet.pdf").is_file())

    def test_listing_and_qa_report_the_facts(self):
        out = B.build_bundle("prek", ["thanksgiving-activities-preschool",
                                      "thanksgiving-ela-activities-prek-v2"],
                             title="Thanksgiving PreK No Prep Bundle", grades=["PreK"], root=self.root)
        lj = json.loads((self.root / "products" / out["slug"] / "listing.json").read_text())
        self.assertEqual(lj["title"], "Thanksgiving PreK No Prep Bundle")
        self.assertEqual(lj["price"], 8.99)                    # 25% off 2 x 5.99
        self.assertEqual(lj["grades"], ["PreK"])
        self.assertEqual(lj["bundle_products"], ["thanksgiving-activities-preschool",
                                                 "thanksgiving-ela-activities-prek-v2"])
        self.assertIn("Thanksgiving Activities Preschool", lj["description"])
        pq = json.loads((self.root / "products" / out["slug"] / "qa" / "pages.json").read_text())
        self.assertEqual(pq["status"], "pass")                 # both members passed their page check
        self.assertEqual(pq["bundle_members"], ["thanksgiving-activities-preschool",
                                                "thanksgiving-ela-activities-prek-v2"])

    def test_needs_two_products(self):
        with self.assertRaises(SystemExit):
            B.build_bundle("solo", ["thanksgiving-activities-preschool"], root=self.root)

    def test_unknown_product_is_refused(self):
        with self.assertRaises(SystemExit):
            B.build_bundle("nope", ["thanksgiving-activities-preschool", "does-not-exist"], root=self.root)

    def test_order_files_written(self):
        B.build_bundle("prek", ["thanksgiving-activities-preschool",
                                "thanksgiving-ela-activities-prek-v2"],
                       title="Thanksgiving PreK No Prep Bundle", grades=["PreK"],
                       order_id="test01", root=self.root)
        done = json.loads((self.root / "orders" / "test01.done.json").read_text())
        self.assertTrue(done["qa_passed"])
        self.assertEqual(done["output_folder"], str(self.root / "products" / "prek-bundle"))
        prog = json.loads((self.root / "orders" / "test01.progress.json").read_text())
        self.assertTrue(all(x["status"] == "done" for x in prog["pages"]))


if __name__ == "__main__":
    unittest.main()
