"""Phase 2 SaaS Product & Admin Layer tests."""
from __future__ import annotations

import http.client
import json
import os
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import _support  # noqa: F401

import server
from oakwonder import bundles as B, tpt_vocab as TV
from saas import (
    auth as SA,
    builds as BU,
    db as SDB,
    limits as LIM,
    plans as PLANS,
    users as SU,
    workspaces as WS,
)


class Phase2PlansAndLimitsTests(unittest.TestCase):
    def setUp(self):
        _support.db()
        SDB.execute("DELETE FROM builds")
        SDB.execute("DELETE FROM usage")

    def test_plans_catalog_and_effective_limits(self):
        starter = PLANS.get_plan("starter")
        self.assertEqual((starter["daily_limit"], starter["monthly_limit"], starter["max_pages"], starter["max_batch"]),
                         (2, 30, 20, 3))
        self.assertEqual(PLANS.normalize_plan("UNKNOWN"), "custom")
        self.assertEqual(len(PLANS.list_plans()), 5)

        u_st = SU.create("p2-starter@example.com", "correct-horse-9", plan="starter")
        eff = PLANS.effective_limits(u_st)
        self.assertEqual((eff["plan"], eff["daily_limit"], eff["monthly_limit"], eff["max_pages"], eff["max_batch"]),
                         ("starter", 2, 30, 20, 3))

        owner = SU.create("p2-owner@example.com", "correct-horse-9", role="owner", daily_limit=-1)
        eff_o = PLANS.effective_limits(owner)
        self.assertEqual((eff_o["plan"], eff_o["daily_limit"], eff_o["max_pages"], eff_o["max_batch"]),
                         ("unlimited", -1, 30, 5))

    def test_monthly_cap_and_bonus_credit_fallback(self):
        u = SU.create("p2-month@example.com", "correct-horse-9", plan="starter", daily_limit=5, monthly_limit=2)
        day1 = LIM.today_key()
        ok1, _ = LIM.try_start(SU.get(u["id"]), day=day1)
        ok2, _ = LIM.try_start(SU.get(u["id"]), day=day1)
        self.assertTrue(ok1 and ok2)
        ok3, msg3 = LIM.try_start(SU.get(u["id"]), day=day1)
        self.assertFalse(ok3)
        self.assertIn("month", msg3.lower())

        # Grant 1 bonus credit -> allows 1 build past monthly cap and decrements bonus_credits to 0
        SU.grant_credits(u["id"], 1, actor="owner", reason="promo")
        self.assertEqual(SU.get(u["id"])["bonus_credits"], 1)
        ok4, _ = LIM.try_start(SU.get(u["id"]), day=day1)
        self.assertTrue(ok4)
        self.assertEqual(SU.get(u["id"])["bonus_credits"], 0)

        # Clamped at 0 on negative adjustment
        SU.grant_credits(u["id"], -5, actor="owner", reason="adjust")
        self.assertEqual(SU.get(u["id"])["bonus_credits"], 0)

        q = LIM.quota_view(SU.get(u["id"]))
        self.assertEqual(q["used_month"], 3)
        self.assertEqual(q["monthly_limit"], 2)


