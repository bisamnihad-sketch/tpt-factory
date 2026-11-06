"""Manage the scene bank: list, verify, calibrate sheet corners, add a scene.

  tools/ow bank                       # list packs and their slots
  tools/ow bank verify autumn         # what would make a render or its QA fail
  tools/ow bank calibrate autumn      # measure each slot's sheet corners once, store in meta.json
  tools/ow bank add autumn two-a scenes/g.jpg --template desk_scene_coral_hand_two --hand --pose "..."

Calibration exists because sheet detection can fail where a hand covers a corner, and a build
should never have to hand-set corners: they are measured here once, checked against the ghost
limit, and reused by every build that picks the pack.
"""
from __future__ import annotations

import argparse
import json
import sys

from PIL import Image

from . import scenebank as SB

LUM = (160, 170, 180, 190)
SAT = (22, 28, 34, 45)


def _quad_ok(q, scene) -> bool:
    """A real letter sheet: roughly 0.77 wide-to-tall, not twisted, and a sensible share of the photo."""
    xs = [p[0] for p in q]; ys = [p[1] for p in q]
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    if h <= 0: return False
    if not (0.62 <= w / h <= 0.95): return False
    area = _quad_area(q) / (scene.width * scene.height)
    if not (0.08 <= area <= 0.55): return False
    # opposite sides must be close in length: a quad built from blob extremes is twisted
    side = lambda a, b: ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5
    top, right, bottom, left = side(q[0], q[1]), side(q[1], q[2]), side(q[2], q[3]), side(q[3], q[0])
    return abs(top - bottom) / max(top, bottom) < 0.12 and abs(left - right) / max(left, right) < 0.12


def _quad_area(q) -> float:
    a = 0.0
    for i in range(len(q)):
        x1, y1 = q[i]; x2, y2 = q[(i + 1) % len(q)]
        a += x1 * y2 - x2 * y1
    return abs(a) / 2.0


def _paper_mask(scene, lum=185, sat=34):
    """Bright, unsaturated pixels at 400 px, the same rule find_sheets uses."""
    sm = scene.convert("RGB").copy(); sm.thumbnail((400, 400))
    px = sm.load(); w, h = sm.size
    m = [[False] * w for _ in range(h)]
    for y in range(h):
        for x in range(w):
            r, g, b = px[x, y]
            m[y][x] = (.299 * r + .587 * g + .114 * b) > lum and max(r, g, b) - min(r, g, b) < sat
    return m, w, h, scene.width / w


