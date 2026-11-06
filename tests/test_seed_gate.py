"""Seeding a search: a signed-in seller may do it, the curated list stays the owner's.

The seed button used to be owner-only because it reads TpT live. It is now open to every
signed-in account, capped per hour, and `refresh` (a forced re-scrape) is still owner-only.
"""
from __future__ import annotations

import http.client
import json
import threading
import unittest
from http.server import ThreadingHTTPServer

import _support

from saas import auth as SA

import server

CAP = 3


class SeedGate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
        cls.httpd.daemon_threads = True
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.port = cls.httpd.server_address[1]
        cls.real = server.explore
        cls.seen = []

        def fake(kw, refresh=False):
            cls.seen.append(bool(refresh))
            return 200, {"keyword": kw, "rows": [], "pulled_at": "now", "errors": [], "history": []}

        server.explore = fake

    @classmethod
    def tearDownClass(cls):
        server.explore = cls.real
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def setUp(self):
        self.user = _support.make_user("seed-%s@example.com" % self._testMethodName)
        self.token, _ = SA.create_session(self.user["id"], "test", "127.0.0.1")
        server.SEED_HITS.clear()
        self._cap = server.SEED_CAP
        server.SEED_CAP = CAP
        type(self).seen.clear()

    def tearDown(self):
        server.SEED_CAP = self._cap

    def call(self, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Cookie": "tpt_session=" + self.token}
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
            return res.status, {"raw": raw[:60]}

    def test_a_seller_can_seed(self):
        code, obj = self.call("POST", "/api/explore", {"keyword": "sight words"})
        self.assertEqual(code, 200, obj)
        self.assertEqual(obj.get("keyword"), "sight words")

    def test_a_seller_cannot_force_a_rescrape(self):
        code, _ = self.call("POST", "/api/explore", {"keyword": "cvc words", "refresh": True})
        self.assertEqual(code, 200)
        self.assertEqual(self.seen, [False], "the refresh flag must be ignored for a seller")

    def test_the_curated_list_stays_owner_only(self):
        for path, body in (("/api/explore/forget", {"keyword": "sight words"}),
                           ("/api/explore/promote", {"term": "sight words"}),
                           ("/api/explore/unpromote", {"term": "sight words"})):
            code, obj = self.call("POST", path, body)
            self.assertEqual(code, 403, "%s should stay owner-only" % path)
            self.assertEqual(obj.get("error"), "owner only")

    def test_the_scraper_is_capped_per_account(self):
        for _ in range(CAP):
            self.assertTrue(server.seed_ok("seller-1", cap=CAP, window=60))
        self.assertFalse(server.seed_ok("seller-1", cap=CAP, window=60), "the cap must bite")
        self.assertTrue(server.seed_ok("seller-2", cap=CAP, window=60), "another account has its own budget")

    def test_the_cap_answers_429(self):
        for _ in range(CAP):
            self.call("POST", "/api/explore", {"keyword": "rhyme-%d" % _})
        code, obj = self.call("POST", "/api/explore", {"keyword": "rhyming"})
        self.assertEqual(code, 429, obj)
        self.assertIn("too many", obj.get("error", ""))


if __name__ == "__main__":
    unittest.main()
