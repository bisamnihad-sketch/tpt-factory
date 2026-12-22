"""Batch queue: up to 5 terms, Plan A, 10-minute gap that does not block other accounts."""
import json
import unittest
from datetime import datetime, timedelta, timezone

import _support  # noqa: F401


class Hold(unittest.TestCase):
    def setUp(self):
        db = _support.db()
        db.execute("DELETE FROM builds")
        self.db = db

    def _row(self, oid, status, order, created, started=None, user="u1"):
        self.db.execute(
            "INSERT INTO builds(id, user_id, kind, order_json, status, created_at, started_at)"
            " VALUES(?,?,?,?,?,?,?)",
            (oid, user, "build", json.dumps(order), status, created, started),
        )

    def test_ten_minute_gap_lets_another_account_take_the_free_slot(self):
        from saas import builds as BU
        now = datetime(2026, 11, 22, 12, 0, tzinfo=timezone.utc)
        started = (now - timedelta(minutes=3)).isoformat()
        self._row("a0", "building", {"batch_id": "b", "batch_seq": 0},
                  "2026-11-22T11:00:00+00:00", started, "owner")
        self._row("a1", "queued", {"batch_id": "b", "batch_seq": 1},
                  "2026-11-22T11:01:00+00:00", None, "owner")
        self._row("s1", "queued", {"term": "saas"},
                  "2026-11-22T11:02:00+00:00", None, "seller")
        nxt = BU.next_queued(now=now)
        self.assertEqual(nxt["id"], "s1")

    def test_sibling_starts_once_the_gap_has_passed(self):
        from saas import builds as BU
        now = datetime(2026, 11, 22, 12, 0, tzinfo=timezone.utc)
        started = (now - timedelta(minutes=11)).isoformat()
        self._row("a0", "building", {"batch_id": "b", "batch_seq": 0},
                  "2026-11-22T11:00:00+00:00", started)
        self._row("a1", "queued", {"batch_id": "b", "batch_seq": 1},
                  "2026-11-22T11:01:00+00:00")
        self.assertEqual(BU.next_queued(now=now)["id"], "a1")


class BatchOrders(unittest.TestCase):
    def test_rejects_six_and_defaults_to_smart(self):
        import server
        with self.assertRaises(server._BadRequest):
            server.batch_orders([{"term": "t", "grades": ["K"], "pages": 20}] * 6)
        orders = server.batch_orders([
            {"term": "turkeys", "grades": ["K"], "pages": 12, "notes": "no craft"},
            {"term": "pumpkins", "grades": ["1st"], "pages": 8},
        ])
        self.assertEqual([o["batch_seq"] for o in orders], [0, 1])
        self.assertEqual(orders[0]["batch_id"], orders[1]["batch_id"])
        self.assertEqual(orders[0]["bp_preferred"], "smart")
        self.assertIs(orders[0]["bp_auto"], True)
        self.assertFalse(orders[0]["blueprint_only"])
        self.assertNotEqual(orders[0]["id"], orders[1]["id"])