class Phase2ServerAPITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ws_dir = _support.tmpdir("p2-ws")
        WS.WS_BASE = cls.ws_dir
        cls.data_dir = _support.tmpdir("p2-data")
        cls._orig = (server.DATA, server.PULLS, server.MINE_P, server.SIG_P, server.EXP_P, server.TOP_P)
        server.DATA = cls.data_dir
        server.PULLS = os.path.join(cls.data_dir, "pulls")
        os.makedirs(server.PULLS, exist_ok=True)
        server.MINE_P = os.path.join(cls.data_dir, "my_terms.json")
        server.SIG_P = os.path.join(cls.data_dir, "term_signals.json")
        server.EXP_P = os.path.join(cls.data_dir, "explore.json")
        server.TOP_P = os.path.join(cls.data_dir, "top_searches.json")

        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
        cls.httpd.daemon_threads = True
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.port = cls.httpd.server_address[1]

    @classmethod
    def tearDownClass(cls):
        server.DATA, server.PULLS, server.MINE_P, server.SIG_P, server.EXP_P, server.TOP_P = cls._orig
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def setUp(self):
        WS.WS_BASE = self.ws_dir
        _support.db()
        SDB.execute("DELETE FROM builds")
        SDB.execute("DELETE FROM usage")
        self.seller = _support.make_user("p2-sel-%s@example.com" % self._testMethodName, "Seller Store")
        SU.update(self.seller["id"], plan="starter", daily_limit=2, monthly_limit=30)
        self.seller = SU.get(self.seller["id"])
        self.other = _support.make_user("p2-oth-%s@example.com" % self._testMethodName, "Other Store")
        self.owner = _support.make_user("p2-own-%s@example.com" % self._testMethodName, "Studio")
        SU.update(self.owner["id"], role="owner")
        self.owner = SU.get(self.owner["id"])
        self.tok_s, _ = SA.create_session(self.seller["id"], "test", "127.0.0.1")
        self.tok_o, _ = SA.create_session(self.owner["id"], "test", "127.0.0.1")

    def call(self, method, path, body=None, token=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        hdrs = {"Cookie": "tpt_session=" + (token or self.tok_s)}
        data = None
        if body is not None:
            data = json.dumps(body)
            hdrs["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=hdrs)
        res = conn.getresponse()
        raw = res.read()
        conn.close()
        try:
            return res.status, json.loads(raw or b"{}")
        except ValueError:
            return res.status, {"raw": raw}

    def test_admin_plans_and_queue_settings(self):
        code, _ = self.call("GET", "/api/admin/plans", token=self.tok_s)
        self.assertEqual(code, 403)
        code, _ = self.call("POST", "/api/admin/settings", {"max_concurrent_builds": 2}, token=self.tok_s)
        self.assertEqual(code, 403)

        code, out = self.call("GET", "/api/admin/plans", token=self.tok_o)
        self.assertEqual(code, 200, out)
        self.assertEqual([p["id"] for p in out["plans"]], ["starter", "pro", "studio", "unlimited", "custom"])

        orig_conc = SDB.setting("max_concurrent_builds")
        try:
            code, bad = self.call("POST", "/api/admin/settings", {"max_concurrent_builds": 99}, token=self.tok_o)
            self.assertEqual(code, 400, bad)
            code, ok = self.call("POST", "/api/admin/settings", {"max_concurrent_builds": 2, "max_daily_products": 30}, token=self.tok_o)
            self.assertEqual(code, 200, ok)
            self.assertEqual(BU.settings()["max_concurrent"], 2)
            self.assertEqual(BU.settings()["daily_cap"], 30)
        finally:
            if orig_conc is not None:
                SDB.set_setting("max_concurrent_builds", orig_conc)

    def test_starter_plan_enforces_page_and_batch_caps_and_credits(self):
        # Starter max_pages=20, max_batch=3
        code, o = self.call("POST", "/api/orders", {"term": "winter math", "grades": ["K"], "pages": 28}, token=self.tok_s)
        self.assertEqual(code, 200, o)
        self.assertEqual(o["pages"], 20)

        code, bad_batch = self.call("POST", "/api/orders/batch", {
            "items": [{"term": f"t{i}", "grades": ["K"], "pages": 10} for i in range(4)]
        }, token=self.tok_s)
        self.assertEqual(code, 400, bad_batch)

        # Grant credits via admin update
        code, upd = self.call("POST", f"/api/admin/users/{self.seller['id']}", {
            "plan": "pro", "grant_credits": 3
        }, token=self.tok_o)
        self.assertEqual(code, 200, upd)
        self.assertEqual(upd["user"]["plan"], "pro")
        self.assertEqual(upd["user"]["daily_limit"], 5)
        self.assertEqual(upd["user"]["monthly_limit"], 100)
        self.assertEqual(upd["user"]["bonus_credits"], 3)

    def test_account_builds_and_auth_me_quota(self):
        SDB.execute(
            "INSERT INTO builds(id, user_id, kind, order_json, status, created_at, started_at, ended_at, images)"
            " VALUES('b-own', ?, 'build', ?, 'done', '2026-12-01T10:00:00+00:00', '2026-12-01T10:00:00+00:00', '2026-12-01T10:20:00+00:00', 12)",
            (self.seller["id"], json.dumps({"term": "winter writing", "grades": ["K"], "pages": 12})),
        )
        SDB.execute(
            "INSERT INTO builds(id, user_id, kind, order_json, status, created_at)"
            " VALUES('b-other', ?, 'build', ?, 'done', '2026-12-01T10:00:00+00:00')",
            (self.other["id"], json.dumps({"term": "secret other", "grades": ["1st"], "pages": 10})),
        )

        code, me = self.call("GET", "/api/auth/me", token=self.tok_s)
        self.assertEqual(code, 200, me)
        self.assertEqual(me["quota"]["plan"], "starter")
        self.assertEqual(me["quota"]["monthly_limit"], 30)

        code, res = self.call("GET", "/api/account/builds", token=self.tok_s)
        self.assertEqual(code, 200, res)
        self.assertEqual([b["id"] for b in res["builds"]], ["b-own"])
        self.assertEqual(res["builds"][0]["duration_min"], 20.0)
        self.assertEqual(res["builds"][0]["images"], 12)


class Phase2BundleFixesTests(unittest.TestCase):
    def test_scan_products_normalizes_tpt_grade_labels(self):
        from test_bundles import make_product, fake_marketing, fake_cover
        root = Path(_support.tmpdir("p2-bnd"))
        d1 = make_product(root, "december-writing-preschool", grade_word="prek")
        (d1 / "listing.json").write_text(json.dumps({
            "title": "December Writing Preschool", "grades": ["Preschool"], "price": 5.99,
            "tpt_subjects": ["Writing", "Balanced Literacy", "Other (ELA)"],
        }))
        d2 = make_product(root, "december-math-1st-grade", grade_word="1st")
        (d2 / "listing.json").write_text(json.dumps({
            "title": "December Math 1st Grade", "grades": ["1st Grade"], "price": 5.99,
            "tpt_subjects": ["Numbers", "Basic Operations", "Other (Math)"],
        }))
        d3 = make_product(root, "december-ela-preschool", grade_word="prek")
        (d3 / "listing.json").write_text(json.dumps({
            "title": "December ELA Preschool", "grades": ["Preschool"], "price": 5.99,
            "tpt_subjects": ["Reading", "Phonics", "Other (ELA)"],
        }))

        by_slug = {p["slug"]: p for p in B.scan_products(root)}
        self.assertEqual(by_slug["december-writing-preschool"]["grades"], ["PreK"])
        self.assertEqual(by_slug["december-math-1st-grade"]["grades"], ["1st"])

        with mock.patch.object(B, "_cover_page_pdf", side_effect=fake_cover), \
             mock.patch.object(B, "render_marketing", side_effect=lambda b, *a, **k: fake_marketing(b)), \
             mock.patch("oakwonder.mqa.run", side_effect=lambda b: json.loads((b / "qa" / "marketing.json").read_text())), \
             mock.patch("oakwonder.mqa.summary", return_value="marketing check: AWAITING_VISION"):
            out = B.build_bundle(
                "december-prek",
                ["december-writing-preschool", "december-ela-preschool"],
                title="December Preschool Literacy Bundle",
                grades=["PreK"],
                root=root,
            )
        lj = json.loads((root / "products" / out["slug"] / "listing.json").read_text())
        self.assertTrue(lj["price_approved"])
        self.assertEqual(lj["tpt_grades"], ["Preschool"])
        valid_subs = set(TV.SUBJECT_SLUGS.values())
        self.assertTrue(all(s in valid_subs for s in lj["tpt_subjects"]), lj["tpt_subjects"])
        self.assertNotIn("English Language Arts", lj["tpt_subjects"])
        valid_tags = set(TV.TAG_SLUGS.values())
        self.assertTrue(all(t in valid_tags for t in lj["tpt_tags"]), lj["tpt_tags"])


if __name__ == "__main__":
    unittest.main()
