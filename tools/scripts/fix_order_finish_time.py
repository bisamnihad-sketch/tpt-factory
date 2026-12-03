"""Set the real finish time on reconciled orders: done.json's mtime, not the old failure."""
import datetime
import json
import os
import sys

sys.path.insert(0, "/opt/tpt/TPT/tools")
sys.path.insert(0, "/opt/tpt/TPT/control-center")
import authweb as AW  # noqa: E402

SDB, BU, SU, WS = AW.SDB, AW.BU, AW.SU, AW.WS

for oid in sys.argv[1:]:
    b = dict(SDB.rows("SELECT * FROM builds WHERE id = ?", (oid,))[0])
    user = SU.get(b["user_id"]) or {}
    done = os.path.join(WS.project_root(user), "orders", oid + ".done.json")
    if not os.path.exists(done):
        sys.exit(f"{oid}: no done.json")
    ts = datetime.datetime.fromtimestamp(os.path.getmtime(done), datetime.timezone.utc).isoformat(timespec="seconds")
    SDB.execute("UPDATE builds SET ended_at = ? WHERE id = ?", (ts, oid))
    opath = os.path.join(WS.ensure(user)["data"], "orders.json")
    orders = json.load(open(opath, encoding="utf-8"))
    for o in orders:
        if o.get("id") == oid:
            o["hermes_finished"] = ts
    tmp = opath + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(orders, f, indent=1, ensure_ascii=False)
    os.replace(tmp, opath)
    print(oid, "->", ts)
