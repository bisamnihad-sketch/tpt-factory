"""Admin-assigned Activity Template Packs for iTPT worksheets.

Loads validated JSON definitions from shared/activity_templates/*.json, resolves
the active template for a build (OAK_ACTIVITY_TEMPLATES snapshot -> OAK_ACTIVITY_TEMPLATE
id -> classic-default), wraps any of the 63 packet.py activity pages in the assigned
visual theme, provides Ref 7 branded styling for multisection pages, and renders
live Playwright PNG previews for the Admin console.

All SVG frames, borders, headers, doodles, and footers stay strictly inside
x in [28, 788], y in [28, 1028] (0.25 in = 24 px print margin on 816x1056 US Letter).
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path

from .common import PAGE_H as H, PAGE_W as W, ROOT, STUDIO, data_uri, esc, font_css

DEFAULT_TEMPLATE_ID = "classic-default"
TEMPLATES_DIR = Path(__file__).resolve().parents[2] / "shared" / "activity_templates"
FONT_FREDOKA = Path(__file__).resolve().parent / "fonts" / "Fredoka-VariableFont_wdth,wght.ttf"

_CACHE: dict[str, dict] | None = None
_CACHE_MTIME: float = 0.0


def _templates_dir() -> Path:
    d = ROOT / "shared" / "activity_templates"
    return d if d.is_dir() else TEMPLATES_DIR


def _load_all() -> dict[str, dict]:
    global _CACHE, _CACHE_MTIME
    tdir = _templates_dir()
    if not tdir.is_dir():
        return {}
    files = sorted(tdir.glob("*.json"))
    mtime = max((f.stat().st_mtime for f in files), default=0.0)
    if _CACHE is not None and mtime == _CACHE_MTIME:
        return _CACHE
    out: dict[str, dict] = {}
    for fp in files:
        try:
            d = json.loads(fp.read_text(encoding="utf-8"))
            tid = str(d.get("id") or fp.stem).strip()
            if tid:
                d["id"] = tid
                out[tid] = d
        except Exception:
            continue
    _CACHE = out
    _CACHE_MTIME = mtime
    return out


def list_templates() -> list[dict]:
    """Return all template packs sorted by their display order."""
    items = list(_load_all().values())
    items.sort(key=lambda x: (int(x.get("order", 99)), x.get("id", "")))
    return items


def is_valid_template(template_id: str | None) -> bool:
    if not template_id:
        return False
    return str(template_id).strip() in _load_all()


def get_template(template_id: str | None) -> dict:
    packs = _load_all()
    tid = str(template_id or "").strip()
    if tid in packs:
        return dict(packs[tid])
    if DEFAULT_TEMPLATE_ID in packs:
        return dict(packs[DEFAULT_TEMPLATE_ID])
    return {
        "id": DEFAULT_TEMPLATE_ID,
        "order": 0,
        "name": "Classic Default",
        "short_name": "Classic Default",
        "description": "Original Oak & Wonder worksheet layout.",
        "layout_mode": "single",
        "frame": "none",
        "header_style": "classic",
        "work_box": {"x": 50, "y": 182, "w": 716, "h": 808},
    }


def _load_snapshot_file(snap: str | Path) -> dict | None:
    try:
        p = Path(snap)
        if not p.is_file():
            return None
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            if isinstance(data.get("template"), dict) and data["template"].get("id"):
                return dict(data["template"])
            if data.get("id") and is_valid_template(data["id"]):
                return get_template(data["id"])
            if data.get("template_id") and is_valid_template(data["template_id"]):
                return get_template(data["template_id"])
    except Exception:
        pass
    return None


def find_order_snapshot(order_id: str | None, root: Path | None = None) -> Path | None:
    oid = str(order_id or "").strip()
    if not oid:
        return None
    roots = []
    if root:
        roots.append(Path(root))
    env_root = (os.environ.get("OAK_ROOT") or "").strip()
    if env_root:
        roots.append(Path(env_root))
    roots.append(ROOT)
    seen = set()
    for r in roots:
        for cand in (r / "orders" / f"{oid}.templates.json", r.parent / "orders" / f"{oid}.templates.json"):
            key = str(cand)
            if key in seen:
                continue
            seen.add(key)
            if cand.is_file():
                return cand
    return None


def _template_id_from_brand_json() -> str:
    cands: list[Path] = []
    env_brand = (os.environ.get("OAK_BRAND") or "").strip()
    if env_brand:
        cands.append(Path(env_brand))
    env_root = (os.environ.get("OAK_ROOT") or "").strip()
    if env_root:
        r = Path(env_root)
        cands.append(r.parent / "brand" / "brand.json")
        cands.append(r / "control-center" / "data" / "brand.json")
    cands.append(ROOT.parent / "brand" / "brand.json")
    seen = set()
    for p in cands:
        key = str(p)
        if key in seen:
            continue
        seen.add(key)
        if not p.is_file():
            continue
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                tid = str(d.get("activity_template") or "").strip()
                if tid and is_valid_template(tid):
                    return tid
        except Exception:
            continue
    return ""


def _template_id_from_app_db() -> str:
    import re as _re
    import sqlite3 as _sq
    uid = ""
    for raw in (os.environ.get("OAK_BRAND") or "", os.environ.get("OAK_ROOT") or "", str(ROOT)):
        m = _re.search(r"/workspaces/([0-9a-f]{32})(?:/|$)", raw)
        if m:
            uid = m.group(1)
            break
    if not uid:
        return ""
    db_path = Path(os.environ.get("TPT_DB") or "/opt/tpt/data/app.db")
    if not db_path.is_file():
        return ""
    try:
        con = _sq.connect(f"file:{db_path}?mode=ro", uri=True, timeout=2.0)
        try:
            row = con.execute("SELECT activity_template FROM users WHERE id = ?", (uid,)).fetchone()
            if row and row[0]:
                tid = str(row[0]).strip()
                if is_valid_template(tid):
                    return tid
        finally:
            con.close()
    except Exception:
        pass
    return ""


def resolve_active_template(order_id: str | None = None) -> dict:
    """Resolve the active template for the current process/build.

    Priority:
      1. OAK_ACTIVITY_TEMPLATES (path to frozen per-order snapshot JSON)
      2. OAK_ACTIVITY_TEMPLATE (template id string)
      3. <OAK_ROOT>/orders/<order_id>.templates.json (frozen per-order snapshot)
      4. brand.json activity_template (from OAK_BRAND or tenant workspace)
      5. /opt/tpt/data/app.db users.activity_template (read-only fallback by workspace uid)
      6. classic-default
    """
    snap = (os.environ.get("OAK_ACTIVITY_TEMPLATES") or "").strip()
    if snap:
        loaded = _load_snapshot_file(snap)
        if loaded:
            return loaded
    env_id = (os.environ.get("OAK_ACTIVITY_TEMPLATE") or "").strip()
    if env_id and is_valid_template(env_id):
        return get_template(env_id)
    if order_id:
        snap_p = find_order_snapshot(order_id)
        if snap_p:
            loaded = _load_snapshot_file(snap_p)
            if loaded:
                return loaded
    btid = _template_id_from_brand_json()
    if btid:
        return get_template(btid)
    dbtid = _template_id_from_app_db()
    if dbtid:
        return get_template(dbtid)
    return get_template(DEFAULT_TEMPLATE_ID)


def is_multisection_template(tpl: dict | None = None) -> bool:
    t = tpl or resolve_active_template()
    return str(t.get("layout_mode") or "single") == "multisection"


def extra_font_css() -> str:
    """Return @font-face CSS for Fredoka display font used by the 7 new templates."""
    if FONT_FREDOKA.is_file():
        return (
            f"@font-face{{font-family:'Fredoka';font-weight:400 700;"
            f"src:url('{FONT_FREDOKA.as_uri()}') format('truetype')}}"
        )
    return ""


def _store_name(brand: dict | None = None) -> str:
    if isinstance(brand, dict) and brand.get("store_name"):
        return str(brand["store_name"]).strip()
    try:
        from . import brand_profile
        b = brand_profile.active()
        if b.get("store_name"):
            return str(b["store_name"]).strip()
    except Exception:
        pass
    return STUDIO


def _brand_dict(brand: dict | None = None) -> dict:
    if isinstance(brand, dict):
        return brand
    try:
        from . import brand_profile
        return brand_profile.active()
    except Exception:
        return {"store_name": STUDIO}


def _fit_text_size(text: str, max_w: float, start: int, floor: int = 11, char_em: float = 0.58) -> int:
    s = " ".join(str(text or "").split())
    if not s:
        return start
    for sz in range(start, floor - 1, -1):
        if len(s) * sz * char_em <= max_w:
            return sz
    return floor


def _wrap_text(text: str, max_w: float, size: int, max_lines: int = 2, char_em: float = 0.56) -> list[str]:
    s = " ".join(str(text or "").split())
    if not s:
        return [""]
    budget = max(8, int(max_w / max(1.0, size * char_em)))
    if len(s) <= budget:
        return [s]
    words = s.split(" ")
    lines: list[str] = []
    cur = ""
    for idx, w in enumerate(words):
        trial = w if not cur else f"{cur} {w}"
        if len(trial) <= budget or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
            if len(lines) >= max_lines - 1:
                rem = " ".join(words[idx:])
                if len(rem) > budget:
                    rem = rem[: max(4, budget - 3)].rstrip() + "..."
                lines.append(rem)
                return lines[:max_lines]
    if cur:
        if len(cur) > budget:
            cur = cur[: max(4, budget - 3)].rstrip() + "..."
        lines.append(cur)
    return lines[:max_lines]


def _fit_wrapped(
    text: str,
    max_w: float,
    start: int,
    floor: int = 10,
    max_lines: int = 2,
    char_em: float = 0.56,
) -> tuple[int, list[str]]:
    """Shrink font size until text wraps cleanly into <= max_lines within max_w without truncation."""
    s = " ".join(str(text or "").split())
    if not s:
        return start, [""]
    for sz in range(start, floor - 1, -1):
        budget = max(8, int(max_w / max(1.0, sz * char_em)))
        words = s.split(" ")
        lines: list[str] = []
        cur = ""
        ok = True
        for w in words:
            trial = w if not cur else f"{cur} {w}"
            if len(trial) <= budget:
                cur = trial
            else:
                if cur:
                    lines.append(cur)
                if len(w) > budget:
                    ok = False
                    break
                cur = w
                if len(lines) >= max_lines:
                    ok = False
                    break
        if ok:
            if cur:
                lines.append(cur)
            if len(lines) <= max_lines and all(len(ln) * sz * char_em <= max_w for ln in lines):
                return sz, lines
    return floor, _wrap_text(s, max_w, floor, max_lines=max_lines, char_em=char_em)


def _txt(
    x: float,
    y: float,
    s: str,
    size: int = 20,
    anchor: str = "middle",
    font: str = "Andika",
    weight: str = "400",
    fill: str = "#111",
    extra: str = "",
) -> str:
    return (
        f"<text x='{x:.1f}' y='{y:.1f}' font-family='{font}' font-size='{size}' "
        f"font-weight='{weight}' text-anchor='{anchor}' fill='{fill}' {extra}>{esc(s)}</text>"
    )


def _bubble_title(x: float, y: float, s: str, size: int = 44, stroke_w: float = 7.0) -> str:
    return (
        f"<text x='{x:.1f}' y='{y:.1f}' font-family='Fredoka' font-size='{size}' font-weight='700' "
        f"text-anchor='middle' fill='#FFFFFF' stroke='#111111' stroke-width='{stroke_w:.1f}' "
        f"stroke-linejoin='round' paint-order='stroke'>{esc(s)}</text>"
    )


# ================================================================ Vector Doodles
def _doodle_sun(cx: float, cy: float, r: float = 22.0, smile: bool = True) -> str:
    rays = []
    for i in range(12):
        ang = i * (2 * math.pi / 12)
        r1 = r + 4.5
        r2 = r + (11.0 if i % 2 == 0 else 7.5)
        rays.append(
            f"<line x1='{cx + r1*math.cos(ang):.1f}' y1='{cy + r1*math.sin(ang):.1f}' "
            f"x2='{cx + r2*math.cos(ang):.1f}' y2='{cy + r2*math.sin(ang):.1f}' "
            f"stroke='#111' stroke-width='2' stroke-linecap='round'/>"
        )
    face = ""
    if smile:
        face = (
            f"<path d='M{cx-8:.1f},{cy-3:.1f} Q{cx-5.5:.1f},{cy-6.5:.1f} {cx-3:.1f},{cy-3:.1f}' fill='none' stroke='#111' stroke-width='1.8' stroke-linecap='round'/>"
            f"<path d='M{cx+3:.1f},{cy-3:.1f} Q{cx+5.5:.1f},{cy-6.5:.1f} {cx+8:.1f},{cy-3:.1f}' fill='none' stroke='#111' stroke-width='1.8' stroke-linecap='round'/>"
            f"<path d='M{cx-6:.1f},{cy+4:.1f} Q{cx:.1f},{cy+9.5:.1f} {cx+6:.1f},{cy+4:.1f}' fill='none' stroke='#111' stroke-width='1.8' stroke-linecap='round'/>"
        )
    return "".join(rays) + f"<circle cx='{cx:.1f}' cy='{cy:.1f}' r='{r:.1f}' fill='#fff' stroke='#111' stroke-width='2.2'/>" + face


def _doodle_star(cx: float, cy: float, r: float = 11.0, fill: str = "#fff") -> str:
    pts = []
    for i in range(10):
        ang = -math.pi / 2 + i * (math.pi / 5)
        rad = r if i % 2 == 0 else r * 0.46
        pts.append(f"{cx + rad*math.cos(ang):.1f},{cy + rad*math.sin(ang):.1f}")
    return f"<polygon points='{' '.join(pts)}' fill='{fill}' stroke='#111' stroke-width='1.8' stroke-linejoin='round'/>"


def _doodle_flower(cx: float, cy: float, r: float = 11.0, stem: bool = False) -> str:
    petals = []
    for i in range(5):
        ang = -math.pi / 2 + i * (2 * math.pi / 5)
        px = cx + r * 0.62 * math.cos(ang)
        py = cy + r * 0.62 * math.sin(ang)
        petals.append(f"<circle cx='{px:.1f}' cy='{py:.1f}' r='{r*0.48:.1f}' fill='#fff' stroke='#111' stroke-width='1.8'/>")
    st = ""
    if stem:
        st = (
            f"<path d='M{cx:.1f},{cy+r:.1f} L{cx:.1f},{cy+r+24:.1f}' stroke='#111' stroke-width='2' stroke-linecap='round'/>"
            f"<path d='M{cx:.1f},{cy+r+14:.1f} Q{cx-12:.1f},{cy+r+8:.1f} {cx-11:.1f},{cy+r+18:.1f} Q{cx-4:.1f},{cy+r+20:.1f} {cx:.1f},{cy+r+14:.1f}' fill='#fff' stroke='#111' stroke-width='1.7'/>"
            f"<path d='M{cx:.1f},{cy+r+16:.1f} Q{cx+12:.1f},{cy+r+10:.1f} {cx+11:.1f},{cy+r+20:.1f} Q{cx+4:.1f},{cy+r+22:.1f} {cx:.1f},{cy+r+16:.1f}' fill='#fff' stroke='#111' stroke-width='1.7'/>"
        )
    return st + "".join(petals) + f"<circle cx='{cx:.1f}' cy='{cy:.1f}' r='{r*0.36:.1f}' fill='#fff' stroke='#111' stroke-width='1.8'/>"


def _doodle_pencil(cx: float, cy: float, angle: float = -25.0, scale: float = 1.0) -> str:
    return (
        f"<g transform='translate({cx:.1f},{cy:.1f}) rotate({angle:.1f}) scale({scale:.2f})'>"
        "<rect x='-24' y='-6' width='38' height='12' rx='2' fill='#fff' stroke='#111' stroke-width='2'/>"
        "<line x1='-16' y1='-6' x2='-16' y2='6' stroke='#111' stroke-width='1.6'/>"
        "<line x1='-12' y1='-6' x2='-12' y2='6' stroke='#111' stroke-width='1.6'/>"
        "<polygon points='14,-6 27,0 14,6' fill='#fff' stroke='#111' stroke-width='2' stroke-linejoin='round'/>"
        "<polygon points='22,-2.2 27,0 22,2.2' fill='#111'/>"
        "<line x1='-12' y1='0' x2='14' y2='0' stroke='#111' stroke-width='1.3'/>"
        "</g>"
    )


def _doodle_cloud(cx: float, cy: float, s: float = 1.0) -> str:
    return (
        f"<g transform='translate({cx:.1f},{cy:.1f}) scale({s:.2f})'>"
        "<path d='M-18,8 C-25,8 -27,-2 -19,-5 C-18,-14 -5,-16 0,-9 C6,-15 18,-11 17,-2 "
        "C25,-1 25,8 17,8 Z' fill='#fff' stroke='#111' stroke-width='2' stroke-linejoin='round'/>"
        "</g>"
    )


def _doodle_butterfly(cx: float, cy: float, s: float = 1.0) -> str:
    return (
        f"<g transform='translate({cx:.1f},{cy:.1f}) scale({s:.2f})'>"
        "<path d='M0,-3 C-12,-18 -24,-8 -15,2 C-22,9 -12,18 -1,6 Z' fill='#fff' stroke='#111' stroke-width='1.9'/>"
        "<path d='M0,-3 C12,-18 24,-8 15,2 C22,9 12,18 1,6 Z' fill='#fff' stroke='#111' stroke-width='1.9'/>"
        "<ellipse cx='0' cy='2' rx='2.6' ry='9' fill='#fff' stroke='#111' stroke-width='1.8'/>"
        "<path d='M-1,-7 Q-5,-13 -8,-12 M1,-7 Q5,-13 8,-12' fill='none' stroke='#111' stroke-width='1.5' stroke-linecap='round'/>"
        "</g>"
    )


def _doodle_leaf_stem(cx: float, cy: float, s: float = 1.0) -> str:
    return (
        f"<g transform='translate({cx:.1f},{cy:.1f}) scale({s:.2f})'>"
        "<path d='M0,22 Q-2,0 0,-22' fill='none' stroke='#111' stroke-width='2' stroke-linecap='round'/>"
        "<path d='M0,-20 Q-10,-10 0,-4 Q10,-10 0,-20 Z' fill='#fff' stroke='#111' stroke-width='1.7'/>"
        "<path d='M0,2 Q-16,-6 -14,6 Q-6,10 0,2 Z' fill='#fff' stroke='#111' stroke-width='1.7'/>"
        "<path d='M0,4 Q16,-4 14,8 Q6,12 0,4 Z' fill='#fff' stroke='#111' stroke-width='1.7'/>"
        "</g>"
    )


def _doodle_apple(cx: float, cy: float, s: float = 1.0) -> str:
    return (
        f"<g transform='translate({cx:.1f},{cy:.1f}) scale({s:.2f})'>"
        "<path d='M0,-9 C-10,-14 -18,-4 -15,7 C-12,16 -4,17 0,14 C4,17 12,16 15,7 C18,-4 10,-14 0,-9 Z' fill='#fff' stroke='#111' stroke-width='2'/>"
        "<path d='M0,-9 Q2,-16 5,-18' fill='none' stroke='#111' stroke-width='2' stroke-linecap='round'/>"
        "<path d='M1,-13 Q9,-19 13,-12 Q7,-9 1,-13 Z' fill='#fff' stroke='#111' stroke-width='1.7'/>"
        "</g>"
    )


def _doodle_mushroom(cx: float, cy: float, s: float = 1.0) -> str:
    return (
        f"<g transform='translate({cx:.1f},{cy:.1f}) scale({s:.2f})'>"
        "<path d='M-6,4 L-7,16 Q0,19 7,16 L6,4 Z' fill='#fff' stroke='#111' stroke-width='2'/>"
        "<path d='M-18,4 C-18,-14 18,-14 18,4 Z' fill='#fff' stroke='#111' stroke-width='2' stroke-linejoin='round'/>"
        "<circle cx='-7' cy='-3' r='2.6' fill='#fff' stroke='#111' stroke-width='1.5'/>"
        "<circle cx='6' cy='-4' r='3.0' fill='#fff' stroke='#111' stroke-width='1.5'/>"
        "<circle cx='0' cy='-9' r='2.0' fill='#fff' stroke='#111' stroke-width='1.5'/>"
        "</g>"
    )


def _doodle_grass(cx: float, cy: float, s: float = 1.0) -> str:
    return (
        f"<g transform='translate({cx:.1f},{cy:.1f}) scale({s:.2f})'>"
        "<path d='M-16,10 Q-12,-4 -6,8 Q0,-10 5,8 Q12,-4 16,10' fill='none' stroke='#111' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'/>"
        "</g>"
    )


def _doodle_ear(cx: float, cy: float, s: float = 1.0) -> str:
    return (
        f"<g transform='translate({cx:.1f},{cy:.1f}) scale({s:.2f})'>"
        "<path d='M-8,-16 C2,-26 18,-16 14,0 C11,10 6,12 4,18 C2,24 -8,24 -10,16' fill='#fff' stroke='#111' stroke-width='2.4' stroke-linecap='round'/>"
        "<path d='M-4,-8 C3,-14 9,-7 6,2 C4,7 0,8 -1,13' fill='none' stroke='#111' stroke-width='2' stroke-linecap='round'/>"
        "<line x1='20' y1='-8' x2='28' y2='-12' stroke='#111' stroke-width='2' stroke-linecap='round'/>"
        "<line x1='22' y1='2' x2='30' y2='2' stroke='#111' stroke-width='2' stroke-linecap='round'/>"
        "<line x1='20' y1='12' x2='28' y2='16' stroke='#111' stroke-width='2' stroke-linecap='round'/>"
        "</g>"
    )


def _doodle_cat(cx: float, cy: float, s: float = 1.0) -> str:
    return (
        f"<g transform='translate({cx:.1f},{cy:.1f}) scale({s:.2f})'>"
        "<path d='M-16,28 C-28,28 -30,8 -22,6 C-16,5 -18,16 -12,20' fill='none' stroke='#111' stroke-width='2.2' stroke-linecap='round'/>"
        "<ellipse cx='0' cy='18' rx='16' ry='14' fill='#fff' stroke='#111' stroke-width='2.2'/>"
        "<polygon points='-16,-8 -13,-24 -3,-14' fill='#fff' stroke='#111' stroke-width='2.2' stroke-linejoin='round'/>"
        "<polygon points='16,-8 13,-24 3,-14' fill='#fff' stroke='#111' stroke-width='2.2' stroke-linejoin='round'/>"
        "<ellipse cx='0' cy='-4' rx='18' ry='14' fill='#fff' stroke='#111' stroke-width='2.2'/>"
        "<path d='M-8,-6 Q-6,-9 -4,-6 M4,-6 Q6,-9 8,-6' fill='none' stroke='#111' stroke-width='1.8' stroke-linecap='round'/>"
        "<path d='M-3,1 Q0,4 3,1' fill='none' stroke='#111' stroke-width='1.8' stroke-linecap='round'/>"
        "<circle cx='0' cy='-1' r='1.5' fill='#111'/>"
        "<line x1='-22' y1='-3' x2='-13' y2='-2' stroke='#111' stroke-width='1.5'/>"
        "<line x1='-22' y1='2' x2='-13' y2='1' stroke='#111' stroke-width='1.5'/>"
        "<line x1='13' y1='-2' x2='22' y2='-3' stroke='#111' stroke-width='1.5'/>"
        "<line x1='13' y1='1' x2='22' y2='2' stroke='#111' stroke-width='1.5'/>"
        "<line x1='-6' y1='24' x2='-6' y2='32' stroke='#111' stroke-width='2'/>"
        "<line x1='6' y1='24' x2='6' y2='32' stroke='#111' stroke-width='2'/>"
        "</g>"
    )


def _doodle_bear(cx: float, cy: float, s: float = 1.0) -> str:
    return (
        f"<g transform='translate({cx:.1f},{cy:.1f}) scale({s:.2f})'>"
        "<circle cx='-14' cy='-18' r='7' fill='#fff' stroke='#111' stroke-width='2'/>"
        "<circle cx='14' cy='-18' r='7' fill='#fff' stroke='#111' stroke-width='2'/>"
        "<ellipse cx='0' cy='14' rx='16' ry='14' fill='#fff' stroke='#111' stroke-width='2'/>"
        "<circle cx='0' cy='-6' r='17' fill='#fff' stroke='#111' stroke-width='2'/>"
        "<circle cx='-6' cy='-8' r='2' fill='#111'/><circle cx='6' cy='-8' r='2' fill='#111'/>"
        "<ellipse cx='0' cy='-2' rx='5.5' ry='4' fill='#fff' stroke='#111' stroke-width='1.6'/>"
        "<circle cx='0' cy='-3.5' r='1.8' fill='#111'/>"
        "<circle cx='-14' cy='24' r='6' fill='#fff' stroke='#111' stroke-width='2'/>"
        "<circle cx='14' cy='24' r='6' fill='#fff' stroke='#111' stroke-width='2'/>"
        "</g>"
    )


def _doodle_mini_calendar(cx: float, cy: float, tilt: float = -6.0) -> str:
    return (
        f"<g transform='translate({cx:.1f},{cy:.1f}) rotate({tilt:.1f})'>"
        "<rect x='-24' y='-18' width='48' height='40' rx='5' fill='#fff' stroke='#111' stroke-width='2.2'/>"
        "<line x1='-24' y1='-6' x2='24' y2='-6' stroke='#111' stroke-width='2'/>"
        "<line x1='-12' y1='-6' x2='-12' y2='22' stroke='#111' stroke-width='1.4'/>"
        "<line x1='0' y1='-6' x2='0' y2='22' stroke='#111' stroke-width='1.4'/>"
        "<line x1='12' y1='-6' x2='12' y2='22' stroke='#111' stroke-width='1.4'/>"
        "<line x1='-24' y1='4' x2='24' y2='4' stroke='#111' stroke-width='1.4'/>"
        "<line x1='-24' y1='13' x2='24' y2='13' stroke='#111' stroke-width='1.4'/>"
        "<circle cx='-14' cy='-18' r='3.5' fill='#fff' stroke='#111' stroke-width='1.8'/>"
        "<circle cx='-5' cy='-18' r='3.5' fill='#fff' stroke='#111' stroke-width='1.8'/>"
        "<circle cx='5' cy='-18' r='3.5' fill='#fff' stroke='#111' stroke-width='1.8'/>"
        "<circle cx='14' cy='-18' r='3.5' fill='#fff' stroke='#111' stroke-width='1.8'/>"
        "</g>"
    )


def _doodle_kid_head(cx: float, cy: float, bow: bool = False) -> str:
    extra = ""
    if bow:
        extra = (
            f"<path d='M{cx+6:.1f},{cy-22:.1f} L{cx+18:.1f},{cy-28:.1f} L{cx+16:.1f},{cy-15:.1f} Z' fill='#fff' stroke='#111' stroke-width='1.8'/>"
            f"<path d='M{cx+6:.1f},{cy-22:.1f} L{cx-4:.1f},{cy-29:.1f} L{cx-2:.1f},{cy-16:.1f} Z' fill='#fff' stroke='#111' stroke-width='1.8'/>"
            f"<circle cx='{cx+6:.1f}' cy='{cy-22:.1f}' r='3' fill='#fff' stroke='#111' stroke-width='1.8'/>"
        )
    return (
        f"<circle cx='{cx:.1f}' cy='{cy:.1f}' r='20' fill='#fff' stroke='#111' stroke-width='2.2'/>"
        f"<path d='M{cx-20:.1f},{cy-4:.1f} Q{cx-10:.1f},{cy-22:.1f} {cx:.1f},{cy-16:.1f} Q{cx+10:.1f},{cy-22:.1f} {cx+20:.1f},{cy-4:.1f}' fill='none' stroke='#111' stroke-width='2.2'/>"
        f"<circle cx='{cx-7:.1f}' cy='{cy-1:.1f}' r='2.2' fill='#111'/>"
        f"<circle cx='{cx+7:.1f}' cy='{cy-1:.1f}' r='2.2' fill='#111'/>"
        f"<path d='M{cx-6:.1f},{cy+7:.1f} Q{cx:.1f},{cy+13:.1f} {cx+6:.1f},{cy+7:.1f}' fill='none' stroke='#111' stroke-width='2' stroke-linecap='round'/>"
        + extra
    )


def _seller_circle_badge(cx: float, cy: float, r: float, store_name: str) -> str:
    short = store_name.strip() or "Learning Studio"
    if len(short) > 22:
        short = short[:21].rstrip() + "."
    parts = short.split()
    mid = max(1, len(parts) // 2)
    l1 = " ".join(parts[:mid]) if len(parts) > 1 else short[:12]
    l2 = " ".join(parts[mid:]) if len(parts) > 1 else ""
    sz1 = _fit_text_size(l1, r * 1.55, 11, 8, 0.56)
    sz2 = _fit_text_size(l2, r * 1.55, 10, 7, 0.56)
    return (
        "<g>"
        f"<circle cx='{cx:.1f}' cy='{cy:.1f}' r='{r:.1f}' fill='#fff' stroke='#111' stroke-width='2'/>"
        f"<circle cx='{cx:.1f}' cy='{cy:.1f}' r='{r-4:.1f}' fill='none' stroke='#111' stroke-width='1' stroke-dasharray='3 2.5'/>"
        f"<path d='M{cx-14:.1f},{cy-6:.1f} Q{cx-7:.1f},{cy-12:.1f} {cx:.1f},{cy-7:.1f} Q{cx+7:.1f},{cy-12:.1f} {cx+14:.1f},{cy-6:.1f} "
        f"L{cx+14:.1f},{cy+3:.1f} Q{cx+7:.1f},{cy-2:.1f} {cx:.1f},{cy+3:.1f} Q{cx-7:.1f},{cy-2:.1f} {cx-14:.1f},{cy+3:.1f} Z' "
        "fill='#fff' stroke='#111' stroke-width='1.5'/>"
        f"<line x1='{cx:.1f}' y1='{cy-7:.1f}' x2='{cx:.1f}' y2='{cy+3:.1f}' stroke='#111' stroke-width='1.3'/>"
        + _doodle_star(cx, cy - 18, 5.5, "#fff")
        + _txt(cx, cy + 16, l1, sz1, "middle", "Fredoka", "600", "#111")
        + (_txt(cx, cy + 27, l2, sz2, "middle", "Fredoka", "600", "#111") if l2 else "")
        + "</g>"
    )


def _seller_logo_block(x: float, y: float, w: float, h: float, brand: dict | None = None) -> str:
    b = _brand_dict(brand)
    logo = str(b.get("logo") or "").strip()
    if logo and os.path.isfile(logo):
        try:
            uri = data_uri(Path(logo))
            return f"<image x='{x:.1f}' y='{y:.1f}' width='{w:.1f}' height='{h:.1f}' preserveAspectRatio='xMidYMid meet' href='{uri}'/>"
        except Exception:
            pass
    store = _store_name(b)
    c1 = b.get("coral_header") or "#C62868"
    c2 = b.get("header_color") or "#4B3B8F"
    words = store.upper().split()
    if len(words) >= 2:
        line1 = words[0]
        line2 = " ".join(words[1:3])
    else:
        line1 = store.upper()[:12]
        line2 = "LEARNING"
    s1 = _fit_text_size(line1, w - 6, 16, 10, 0.62)
    s2 = _fit_text_size(line2, w - 6, 15, 10, 0.62)
    cx = x + w / 2
    return (
        "<g>"
        f"<path d='M{cx-22:.1f},{y+22:.1f} Q{cx-11:.1f},{y+15:.1f} {cx:.1f},{y+21:.1f} Q{cx+11:.1f},{y+15:.1f} {cx+22:.1f},{y+22:.1f} "
        f"L{cx+22:.1f},{y+34:.1f} Q{cx+11:.1f},{y+28:.1f} {cx:.1f},{y+34:.1f} Q{cx-11:.1f},{y+28:.1f} {cx-22:.1f},{y+34:.1f} Z' "
        f"fill='#fff' stroke='{c2}' stroke-width='2.2'/>"
        f"<line x1='{cx:.1f}' y1='{y+21:.1f}' x2='{cx:.1f}' y2='{y+34:.1f}' stroke='{c2}' stroke-width='1.8'/>"
        f"<circle cx='{cx-7:.1f}' cy='{y+11:.1f}' r='3.5' fill='{c1}'/>"
        f"<circle cx='{cx+7:.1f}' cy='{y+11:.1f}' r='3.5' fill='{c2}'/>"
        f"<circle cx='{cx-27:.1f}' cy='{y+16:.1f}' r='2' fill='#E5A000'/>"
        f"<circle cx='{cx+27:.1f}' cy='{y+16:.1f}' r='2' fill='#E5A000'/>"
        + _txt(cx, y + 53, line1, s1, "middle", "Fredoka", "700", c1)
        + _txt(cx, y + 70, line2, s2, "middle", "Fredoka", "700", c2)
        + _txt(cx, y + 83, "LEARN • READ • GROW", 8, "middle", "Fredoka", "600", "#3A7D44")
        + "</g>"
    )


def _scalloped_border_path(x0: float = 36, y0: float = 36, x1: float = 780, y1: float = 1020, r: float = 15.0) -> str:
    d = [f"M {x0:.1f},{y0:.1f}"]
    nx = max(4, int(round((x1 - x0) / (2 * r))))
    sx = (x1 - x0) / nx
    for i in range(nx):
        tx = x0 + (i + 1) * sx
        d.append(f"A {sx/2:.2f},{r*0.65:.2f} 0 0 1 {tx:.1f},{y0:.1f}")
    ny = max(4, int(round((y1 - y0) / (2 * r))))
    sy = (y1 - y0) / ny
    for i in range(ny):
        ty = y0 + (i + 1) * sy
        d.append(f"A {r*0.65:.2f},{sy/2:.2f} 0 0 1 {x1:.1f},{ty:.1f}")
    for i in range(nx):
        tx = x1 - (i + 1) * sx
        d.append(f"A {sx/2:.2f},{r*0.65:.2f} 0 0 1 {tx:.1f},{y1:.1f}")
    for i in range(ny):
        ty = y1 - (i + 1) * sy
        d.append(f"A {r*0.65:.2f},{sy/2:.2f} 0 0 1 {x0:.1f},{ty:.1f}")
    d.append("Z")
    return " ".join(d)


# ================================================================ Frames, Headers & Footers
def render_page_frame(tpl: dict, brand: dict | None = None) -> str:
    frame = tpl.get("frame") or "none"
    if frame == "none":
        return ""
    if frame == "double_dashed":
        return (
            "<rect x='28' y='28' width='760' height='1000' rx='18' fill='#fff' stroke='#111' stroke-width='2.6'/>"
            "<rect x='36' y='36' width='744' height='984' rx='14' fill='none' stroke='#111' stroke-width='1.8' stroke-dasharray='7 5'/>"
        )
    if frame == "sharp_thick":
        return "<rect x='28' y='28' width='760' height='1000' rx='0' fill='#fff' stroke='#111' stroke-width='4.5'/>"
    if frame == "wavy_banner_open":
        return ""
    if frame == "doodle_margins":
        parts = []
        y_items = [
            (170, _doodle_cloud, 0.85),
            (250, lambda cx, cy, s: _doodle_flower(cx, cy, 11, True), 1.0),
            (350, _doodle_butterfly, 0.9),
            (450, _doodle_leaf_stem, 0.95),
            (540, lambda cx, cy, s: _doodle_star(cx, cy, 13, "#fff"), 1.0),
            (630, lambda cx, cy, s: _doodle_pencil(cx, cy, -55, 0.85), 1.0),
            (720, _doodle_apple, 0.9),
            (800, _doodle_grass, 0.9),
            (875, _doodle_mushroom, 0.9),
        ]
        for y, fn, sc in y_items:
            parts.append(fn(58, y, sc))
            if y == 630:
                parts.append(_doodle_pencil(758, y, 55, 0.85))
            else:
                parts.append(fn(758, y, sc))
        for gx in (76, 156, 250, 566, 660, 740):
            parts.append(_doodle_grass(gx, 984, 1.0))
        parts.append(_doodle_flower(204, 962, 10, True))
        parts.append(_doodle_flower(612, 962, 10, True))
        parts.append(_doodle_star(58, 948, 12, "#fff"))
        parts.append(_doodle_star(758, 948, 12, "#fff"))
        parts.append(_doodle_bear(408, 968, 1.05))
        return "".join(parts)
    if frame == "scalloped":
        return f"<path d='{_scalloped_border_path()}' fill='#fff' stroke='#111' stroke-width='3' stroke-linejoin='round'/>"
    if frame in ("single_rounded", "single_rounded_branded"):
        return "<rect x='28' y='28' width='760' height='1000' rx='18' fill='#fff' stroke='#111' stroke-width='2.8'/>"
    return ""


def render_header(
    tpl: dict,
    title: str,
    instr: str,
    *,
    skill: str = "",
    subtitle: str = "",
    brand: dict | None = None,
    atype: str = "",
) -> str:
    from . import skill_labels as SL
    style = tpl.get("header_style") or "classic"
    t = " ".join(str(title or "Worksheet").split())
    ins = " ".join(str(instr or "").split())
    sk = " ".join(str(skill or subtitle or "").split())

    if style == "left_badge":
        label, bsize, blines = SL.badge(sk, 236, 19, 12, 2, 0.58, atype=atype)
        widest = max(len(x) for x in blines) * bsize * 0.58
        badge_w = max(140, min(264, int(widest + 32)))
        badge_x = 756 - badge_w
        tsize = _fit_text_size(t, badge_x - 78, 38, 18, 0.58)
        isize, ilines = _fit_wrapped(ins, 690, 18, 11, max_lines=2, char_em=0.50) if ins else (18, [""])
        iy = [157, 175] if len(ilines) > 1 else [168]
        if len(blines) == 1:
            by, bh = 94, 42
            ys = [by + bh / 2 + bsize * 0.36]
        else:
            lead = bsize + 3
            bh = 2 * lead + 8
            by = 115 - bh / 2
            ys = [by + 4 + bsize * 0.95, by + 4 + bsize * 0.95 + lead]
        badge_svg = ("<g class='skill-badge'>"
                     + f"<rect x='{badge_x}' y='{by:.1f}' width='{badge_w}' height='{bh:.1f}' rx='14' fill='#E8E8E8' stroke='#111' stroke-width='2.2'/>"
                     + "".join(_txt(badge_x + badge_w / 2, y, ln, bsize, "middle", "Fredoka", "700", "#111") for y, ln in zip(ys, blines))
                     + "</g>")
        return (
            _txt(58, 68, "Name", 17, "start", "Andika", "400", "#111")
            + "<line x1='116' y1='70' x2='470' y2='70' stroke='#111' stroke-width='1.8'/>"
            + _txt(494, 68, "Date", 17, "start", "Andika", "400", "#111")
            + "<line x1='544' y1='70' x2='756' y2='70' stroke='#111' stroke-width='1.8'/>"
            + _txt(58, 130, t, tsize, "start", "Fredoka", "700", "#111")
            + badge_svg
            + "".join(_txt(58, y, ln, isize, "start", "Andika", "400", "#111") for y, ln in zip(iy, ilines) if ln)
        )

    if style == "centered_sharp":
        tsize = _fit_text_size(t, 680, 42, 20, 0.58)
        isize, ilines = _fit_wrapped(ins, 680, 19, 11, max_lines=2, char_em=0.50) if ins else (19, [""])
        iy = [156, 175] if len(ilines) > 1 else [168]
        return (
            _txt(52, 70, "Name", 21, "start", "Andika", "400", "#111")
            + "<line x1='124' y1='73' x2='520' y2='73' stroke='#111' stroke-width='2'/>"
            + _txt(408, 130, t, tsize, "middle", "Fredoka", "700", "#111")
            + "".join(_txt(408, y, ln, isize, "middle", "Andika", "400", "#111") for y, ln in zip(iy, ilines) if ln)
        )

    if style == "wavy_doodle_banner":
        tu = t.upper()
        tsize = _fit_text_size(tu, 640, 32, 18, 0.60)
        isize, ilines = _fit_wrapped(ins, 540, 17, 10, max_lines=2, char_em=0.54) if ins else (17, [""])
        iy = [148, 169] if len(ilines) > 1 else [160]
        banner = (
            "<path d='M58,34 Q180,28 300,33 Q408,37 516,32 Q640,28 758,34 "
            "Q778,36 776,78 Q778,120 758,124 "
            "Q640,130 516,125 Q408,120 300,126 Q180,130 58,124 "
            "Q38,120 40,78 Q38,36 58,34 Z' fill='#fff' stroke='#111' stroke-width='2.6' stroke-linejoin='round'/>"
            + _doodle_pencil(408, 32, -10, 0.95)
            + _doodle_star(72, 35, 11, "#fff")
            + _doodle_flower(744, 35, 10, False)
            + _doodle_flower(46, 118, 9, False)
            + _doodle_star(768, 116, 10, "#fff")
            + _txt(408, 80, tu, tsize, "middle", "Fredoka", "700", "#111")
            + _txt(72, 110, "Name:", 15, "start", "Fredoka", "600", "#111")
            + "<line x1='126' y1='112' x2='348' y2='112' stroke='#111' stroke-width='1.7'/>"
            + _txt(370, 110, "Class:", 15, "start", "Fredoka", "600", "#111")
            + "<line x1='420' y1='112' x2='536' y2='112' stroke='#111' stroke-width='1.7'/>"
            + _txt(556, 110, "Date:", 15, "start", "Fredoka", "600", "#111")
            + "<line x1='602' y1='112' x2='744' y2='112' stroke='#111' stroke-width='1.7'/>"
        )
        dirs = (
            _doodle_ear(82, 152, 0.88)
            + _doodle_sun(734, 152, 17, True)
            + "".join(_txt(408, y, ln, isize, "middle", "Fredoka", "600", "#111") for y, ln in zip(iy, ilines) if ln)
        )
        return banner + dirs

    if style == "bubble_with_badge":
        tu = t.upper()
        tsize = _fit_text_size(tu, 450, 42, 20, 0.60)
        isize, ilines = _fit_wrapped(ins, 540, 17, 12, max_lines=1, char_em=0.54) if ins else (17, [""])
        iy = [122]
        if ins and " ".join(ilines) != ins:
            isize, ilines = _fit_wrapped(ins, 620, 14, 10, max_lines=2, char_em=0.54)
            iy = [116, 116 + isize + 2] if len(ilines) > 1 else [122]
        store = _store_name(brand)
        return (
            _doodle_sun(88, 72, 24, True)
            + _bubble_title(408, 82, tu, tsize, 7.0)
            + _seller_circle_badge(724, 76, 44, store)
            + "".join(_txt(408, y, ln, isize, "middle", "Fredoka", "500", "#111") for y, ln in zip(iy, ilines) if ln)
            + _txt(116, 168, "Name:", 19, "start", "Fredoka", "600", "#111")
            + "<rect x='190' y='144' width='512' height='34' rx='10' fill='#fff' stroke='#111' stroke-width='2.2'/>"
        )

    if style == "bubble_ribbon":
        tsize = _fit_text_size(t, 440, 38, 20, 0.60)
        rib, rsize, _rl = SL.badge(sk or "See It, Trace It, Write It!", 330, 19, 11, 1, 0.58, atype=atype)
        isize, ilines = _fit_wrapped(ins, 490, 14, 10, max_lines=2, char_em=0.54) if ins else (14, [""])
        iy = [155, 171] if len(ilines) > 1 else [164]
        return (
            _txt(58, 56, "Name:", 16, "start", "Fredoka", "600", "#111")
            + "<line x1='114' y1='58' x2='390' y2='58' stroke='#111' stroke-width='1.8'/>"
            + _txt(520, 56, "Date:", 16, "start", "Fredoka", "600", "#111")
            + "<line x1='568' y1='58' x2='756' y2='58' stroke='#111' stroke-width='1.8'/>"
            + _doodle_kid_head(96, 100, False)
            + _doodle_mini_calendar(96, 156, -7)
            + _doodle_kid_head(720, 100, True)
            + _doodle_mini_calendar(720, 156, 7)
            + _bubble_title(408, 96, t, tsize, 6.5)
            + "<path d='M220,108 Q408,98 596,108 L584,121 L596,134 Q408,124 220,134 L232,121 Z' fill='#fff' stroke='#111' stroke-width='2.2' stroke-linejoin='round'/>"
            + "<g class='skill-badge'>" + _txt(408, 121 + rsize * 0.36, rib, rsize, "middle", "Fredoka", "700", "#111") + "</g>"
            + _doodle_star(196, 121, 10, "#fff")
            + _doodle_star(620, 121, 10, "#fff")
            + "<rect x='146' y='140' width='524' height='38' rx='12' fill='#fff' stroke='#111' stroke-width='2.1'/>"
            + "".join(_txt(408, y, ln, isize, "middle", "Fredoka", "500", "#111") for y, ln in zip(iy, ilines) if ln)
        )

    if style == "classroom_meta":
        tsize = _fit_text_size(t, 680, 42, 20, 0.58)
        isize, ilines = _fit_wrapped(ins, 680, 18, 11, max_lines=2, char_em=0.54) if ins else (18, [""])
        iy = [154, 173] if len(ilines) > 1 else [164]
        return (
            _txt(408, 84, t, tsize, "middle", "Fredoka", "700", "#111")
            + _txt(58, 122, "Name:", 18, "start", "Fredoka", "600", "#111")
            + "<line x1='122' y1='124' x2='310' y2='124' stroke='#111' stroke-width='1.8'/>"
            + _txt(336, 122, "Class:", 18, "start", "Fredoka", "600", "#111")
            + "<line x1='394' y1='124' x2='552' y2='124' stroke='#111' stroke-width='1.8'/>"
            + _txt(578, 122, "No.:", 18, "start", "Fredoka", "600", "#111")
            + "<line x1='622' y1='124' x2='756' y2='124' stroke='#111' stroke-width='1.8'/>"
            + "".join(_txt(58, y, ln, isize, "start", "Fredoka", "600", "#111") for y, ln in zip(iy, ilines) if ln)
        )

    if style == "branded_ribbon_dashed":
        tu = t.upper()
        tsize = _fit_text_size(tu, 330, 42, 18, 0.60)
        rib, rsize, _rl = SL.badge(sk or "PRACTICE WORKSHEET", 310, 16, 10, 1, 0.62, atype=atype, upper=True)
        return (
            _seller_logo_block(42, 42, 134, 88, brand)
            + _txt(386, 86, tu, tsize, "middle", "Fredoka", "700", "#111")
            + "<path d='M212,96 L560,96 L548,113 L560,130 L212,130 L224,113 Z' fill='#fff' stroke='#111' stroke-width='2.2' stroke-linejoin='round'/>"
            + "<g class='skill-badge'>" + _txt(386, 113 + rsize * 0.36, rib, rsize, "middle", "Fredoka", "700", "#111") + "</g>"
            + "<rect x='580' y='48' width='192' height='78' rx='12' fill='#fff' stroke='#111' stroke-width='1.6' stroke-dasharray='5 4'/>"
            + _txt(594, 78, "Name:", 14, "start", "Fredoka", "600", "#111")
            + "<line x1='644' y1='80' x2='758' y2='80' stroke='#111' stroke-width='1.4'/>"
            + _txt(594, 110, "Date:", 14, "start", "Fredoka", "600", "#111")
            + "<line x1='638' y1='112' x2='758' y2='112' stroke='#111' stroke-width='1.4'/>"
            + "<line x1='38' y1='144' x2='778' y2='144' stroke='#888' stroke-width='1.2' stroke-dasharray='4 3'/>"
        )

    return ""


def render_bottom_bonus(tpl: dict, skill: str = "") -> str:
    # Disabled: bottom bonus speech bubbles overlap worksheet rows and inject off-topic prompts.
    return ""


def render_footer(tpl: dict, n: int, brand: dict | None = None) -> str:
    fstyle = tpl.get("footer_style") or "classic"
    store = _store_name(brand)
    if fstyle == "motivational_star":
        return (
            "<line x1='38' y1='978' x2='778' y2='978' stroke='#ccc' stroke-width='1.2'/>"
            + _txt(374, 1009, "Keep Practicing, Keep Growing!", 16, "middle", "Fredoka", "600", "#111")
            + _doodle_star(516, 1003, 9, "#111")
            + "<circle cx='748' cy='1001' r='16' fill='#fff' stroke='#111' stroke-width='2'/>"
            + "<circle cx='742' cy='997' r='2.2' fill='#111'/><circle cx='754' cy='997' r='2.2' fill='#111'/>"
            + "<path d='M741,1005 Q748,1012 755,1005' fill='none' stroke='#111' stroke-width='2' stroke-linecap='round'/>"
            + _txt(54, 1012, f"© {store}", 11, "start", "Andika", "400", "#555")
            + _txt(718, 1012, str(n), 11, "end", "Andika", "400", "#555")
        )
    if fstyle == "doodle_bottom":
        return (
            _txt(120, 1018, f"© {store}", 11, "start", "Andika", "400", "#555")
            + _txt(696, 1018, str(n), 11, "end", "Andika", "400", "#555")
        )
    if fstyle == "inside_minimal":
        return (
            _txt(408, 1022, f"© {store}", 12, "middle", "Andika", "400", "#555")
            + _txt(756, 1022, str(n), 12, "end", "Andika", "400", "#555")
        )
    return (
        _txt(408, 1010, f"© {store}", 13, "middle", "Andika", "400", "#444")
        + _txt(752, 1010, str(n), 13, "end", "Andika", "400", "#444")
    )


def wrap_activity_svg(
    inner_body: str,
    n: int,
    title: str,
    instr: str,
    *,
    skill: str = "",
    subtitle: str = "",
    template: dict | None = None,
    brand: dict | None = None,
    key_overlay: str = "",
    atype: str = "",
) -> str:
    """Wrap an existing packet.py activity body inside the active template frame/header/footer."""
    tpl = template or resolve_active_template()
    wb = tpl.get("work_box") or {"x": 50, "y": 182, "w": 716, "h": 808}
    src_x, src_y, src_w, src_h = 50.0, 182.0, 716.0, 808.0
    scale = min(wb["w"] / src_w, wb["h"] / src_h, 1.0)
    dst_w = src_w * scale
    dst_h = src_h * scale
    tx = wb["x"] + (wb["w"] - dst_w) / 2.0 - src_x * scale
    ty = wb["y"] + (wb["h"] - dst_h) / 2.0 - src_y * scale

    frame_svg = render_page_frame(tpl, brand)
    header_svg = render_header(tpl, title, instr, skill=skill, subtitle=subtitle, brand=brand, atype=atype)
    bonus_svg = render_bottom_bonus(tpl, skill=skill)
    footer_svg = render_footer(tpl, n, brand)

    transformed = (
        f"<g transform='translate({tx:.2f},{ty:.2f}) scale({scale:.4f})'>"
        f"{inner_body}{key_overlay}</g>"
    )
    return (
        f"<svg xmlns='http://www.w3.org/2000/svg' width='{W}' height='{H}' viewBox='0 0 {W} {H}'>"
        f"{frame_svg}{header_svg}{transformed}{bonus_svg}{footer_svg}</svg>"
    )


# ================================================================ Multisection Ref 7 Skin
def ms_branded_css() -> str:
    """CSS overrides for multisection.py when multi-section-branded is active."""
    return """
