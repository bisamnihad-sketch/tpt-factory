"""Owner-only catalogue: what every seller has actually produced.

One place that answers "how many products per account, and which products?".
Reads each tenant's own workspace through the shared `products.scan`, so the
numbers here are the same numbers the seller sees on their Products tab — not a
second, drifting count kept somewhere else.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time

import products as PR
from saas import workspaces as WS

LOCK = threading.Lock()
_CACHE: dict = {"at": 0.0, "key": "", "data": None}
TTL = 20.0


def _orders(user: dict) -> list:
    """This tenant's order index, or [] when they have never ordered anything."""
    try:
        p = os.path.join(WS.for_user(user)["data"], "orders.json")
        with open(p, encoding="utf-8") as f:
            v = json.load(f)
        return v if isinstance(v, list) else []
    except Exception:
        return []


def _term_key(row: dict) -> str:
    """A stable "what is this product about" key, so two sellers building the
    same search term in the same grade show up as a duplicate."""
    rb = row.get("rebuild") or {}
    t = (rb.get("term") or row.get("title") or row.get("id") or "").lower()
    t = re.sub(r"\bno\s+prep\b", " ", t)
    t = re.sub(r"\b(printable|printables|packet|pack|bundle|activities|activity)\b", " ", t)
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    return " ".join(t.split())


def _scan_user(user: dict) -> list:
    """Products on disk for one tenant. Never creates a workspace just to count."""
    w = WS.for_user(user)
    if not os.path.isdir(w["products"]):
        return []
    try:
        return PR.scan(PR.Ctx(w["root"], w["data"]), _orders(user))
    except Exception:
        return []


def _thumb_of(rows: list) -> dict:
    return {r["id"]: r.get("thumb") for r in rows if r.get("thumb")}


def build(users: list, usage: dict, builds: dict, force: bool = False) -> dict:
    """users: user rows. usage: {uid: {started,finished,failed}}.
    builds: {uid: {done,failed,building,queued}}. Cached briefly — scanning 26
    PDFs for page counts is not free and the panel reloads on every open."""
    key = "|".join(sorted(u["id"] + str(u.get("updated_at") or "") for u in users))
    now = time.time()
    with LOCK:
        if not force and _CACHE["data"] and _CACHE["key"] == key and now - _CACHE["at"] < TTL:
            return _CACHE["data"]

    out_users, all_rows = [], []
    for u in users:
        rows = _scan_user(u)
        u_use = usage.get(u["id"]) or {}
        u_bld = builds.get(u["id"]) or {}
        products = []
        for r in rows:
            w = WS.for_user(u)
            folder = os.path.join(w["products"], r["id"])
            pdf = r.get("pdf")
            size = None
            if pdf:
                try:
                    size = os.path.getsize(os.path.join(folder, pdf))
                except OSError:
                    size = None
            item = {
                "uid": u["id"],
                "slug": r["id"],
                "title": r.get("title") or r["id"],
                "grades": r.get("grades") or [],
                "pages": r.get("pages"),
                "activities": r.get("activities"),
                "status": r.get("status"),
                "built": r.get("built"),
                "qa_passed": r.get("qa_passed"),
                "marketing_missing": r.get("marketing_missing") or [],
                "thumb": r.get("thumb"),
                "pdf": pdf,
                "pdf_mb": round(size / 1048576.0, 1) if size else None,
                "delivered": bool((PR._drive_state(folder) or {}).get("status") == "done"),
                "term_key": _term_key(r),
            }
            products.append(item)
        products.sort(key=lambda x: str(x.get("built") or ""), reverse=True)
        all_rows.extend(products)
        out_users.append({
            "uid": u["id"],
            "email": u.get("email") or "",
            "store_name": u.get("store_name") or "",
            "role": u.get("role") or "user",
            "status": u.get("status") or "active",
            "deleted": bool(u.get("deleted_at")),
            "daily_limit": u.get("daily_limit"),
            "last_login": u.get("last_login"),
            "created_at": u.get("created_at"),
            "products": len(products),
            "with_pdf": sum(1 for p in products if p["pdf"]),
            "delivered": sum(1 for p in products if p["delivered"]),
            "builds_done": int(u_bld.get("done") or 0),
            "builds_failed": int(u_bld.get("failed") or 0),
            "building": int(u_bld.get("building") or 0),
            "queued": int(u_bld.get("queued") or 0),
            "billed": int(u_use.get("started") or 0),
            "unbilled": max(0, len(products) - int(u_use.get("started") or 0)),
            "last_built": max((str(p.get("built") or "") for p in products), default=""),
            "items": products,
        })

    # Same term + same grade under two different accounts: they are competing
    # with each other (and with the studio) for the same buyer.
    dupes: dict = {}
    for p in all_rows:
        g_clean = sorted(str(g) for g in (p.get("grades") or []) if g and not isinstance(g, bool))
        k = (p["term_key"], ",".join(g_clean))
        dupes.setdefault(k, []).append(p)
    overlap = []
    for (term, grades), items in dupes.items():
        sellers = sorted({i["uid"] for i in items})
        if len(sellers) > 1 and term:
            overlap.append({
                "term": term,
                "grades": [g for g in grades.split(",") if g],
                "sellers": [next((u["email"] for u in out_users if u["uid"] == s), s) for s in sellers],
                "products": [{"slug": i["slug"], "title": i["title"],
                              "seller": next((u["email"] for u in out_users if u["uid"] == i["uid"]), "")}
                             for i in items],
            })
    overlap.sort(key=lambda x: -len(x["sellers"]))

    data = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "users": out_users,
        "totals": {
            "accounts": len(out_users),
            "sellers": sum(1 for u in out_users if u["role"] != "owner" and not u["deleted"]),
            "products": len(all_rows),
            "with_pdf": sum(1 for p in all_rows if p["pdf"]),
            "delivered": sum(1 for p in all_rows if p["delivered"]),
            "billed": sum(int((usage.get(u["id"]) or {}).get("started") or 0) for u in users),
        },
        "overlap": overlap,
    }
    with LOCK:
        _CACHE.update({"at": now, "key": key, "data": data})
    return data


def user_by_id(users: list, uid: str) -> dict | None:
    return next((u for u in users if u["id"] == uid), None)


THUMB_RX = re.compile(r"^(cover|thumb-[1-4])\.(png|jpe?g)$", re.I)


def thumb_path(users: list, uid: str, slug: str, name: str) -> str | None:
    """A seller's cover/thumbnail for the owner's catalogue view. Only the five
    marketing images, only inside that one product folder."""
    u = user_by_id(users, uid)
    if not u or not THUMB_RX.match(name or ""):
        return None
    w = WS.for_user(u)
    ctx = PR.Ctx(w["root"], w["data"])
    if not PR.folder(ctx, slug):
        return None
    return PR.small(ctx, slug, name, 160)
