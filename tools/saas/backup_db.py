"""Nightly copy of the app database, kept for 14 days."""
from __future__ import annotations

import os
import sqlite3
import sys
from datetime import date

sys.path.insert(0, "/opt/tpt/TPT/tools")
from saas import db  # noqa: E402

DEST = "/opt/tpt/backups"
KEEP = 14


def main() -> int:
    os.makedirs(DEST, exist_ok=True)
    target = os.path.join(DEST, "app-%s.db" % date.today().isoformat())
    src = sqlite3.connect(db.DB_PATH)
    dst = sqlite3.connect(target)
    with dst:
        src.backup(dst)
    dst.close()
    src.close()
    os.chmod(target, 0o600)
    made = sorted(f for f in os.listdir(DEST) if f.startswith("app-") and f.endswith(".db"))
    for old in made[:-KEEP]:
        os.remove(os.path.join(DEST, old))
    print("backed up %s -> %s (%d kept)" % (db.DB_PATH, target, min(len(made), KEEP)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
