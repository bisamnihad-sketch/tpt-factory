"""The brand profile a build should draw with.

Resolution order, first hit wins:
  1. an explicit path passed to load()
  2. the workspace brand file (<OAK_ROOT>/../brand/brand.json)
  3. the file named by the OAK_BRAND environment variable
  4. the studio Brand-panel file, only when OAK_ROOT is this kit
     (a studio build that lost OAK_BRAND must not silently paint coral)
  5. the built-in Oak & Wonder defaults below

The defaults are the exact values the studio has shipped with, so a build with
no profile set renders byte-for-byte what it rendered before brand profiles
existed. Anything a seller can change lives in this dict — never in a script.
"""
from __future__ import annotations

import json
import os
import re
from datetime import date
from pathlib import Path

DEFAULTS = {
    # identity
    "store_name": "Oak & Wonder Studio",
    "copyright": "© {store_name}",
    "tpt_url": "",
    # colours (cover / thumbnails)
    "header_color": "#14878C",      # title band
    "strip_color": "#F8D878",       # subtitle strip
    "strip_text_color": "#222222",
    "ink_color": "#111111",         # rules, footer right panel, outer text
    # coral cover variant
    "coral_header": "#DE5234",
    "coral_pill": "#A0301A",
    "coral_cream": "#FFF4E0",
    "coral_ink": "#282828",
    # fonts
    "heading_font": "Anton",
    "body_font": "Andika",
    # the face used for bold body text (footers, strips, badges). Empty = use body_font.
    "bold_font": "",
    # optional flourishes
    "hand_with_pencil": True,
    "reference_image": "",
    "logo": "",
    # free-text
    "grades": "PreK-2nd",
    # set by the owner's Brand panel. The renderer keys off this to let the studio's own account
    # render a signature look; without it marketing_coral keeps the studio's coded band-top look.
    "signature_owner": False,
    "brand_locked": False,
    "brand_customized_at": "",
    "brand_template_id": "",
}

HEX_RX = re.compile(r"^#[0-9a-fA-F]{6}$")
REF_RX = re.compile(r"^[0-9a-f]{16}$")
MAX_REFS = 5
LOOK_STYLES = ("band", "collage", "photo_led", "type_led")
LOOK_ZONES = ("top", "middle", "bottom")
_COLOR_KEYS = ("header_color", "strip_color", "strip_text_color", "ink_color",
               "coral_header", "coral_pill", "coral_cream", "coral_ink")
LOCKED_IDENTITY_KEYS = ("store_name", "copyright", "tpt_url", "logo", "grades", "reference_image", "references")
GRADE_BADGE_STYLES = ("default", "scalloped", "pill", "plain", "off")
PILL_SHAPES = ("pill", "rounded", "sharp")


def identity_palette(store: str) -> dict:
    """A palette that belongs to one store name, not to the studio.

    Every seller used to be seeded with the owner's teal/coral, so a tenant's
    covers and thumbnails were visually identical to Oak & Wonder's. The hue is
    derived from the store name, so two shops always look different and the same
    shop looks the same on every machine.
    """
    import colorsys, hashlib
    name = (store or "").strip().lower()
    if not name:
        return {}
    h = int(hashlib.sha256(name.encode("utf-8")).hexdigest()[:8], 16)
    hue = (h % 360) / 360.0

    def hexc(hh, ll, ss):
        r, g, b = colorsys.hls_to_rgb(hh % 1.0, ll, ss)
        return "#%02X%02X%02X" % (round(r * 255), round(g * 255), round(b * 255))

    return {
        "header_color": hexc(hue, 0.34, 0.52),          # deep title band
        "strip_color": hexc(hue + 0.06, 0.80, 0.62),    # light warm strip
        "strip_text_color": "#222222",
        "ink_color": "#111111",
        "coral_header": hexc(hue + 0.12, 0.42, 0.60),   # marketing cover band
        "coral_pill": hexc(hue + 0.12, 0.30, 0.58),
        "coral_cream": hexc(hue + 0.05, 0.94, 0.30),
        "coral_ink": "#282828",
    }


