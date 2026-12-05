"""Regression: a refund must land on the day that was charged.

The bug: _bump() always wrote to today_key(), so a build charged yesterday and
refunded today decremented *today's* row. MAX(0, x-1) then swallowed the refund
when today was already 0 — the charge stayed on yesterday forever and the
product shipped unbilled.

Run:  TPT_DB=/tmp/t.db python3 tests/test_refund_day.py
"""
import os
import sys
import tempfile

# env BEFORE importing the modules that read DB_PATH at import time
_tmp = tempfile.mkdtemp(prefix="refund-day-")
os.environ["TPT_DB"] = os.path.join(_tmp, "t.db")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from saas import db, limits, users  # noqa: E402

assert db.DB_PATH == os.environ["TPT_DB"], "test would write the live database: " + db.DB_PATH
db.init()

FAILS = []


def check(name, got, want):
    ok = got == want
    print(("  ok   " if ok else "  FAIL ") + name + ": got %r want %r" % (got, want))
    if not ok:
        FAILS.append(name)


u = users.create("refundday@example.test", "correct horse battery", role="user", daily_limit=5)
uid = u["id"]

# a charge on a specific past day, then a refund that names that day
YESTERDAY = "2026-11-13"
TODAY = limits.today_key()


def seed(day, started=0, finished=0, failed=0):
    db.execute("INSERT INTO usage(user_id, day, started, finished, failed) VALUES(?,?,?,?,?)"
               " ON CONFLICT(user_id, day) DO UPDATE SET started=excluded.started,"
               " finished=excluded.finished, failed=excluded.failed",
               (uid, day, started, finished, failed))


print("\n1. refund with an explicit day hits THAT day, not today")
seed(YESTERDAY, started=2)
seed(TODAY, started=0)
limits.refund(uid, 1, day=YESTERDAY)
check("yesterday started after refund", db.row(
    "SELECT started FROM usage WHERE user_id=? AND day=?", (uid, YESTERDAY))["started"], 1)
check("today untouched", db.row(
    "SELECT started FROM usage WHERE user_id=? AND day=?", (uid, TODAY))["started"], 0)

print("\n2. refund naming a day with nothing on it never leaks onto today")
seed(YESTERDAY, started=0)
seed(TODAY, started=3)
limits.refund(uid, 1, day=YESTERDAY)
check("today still 3", db.row(
    "SELECT started FROM usage WHERE user_id=? AND day=?", (uid, TODAY))["started"], 3)
check("yesterday floored at 0", db.row(
    "SELECT started FROM usage WHERE user_id=? AND day=?", (uid, YESTERDAY))["started"], 0)

print("\n3. the charged day is what a build record implies (full round trip)")
seed(YESTERDAY, started=0)
seed(TODAY, started=0)
db.execute("DELETE FROM usage WHERE user_id=?", (uid,))
# charge on yesterday as the enqueue would have, using the build's own day
limits.add_started(uid, 1, day=YESTERDAY)
check("charged on yesterday", db.row(
    "SELECT started FROM usage WHERE user_id=? AND day=?", (uid, YESTERDAY))["started"], 1)
# a failed build that night refunds against the day it was charged
limits.add_failed(uid, 1, day=YESTERDAY)
limits.refund(uid, 1, day=YESTERDAY)
row = db.row("SELECT started, failed FROM usage WHERE user_id=? AND day=?", (uid, YESTERDAY))
check("charge refunded on the right day", row["started"], 0)
check("failure still recorded", row["failed"], 1)
check("no row created for today", db.row(
    "SELECT started FROM usage WHERE user_id=? AND day=?", (uid, TODAY)), None)

print("\n4. omitted day still defaults to today (existing callers keep working)")
limits.add_started(uid, 2)
check("default day is today", db.row(
    "SELECT started FROM usage WHERE user_id=? AND day=?", (uid, TODAY))["started"], 2)

print("\n5. try_start still charges today atomically and honours the limit")
ok, _ = limits.try_start(users.get(uid))
check("try_start allowed under limit", ok, True)
limits.refund(uid, 1)
check("try_start refund by default day", db.row(
    "SELECT started FROM usage WHERE user_id=? AND day=?", (uid, TODAY))["started"], 2)

print("\n" + ("FAILED: " + ", ".join(FAILS) if FAILS else "ALL PASS"))
sys.exit(1 if FAILS else 0)
