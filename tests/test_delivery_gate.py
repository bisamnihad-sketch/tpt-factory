"""Drive delivery is refused for a product whose QA is not a pass or whose order failed.

Order f0c87eaf failed at the 07b marketing gate at 21:43, yet its copied assets reached
Drive at 22:41 - the operator downloaded a set the pipeline had already rejected. The
auto-delivery path had its own qa_passed check (test_qa_gate), but a direct/manual or
recovery call to drive_deliver_product had none. This is that gate.
"""
import json, os, unittest

import _support

import server
from saas import db as SDB


class DeliveryGate(unittest.TestCase):
    def setUp(self):
        _support.db()
        self.d = _support.tmpdir("deliver")
        os.makedirs(os.path.join(self.d, "qa"), exist_ok=True)
        self._status("pass")
        self.oid = "gate-" + os.urandom(3).hex()
        SDB.execute("INSERT INTO builds(id, user_id, kind, status, created_at) VALUES(?,?,?,?,?)",
                    (self.oid, "u", "build", "failed", "2026-11-25T21:12:05+00:00"))

    def _status(self, st):
        with open(os.path.join(self.d, "qa", "pages.json"), "w") as f:
            json.dump({"status": st, "pages": []}, f)

    def test_failed_order_is_blocked(self):
        self.assertIn("ended failed", server._delivery_gate(self.d, self.oid))

    def test_stopped_order_is_blocked(self):
        SDB.execute("UPDATE builds SET status = 'stopped' WHERE id = ?", (self.oid,))
        self.assertIn("ended stopped", server._delivery_gate(self.d, self.oid))

    def test_done_order_and_passing_qa_may_deliver(self):
        SDB.execute("UPDATE builds SET status = 'done' WHERE id = ?", (self.oid,))
        self.assertEqual(server._delivery_gate(self.d, self.oid), "")

    def test_qa_that_is_not_a_pass_is_blocked(self):
        SDB.execute("UPDATE builds SET status = 'done' WHERE id = ?", (self.oid,))
        self._status("awaiting_vision")
        self.assertIn("page QA is awaiting_vision", server._delivery_gate(self.d, self.oid))

    def test_manual_route_reads_the_order_from_meta(self):
        """POST /api/products/<slug>/drive passes no order id; meta.json names the order."""
        with open(os.path.join(self.d, "meta.json"), "w") as f:
            json.dump({"order_id": self.oid}, f)
        self.assertIn("ended failed", server._delivery_gate(self.d, None))

    def test_missing_qa_record_is_not_a_block(self):
        """Older products predate qa/pages.json; they must not become undeliverable."""
        os.unlink(os.path.join(self.d, "qa", "pages.json"))
        self.assertEqual(server._delivery_gate(self.d, None), "")


if __name__ == "__main__":
    unittest.main()
