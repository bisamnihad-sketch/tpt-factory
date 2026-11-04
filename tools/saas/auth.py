"""Passwords, sessions, login throttling and the audit trail.

Passwords: bcrypt cost 12, never stored or logged in the clear.
Sessions: a random token goes in the cookie; only its sha256 is stored, so a
database leak cannot be replayed as a live session.
"""
from __future__ import annotations

import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt

from . import db

SESSION_IDLE = timedelta(days=7)       # a session dies after 7 days unused
SESSION_TOUCH = timedelta(hours=1)     # but we only rewrite last_seen hourly
LOCK_WINDOW = timedelta(minutes=15)
LOCK_AFTER = 5                         # failed logins per email inside the window
IP_LIMIT = 25                          # failed logins per address inside the window
BCRYPT_COST = 12

MIN_PASSWORD = 10
_FORBIDDEN = {"password", "password123", "12345678910", "letmein123",
              "qwertyuiop", "oakwonder", "tptcontrol"}


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def parse(ts: str) -> datetime:
    dt = datetime.fromisoformat(ts)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# ------------------------------------------------------------------ passwords
def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode("utf-8"), bcrypt.gensalt(rounds=BCRYPT_COST)).decode()


def verify_password(pw: str, hashed: str) -> bool:
    if not pw or not hashed:
        return False
    try:
        return bcrypt.checkpw(pw.encode("utf-8"), hashed.encode())
    except (ValueError, TypeError):
        return False


def password_problems(pw: str) -> list[str]:
    """Plain-language reasons a password is not good enough; empty means fine."""
    out = []
    pw = pw or ""
    if len(pw) < MIN_PASSWORD:
        out.append("at least %d characters" % MIN_PASSWORD)
    if pw.lower() in _FORBIDDEN:
        out.append("something other than a common password")
    if pw and pw.lower() == pw and not re.search(r"[^a-zA-Z]", pw):
        out.append("a capital letter or a number")
    return out


# ------------------------------------------------------------------- sessions
def _token_hash(token: str) -> str:
    return hashlib.sha256((token or "").encode()).hexdigest()


def create_session(user_id: str, user_agent: str = "", ip: str = "") -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    t = now()
    expires = iso(t + SESSION_IDLE)
    db.execute(
        "INSERT INTO sessions(token_hash, user_id, created_at, last_seen, expires_at,"
        " user_agent, ip) VALUES(?,?,?,?,?,?,?)",
        (_token_hash(token), user_id, iso(t), iso(t), expires, (user_agent or "")[:250], (ip or "")[:64]),
    )
    db.execute("DELETE FROM sessions WHERE expires_at < ?", (iso(t - timedelta(days=1)),))
    return token, expires


def session_row(token: str) -> dict | None:
    if not token:
        return None
    r = db.row("SELECT * FROM sessions WHERE token_hash = ?", (_token_hash(token),))
    if not r:
        return None
    if parse(r["expires_at"]) <= now():
        db.execute("DELETE FROM sessions WHERE token_hash = ?", (r["token_hash"],))
        return None
    # sliding expiry, but only write once an hour to keep the table quiet
    if now() - parse(r["last_seen"]) > SESSION_TOUCH:
        t = now()
        db.execute("UPDATE sessions SET last_seen = ?, expires_at = ? WHERE token_hash = ?",
                   (iso(t), iso(t + SESSION_IDLE), r["token_hash"]))
    return r


def revoke_session(token: str) -> None:
    if token:
        db.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))


def revoke_all(user_id: str, keep: str = "") -> None:
    if keep:
        db.execute("DELETE FROM sessions WHERE user_id = ? AND token_hash != ?",
                   (user_id, _token_hash(keep)))
    else:
        db.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))


# ----------------------------------------------------------------- throttling
def _failures(field: str, value: str, window: timedelta) -> tuple[int, str]:
    since = iso(now() - window)
    # a successful login resets the counter: only failures after the last login_ok count
    ok = db.row("SELECT MAX(id) id FROM audit_log WHERE action = 'login_ok' AND %s = ?" % field, (value,))
    after = (ok or {}).get("id") or 0
    got = db.rows("SELECT ts FROM audit_log WHERE action = 'login_failed' AND %s = ? AND ts >= ? AND id > ?"
                  " ORDER BY ts DESC" % field, (value, since, after))
    return len(got), (got[0]["ts"] if got else "")


def login_locked(email: str) -> tuple[bool, int]:
    """(locked, seconds_remaining) for this address."""
    email = (email or "").strip().lower()
    if not email:
        return False, 0
    n, last = _failures("target", email, LOCK_WINDOW)
    if n < LOCK_AFTER or not last:
        return False, 0
    left = int((parse(last) + LOCK_WINDOW - now()).total_seconds())
    return (left > 0), max(0, left)


def ip_locked(ip: str, limit: int = IP_LIMIT, minutes: int = 15) -> tuple[bool, int]:
    """(locked, seconds_remaining) for this address across every email."""
    ip = (ip or "").strip()
    if not ip:
        return False, 0
    window = timedelta(minutes=minutes)
    n, last = _failures("ip", ip, window)
    if n < limit or not last:
        return False, 0
    left = int((parse(last) + window - now()).total_seconds())
    return (left > 0), max(0, left)


def record_login(email: str, ok: bool, user_id: str | None, ip: str = "") -> None:
    audit("login_ok" if ok else "login_failed", user_id, (email or "").lower(),
          "", ip)


def audit(action: str, actor_id: str | None, target: str = "", detail: str = "", ip: str = "") -> None:
    db.execute("INSERT INTO audit_log(ts, actor_id, target, action, detail, ip) VALUES(?,?,?,?,?,?)",
               (iso(now()), actor_id, (target or "")[:200], action, (detail or "")[:500], (ip or "")[:64]))
