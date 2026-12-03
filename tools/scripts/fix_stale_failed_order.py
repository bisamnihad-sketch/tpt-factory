#!/usr/bin/env python3
"""Correct one order that the dashboard still marks failed, but whose done.json
exists (the build was re-run by hand outside the dashboard queue).

Mirrors control-center/server.py::reconcile_late_done exactly: builds row -> done,
limit counters corrected for the day the build was charged, order projected from
done.json. No service restart, no code file touched.
"""
import json
import os
import shutil
import sys
import time

sys.path.insert(0, "/opt/tpt/TPT/tools")
sys.path.insert(0, "/opt/tpt/TPT/control-center")
import authweb as AW  # noqa: E402

SDB, BU, LIM, SU, WS = AW.SDB, AW.BU, AW.LIM, AW.SU, AW.WS
oid = sys.argv[1] if len(sys.argv) > 1 else "d512aee6"

rows = SDB.rows("SELECT * FROM builds WHERE id = ?", (oid,))
if not rows:
    sys.exit(f"no builds row for {oid}")
b = dict(rows[0])
user = SU.get(b["user_id"]) or {}
if not user:
    sys.exit("no user row")

done_path = os.path.join(WS.project_root(user), "orders", oid + ".done.json")
if not os.path.exists(done_path):
    sys.exit(f"refusing: {done_path} does not exist")
result = json.load(open(done_path, encoding="utf-8")) or {}
if not (result.get("qa_passed") is True or result.get("blueprint_ready")):
    sys.exit(f"refusing: done.json does not report a passing build (qa_passed={result.get('qa_passed')})")

print("before:", b["status"], "|", (b.get("error") or "")[:80])

cday = LIM.charge_day(b)
try:
    LIM._bump(b["user_id"], "failed", -1, cday)
    LIM.add_started(b["user_id"], day=cday)
    LIM.add_finished(b["user_id"], day=cday)
    print("limits: corrected for", cday)
except Exception as e:  # counters are secondary to the status
    print("limits: skipped -", e)

BU.mark(oid, status="done", error="")
print("builds row:", SDB.rows("SELECT status, ended_at FROM builds WHERE id = ?", (oid,))[0])

opath = os.path.join(WS.ensure(user)["data"], "orders.json")
shutil.copy2(opath, opath + time.strftime(".bak-%Y%m%d-%H%M%S"))
orders = json.load(open(opath, encoding="utf-8"))
hit = 0
for o in orders:
    if o.get("id") == oid:
        o["status"] = "Hermes done"
        o["hermes_result"] = result
        o["hermes_finished"] = o.get("hermes_finished") or SDB.now_iso()
        hit += 1
if not hit:
    sys.exit(f"order {oid} not found in {opath}")
tmp = opath + ".tmp"
with open(tmp, "w", encoding="utf-8") as f:
    json.dump(orders, f, indent=1, ensure_ascii=False)
os.replace(tmp, opath)
print("order:", {k: v for k, v in next(o for o in orders if o["id"] == oid).items()
                 if k in ("status", "hermes_finished")})
