"""Daily product quotas, counted in the owner's timezone (Africa/Casablanca).

The counter moves when a build is *enqueued*, so a failed build still counts
against the day; a cancelled or interrupted one is refunded.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import db, plans

TZ = ZoneInfo("Africa/Casablanca")


def today_key() -> str:
    return datetime.now(TZ).date().isoformat()


def next_reset_iso() -> str:
    """When today's quota resets (midnight Casablanca), as an ISO timestamp."""
    now = datetime.now(TZ)
    nxt = datetime.combine(now.date() + timedelta(days=1), datetime.min.time(), tzinfo=TZ)
    return nxt.astimezone(timezone.utc).isoformat(timespec="seconds")


def month_key(day: str | None = None) -> str:
    return (day or today_key())[:7]


def next_month_reset_iso() -> str:
    """When this month's quota resets (1st of next month midnight Casablanca)."""
    now = datetime.now(TZ)
    if now.month == 12:
        nxt = datetime(now.year + 1, 1, 1, 0, 0, tzinfo=TZ)
    else:
        nxt = datetime(now.year, now.month + 1, 1, 0, 0, tzinfo=TZ)
    return nxt.astimezone(timezone.utc).isoformat(timespec="seconds")


def used_month(user_id: str, month: str | None = None) -> int:
    m = month or month_key()
    r = db.row("SELECT COALESCE(SUM(started), 0) n FROM usage WHERE user_id = ? AND day LIKE ?",
               (user_id, m + "-%"))
    return int((r or {}).get("n") or 0)


def monthly_limit_of(user: dict) -> int:
    if (user or {}).get("monthly_limit") is not None:
        return int(user["monthly_limit"])
    return int(plans.effective_limits(user)["monthly_limit"])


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
    """Reserve one product for today atomically under db.LOCK (daily + monthly + bonus credits)."""
    uid = (user or {}).get("id") or ""
    if not uid:
        return False, "no account"
    day = day or today_key()
    with db.LOCK:
        db.execute("INSERT INTO usage(user_id, day, started, finished, failed) VALUES(?,?,0,0,0)"
                   " ON CONFLICT(user_id, day) DO NOTHING", (uid, day))
        u_row = db.row("SELECT daily_limit, monthly_limit, bonus_credits, plan, role FROM users WHERE id = ?", (uid,))
        merged = dict(u_row or {})
        merged.update({k: v for k, v in (user or {}).items() if v is not None})
        dlim = limit_of(merged)
        mlim = monthly_limit_of(merged)
        used_d = int((db.row("SELECT started FROM usage WHERE user_id = ? AND day = ?", (uid, day)) or {}).get("started") or 0)
        used_m = used_month(uid, month_key(day))
        over_daily = dlim >= 0 and used_d >= dlim
        over_monthly = mlim >= 0 and used_m >= mlim
        if not over_daily and not over_monthly:
            db.execute("UPDATE usage SET started = started + 1 WHERE user_id = ? AND day = ?", (uid, day))
            return True, ""
        bonus = int((u_row or {}).get("bonus_credits") if u_row and u_row.get("bonus_credits") is not None else (user or {}).get("bonus_credits") or 0)
        if bonus > 0:
            changed = db.execute("UPDATE users SET bonus_credits = bonus_credits - 1"
                                 " WHERE id = ? AND bonus_credits > 0", (uid,))
            if changed:
                db.execute("UPDATE usage SET started = started + 1 WHERE user_id = ? AND day = ?", (uid, day))
                return True, ""
    if over_monthly:
        noun = "product" if mlim == 1 else "products"
        return False, ("You have used all %d %s for this month. Monthly quota resets on the 1st "
                       "(Casablanca time)." % (mlim, noun))
    noun = "product" if dlim == 1 else "products"
    return False, ("You have used all %d %s for today. The limit resets at midnight "
                   "(Casablanca time)." % (dlim, noun))


def limit_of(user: dict) -> int:
    return int((user or {}).get("daily_limit", 2))


def quota_view(user: dict) -> dict:
    eff = plans.effective_limits(user)
    uid = (user or {}).get("id") or ""
    return {
        "plan": eff["plan"],
        "plan_label": eff["plan_label"],
        "daily_limit": eff["daily_limit"],
        "used_today": used_today(uid) if uid else 0,
        "monthly_limit": eff["monthly_limit"],
        "used_month": used_month(uid) if uid else 0,
        "bonus_credits": eff["bonus_credits"],
        "max_pages": eff["max_pages"],
        "max_batch": eff["max_batch"],
        "reset_at": next_reset_iso(),
        "month_reset_at": next_month_reset_iso(),
    }


def check(user: dict) -> tuple[bool, str]:
    """(allowed, message). The message is what a seller sees, word for word."""
    limit = limit_of(user)
    if limit >= 0 and used_today(user["id"]) >= limit:
        if int((user or {}).get("bonus_credits") or 0) > 0:
            return True, ""
        noun = "product" if limit == 1 else "products"
        return False, ("You have used all %d %s for today. The limit resets at midnight "
                       "(Casablanca time)." % (limit, noun))
    mlim = monthly_limit_of(user)
    if mlim >= 0 and used_month(user["id"]) >= mlim:
        if int((user or {}).get("bonus_credits") or 0) > 0:
            return True, ""
        noun = "product" if mlim == 1 else "products"
        return False, ("You have used all %d %s for this month. Monthly quota resets on the 1st "
                       "(Casablanca time)." % (mlim, noun))
    return True, ""
