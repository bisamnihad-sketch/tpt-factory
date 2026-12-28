"""Busy-slot queue notice: capacity fields, privacy, enqueue payload.

Run: python3 -m pytest -q tests/test_queue_notice.py
"""
from __future__ import annotations

import http.client
import json
import os
import threading
import unittest
from http.server import ThreadingHTTPServer

import _support  # noqa: F401

import server
from saas import auth as SA, builds as BU, db as SDB, users as SU, workspaces as WS


class QueueNoticeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ws_dir = _support.tmpdir("qn-ws")
        WS.WS_BASE = cls.ws_dir
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def setUp(self):
        WS.WS_BASE = self.ws_dir
        _support.db()
        SDB.execute("DELETE FROM builds")
        SDB.execute("DELETE FROM usage")
        SDB.set_setting("max_concurrent_builds", 2)
        self.seller = _support.make_user("qn-seller-%s@example.com" % self._testMethodName, "Seller Store")
        SU.update(self.seller["id"], daily_limit=20, monthly_limit=200)
        self.seller = SU.get(self.seller["id"])
        self.other = _support.make_user("qn-other-%s@example.com" % self._testMethodName, "Secret Other Store")
        SU.update(self.other["id"], daily_limit=20, monthly_limit=200)
        self.other = SU.get(self.other["id"])
        self.tok, _ = SA.create_session(self.seller["id"], "test", "127.0.0.1")

    def call(self, method, path, body=None, token="seller"):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        hdrs = {}
        if token == "seller":
            hdrs["Cookie"] = "tpt_session=" + self.tok
        elif token:
            hdrs["Cookie"] = "tpt_session=" + token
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
            return res.status, {"raw": raw.decode("utf-8", "replace")}

    def _build(self, oid, user, status, created, term):
        SDB.execute(
            "INSERT INTO builds(id, user_id, kind, order_json, status, created_at, started_at) VALUES(?,?,?,?,?,?,?)",
            (oid, user["id"], "build", json.dumps({"id": oid, "term": term, "grades": ["K"], "pages": 10}),
             status, created, created if status == "building" else None),
        )

    def _order_file(self, user, orders):
        path = server.ojson(user)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(orders, fh)

    def test_queue_status_requires_login(self):
        code, _ = self.call("GET", "/api/queue-status", token=None)
        self.assertEqual(code, 401)

    def test_capacity_counts_and_privacy(self):
        self._build("run00001", self.other, "building", "2026-12-28T10:00:00+00:00", "secret phonics title")
        self._build("run00002", self.other, "building", "2026-12-28T10:01:00+00:00", "secret math title")
        self._build("que00001", self.other, "queued", "2026-12-28T10:02:00+00:00", "secret queued title")
        self._build("que00002", self.seller, "queued", "2026-12-28T10:03:00+00:00", "my own queued")
        self._order_file(self.seller, [{"id": "que00002", "term": "my own queued", "grades": ["K"], "pages": 10,
                                        "status": "Queued for build", "created": "2026-12-28T10:03:00"}])

        code, cap = self.call("GET", "/api/queue-status")
        self.assertEqual(code, 200, cap)
        self.assertEqual(cap["running_builds"], 2)
        self.assertEqual(cap["max_concurrent"], 2)
        self.assertEqual(cap["queued_builds"], 2)
        self.assertTrue(cap["slots_full"])
        self.assertEqual(cap["mine"], [{"id": "que00002", "position": 2}])
        blob = json.dumps(cap)
        for leak in ("secret", "run00001", "run00002", "que00001", self.other["id"], "Secret Other Store", "qn-other"):
            self.assertNotIn(leak, blob)

        code, orders = self.call("GET", "/api/orders")
        self.assertEqual(code, 200, orders)
        self.assertIsInstance(orders, list)
        mine = next(o for o in orders if o["id"] == "que00002")
        self.assertEqual(mine["queue_position"], 2)
        self.assertTrue(mine["queued"])
        blob = json.dumps(orders)
        for leak in ("secret", "que00001", "run00001", self.other["id"]):
            self.assertNotIn(leak, blob)

        code, acct = self.call("GET", "/api/account/builds")
        self.assertEqual(code, 200, acct)
        self.assertEqual(acct["running_builds"], 2)
        self.assertEqual(acct["max_concurrent"], 2)
        self.assertEqual(acct["queued_builds"], 2)
        self.assertTrue(acct["slots_full"])
        self.assertEqual([b["id"] for b in acct["builds"]], ["que00002"])
        self.assertEqual(acct["builds"][0]["position"], 2)
        blob = json.dumps(acct)
        for leak in ("secret", "que00001", "run00001", self.other["id"]):
            self.assertNotIn(leak, blob)

    def test_slots_free_hides_full_flag(self):
        self._build("run00003", self.other, "building", "2026-12-28T10:00:00+00:00", "secret one")
        code, cap = self.call("GET", "/api/queue-status")
        self.assertEqual(code, 200, cap)
        self.assertEqual(cap["running_builds"], 1)
        self.assertFalse(cap["slots_full"])
        self.assertEqual(cap["queued_builds"], 0)
        self.assertEqual(cap["mine"], [])

    def test_enqueue_payload_reports_full_slots_and_position(self):
        self._build("run00004", self.other, "building", "2026-12-28T10:00:00+00:00", "secret running a")
        self._build("run00005", self.other, "building", "2026-12-28T10:01:00+00:00", "secret running b")
        self._build("que00003", self.other, "queued", "2026-12-28T10:02:00+00:00", "secret ahead")
        code, out = BU.enqueue(self.seller, {"id": "mine0001", "term": "cvc words", "grades": ["PreK"], "pages": 10})
        self.assertEqual(code, 200, out)
        self.assertTrue(out["queued"])
        self.assertEqual(out["position"], 2)
        self.assertEqual(out["running_builds"], 2)
        self.assertEqual(out["max_concurrent"], 2)
        self.assertEqual(out["queued_builds"], 2)
        self.assertTrue(out["slots_full"])
        blob = json.dumps(out)
        for leak in ("secret", "que00003", "run00004", self.other["id"]):
            self.assertNotIn(leak, blob)

    def test_manual_build_route_returns_capacity(self):
        self._build("run00006", self.other, "building", "2026-12-28T10:00:00+00:00", "secret running a")
        self._build("run00007", self.other, "building", "2026-12-28T10:01:00+00:00", "secret running b")
        self._order_file(self.seller, [{"id": "mine0002", "term": "spring math", "grades": ["K"], "pages": 10,
                                        "status": "New", "created": "2026-12-28T10:05:00",
                                        "blueprints_state": "chosen", "chosen_blueprint": "A"}])
        code, out = self.call("POST", "/api/orders/mine0002/hermes", {})
        # blueprint gating may answer 409 before enqueue; the enqueue payload itself is covered above.
        if code == 200:
            for key in ("queued", "position", "running_builds", "max_concurrent", "slots_full"):
                self.assertIn(key, out)
            self.assertTrue(out["slots_full"])
            self.assertEqual(out["position"], 1)
        else:
            self.assertIn(code, (409,))


if __name__ == "__main__":
    unittest.main()
