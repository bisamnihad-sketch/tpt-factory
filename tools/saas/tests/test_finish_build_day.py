"""End-to-end: the real server's _finish_build bills the day the build was charged.

This drives the production code path (server._finish_build), not the module it
calls, because the bug lived in which day the caller passed down.

Run:  python3 tools/saas/tests/test_finish_build_day.py
"""
import importlib
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

_tmp = tempfile.mkdtemp(prefix="finish-day-")
_ws = os.path.join(_tmp, "ws")
os.environ["TPT_DB"] = os.path.join(_tmp, "t.db")
os.environ["TPT_AUTH"] = "off"
os.environ["OAK_ROOT"] = _ws
os.environ["TPT_DRIVE_AUTO"] = "0"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "control-center"))

from saas import db, limits, users  # noqa: E402

assert db.DB_PATH == os.environ["TPT_DB"], "test would write the live database"
TZ = ZoneInfo("Africa/Casablanca")
db.init()

# server.py reads its DATA dir from BASE; keep it off the live tree
import server  # noqa: E402

server.DATA = os.path.join(_tmp, "data")
server.PULLS = os.path.join(server.DATA, "pulls")
os.makedirs(server.PULLS, exist_ok=True)

FAILS = []


def check(name, got, want):
    ok = got == want
    print(("  ok   " if ok else "  FAIL ") + name + ": got %r want %r" % (got, want))
    if not ok:
        FAILS.append(name)


u = users.create("finishday@example.test", "correct horse battery", role="user", daily_limit=5)
uid = u["id"]

# a build charged two days ago, still open, whose process just died
charged = (datetime.now(TZ) - timedelta(days=2))
cday = charged.date().isoformat()
oid = "deck0001"
server.SDB.execute(
    "INSERT INTO builds(id, user_id, kind, order_json, status, created_at, started_at)"
    " VALUES(?,?,?,?,?,?,?)",
    (oid, uid, "build", "{}", "building",
     charged.astimezone(timezone.utc).isoformat(timespec="seconds"),
     charged.astimezone(timezone.utc).isoformat(timespec="seconds")))
limits.add_started(uid, 1, day=cday)
check("charged on the build's own day", db.row(
    "SELECT started FROM usage WHERE user_id=? AND day=?", (uid, cday))["started"], 1)
# today must be left exactly as it was: seed a known live count and watch it
limits.add_started(uid, 3)
server.SDB.execute("UPDATE usage SET started = 3 WHERE user_id=? AND day=?",
                   (uid, limits.today_key()))
check("today starts at a known 3", db.row(
    "SELECT started FROM usage WHERE user_id=? AND day=?", (uid, limits.today_key()))["started"], 3)

# the worker finds no done.json / failed.json and closes it as failed
b = server.SDB.row("SELECT * FROM builds WHERE id=?", (oid,))
print("\n1. a build that fails two days after being charged refunds its own day")
server._finish_build(dict(b), "failed", "process died")
check("charge refunded on the charged day", db.row(
    "SELECT started FROM usage WHERE user_id=? AND day=?", (uid, cday))["started"], 0)
check("failure recorded on the charged day", db.row(
    "SELECT failed FROM usage WHERE user_id=? AND day=?", (uid, cday))["failed"], 1)
check("today untouched (still 3)", db.row(
    "SELECT started FROM usage WHERE user_id=? AND day=?", (uid, limits.today_key()))["started"], 3)

# same, but the build actually produced its packet
print("\n2. a build that succeeds two days after being charged keeps its own day billed")
oid2 = "deck0002"
server.SDB.execute(
    "INSERT INTO builds(id, user_id, kind, order_json, status, created_at, started_at)"
    " VALUES(?,?,?,?,?,?,?)",
    (oid2, uid, "build", "{}", "building",
     charged.astimezone(timezone.utc).isoformat(timespec="seconds"),
     charged.astimezone(timezone.utc).isoformat(timespec="seconds")))
limits.add_started(uid, 1, day=cday)
order_dir = os.path.join(server.WS.project_root(users.get(uid)), "orders")
os.makedirs(order_dir, exist_ok=True)
import json
with open(os.path.join(order_dir, oid2 + ".done.json"), "w") as f:
    json.dump({"output_folder": "products/x", "qa_passed": True}, f)

b2 = server.SDB.row("SELECT * FROM builds WHERE id=?", (oid2,))
server._finish_build(dict(b2), None)
check("charge stays on the charged day", db.row(
    "SELECT started FROM usage WHERE user_id=? AND day=?", (uid, cday))["started"], 1)
check("finished recorded on the charged day", db.row(
    "SELECT finished FROM usage WHERE user_id=? AND day=?", (uid, cday))["finished"], 1)
check("build marked done", server.SDB.row(
    "SELECT status FROM builds WHERE id=?", (oid2,))["status"], "done")

print("\n" + ("FAILED: " + ", ".join(FAILS) if FAILS else "ALL PASS"))
sys.exit(1 if FAILS else 0)