.ms-branded.page{padding:28px 34px 26px 34px;background:#fff;position:relative}
.ms-branded .frame{inset:24px;border:2.6px solid #111;border-radius:18px;box-shadow:none;background:none}
.ms-branded .msb-hd{display:grid;grid-template-columns:138px 1fr 196px;align-items:center;gap:10px;padding:6px 10px 8px 10px;border-bottom:1.4px dashed #999;margin-bottom:8px;position:relative;z-index:2}
.ms-branded .msb-logo{display:flex;align-items:center;justify-content:center;height:82px}
.ms-branded .msb-logo img{max-width:130px;max-height:78px;object-fit:contain}
.ms-branded .msb-mid{text-align:center}
.ms-branded .msb-title{font-family:'Fredoka',sans-serif;font-weight:700;font-size:32px;line-height:1.05;color:#111;letter-spacing:0.5px;text-transform:uppercase}
.ms-branded .msb-rib{display:inline-block;margin-top:4px;padding:3px 20px;border:2px solid #111;font-family:'Fredoka',sans-serif;font-weight:700;font-size:13px;letter-spacing:0.8px;text-transform:uppercase;background:#fff;position:relative}
.ms-branded .msb-meta{border:1.6px dashed #111;border-radius:12px;padding:9px 12px;font-family:'Fredoka',sans-serif;font-size:13px;font-weight:600;line-height:2.1}
.ms-branded .msb-meta .ml{display:flex;align-items:baseline;gap:6px}
.ms-branded .msb-meta .ml i{flex:1;border-bottom:1.4px solid #111;height:1px}
.ms-branded .rows{gap:8px;padding:0 6px}
.ms-branded .sec{border:1.5px solid #d4d4d4;border-radius:10px;box-shadow:none;background:#fff}
.ms-branded .sec-h{background:#f7f7f7;border-bottom:1.2px solid #e0e0e0;font-family:'Fredoka',sans-serif;font-weight:700;color:#111}
.ms-branded .msb-ft{display:flex;align-items:center;justify-content:center;gap:8px;border-top:1.2px solid #ccc;margin:6px 6px 0 6px;padding-top:6px;font-family:'Fredoka',sans-serif;font-weight:600;font-size:15px;color:#111;position:relative;z-index:2}
.ms-branded .msb-smile{position:absolute;right:10px;top:4px;width:26px;height:26px}
.ms-branded .cp{font-size:10px;color:#666;margin-top:2px}
"""


def ms_branded_header_html(spec: dict, brand: dict | None = None) -> str:
    b = _brand_dict(brand)
    title = esc(str(spec.get("title") or "PHONICS").strip())
    sub = esc(str(spec.get("header", {}).get("subtitle") or "PRACTICE WORKSHEET").strip())
    logo_svg = _seller_logo_block(0, 0, 134, 84, b)
    logo_html = f"<svg viewBox='0 0 134 84' width='134' height='84'>{logo_svg}</svg>"
    return (
        "<div class='msb-hd'>"
        f"<div class='msb-logo'>{logo_html}</div>"
        f"<div class='msb-mid'><div class='msb-title'>{title}</div><div class='msb-rib'>{sub}</div></div>"
        "<div class='msb-meta'>"
        "<div class='ml'><span>Name:</span><i></i></div>"
        "<div class='ml'><span>Date:</span><i></i></div>"
        "</div>"
        "</div>"
    )


def ms_branded_footer_html() -> str:
    return (
        "<div class='ft msb-ft'>"
        "<span>Keep Practicing, Keep Growing!</span>"
        "<svg width='18' height='18' viewBox='0 0 24 24'>" + _doodle_star(12, 12, 10, "#111") + "</svg>"
        "<svg class='msb-smile' viewBox='0 0 36 36'>"
        "<circle cx='18' cy='18' r='15' fill='#fff' stroke='#111' stroke-width='2.2'/>"
        "<circle cx='13' cy='14' r='2.2' fill='#111'/><circle cx='23' cy='14' r='2.2' fill='#111'/>"
        "<path d='M11,22 Q18,29 25,22' fill='none' stroke='#111' stroke-width='2.2' stroke-linecap='round'/>"
        "</svg>"
        "</div>"
    )


# ================================================================ Sample Icons for Live Previews
def _ic_hat(cx: float, cy: float) -> str:
    return (
        f"<g transform='translate({cx:.1f},{cy:.1f})'>"
        "<path d='M-24,6 C-24,-18 24,-18 24,6 Z' fill='#fff' stroke='#111' stroke-width='2'/>"
        "<ellipse cx='0' cy='8' rx='36' ry='10' fill='#fff' stroke='#111' stroke-width='2'/>"
        "<path d='M-22,2 Q0,8 22,2' fill='none' stroke='#111' stroke-width='1.8'/>"
        "<circle cx='14' cy='5' r='4' fill='#fff' stroke='#111' stroke-width='1.7'/>"
        "<path d='M18,5 L26,1 L24,11 Z M10,5 L3,1 L5,11 Z' fill='#fff' stroke='#111' stroke-width='1.6'/>"
        "</g>"
    )


def _ic_ram(cx: float, cy: float) -> str:
    return (
        f"<g transform='translate({cx:.1f},{cy:.1f})'>"
        "<ellipse cx='-4' cy='4' rx='24' ry='15' fill='#fff' stroke='#111' stroke-width='2'/>"
        "<circle cx='20' cy='-2' r='11' fill='#fff' stroke='#111' stroke-width='2'/>"
        "<path d='M14,-11 C2,-20 -2,-2 10,-4 C14,-5 12,-10 8,-8' fill='none' stroke='#111' stroke-width='2.2' stroke-linecap='round'/>"
        "<circle cx='24' cy='-4' r='1.8' fill='#111'/>"
        "<line x1='-16' y1='17' x2='-16' y2='26' stroke='#111' stroke-width='2.2'/>"
        "<line x1='-6' y1='18' x2='-6' y2='26' stroke='#111' stroke-width='2.2'/>"
        "<line x1='8' y1='18' x2='8' y2='26' stroke='#111' stroke-width='2.2'/>"
        "</g>"
    )


def _ic_mat(cx: float, cy: float) -> str:
    return (
        f"<g transform='translate({cx:.1f},{cy:.1f})'>"
        "<path d='M-18,-8 L30,-8 L18,14 L-30,14 Z' fill='#fff' stroke='#111' stroke-width='2' stroke-linejoin='round'/>"
        "<ellipse cx='-22' cy='3' rx='10' ry='12' fill='#fff' stroke='#111' stroke-width='2'/>"
        "<path d='M-22,-3 C-16,-3 -16,9 -22,9 C-26,9 -26,1 -21,1' fill='none' stroke='#111' stroke-width='1.8'/>"
        "</g>"
    )


def _ic_mad(cx: float, cy: float) -> str:
    return (
        f"<g transform='translate({cx:.1f},{cy:.1f})'>"
        "<circle cx='0' cy='2' r='22' fill='#fff' stroke='#111' stroke-width='2'/>"
        "<line x1='-12' y1='-6' x2='-3' y2='-2' stroke='#111' stroke-width='2.2' stroke-linecap='round'/>"
        "<line x1='12' y1='-6' x2='3' y2='-2' stroke='#111' stroke-width='2.2' stroke-linecap='round'/>"
        "<circle cx='-7' cy='0' r='2.5' fill='#111'/><circle cx='7' cy='0' r='2.5' fill='#111'/>"
        "<path d='M-9,13 Q0,6 9,13' fill='none' stroke='#111' stroke-width='2.2' stroke-linecap='round'/>"
        "</g>"
    )


def _ic_bag(cx: float, cy: float) -> str:
    return (
        f"<g transform='translate({cx:.1f},{cy:.1f})'>"
        "<path d='M-10,-14 C-10,-26 10,-26 10,-14' fill='none' stroke='#111' stroke-width='2.2'/>"
        "<rect x='-20' y='-14' width='40' height='36' rx='5' fill='#fff' stroke='#111' stroke-width='2'/>"
        "<circle cx='-7' cy='4' r='2' fill='#111'/><circle cx='7' cy='4' r='2' fill='#111'/>"
        "<path d='M-3,8 Q0,11 3,8' fill='none' stroke='#111' stroke-width='1.6'/>"
        "</g>"
    )


def _ic_bed(cx: float, cy: float) -> str:
    return (
        f"<g transform='translate({cx:.1f},{cy:.1f})'>"
        "<line x1='-26' y1='-14' x2='-26' y2='18' stroke='#111' stroke-width='2.4'/>"
        "<line x1='26' y1='-2' x2='26' y2='18' stroke='#111' stroke-width='2.4'/>"
        "<rect x='-26' y='-2' width='52' height='14' rx='2' fill='#fff' stroke='#111' stroke-width='2'/>"
        "<rect x='-22' y='-10' width='16' height='8' rx='3' fill='#fff' stroke='#111' stroke-width='1.8'/>"
        "</g>"
    )


def _ic_dog(cx: float, cy: float) -> str:
    return (
        f"<g transform='translate({cx:.1f},{cy:.1f})'>"
        "<ellipse cx='0' cy='10' rx='16' ry='11' fill='#fff' stroke='#111' stroke-width='2'/>"
        "<ellipse cx='-18' cy='-6' rx='6' ry='11' fill='#fff' stroke='#111' stroke-width='2'/>"
        "<ellipse cx='18' cy='-6' rx='6' ry='11' fill='#fff' stroke='#111' stroke-width='2'/>"
        "<circle cx='0' cy='-6' r='14' fill='#fff' stroke='#111' stroke-width='2'/>"
        "<circle cx='-5' cy='-8' r='2' fill='#111'/><circle cx='5' cy='-8' r='2' fill='#111'/>"
        "<ellipse cx='0' cy='-3' rx='3' ry='2' fill='#111'/>"
        "</g>"
    )


def _ic_pig(cx: float, cy: float) -> str:
    return (
        f"<g transform='translate({cx:.1f},{cy:.1f})'>"
        "<ellipse cx='0' cy='2' rx='22' ry='15' fill='#fff' stroke='#111' stroke-width='2'/>"
        "<ellipse cx='14' cy='2' rx='7' ry='5' fill='#fff' stroke='#111' stroke-width='1.8'/>"
        "<circle cx='12' cy='2' r='1.3' fill='#111'/><circle cx='16' cy='2' r='1.3' fill='#111'/>"
        "<circle cx='4' cy='-4' r='2' fill='#111'/>"
        "<line x1='-12' y1='16' x2='-12' y2='23' stroke='#111' stroke-width='2'/>"
        "<line x1='8' y1='16' x2='8' y2='23' stroke='#111' stroke-width='2'/>"
        "</g>"
    )


def _ic_cup(cx: float, cy: float) -> str:
    return (
        f"<g transform='translate({cx:.1f},{cy:.1f})'>"
        "<path d='M-18,-12 L14,-12 L12,14 Q-2,20 -16,14 Z' fill='#fff' stroke='#111' stroke-width='2'/>"
        "<path d='M14,-8 C24,-8 24,8 13,8' fill='none' stroke='#111' stroke-width='2.2'/>"
        "</g>"
    )


def _ic_fan(cx: float, cy: float) -> str:
    return (
        f"<g transform='translate({cx:.1f},{cy:.1f})'>"
        "<circle cx='0' cy='-4' r='17' fill='#fff' stroke='#111' stroke-width='2'/>"
        "<ellipse cx='0' cy='-12' rx='4' ry='7' fill='#fff' stroke='#111' stroke-width='1.5'/>"
        "<ellipse cx='0' cy='4' rx='4' ry='7' fill='#fff' stroke='#111' stroke-width='1.5'/>"
        "<ellipse cx='-8' cy='-4' rx='7' ry='4' fill='#fff' stroke='#111' stroke-width='1.5'/>"
        "<ellipse cx='8' cy='-4' rx='7' ry='4' fill='#fff' stroke='#111' stroke-width='1.5'/>"
        "<circle cx='0' cy='-4' r='3.5' fill='#111'/>"
        "<line x1='0' y1='13' x2='0' y2='21' stroke='#111' stroke-width='2.4'/>"
        "<ellipse cx='0' cy='22' rx='12' ry='3.5' fill='#fff' stroke='#111' stroke-width='2'/>"
        "</g>"
    )


def _ic_school(cx: float, cy: float) -> str:
    return (
        f"<g transform='translate({cx:.1f},{cy:.1f})'>"
        "<rect x='-24' y='-2' width='48' height='24' fill='#fff' stroke='#111' stroke-width='2'/>"
        "<polygon points='-28,-2 0,-20 28,-2' fill='#fff' stroke='#111' stroke-width='2'/>"
        "<rect x='-6' y='8' width='12' height='14' fill='#fff' stroke='#111' stroke-width='1.8'/>"
        "<circle cx='0' cy='-8' r='4.5' fill='#fff' stroke='#111' stroke-width='1.6'/>"
        "</g>"
    )


def _ic_bat(cx: float, cy: float) -> str:
    return (
        f"<g transform='translate({cx:.1f},{cy:.1f})'>"
        "<path d='M-28,-4 Q-16,-14 -8,-2 Q0,-10 8,-2 Q16,-14 28,-4 Q18,8 8,4 Q0,12 -8,4 Q-18,8 -28,-4 Z' fill='#fff' stroke='#111' stroke-width='1.9'/>"
        "<circle cx='-3' cy='-1' r='1.5' fill='#111'/><circle cx='3' cy='-1' r='1.5' fill='#111'/>"
        "</g>"
    )


def _ic_box(cx: float, cy: float) -> str:
    return (
        f"<g transform='translate({cx:.1f},{cy:.1f})'>"
        "<polygon points='-20,-6 0,-16 20,-6 0,4' fill='#fff' stroke='#111' stroke-width='1.9'/>"
        "<polygon points='-20,-6 0,4 0,20 -20,10' fill='#fff' stroke='#111' stroke-width='1.9'/>"
        "<polygon points='20,-6 0,4 0,20 20,10' fill='#fff' stroke='#111' stroke-width='1.9'/>"
        "</g>"
    )


def _ic_car(cx: float, cy: float) -> str:
    return (
        f"<g transform='translate({cx:.1f},{cy:.1f})'>"
        "<path d='M-24,6 L-22,-4 L-10,-12 L10,-12 L22,-4 L24,6 Z' fill='#fff' stroke='#111' stroke-width='2' stroke-linejoin='round'/>"
        "<circle cx='-13' cy='8' r='6' fill='#fff' stroke='#111' stroke-width='2'/>"
        "<circle cx='13' cy='8' r='6' fill='#fff' stroke='#111' stroke-width='2'/>"
        "</g>"
    )


def _primary_lines(x: float, y: float, w: float, gap: float = 18.0) -> str:
    return (
        f"<line x1='{x:.1f}' y1='{y:.1f}' x2='{x+w:.1f}' y2='{y:.1f}' stroke='#666' stroke-width='1.3'/>"
        f"<line x1='{x:.1f}' y1='{y+gap:.1f}' x2='{x+w:.1f}' y2='{y+gap:.1f}' stroke='#999' stroke-width='1.2' stroke-dasharray='5 4'/>"
        f"<line x1='{x:.1f}' y1='{y+2*gap:.1f}' x2='{x+w:.1f}' y2='{y+2*gap:.1f}' stroke='#111' stroke-width='1.6'/>"
    )


# ================================================================ Full-Page Live Preview Renderer
def render_preview_svg(template_id: str, brand: dict | None = None) -> str:
    """Render an authentic 816x1056 worksheet preview SVG for any of the 8 template packs."""
    tpl = get_template(template_id)
    tid = tpl["id"]
    store = _store_name(brand)

    if tid == "classic-default":
        body = (
            _txt(60, 62, "Name:", 20, "start", "Andika")
            + "<line x1='124' y1='64' x2='500' y2='64' stroke='#111' stroke-width='1.5'/>"
            + _txt(520, 62, "Date:", 20, "start", "Andika")
            + "<line x1='574' y1='64' x2='756' y2='64' stroke='#111' stroke-width='1.5'/>"
            + _txt(408, 116, "Trace and Write Short A", 36, "middle", "Andika", "700")
            + _txt(408, 154, "Read each word. Trace the dotted letters, then write it.", 21, "middle", "Andika", "700")
        )
        words = [("hat", _ic_hat), ("cat", lambda x, y: _doodle_cat(x, y, 0.95)), ("mat", _ic_mat), ("bag", _ic_bag)]
        for i, (w, ic) in enumerate(words):
            y = 200 + i * 186
            body += f"<rect x='60' y='{y}' width='696' height='158' rx='14' fill='none' stroke='#111' stroke-width='2.4'/>"
            body += ic(144, y + 78)
            body += f"<text x='360' y='{y+102}' font-family='TeachingPrintDotted' font-size='88' text-anchor='middle' fill='#222'>{w}</text>"
            body += _primary_lines(490, y + 50, 236, 24)
        body += _txt(408, 1022, f"© {store}", 15, "middle", "Andika") + _txt(756, 1022, "4", 15, "end", "Andika")
        return f"<svg xmlns='http://www.w3.org/2000/svg' width='{W}' height='{H}' viewBox='0 0 {W} {H}'><rect width='{W}' height='{H}' fill='#fff'/>{body}</svg>"

    if tid == "dashed-grid":
        frame = render_page_frame(tpl, brand)
        hdr = render_header(tpl, "Trace and Write", "Read the word. Trace it. Then write it.", skill="short a", brand=brand)
        tx, ty, tw, th = 58, 198, 700, 782
        c1, c2 = 230, 490
        tbl = [
            f"<rect x='{tx}' y='{ty}' width='{tw}' height='48' rx='12' fill='#F3F3F3' stroke='#111' stroke-width='2.2'/>",
            f"<rect x='{tx}' y='{ty}' width='{tw}' height='{th}' rx='14' fill='none' stroke='#111' stroke-width='2.4'/>",
            f"<line x1='{c1}' y1='{ty}' x2='{c1}' y2='{ty+th}' stroke='#111' stroke-width='2'/>",
            f"<line x1='{c2}' y1='{ty}' x2='{c2}' y2='{ty+th}' stroke='#111' stroke-width='2'/>",
            _txt((tx + c1) / 2, ty + 32, "Picture", 22, "middle", "Fredoka", "700"),
            _txt((c1 + c2) / 2, ty + 32, "Trace", 22, "middle", "Fredoka", "700"),
            _txt((c2 + tx + tw) / 2, ty + 32, "Write", 22, "middle", "Fredoka", "700"),
        ]
        rows = [
            ("hat", _ic_hat), ("ram", _ic_ram), ("mat", _ic_mat),
            ("mad", _ic_mad), ("cat", lambda x, y: _doodle_cat(x, y, 0.9)), ("bag", _ic_bag),
        ]
        rh = (th - 48) / len(rows)
        for i, (w, ic) in enumerate(rows):
            ry = ty + 48 + i * rh
            if i > 0:
                tbl.append(f"<line x1='{tx}' y1='{ry:.1f}' x2='{tx+tw}' y2='{ry:.1f}' stroke='#111' stroke-width='1.8'/>")
            tbl.append(ic((tx + c1) / 2, ry + rh / 2))
            tbl.append(_primary_lines(c1 + 30, ry + 26, c2 - c1 - 60, 26))
            tbl.append(f"<text x='{(c1+c2)/2:.1f}' y='{ry+76:.1f}' font-family='TeachingPrintDotted' font-size='84' text-anchor='middle' fill='#222'>{w}</text>")
            tbl.append(_primary_lines(c2 + 22, ry + 26, tx + tw - c2 - 44, 26))
        ft = render_footer(tpl, 4, brand)
        return f"<svg xmlns='http://www.w3.org/2000/svg' width='{W}' height='{H}' viewBox='0 0 {W} {H}'><rect width='{W}' height='{H}' fill='#fff'/>{frame}{hdr}{''.join(tbl)}{ft}</svg>"

    if tid == "classic-sharp-box":
        frame = render_page_frame(tpl, brand)
        hdr = render_header(tpl, "Reading Comprehension", "Read the short passage and answer the questions.", brand=brand)
        story = (
            "<rect x='54' y='204' width='708' height='318' fill='#fff' stroke='#111' stroke-width='3'/>"
            "<line x1='54' y1='266' x2='762' y2='266' stroke='#111' stroke-width='3'/>"
            + _txt(408, 248, "Fluffy the Cat", 36, "middle", "Fredoka", "600")
            + _txt(74, 330, "Fluffy is a cat.  She", 34, "start", "Andika")
            + _txt(74, 396, "likes to play.  Fluffy", 34, "start", "Andika")
            + _txt(74, 462, "can jump very high.", 34, "start", "Andika")
            + _doodle_cat(640, 412, 2.55)
        )
        qx, qy, qw, qh = 54, 548, 708, 430
        divx = 486
        qs = [
            ("1.", "What kind of animal is", "Fluffy?", ("dog", "cat")),
            ("2.", "What does she like to", "do?", ("play", "jump")),
            ("3.", "What can Fluffy do?", "", ("jump high", "walk")),
        ]
        qsvg = [
            f"<rect x='{qx}' y='{qy}' width='{qw}' height='{qh}' fill='#fff' stroke='#111' stroke-width='3'/>",
            f"<line x1='{divx}' y1='{qy}' x2='{divx}' y2='{qy+qh}' stroke='#111' stroke-width='3'/>",
        ]
        rh = qh / 3.0
        for i, (num, l1, l2, opts) in enumerate(qs):
            ry = qy + i * rh
            if i > 0:
                qsvg.append(f"<line x1='{qx}' y1='{ry:.1f}' x2='{qx+qw}' y2='{ry:.1f}' stroke='#111' stroke-width='3'/>")
            qsvg.append(_txt(qx + 16, ry + 56, num, 22, "start", "Andika", "700"))
            qsvg.append(_txt(qx + 48, ry + 56, l1, 27, "start", "Andika"))
            if l2:
                qsvg.append(_txt(qx + 48, ry + 96, l2, 27, "start", "Andika"))
            for j, opt in enumerate(opts):
                oy = ry + 48 + j * 54
                qsvg.append(f"<circle cx='{divx+38}' cy='{oy-8:.1f}' r='16' fill='#fff' stroke='#111' stroke-width='2.6'/>")
                qsvg.append(_txt(divx + 68, oy, opt, 27, "start", "Andika"))
        ft = render_footer(tpl, 4, brand)
        return f"<svg xmlns='http://www.w3.org/2000/svg' width='{W}' height='{H}' viewBox='0 0 {W} {H}'><rect width='{W}' height='{H}' fill='#fff'/>{frame}{hdr}{story}{''.join(qsvg)}{ft}</svg>"

    if tid == "playful-pill-rows":
        frame = render_page_frame(tpl, brand)
        hdr = render_header(tpl, "DO THEY RHYME? YES OR NO.", "Circle YES if the words rhyme. Circle NO if they do not.", brand=brand)
        pairs = [
            ("(1)", "cat / hat"), ("(2)", "dog / sun"), ("(3)", "pen / hen"), ("(4)", "fish / dish"),
            ("(5)", "cup / tree"), ("(6)", "ball / tall"), ("(7)", "red / bed"), ("(8)", "bee / car"),
        ]
        rows = []
        for i, (num, pair) in enumerate(pairs):
            ry = 258 + i * 78
            rows.append(f"<rect x='46' y='{ry}' width='724' height='64' rx='18' fill='#fff' stroke='#111' stroke-width='2.4'/>")
            rows.append(_txt(72, ry + 42, num, 28, "start", "Fredoka", "700"))
            rows.append(_txt(154, ry + 42, pair, 30, "start", "Fredoka", "700"))
            rows.append(f"<circle cx='490' cy='{ry+32}' r='18' fill='#fff' stroke='#111' stroke-width='2.4'/>")
            rows.append(_txt(522, ry + 41, "YES", 26, "start", "Fredoka", "700"))
            rows.append(f"<circle cx='638' cy='{ry+32}' r='18' fill='#fff' stroke='#111' stroke-width='2.4'/>")
            rows.append(_txt(670, ry + 41, "NO", 26, "start", "Fredoka", "700"))
        bonus = render_bottom_bonus(tpl, skill="BED")
        ft = render_footer(tpl, 4, brand)
        return f"<svg xmlns='http://www.w3.org/2000/svg' width='{W}' height='{H}' viewBox='0 0 {W} {H}'><rect width='{W}' height='{H}' fill='#fff'/>{frame}{hdr}{''.join(rows)}{bonus}{ft}</svg>"

    if tid == "doodle-margin-frame":
        frame = render_page_frame(tpl, brand)
        hdr = render_header(tpl, "RHYMING WORDS", "Say the picture word. Circle the word that rhymes!", brand=brand)
        items = [
            ("cat", "hat", "dog", lambda x, y: _doodle_cat(x, y, 0.92)),
            ("sun", "run", "cap", lambda x, y: _doodle_sun(x, y, 16, True)),
            ("bed", "red", "pig", _ic_bed),
            ("dog", "log", "fan", _ic_dog),
            ("pig", "wig", "cup", _ic_pig),
            ("cup", "pup", "bed", _ic_cup),
            ("fan", "man", "hen", _ic_fan),
        ]
        cards = []
        for i, (w, a, b_opt, ic) in enumerate(items):
            ry = 208 + i * 102
            cards.append(f"<rect x='110' y='{ry}' width='596' height='90' rx='14' fill='#fff' stroke='#111' stroke-width='2.3'/>")
            cards.append(ic(178, ry + 45))
            cards.append(_txt(292, ry + 56, w, 34, "middle", "Fredoka", "600"))
            cards.append(f"<rect x='364' y='{ry+12}' width='152' height='66' rx='10' fill='#fff' stroke='#111' stroke-width='2'/>")
            cards.append(_txt(440, ry + 56, a, 32, "middle", "Fredoka", "600"))
            cards.append(f"<rect x='534' y='{ry+12}' width='152' height='66' rx='10' fill='#fff' stroke='#111' stroke-width='2'/>")
            cards.append(_txt(610, ry + 56, b_opt, 32, "middle", "Fredoka", "600"))
        ft = render_footer(tpl, 4, brand)
        return f"<svg xmlns='http://www.w3.org/2000/svg' width='{W}' height='{H}' viewBox='0 0 {W} {H}'><rect width='{W}' height='{H}' fill='#fff'/>{frame}{hdr}{''.join(cards)}{ft}</svg>"

    if tid == "scalloped-ribbon":
        frame = render_page_frame(tpl, brand)
        hdr = render_header(
            tpl,
            "Months of the Year",
            "Read each month. Trace the dotted word. Then write the month on the line by yourself.",
            skill="See It, Trace It, Write It!",
            brand=brand,
        )
        tx, ty, tw, th = 58, 258, 700, 720
        c1, c2 = 280, 520
        months = [
            "January", "February", "March", "April", "May", "June",
            "July", "August", "September", "October", "November", "December",
        ]
        tbl = [
            f"<rect x='{tx}' y='{ty}' width='{tw}' height='44' rx='12' fill='#EAEAEA' stroke='#111' stroke-width='2.2'/>",
            f"<rect x='{tx}' y='{ty}' width='{tw}' height='{th}' rx='14' fill='none' stroke='#111' stroke-width='2.4'/>",
            f"<line x1='{c1}' y1='{ty}' x2='{c1}' y2='{ty+th}' stroke='#111' stroke-width='2'/>",
            f"<line x1='{c2}' y1='{ty}' x2='{c2}' y2='{ty+th}' stroke='#111' stroke-width='2'/>",
            _txt((tx + c1) / 2, ty + 30, "See It!", 24, "middle", "Fredoka", "700"),
            _txt((c1 + c2) / 2, ty + 30, "Trace It!", 24, "middle", "Fredoka", "700"),
            _txt((c2 + tx + tw) / 2, ty + 30, "Write It!", 24, "middle", "Fredoka", "700"),
        ]
        rh = (th - 44) / len(months)
        for i, m in enumerate(months):
            ry = ty + 44 + i * rh
            if i > 0:
                tbl.append(f"<line x1='{tx}' y1='{ry:.1f}' x2='{tx+tw}' y2='{ry:.1f}' stroke='#111' stroke-width='1.5'/>")
            tbl.append(_txt((tx + c1) / 2, ry + 38, m, 26, "middle", "Fredoka", "700"))
            tbl.append(f"<text x='{(c1+c2)/2:.1f}' y='{ry+41:.1f}' font-family='TeachingPrintDotted' font-size='44' text-anchor='middle' fill='#222'>{m}</text>")
            tbl.append(f"<line x1='{c2+18}' y1='{ry+40:.1f}' x2='{tx+tw-18}' y2='{ry+40:.1f}' stroke='#111' stroke-width='2'/>")
        ft = render_footer(tpl, 4, brand)
        return f"<svg xmlns='http://www.w3.org/2000/svg' width='{W}' height='{H}' viewBox='0 0 {W} {H}'><rect width='{W}' height='{H}' fill='#fff'/>{frame}{hdr}{''.join(tbl)}{ft}</svg>"

    if tid == "clean-classroom-rows":
        frame = render_page_frame(tpl, brand)
        hdr = render_header(tpl, "Build a Sentence", "Put the words in order and write the sentence.", brand=brand)
        items = [
            ("1.", "six  /  I  /  am  /  .", lambda x, y: _doodle_kid_head(x, y, False)),
            ("2.", "happy  /  am  /  I  /  .", lambda x, y: _doodle_sun(x, y, 16, True)),
            ("3.", "boy  /  a  /  I  /  am  /  .", lambda x, y: _doodle_kid_head(x, y, False)),
            ("4.", "girl  /  am  /  a  /  I  /  .", lambda x, y: _doodle_kid_head(x, y, True)),
            ("5.", "Ben  /  is  /  My  /  name  /  .", lambda x, y: _doodle_star(x, y, 18, "#fff")),
            ("6.", "school  /  I  /  like  /  .", _ic_school),
            ("7.", "family  /  love  /  my  /  I  /  .", lambda x, y: _doodle_flower(x, y, 13, True)),
        ]
        cards = []
        for i, (num, scr, ic) in enumerate(items):
            ry = 192 + i * 114
            cards.append(f"<rect x='54' y='{ry}' width='708' height='104' rx='12' fill='#fff' stroke='#111' stroke-width='2.1'/>")
            cards.append(f"<line x1='224' y1='{ry}' x2='224' y2='{ry+104}' stroke='#111' stroke-width='1.8'/>")
            cards.append(_txt(70, ry + 32, num, 24, "start", "Fredoka", "700"))
            cards.append(ic(148, ry + 54))
            cards.append(_txt(246, ry + 34, scr, 24, "start", "Fredoka", "600"))
            cards.append(_primary_lines(246, ry + 52, 496, 18))
        ft = render_footer(tpl, 4, brand)
        return f"<svg xmlns='http://www.w3.org/2000/svg' width='{W}' height='{H}' viewBox='0 0 {W} {H}'><rect width='{W}' height='{H}' fill='#fff'/>{frame}{hdr}{''.join(cards)}{ft}</svg>"

    # multi-section-branded (Ref 7: Phonics Beginners Worksheet)
    frame = render_page_frame(tpl, brand)
    hdr = render_header(tpl, "PHONICS", "", skill="BEGINNERS WORKSHEET", brand=brand)
    sec = []
    sec.append(_txt(52, 168, "1.  Circle the beginning sound.", 17, "start", "Fredoka", "700"))
    s1_icons = [_doodle_apple, _ic_car, lambda x, y: _doodle_cat(x, y, 0.85), _ic_dog, _ic_pig]
    for i, ic in enumerate(s1_icons):
        bx = 52 + i * 144
        sec.append(f"<rect x='{bx}' y='180' width='132' height='108' rx='12' fill='#fff' stroke='#111' stroke-width='1.6'/>")
        sec.append(ic(bx + 66, 224))
        sec.append(_txt(bx + 66, 276, "a   b   c", 20, "middle", "Fredoka", "600"))
    sec.append("<line x1='38' y1='302' x2='778' y2='302' stroke='#bbb' stroke-width='1.1' stroke-dasharray='4 3'/>")

    sec.append(_txt(52, 326, "2.  Write the missing letter.", 17, "start", "Fredoka", "700"))
    s2 = [("b _ t", _ic_bat), ("p _ n", lambda x, y: _doodle_pencil(x, y, -35, 0.85)), ("c _ p", _ic_cup), ("d _ g", _ic_dog), ("b _ d", _ic_bed)]
    for i, (lbl, ic) in enumerate(s2):
        bx = 52 + i * 144
        sec.append(f"<rect x='{bx}' y='338' width='132' height='102' rx='12' fill='#fff' stroke='#111' stroke-width='1.6'/>")
        sec.append(ic(bx + 66, 378))
        sec.append(_txt(bx + 66, 428, lbl, 22, "middle", "Fredoka", "600"))
    sec.append("<line x1='38' y1='454' x2='778' y2='454' stroke='#bbb' stroke-width='1.1' stroke-dasharray='4 3'/>")

    sec.append("<line x1='408' y1='454' x2='408' y2='724' stroke='#bbb' stroke-width='1.1'/>")
    sec.append(_txt(52, 478, "3.  Match the word to the picture.", 16, "start", "Fredoka", "700"))
    s3_words = ["cat", "hat", "pig", "sun", "pen"]
    s3_icons = [
        lambda x, y: _doodle_sun(x, y, 12, True),
        lambda x, y: _doodle_pencil(x, y, -35, 0.72),
        lambda x, y: _doodle_cat(x, y, 0.58),
        _ic_pig,
        _ic_hat,
    ]
    sec.append("<rect x='54' y='492' width='134' height='216' rx='8' fill='#fff' stroke='#111' stroke-width='1.5'/>")
    sec.append("<line x1='92' y1='492' x2='92' y2='708' stroke='#111' stroke-width='1.3'/>")
    for i, (w, ic) in enumerate(zip(s3_words, s3_icons)):
        ry = 492 + i * 43.2
        if i > 0:
            sec.append(f"<line x1='54' y1='{ry:.1f}' x2='188' y2='{ry:.1f}' stroke='#111' stroke-width='1.2'/>")
        sec.append(_txt(73, ry + 28, str(i + 1), 16, "middle", "Fredoka", "600"))
        sec.append(_txt(140, ry + 28, w, 18, "middle", "Fredoka", "600"))
        sec.append(f"<circle cx='204' cy='{ry+22:.1f}' r='3.5' fill='#111'/>")
        sec.append(f"<circle cx='298' cy='{ry+22:.1f}' r='3.5' fill='#111'/>")
        sec.append(f"<g transform='translate(348,{ry+22:.1f}) scale(0.65)'>{ic(0, 0)}</g>")

    sec.append(_txt(424, 478, "4.  Circle the correct word.", 16, "start", "Fredoka", "700"))
    s4 = [
        ("cat", "cot", lambda x, y: _doodle_cat(x, y, 0.52)),
        ("bed", "bad", _ic_bed),
        ("mug", "mag", _ic_cup),
        ("pig", "peg", _ic_pig),
        ("pen", "pan", lambda x, y: _doodle_pencil(x, y, -35, 0.65)),
    ]
    sec.append("<rect x='424' y='492' width='340' height='216' rx='8' fill='#fff' stroke='#111' stroke-width='1.5'/>")
    sec.append("<line x1='456' y1='492' x2='456' y2='708' stroke='#111' stroke-width='1.2'/>")
    sec.append("<line x1='556' y1='492' x2='556' y2='708' stroke='#111' stroke-width='1.2'/>")
    sec.append("<line x1='660' y1='492' x2='660' y2='708' stroke='#111' stroke-width='1.2'/>")
    for i, (w1, w2, ic) in enumerate(s4):
        ry = 492 + i * 43.2
        if i > 0:
            sec.append(f"<line x1='424' y1='{ry:.1f}' x2='764' y2='{ry:.1f}' stroke='#111' stroke-width='1.2'/>")
        sec.append(_txt(440, ry + 28, str(i + 1), 16, "middle", "Fredoka", "600"))
        sec.append(f"<g transform='translate(506,{ry+22:.1f}) scale(0.62)'>{ic(0, 0)}</g>")
        sec.append(_txt(608, ry + 28, w1, 18, "middle", "Fredoka", "600"))
        sec.append(_txt(712, ry + 28, w2, 18, "middle", "Fredoka", "600"))
    sec.append("<line x1='38' y1='724' x2='778' y2='724' stroke='#bbb' stroke-width='1.1' stroke-dasharray='4 3'/>")

    sec.append(_txt(52, 748, "5.  Read and write the words.", 17, "start", "Fredoka", "700"))
    s5_icons = [_ic_box, _ic_car, _ic_dog, _ic_fan, _ic_bed]
    for i, ic in enumerate(s5_icons):
        bx = 52 + i * 144
        sec.append(f"<rect x='{bx}' y='760' width='132' height='118' rx='12' fill='#fff' stroke='#111' stroke-width='1.6'/>")
        sec.append(ic(bx + 66, 798))
        sec.append(_primary_lines(bx + 14, 832, 104, 15))
    sec.append("<line x1='38' y1='894' x2='778' y2='894' stroke='#bbb' stroke-width='1.1' stroke-dasharray='4 3'/>")

    sec.append(_txt(52, 918, "6.  Write any 5 CVC words.", 17, "start", "Fredoka", "700"))
    for i in range(5):
        lx = 54 + i * 144
        sec.append(_txt(lx, 954, f"{i+1}.", 16, "start", "Fredoka", "600"))
        sec.append(f"<line x1='{lx+22}' y1='956' x2='{lx+128}' y2='956' stroke='#111' stroke-width='1.5'/>")

    ft = render_footer(tpl, 4, brand)
    return f"<svg xmlns='http://www.w3.org/2000/svg' width='{W}' height='{H}' viewBox='0 0 {W} {H}'><rect width='{W}' height='{H}' fill='#fff'/>{frame}{hdr}{''.join(sec)}{ft}</svg>"


def render_preview_html(template_id: str, brand: dict | None = None) -> str:
    svg_markup = render_preview_svg(template_id, brand=brand)
    return (
        "<!doctype html><html><head><meta charset='utf-8'><style>"
        + font_css()
        + extra_font_css()
        + "@page{size:8.5in 11in;margin:0}html,body{margin:0;padding:0;background:#fff;width:816px;height:1056px;overflow:hidden}"
        "svg{display:block;width:816px;height:1056px}</style></head><body>"
        + svg_markup
        + "</body></html>"
    )


def render_preview_png(template_id: str, out_path: Path, brand: dict | None = None) -> Path:
    """Render a crisp PNG preview of the template via Playwright Chromium."""
    from .common import _get_browser
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    html = render_preview_html(template_id, brand=brand)
    tmp_html = out_path.with_suffix(".preview.html")
    tmp_html.write_text(html, encoding="utf-8")
    b = _get_browser()
    ctx = b.new_context(viewport={"width": W, "height": H}, device_scale_factor=1.5)
    pg = ctx.new_page()
    try:
        pg.goto(tmp_html.resolve().as_uri(), wait_until="load")
        pg.evaluate("() => document.fonts.ready")
        pg.screenshot(path=str(out_path), type="png")
    finally:
        ctx.close()
        try:
            tmp_html.unlink()
        except OSError:
            pass
    return out_path