def _unit(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and 0.0 <= float(v) <= 1.0


def clean_references(raw) -> list:
    """Hashes of stored reference images. Anything else is dropped, never repaired."""
    if not isinstance(raw, list):
        return []
    out = []
    for v in raw:
        if isinstance(v, str) and REF_RX.match(v) and v not in out:
            out.append(v)
        if len(out) >= MAX_REFS:
            break
    return out


def clean_look(raw) -> dict:
    """The extracted composition traits. Unknown keys and wrong shapes are dropped."""
    if not isinstance(raw, dict):
        return {}
    out = {}
    if raw.get("style_guess") in LOOK_STYLES:
        out["style_guess"] = raw["style_guess"]
    if isinstance(raw.get("palette"), list):
        pal = []
        for c in raw["palette"]:
            if isinstance(c, str) and HEX_RX.match(c.strip()) and c.strip().upper() not in pal:
                pal.append(c.strip().upper())
            if len(pal) >= 5:
                break
        if pal:
            out["palette"] = pal
    if raw.get("title_zone") in LOOK_ZONES:
        out["title_zone"] = raw["title_zone"]
    for k in ("band_ratio", "text_density", "confidence"):
        if _unit(raw.get(k)):
            out[k] = round(float(raw[k]), 4)
    if isinstance(raw.get("frame"), bool):
        out["frame"] = raw["frame"]
    if isinstance(raw.get("applied"), bool):
        out["applied"] = raw["applied"]
    if isinstance(raw.get("source"), str) and raw["source"].strip():
        out["source"] = raw["source"].strip()[:40]
    return out


SIGNATURE_TEMPLATES = ("band-top", "band-bottom", "split-side", "full-photo-overlay", "frame-border",
                       "minimal-clean", "split-right", "diagonal-split", "center-band", "corner-tabs",
                       "stacked-cards", "badge-hero", "from-store", "interior-3up",
                       "duo-band-mosaic", "neon-split-banner", "editorial-collage-grid",
                       "warm-minimal-crest", "crimson-bookend-desk", "rainbow-scallop-pop")


def _sig_templates() -> tuple:
    """The layout names a signature may name, read from the renderer itself.

    Imported lazily: layouts -> marketing_coral -> brand_profile already, so a
    module-level import here is circular. One source of truth beats two lists
    drifting apart — a template missing from this tuple is silently rejected by
    clean_signature and the tenant just never gets that layout.

    The circularity bites at import time: layouts imports marketing_coral, whose
    module-level `_BRAND = active()` calls back into here while `layouts` is still
    half-built, so `_layouts.TEMPLATES` does not exist yet. That AttributeError used to
    propagate into load()'s except and be swallowed, and every seller whose brand.json
    carries a `signature` block silently rendered with the Oak & Wonder identity (the
    store name on the cover was wrong, which is a trust problem, not a layout one).
    A partially-initialised layouts module means "not ready yet": fall back to the
    canonical list instead of raising, so the seller's signature survives the cycle.
    """
    from . import layouts as _layouts

    return tuple(getattr(_layouts, "TEMPLATES", None) or SIGNATURE_TEMPLATES)
SIG_COLORS = ("primary", "accent", "accent_text", "title_text", "background", "footer_bg", "footer_text", "ink")
_FONT_RX = re.compile(r"^[A-Za-z0-9 _.-]{1,60}$")


def clean_signature(raw) -> dict:
    """A store's signature look (template, palette, fonts, treatments). Unknown keys dropped."""
    if not isinstance(raw, dict):
        return {}
    out = {}
    if raw.get("template") in _sig_templates():
        out["template"] = raw["template"]
    cols = raw.get("colors") if isinstance(raw.get("colors"), dict) else {}
    cc = {k: cols[k].strip().upper() for k in SIG_COLORS if isinstance(cols.get(k), str) and HEX_RX.match(cols[k].strip())}
    if cc:
        out["colors"] = cc
    for k in ("title_font", "body_font", "bold_font"):
        if isinstance(raw.get(k), str) and (not raw[k].strip() or _FONT_RX.match(raw[k].strip())):
            # bold_font may legitimately be "" (= use the body face); the others must name a face
            if raw[k].strip() or k == "bold_font":
                out[k] = raw[k].strip()
    # Type scale. Bounded hard: these multiply a font size, so 9.0 would push text off the canvas.
    # Absent or 1.0 means "default", and is stored as-is so a saved look round-trips unchanged.
    for k in ("title_scale", "body_scale", "footer_scale", "header_h_scale", "footer_h_scale"):
        v = raw.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            f = float(v)
            if 0.5 <= f <= 2.0:
                out[k] = round(f, 2)
    if raw.get("title_case") in ("upper", "title", "as-is"):
        out["title_case"] = raw["title_case"]
    try:
        w = int(raw.get("title_weight"))
        if 100 <= w <= 900:
            out["title_weight"] = w
    except (TypeError, ValueError):
        pass
    if raw.get("badge") in ("pill", "box", "ribbon", "starburst", "none"):
        out["badge"] = raw["badge"]
    # Badge CORNER and footer TREATMENT are measured from the store, not decoration:
    # a starburst seal sits in a specific corner and a corner-tag footer is a different
    # component from a full-width band. The gate must carry both or the import silently
    # loses the store's most recognisable elements.
    if raw.get("badge_pos") in ("top-right", "top-left", "bottom-right", "bottom-left", "none"):
        out["badge_pos"] = raw["badge_pos"]
    if raw.get("footer_style") in ("split", "solid", "minimal", "corner-tag"):
        out["footer_style"] = raw["footer_style"]
    if raw.get("footer") in ("split", "solid", "minimal", "corner-tag"):
        out["footer"] = raw["footer"]
    if raw.get("footer_pos") in ("top", "bottom"):
        out["footer_pos"] = raw["footer_pos"]
    # measured store layout (proportions only). Bounded and typed, because these
    # numbers drive canvas geometry: a header of 9.0 would swallow the whole cover.
    rc = raw.get("recipe")
    if isinstance(rc, dict):
        clean = {}
        for k in ("header", "strip", "footer", "content"):
            v = rc.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and 0.0 <= float(v) <= 1.0:
                clean[k] = round(float(v), 3)
        if clean:
            p = rc.get("pages")
            clean["pages"] = p if p in (1, 2) else 1
            if rc.get("style") in ("band", "strip", "collage"):
                clean["style"] = rc["style"]
            # the measured palette and tile grid are the point of the template: without
            # them the renderer falls back to defaults and the clone silently disappears
            pc = rc.get("colors")
            if isinstance(pc, dict):
                keep = {k: v.strip().upper() for k, v in pc.items()
                        if k in SIG_COLORS and isinstance(v, str) and HEX_RX.match(v.strip())}
                if keep:
                    clean["colors"] = keep
            tl = rc.get("tiles")
            if isinstance(tl, dict):
                t = {}
                for k in ("cols", "rows"):
                    v = tl.get(k)
                    if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 4:
                        t[k] = v
                if isinstance(tl.get("shadow"), bool):
                    t["shadow"] = tl["shadow"]
                if t:
                    clean["tiles"] = t
            if rc.get("footer_style") in ("split", "solid", "minimal"):
                clean["footer_style"] = rc["footer_style"]
            out["recipe"] = clean
    for k in ("frame", "hand"):
        if isinstance(raw.get(k), bool):
            out[k] = raw[k]
    # Page placement. These numbers drive where the artwork lands on the paper, so they are
    # bounded here: an out-of-range width would push the page off the canvas.
    pg = raw.get("page")
    if isinstance(pg, dict):
        clean = {}
        if pg.get("mode") == "print":      # "overlay" is retired: it printed on photographed sheets
            clean["mode"] = "print"
        for _k in ("desk", "cover_desk"):
            if isinstance(pg.get(_k), str) and re.match(r"^[a-z0-9][a-z0-9-]{0,29}$", pg[_k]):
                clean[_k] = pg[_k]          # the bare-desk pack a store pins its pages to
        for k, lo, hi in (("w_frac", 0.18, 0.60), ("y_off", -0.20, 0.20),
                          ("shadow", 0.0, 1.0), ("gap", 0.0, 0.08),
                          ("cover_scale", 1.0, 2.10), ("thumb_scale", 1.0, 1.6)):
            v = pg.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                clean[k] = round(min(hi, max(lo, float(v))), 3)
        if clean:
            out["page"] = clean
    # OWNER RULE, 2026-11-28: never draw a child's hand in marketing art. The print-on-paper
    # pipeline uses empty desks, so hand is OFF by default and only an explicit admin switch-on
    # turns it back on.
    if raw.get("hand") is True and raw.get("hand_on_by") == "admin":
        out["hand"] = True; out["hand_on_by"] = "admin"
    else:
        out["hand"] = False
    for k, n in (("prefs", 400), ("source", 40), ("notes", 600)):
        if isinstance(raw.get(k), str) and raw[k].strip():
            out[k] = raw[k].strip()[:n]
    # Admin Brand Customizer overrides (all optional; defaults preserve existing renders byte-for-byte)
    if isinstance(raw.get("palette_override"), bool):
        out["palette_override"] = raw["palette_override"]
    if raw.get("grade_badge_style") in GRADE_BADGE_STYLES:
        out["grade_badge_style"] = raw["grade_badge_style"]
    if raw.get("pill_shape") in PILL_SHAPES:
        out["pill_shape"] = raw["pill_shape"]
    if isinstance(raw.get("show_answer_keys"), bool):
        out["show_answer_keys"] = raw["show_answer_keys"]
    for k in ("marketing_top", "marketing_sub"):
        if isinstance(raw.get(k), str) and raw[k].strip():
            out[k] = raw[k].strip()[:100]
    return out if out.get("template") else {}


def normalise(raw: dict | None) -> dict:
    """Merge onto the defaults and drop anything malformed."""
    raw = raw if isinstance(raw, dict) else {}
    out = dict(DEFAULTS)
    for k, v in raw.items():
        if k not in DEFAULTS:
            continue
        if k in _COLOR_KEYS:
            if isinstance(v, str) and HEX_RX.match(v.strip()):
                out[k] = v.strip().upper()
            continue
        if k == "hand_with_pencil":
            out[k] = bool(v)
            continue
        if k == "brand_locked":
            out[k] = v is True
            continue
        if k == "signature_owner":
            # must stay a real bool: the renderer tests `is True`, and normalise() stringifies
            # every other scalar, so without this branch the flag saves as the string "True"
            # and the studio silently never renders its own signature look.
            out[k] = v is True
            continue
        if isinstance(v, (str, int, float)):
            out[k] = str(v).strip()
    if not out["store_name"]:
        out["store_name"] = DEFAULTS["store_name"]
    # optional: absent means "no look", so these never enter DEFAULTS
    refs = clean_references(raw.get("references"))
    if refs:
        out["references"] = refs
    look = clean_look(raw.get("look"))
    if look:
        out["look"] = look
    sig = clean_signature(raw.get("signature"))
    if sig:
        out["signature"] = sig
    # activity_template is assigned by the admin and mirrored into brand.json.
    # It is not a DEFAULTS key, so the loop above used to drop it and the next
    # brand-template or customizer save (BP.write -> normalise) wiped the assignment.
    at = raw.get("activity_template")
    if isinstance(at, str) and at.strip():
        out["activity_template"] = at.strip()[:80]
    return out


def copyright_line(profile: dict) -> str:
    tpl = (profile.get("copyright") or "© {store_name}")
    return tpl.replace("{store_name}", profile.get("store_name") or DEFAULTS["store_name"]) \
              .replace("{year}", str(date.today().year))


def workspace_brand_path() -> str:
    """The brand file that belongs to the workspace being built.

    OAK_BRAND is the fast path, but it only survives if the environment reaches
    the process that renders. The workspace layout is the durable fact:
    <workspace>/brand/brand.json sits next to the tenant project, so a build
    that lost its environment still renders the seller's own name and colours
    instead of silently falling back to the studio's.
    """
    root = os.environ.get("OAK_ROOT") or ""
    if not root:
        return ""
    try:
        p = Path(root).resolve().parent / "brand" / "brand.json"
    except OSError:
        return ""
    return str(p) if p.is_file() else ""


def studio_brand_path() -> str:
    """Owner Brand-panel file, only when this process is the studio tree.

    A studio build that lost OAK_BRAND used to get coded defaults and render coral.
    Sellers resolve via workspace_brand_path and must not land here.
    """
    root = os.environ.get("OAK_ROOT") or ""
    if not root:
        return ""
    kit = Path(__file__).resolve().parents[2]
    try:
        if Path(root).resolve() != kit:
            return ""
    except OSError:
        return ""
    p = kit / "control-center" / "data" / "brand.json"
    return str(p) if p.is_file() else ""


def load(path: str | os.PathLike | None = None) -> dict:
    # workspace first: the account owns the identity, OAK_BRAND is only a fallback for
    # runs that have no workspace (a build env that sets OAK_BRAND must not rebrand a tenant)
    p = path or workspace_brand_path() or os.environ.get("OAK_BRAND") or studio_brand_path() or ""
    if not p:
        return normalise({})
    try:
        return normalise(json.loads(Path(p).read_text(encoding="utf-8")))
    except Exception:
        # last resort: the workspace brand, never another tenant's identity
        alt = workspace_brand_path() or studio_brand_path()
        if alt and alt != str(p):
            try:
                return normalise(json.loads(Path(alt).read_text(encoding="utf-8")))
            except Exception:
                pass
        return normalise({})


def active() -> dict:
    return load()


def write(path: str | os.PathLike, profile: dict) -> dict:
    """Save a normalised profile to a workspace brand.json."""
    clean = normalise(profile)
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(clean, indent=1, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)
    try:
        os.chmod(p, 0o600)
    except OSError:
        pass
    return clean
