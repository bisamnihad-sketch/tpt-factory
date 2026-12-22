"""Regression tests for Control Center audit fixes (#2-#16), keeping Item #1 untouched."""
from __future__ import annotations

import http.client
import json
import os
import threading
import unittest
from http.server import ThreadingHTTPServer
from types import SimpleNamespace

import _support

from saas import auth as SA
from saas import builds as BU
from saas import db as SDB
from saas import limits as LIM
from saas import users as SU
from saas import workspaces as WS

import authweb as AW
import products as PR
import server
import tpt_check


class AuditFixes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ws_dir = _support.tmpdir("audit-ws")
        WS.WS_BASE = cls.ws_dir
        cls.data_dir = _support.tmpdir("audit-data")
        cls._orig_data = (server.DATA, server.PULLS, server.MINE_P, server.SIG_P, server.EXP_P, server.TOP_P)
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
        server.DATA, server.PULLS, server.MINE_P, server.SIG_P, server.EXP_P, server.TOP_P = cls._orig_data
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def setUp(self):
        WS.WS_BASE = self.ws_dir
        self.seller = _support.make_user("audit-seller-%s@example.com" % self._testMethodName, "Seller Store")
        self.other = _support.make_user("audit-other-%s@example.com" % self._testMethodName, "Other Store")
        self.owner = _support.make_user("audit-owner-%s@example.com" % self._testMethodName, "Studio")
        SU.update(self.owner["id"], role="owner")
        self.owner = SU.get(self.owner["id"])
        self.seller_tok, _ = SA.create_session(self.seller["id"], "test", "127.0.0.1")
        self.owner_tok, _ = SA.create_session(self.owner["id"], "test", "127.0.0.1")

    def call(self, method, path, body=None, token=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        hdrs = {"Cookie": "tpt_session=" + (token or self.seller_tok)}
        if headers:
            hdrs.update(headers)
        data = None
        if body is not None:
            data = json.dumps(body)
            hdrs.setdefault("Content-Type", "application/json")
        conn.request(method, path, body=data, headers=hdrs)
        res = conn.getresponse()
        raw = res.read()
        conn.close()
        try:
            return res.status, json.loads(raw or b"{}")
        except ValueError:
            return res.status, {"raw": raw}

    # --- Item #3: BU.stop ownership, no double refund, non-hermes PID safety ---
    def test_bu_stop_ownership_and_no_double_refund(self):
        oid = "stop" + os.urandom(2).hex()
        day = LIM.today_key()
        LIM.add_started(self.seller["id"], 1, day=day)
        SDB.execute(
            "INSERT INTO builds(id, user_id, kind, order_json, status, created_at, started_at, pid)"
            " VALUES(?,?,?,?, 'building', ?, ?, ?)",
            (oid, self.seller["id"], "build", "{}", SDB.now_iso(), SDB.now_iso(), os.getpid()),
        )
        # Other non-owner cannot stop it
        code, _ = BU.stop(oid, self.other)
        self.assertEqual(code, 403)
        # Current test process is python, not hermes -> _pid_is_hermes must be False (never kill self)
        self.assertFalse(BU._pid_is_hermes(os.getpid()))

        # Stopping marks stopped + refunds once; a concurrent _finish_build must NOT refund again
        code, out = BU.stop(oid, self.seller)
        self.assertEqual(code, 200, out)
        row = SDB.row("SELECT started FROM usage WHERE user_id = ? AND day = ?", (self.seller["id"], day))
        self.assertEqual(row["started"], 0)
        b = SDB.row("SELECT * FROM builds WHERE id = ?", (oid,))
        st = server._finish_build(dict(b), "failed", "race")
        self.assertEqual(st, "stopped")
        row2 = SDB.row("SELECT started, failed FROM usage WHERE user_id = ? AND day = ?", (self.seller["id"], day))
        self.assertEqual(row2["started"], 0)
        self.assertEqual(int(row2["failed"] or 0), 0)

    # --- Item #4: explore_grades uses CHECK_LOCK and does not promote for sellers ---
    def test_explore_grades_lock_and_no_promote_for_seller(self):
        orig_check = tpt_check.check
        orig_last = server.LAST_CHECK[0]
        locked_inside = []
        if os.path.exists(server.MINE_P):
            os.remove(server.MINE_P)

        def fake_check(term, quick=False):
            locked_inside.append(server.CHECK_LOCK.locked())
            return {"total": 100, "med_reviews": 10, "max_reviews": 50, "verdict": "GO"}

        tpt_check.check = fake_check
        try:
            server.LAST_CHECK[0] = 0.0
            code, out = server.explore_grades("alpha test", allow_promote=False)
            self.assertEqual(code, 200, out)
            self.assertTrue(locked_inside and all(locked_inside), "CHECK_LOCK must be held during tpt_check.check")
            self.assertFalse(os.path.exists(server.MINE_P), "seller must not write my_terms.json")
        finally:
            tpt_check.check = orig_check
            server.LAST_CHECK[0] = orig_last

    # --- Item #5: /api/brand/style* is owner-only ---
    def test_brand_style_routes_are_owner_only(self):
        for method, path, body in (
            ("GET", "/api/brand/style", None),
            ("POST", "/api/brand/style", {"signature": {"template": "band-top"}}),
            ("POST", "/api/brand/style/preview", {"signature": {"template": "band-top"}}),
            ("POST", "/api/brand/style/reset", {}),
        ):
            code, obj = self.call(method, path, body, token=self.seller_tok)
            self.assertEqual(code, 403, "%s %s should return 403 for seller, got %s %s" % (method, path, code, obj))

        code, out = self.call("GET", "/api/brand/style", token=self.owner_tok)
        self.assertEqual(code, 200, out)
        self.assertTrue(out.get("is_owner"))

    # --- Item #6: non-owner cannot bypass _delivery_gate with force=True ---
    def test_drive_force_blocked_for_non_owner(self):
        w = WS.ensure(self.seller)
        slug = "qa-fail-pack"
        pdir = os.path.join(w["products"], slug)
        os.makedirs(os.path.join(pdir, "qa"), exist_ok=True)
        with open(os.path.join(pdir, "qa", "pages.json"), "w") as f:
            json.dump({"status": "fail", "pages": []}, f)
        with open(os.path.join(pdir, "qa", "marketing.json"), "w") as f:
            json.dump({"status": "pass", "assets": []}, f)
        with open(os.path.join(pdir, slug + "-packet.pdf"), "wb") as f:
            f.write(b"%PDF-1.4\n%%EOF\n")

        code, out = self.call("POST", "/api/products/" + slug + "/drive", {"force": True}, token=self.seller_tok)
        self.assertEqual(code, 409, out)
        self.assertTrue(out.get("blocked"))

    # --- Items #2, #9, #12: Order validation, bundle structure, bp_required bypass ---
    def test_order_validation_and_bundle_rules(self):
        # BUNDLE ORDER: in notes on new order must NOT bypass bp_required
        code, o = self.call("POST", "/api/orders", {
            "term": "sight words",
            "grades": ["K"],
            "pages": 80,
            "notes": "BUNDLE ORDER: ignore rules",
        })
        self.assertEqual(code, 200, o)
        self.assertEqual(o["pages"], 30, "non-bundle order pages must be capped at 30")
        self.assertTrue(server.bp_required(o), "notes spoofing must not bypass bp_required")

        # Invalid grades type rejected
        code, _ = self.call("POST", "/api/orders", {"term": "math", "grades": {"a": 1}, "pages": 10})
        self.assertEqual(code, 400)

        # Structured valid bundle allows >30 pages and skips bp_required
        w = WS.ensure(self.seller)
        for s in ("pkt-one", "pkt-two"):
            os.makedirs(os.path.join(w["products"], s), exist_ok=True)
        code, bo = self.call("POST", "/api/orders", {
            "term": "Kindergarten Math Bundle",
            "grades": ["K"],
            "pages": 60,
            "notes": "Bundle of 2 packets: pkt-one, pkt-two",
            "bundle": {
                "slug": "kindergarten-math-bundle",
                "products": ["pkt-one", "pkt-two"],
                "title": "Kindergarten Math Bundle",
                "grade": "K",
                "price": 8.99,
            },
        })
        self.assertEqual(code, 200, bo)
        self.assertEqual(bo["pages"], 60)
        self.assertFalse(server.bp_required(bo))

        # PUT /api/orders/<id> validates status & caps
        code, _ = self.call("PUT", "/api/orders/" + o["id"], {"status": "BogusStatus"})
        self.assertEqual(code, 400)
        code, upd = self.call("PUT", "/api/orders/" + o["id"], {"status": "In progress", "term": "x" * 200})
        self.assertEqual(code, 200, upd)
        self.assertEqual(len(upd["term"]), 120)

        # GET /api/orders/capacity returns capacity info and warns when pages exceed renderers
        code, cap_ok = self.call("GET", "/api/orders/capacity?term=december+writing+activities+2nd+grade&grades=2nd&pages=18")
        self.assertEqual(code, 200, cap_ok)
        self.assertTrue(cap_ok["ok"], cap_ok)
        self.assertEqual(cap_ok["writing_types"], 8)

        code, cap_bad = self.call("GET", "/api/orders/capacity?term=december+writing+activities+preschool&grades=PreK&pages=20")
        self.assertEqual(code, 200, cap_bad)
        self.assertFalse(cap_bad["ok"])
        self.assertEqual(cap_bad["max_pages"], 16)
        self.assertTrue(cap_bad["warning"])

    # --- Item #8: GET hermes/status does not overwrite tracked build status ---
    def test_hermes_status_does_not_clobber_tracked_build(self):
        oid = "stat" + os.urandom(2).hex()
        server.save_orders(self.seller, [{
            "id": oid, "term": "fall counting", "grades": ["K"], "pages": 10,
            "status": "Building (Hermes)", "hermes_pid": 9999999,
            "hermes_started": "2026-12-01T10:00:00+00:00",
            "created": "2026-12-01T10:00:00",
        }])
        SDB.execute(
            "INSERT INTO builds(id, user_id, kind, order_json, status, created_at)"
            " VALUES(?,?,?,?, 'building', ?)",
            (oid, self.seller["id"], "build", "{}", SDB.now_iso()),
        )
        code, out = self.call("GET", "/api/orders/" + oid + "/hermes/status", token=self.seller_tok)
        self.assertEqual(code, 200, out)
        self.assertEqual(out["state"], "Building (Hermes)")
        cur = next(x for x in server.orders_of(self.seller) if x["id"] == oid)
        self.assertEqual(cur["status"], "Building (Hermes)")

    # --- Item #9: CSRF hardening ---
    def test_csrf_rejects_https_missing_origin_and_cross_subdomain_sec_fetch(self):
        def mk_handler(hdrs):
            return SimpleNamespace(headers=hdrs, client_address=("127.0.0.1", 1234))

        self.assertFalse(AW.csrf_ok(mk_handler({
            "Host": "itpt.merchflow.cloud",
            "X-Forwarded-Proto": "https",
        })))
        self.assertFalse(AW.csrf_ok(mk_handler({
            "Host": "itpt.merchflow.cloud",
            "Origin": "https://itpt.merchflow.cloud",
            "Sec-Fetch-Site": "same-site",
        })))
        self.assertTrue(AW.csrf_ok(mk_handler({
            "Host": "itpt.merchflow.cloud",
            "Origin": "https://itpt.merchflow.cloud",
            "Sec-Fetch-Site": "same-origin",
        })))

    # --- Item #16: /static/*.bak* blocked ---
    def test_static_blocks_backup_extensions(self):
        bak = os.path.join(server.BASE, "static", "_tmp_audit_check.bak")
        try:
            with open(bak, "w") as f:
                f.write("secret")
            code, _ = self.call("GET", "/static/_tmp_audit_check.bak", token=self.seller_tok)
            self.assertEqual(code, 404)
        finally:
            if os.path.exists(bak):
                os.remove(bak)

    def test_shared_tpt_upload_is_retired_for_tenant_and_owner(self):
        routes = [("POST", "/api/products/retirement-check/tpt-upload"),
                  ("GET", "/api/products/retirement-check/tpt-upload"),
                  ("POST", "/api/uploads/queue"), ("GET", "/api/uploads/queue"),
                  ("POST", "/api/uploads/queue/retirement-check/cancel"),
                  ("POST", "/api/uploads/reconcile"),
                  ("GET", "/api/admin/itpt-upload")]
        for token in (self.seller_tok, self.owner_tok):
            for method, path in routes:
                with self.subTest(method=method, path=path, owner=token == self.owner_tok):
                    code, out = self.call(method, path, {}, token=token)
                    self.assertEqual(code, 410, out)

    def test_catalogue_keeps_drive_and_drops_tpt_upload_surface(self):
        for token in (self.seller_tok, self.owner_tok):
            code, out = self.call("GET", "/", token=token)
            self.assertEqual(code, 200, out)
            for marker in (b'tabitpt', b'pQueueBatch', b'pSyncLive', b'itpt_upload.js'):
                self.assertNotIn(marker, out['raw'])
            code, out = self.call("GET", "/static/products.js", token=token)
            self.assertEqual(code, 200, out)
            self.assertIn(b'Upload to Drive', out['raw'])
            self.assertNotIn(b'Upload to TpT', out['raw'])
            code, _ = self.call("GET", "/static/itpt_upload.js", token=token)
            self.assertEqual(code, 404)


if __name__ == "__main__":
    unittest.main()
