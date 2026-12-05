"""A build whose own QA failed is held for review: not "done", not sent to Drive, not announced as complete."""
import json, os, unittest

import _support

import server
from saas import builds as BU, db as SDB, workspaces as WS


class QaGate(unittest.TestCase):
    def setUp(self):
        _support.workspace_base(_support.tmpdir("ws-qa"))
        self.u = _support.make_user("qa-%s@example.com" % self._testMethodName, "QA Store")
        self.oid = os.urandom(4).hex()
        server.save_orders(self.u, [{"id": self.oid, "term": "t", "grades": ["K"], "pages": 10, "notes": "",
                                     "status": "Building (Hermes)", "created": "2026-11-10T09:00:00"}])
        SDB.execute("INSERT INTO builds(id, user_id, kind, order_json, status, created_at) VALUES(?,?,?,?, 'building', ?)",
                    (self.oid, self.u["id"], "build", "{}", SDB.now_iso()))
        self.od = os.path.join(WS.project_root(self.u), "orders"); os.makedirs(self.od, exist_ok=True)
        self.sent = []; self.delivered = []
        self._tg, self._dd = server.notify_telegram, server.drive_auto_deliver
        server.notify_telegram = lambda *a, **k: self.sent.append(a[2]) or True
        server.drive_auto_deliver = lambda *a, **k: self.delivered.append(a[1])
        os.environ["TPT_DRIVE_AUTO"] = "1"

    def tearDown(self):
        server.notify_telegram, server.drive_auto_deliver = self._tg, self._dd
        os.environ["TPT_DRIVE_AUTO"] = "0"

    def _finish(self, done):
        with open(os.path.join(self.od, self.oid + ".done.json"), "w") as f:
            json.dump(done, f)
        st = server._finish_build(dict(SDB.row("SELECT * FROM builds WHERE id = ?", (self.oid,))))
        import time; time.sleep(0.2)                     # delivery runs on a thread
        return st, next(o for o in server.orders_of(self.u) if o["id"] == self.oid)

    def test_failed_qa_is_held_for_review(self):
        st, o = self._finish({"output_folder": "build/x", "qa_passed": False, "summary": "p7 key wrong"})
        self.assertEqual(o["status"], server.REVIEW)
        self.assertEqual(self.delivered, [])
        self.assertEqual(self.sent, ["needs review"])

    def test_missing_qa_flag_is_not_a_pass(self):
        _, o = self._finish({"output_folder": "build/x"})
        self.assertEqual(o["status"], server.REVIEW); self.assertEqual(self.delivered, [])

    def test_passed_qa_is_delivered(self):
        _, o = self._finish({"output_folder": "build/x", "qa_passed": True})
        self.assertEqual(o["status"], "Hermes done"); self.assertEqual(self.delivered, [self.oid])

    def test_blueprint_stop_is_not_held(self):
        self.assertTrue(server.qa_ok({"blueprint_ready": True}))
        self.assertFalse(server.qa_ok({"qa_passed": "true"}))


if __name__ == "__main__":
    unittest.main()
