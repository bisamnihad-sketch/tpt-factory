"""Isolated regression tests for the owner-only iTPT Upload tab & inventory."""
from __future__ import annotations

import http.client
import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest import mock

import _support

from saas import auth as SA
from saas import db as SDB
from saas import uploads as UP
from saas import users as SU
from saas import workspaces as WS

import itpt_upload as ITPT
import products as PR
import server


def _reset_dir(path: str) -> None:
    if os.path.isdir(path):
        shutil.rmtree(path)
    os.makedirs(path, exist_ok=True)


def _write_json(path: str, data) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)


def _write_bytes(path: str, data: bytes) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)


def _make_ready_product(root: str, slug: str, title: str, *, niche: str | list[str] = "Fall", grades=None) -> str:
    d = os.path.join(root, "products", slug)
    _write_json(os.path.join(d, "product.json"), {
        "slug": slug,
        "title": title,
        "niche": niche,
        "grades": grades if grades is not None else ["K"],
    })
    _write_json(os.path.join(d, "listing.json"), {
        "title": title,
        "description": "Ready description",
        "tags": ["math", "kindergarten"],
        "grades": grades if grades is not None else ["K"],
        "price": 4.99,
    })
    _write_bytes(os.path.join(d, f"{slug}-packet.pdf"), b"%PDF-1.4\n")
    _write_json(os.path.join(d, "qa", "pages.json"), {"status": "pass", "pages_total": 12})
    _write_json(os.path.join(d, "qa", "marketing.json"), {"status": "pass"})
    return d


class ItptUploadAuthAndInventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
        cls.httpd.daemon_threads = True
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.port = cls.httpd.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def setUp(self):
        SDB.init()
        SDB.execute("DELETE FROM upload_queue")
        # Reset isolated owner workspace between tests
        _reset_dir(WS.OWNER_ROOT)
        _reset_dir(WS.GLOBAL_DATA)
        os.makedirs(os.path.join(WS.OWNER_ROOT, "products"), exist_ok=True)
        os.makedirs(os.path.join(WS.OWNER_ROOT, "build"), exist_ok=True)
        os.makedirs(os.path.join(WS.OWNER_ROOT, "orders"), exist_ok=True)
        os.makedirs(os.path.join(WS.OWNER_ROOT, "shared"), exist_ok=True)

        self.owner = SU.owner()
        if not self.owner:
            self.owner = SU.create(
                "itpt-owner@example.com",
                "StrongPass123!",
                role="owner",
                store_name="Oak & Wonder Studio",
                must_change_password=False,
            )
        self.owner_token, _ = SA.create_session(self.owner["id"], "test", "127.0.0.1")

        self.seller = _support.make_user("itpt-seller-%s@example.com" % self._testMethodName, store="Other Store")
        self.seller_token, _ = SA.create_session(self.seller["id"], "test", "127.0.0.1")

    def call(self, method: str, path: str, token: str | None = None, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {}
        if token:
            headers["Cookie"] = "tpt_session=" + token
        data = None
        if body is not None:
            data = json.dumps(body)
            headers["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=headers)
        res = conn.getresponse()
        raw = res.read()
        conn.close()
        try:
            return res.status, json.loads(raw or b"{}")
        except ValueError:
            return res.status, {"raw": raw}

    # ------------------------------------------------------------------ auth & static wiring
    def test_authorization_enforced_server_side_and_tab_hidden(self):
        # Unauthenticated -> 401
        code, _ = self.call("GET", "/api/admin/itpt-upload", token=None)
        self.assertEqual(code, 401)

        # Non-owner seller -> 403
        code, body = self.call("GET", "/api/admin/itpt-upload", token=self.seller_token)
        self.assertEqual(code, 403)
        self.assertEqual(body.get("error"), "Owner only.")

        # Direct module call with non-owner -> PermissionError
        with self.assertRaises(PermissionError):
            ITPT.build(self.seller)

        # Owner -> 200
        code, body = self.call("GET", "/api/admin/itpt-upload", token=self.owner_token)
        self.assertEqual(code, 200, body)
        self.assertIn("groups", body)
        self.assertIn("items", body)
        self.assertIn("filters", body)

        # UI gating, no skills in Upload view, and bumped static asset tags
        cc_dir = os.path.dirname(os.path.abspath(ITPT.__file__))
        with open(os.path.join(cc_dir, "index.html"), encoding="utf-8") as fh:
            html = fh.read()
        with open(os.path.join(cc_dir, "static", "app.js"), encoding="utf-8") as fh:
            app_js = fh.read()
        with open(os.path.join(cc_dir, "static", "itpt_upload.js"), encoding="utf-8") as fh:
            itpt_js = fh.read()
        with open(os.path.join(cc_dir, "static", "products.js"), encoding="utf-8") as fh:
            products_js = fh.read()

        self.assertIn('id="tabitpt"', html)
        self.assertRegex(html, r'<button[^>]*id="tabitpt"[^>]*hidden')
        self.assertRegex(html, r'<section[^>]*id="itpt-upload"[^>]*hidden')
        self.assertIn('id="itptFilterTable"', html)
        self.assertIn('id="itptGrades"', html)
        self.assertIn('id="itptNiches"', html)
        self.assertIn('id="itptThemes"', html)
        self.assertIn('id="itptQ"', html)
        self.assertNotIn('id="itptSkill"', html)
        self.assertNotIn('>Skill<', html)
        self.assertIn('>Upload to Store<', html)

        # Compact 3-column filter table has exact column order Grades, Niches, Themes
        ft_start = html.index('id="itptFilterTable"')
        ft_end = html.index('</table>', ft_start)
        filter_table_html = html[ft_start:ft_end]
        g_th = filter_table_html.index('<span>Grades</span>')
        n_th = filter_table_html.index('<span>Niches</span>')
        t_th = filter_table_html.index('<span>Themes</span>')
        self.assertLess(g_th, n_th)
        self.assertLess(n_th, t_th)
        g_box = filter_table_html.index('id="itptGrades"')
        n_box = filter_table_html.index('id="itptNiches"')
        t_box = filter_table_html.index('id="itptThemes"')
        self.assertLess(g_box, n_box)
        self.assertLess(n_box, t_box)

        # Product table includes Title, Grades, Themes, Status, Upload to Store, Details
        pt_start = html.index('id="itptTable"')
        pt_end = html.index('</table>', pt_start)
        prod_table_html = html[pt_start:pt_end]
        for col in ('>Title<', '>Grades<', '>Themes<', '>Status<', '>Upload to Store<', '>Details<'):
            self.assertIn(col, prod_table_html)

        # Asset cache-busting tags bumped & copy updated for finished-only view
        self.assertIn('/static/theme.css?v=studio-6', html)
        self.assertIn('/static/itpt_upload.js?v=4', html)
        self.assertIn('/static/products.js?v=5', html)
        self.assertNotIn('All Oak &amp; Wonder Studio products organized', html)
        self.assertIn('Finished Oak &amp; Wonder Studio products', html)

        self.assertIn('TABS.push("itpt-upload")', app_js)
        self.assertIn('itab.hidden = me.role !== "owner"', app_js)
        self.assertIn('ipanel.hidden = me.role !== "owner"', app_js)
        self.assertIn('OW.me.role !== "owner"', itpt_js)
        self.assertNotIn('No created studio products found yet.', itpt_js)
        self.assertIn('No finished, upload-ready, or uploaded studio products found yet.', itpt_js)
        self.assertNotIn('>unfinished<', itpt_js)

        # Reuses existing Products TpT private draft dialog; no separate queue/reconcile/publish calls
        self.assertIn('OW.products.tptUpload', itpt_js)
        self.assertNotIn("/tpt-upload", itpt_js)
        self.assertNotIn("/uploads/queue", itpt_js)
        self.assertNotIn("/uploads/reconcile", itpt_js)
        self.assertNotIn("skill", itpt_js.lower())
        self.assertIn("tptUpload", products_js)

    def test_uses_canonical_owner_workspace_not_seller_workspace(self):
        sw = WS.ensure(self.seller)
        _make_ready_product(sw["root"], "seller-only-pack", "Seller Only", niche="Seller Niche")
        _make_ready_product(WS.OWNER_ROOT, "studio-pack", "Studio Pack", niche="Studio Niche")

        owner2 = _support.make_user("itpt-owner2@example.com")
        SU.update(owner2["id"], role="owner")
        tok2, _ = SA.create_session(owner2["id"], "test", "127.0.0.1")

        code, body = self.call("GET", "/api/admin/itpt-upload", token=tok2)
        self.assertEqual(code, 200)
        slugs = [i["id"] for i in body["items"]]
        self.assertEqual(slugs, ["studio-pack"])

    # ---------------------------------------------------------- deduplication & sources
    def test_deduplicates_across_sources_and_excludes_unfinished_from_upload_view(self):
        _write_json(os.path.join(WS.OWNER_ROOT, "products", "fall-counting-k", "listing.json"), {
            "title": "Fall Counting Kindergarten", "grades": ["Kindergarten"], "price": 5.99,
        })
        _write_json(os.path.join(WS.OWNER_ROOT, "products", "fall-counting-k", "upload-status.json"), {
            "status": "draft_verified_inactive", "item_id": "18500001", "at": "2026-12-05T10:00:00Z",
        })
        _write_json(os.path.join(WS.OWNER_ROOT, "build", "fall-counting-k", "content.json"), {
            "slug": "fall-counting-k", "theme": "Fall Harvest", "grades": ["K"],
            "activities": [{"title": "Count Leaves", "skill": "counting 1-10", "type": "count_and_write"}],
        })
        _write_json(os.path.join(WS.OWNER_ROOT, "shared", "activity_log.json"), {
            "products": [{"slug": "fall-counting-k", "theme": "Fall Harvest", "grades": ["K"],
                          "activities": [{"title": "Trace Numbers", "skill": "number writing"}]}],
        })
        _write_json(os.path.join(WS.GLOBAL_DATA, "products.json"), [
            {"id": "fall-counting-k", "status": "Uploaded (draft on TpT)"},
            {"id": "fall-prek-centers", "status": "Ready for review", "niche": "Fall Centers", "grades": ["PreK"]},
            {"id": "planned-only-pack", "name": "Planned Only Pack", "stage": "Plan", "niche": "Spring", "grades": ["1st"], "skills": ["addition"]},
            {"id": "archived-pack", "name": "Archived Pack", "niche": "Fall"},
        ])
        _write_json(os.path.join(WS.OWNER_ROOT, "products", "fall-pre-k-centers", "product.json"), {
            "slug": "fall-pre-k-centers", "title": "Fall PreK Centers",
        })
        arch_dir = os.path.join(WS.OWNER_ROOT, "_archive", "removed-products", "archived-pack-20261201")
        os.makedirs(arch_dir, exist_ok=True)
        _write_json(os.path.join(WS.GLOBAL_DATA, "removed_products.json"), [
            {"slug": "archived-pack", "title": "Archived Pack", "path": arch_dir, "removed_at": "2026-12-01T10:00:00"},
        ])

        _write_json(os.path.join(WS.OWNER_ROOT, "build", "winter-phonics-1st", "brief.json"), {
            "term": "winter phonics", "grades": ["1st"], "order_id": "ordbuild1",
        })
        _write_json(os.path.join(WS.OWNER_ROOT, "build", "winter-phonics-1st", "content.json"), {
            "slug": "winter-phonics-1st", "title": "Winter Phonics 1st",
            "activities": [{"title": "CVCe Sort", "skill": "long vowels", "type": "word_sort"}],
        })

        os.makedirs(os.path.join(WS.OWNER_ROOT, "products", "empty-draft-folder"), exist_ok=True)

        _write_json(os.path.join(WS.GLOBAL_DATA, "orders.json"), [
            {
                "id": "orddone1", "term": "fall counting", "grades": ["K"], "pages": 12,
                "status": "Hermes done",
                "hermes_result": {"output_folder": "/opt/tpt/TPT/products/fall-counting-k", "qa_passed": True},
            },
            {
                "id": "ordbuild1", "term": "winter phonics", "grades": ["1st"], "pages": 12,
                "status": "Hermes failed",
            },
            {
                "id": "ordnew1", "term": "spring math", "grades": ["2nd"], "pages": 12,
                "status": "Queued for build", "chosen_blueprint": "A", "chosen_blueprint_name": "Spring Math Quest",
            },
            {
                "id": "ordcancel", "term": "cancelled term", "grades": ["K"], "pages": 10,
                "status": "Cancelled",
            },
        ])
        _write_json(os.path.join(WS.OWNER_ROOT, "orders", "orddone1.done.json"), {
            "order_id": "orddone1", "output_folder": "/opt/tpt/TPT/products/fall-counting-k", "qa_passed": True,
        })
        _write_json(os.path.join(WS.GLOBAL_DATA, "blueprints", "ordnew1.json"), {
            "blueprints": [
                {"key": "A", "name": "Spring Math Quest", "activities": [
                    {"title": "Skip Count", "skill": "skip counting", "type": "missing_numbers"},
                ]},
            ],
        })

        _make_ready_product(
            WS.OWNER_ROOT,
            "fall-counting-k-v2",
            "Fall Counting Kindergarten v2",
            niche="Fall Harvest",
            grades=["K"],
        )

        code, data = self.call("GET", "/api/admin/itpt-upload", token=self.owner_token)
        self.assertEqual(code, 200, data)
        by_id = {x["id"]: x for x in data["items"]}

        # Upload view keeps only finished/ready, queued/running, saved drafts, and published items
        self.assertEqual(set(by_id.keys()), {"fall-counting-k", "fall-counting-k-v2"})
        self.assertNotIn("fall-pre-k-centers", by_id)
        self.assertNotIn("planned-only-pack", by_id)
        self.assertNotIn("winter-phonics-1st", by_id)
        self.assertNotIn("empty-draft-folder", by_id)
        self.assertNotIn("order:ordnew1", by_id)
        self.assertNotIn("fall-prek-centers", by_id)
        self.assertNotIn("archived-pack", by_id)
        self.assertNotIn("order:ordcancel", by_id)

        fc = by_id["fall-counting-k"]
        self.assertEqual(fc["grades"], ["K"])
        self.assertEqual(fc["niches"], ["fall counting"])
        self.assertEqual(fc["themes"], ["Fall Harvest"])
        self.assertNotIn("skills", fc)
        self.assertEqual(set(fc["sources"]), {"products", "build", "products.json", "orders", "activity_log"})
        self.assertTrue(fc["in_products"])
        self.assertTrue(fc["status_editable"])
        self.assertTrue(fc["detail_available"])

        fc2 = by_id["fall-counting-k-v2"]
        self.assertEqual(fc2["niches"], ["Fall Harvest"])
        self.assertEqual(fc2["themes"], [])

        # Underlying product data (skills on disk & collect_inventory) is preserved untouched
        raw_by_id = {x["id"]: x for x in ITPT.collect_inventory(self.owner)}
        self.assertEqual(
            set(raw_by_id.keys()),
            {
                "fall-counting-k",
                "fall-counting-k-v2",
                "fall-pre-k-centers",
                "planned-only-pack",
                "winter-phonics-1st",
                "empty-draft-folder",
                "order:ordnew1",
            },
        )
        self.assertEqual(raw_by_id["fall-counting-k"]["skills"], ["counting 1-10", "number writing"])
        self.assertEqual(raw_by_id["winter-phonics-1st"]["skills"], ["long vowels"])
        self.assertEqual(raw_by_id["order:ordnew1"]["skills"], ["skip counting"])
        self.assertFalse(raw_by_id["winter-phonics-1st"]["in_products"])
        self.assertTrue(raw_by_id["winter-phonics-1st"]["in_build"])
        self.assertIn("build", raw_by_id["winter-phonics-1st"]["not_ready_reason"].lower())
        self.assertEqual(raw_by_id["order:ordnew1"]["title"], "Spring Math Quest")
        self.assertEqual(raw_by_id["order:ordnew1"]["niches"], ["spring math"])
        self.assertEqual(raw_by_id["order:ordnew1"]["grades"], ["2nd"])
        self.assertIn("not built", raw_by_id["order:ordnew1"]["not_ready_reason"].lower())
        with open(os.path.join(WS.OWNER_ROOT, "build", "winter-phonics-1st", "content.json"), encoding="utf-8") as fh:
            disk_content = json.load(fh)
        self.assertEqual(disk_content["activities"][0]["skill"], "long vowels")

        # Existing status & detail affordances work for in_products items
        sc, upd = self.call("PUT", "/api/products/fall-counting-k-v2", token=self.owner_token, body={"status": "Ready to upload"})
        self.assertEqual(sc, 200, upd)
        sc, det = self.call("GET", "/api/products/fall-counting-k-v2/detail", token=self.owner_token)
        self.assertEqual(sc, 200, det)
        self.assertEqual(det["product"]["status"], "Ready to upload")

    # ---------------------------------------------- skills removed, distinct themes & combined filters
    def test_skills_removed_from_view_and_distinct_themes_filters_exclude_unfinished_before_counts(self):
        # Untagged ready product (no niche, no theme, no grade metadata — never guessed from title)
        d_untagged = os.path.join(WS.OWNER_ROOT, "products", "thanksgiving-math-kindergarten")
        _write_json(os.path.join(d_untagged, "product.json"), {
            "slug": "thanksgiving-math-kindergarten",
            "title": "Thanksgiving Math Kindergarten Counting Worksheets",
        })
        _write_json(os.path.join(d_untagged, "listing.json"), {
            "title": "Thanksgiving Math Kindergarten Counting Worksheets",
            "description": "Ready description",
            "tags": ["math"],
            "price": 4.99,
        })
        _write_bytes(os.path.join(d_untagged, "thanksgiving-math-kindergarten-packet.pdf"), b"%PDF-1.4\n")
        _write_json(os.path.join(d_untagged, "qa", "pages.json"), {"status": "pass", "pages_total": 10})
        _write_json(os.path.join(d_untagged, "qa", "marketing.json"), {"status": "pass"})
        _write_json(os.path.join(d_untagged, "content.json"), {
            "slug": "thanksgiving-math-kindergarten",
            "title": "Thanksgiving Math Kindergarten Counting Worksheets",
            "activities": [{"type": "count_and_circle", "title": "Count Pies", "skill": "unique-pie-skill"}],
        })

        # Multi-niche, multi-grade, multi-theme across product.json + content.json (deduped case-insensitively)
        d_multi = _make_ready_product(
            WS.OWNER_ROOT,
            "multi-pack",
            "Multi Niche Multi Grade Pack",
            niche=["Fall", "Fine Motor"],
            grades=["Preschool", "Kindergarten"],
        )
        _write_json(os.path.join(d_multi, "product.json"), {
            "slug": "multi-pack",
            "title": "Multi Niche Multi Grade Pack",
            "niches": ["Fall", "Fine Motor"],
            "themes": ["Pumpkin", "Harvest"],
            "grades": ["Preschool", "Kindergarten"],
            "skills": ["counting 1-5", "pencil control"],
        })
        _write_json(os.path.join(d_multi, "content.json"), {
            "slug": "multi-pack",
            "theme": "pumpkin",
        })

        # Niche-only product (has niche="Fall", NO persisted theme -> theme stays Untagged, NOT "Fall")
        d_fall1 = _make_ready_product(
            WS.OWNER_ROOT,
            "fall-only-1st",
            "Fall Addition 1st",
            niche="Fall",
            grades=["1st Grade"],
        )
        _write_json(os.path.join(d_fall1, "product.json"), {
            "slug": "fall-only-1st",
            "title": "Fall Addition 1st",
            "niche": "Fall",
            "grades": ["1st Grade"],
            "skills": ["addition to 20"],
        })

        # Theme-only product via listing.md **Theme:** (NO niche, NO term -> niche stays Untagged, NOT "Woodland")
        d_theme_only = os.path.join(WS.OWNER_ROOT, "products", "woodland-literacy-k")
        _write_json(os.path.join(d_theme_only, "product.json"), {
            "slug": "woodland-literacy-k",
            "title": "Woodland Literacy K",
            "grades": ["K"],
        })
        _write_json(os.path.join(d_theme_only, "listing.json"), {
            "title": "Woodland Literacy K",
            "description": "Ready description",
            "grades": ["K"],
            "price": 4.5,
        })
        with open(os.path.join(d_theme_only, "listing.md"), "w", encoding="utf-8") as fh:
            fh.write("**SEO Title:** Woodland Literacy K\n**Theme:** Woodland, Cozy\n")
        _write_bytes(os.path.join(d_theme_only, "woodland-literacy-k-packet.pdf"), b"%PDF-1.4\n")
        _write_json(os.path.join(d_theme_only, "qa", "pages.json"), {"status": "pass", "pages_total": 10})
        _write_json(os.path.join(d_theme_only, "qa", "marketing.json"), {"status": "pass"})

        # Unfinished/planned/rejected items whose niches, themes, grades, and titles must NOT leak into counts or search
        _write_json(os.path.join(WS.GLOBAL_DATA, "products.json"), [
            {"id": "planned-spring-3rd", "name": "Planned Spring Pack", "stage": "Plan", "niche": "Spring", "theme": "Spring Bloom", "grades": ["3rd"]},
            {"id": "rejected-fall-pack", "status": "Not approved"},
        ])
        _write_json(os.path.join(WS.OWNER_ROOT, "build", "building-winter-2nd", "brief.json"), {
            "term": "Winter", "theme": "Winter Wonderland", "grades": ["2nd"], "title": "Building Winter Pack",
        })
        d_rej = _make_ready_product(
            WS.OWNER_ROOT,
            "rejected-fall-pack",
            "Rejected Fall Pack",
            niche="Rejected Niche",
            grades=["3rd"],
        )
        _write_json(os.path.join(d_rej, "content.json"), {"slug": "rejected-fall-pack", "theme": "Rejected Theme"})

        code, all_data = self.call("GET", "/api/admin/itpt-upload", token=self.owner_token)
        self.assertEqual(code, 200, all_data)

        # No skills in Upload view filters, totals, or view items
        self.assertNotIn("skills", all_data["filters"])
        self.assertNotIn("untagged_skills", all_data["filters"])
        self.assertNotIn("untagged_skill", all_data["totals"])
        for item in all_data["items"]:
            self.assertNotIn("skills", item)

        # Grade, niche, and theme counts reflect ONLY the filtered upload-view items
        self.assertEqual(all_data["totals"]["all_products"], 4)
        self.assertEqual(all_data["filters"]["grades"], ["PreK", "K", "1st"])
        self.assertEqual(all_data["filters"]["niches"], ["Fall", "Fine Motor"])
        self.assertEqual(all_data["filters"]["themes"], ["Cozy", "Harvest", "Pumpkin", "Woodland"])
        self.assertEqual(all_data["filters"]["untagged_grades"], 1)
        self.assertEqual(all_data["filters"]["untagged_niches"], 2)
        self.assertEqual(all_data["filters"]["untagged_themes"], 2)
        self.assertEqual(
            all_data["filters"]["grade_counts"],
            [
                {"grade": "PreK", "count": 1, "untagged": False},
                {"grade": "K", "count": 2, "untagged": False},
                {"grade": "1st", "count": 1, "untagged": False},
                {"grade": "Untagged", "count": 1, "untagged": True},
            ],
        )
        self.assertEqual(
            all_data["filters"]["niche_counts"],
            [
                {"niche": "Fall", "count": 2, "untagged": False},
                {"niche": "Fine Motor", "count": 1, "untagged": False},
                {"niche": "Untagged", "count": 2, "untagged": True},
            ],
        )
        self.assertEqual(
            all_data["filters"]["theme_counts"],
            [
                {"theme": "Cozy", "count": 1, "untagged": False},
                {"theme": "Harvest", "count": 1, "untagged": False},
                {"theme": "Pumpkin", "count": 1, "untagged": False},
                {"theme": "Woodland", "count": 1, "untagged": False},
                {"theme": "Untagged", "count": 2, "untagged": True},
            ],
        )

        # Search and filters do not surface excluded planned/building/rejected items
        for query in ("Planned Spring", "Building Winter", "Rejected Fall", "Spring Bloom", "Winter Wonderland", "Rejected Theme"):
            sc, excluded_q = self.call("GET", "/api/admin/itpt-upload?q=" + query.replace(" ", "%20"), token=self.owner_token)
            self.assertEqual(sc, 200)
            self.assertEqual(excluded_q["items"], [])
        sc, excluded_niche = self.call("GET", "/api/admin/itpt-upload?niche=Spring", token=self.owner_token)
        self.assertEqual(sc, 200)
        self.assertEqual(excluded_niche["items"], [])
        sc, excluded_theme = self.call("GET", "/api/admin/itpt-upload?theme=Spring%20Bloom", token=self.owner_token)
        self.assertEqual(sc, 200)
        self.assertEqual(excluded_theme["items"], [])
        sc, excluded_grade = self.call("GET", "/api/admin/itpt-upload?grade=3rd", token=self.owner_token)
        self.assertEqual(sc, 200)
        self.assertEqual(excluded_grade["items"], [])

        # Skill filter & skill search do not apply in Upload view
        sc, skill_q = self.call("GET", "/api/admin/itpt-upload?skill=addition%20to%2020", token=self.owner_token)
        self.assertEqual(sc, 200)
        self.assertEqual(len(skill_q["items"]), 4)

        sc, q_res = self.call("GET", "/api/admin/itpt-upload?q=unique-pie-skill", token=self.owner_token)
        self.assertEqual(sc, 200)
        self.assertEqual(q_res["items"], [])

        # Niche and Theme are never equated
        sc, theme_as_niche = self.call("GET", "/api/admin/itpt-upload?niche=Woodland", token=self.owner_token)
        self.assertEqual(sc, 200)
        self.assertEqual(theme_as_niche["items"], [])
        sc, niche_as_theme = self.call("GET", "/api/admin/itpt-upload?theme=Fall", token=self.owner_token)
        self.assertEqual(sc, 200)
        self.assertEqual(niche_as_theme["items"], [])
        sc, guessed_theme = self.call("GET", "/api/admin/itpt-upload?theme=Thanksgiving", token=self.owner_token)
        self.assertEqual(sc, 200)
        self.assertEqual(guessed_theme["items"], [])

        # Primary niche selector filtering (including multi-niche & __untagged__)
        sc, fall_res = self.call("GET", "/api/admin/itpt-upload?niche=Fall", token=self.owner_token)
        self.assertEqual(sc, 200)
        self.assertEqual({i["id"] for i in fall_res["items"]}, {"multi-pack", "fall-only-1st"})
        self.assertEqual([g["niche"] for g in fall_res["groups"]], ["Fall"])

        sc, untagged_niche = self.call("GET", "/api/admin/itpt-upload?niche=__untagged__", token=self.owner_token)
        self.assertEqual(sc, 200)
        self.assertEqual({i["id"] for i in untagged_niche["items"]}, {"thanksgiving-math-kindergarten", "woodland-literacy-k"})

        # Distinct theme filtering (including multi-theme, __untagged__, and search by theme)
        sc, harvest_res = self.call("GET", "/api/admin/itpt-upload?theme=Harvest", token=self.owner_token)
        self.assertEqual(sc, 200)
        self.assertEqual([i["id"] for i in harvest_res["items"]], ["multi-pack"])
        self.assertEqual(harvest_res["items"][0]["themes"], ["Pumpkin", "Harvest"])

        sc, cozy_res = self.call("GET", "/api/admin/itpt-upload?theme=Cozy", token=self.owner_token)
        self.assertEqual(sc, 200)
        self.assertEqual([i["id"] for i in cozy_res["items"]], ["woodland-literacy-k"])

        sc, untagged_theme = self.call("GET", "/api/admin/itpt-upload?theme=__untagged__", token=self.owner_token)
        self.assertEqual(sc, 200)
        self.assertEqual({i["id"] for i in untagged_theme["items"]}, {"thanksgiving-math-kindergarten", "fall-only-1st"})

        sc, theme_search = self.call("GET", "/api/admin/itpt-upload?q=Woodland", token=self.owner_token)
        self.assertEqual(sc, 200)
        self.assertEqual([i["id"] for i in theme_search["items"]], ["woodland-literacy-k"])

        # Combined grade + niche + theme filtering
        sc, combo = self.call("GET", "/api/admin/itpt-upload?grade=K&niche=Fall&theme=Harvest", token=self.owner_token)
        self.assertEqual(sc, 200)
        self.assertEqual([i["id"] for i in combo["items"]], ["multi-pack"])

        sc, combo_untagged = self.call("GET", "/api/admin/itpt-upload?grade=K&niche=__untagged__&theme=Woodland", token=self.owner_token)
        self.assertEqual(sc, 200)
        self.assertEqual([i["id"] for i in combo_untagged["items"]], ["woodland-literacy-k"])

        # Underlying product files remain intact
        with open(os.path.join(WS.OWNER_ROOT, "products", "multi-pack", "product.json"), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["skills"], ["counting 1-5", "pencil control"])

    # ---------------------------------------------- readiness, duplicate guards & upload action
    def test_readiness_not_ready_reasons_and_duplicate_guards(self):
        # 1. Ready product
        _make_ready_product(WS.OWNER_ROOT, "ready-fall-pack", "Ready Fall Pack", niche="Fall", grades=["K"])

        # 2. Already uploaded as private inactive draft (with item_id -> editNext URL)
        d_draft = _make_ready_product(WS.OWNER_ROOT, "drafted-fall-pack", "Drafted Fall Pack", niche="Fall", grades=["K"])
        _write_json(os.path.join(d_draft, "upload-status.json"), {
            "status": "draft_verified_inactive",
            "item_id": "18509999",
            "at": "2026-12-05T12:00:00Z",
        })

        # 3. Already live on storefront
        d_live = _make_ready_product(WS.OWNER_ROOT, "live-math-pack", "Live Math Pack", niche="Math", grades=["1st"])
        _write_json(os.path.join(d_live, "upload-status.json"), {
            "status": "live_on_storefront",
            "storefront_live": True,
            "storefront_item_id": "18501111",
            "storefront_url": "https://www.teacherspayteachers.com/Product/Live-Math-Pack-18501111",
        })

        # 4. Already queued in SQLite upload_queue
        d_queued = _make_ready_product(WS.OWNER_ROOT, "queued-fall-pack", "Queued Fall Pack", niche="Fall", grades=["PreK"])
        c_q, _ = UP.enqueue(self.owner["id"], "queued-fall-pack", d_queued, submit=True)
        self.assertEqual(c_q, 200)

        # 4b. Currently running upload (active job pid)
        d_running = _make_ready_product(WS.OWNER_ROOT, "running-fall-pack", "Running Fall Pack", niche="Fall", grades=["K"])
        _write_json(os.path.join(d_running, "tpt-upload.job.json"), {"pid": os.getpid(), "submit": True})

        # 4c. Saved draft via lifecycle status ("Uploaded (draft on TpT)")
        _write_json(os.path.join(WS.OWNER_ROOT, "products", "status-draft-pack", "product.json"), {
            "slug": "status-draft-pack", "title": "Status Draft Pack", "niche": "Fall", "grades": ["K"],
        })

        # 4d. Published via lifecycle status ("Published")
        _write_json(os.path.join(WS.OWNER_ROOT, "products", "status-published-pack", "product.json"), {
            "slug": "status-published-pack", "title": "Status Published Pack", "niche": "Math", "grades": ["1st"],
        })

        # 4e. Retryable upload failure on finished upload-ready product
        d_retry = _make_ready_product(WS.OWNER_ROOT, "retry-fall-pack", "Retry Fall Pack", niche="Fall", grades=["K"])
        _write_json(os.path.join(d_retry, "upload-status.json"), {
            "status": "submit_problem",
            "error": "Save draft timed out",
        })

        # 5. Unfinished: missing marketing QA
        d_nomk = _make_ready_product(WS.OWNER_ROOT, "no-mkt-qa", "Missing Marketing QA", niche="Fall", grades=["K"])
        os.remove(os.path.join(d_nomk, "qa", "marketing.json"))

        # 6. Unfinished: page QA failed
        d_fail = _make_ready_product(WS.OWNER_ROOT, "bad-page-qa", "Failed Page QA", niche="Fall", grades=["K"])
        _write_json(os.path.join(d_fail, "qa", "pages.json"), {"status": "fail", "pages_total": 10})

        # 7. Unfinished: missing listing.json
        d_nolst = _make_ready_product(WS.OWNER_ROOT, "no-listing", "Missing Listing", niche="Fall", grades=["K"])
        os.remove(os.path.join(d_nolst, "listing.json"))

        # 7b. Unfinished: awaiting vision QA
        d_wait = _make_ready_product(WS.OWNER_ROOT, "awaiting-qa", "Awaiting Vision QA", niche="Fall", grades=["K"])
        _write_json(os.path.join(d_wait, "qa", "marketing.json"), {"status": "awaiting_vision"})

        # 8. Unfinished: build-only
        _write_json(os.path.join(WS.OWNER_ROOT, "build", "build-only-pack", "brief.json"), {
            "term": "Fall", "grades": ["2nd"], "order_id": "ordb1",
        })

        # 8b. Rejected: status Not approved (even with ready files)
        _make_ready_product(WS.OWNER_ROOT, "rejected-pack", "Rejected Pack", niche="Fall", grades=["K"])
        _write_json(os.path.join(WS.GLOBAL_DATA, "products.json"), [
            {"id": "status-draft-pack", "status": "Uploaded (draft on TpT)"},
            {"id": "status-published-pack", "status": "Published"},
            {"id": "rejected-pack", "status": "Not approved"},
        ])

        # 9. Superseded by -v2
        _make_ready_product(WS.OWNER_ROOT, "legacy-pack", "Legacy Pack", niche="Fall", grades=["K"])
        _make_ready_product(WS.OWNER_ROOT, "legacy-pack-v2", "Legacy Pack v2", niche="Fall", grades=["K"])

        code, data = self.call("GET", "/api/admin/itpt-upload", token=self.owner_token)
        self.assertEqual(code, 200, data)
        by_id = {x["id"]: x for x in data["items"]}

        self.assertEqual(
            set(by_id.keys()),
            {
                "ready-fall-pack",
                "drafted-fall-pack",
                "live-math-pack",
                "queued-fall-pack",
                "running-fall-pack",
                "status-draft-pack",
                "status-published-pack",
                "retry-fall-pack",
                "legacy-pack-v2",
            },
        )

        self.assertTrue(by_id["ready-fall-pack"]["upload_ready"])
        self.assertEqual(by_id["ready-fall-pack"]["upload_state"], "ready")
        self.assertIsNone(by_id["ready-fall-pack"]["not_ready_reason"])

        self.assertFalse(by_id["drafted-fall-pack"]["upload_ready"])
        self.assertEqual(by_id["drafted-fall-pack"]["upload_state"], "draft")
        self.assertIn("editNext/18509999", by_id["drafted-fall-pack"]["tpt"]["url"])

        self.assertFalse(by_id["live-math-pack"]["upload_ready"])
        self.assertEqual(by_id["live-math-pack"]["upload_state"], "live")

        self.assertFalse(by_id["queued-fall-pack"]["upload_ready"])
        self.assertEqual(by_id["queued-fall-pack"]["upload_state"], "queued")
        self.assertEqual(by_id["queued-fall-pack"]["tpt"]["queue_position"], 1)

        self.assertFalse(by_id["running-fall-pack"]["upload_ready"])
        self.assertEqual(by_id["running-fall-pack"]["upload_state"], "running")

        self.assertEqual(by_id["status-draft-pack"]["status"], "Uploaded (draft on TpT)")
        self.assertEqual(by_id["status-published-pack"]["status"], "Published")

        self.assertTrue(by_id["retry-fall-pack"]["upload_ready"])
        self.assertEqual(by_id["retry-fall-pack"]["upload_state"], "ready")
        self.assertEqual(by_id["retry-fall-pack"]["tpt"]["state"], "submit_problem")

        self.assertTrue(by_id["legacy-pack-v2"]["upload_ready"])

        # Underlying collect_inventory still tracks not_ready_reason for excluded items
        raw_by_id = {x["id"]: x for x in ITPT.collect_inventory(self.owner)}
        self.assertFalse(raw_by_id["no-mkt-qa"]["upload_ready"])
        self.assertIn("marketing qa", raw_by_id["no-mkt-qa"]["not_ready_reason"].lower())

        self.assertFalse(raw_by_id["bad-page-qa"]["upload_ready"])
        self.assertIn("page qa failed", raw_by_id["bad-page-qa"]["not_ready_reason"].lower())

        self.assertFalse(raw_by_id["no-listing"]["upload_ready"])
        self.assertIn("listing.json", raw_by_id["no-listing"]["not_ready_reason"].lower())

        self.assertFalse(raw_by_id["awaiting-qa"]["upload_ready"])
        self.assertIn("awaiting", raw_by_id["awaiting-qa"]["not_ready_reason"].lower())

        self.assertFalse(raw_by_id["build-only-pack"]["upload_ready"])
        self.assertIn("build only", raw_by_id["build-only-pack"]["not_ready_reason"].lower())

        self.assertFalse(raw_by_id["rejected-pack"]["upload_ready"])
        self.assertIn("not approved", raw_by_id["rejected-pack"]["not_ready_reason"].lower())

        self.assertFalse(raw_by_id["legacy-pack"]["upload_ready"])
        self.assertIn("legacy-pack-v2", raw_by_id["legacy-pack"]["not_ready_reason"])

        # Server-side upload endpoint duplicate & readiness guards (no real external requests)
        fake_uploader = os.path.join(_support.tmpdir("fake-up"), "tpt_upload.py")
        with open(fake_uploader, "w", encoding="utf-8") as fh:
            fh.write("# dummy local uploader stub\n")

        class _DummyResp:
            def read(self, _n=1):
                return b"{"

        with mock.patch.object(PR, "UPLOADER", fake_uploader), \
             mock.patch("urllib.request.urlopen", return_value=_DummyResp()) as mock_urlopen:
            # Already drafted -> 409 duplicate guard
            sc, err = self.call("POST", "/api/products/drafted-fall-pack/tpt-upload", token=self.owner_token, body={"submit": True})
            self.assertEqual(sc, 409, err)
            self.assertIn("draft", err.get("error", "").lower())

            # Already live -> 409 duplicate guard
            sc, err = self.call("POST", "/api/products/live-math-pack/tpt-upload", token=self.owner_token, body={"submit": True})
            self.assertEqual(sc, 409, err)
            self.assertIn("live", err.get("error", "").lower())

            # Already queued -> 409 duplicate guard
            sc, err = self.call("POST", "/api/products/queued-fall-pack/tpt-upload", token=self.owner_token, body={"submit": True})
            self.assertEqual(sc, 409, err)

            # Build-only (not in products/) -> 404
            sc, err = self.call("POST", "/api/products/build-only-pack/tpt-upload", token=self.owner_token, body={"submit": True})
            self.assertEqual(sc, 404, err)

            # Missing listing.json -> 400
            sc, err = self.call("POST", "/api/products/no-listing/tpt-upload", token=self.owner_token, body={"submit": True})
            self.assertEqual(sc, 400, err)

            # Seller cannot touch owner's ready-fall-pack -> 404 (isolated workspace)
            sc, err = self.call("POST", "/api/products/ready-fall-pack/tpt-upload", token=self.seller_token, body={"submit": True})
            self.assertEqual(sc, 404, err)

            # Owner queues ready-fall-pack via existing private-draft queue -> 200
            sc, res = self.call("POST", "/api/products/ready-fall-pack/tpt-upload", token=self.owner_token, body={"submit": True})
            self.assertEqual(sc, 200, res)
            self.assertTrue(res.get("queued"))
            self.assertTrue(res.get("submit"))
            self.assertEqual(res.get("position"), 2)
            # Only local CDP preflight was probed via mock
            self.assertTrue(all("127.0.0.1" in str(c.args[0]) for c in mock_urlopen.call_args_list))

            # Second POST for ready-fall-pack is rejected as duplicate (409)
            sc, dup = self.call("POST", "/api/products/ready-fall-pack/tpt-upload", token=self.owner_token, body={"submit": True})
            self.assertEqual(sc, 409, dup)

        # Refreshing inventory reflects the newly queued state immediately
        sc, updated = self.call("GET", "/api/admin/itpt-upload", token=self.owner_token)
        self.assertEqual(sc, 200)
        up_by_id = {x["id"]: x for x in updated["items"]}
        self.assertEqual(up_by_id["ready-fall-pack"]["upload_state"], "queued")
        self.assertFalse(up_by_id["ready-fall-pack"]["upload_ready"])

    # ---------------------------------------------- frontend JS & UI behavior in Node
    def test_frontend_three_column_filters_counts_search_themes_and_upload_in_node(self):
        cc_dir = os.path.dirname(os.path.abspath(ITPT.__file__))
        js_path = os.path.join(cc_dir, "static", "itpt_upload.js")
        sample_payload = {
            "generated_at": "2026-12-06T12:00:00Z",
            "statuses": list(PR.STATUSES),
            "filters": {
                "grades": ["PreK", "K"],
                "niches": ["Fall", "Math"],
                "themes": ["Harvest", "Pumpkin"],
                "untagged_grades": 1,
                "untagged_niches": 1,
                "untagged_themes": 2,
            },
            "items": [
                {
                    "id": "ready-fall", "slug": "ready-fall", "title": "Ready Fall",
                    "niches": ["Fall", "Math"], "themes": ["Pumpkin", "Harvest"], "grades": ["PreK", "K"],
                    "status": "Ready to upload", "status_editable": True, "detail_available": True,
                    "in_products": True, "has_pdf": True, "has_listing": True,
                    "upload_ready": True, "upload_state": "ready", "not_ready_reason": None,
                    "tpt": {"state": None, "running": False, "queued": False},
                },
                {
                    "id": "draft-fall", "slug": "draft-fall", "title": "Draft Fall",
                    "niches": ["Fall"], "themes": [], "grades": ["K"],
                    "status": "Uploaded (draft on TpT)", "status_editable": True, "detail_available": True,
                    "in_products": True, "has_pdf": True, "has_listing": True,
                    "upload_ready": False, "upload_state": "draft", "not_ready_reason": None,
                    "tpt": {"state": "draft_verified_inactive", "item_id": "12345",
                            "url": "https://www.teacherspayteachers.com/itemsDigital/editNext/12345"},
                },
                {
                    "id": "untagged-published", "slug": "untagged-published", "title": "Untagged Published",
                    "niches": [], "themes": [], "grades": [],
                    "status": "Published", "status_editable": True, "detail_available": True,
                    "in_products": True, "has_pdf": True, "has_listing": True,
                    "upload_ready": False, "upload_state": "live", "not_ready_reason": None,
                    "tpt": {"state": "live_on_storefront", "storefront_live": True, "item_id": "99999",
                            "storefront_url": "https://www.teacherspayteachers.com/Product/Untagged-Published-99999"},
                },
            ],
        }

        script = f"""
        const els = {{}};
        function makeEl(id) {{
          return {{
            id, value: "", hidden: false, innerHTML: "", textContent: "",
            options: [], listeners: {{}},
            addEventListener(ev, fn) {{ this.listeners[ev] = fn; }},
          }};
        }}
        [
          "#itptGrades", "#itptGradeMeta",
          "#itptNiches", "#itptNicheMeta",
          "#itptThemes", "#itptThemeMeta",
          "#itptQ", "#itptClear", "#itptCount", "#itptStamp", "#itptRows", "#itptReload"
        ].forEach(s => {{ els[s] = makeEl(s); }});
        let uploadCalls = [];
        let apiPayload = {json.dumps(sample_payload)};
        global.window = {{
          OW: {{
            me: {{ role: "owner" }},
            $: s => els[s] || null,
            esc: s => String(s ?? "").replace(/[&<>"']/g, c => ({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}}[c])),
            api: async () => apiPayload,
            toast: () => {{}},
            gradeClass: g => "g-" + g.toLowerCase(),
            products: {{
              tptUpload: (p, opts) => {{ uploadCalls.push({{ id: p.id, hasOnUpdate: !!(opts && opts.onUpdate) }}); }},
              openDetail: () => {{}},
            }},
          }},
        }};
        global.document = {{}};
        require({json.dumps(js_path)});
        const mod = global.window.OW.itptUpload;

        (async () => {{
          await mod.init();
          const allGradesHtml = els["#itptGrades"].innerHTML;
          const allNichesHtml = els["#itptNiches"].innerHTML;
          const allThemesHtml = els["#itptThemes"].innerHTML;
          const allRowsHtml = els["#itptRows"].innerHTML;

          // Click Fall niche chip
          els["#itptNiches"].listeners.click({{
            target: {{ closest: () => ({{ dataset: {{ itptNiche: "Fall" }} }}) }}
          }});
          const fallRowsHtml = els["#itptRows"].innerHTML;

          // Trigger Upload to Store button click for ready-fall
          els["#itptRows"].listeners.click({{
            target: {{ closest: sel => sel === "[data-itpt-upload]" ? {{ dataset: {{ itptUpload: "ready-fall" }} }} : null }}
          }});

          // Attempt Upload to Store click for already-drafted item (must be ignored by guard)
          els["#itptRows"].listeners.click({{
            target: {{ closest: sel => sel === "[data-itpt-upload]" ? {{ dataset: {{ itptUpload: "draft-fall" }} }} : null }}
          }});

          // Combine with Grade chip click -> PreK
          els["#itptGrades"].listeners.click({{
            target: {{ closest: () => ({{ dataset: {{ itptGrade: "PreK" }} }}) }}
          }});
          const prekRowsHtml = els["#itptRows"].innerHTML;
          const prekNicheChips = els["#itptNiches"].innerHTML;
          const prekThemeChips = els["#itptThemes"].innerHTML;

          // Clear filters, then filter by Theme = __untagged__ and search "Draft"
          els["#itptClear"].listeners.click();
          els["#itptThemes"].listeners.click({{
            target: {{ closest: () => ({{ dataset: {{ itptTheme: "__untagged__" }} }}) }}
          }});
          const untaggedThemeRowsHtml = els["#itptRows"].innerHTML;
          const untaggedThemeGradeChips = els["#itptGrades"].innerHTML;

          els["#itptQ"].value = "Draft";
          els["#itptQ"].listeners.input();
          const searchAndThemeRowsHtml = els["#itptRows"].innerHTML;

          els["#itptClear"].listeners.click();
          // Filter by Theme = Harvest
          els["#itptThemes"].listeners.click({{
            target: {{ closest: () => ({{ dataset: {{ itptTheme: "Harvest" }} }}) }}
          }});
          const harvestRowsHtml = els["#itptRows"].innerHTML;

          // Empty state when no finished/uploaded items exist
          apiPayload = {{
            generated_at: "2026-12-06T12:05:00Z",
            statuses: {json.dumps(list(PR.STATUSES))},
            filters: {{ grades: [], niches: [], themes: [], untagged_grades: 0, untagged_niches: 0, untagged_themes: 0 }},
            items: [],
          }};
          await mod.load();
          const emptyRowsHtml = els["#itptRows"].innerHTML;

          // Helper API verification
          const gCounts = mod.computeGradeCounts({json.dumps(sample_payload["items"])}, "", "", "");
          const nCounts = mod.computeNicheCounts({json.dumps(sample_payload["items"])}, "", "", "");
          const tCounts = mod.computeThemeCounts({json.dumps(sample_payload["items"])}, "", "", "");
          const gAll = mod.groupByNiche(mod.filterItems({json.dumps(sample_payload["items"])}, "", "", "", ""));
          const gUntagged = mod.filterItems({json.dumps(sample_payload["items"])}, "__untagged__", "__untagged__", "__untagged__", "").map(x => x.id);

          console.log(JSON.stringify({{
            allGradesHtml,
            allNichesHtml,
            allThemesHtml,
            allRowsHtml,
            fallRowsHtml,
            prekRowsHtml,
            prekNicheChips,
            prekThemeChips,
            untaggedThemeRowsHtml,
            untaggedThemeGradeChips,
            searchAndThemeRowsHtml,
            harvestRowsHtml,
            emptyRowsHtml,
            uploadCalls,
            gCounts,
            nCounts,
            tCounts,
            niches: gAll.map(g => [g.niche, g.count, g.untagged]),
            gUntagged,
          }}));
        }})();
        """
        out = subprocess.check_output(["node", "-e", script], text=True).strip()
        parsed = json.loads(out)

        self.assertEqual(parsed["niches"], [["Fall", 2, False], ["Math", 1, False], ["Untagged", 1, True]])
        self.assertEqual(parsed["gUntagged"], ["untagged-published"])
        self.assertEqual(parsed["gCounts"]["total"], 3)
        self.assertEqual(parsed["gCounts"]["untagged"], 1)
        self.assertEqual(parsed["nCounts"]["total"], 3)
        self.assertEqual(parsed["nCounts"]["untagged"], 1)
        self.assertEqual(parsed["tCounts"]["total"], 3)
        self.assertEqual(parsed["tCounts"]["untagged"], 2)
        self.assertEqual(
            parsed["tCounts"]["themes"],
            [{"theme": "Harvest", "count": 1, "untagged": False}, {"theme": "Pumpkin", "count": 1, "untagged": False}],
        )

        # All 3 filter areas show All + persisted values + Untagged with counts
        self.assertIn("All grades", parsed["allGradesHtml"])
        self.assertIn("PreK", parsed["allGradesHtml"])
        self.assertIn("Untagged", parsed["allGradesHtml"])
        self.assertIn("All niches", parsed["allNichesHtml"])
        self.assertIn("Fall", parsed["allNichesHtml"])
        self.assertIn("Untagged", parsed["allNichesHtml"])
        self.assertIn("All themes", parsed["allThemesHtml"])
        self.assertIn("Harvest", parsed["allThemesHtml"])
        self.assertIn("Pumpkin", parsed["allThemesHtml"])
        self.assertIn("Untagged", parsed["allThemesHtml"])

        # Rows show theme pills (multi-value preserved), Upload to Store for ready, draft link for draft-fall, live link for untagged-published
        self.assertIn("itpt-theme-tag", parsed["allRowsHtml"])
        self.assertIn(">Pumpkin<", parsed["allRowsHtml"])
        self.assertIn(">Harvest<", parsed["allRowsHtml"])
        self.assertIn('data-itpt-upload="ready-fall"', parsed["allRowsHtml"])
        self.assertIn('editNext/12345', parsed["allRowsHtml"])
        self.assertIn('TpT: draft #12345', parsed["allRowsHtml"])
        self.assertNotIn('data-itpt-upload="draft-fall"', parsed["allRowsHtml"])
        self.assertIn('TpT: live #99999', parsed["allRowsHtml"])
        self.assertNotIn('unfinished', parsed["allRowsHtml"])

        # Combined filters & search behavior
        self.assertNotIn("Untagged Published", parsed["fallRowsHtml"])
        self.assertNotIn("Draft Fall", parsed["prekRowsHtml"])
        self.assertIn("Ready Fall", parsed["prekRowsHtml"])
        self.assertIn("Pumpkin", parsed["prekThemeChips"])
        self.assertIn("Draft Fall", parsed["untaggedThemeRowsHtml"])
        self.assertIn("Untagged Published", parsed["untaggedThemeRowsHtml"])
        self.assertNotIn("Ready Fall", parsed["untaggedThemeRowsHtml"])
        self.assertIn("Draft Fall", parsed["searchAndThemeRowsHtml"])
        self.assertNotIn("Untagged Published", parsed["searchAndThemeRowsHtml"])
        self.assertIn("Ready Fall", parsed["harvestRowsHtml"])
        self.assertNotIn("Draft Fall", parsed["harvestRowsHtml"])
        self.assertIn("No finished, upload-ready, or uploaded studio products found yet.", parsed["emptyRowsHtml"])

        # Clicking Upload to Store only triggered once for ready-fall and passed onUpdate callback
        self.assertEqual(parsed["uploadCalls"], [{"id": "ready-fall", "hasOnUpdate": True}])

    def test_products_tpt_upload_dialog_and_duplicate_guard_in_node(self):
        cc_dir = os.path.dirname(os.path.abspath(ITPT.__file__))
        products_js_path = os.path.join(cc_dir, "static", "products.js")
        script = f"""
        const apiCalls = [];
        const confirms = [];
        const toasts = [];
        let statusResp = {{ state: null, running: false, queued: false }};
        global.window = {{
          addEventListener: () => {{}},
          OW: {{
            $: () => ({{ value: "", innerHTML: "", children: [] }}),
            $$: () => [],
            esc: s => String(s ?? ""),
            fmt: s => String(s ?? ""),
            shortDate: s => String(s ?? ""),
            gradeClass: g => g,
            GRADES: ["PreK", "K", "1st", "2nd"],
            store: {{ get: () => null, set: () => {{}} }},
            toast: (msg, kind) => toasts.push([msg, kind]),
            confirm: async opts => {{ confirms.push(opts); return true; }},
            api: async (url, method = "GET", body = null) => {{
              apiCalls.push([method, url, body]);
              if (url === "/api/products") return {{ products: [], removed: [], statuses: [] }};
              if (method === "GET") return statusResp;
              return {{ ok: true, queued: true, position: 1 }};
            }},
          }},
        }};
        global.document = {{ addEventListener: () => {{}} }};
        global.setTimeout = () => 0;
        require({json.dumps(products_js_path)});
        const tptUpload = global.window.OW.products.tptUpload;
        (async () => {{
          let updated = 0;
          // 1. Draft duplicate guard: blocks confirm/POST
          statusResp = {{ state: "draft_verified_inactive", item_id: "555" }};
          await tptUpload({{ id: "already-draft", title: "Already Draft" }}, {{ onUpdate: () => {{ updated += 1; }} }});

          // 2. Live duplicate guard: blocks confirm/POST
          statusResp = {{ storefront_live: true }};
          await tptUpload({{ id: "already-live", title: "Already Live" }}, {{ onUpdate: () => {{ updated += 1; }} }});

          // 3. Ready product: opens private inactive draft dialog and posts submit:true
          statusResp = {{ state: null, running: false, queued: false }};
          await tptUpload({{ id: "ready-pack", title: "Ready Pack" }}, {{ onUpdate: () => {{ updated += 1; }} }});

          console.log(JSON.stringify({{ apiCalls, confirms, toasts, updated }}));
        }})();
        """
        out = subprocess.check_output(["node", "-e", script], text=True).strip()
        parsed = json.loads(out)

        self.assertEqual(parsed["updated"], 3)
        self.assertEqual(len(parsed["confirms"]), 1)
        self.assertIn("private inactive draft", parsed["confirms"][0]["body"].lower())
        self.assertIn("make listing active", parsed["confirms"][0]["body"].lower())
        posts = [c for c in parsed["apiCalls"] if c[0] == "POST"]
        self.assertEqual(posts, [["POST", "/api/products/ready-pack/tpt-upload", {"submit": True}]])

    def test_scalar_activities_and_nested_fields_do_not_crash_inventory(self):
        _write_json(os.path.join(WS.OWNER_ROOT, "products", "counted-pack", "meta.json"), {
            "slug": "counted-pack",
            "NP": 24,
            "activities": 12,
            "TOC": [[3, "Leaf Count", "counting 1-10"]],
        })
        _write_json(os.path.join(WS.OWNER_ROOT, "products", "counted-pack", "product.json"), {
            "slug": "counted-pack",
            "title": "Counted Fall Pack",
            "niche": "Fall",
            "grades": ["K"],
            "activities": 12,
        })
        _write_json(os.path.join(WS.OWNER_ROOT, "products", "counted-pack", "content.json"), {
            "slug": "counted-pack",
            "activities": [{"title": "Acorn Match", "skill": "number matching"}],
        })
        _write_json(os.path.join(WS.OWNER_ROOT, "products", "counted-pack", "upload-status.json"), {
            "status": "draft_saved",
            "saved_check": True,
        })

        _write_json(os.path.join(WS.OWNER_ROOT, "build", "scalar-build-pack", "meta.json"), {
            "slug": "scalar-build-pack",
            "activities": 6,
            "TOC": 6,
        })
        _write_json(os.path.join(WS.OWNER_ROOT, "build", "scalar-build-pack", "brief.json"), {
            "term": "winter math",
            "grades": ["1st"],
            "activities": "6",
        })
        _write_json(os.path.join(WS.GLOBAL_DATA, "products.json"), [
            {"id": "counted-pack", "activities": 12, "TOC": 0},
            {"id": "scalar-only-plan", "name": "Scalar Only Plan", "niche": "Math", "activities": 8, "skills": {}},
        ])
        _write_json(os.path.join(WS.OWNER_ROOT, "shared", "activity_log.json"), {
            "products": 3,
        })
        _write_json(os.path.join(WS.GLOBAL_DATA, "orders.json"), [
            {
                "id": "ordscalarbp",
                "term": "spring literacy",
                "grades": ["PreK"],
                "activities": 10,
                "chosen_blueprint": "A",
                "chosen_blueprint_name": "Spring Literacy",
                "hermes_result": 1,
                "bundle": 2,
            },
            {
                "id": "ordbadbpdoc",
                "term": "summer science",
                "grades": ["2nd"],
                "chosen_blueprint": "B",
                "chosen_blueprint_name": "Summer Science",
            },
        ])
        _write_json(os.path.join(WS.GLOBAL_DATA, "blueprints", "ordscalarbp.json"), {
            "blueprints": [
                {"key": "A", "name": "Spring Literacy", "activities": 10},
            ],
        })
        _write_json(os.path.join(WS.GLOBAL_DATA, "blueprints", "ordbadbpdoc.json"), {
            "blueprints": 2,
        })

        raw_by_id = {x["id"]: x for x in ITPT.collect_inventory(self.owner)}
        self.assertEqual(
            set(raw_by_id.keys()),
            {"counted-pack", "scalar-build-pack", "scalar-only-plan", "order:ordscalarbp", "order:ordbadbpdoc"},
        )
        cp = raw_by_id["counted-pack"]
        self.assertEqual(cp["pages"], 24)
        self.assertEqual(cp["niches"], ["Fall"])
        self.assertEqual(cp["grades"], ["K"])

        sb = raw_by_id["scalar-build-pack"]
        self.assertEqual(sb["niches"], ["winter math"])
        self.assertEqual(sb["grades"], ["1st"])

        ob = raw_by_id["order:ordscalarbp"]
        self.assertEqual(ob["niches"], ["spring literacy"])
        self.assertEqual(ob["grades"], ["PreK"])

        code, data = self.call("GET", "/api/admin/itpt-upload", token=self.owner_token)
        self.assertEqual(code, 200, data)
        self.assertEqual(data["items"], [])


if __name__ == "__main__":
    unittest.main()
