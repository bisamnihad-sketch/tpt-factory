"""The build queue.

One row per order in SQLite, so queued work survives a restart. A single worker
in the server drains it: at most `max_concurrent` builds, a global daily cap, and
a per-build time cap that kills the process group.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import threading
import time
from datetime import datetime, timezone

from . import db, limits as LIM

BUILD_LOCK = threading.RLock()

DEFAULTS = {
    "max_concurrent_builds": 2,
    "max_daily_products": 20,
    "build_timeout_min": 90,
    "owner_unlimited": 1,
}
STATUSES = ("queued", "building", "paused", "done", "failed", "stopped")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def settings() -> dict:
    def get(k):
        v = db.setting(k)
        try:
            return int(v) if v is not None else int(DEFAULTS[k])
        except (TypeError, ValueError):
            return int(DEFAULTS[k])
    return {
        "max_concurrent": max(1, get("max_concurrent_builds")),
        "daily_cap": max(1, get("max_daily_products")),
        "timeout_min": max(1, get("build_timeout_min")),
        "owner_unlimited": get("owner_unlimited"),
    }


def seed_settings() -> None:
    for k, v in DEFAULTS.items():
        if db.setting(k) is None:
            db.set_setting(k, v)


def _row(oid: str) -> dict | None:
    return db.row("SELECT * FROM builds WHERE id = ?", (oid,))


def get(oid: str) -> dict | None:
    b = _row(oid)
    if not b:
        return None
    out = {"id": b["id"], "status": b["status"], "error": b["error"] or "",
           "pid": b["pid"], "user_id": b["user_id"], "created_at": b["created_at"],
           "started_at": b["started_at"], "paused_at": b.get("paused_at"), "ended_at": b["ended_at"]}
    if b["status"] == "queued":
        out["position"] = position(oid)
    return out


def position(oid: str) -> int:
    """1 = next in line."""
    b = _row(oid)
    if not b or b["status"] != "queued":
        return 0
    r = db.row("SELECT COUNT(*) n FROM builds WHERE status = 'queued' AND created_at <= ?",
               (b["created_at"],))
    return int((r or {}).get("n") or 1)


def running() -> list[dict]:
    return db.rows("SELECT * FROM builds WHERE status = 'building' ORDER BY created_at")


def capacity() -> dict:
    """Aggregate build-slot counts only: safe to show every signed-in seller.

    Never includes order ids, titles, or which account owns a build.
    """
    mx = int(settings()["max_concurrent"])
    running_n = len(running())
    q = db.row("SELECT COUNT(*) n FROM builds WHERE status = 'queued'") or {}
    return {
        "running_builds": running_n,
        "max_concurrent": mx,
        "queued_builds": int(q.get("n") or 0),
        "slots_full": running_n >= mx,
    }


BATCH_GAP_S = 600  # ponytail: fixed 10 min; per-batch gap if he asks


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _parse_ts(s) -> datetime | None:
    if not s:
        return None
    try:
        return _aware(datetime.fromisoformat(s))
    except Exception:
        return None


def _batch_sibling(bid: str, seq: int) -> dict | None:
    # ponytail: full scan; the builds table stays small
    for r in db.rows("SELECT id, status, started_at, order_json FROM builds"):
        o = _order_of(r)
        raw = o.get("batch_seq")
        if raw is None:
            continue
        try:
            n = int(raw)
        except (TypeError, ValueError):
            continue
        if str(o.get("batch_id") or "") == bid and n == seq:
            return r
    return None


def batch_held(row: dict, now: datetime | None = None) -> bool:
    """A later batch sibling waits 10 min after the previous one started.

    A sibling that already ended without ever starting does not freeze the rest.
    Held rows are skipped so another account can take a free slot.
    """
    order = _order_of(row)
    bid = str(order.get("batch_id") or "")
    try:
        seq = int(order.get("batch_seq") or 0)
    except (TypeError, ValueError):
        return False
    if not bid or seq < 1:
        return False
    now = _aware(now or datetime.now(timezone.utc))
    prev = _batch_sibling(bid, seq - 1)
    if not prev or not prev.get("started_at"):
        if prev and prev.get("status") in ("failed", "stopped", "done"):
            return False
        return True
    started = _parse_ts(prev["started_at"])
    if not started:
        return True
    return (now - started).total_seconds() < BATCH_GAP_S


def next_queued(now: datetime | None = None) -> dict | None:
    rows = db.rows("SELECT * FROM builds WHERE status = 'queued' ORDER BY created_at")
    now = _aware(now or datetime.now(timezone.utc))
    for r in rows:
        if batch_held(r, now):
            continue
        r["order"] = _order_of(r)
        return r
    return None


def _order_of(b: dict) -> dict:
    try:
        return json.loads(b.get("order_json") or "{}")
    except Exception:
        return {}


def started_today_global() -> int:
    r = db.row("SELECT COALESCE(SUM(started), 0) n FROM usage WHERE day = ?", (LIM.today_key(),))
    return int((r or {}).get("n") or 0)


def dispatched_today_global() -> int:
    """Builds dispatched today (building or finished), excluding still-queued rows."""
    today = LIM.today_key()
    rows = db.rows(
        "SELECT status, created_at, started_at FROM builds"
        " WHERE status IN ('building', 'done')"
    )
    n = 0
    for r in rows:
        if LIM.charge_day({"created_at": r.get("started_at") or r.get("created_at")}) == today:
            n += 1
    return n


def mark(oid: str, **fields) -> None:
    if not fields:
        return
    sets = ", ".join("%s = ?" % k for k in fields)
    db.execute("UPDATE builds SET %s WHERE id = ?" % sets, tuple(fields.values()) + (oid,))


def enqueue(user: dict, order: dict, kind: str = "build", limit_check=None) -> tuple[int, dict]:
    """Add a build to the queue. Returns (http_code, payload)."""
    oid = (order or {}).get("id") or ""
    if not oid:
        return 400, {"error": "order id required"}
    with BUILD_LOCK:
        now = _now()
        cday = LIM.charge_day({"created_at": now})   # one day for the row AND the charge
        have = _row(oid)
        # an id that belongs to another account must never be re-queued under this one
        if have and have.get("user_id") and have["user_id"] != (user or {}).get("id"):
            return 409, {"error": "this order id is already in use"}
        if have and have["status"] in ("queued", "building"):
            return 409, {"error": "this order is already %s" % have["status"],
                         "build": get(oid)}
        st = settings()
        is_owner = bool(user) and user.get("role") == "owner"
        if not (is_owner and st["owner_unlimited"]) and started_today_global() >= st["daily_cap"]:
            return 429, {"error": "Studio daily build capacity (%d) reached. Please try again tomorrow." % st["daily_cap"]}
        if limit_check:
            allowed, msg = limit_check(user)
            if not allowed:
                return 429, {"error": msg}
            LIM.add_started(user["id"], day=cday)
        else:
            allowed, msg = LIM.try_start(user, day=cday)   # atomic: check and charge together
            if not allowed:
                return 429, {"error": msg}
        if have:
            db.execute("UPDATE builds SET status = 'queued', created_at = ?, started_at = NULL,"
                       " paused_at = NULL, ended_at = NULL, error = '', pid = NULL, order_json = ?, kind = ?"
                       " WHERE id = ?", (now, json.dumps(order), kind, oid))
        else:
            db.execute("INSERT INTO builds(id, user_id, kind, order_json, status, created_at)"
                       " VALUES(?,?,?,?, 'queued', ?)",
                       (oid, user["id"], kind, json.dumps(order), now))
        out = {"ok": True, "queued": True, "position": position(oid), "build": get(oid)}
        out.update(capacity())
        return 200, out


def _pid_is_hermes(pid: int) -> bool:
    """Verify the PID still exists and belongs to a build runner (oakwonder.build / tools/ow / hermes)."""
    if not pid:
        return False
    try:
        os.kill(int(pid), 0)
    except OSError:
        return False
    try:
        out = subprocess.run(
            ["ps", "-p", str(int(pid)), "-o", "command="],
            capture_output=True, text=True, timeout=5,
        ).stdout
        return ("hermes" in out) or ("oakwonder.build" in out) or ("tools/ow" in out)
    except FileNotFoundError:
        return True
    except Exception:
        return False


def _signal_group(pid: int, sig: int) -> None:
    try:
        os.killpg(int(pid), sig)
    except Exception:
        try:
            os.kill(int(pid), sig)
        except Exception:
            pass


def pause(oid: str, user: dict | None = None) -> tuple[int, dict]:
    """Pause a queued build (held out of queue) or a running build (SIGSTOP process group)."""
    pid = None
    with BUILD_LOCK:
        b = _row(oid)
        if not b:
            return 404, {"error": "no such build"}
        if user is not None and user.get("role") != "owner" and b.get("user_id") != user.get("id"):
            return 403, {"error": "not your build"}
        now = _now()
        if b["status"] == "queued":
            mark(oid, status="paused", paused_at=now)
            return 200, {"ok": True, "paused": True, "mode": "queued", "build": get(oid)}
        if b["status"] == "building":
            pid = b.get("pid")
            mark(oid, status="paused", paused_at=now)
            if pid and _pid_is_hermes(pid):
                _signal_group(int(pid), signal.SIGSTOP)
            return 200, {"ok": True, "paused": True, "mode": "building", "build": get(oid)}
        return 409, {"error": "cannot pause a build that is %s" % b["status"], "build": get(oid)}


def resume(oid: str, user: dict | None = None) -> tuple[int, dict]:
    """Resume a paused build (SIGCONT + timeout credit, or re-queue if it had not started)."""
    with BUILD_LOCK:
        b = _row(oid)
        if not b:
            return 404, {"error": "no such build"}
        if user is not None and user.get("role") != "owner" and b.get("user_id") != user.get("id"):
            return 403, {"error": "not your build"}
        if b["status"] != "paused":
            return 409, {"error": "this build is not paused (status: %s)" % b["status"], "build": get(oid)}
        pid = b.get("pid")
        if pid and _pid_is_hermes(pid):
            now_dt = datetime.now(timezone.utc)
            st_dt = _parse_ts(b.get("started_at"))
            ps_dt = _parse_ts(b.get("paused_at"))
            new_started = b.get("started_at")
            if st_dt and ps_dt:
                from datetime import timedelta
                delta_s = max(0.0, (now_dt - ps_dt).total_seconds())
                new_started = (st_dt + timedelta(seconds=delta_s)).isoformat(timespec="seconds")
            _signal_group(int(pid), signal.SIGCONT)
            mark(oid, status="building", paused_at=None, started_at=new_started)
            return 200, {"ok": True, "resumed": True, "mode": "building", "build": get(oid)}
        mark(oid, status="queued", paused_at=None, pid=None)
        return 200, {"ok": True, "resumed": True, "mode": "queued", "build": get(oid)}


def stop(oid: str, user: dict | None = None) -> tuple[int, dict]:
    """Cancel a queued build or kill a running/paused one; refund the quota either way."""
    pid = None
    was_paused = False
    with BUILD_LOCK:
        b = _row(oid)
        if not b:
            return 404, {"error": "no such build"}
        if user is not None and user.get("role") != "owner" and b.get("user_id") != user.get("id"):
            return 403, {"error": "not your build"}
        if b["status"] == "queued":
            mark(oid, status="stopped", paused_at=None, ended_at=_now(), error="cancelled before it started")
            LIM.refund(b["user_id"], day=LIM.charge_day(b))
            return 200, {"ok": True, "stopped": True, "build": get(oid)}
        if b["status"] in ("building", "paused"):
            was_paused = (b["status"] == "paused")
            # Mark stopped and refund BEFORE signalling/sleeping so build_tick cannot
            # observe the dead PID during the grace period and issue a second refund.
            mark(oid, status="stopped", paused_at=None, ended_at=_now(), error="stopped by the owner")
            LIM.refund(b["user_id"], day=LIM.charge_day(b))
            pid = b.get("pid")
        else:
            return 409, {"error": "this build is already %s" % b["status"], "build": get(oid)}

    if pid and _pid_is_hermes(pid):
        if was_paused:
            _signal_group(int(pid), signal.SIGCONT)
        for sig in (signal.SIGTERM, signal.SIGKILL):
            if not _pid_is_hermes(pid):
                break
            _signal_group(int(pid), sig)
            if sig == signal.SIGTERM:
                time.sleep(0.8)
    return 200, {"ok": True, "stopped": True, "build": get(oid)}


def delete(oid: str, user: dict | None = None) -> tuple[int, dict]:
    """Stop if active/paused/queued, then remove the build row from SQLite."""
    with BUILD_LOCK:
        b = _row(oid)
        if not b:
            return 404, {"error": "no such build"}
        if user is not None and user.get("role") != "owner" and b.get("user_id") != user.get("id"):
            return 403, {"error": "not your build"}
        active = b["status"] in ("queued", "building", "paused")
    if active:
        stop(oid, user)
    with BUILD_LOCK:
        b2 = _row(oid)
        if not b2:
            return 404, {"error": "no such build"}
        db.execute("DELETE FROM builds WHERE id = ?", (oid,))
        return 200, {"ok": True, "deleted": True, "id": oid, "user_id": b2["user_id"]}
