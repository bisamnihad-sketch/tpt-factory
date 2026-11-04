"""Account records: create, edit, disable, soft delete.

Every write here is the *only* place a password is hashed, and none of it ever
returns a hash to a caller that renders HTML.
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone

from . import auth, db

EMAIL_RX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")

EDITABLE = ("store_name", "tpt_url", "notes", "status", "role", "daily_limit",
            "must_change_password", "drive_folder_name", "drive_email",
            "drive_folder_id", "drive_permission")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _clean_email(email: str) -> str:
    e = (email or "").strip().lower()
    if not EMAIL_RX.match(e) or len(e) > 180:
        raise ValueError("that does not look like an email address")
    return e


def by_email(email: str) -> dict | None:
    try:
        e = _clean_email(email)
    except ValueError:
        return None
    return db.row("SELECT * FROM users WHERE email = ?", (e,))


def get(uid: str) -> dict | None:
    if not uid:
        return None
    return db.row("SELECT * FROM users WHERE id = ?", (uid,))


def owner() -> dict | None:
    return db.row("SELECT * FROM users WHERE role = 'owner' AND deleted_at IS NULL"
                  " ORDER BY created_at LIMIT 1")


def list_all() -> list[dict]:
    return db.rows("SELECT * FROM users ORDER BY deleted_at IS NOT NULL, created_at")


def create(email: str, password: str, actor: str | None = None, ip: str = "",
           role: str = "user", store_name: str = "", tpt_url: str = "",
           daily_limit: int = 2, notes: str = "", must_change_password: bool = True,
           drive_folder_name: str = "", drive_email: str = "",
           drive_permission: str = "viewer") -> dict:
    e = _clean_email(email)
    if by_email(e):
        raise ValueError("an account already exists for that email")
    problems = auth.password_problems(password)
    if problems:
        raise ValueError("password needs " + ", ".join(problems))
    if role not in ("user", "owner"):
        role = "user"
    uid = uuid.uuid4().hex[:32]
    t = _now()
    db.execute(
        "INSERT INTO users(id, email, password_hash, role, status, store_name, tpt_url,"
        " daily_limit, must_change_password, notes, drive_folder_name, drive_email,"
        " drive_permission, created_at, updated_at)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (uid, e, auth.hash_password(password), role, "active", store_name.strip(),
         tpt_url.strip(), int(daily_limit), 1 if must_change_password else 0,
         notes.strip(), (drive_folder_name or store_name).strip(), drive_email.strip().lower(),
         drive_permission or "viewer", t, t),
    )
    db.execute("INSERT INTO usage(user_id, day, started, finished, failed) VALUES(?,?,0,0,0)"
               " ON CONFLICT(user_id, day) DO NOTHING",
               (uid, _day()))
    if actor:
        auth.audit("user_created", actor, e, "role=%s limit=%s" % (role, daily_limit), ip)
    return get(uid)


def _day() -> str:
    from .limits import today_key
    return today_key()


def update(uid: str, actor: str | None = None, ip: str = "", **fields) -> dict:
    u = get(uid)
    if not u:
        raise ValueError("no such account")
    sets, args = [], []
    for k, v in fields.items():
        if k not in EDITABLE:
            continue
        if k == "daily_limit":
            v = int(v)
        if k == "must_change_password":
            v = 1 if v else 0
        if k == "role" and v not in ("user", "owner"):
            continue
        if k == "status" and v not in ("active", "disabled"):
            continue
        if k in ("store_name", "tpt_url", "notes", "drive_folder_name", "drive_email", "drive_permission"):
            v = str(v or "").strip()
        sets.append("%s = ?" % k)
        args.append(v)
    if not sets:
        return u
    sets.append("updated_at = ?")
    args.append(_now())
    args.append(uid)
    db.execute("UPDATE users SET %s WHERE id = ?" % ", ".join(sets), tuple(args))
    if actor:
        auth.audit("user_updated", actor, u["email"], ", ".join(sorted(fields)), ip)
    return get(uid)


def set_password(uid: str, password: str, actor: str | None = None, ip: str = "",
                 must_change: bool = False, revoke: bool = True) -> None:
    u = get(uid)
    if not u:
        raise ValueError("no such account")
    problems = auth.password_problems(password)
    if problems:
        raise ValueError("password needs " + ", ".join(problems))
    db.execute("UPDATE users SET password_hash = ?, must_change_password = ?, updated_at = ?"
               " WHERE id = ?",
               (auth.hash_password(password), 1 if must_change else 0, _now(), uid))
    if revoke:
        auth.revoke_all(uid)
    if actor:
        auth.audit("password_set", actor, u["email"], "", ip)


def disable(uid: str, actor: str | None = None, ip: str = "", disabled: bool = True) -> dict:
    u = update(uid, actor=actor, ip=ip, status="disabled" if disabled else "active")
    if disabled:
        auth.revoke_all(uid)
    return u


def soft_delete(uid: str, actor: str | None = None, ip: str = "") -> None:
    u = get(uid)
    if not u:
        raise ValueError("no such account")
    if u.get("role") == "owner":
        raise ValueError("the owner account cannot be deleted")
    db.execute("UPDATE users SET deleted_at = ?, status = 'disabled', updated_at = ? WHERE id = ?",
               (_now(), _now(), uid))
    auth.revoke_all(uid)
    if actor:
        auth.audit("user_deleted", actor, u["email"], "", ip)
