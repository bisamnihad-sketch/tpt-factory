#!/usr/bin/env python3
"""Repair usage.started so it matches the builds that actually shipped.

Why this exists: until 2026-11-15 every counter move went to today(), so a
refund for a build charged on an earlier day decremented a row that never had
the charge. MAX(0, ...) then swallowed it. The result is a seller who shipped
products that were never billed — invisible unless something compares the
counter to the products on disk, which is what the Catalogue tab does.

The rule this restores: one charged product per build that reached a shippable
state. A build that was refused, cancelled or failed is refunded by policy, so
it counts zero. "Shippable" is status done, building or queued.

Only days strictly BEFORE today are touched. Today's row is live quota and must
never be rewritten underneath a running build.

    python3 tools/saas/repair_usage_days.py            # dry run
    python3 tools/saas/repair_usage_days.py --apply
"""
from __future__ import annotations

import os
import sys
from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from saas import db, limits as LIM  # noqa: E402

TZ = ZoneInfo("Africa/Casablanca")
CHARGEABLE = ("done", "building", "queued")


def main(apply: bool) -> int:
    db.init()
    today = LIM.today_key()
    users = {r["id"]: r for r in db.rows("SELECT id, email FROM users")}

    truth: dict = defaultdict(int)
    for b in db.rows("SELECT id, user_id, status, created_at FROM builds"):
        if b["status"] not in CHARGEABLE:
            continue
        # the day the build was charged == the day its row was created
        day = LIM.charge_day(b)
        truth[(b["user_id"], day)] += 1

    stored = {(r["user_id"], r["day"]): int(r["started"] or 0)
              for r in db.rows("SELECT user_id, day, started FROM usage")}

    fixes = []
    for key in sorted(set(truth) | set(stored), key=lambda k: (users.get(k[0], {}).get("email", ""), k[1])):
        uid, day = key
        if day >= today:
            continue                      # live quota: never rewrite today or the future
        want, have = truth.get(key, 0), stored.get(key, 0)
        if want != have:
            fixes.append((uid, day, have, want))

    if not fixes:
        print("no drift before %s — nothing to repair" % today)
        return 0

    print("%-40s %-12s %5s %6s %6s" % ("account", "day", "have", "want", "delta"))
    for uid, day, have, want in fixes:
        print("%-40s %-12s %5d %6d %+6d" % (
            (users.get(uid, {}).get("email") or uid)[:38], day, have, want, want - have))

    if not apply:
        print("\ndry run — re-run with --apply to write %d row(s)" % len(fixes))
        return 0

    for uid, day, have, want in fixes:
        db.execute("INSERT INTO usage(user_id, day, started, finished, failed) VALUES(?,?,?,0,0)"
                   " ON CONFLICT(user_id, day) DO UPDATE SET started = excluded.started",
                   (uid, day, want))
        db.execute("INSERT INTO audit_log(ts, actor_id, target, action, detail, ip)"
                   " VALUES(?,?,?,?,?,?)",
                   (datetime.now().astimezone().isoformat(timespec="seconds"), None, uid,
                    "usage_day_repaired", "%s started %d -> %d" % (day, have, want), ""))
    print("\nrepaired %d row(s)" % len(fixes))
    return 0


if __name__ == "__main__":
    sys.exit(main("--apply" in sys.argv))
