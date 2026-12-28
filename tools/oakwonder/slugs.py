"""Build slug allocation: a fresh order never lands on a slug another build already owns.

Every order's default slug is <term>-<grade>. Two orders for the same topic, or one order rebuilt
with a different blueprint after a package was already delivered, used to collide there
(6bbb5576, c3238824). allocate() picks the first free slug and the control center stores it on the
order as output_slug with slug_allocated=true, so draft, autobuild and delivery all use it.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path


def default_slug(order: dict) -> str:
    grade = (order.get("grades") or ["k"])[0].lower().replace(" ", "")
    term = re.sub(r"[^a-z0-9]+", "-", (order.get("term") or "untitled").lower()).strip("-")
    return f"{term}-{grade}"


def is_rebuild(order: dict) -> bool:
    """output_slug historically meant a rebuild; an allocated fresh slug is not one."""
    o = order or {}
    return bool(o.get("output_slug")) and not o.get("slug_allocated")


def _rj(p: Path) -> dict:
    try:
        d = json.loads(Path(p).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def plan_signature(bp: dict | None) -> str:
    if not isinstance(bp, dict):
        return ""
    types = [str(a.get("type") or "") for a in bp.get("activities") or [] if isinstance(a, dict)]
    return f"{bp.get('key') or ''}:{'|'.join(types)}" if types else ""


def _same_plan(content: dict, bp: dict | None) -> bool:
    sig = plan_signature(bp)
    if not sig:
        return True
    if content.get("blueprint_sig"):
        return content["blueprint_sig"] == sig
    want = [str(a.get("type") or "") for a in bp.get("activities") or [] if isinstance(a, dict)]
    have = [str(a.get("type") or "") for a in content.get("activities") or [] if isinstance(a, dict)]
    return want == have


def reserved_by_others(root: Path, oid: str) -> set[str]:
    """Slugs other unfinished orders in this workspace have claimed."""
    out: set[str] = set()
    od = Path(root) / "orders"
    if not od.is_dir():
        return out
    for f in od.glob("*.json"):
        name = f.name[:-5]
        if "." in name or name == oid:
            continue
        if (od / f"{name}.done.json").exists() or (od / f"{name}.failed.json").exists():
            continue
        try:
            if time.time() - f.stat().st_mtime > 6 * 3600:
                continue
        except OSError:
            continue
        o = _rj(f)
        s = o.get("output_slug") or o.get("build_slug")
        if s and o.get("order_id"):
            out.add(str(s))
    return out


def conflict(root: Path, slug: str, oid: str, bp: dict | None = None, reserved: set[str] | None = None) -> str:
    """Why oid may not build into slug, or '' when it may."""
    root = Path(root)
    if reserved and slug in reserved:
        return "another order has claimed it"
    prod, bld = root / "products" / slug, root / "build" / slug
    pc, bc = _rj(prod / "content.json"), _rj(bld / "content.json")
    if prod.is_dir() and any(prod.iterdir()):
        owner = str(pc.get("order_id") or _rj(prod / "meta.json").get("order_id") or "")
        if owner != oid:
            return "a product already exists there"
        if not _same_plan(pc or bc, bp):
            return "this order already delivered a different plan there"
    if (bld / "content.json").exists():
        owner = str(bc.get("order_id") or "")
        if owner != oid:
            return "another order's plan already exists there"
        if not _same_plan(bc, bp):
            return "this order's saved plan there is a different blueprint"
    return ""


def allocate(root, order: dict, oid: str, bp: dict | None = None, previous: dict | None = None) -> dict:
    """{"slug", "default", "allocated": bool, "reason"} for a fresh (non-rebuild) order."""
    root = Path(root)
    base = default_slug(order)
    reserved = reserved_by_others(root, oid)
    held = ""
    for src in (order, previous or {}):
        if src.get("slug_allocated") and src.get("output_slug"):
            held = str(src["output_slug"]); break
    if held and held.startswith(base + "-") and not conflict(root, held, oid, bp, reserved):
        return {"slug": held, "default": base, "allocated": True, "reason": "kept this order's slug"}
    why = conflict(root, base, oid, bp, reserved)
    if not why:
        return {"slug": base, "default": base, "allocated": False, "reason": ""}
    n = 2
    while True:
        cand = f"{base}-{n}"
        taken = (root / "products" / cand).exists() or (root / "build" / cand).exists() or cand in reserved
        if not taken:
            return {"slug": cand, "default": base, "allocated": True, "reason": f"{base}: {why}"}
        n += 1


def delivery_conflict(root, slug: str, content: dict) -> str:
    """Refuse to copy a build over a product that a different order delivered."""
    prod = Path(root) / "products" / slug
    if not prod.is_dir():
        return ""
    old = _rj(prod / "content.json")
    owner = str(old.get("order_id") or "")
    mine = str((content or {}).get("order_id") or "")
    if owner and mine and owner != mine and not (content or {}).get("rebuild_of"):
        return f"products/{slug} belongs to order {owner}; refusing to overwrite it with order {mine}"
    return ""
