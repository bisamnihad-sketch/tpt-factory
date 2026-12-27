"""Reusable Admin-assigned Brand Template presets & Brand Customizer for iTPT.

Presets live as JSON files in /opt/tpt/TPT/shared/brand_templates/.
Applying or customizing a preset merges its signature/palette/typography/badges into a user's
brand.json while strictly preserving that user's store_name, copyright, logo, tpt_url, and references.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
PRESETS_DIR = ROOT / "shared" / "brand_templates"
PREVIEW_KIT = ROOT / "shared" / "brand-preview"

CURATED_PALETTES = [
    {"id": "ocean-teal", "name": "Ocean Teal & Gold", "primary": "#0A5C70", "dark": "#072F3B", "accent": "#FF9F1C", "text": "#FFFFFF"},
    {"id": "berry-plum", "name": "Berry Plum & Gold", "primary": "#4A1962", "dark": "#2D0E3D", "accent": "#FFB703", "text": "#FFFFFF"},
    {"id": "soft-coral", "name": "Soft Coral Red", "primary": "#CC4E4E", "dark": "#962E2E", "accent": "#F4B956", "text": "#FFFFFF"},
    {"id": "royal-sapphire", "name": "Royal Sapphire", "primary": "#1B3B6F", "dark": "#10254A", "accent": "#F5A623", "text": "#FFFFFF"},
    {"id": "mint-sky", "name": "Mint & Sky", "primary": "#C4ECFA", "dark": "#105676", "accent": "#1DAD92", "text": "#0C364E"},
    {"id": "crimson-yellow", "name": "Crimson & Yellow", "primary": "#C82333", "dark": "#8C1620", "accent": "#FFC72C", "text": "#FFFFFF"},
    {"id": "deep-indigo", "name": "Deep Indigo & Gold", "primary": "#2E266D", "dark": "#1C1647", "accent": "#F7B538", "text": "#FFFFFF"},
    {"id": "terracotta-slate", "name": "Terracotta & Slate", "primary": "#1E242B", "dark": "#11151A", "accent": "#E05A47", "text": "#FFFFFF"},
]

GRADE_BADGE_OPTIONS = [
    {"id": "default", "label": "Template Default"},
    {"id": "scalloped", "label": "Scalloped Seal"},
    {"id": "pill", "label": "Rounded Pill"},
    {"id": "plain", "label": "Plain Text"},
    {"id": "off", "label": "Off (Hide Grade)"},
]

PILL_SHAPE_OPTIONS = [
    {"id": "pill", "label": "Pill (Full Capsule)"},
    {"id": "rounded", "label": "Rounded Box"},
    {"id": "sharp", "label": "Sharp Tag"},
]

_EXCLUDED_COVER_FONTS = {"TeachingPrintDotted", "TeachingPrintDottedLined"}


def list_verified_fonts(extra_dirs=()) -> list[dict]:
    """Return all verified installed/bundled fonts available to PIL (plus optional user fonts)."""
    from . import layouts as L

    avail = L.available_fonts(extra_dirs)
    out = []
    for name in sorted(avail.keys()):
        if name in _EXCLUDED_COVER_FONTS:
            continue
        out.append({"id": name, "label": name})
    return out


def list_brand_templates() -> list[dict]:
    if not PRESETS_DIR.is_dir():
        return []
    out = []
    for f in sorted(PRESETS_DIR.glob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            if isinstance(d, dict) and d.get("id"):
                out.append(d)
        except Exception:
            continue
    out.sort(key=lambda x: (int(x.get("order", 99)), str(x.get("id", ""))))
    return out


def get_brand_template(template_id: str) -> dict | None:
    tid = (template_id or "").strip()
    if not tid:
        return None
    for t in list_brand_templates():
        if t.get("id") == tid:
            return t
    return None


def is_valid_brand_template(template_id: str) -> bool:
    return get_brand_template(template_id) is not None


def _auto_ink_hex(bg_hex: str) -> str:
    h = (bg_hex or "#000000").lstrip("#")
    if len(h) != 6:
        return "#FFFFFF"
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return "#181C24" if (0.299 * r + 0.587 * g + 0.114 * b) > 148 else "#FFFFFF"


def build_customized_signature(template_id: str, custom: dict | None = None, extra_dirs=()) -> dict:
    """Build a strictly validated signature dict for a template + optional Admin Customizer overrides."""
    from . import brand_profile as BP

    tpl = get_brand_template(template_id)
    if not tpl:
        raise ValueError(f"unknown brand template: {template_id}")

    base_sig = json.loads(json.dumps(tpl.get("signature") or {}))
    c = custom if isinstance(custom, dict) else {}

    # 1. Color Palette overrides
    pal_on = bool(c.get("palette_override"))
    if pal_on:
        cols = dict(base_sig.get("colors") or {})
        pal_in = c.get("palette") if isinstance(c.get("palette"), dict) else c
        p_hex = str(pal_in.get("primary") or "").strip().upper()
        d_hex = str(pal_in.get("dark") or pal_in.get("footer_bg") or "").strip().upper()
        a_hex = str(pal_in.get("accent") or "").strip().upper()
        t_hex = str(pal_in.get("text") or pal_in.get("title_text") or "").strip().upper()
        if BP.HEX_RX.match(p_hex):
            cols["primary"] = p_hex
        if BP.HEX_RX.match(d_hex):
            cols["footer_bg"] = d_hex
            cols["ink"] = d_hex
            cols["footer_text"] = _auto_ink_hex(d_hex)
        if BP.HEX_RX.match(a_hex):
            cols["accent"] = a_hex
            cols["accent_text"] = _auto_ink_hex(a_hex)
        if BP.HEX_RX.match(t_hex):
            cols["title_text"] = t_hex
        base_sig["colors"] = cols
        base_sig["palette_override"] = True
    else:
        base_sig["palette_override"] = False

    # 2. Fonts (validated against verified fonts)
    verified = {f["id"] for f in list_verified_fonts(extra_dirs)}
    tf = str(c.get("title_font") or "").strip()
    if tf and tf.lower() != "default" and tf in verified:
        base_sig["title_font"] = tf
    bf = str(c.get("body_font") or "").strip()
    if bf and bf.lower() != "default" and bf in verified:
        base_sig["body_font"] = bf

    # 3. Badges & Pills
    gbs = str(c.get("grade_badge_style") or "default").strip().lower()
    if gbs in BP.GRADE_BADGE_STYLES:
        base_sig["grade_badge_style"] = gbs
    ps = str(c.get("pill_shape") or "pill").strip().lower()
    if ps in BP.PILL_SHAPES:
        base_sig["pill_shape"] = ps
    if "show_answer_keys" in c:
        base_sig["show_answer_keys"] = bool(c.get("show_answer_keys"))
    else:
        base_sig["show_answer_keys"] = True

    mt = str(c.get("marketing_top") or "").strip()[:100]
    if mt:
        base_sig["marketing_top"] = mt
    else:
        base_sig.pop("marketing_top", None)

    ms = str(c.get("marketing_sub") or "").strip()[:100]
    if ms:
        base_sig["marketing_sub"] = ms
    else:
        base_sig.pop("marketing_sub", None)

    sig = BP.clean_signature(base_sig)
    if not sig:
        raise ValueError(f"brand template {template_id} produced invalid signature")
    sig["source"] = "brand-customizer" if pal_on or gbs != "default" or ps != "pill" or not sig.get("show_answer_keys", True) or mt or ms else "brand-template"
    sig["hand"] = False
    return sig


def _merge_sig_into_profile(profile: dict | None, template_id: str, sig: dict, is_owner: bool = False, lock: bool = False) -> dict:
    from . import brand_profile as BP

    base = BP.normalise(profile if isinstance(profile, dict) else {})
    preserved = {}
    for k in BP.LOCKED_IDENTITY_KEYS:
        if k in base and base[k] not in (None, "", []):
            preserved[k] = base[k]

    out = dict(base)
    out["signature"] = sig
    out["brand_template_id"] = template_id
    if is_owner:
        out["signature_owner"] = True
    if lock:
        out["brand_locked"] = True
        out["brand_customized_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    cols = sig.get("colors") or {}
    for flat, key in (
        ("header_color", "primary"),
        ("strip_color", "accent"),
        ("strip_text_color", "accent_text"),
        ("ink_color", "ink"),
    ):
        v = (cols.get(key) or "").strip().upper()
        if BP.HEX_RX.match(v):
            out[flat] = v
    tf = (sig.get("title_font") or "").strip()
    bf = (sig.get("body_font") or "").strip()
    if tf and BP._FONT_RX.match(tf):
        out["heading_font"] = tf
    if bf and BP._FONT_RX.match(bf):
        out["body_font"] = bf

    for k, v in preserved.items():
        out[k] = v
    return BP.normalise(out)


def apply_brand_template_to_profile(profile: dict | None, template_id: str, is_owner: bool = False) -> dict:
    """Merge a Brand Template preset into a brand profile dict without losing seller identity."""
    sig = build_customized_signature(template_id, None)
    sig["source"] = "brand-template"
    return _merge_sig_into_profile(profile, template_id, sig, is_owner=is_owner, lock=False)


def _resolve_user_brand_path(user: dict, brand_file_path: str | Path | None = None) -> Path:
    from saas import workspaces as WS

    if brand_file_path is not None:
        return Path(brand_file_path)
    if user.get("role") == "owner":
        return ROOT / "control-center" / "data" / "brand.json"
    return Path(WS.ensure(user)["brand"]) / "brand.json"


def apply_brand_template_to_user(
    user: dict,
    template_id: str,
    brand_file_path: str | Path | None = None,
    actor_id: str | None = None,
    ip: str = "",
) -> dict:
    """Apply preset to user's brand.json, update users.brand_template, and sync SQLite brands table."""
    from . import brand_profile as BP
    from saas import db as SDB, users as SU

    if not user or not user.get("id"):
        raise ValueError("missing user")
    if not is_valid_brand_template(template_id):
        raise ValueError("invalid brand_template")

    bp_path = _resolve_user_brand_path(user, brand_file_path)
    current = BP.load(bp_path)
    if user.get("store_name") and (not current.get("store_name") or current.get("store_name") == BP.DEFAULTS["store_name"]):
        current["store_name"] = user["store_name"]

    merged = apply_brand_template_to_profile(current, template_id, is_owner=(user.get("role") == "owner"))
    saved = BP.write(bp_path, merged)

    SDB.execute(
        "INSERT INTO brands(user_id, data, updated_at) VALUES(?,?,?)"
        " ON CONFLICT(user_id) DO UPDATE SET data = excluded.data, updated_at = excluded.updated_at",
        (user["id"], json.dumps(saved), SDB.now_iso()),
    )
    updated_user = SU.update(user["id"], actor=actor_id, ip=ip, brand_template=template_id)
    return {"user": updated_user, "profile": saved}


