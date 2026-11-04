"""The brand profile a build should draw with.

Resolution order, first hit wins:
  1. the file named by the OAK_BRAND environment variable (a user's
     workspaces/<id>/brand/brand.json)
  2. the built-in Oak & Wonder defaults below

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
    # optional flourishes
    "hand_with_pencil": True,
    "reference_image": "",
    "logo": "",
    # free-text
    "grades": "PreK-2nd",
}

HEX_RX = re.compile(r"^#[0-9a-fA-F]{6}$")
_COLOR_KEYS = ("header_color", "strip_color", "strip_text_color", "ink_color",
               "coral_header", "coral_pill", "coral_cream", "coral_ink")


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


def normalise(raw: dict | None) -> dict:
    """Merge onto the defaults and drop anything malformed."""
    out = dict(DEFAULTS)
    for k, v in (raw or {}).items():
        if k not in DEFAULTS:
            continue
        if k in _COLOR_KEYS:
            if isinstance(v, str) and HEX_RX.match(v.strip()):
                out[k] = v.strip().upper()
            continue
        if k == "hand_with_pencil":
            out[k] = bool(v)
            continue
        if isinstance(v, (str, int, float)):
            out[k] = str(v).strip()
    if not out["store_name"]:
        out["store_name"] = DEFAULTS["store_name"]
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


def load(path: str | os.PathLike | None = None) -> dict:
    # workspace first: the account owns the identity, OAK_BRAND is only a fallback for
    # runs that have no workspace (a build env that sets OAK_BRAND must not rebrand a tenant)
    p = path or workspace_brand_path() or os.environ.get("OAK_BRAND") or ""
    if not p:
        return normalise({})
    try:
        return normalise(json.loads(Path(p).read_text(encoding="utf-8")))
    except Exception:
        # last resort: the workspace brand, never the built-in studio identity
        alt = workspace_brand_path()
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
