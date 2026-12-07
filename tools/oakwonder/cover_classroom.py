"""Realistic classroom props for the bold cover: photo cutouts + a few drawn desk items.

A few crayons, a pencil, a ruler, paper clips, a sticky note, a glue stick, small scissors or an apple
sit in the wood margins around the pages. They may tuck slightly under a page edge; the page is pasted
on top, so titles and content are never covered. 3-5 items, chosen and placed from a seed taken from
the product slug, so the same product always gets the same cover. No seasonal colours, no kawaii
stickers, no page colouring.

Photo cutouts come from the studio's own desk-prop photographs in shared/scenes/props/ (already in the
repo). Drawn items are generated in code (Pillow), no stock imagery.
"""
from __future__ import annotations
import math, zlib
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

def _classroom_dir():
    for base in (ROOT, Path("/opt/tpt/TPT"), Path("/opt/tpt/worktrees/bold-cover")):
        d = base / "shared" / "scenes" / "props" / "classroom"
        if d.is_dir():
            return d
    return None

def load_photo(name):
    d = _classroom_dir()
    p = d / (name + ".png") if d else None
    return Image.open(p).convert("RGBA") if p and p.is_file() else None

def _s(im, s=4):
    return im.resize((max(1, im.width // s), max(1, im.height // s)), Image.LANCZOS)

def _font(size):
    for p in (ROOT / "brand-vault/fonts/Poppins-Bold.ttf",
              Path("/opt/tpt/TPT/brand-vault/fonts/Poppins-Bold.ttf"),
              Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")):
        if p.is_file():
            return ImageFont.truetype(str(p), size)
    return ImageFont.load_default()

def draw_ruler(length=640, height=78):
    """A pale wooden school ruler with centimetre ticks."""
    s = 4; L, H = length * s, height * s
    im = Image.new("RGBA", (L + 8 * s, H + 8 * s), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    o = 4 * s
    d.rounded_rectangle([o, o + 4 * s, o + L, o + H], radius=2 * s, fill=(168, 122, 70))
    d.rounded_rectangle([o, o, o + L, o + H - 4 * s], radius=2 * s, fill=(232, 204, 148))
    a = np.asarray(im).astype(np.float32)
    rng = np.random.default_rng(3)
    grain = np.asarray(Image.fromarray((rng.random((max(2, im.height // 3), max(2, im.width // 80))) * 255).astype(np.uint8)
                                       ).resize(im.size, Image.BICUBIC), np.float32) / 255
    m = a[..., 3] > 0
    a[m, :3] *= (0.96 + 0.08 * grain[..., None][m])
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGBA"); d = ImageDraw.Draw(im)
    ink = (70, 48, 28)
    usable = L - 10 * s; origin = o + 5 * s; top = o
    for i in range(0, 17):
        x = origin + int(i * usable / 16)
        hh = 22 * s if i % 2 == 0 else 12 * s
        d.rectangle([x, top + 5 * s, x + s, top + 5 * s + hh], fill=ink)
        if i % 2 == 0 and i not in (0, 16):
            d.text((x, top + 28 * s), str(i), font=_font(11 * s), fill=ink, anchor="mt")
    return _s(im, s)

def draw_clips():
    """Two silver gem paper clips, slightly overlapping, with a metallic wire look."""
    s = 4
    def one(w, h):
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        t = max(8, w // 9)
        pad = t // 2 + 2
        def stroke(color, width, dx=0, dy=0):
            d = ImageDraw.Draw(im)
            d.rounded_rectangle([pad+dx, pad+dy, w-pad+dx, h-pad+dy], radius=(w-2*pad)//2, outline=color, width=width)
            d.rounded_rectangle([pad+t+4+dx, pad+int(0.18*h)+dy, w-pad-t-2+dx, h-pad-4+dy],
                                radius=max(2, (w-2*pad-2*t)//2), outline=color, width=width)
        stroke((110, 114, 120), t, 2, 3)          # contact shade
        stroke((168, 172, 180), t)
        stroke((230, 232, 236), max(2, t//3), -2, -2)   # highlight on the upper-left of the wire
        return im
    a = one(70 * s, 140 * s)
    b = one(66 * s, 132 * s).rotate(-28, resample=Image.BICUBIC, expand=True)
    canvas = Image.new("RGBA", (a.width + b.width // 2, max(a.height, b.height) + 20 * s), (0, 0, 0, 0))
    canvas.alpha_composite(a, (0, 16 * s)); canvas.alpha_composite(b, (int(0.35 * a.width), 0))
    return _s(canvas, s)

def draw_sticky(side=170, color=(255, 236, 130)):
    """A pale-yellow sticky note, slightly trapezoid, with a soft paper grain."""
    s = 4; S = side * s
    im = Image.new("RGBA", (S + 16 * s, S + 20 * s), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    o = 8 * s
    pts = [(o, o + 6 * s), (o + S, o), (o + S - 4 * s, o + S), (o + 2 * s, o + S - 2 * s)]
    d.polygon(pts, fill=color)
    d.polygon([pts[2], pts[3], (pts[3][0], pts[3][1] + 5 * s), (pts[2][0], pts[2][1] + 5 * s)],
              fill=tuple(max(0, c - 35) for c in color))
    a = np.asarray(im).astype(np.float32)
    rng = np.random.default_rng(5)
    grain = np.asarray(Image.fromarray((rng.random((max(2, im.height // 8), max(2, im.width // 8))) * 255).astype(np.uint8)
                                       ).resize(im.size, Image.BICUBIC), np.float32) / 255
    m = a[..., 3] > 0
    a[m, :3] *= (0.97 + 0.06 * grain[..., None][m])
    return _s(Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGBA"), s)

def draw_glue(length=260, thick=82):
    """An unbranded glue stick: cylindrical pale body, teal cap, a highlight stripe."""
    s = 4; L, T = length * s, thick * s
    im = Image.new("RGBA", (L + 8 * s, T + 8 * s), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    o = 4 * s
    body, cap, band = (236, 236, 240), (70, 150, 200), (50, 120, 170)
    cw = int(0.30 * L)
    d.rounded_rectangle([o, o, o + cw + 8 * s, o + T], radius=T * 0.22, fill=cap)
    d.rectangle([o + cw - 5 * s, o, o + cw + 5 * s, o + T], fill=band)
    d.rounded_rectangle([o + cw, o + 2 * s, o + L, o + T - 2 * s], radius=T * 0.18, fill=body)
    d.ellipse([o + L - T * 0.55, o + 2 * s, o + L, o + T - 2 * s], fill=(214, 214, 220))
    # cylindrical shade along the thickness
    a = np.asarray(im).astype(np.float32)
    yy = np.linspace(-1, 1, im.height, dtype=np.float32)[:, None]
    shade = 0.78 + 0.28 * (1 - yy ** 2) - 0.08 * np.clip(yy, 0, 1)   # (H,1)
    m = a[..., 3] > 0
    a[..., :3] *= shade[..., None]
    y0, y1 = int(o + T * 0.16), int(o + T * 0.34)
    a[y0:y1, :, :3] = a[y0:y1, :, :3] * 0.55 + 255 * 0.45
    a[..., :3] *= (a[..., 3:4] > 0)
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGBA")
    return _s(im, s)

def draw_scissors(length=280):
    """Small rounded-tip school scissors, top-down, blades slightly open, filled handles."""
    s = 4; L = length * s; H = int(0.62 * L)
    im = Image.new("RGBA", (L + 8 * s, H + 8 * s), (0, 0, 0, 0))
    o = 4 * s
    silver, dark = (198, 202, 208), (150, 154, 160)
    handle_a, handle_b = (46, 122, 196), (36, 100, 172)
    px, py = o + int(0.46 * L), o + H // 2
    def blade(ang, fill):
        bl = Image.new("RGBA", im.size, (0, 0, 0, 0)); bd = ImageDraw.Draw(bl)
        tip_x = o + L - 6 * s
        body = [(px, py - 8 * s), (px + 0.22 * L, py - 12 * s), (tip_x, py - 4 * s),
                (tip_x, py + 4 * s), (px + 0.22 * L, py + 8 * s), (px, py + 8 * s)]
        bd.polygon(body, fill=fill)
        bd.ellipse([tip_x - 10 * s, py - 7 * s, tip_x + 8 * s, py + 7 * s], fill=fill)
        return bl.rotate(ang, center=(px, py), resample=Image.BICUBIC)
    im.alpha_composite(blade(8, silver)); im.alpha_composite(blade(-8, dark))
    def loop(y0, y1, col):
        layer = Image.new("RGBA", im.size, (0, 0, 0, 0)); ld = ImageDraw.Draw(layer)
        box = [o + 2 * s, y0, px - 2 * s, y1]
        ld.ellipse(box, fill=col)
        inset = [box[0] + 11 * s, box[1] + 11 * s, box[2] - 11 * s, box[3] - 11 * s]
        ld.ellipse(inset, fill=(0, 0, 0, 0))
        # punch the hole properly
        alpha = np.asarray(layer)
        # re-punch: draw inner ellipse as transparent
        mask = Image.new("L", im.size, 0); ImageDraw.Draw(mask).ellipse(inset, fill=255)
        a = np.asarray(layer).copy()
        a[np.asarray(mask) > 0, 3] = 0
        return Image.fromarray(a, "RGBA")
    im.alpha_composite(loop(py - int(0.24 * L), py + 6 * s, handle_a))
    im.alpha_composite(loop(py - 6 * s, py + int(0.24 * L), handle_b))
    d = ImageDraw.Draw(im)
    d.ellipse([px - 9 * s, py - 9 * s, px + 9 * s, py + 9 * s], fill=(176, 180, 186))
    d.ellipse([px - 4 * s, py - 4 * s, px + 4 * s, py + 4 * s], fill=(120, 124, 130))
    return _s(im, s)

def draw_apple(size=180):
    """A red apple with a stem, a leaf and a specular highlight."""
    s = 4; S = size * s
    im = Image.new("RGBA", (S + 20 * s, S + 24 * s), (0, 0, 0, 0))
    W, H = im.size
    cy, cx = int(0.55 * H), W // 2
    yy, xx = np.ogrid[:H, :W]
    rx, ry = 0.36 * S, 0.38 * S
    nx = (xx - cx) / rx
    ny = (yy - (cy + 4 * s)) / ry
    ny2 = ny + 0.10 * np.exp(-(nx ** 2) * 8) * np.clip(-ny, 0, 1)
    r2 = nx ** 2 + ny2 ** 2
    mask = r2 <= 1.0
    mid = np.array([196, 36, 40], np.float32); dark = np.array([140, 18, 24], np.float32)
    shade = np.clip(0.5 + 0.7 * (-0.55 * nx + -0.35 * ny2), 0, 1)
    col = dark + (mid - dark) * shade[..., None]
    hi = np.clip(1.0 - ((nx - 0.28) ** 2 + (ny2 + 0.28) ** 2) / 0.10, 0, 1)
    col = col + (np.array([255, 230, 210], np.float32) - col) * (hi ** 2)[..., None] * 0.55
    a = np.zeros((H, W, 4), np.float32)
    a[mask, :3] = col[mask]; a[mask, 3] = 255
    edge = (r2 > 0.92) & (r2 <= 1.04)
    a[edge, 3] = np.clip((1.04 - r2[edge]) / 0.12 * 255, 0, 255)
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGBA")
    d = ImageDraw.Draw(im)
    d.rectangle([cx - 3 * s, cy - int(0.42 * S) - 14 * s, cx + 3 * s, cy - int(0.32 * S)], fill=(90, 58, 32))
    leaf = Image.new("RGBA", im.size, (0, 0, 0, 0)); ld = ImageDraw.Draw(leaf)
    lx, ly = cx + 6 * s, cy - int(0.40 * S) - 4 * s
    ld.ellipse([lx, ly - 10 * s, lx + 28 * s, ly + 10 * s], fill=(62, 140, 58))
    im.alpha_composite(leaf.rotate(-28, center=(lx, ly), resample=Image.BICUBIC))
    return _s(im, s)

PHOTO = {
    "crayon-blue": "crayon-blue", "crayon-yellow": "crayon-yellow",
    "crayon-red": "crayon-red", "pencil-yellow": "pencil-yellow", "pencil-wood": "pencil-wood",
    "pen-black": "pen-black", "tape-blue": "tape-blue",
}
DRAW = {
    "ruler": draw_ruler, "clips": draw_clips, "sticky": draw_sticky,
    "glue": draw_glue, "scissors": draw_scissors, "apple": draw_apple,
}
WRITING = ["crayon-red", "crayon-blue", "crayon-yellow", "pencil-wood", "pencil-yellow"]
EXTRAS = ["ruler", "clips", "sticky", "glue", "scissors", "apple", "tape-blue", "pen-black"]
_CACHE = {}

def sprite(kind):
    if kind in _CACHE:
        return _CACHE[kind]
    if kind in PHOTO:
        im = load_photo(PHOTO[kind])
        if im is None:
            return None
    elif kind in DRAW:
        im = DRAW[kind]()
    else:
        return None
    _CACHE[kind] = im
    return im

def kit():
    out = {}
    for k in list(PHOTO) + list(DRAW):
        im = sprite(k)
        if im is not None:
            out[k] = im
    return out

def _fit(im, longest):
    sc = longest / max(im.size)
    return im.resize((max(1, int(im.width * sc)), max(1, int(im.height * sc))), Image.LANCZOS)

def _axis(spr):
    """(angle_deg, elongation ratio). Angle 0 = long axis points right, 90 = down."""
    a = np.asarray(spr.getchannel("A")) > 40
    ys, xs = np.nonzero(a)
    if xs.size < 20:
        return 0.0, 1.0
    vals, vecs = np.linalg.eigh(np.cov(xs.astype(np.float64), ys.astype(np.float64)))
    ev = vecs[:, -1]
    ratio = float(vals[-1] / max(vals[0], 1e-9))
    return math.degrees(math.atan2(ev[1], ev[0])), ratio

def principal_angle(spr):
    return _axis(spr)[0]

def align(spr, side, tilt):
    """Rotate so the long axis follows the margin, then apply a small tilt in degrees."""
    want = (90.0 if side in ("L", "R") else 0.0) + tilt
    cur, ratio = _axis(spr)
    if ratio < 1.8:     # compact items (apple, sticky, clips): do not stand them on their side
        return spr.rotate(tilt, resample=Image.BICUBIC, expand=True)
    def err(im):
        a = principal_angle(im)
        return min(abs((a - want + 180) % 360 - 180), abs((a - want + 360) % 360 - 180))
    best, best_e = spr, 999
    for d in (want - cur, want - cur + 180, want - cur - 180,
              cur - want, cur - want + 180, cur - want - 180):
        im = spr.rotate(d, resample=Image.BICUBIC, expand=True)
        e = err(im)
        if e < best_e:
            best, best_e = im, e
    return best


def _shadow_paste(panel, spr, pos, blur=10, off=(6, 12), op=0.40):
    a = spr.getchannel("A")
    sh = Image.new("L", panel.size, 0)
    sh.paste(a, (pos[0] + off[0], pos[1] + off[1]))
    sh = sh.filter(ImageFilter.GaussianBlur(blur)).point(lambda v: int(v * op))
    panel.paste(Image.new("RGB", panel.size, (70, 42, 16)), (0, 0), sh)
    panel.paste(spr.convert("RGB"), pos, a)

def page_box(pw, ph, page_path, height_frac, dy=0):
    pg = Image.open(page_path)
    h = int(ph * height_frac); w = int(pg.width * h / pg.height)
    if w > pw * 0.9:
        w = int(pw * 0.9); h = int(pg.height * w / pg.width)
    return (pw - w) // 2, (ph - h) // 2 + dy, w, h

# side in {L,R,T,B}, t along that margin in [0,1], angle, longest px, preferred kinds
# Long items go in the wide side margins (the big panel's top/bottom margins are only ~75 px,
# too tight for a crayon or pencil — those would vanish under the page).
LONG = ("pencil-wood", "pencil-yellow", "crayon-red", "crayon-blue", "crayon-yellow", "ruler", "pen-black")
SMALL = ("clips", "apple", "sticky", "glue", "scissors", "tape-blue")
SLOTS = {
    "left": [
        ("L", 0.36,  12, 360, LONG),
        ("L", 0.74, -10, 340, LONG),
        ("L", 0.90,  18, 180, SMALL),
        ("R", 0.88,  20, 170, SMALL),
    ],
    "top": [
        ("R", 0.50,  12, 230, SMALL + ("pen-black",)),
        ("R", 0.82,  12, 200, SMALL),
        ("T", 0.60,  -8, 280, LONG),
    ],
    "bottom": [
        ("R", 0.50,  18, 230, SMALL),
        ("R", 0.82,  -8, 200, SMALL + ("pen-black",)),
        ("B", 0.45,   8, 280, LONG),
    ],
}

def _margin_point(box, pw, ph, side, t):
    x0, y0, w, h = box
    if side == "L":
        return (x0 * 0.50, y0 + t * h)
    if side == "R":
        return (x0 + w + (pw - (x0 + w)) * 0.50, y0 + t * h)
    if side == "T":
        return (x0 + t * w, y0 * 0.50)
    if side == "B":
        return (x0 + t * w, y0 + h + (ph - (y0 + h)) * 0.50)
    return (pw / 2, ph / 2)

def place(panel, box, items, rng, tuck=0.18):
    """Paste each (kind, sprite, slot) into the wood margin. Returns placements."""
    pw, ph = panel.size
    x0, y0, w, h = box
    placed = []
    for kind, spr0, slot in items:
        side, t, angle, longest, _pref = slot
        spr = align(_fit(spr0, longest), side, angle + float(rng.uniform(-4, 4)))
        cx, cy = _margin_point(box, pw, ph, side, t)
        bb = spr.getchannel("A").getbbox()
        if not bb:
            continue
        # Anchor the sprite to the page edge (slight tuck) so a long rotated item is not
        # centred on a thin margin and then chopped off by the panel.
        inset = 10
        if side == "L":
            pos = ((x0 + inset) - bb[2], int(cy - (bb[1] + bb[3]) / 2))
        elif side == "R":
            pos = ((x0 + w - inset) - bb[0], int(cy - (bb[1] + bb[3]) / 2))
        elif side == "T":
            pos = (int(cx - (bb[0] + bb[2]) / 2), (y0 + inset) - bb[3])
        else:
            pos = (int(cx - (bb[0] + bb[2]) / 2), (y0 + h - inset) - bb[1])
        a = np.asarray(spr.getchannel("A"))
        vis = 1.0
        for _try in range(10):
            px0, py0 = pos
            ix0, iy0 = max(px0, x0), max(py0, y0)
            ix1, iy1 = min(px0 + spr.width, x0 + w), min(py0 + spr.height, y0 + h)
            if ix1 <= ix0 or iy1 <= iy0:
                ov = 0.0
            else:
                ov = float(a[iy0 - py0:iy1 - py0, ix0 - px0:ix1 - px0].sum()) / (float(a.sum()) + 1e-6)
            vx0, vy0 = max(0, px0), max(0, py0)
            vx1, vy1 = min(pw, px0 + spr.width), min(ph, py0 + spr.height)
            if vx1 <= vx0 or vy1 <= vy0:
                vis = 0.0
            else:
                vis = float(a[vy0 - py0:vy1 - py0, vx0 - px0:vx1 - px0].sum()) / (float(a.sum()) + 1e-6)
            if ov <= tuck and vis >= 0.80:
                break
            # too much under the page -> move outward; too much off the panel -> move inward
            step = 8 if ov > tuck else -8
            if side == "L":
                pos = (pos[0] - step, pos[1])
            elif side == "R":
                pos = (pos[0] + step, pos[1])
            elif side == "T":
                pos = (pos[0], pos[1] - step)
            else:
                pos = (pos[0], pos[1] + step)
        else:
            if vis < 0.70:
                continue
        rad = max(spr.size) / 2
        cxp, cyp = pos[0] + spr.width / 2, pos[1] + spr.height / 2
        if any(math.hypot(cxp - px, cyp - py) < 0.55 * (rad + pr) for px, py, pr, _k in placed):
            continue
        _shadow_paste(panel, spr, pos,
                      blur=max(6, int(rad / 16)), off=(int(rad / 20) + 3, int(rad / 14) + 4))
        placed.append((cxp, cyp, rad, kind))
    return placed

def pick(slug, items_kit=None, n=None):
    """3-5 items, at least one writing tool, no duplicate kinds (two crayons of different colours are ok).

    Returns {panel_name: [(kind, sprite, slot), ...]}.
    """
    rng = np.random.default_rng(zlib.crc32((slug or "cover").encode()) & 0xffffffff)
    k = items_kit or kit()
    writing = [x for x in WRITING if x in k]
    extras = [x for x in EXTRAS if x in k]
    n = int(n or rng.integers(4, 6))
    chosen = []
    if writing:
        rng.shuffle(writing)
        cray = [x for x in writing if x.startswith("crayon")]
        pens = [x for x in writing if x.startswith("pencil")]
        if cray and pens:
            chosen = [cray[0], pens[0]]
        else:
            chosen = writing[:2]
    rest = [x for x in extras if x not in chosen]
    rng.shuffle(rest)
    for x in rest:
        if len(chosen) >= n:
            break
        chosen.append(x)
    n_left = 3 if len(chosen) >= 5 else 2
    plan = {"left": chosen[:n_left], "top": chosen[n_left:n_left + 1], "bottom": chosen[n_left + 1:n_left + 2]}
    out = {}
    used_slots = {p: set() for p in plan}
    for panel, kinds in plan.items():
        slots = list(SLOTS[panel]); rng.shuffle(slots)
        packed = []
        for kind in kinds:
            pref = [s for s in slots if kind in s[4] and s not in used_slots[panel]]
            any_ = [s for s in slots if s not in used_slots[panel]]
            slot = (pref or any_ or [slots[0]])[0]
            used_slots[panel].add(slot)
            packed.append((kind, k[kind], slot))
        out[panel] = packed
    return out
