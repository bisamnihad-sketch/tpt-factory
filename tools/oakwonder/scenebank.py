"""A bank of approved desk photos, so a build reuses vetted scenes instead of generating new ones.

Why: every thumbnail failure so far came from a *photo*, not from the layout - a hand hiding a
word, a sheet edge showing, a highlight washing the page grey. Each build paid an image call for
five new photos and then discovered their flaws in QA. The bank turns that into a one-time cost per
theme: a pack is five scenes (one `hero` + four two-sheet slots) that passed the whiteness check,
carry `hand: true` metadata, and are reused by every product in that theme.

Layout
    shared/scenes/packs/<pack>/pack.json      {"label", "theme", "neutral", "slots": {...}}
    shared/scenes/packs/<pack>/<slot>.png     the photo
    shared/scenes/packs/<pack>/<slot>.meta.json  {"template", "hand", "pose", "hand_side", "paper"}

A marketing spec points at a slot with `"scene": "@bank/<slot>"`; `marketing_coral` resolves it
through this module, so a build never needs its own scenes/ folder.
"""
from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path

from .common import ROOT

BANK = ROOT / "shared" / "scenes" / "packs"
SLOTS = ("hero", "two-a", "two-b", "two-c", "two-d")
OPTIONAL = ("two-e", "two-f")   # spare poses: the retry cap uses these instead of another image call
HAND_TEMPLATES = ("desk_scene_coral_hand_single", "desk_scene_coral_hand_two")
PAPER_MIN = 220          # screens out a dark/muddy photo; the real gate is the rendered p50 >= 228
                         # (the compositor normalises to the paper's own median, so a 227 scene renders white)


def pack_dir(pack: str) -> Path:
    name = (pack or "").strip()
    if not name or "/" in name or "\\" in name or name.startswith("."):
        raise ValueError("bad pack name: %r" % pack)
    return BANK / name


def packs() -> list[dict]:
    out = []
    for d in sorted(BANK.glob("*/pack.json")) if BANK.is_dir() else []:
        try:
            meta = json.loads(d.read_text(encoding="utf-8"))
        except Exception:
            continue
        meta["pack"] = d.parent.name
        out.append(meta)
    return out


def slot_meta(pack: str, slot: str) -> dict | None:
    try:
        p = pack_dir(pack) / f"{slot}.meta.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None
    except Exception:
        return None


def get(pack: str, slot: str) -> Path | None:
    """Absolute path of a bank scene (png or jpg), or None when the pair does not exist."""
    try:
        d = pack_dir(pack)
    except ValueError:
        return None
    for ext in ("png", "jpg", "jpeg"):
        p = d / f"{slot}.{ext}"
        if p.is_file() and slot_meta(pack, slot): return p
    return None


def paper_stats(png: Path) -> tuple[float, int, int]:
    """(share of paper pixels, p10, p50) of a scene's blank sheets: the whiteness a render inherits."""
    from PIL import Image, ImageChops
    im = Image.open(png).convert("RGB")
    L = im.convert("L"); S = im.convert("HSV").getchannel("S")
    mask = ImageChops.multiply(L.point(lambda v: 255 if v > 150 else 0), S.point(lambda v: 255 if v < 45 else 0))
    if not mask.histogram()[255]: return 0.0, 0, 0
    hist = ImageChops.multiply(L, mask).histogram(); hist[0] = 0
    total = sum(hist)
    if not total: return 0.0, 0, 0
    cum, p10, p50 = 0, None, None
    for v, n in enumerate(hist):
        cum += n
        if p10 is None and cum >= 0.10 * total: p10 = v
        if p50 is None and cum >= 0.50 * total: p50 = v
    return mask.histogram()[255] / (im.width * im.height), p10 or 0, p50 or 0