def save_customized_brand_for_user(
    user: dict,
    template_id: str,
    custom: dict | None,
    brand_file_path: str | Path | None = None,
    extra_dirs=(),
    actor_id: str | None = None,
    ip: str = "",
) -> dict:
    """Save & lock a customized Brand Template atomically to brand.json + SQLite brands + users + audit_log."""
    from . import brand_profile as BP
    from saas import auth as SA, db as SDB, users as SU

    if not user or not user.get("id"):
        raise ValueError("missing user")
    if not is_valid_brand_template(template_id):
        raise ValueError("invalid brand_template")

    bp_path = _resolve_user_brand_path(user, brand_file_path)
    current = BP.load(bp_path)
    if user.get("store_name") and (not current.get("store_name") or current.get("store_name") == BP.DEFAULTS["store_name"]):
        current["store_name"] = user["store_name"]

    sig = build_customized_signature(template_id, custom, extra_dirs=extra_dirs)
    merged = _merge_sig_into_profile(current, template_id, sig, is_owner=(user.get("role") == "owner"), lock=True)
    saved = BP.write(bp_path, merged)

    SDB.execute(
        "INSERT INTO brands(user_id, data, updated_at) VALUES(?,?,?)"
        " ON CONFLICT(user_id) DO UPDATE SET data = excluded.data, updated_at = excluded.updated_at",
        (user["id"], json.dumps(saved), SDB.now_iso()),
    )
    updated_user = SU.update(user["id"], actor=actor_id, ip=ip, brand_template=template_id)
    detail = f"template={template_id} locked=1 palette_override={int(bool(sig.get('palette_override')))} grade={sig.get('grade_badge_style','default')} pill={sig.get('pill_shape','pill')}"
    try:
        SA.audit("brand_customizer_saved", actor_id, user.get("email") or user["id"], detail, ip)
    except Exception:
        pass
    return {"user": updated_user, "profile": saved, "signature": sig}


def render_custom_preview_png(
    sig: dict,
    out_path: str | Path,
    store_name: str = "Sample Studio",
    extra_dirs=(),
) -> Path:
    """Render a live cover PNG for any validated signature dict (no writes to user disk/DB)."""
    from . import layouts as L

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    spec = json.loads((PREVIEW_KIT / "spec.json").read_text(encoding="utf-8"))
    tmp = Path(tempfile.mkdtemp(prefix="bprev-"))
    try:
        L.render_set(spec, PREVIEW_KIT, tmp, sig, store_name, only=("cover",), extra_dirs=extra_dirs)
        src = tmp / "cover-820.png"
        if not src.is_file():
            src = tmp / "cover.png"
        shutil.copyfile(src, out_path)
        return out_path
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def render_brand_preview_png(template_id: str, out_path: str | Path, store_name: str = "Sample Studio") -> Path:
    """Render a real cover PNG via layouts.render_set using the shared brand-preview kit."""
    tpl = get_brand_template(template_id)
    if not tpl:
        raise ValueError(f"unknown brand template: {template_id}")
    return render_custom_preview_png(tpl.get("signature") or {}, out_path, store_name=store_name)
