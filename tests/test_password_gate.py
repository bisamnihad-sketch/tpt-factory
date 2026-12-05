"""Stage 1: a session with the temporary password can only reach the auth routes."""
from __future__ import annotations

import http.client
import json
import threading
import unittest
from http.server import ThreadingHTTPServer

import _support

from saas import auth as SA
from saas import users as SU

import server

WS = _support.workspace_base(_support.tmpdir("ws"))


def _start():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


class Gate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = _start()
        cls.port = cls.httpd.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def setUp(self):
        self.user = _support.make_user("gate-%s@example.com" % self._testMethodName)
        SU.update(self.user["id"], must_change_password=True)
        self.token, _ = SA.create_session(self.user["id"], "test", "127.0.0.1")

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
            return res.status, {"raw": raw[:40]}

    def test_blocked_api_is_403(self):
        for method, path in (("GET", "/api/products"), ("GET", "/api/brand"),
                             ("PUT", "/api/orders/abc"), ("DELETE", "/api/orders/abc"),
                             ("POST", "/api/brand")):
            code, obj = self.call(method, path, {} if method in ("PUT", "POST") else None)
            self.assertEqual(code, 403, "%s %s should be blocked" % (method, path))
            self.assertEqual(obj.get("error"), "password_change_required")

    def test_allowed_routes_pass(self):
        code, me = self.call("GET", "/api/auth/me")
        self.assertEqual(code, 200)
        self.assertTrue(me["must_change_password"])

        code, obj = self.call("POST", "/api/auth/password",
                              {"current": "correct-horse-9", "new": "another-good-one-7"})
        self.assertEqual(code, 200, obj)
        self.assertTrue(obj["ok"])

        code, obj = self.call("POST", "/api/auth/logout", {})
        self.assertEqual(code, 200)

    def test_login_page_and_static_pass(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", "/login")
        res = conn.getresponse()
        self.assertEqual(res.status, 200)
        self.assertIn(b"<html", res.read())
        conn.close()

        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", "/static/app.js")
        res = conn.getresponse()
        self.assertEqual(res.status, 200)
        self.assertIn(b"OW", res.read())
        conn.close()

    def test_cleared_flag_is_unaffected(self):
        SU.update(self.user["id"], must_change_password=False)
        code, obj = self.call("GET", "/api/terms")
        self.assertEqual(code, 200, obj)
        code, me = self.call("GET", "/api/auth/me")
        self.assertEqual(code, 200)
        self.assertFalse(me["must_change_password"])


if __name__ == "__main__":
    unittest.main()
