"""Owner-only routes stay the owner's: the shared scraper, the check queue and the studio hand-off.

Every one of these acts on studio-wide state rather than on the caller's own workspace: one TpT
scraper, one check queue, one global seen_terms.json, one webhook. A seller calling them could
start or pause everyone's research, overwrite the shared verdicts, or send orders down the
studio's hand-off pipe. The role is the gate — nginx proxies every request from 127.0.0.1, so
comparing client_address never proved anything.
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


class OwnerRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
        cls.httpd.daemon_threads = True
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.port = cls.httpd.server_address[1]
        cls.real = (server.check_term, server.refresh, server.queue_cmd, server.cfg)
        cls.called = []

        server.check_term = lambda term: (cls.called.append("check"), (200, {"ok": True}))[1]
        server.refresh = lambda: (cls.called.append("refresh"), {"ok": True})[1]
        server.queue_cmd = lambda cmd, d: (cls.called.append("queue:" + cmd), (200, {"status": "idle"}))[1]
        server.cfg = lambda: (cls.called.append("cfg"), {"hermes": {"args": ["--yolo"]}})[1]

    @classmethod
    def tearDownClass(cls):
        server.check_term, server.refresh, server.queue_cmd, server.cfg = cls.real
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def setUp(self):
        self.seller = _support.make_user("own-routes-%s@example.com" % self._testMethodName)
        self.token, _ = SA.create_session(self.seller["id"], "test", "127.0.0.1")
        type(self).called.clear()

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

    def test_a_seller_cannot_start_the_check_queue(self):
        for cmd in ("start", "pause", "resume", "stop", "interval"):
            code, obj = self.call("POST", "/api/terms/queue/" + cmd, {})
            self.assertEqual(code, 403, "%s must be owner-only" % cmd)
            self.assertEqual(obj.get("error"), "owner only")
        self.assertEqual(self.called, [], "no queue command may run for a seller")

    def test_a_seller_cannot_check_a_term(self):
        code, obj = self.call("POST", "/api/terms/check", {"term": "sight words"})
        self.assertEqual(code, 403, obj)
        self.assertEqual(self.called, [], "the shared scraper must not be reached")

    def test_a_seller_cannot_force_a_rescrape(self):
        code, obj = self.call("POST", "/api/refresh", {})
        self.assertEqual(code, 403, obj)
        self.assertEqual(self.called, [])

    def test_a_seller_cannot_read_operator_config(self):
        code, obj = self.call("GET", "/api/config")
        self.assertEqual(code, 403, obj)
        self.assertNotIn("hermes", obj, "the agent command line must not leak")
        self.assertEqual(self.called, [])

    def test_a_seller_cannot_send_an_order_down_the_hook(self):
        code, obj = self.call("POST", "/api/orders/abc12345/send", {})
        self.assertEqual(code, 403, obj)

    def test_the_owner_still_gets_through(self):
        server.SU.update(self.seller["id"], role="owner")
        code, _ = self.call("POST", "/api/terms/check", {"term": "sight words"})
        self.assertEqual(code, 200)
        self.assertEqual(self.called, ["check"])


class HandOff(unittest.TestCase):
    """Owner rule: nobody gets a child's hand, and a seller cannot switch one on (L2)."""

    def setUp(self):
        self.seller = _support.make_user("hand-off-%s@example.com" % self._testMethodName)

    def _sig(self, hand):
        return {"signature": {"template": "band-top", "hand": hand, "hand_on_by": "admin"}}

    def test_a_seller_cannot_turn_the_hand_on(self):
        code, obj = server.style_save(self.seller, self._sig(True), self.seller, "")
        self.assertIs(obj.get("signature", {}).get("hand"), False)

    def test_a_seller_saving_a_look_never_gets_a_hand(self):
        code, obj = server.style_save(self.seller, {"signature": {"template": "band-top"}},
                                      self.seller, "")
        self.assertEqual(code, 200, obj)
        self.assertIs(obj["signature"].get("hand"), False)

    def test_the_owner_can_turn_the_hand_on_explicitly(self):
        server.SU.update(self.seller["id"], role="owner")
        code, obj = server.style_save(self.seller, self._sig(True),
                                      server.SU.get(self.seller["id"]), "")
        self.assertEqual(code, 200, obj)
        self.assertIs(obj["signature"].get("hand"), True)
        self.assertEqual(obj["signature"].get("hand_on_by"), "admin")


if __name__ == "__main__":
    unittest.main()