def _canon(pts):
    """Order four corners as TL, TR, BR, BL (page warp relies on this order, not on luck)."""
    import math
    cx = sum(p[0] for p in pts) / 4; cy = sum(p[1] for p in pts) / 4
    pts = sorted(pts, key=lambda p: math.atan2(p[1] - cy, p[0] - cx))
    i = min(range(4), key=lambda j: pts[j][0] + pts[j][1]); pts = pts[i:] + pts[:i]
    cr = lambda o, a, b: (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    if cr(pts[0], pts[1], pts[3]) < 0: pts = [pts[0]] + pts[1:][::-1]
    return pts


from .marketing_coral import _canon, _rect_quad        # one geometry implementation, shared


def _quad(points):
    return _rect_quad(points, grow=1.005)


_PAPER = {}


def _paper_image(scene):
    """White-ish pixels of the photo, computed once per scene."""
    key = id(scene)
    if key not in _PAPER:
        from PIL import ImageChops
        L = scene.convert("L"); S = scene.convert("HSV").getchannel("S")
        _PAPER[key] = ImageChops.multiply(L.point(lambda v: 255 if v > 150 else 0),
                                          S.point(lambda v: 255 if v < 45 else 0))
    return _PAPER[key]


def _paper_share(scene, q) -> float:
    """How much of the quad is paper: a quad that swallows wood is not a sheet."""
    from PIL import ImageChops
    from .marketing_coral import _quad_mask
    m = _quad_mask(scene.size, [tuple(p) for p in q])
    a = sum(m.histogram()[128:]) or 1
    return sum(ImageChops.multiply(m, _paper_image(scene)).histogram()[128:]) / a


def _blobs(m, w, h):
    """Connected components of the paper mask, largest first."""
    seen = [[False] * w for _ in range(h)]; out = []
    for y in range(h):
        for x in range(w):
            if not m[y][x] or seen[y][x]: continue
            c = []; st = [(x, y)]; seen[y][x] = True
            while st:
                cx, cy = st.pop(); c.append((cx, cy))
                for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                    if 0 <= nx < w and 0 <= ny < h and m[ny][nx] and not seen[ny][nx]:
                        seen[ny][nx] = True; st.append((nx, ny))
            if len(c) > 200: out.append(c)
    return sorted(out, key=len, reverse=True)


def _split_sheets(scene, want: int, lum=185, sat=34):
    """Corner quads even when two sheets touch and detection sees one blob.

    Each sheet is taken as the largest connected blob inside its column band, then a rotated
    rectangle is fitted to that blob only: a quad built from a whole-band's extremes leaks wood
    from the other sheet and renders as a page wider than the paper."""
    m, w, h, k = _paper_mask(scene, lum, sat)
    blobs = _blobs(m, w, h)
    if not blobs: raise SystemExit("no paper found")
    if len(blobs) >= want:
        return [[(x * k + k / 2, y * k + k / 2) for x, y in _quad(bq)] for bq in blobs[:want]]
    # one blob covering several sheets: cut it into column bands and take each band's own blob
    xs = [x for b in blobs for x, _ in b]; ys = [y for b in blobs for _, y in b]
    x0, x1 = min(xs), max(xs)
    cols = [sum(1 for y in range(h) if m[y][x]) for x in range(w)]
    span = (x1 - x0) / max(1, want); cuts = []
    for i in range(1, want):
        c0 = x0 + int(span * (i - 0.5)); c1 = x0 + int(span * (i + 0.5))
        cuts.append(min(range(max(x0, c0), min(w - 1, c1)), key=lambda x: cols[x]))
    bounds = [x0] + sorted(cuts) + [x1 + 1]
    out = []
    for i in range(want):
        a, b = bounds[i], bounds[i + 1]
        band = [[m[y][x] if a <= x < b else False for x in range(w)] for y in range(h)]
        bb = _blobs(band, w, h)
        if not bb: raise SystemExit("split found no sheet in band %d" % i)
        out.append([(x * k + k / 2, y * k + k / 2) for x, y in _quad(bb[0])])
    return out


def _calibrate_slot(pack: str, slot: str) -> tuple[list, str]:
    from .marketing_coral import find_sheets, sheet_ghost
    meta = SB.slot_meta(pack, slot) or {}
    png = SB.get(pack, slot) or (SB.pack_dir(pack) / f"{slot}.png")
    scene = Image.open(png).convert("RGB")
    want = int(meta.get("sheets") or (1 if slot == "hero" else 2))
    from .marketing_coral import fit_sheets
    best, note = None, "no combination found the sheets"
    for lum in LUM:
        for sat in SAT:
            cands = []
            try: cands.append([_canon(list(map(tuple, x))) for x in find_sheets(scene, want, lum=lum, sat=sat)])
            except SystemExit: pass
            try: cands.append(_split_sheets(scene, want, lum, sat))     # survives a merged blob or a hand on a corner
            except SystemExit: pass
            for q in cands:
                if len(q) != want or not all(_quad_ok(x, scene) for x in q): continue
                if min(_paper_share(scene, x) for x in q) < 0.85: continue      # wood inside the page
                fitted = fit_sheets(scene, q)
                g = max(sheet_ghost(scene, x) for x in fitted)
                if best is None or g < best[0]:
                    best = (g, q); note = "lum %d sat %d, ghost %.2f%%, paper %d%%" % (
                        lum, sat, 100 * g, round(100 * min(_paper_share(scene, x) for x in q)))
                if g <= 0.005: return q, "lum %d sat %d, ghost %.2f%%, paper %d%%" % (
                    lum, sat, 100 * g, round(100 * min(_paper_share(scene, x) for x in q)))
    if best is None: return [], "no rectangle fits the sheets at any threshold"
    return best[1], note + " (above the 1% target - check the sheet edge by eye)"


def calibrate(pack: str) -> int:
    bad = 0
    for slot in SB.SLOTS:
        if not SB.get(pack, slot):
            print(f"{slot:6s} missing"); bad += 1; continue
        q, note = _calibrate_slot(pack, slot)
        if not q:      # no measured corners: the renderer detects the sheets itself (min-area rects)
            m = SB.slot_meta(pack, slot) or {}
            m.pop("corners", None); m.pop("corners_error", None); m["corners_note"] = "detect at render time"
            (SB.pack_dir(pack) / f"{slot}.meta.json").write_text(json.dumps(m, indent=1), encoding="utf-8")
            print(f"{slot:6s} no corners measured - detection at render time ({note})")
            continue
        m = SB.slot_meta(pack, slot) or {}
        m.pop("corners_error", None)
        m["corners"] = [[[round(x, 1), round(y, 1)] for x, y in quad] for quad in q]
        m["corners_note"] = note
        (SB.pack_dir(pack) / f"{slot}.meta.json").write_text(json.dumps(m, indent=1), encoding="utf-8")
        print(f"{slot:6s} ok  {len(q)} sheet(s)  {note}")
    print("verify:", "; ".join(SB.verify(pack)) or "OK")
    return 0 if not bad else 1


def main():
    ap = argparse.ArgumentParser(prog="tools/ow bank")
    ap.add_argument("cmd", nargs="?", default="list", choices=("list", "verify", "calibrate", "add"))
    ap.add_argument("pack", nargs="?")
    ap.add_argument("args", nargs="*")
    a = ap.parse_args()
    if a.cmd == "list":
        for p in SB.packs():
            print(f"{p['pack']:10s} {p.get('label','')}  theme={p.get('theme','-')} neutral={p.get('neutral')}")
            for slot in SB.SLOTS:
                m = SB.slot_meta(p["pack"], slot)
                if not m: continue
                pap = m.get("paper") or {}
                print(f"   {slot:6s} hand={m.get('hand')} p50={pap.get('p50')} corners={'yes' if m.get('corners') else 'no'}")
        return 0
    if not a.pack: raise SystemExit("which pack?")
    if a.cmd == "verify":
        bad = SB.verify(a.pack)
        print("\n".join(bad) if bad else "OK")
        return 0 if not bad else 1
    if a.cmd == "calibrate": return calibrate(a.pack)
    if a.cmd == "add":
        slot, src = a.args[0], a.args[1]
        tpl = a.args[2] if len(a.args) > 2 else "desk_scene_coral_hand_two"
        m = SB.add(a.pack, slot, src, tpl, "_hand_" in tpl, **{})
        print(json.dumps(m, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