def add(pack: str, slot: str, png: Path, template: str, hand: bool, **extra) -> dict:
    """Copy a scene into the bank with the metadata QA relies on, and measure its paper."""
    if slot not in SLOTS + OPTIONAL: raise ValueError("slot must be one of %s" % (SLOTS + OPTIONAL,))
    d = pack_dir(pack); d.mkdir(parents=True, exist_ok=True)
    dst = d / f"{slot}.png"
    if Path(png).resolve() != dst.resolve(): shutil.copyfile(png, dst)
    share, p10, p50 = paper_stats(dst)
    meta = {"template": template, "hand": bool(hand), "paper": {"share": round(share, 3), "p10": p10, "p50": p50},
            "added_at": datetime.now().isoformat(timespec="seconds"), **extra}
    (d / f"{slot}.meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    return meta


def write_pack(pack: str, label: str, theme: str, neutral: bool, slots: dict) -> Path:
    d = pack_dir(pack); d.mkdir(parents=True, exist_ok=True)
    p = d / "pack.json"
    p.write_text(json.dumps({"label": label, "theme": theme, "neutral": bool(neutral), "slots": slots}, indent=1),
                 encoding="utf-8")
    return p


def resolve(scene: str, pack: str | None = None) -> Path:
    """`@bank/<slot>` (optionally `@bank/<pack>/<slot>`) -> absolute path. Raises when missing:
    a thumbnail must never silently fall back to a studio default or an empty frame."""
    s = (scene or "").strip()
    if not s.startswith("@bank/"): raise ValueError("not a bank scene: %r" % scene)
    rest = s[len("@bank/"):].strip("/")
    if "/" in rest: pk, slot = rest.split("/", 1)
    else: pk, slot = (pack or ""), rest
    if not pk: raise ValueError("bank scene %r needs a pack (spec \"pack\" or %r)" % (scene, "@bank/<pack>/<slot>"))
    p = get(pk, slot)
    if not p: raise FileNotFoundError("scene bank has no %s/%s (packs: %s)" % (pk, slot, ", ".join(x["pack"] for x in packs()) or "none"))
    return p


def alternate(pack: str, assets: list[str], slot_for: dict) -> dict:
    """A spare approved scene for each failing asset ({} when the pack carries no spare).

    This is the retry cap: a scene-driven failure tries ONE other vetted photo instead of
    another image-model call, and a spare is never a slot the running set already uses."""
    if not pack or not packs(): return {}
    used = set(slot_for.values())
    free = [s for s in OPTIONAL if s not in used and get(pack, s)]
    out = {}
    for a in assets:
        if not free: break
        out[a] = free.pop(0)
    return out


def corners(scene: str, pack: str | None = None):
    """Sheet corners measured for this bank scene (None for a local scene or an uncalibrated slot)."""
    s = (scene or "").strip()
    if not s.startswith("@bank/"): return None
    rest = s[len("@bank/"):].strip("/")
    pk, slot = rest.split("/", 1) if "/" in rest else ((pack or ""), rest)
    m = slot_meta(pk, slot) if pk else None
    return (m or {}).get("corners") or None


def pose(scene: str, pack: str | None = None) -> dict:
    """Hand side/box recorded for this bank scene ({} for a local scene)."""
    s = (scene or "").strip()
    if not s.startswith("@bank/"): return {}
    rest = s[len("@bank/"):].strip("/")
    pk, slot = rest.split("/", 1) if "/" in rest else ((pack or ""), rest)
    m = slot_meta(pk, slot) if pk else None
    return {k: m[k] for k in ("hand_side", "hand_box") if m and m.get(k)}


def verify(pack: str) -> list[str]:
    """Problems that would make a render or its QA fail. Empty list = the pack is usable."""
    d = pack_dir(pack); bad = []
    if not (d / "pack.json").is_file(): bad.append("pack.json missing")
    for slot in SLOTS:
        m, p = slot_meta(pack, slot), get(pack, slot)
        if not p: bad.append(f"{slot}.png missing"); continue
        if not m: bad.append(f"{slot}.meta.json missing"); continue
        if m.get("template") in HAND_TEMPLATES and not m.get("hand"):
            bad.append(f"{slot}: template promises a hand but meta says hand=false")
        if m.get("corners_error"): bad.append(f"{slot}: no usable sheet corners ({m['corners_error']})")
        p50 = (m.get("paper") or {}).get("p50", 0)
        if p50 < PAPER_MIN: bad.append(f"{slot}: paper p50 {p50} < {PAPER_MIN} (renders a grey page)")
    return bad
