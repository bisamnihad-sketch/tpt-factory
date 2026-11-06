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

LUM = (170, 180, 185, 190, 200)
SAT = (25, 30, 34, 40, 50)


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


def _quad(points):
    q = [min(points, key=lambda p: p[0] + p[1]), max(points, key=lambda p: p[0] - p[1]),
         max(points, key=lambda p: p[0] + p[1]), min(points, key=lambda p: p[0] - p[1])]
    cx = sum(p[0] for p in q) / 4; cy = sum(p[1] for p in q) / 4
    return [((p[0] - cx) * 1.004 + cx, (p[1] - cy) * 1.004 + cy) for p in q]


def _split_sheets(scene, want: int, lum=185, sat=34):
    """Corner quads even when two sheets touch and detection sees one blob.

    Split by the column profile's valley: sheets sit side by side, so their gap is the darkest
    column band inside the paper's bounding box."""
    m, w, h, k = _paper_mask(scene, lum, sat)
    cols = [sum(1 for y in range(h) if m[y][x]) for x in range(w)]
    xs = [x for x, c in enumerate(cols) if c > 2]
    if not xs: raise SystemExit("no paper found")
    x0, x1 = min(xs), max(xs)
    if want == 1:
        pts = [(x, y) for y in range(h) for x in range(w) if m[y][x]]
        return [[(x * k + k / 2, y * k + k / 2) for x, y in _quad(pts)]]
    # find (want-1) valleys in the middle 80 % of the paper's width
    lo, hi = x0 + int((x1 - x0) * 0.1), x0 + int((x1 - x0) * 0.9)
    cuts, span = [], (hi - lo) / max(1, want)
    for i in range(1, want):
        c0 = lo + int(span * (i - 0.5)); c1 = lo + int(span * (i + 0.5))
        cuts.append(min(range(c0, c1), key=lambda x: cols[x]))
    bounds = [x0] + sorted(cuts) + [x1]
    out = []
    for i in range(want):
        a, b = bounds[i], bounds[i + 1]
        pts = [(x, y) for y in range(h) for x in range(a, b + 1) if m[y][x]]
        if len(pts) < 100: raise SystemExit("split found no sheet in band %d" % i)
        out.append([(x * k + k / 2, y * k + k / 2) for x, y in _quad(pts)])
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
            q = None
            try:
                q = find_sheets(scene, want, lum=lum, sat=sat)
            except SystemExit:
                try: q = _split_sheets(scene, want, lum, sat)
                except SystemExit: q = None
            if not q or len(q) != want: continue
            if min(_quad_area(x) for x in q) < 0.10 * scene.width * scene.height: continue   # a sliver, not a sheet
            fitted = fit_sheets(scene, q)                       # the render grows the quad; judge THAT
            g = max(sheet_ghost(scene, x) for x in fitted)
            if best is None or g < best[0]:
                best = (g, q); note = "lum %d sat %d, ghost after fit %.1f%%" % (lum, sat, 100 * g)
            if g <= 0.010: return q, "lum %d sat %d, ghost after fit %.1f%%" % (lum, sat, 100 * g)
    if best is None: return [], note
    return best[1], note + " (above the 1% target - check the sheet edge by eye)"


def calibrate(pack: str) -> int:
    bad = 0
    for slot in SB.SLOTS:
        if not SB.get(pack, slot):
            print(f"{slot:6s} missing"); bad += 1; continue
        q, note = _calibrate_slot(pack, slot)
        if not q:
            print(f"{slot:6s} FAILED  {note}"); bad += 1; continue
        m = SB.slot_meta(pack, slot) or {}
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
