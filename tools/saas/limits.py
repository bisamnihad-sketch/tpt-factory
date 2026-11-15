"""Daily product quotas, counted in the owner's timezone (Africa/Casablanca).

The counter moves when a build is *enqueued*, so a failed build still counts
against the day; a cancelled or interrupted one is refunded.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import db

TZ = ZoneInfo("Africa/Casablanca")


def today_key() -> str:
    return datetime.now(TZ).date().isoformat()


def next_reset_iso() -> str:
    """When today's quota resets (midnight Casablanca), as an ISO timestamp."""
    now = datetime.now(TZ)
    nxt = datetime.combine(now.date() + timedelta(days=1), datetime.min.time(), tzinfo=TZ)
    return nxt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _day_row(user_id: str, day: str | None = None) -> dict:
    d = day or today_key()
    r = db.row("SELECT * FROM usage WHERE user_id = ? AND day = ?", (user_id, d))
    if not r:
        db.execute("INSERT INTO usage(user_id, day, started, finished, failed) VALUES(?,?,0,0,0)"
                   " ON CONFLICT(user_id, day) DO NOTHING", (user_id, d))
        r = db.row("SELECT * FROM usage WHERE user_id = ? AND day = ?", (user_id, d)) or \
            {"user_id": user_id, "day": d, "started": 0, "finished": 0, "failed": 0}
    return r


def used_today(user_id: str) -> int:
    return int(_day_row(user_id)["started"])


def used_total(user_id: str) -> int:
    r = db.row("SELECT COALESCE(SUM(started), 0) n FROM usage WHERE user_id = ?", (user_id,))
    return int((r or {}).get("n") or 0)


def _bump(user_id: str, key: str, n: int = 1, day: str | None = None) -> None:
    """Move one counter by n on one day.

    `day` is the day the charge happened, which is NOT always today: a build
    enqueued at 23:50 and refunded at 00:10 must give the product back to the day
    that paid for it. Defaulting to today() and clamping at zero silently moved
    the charge onto a day that never had it, so the refund evaporated and the
    seller kept a free product.
    """
    d = day or today_key()
    db.execute("INSERT INTO usage(user_id, day, started, finished, failed) VALUES(?,?,0,0,0)"
               " ON CONFLICT(user_id, day) DO NOTHING", (user_id, d))
    db.execute("UPDATE usage SET %s = MAX(0, %s + ?) WHERE user_id = ? AND day = ?" % (key, key),
               (n, user_id, d))


def add_started(user_id: str, n: int = 1, day: str | None = None) -> None:
    _bump(user_id, "started", n, day)


def add_finished(user_id: str, n: int = 1, day: str | None = None) -> None:
    _bump(user_id, "finished", n, day)


def add_failed(user_id: str, n: int = 1, day: str | None = None) -> None:
    _bump(user_id, "failed", n, day)


def refund(user_id: str, n: int = 1, day: str | None = None) -> None:
    """Give a counted product back (cancel, interrupted build, admin correction).

    Always pass the day the build was charged, or the refund lands on today and
    the original day keeps a charge for a product that was never delivered.
    """
    _bump(user_id, "started", -abs(int(n or 1)), day)


def charge_day(build: dict) -> str:
    """The day a build was charged, in the owner's timezone.

    Enqueue charges at the moment the row is created, so that date is the truth.
    """
    ts = (build or {}).get("created_at") or ""
    if not ts:
        return today_key()
    try:
        d = datetime.fromisoformat(ts)
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d.astimezone(TZ).date().isoformat()
    except Exception:
        return today_key()


def try_start(user: dict, day: str | None = None) -> tuple[bool, str]:
    """Reserve one product for today in ONE statement.

    check() + add_started() is a check-then-act pair: two threads both read
    started < limit and both get through. The conditional UPDATE makes the
    test and the increment the same atomic step.

    `day` lets enqueue charge the exact day it is about to stamp on the build
    row, so a build that lands a millisecond after midnight is charged to the
    day its row records.
    """
    uid = (user or {}).get("id") or ""
    if not uid:
        return False, "no account"
    day = day or today_key()
    db.execute("INSERT INTO usage(user_id, day, started, finished, failed) VALUES(?,?,0,0,0)"
               " ON CONFLICT(user_id, day) DO NOTHING", (uid, day))
    limit = limit_of(user)
    if limit < 0:
        db.execute("UPDATE usage SET started = started + 1 WHERE user_id = ? AND day = ?", (uid, day))
        return True, ""
    changed = db.execute("UPDATE usage SET started = started + 1"
                         " WHERE user_id = ? AND day = ? AND started < ?", (uid, day, limit))
    if changed:
        return True, ""
    noun = "product" if limit == 1 else "products"
    return False, ("You have used all %d %s for today. The limit resets at midnight "
                   "(Casablanca time)." % (limit, noun))


def limit_of(user: dict) -> int:
    return int((user or {}).get("daily_limit", 2))


def check(user: dict) -> tuple[bool, str]:
    """(allowed, message). The message is what a seller sees, word for word."""
    limit = limit_of(user)
    if limit < 0:
        return True, ""
    used = used_today(user["id"])
    if used >= limit:
        noun = "product" if limit == 1 else "products"
        return False, ("You have used all %d %s for today. The limit resets at midnight "
                       "(Casablanca time)." % (limit, noun))
    return True, ""
