"""Fix 3: a real 15-minute lock - after LOCK_AFTER failures even the right password is refused."""
from __future__ import annotations

import http.client
import json
import threading
import unittest
from http.server import ThreadingHTTPServer

import _support

from saas import auth as SA
from saas import db as SDB

import server

_support.workspace_base(_support.tmpdir("ws"))


class Lock(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
        cls.httpd.daemon_threads = True
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.port = cls.httpd.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown(); cls.httpd.server_close()

    def setUp(self):
        self.email = "lock-%s@example.com" % self._testMethodName
        _support.make_user(self.email)
        SDB.execute("DELETE FROM audit_log WHERE action IN ('login_failed','login_ok')")

    def login(self, pw, ip="10.0.0.1", email=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("POST", "/api/auth/login", body=json.dumps({"email": email or self.email, "password": pw}),
                     headers={"Content-Type": "application/json", "X-Real-IP": ip})
        r = conn.getresponse(); body = json.loads(r.read() or b"{}"); conn.close()
        return r.status, body

    def test_correct_password_refused_while_locked(self):
        for _ in range(SA.LOCK_AFTER):
            self.assertEqual(self.login("wrong-password-1")[0], 401)
        code, body = self.login("correct-horse-9")
        self.assertEqual(code, 429)
        self.assertIn("15 minutes", body["error"])
        self.assertTrue(body.get("locked"))

    def test_lock_expires_after_15_minutes(self):
        for _ in range(SA.LOCK_AFTER):
            self.login("wrong-password-1")
        SDB.execute("UPDATE audit_log SET ts = ? WHERE action = 'login_failed' AND target = ?",
                    (SA.iso(SA.now() - SA.LOCK_WINDOW - SA.timedelta(seconds=5)), self.email))
        self.assertEqual(self.login("correct-horse-9")[0], 200)

    def test_success_resets_counter(self):
        for _ in range(SA.LOCK_AFTER - 1):
            self.login("wrong-password-1")
        self.assertEqual(self.login("correct-horse-9")[0], 200)
        for _ in range(SA.LOCK_AFTER - 1):
            self.assertEqual(self.login("wrong-password-1")[0], 401)
        self.assertEqual(self.login("correct-horse-9")[0], 200)

    def test_ip_lock_refuses_everything(self):
        ip = "10.9.9.9"
        for i in range(SA.IP_LIMIT):
            self.login("wrong", ip=ip, email="nobody%d@example.com" % i)
        code, body = self.login("correct-horse-9", ip=ip)
        self.assertEqual(code, 429)
        self.assertEqual(self.login("correct-horse-9", ip="10.0.0.2")[0], 200)


if __name__ == "__main__":
    unittest.main()
