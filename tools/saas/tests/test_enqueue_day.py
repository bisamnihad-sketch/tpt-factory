"""Regression: enqueue charges the day it stamps on the row, and the refund
that follows finds that same day.

Run:  python3 tools/saas/tests/test_enqueue_day.py
"""
import json
import os
import sys
import tempfile

_tmp = tempfile.mkdtemp(prefix="enqueue-day-")
os.environ["TPT_DB"] = os.path.join(_tmp, "t.db")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from saas import builds, db, limits, users  # noqa: E402

assert db.DB_PATH == os.environ["TPT_DB"], "test would write the live database"
db.init()

FAILS = []


def check(name, got, want):
    ok = got == want
    print(("  ok   " if ok else "  FAIL ") + name + ": got %r want %r" % (got, want))
    if not ok:
        FAILS.append(name)


u = users.create("enqday@example.test", "correct horse battery", role="user", daily_limit=5)
uid = u["id"]

print("\n1. enqueue charges the day stamped on the build row")
code, out = builds.enqueue(users.get(uid), {"id": "aaaa1111", "term": "t", "grades": ["K"]})
check("enqueue accepted", code, 200)
row = db.row("SELECT created_at FROM builds WHERE id='aaaa1111'")
day = limits.charge_day(row)
check("charge_day matches the row date", day, row["created_at"][:10])
check("charged on that day", db.row(
    "SELECT started FROM usage WHERE user_id=? AND day=?", (uid, day))["started"], 1)

print("\n2. a cancel refunds that exact day back to zero")
code, _ = builds.stop("aaaa1111", users.get(uid))
check("stop accepted", code, 200)
check("charge gone", db.row(
    "SELECT started FROM usage WHERE user_id=? AND day=?", (uid, day))["started"], 0)

print("\n3. re-charging and failing leaves the day net zero, the failure recorded")
code, _ = builds.enqueue(users.get(uid), {"id": "bbbb2222", "term": "t2", "grades": ["K"]})
check("second enqueue accepted", code, 200)
check("charged again", db.row(
    "SELECT started FROM usage WHERE user_id=? AND day=?", (uid, day))["started"], 1)
limits.add_failed(uid, day=day)
limits.refund(uid, day=day)
r = db.row("SELECT started, failed FROM usage WHERE user_id=? AND day=?", (uid, day))
check("net started back to 0", r["started"], 0)
check("failure counted", r["failed"], 1)

print("\n4. a limit of 2 still stops the third build on the day the counter lives")
users.update(uid, daily_limit=2)
for i, oid in enumerate(("c3333333", "d4444444")):
    code, _ = builds.enqueue(users.get(uid), {"id": oid, "term": "lim%d" % i, "grades": ["K"]})
    check("enqueue %d accepted" % (i + 2), code, 200)
code, out = builds.enqueue(users.get(uid), {"id": "e5555555", "term": "over", "grades": ["K"]})
check("third build refused", code, 429)

print("\n" + ("FAILED: " + ", ".join(FAILS) if FAILS else "ALL PASS"))
sys.exit(1 if FAILS else 0)
