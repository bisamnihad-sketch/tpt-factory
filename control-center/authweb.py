"""Glue between the HTTP handler and the SaaS modules.

Everything a route needs to know about "who is asking" lives here: the cookie,
the session lookup, the CSRF check and the login page. Routes never read a
workspace or a user id from the request.
"""
from __future__ import annotations

import os
import sys
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))

from saas import auth as SA          # noqa: E402
from saas import builds as BU        # noqa: E402
from saas import db as SDB           # noqa: E402
from saas import drive as DV         # noqa: E402
from saas import limits as LIM       # noqa: E402
from saas import users as SU         # noqa: E402
from saas import workspaces as WS    # noqa: E402

COOKIE = "tpt_session"
STATIC = os.path.join(HERE, "static")

# A session still holding the temporary password may only do these.
PASSWORD_CHANGE_ALLOWED = {("GET", "/api/auth/me"), ("POST", "/api/auth/password"),
                           ("POST", "/api/auth/logout")}


def password_change_required(handler, path: str = "") -> bool:
    """True when the request must be refused until the temporary password is replaced.

    The modal in static/app.js was the only thing enforcing this, so any script
    could talk to the API with a temp password still on the account. Pages and
    static files still load; only the API is closed.
    """
    p = (path or getattr(handler, "path", "") or "").split("?")[0]
    if not p.startswith("/api/"):
        return False
    if (getattr(handler, "command", "GET"), p) in PASSWORD_CHANGE_ALLOWED:
        return False
    u = session_user(handler)
    return bool(u and u.get("must_change_password"))


def enforce() -> bool:
    """Fail closed: only an explicit off-switch disables the login gate.

    An unset variable used to mean "no auth" and handed every request to the
    owner account. A missing setting must never publish the console.
    """
    return (os.environ.get("TPT_AUTH") or "").strip().lower() not in (
        "0", "off", "false", "no", "disabled", "off?")


def client_ip(handler) -> str:
    return (handler.headers.get("X-Real-IP") or handler.client_address[0] or "")[:64]


def is_https(handler) -> bool:
    proto = (handler.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip().lower()
    return proto == "https"


def cookie_token(handler) -> str:
    raw = handler.headers.get("Cookie") or ""
    for part in raw.split(";"):
        k, _, v = part.strip().partition("=")
        if k == COOKIE:
            return v.strip()
    return ""


def set_cookie(handler, token: str) -> dict:
    bits = ["%s=%s" % (COOKIE, token), "Path=/", "HttpOnly", "SameSite=Lax", "Max-Age=%d"
            % int(7 * 24 * 3600)]
    if is_https(handler):
        bits.append("Secure")
    return {"Set-Cookie": "; ".join(bits)}


def clear_cookie(handler) -> dict:
    bits = ["%s=" % COOKIE, "Path=/", "HttpOnly", "SameSite=Lax", "Max-Age=0"]
    if is_https(handler):
        bits.append("Secure")
    return {"Set-Cookie": "; ".join(bits)}


def session_user(handler) -> dict | None:
    if not enforce():
        return SU.owner()
    tok = cookie_token(handler)
    if not tok:
        return None
    row = SA.session_row(tok)
    if not row:
        return None
    u = SU.get(row["user_id"])
    if not u or u.get("status") != "active" or u.get("deleted_at"):
        return None
    return u


def public_user(u: dict) -> dict:
    """What the browser is allowed to know about an account."""
    return {
        "id": u["id"],
        "email": u["email"],
        "role": u["role"],
        "store_name": u.get("store_name") or "",
        "tpt_url": u.get("tpt_url") or "",
        "plan": u.get("plan") or "custom",
        "daily_limit": u.get("daily_limit", 2),
        "monthly_limit": u.get("monthly_limit", -1) if u.get("monthly_limit") is not None else -1,
        "bonus_credits": int(u.get("bonus_credits") or 0),
        "drive_folder_name": u.get("drive_folder_name") or "",
        "drive_email": u.get("drive_email") or "",
        "drive_permission": u.get("drive_permission") or "viewer",
        "must_change_password": bool(u.get("must_change_password")),
    }


def csrf_ok(handler) -> bool:
    """Same-origin writes only: the Origin (or Referer) must match this Host."""
    sfs = (handler.headers.get("Sec-Fetch-Site") or "").strip().lower()
    if sfs and sfs not in ("same-origin", "none"):
        return False
    origin = handler.headers.get("Origin") or ""
    if not origin:
        referer = handler.headers.get("Referer") or ""
        if not referer:
            return not is_https(handler)  # proxied HTTPS browsers must send Origin/Referer; local CLI/tests do not
        origin = referer.split("/")[0] + "//" + referer.split("/")[2] if "//" in referer else ""
    host = handler.headers.get("Host") or ""
    if not origin or not host:
        return False
    try:
        o = urllib.parse.urlsplit(origin)
    except ValueError:
        return False
    return (o.netloc or "").lower() == host.lower()


def redirect(handler, to: str) -> None:
    handler.send(302, b"", "text/plain", headers={"Location": to})


def login_html() -> bytes:
    with open(os.path.join(STATIC, "login.html"), "rb") as f:
        return f.read()


def audit(action: str, actor_id, target: str = "", detail: str = "", ip: str = "") -> None:
    SA.audit(action, actor_id, target, detail, ip)
