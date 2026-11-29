"""Oak & Wonder CORAL marketing set (default style): cover + 4 thumbnails, 1600x1600 (+ -820 preview).

Method (never fake the product): the image model makes a desk photo with BLANK sheets; this
script finds the sheets (or uses given corners), perspective-warps the REAL page renders onto
them, multiplies them with the photo's own lighting, adds a light blur + grain, and sets all
text in code - ONLY in the coral header and the footer, never on the photo.

  tools/ow marketing_coral build/<slug>/marketing-coral.json [out_dir]   (paths in spec are relative to the spec file)
  Writes cover.png + thumb-1..4.png (1600x1600), *-820.png previews, cover-page.png (1632x2112 PDF page 1),
  _qa.json (read by tools/ow mqa) and _coral.json.

spec = {"grade_label": "KINDERGARTEN", "pages": 28, "out_dir": "marketing/coral",
        "assets": [{"name": "cover", "title": "THANKSGIVING|WRITING", "sub": "NO PREP KINDERGARTEN PACKET",
                    "scene": "scenes/hero.jpg", "pages": ["hi/p-05.png"], "corners": [[[x,y]x4]] (optional)}, ...]}
HAND (default on): each scene shows a child's hand + pencil/crayon (see shared/prompts/desk_scene_coral_hand_*.txt).
  The hand/pencil pixels inside the sheets are masked (non-paper = HSV sat >= hand_sat% or V <= hand_lum) and pasted
  back ON TOP of the warped real page with a soft shadow on the page. Per-asset keys: "hand_side" (right|bottom-right|
  left|bottom-left|none), "hand_box" [x0,y0,x1,y1] scene px, "hand_sat" (23; use 12 if a cream cuff lies on the sheet),
  "hand_lum" (110), "hand_exclude" [polygons] to drop the hand's own shadow from the mask, "hand": false to skip.
  Mask <0.3% or >20% of the sheets -> hand-free fallback (logged, _qa.json "hand": "fallback").
'|' in a title = line break (use 2 lines for long titles).  Pure Pillow, no numpy/cv2.
"""
from __future__ import annotations
import json, sys, random
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageChops

HERE = Path(__file__).resolve().parent
FONT = next((p for p in [HERE / "fonts" / "Fredoka-VariableFont_wdth,wght.ttf"] if p.exists()), None) or next((p for p in [HERE / "fonts" / "Fredoka-VariableFont_wdth,wght.ttf", HERE / "Fredoka-VariableFont_wdth,wght.ttf"] if p.exists()), None)
W = 1600; MX = 60; FH = 120; FRAMEW = 6
GHOST_TARGET = 0.010   # page must cover its sheet: <=1% of the sheet may show as blank paper
from . import brand_profile as _BP     # brand values are data, never constants
from . import common as _C
from . import scenebank as _SB

_BRAND = _BP.active()


def _rgb(value, fallback):
    try:
        v = (value or "").lstrip("#")
        return tuple(int(v[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return fallback


_STUDIO = (_BRAND.get("store_name") or "Oak & Wonder Studio").strip() == "Oak & Wonder Studio"
if _STUDIO:
    # Oak & Wonder: the approved coral look, unchanged (coral header, brick pill,
    # cream subtitle, white/charcoal footer, charcoal frame, white Fredoka 700 title).
    CORAL = _rgb(_BRAND.get("coral_header"), (222, 82, 52))
    BRICK = _rgb(_BRAND.get("coral_pill"), (160, 48, 26))
    CREAM = _rgb(_BRAND.get("coral_cream"), (255, 244, 224))
    CHAR = _rgb(_BRAND.get("coral_ink"), (40, 40, 40))
else:
    # A seller: their own brand file decides header, pill, subtitle, footer/frame and font.
    CORAL = _rgb(_BRAND.get("header_color"), (40, 40, 40))
    BRICK = _rgb(_BRAND.get("strip_color"), (200, 200, 200))
    CREAM = _rgb(_BRAND.get("strip_text_color"), (34, 34, 34))
    CHAR = _rgb(_BRAND.get("ink_color"), (17, 17, 17))
WHITE = (255, 255, 255)


def _lum(c): return 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]


TITLE_FILL = WHITE if _lum(CORAL) < 165 else CHAR          # readable on any header colour
STUDIO_LABEL = (_BRAND.get("store_name") or "Oak & Wonder Studio").upper()


def _font_file(name):
    """A heading font from the brand, looked up in the project font folders."""
    if not name:
        return None
    key = name.lower().replace(" ", "")
    root = HERE.parent.parent
    for d in (HERE / "fonts", root / "brand-vault" / "fonts", root / "tools" / "fonts",
              root / "control-center" / "static" / "fonts"):
        for f in (sorted(d.glob("*")) if d.is_dir() else []):
            if f.suffix.lower() in (".ttf", ".otf") and f.name.lower().replace(" ", "").startswith(key):
                return f
    return None


if not _STUDIO:
    FONT = _font_file(_BRAND.get("heading_font")) or FONT
TRACK = -0.02; WIDTH = 85; LH = 0.92

def FF(size, weight=700, width=100):
    f = ImageFont.truetype(str(FONT), size)
    try:
        ax = f.get_variation_axes()
        f.set_variation_by_axes([weight if b"eight" in (a.get("name") or b"") or "eight" in str(a.get("name")) else width for a in ax])
    except Exception: pass
    return f

# ---------------------------------------------------------------- geometry
def _solve(A, b):
    n = len(b); M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c])); M[c], M[p] = M[p], M[c]
        for r in range(n):
            if r != c:
                f = M[r][c] / M[c][c]; M[r] = [x - f * y for x, y in zip(M[r], M[c])]
    return [M[i][n] / M[i][i] for i in range(n)]

def coeffs(dst, src):
    A, b = [], []
    for (x, y), (u, v) in zip(dst, src):
        A.append([x, y, 1, 0, 0, 0, -u * x, -u * y]); b.append(u)
        A.append([0, 0, 0, x, y, 1, -v * x, -v * y]); b.append(v)
    return _solve(A, b)

def _hull(pts):
    """Convex hull (monotone chain): the min-area rectangle only needs the hull, not 50k pixels."""
    pts = sorted(set(pts))
    if len(pts) < 4: return pts
    def half(seq):
        out = []
        for p in seq:
            while len(out) >= 2 and (out[-1][0] - out[-2][0]) * (p[1] - out[-2][1]) - \
                    (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0]) <= 0: out.pop()
            out.append(p)
        return out
    return half(pts)[:-1] + half(pts[::-1])[:-1]


def _rect_at(hull, deg):
    import math
    th = math.radians(deg); ux, uy = math.cos(th), math.sin(th); vx, vy = -uy, ux
    us = [p[0] * ux + p[1] * uy for p in hull]; vs = [p[0] * vx + p[1] * vy for p in hull]
    return (max(us) - min(us)) * (max(vs) - min(vs)), min(us), max(us), min(vs), max(vs), th


def _quad(points):
    """Minimum-area rectangle around the sheet's paper pixels, grown 0.5 % to cover the edge.

    A blob's extreme points give a twisted quad as soon as a hand bites a corner, and a PCA frame
    tilts when a highlight skews the blob; the min-area rectangle is exact for a rotated sheet."""
    import math
    hull = _hull([(round(x, 1), round(y, 1)) for x, y in points])
    if len(hull) < 4: raise SystemExit("blob too small to fit a sheet")
    best = min((_rect_at(hull, d) for d in range(0, 90)), key=lambda r: r[0])
    for d10 in range(int(math.degrees(best[5]) * 10) - 20, int(math.degrees(best[5]) * 10) + 21):
        r = _rect_at(hull, d10 / 10.0)
        if r[0] < best[0]: best = r
    _, u0, u1, v0, v1, th = best
    ux, uy = math.cos(th), math.sin(th); vx, vy = -uy, ux
    if (u1 - u0) > (v1 - v0):            # portrait sheet: make u the width and v the height
        ux, uy, vx, vy = vx, vy, ux, uy
        u0, u1, v0, v1 = v0, v1, u0, u1
    mu, mv = (u0 + u1) / 2, (v0 + v1) / 2
    du, dv = (u1 - u0) / 2 * 1.005, (v1 - v0) / 2 * 1.005
    pts = [(mu - du, mv - dv), (mu + du, mv - dv), (mu + du, mv + dv), (mu - du, mv + dv)]
    return _canon([(a * ux + b * vx, a * uy + b * vy) for a, b in pts])


_PAPER = {}


def _paper_image(scene):
    """White-ish pixels of the photo, computed once per scene (cheap to reuse, slow to rebuild)."""
    key = id(scene)
    if key not in _PAPER:
        from PIL import ImageChops
        L = scene.convert("L"); S = scene.convert("HSV").getchannel("S")
        _PAPER[key] = ImageChops.multiply(L.point(lambda v: 255 if v > 150 else 0),
                                          S.point(lambda v: 255 if v < 45 else 0))
    return _PAPER[key]


def _edge_score(scene, q) -> float:
    """How well a quad follows the paper edge, 0..2: 1 = paper just inside, 1 = wood just outside.

    Direct and hand-proof: the middle of the sheet is ignored, so a hand or a crayon on the page
    does not look like misalignment, while a quad that swallows wood or cuts into the paper does."""
    from PIL import ImageChops
    from .marketing_coral import _quad_mask, _grow
    paper = _paper_image(scene)
    inside = _quad_mask(scene.size, [tuple(p) for p in _grow(q, -0.02)])
    deeper = _quad_mask(scene.size, [tuple(p) for p in _grow(q, -0.05)])
    outside = ImageChops.subtract(_quad_mask(scene.size, [tuple(p) for p in _grow(q, 0.02)]),
                                  _quad_mask(scene.size, [tuple(p) for p in _grow(q, 0.005)]))
    ring_in = ImageChops.subtract(inside, deeper)
    def frac(m):
        a = sum(m.histogram()[128:]) or 1
        return sum(ImageChops.multiply(m, paper).histogram()[128:]) / a
    return frac(ring_in) + (1 - frac(outside))


def _paper_share(scene, q) -> float:
    """How much of the quad is actually paper: a quad that swallows wood is not a sheet."""
    from PIL import ImageChops
    from .marketing_coral import _quad_mask
    m = _quad_mask(scene.size, [tuple(p) for p in q])
    a = sum(m.histogram()[128:]) or 1
    return sum(ImageChops.multiply(m, _paper_image(scene)).histogram()[128:]) / a


def _canon(pts):
    """Order four corners as TL, TR, BR, BL (the page warp relies on this order)."""
    import math
    cx = sum(p[0] for p in pts) / 4; cy = sum(p[1] for p in pts) / 4
    pts = sorted(pts, key=lambda p: math.atan2(p[1] - cy, p[0] - cx))
    i = min(range(4), key=lambda j: pts[j][0] + pts[j][1]); pts = pts[i:] + pts[:i]
    cr = lambda o, a, b: (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    if cr(pts[0], pts[1], pts[3]) < 0: pts = [pts[0]] + pts[1:][::-1]
    return pts


def _rect_quad(points, grow=1.005):
    """Minimum-area rectangle around these paper pixels (rotated to the sheet), grown by `grow`.

    Exact for a rotated sheet: no twist from a hand bite, no tilt from a highlight."""
    import math
    hull = _hull([(round(x, 1), round(y, 1)) for x, y in points])
    if len(hull) < 4: raise SystemExit("blob too small to fit a sheet")
    best = min((_rect_at(hull, d) for d in range(0, 90)), key=lambda r: r[0])
    base = int(math.degrees(best[5]) * 10)
    for d10 in range(base - 20, base + 21):
        r = _rect_at(hull, d10 / 10.0)
        if r[0] < best[0]: best = r
    _, u0, u1, v0, v1, th = best
    ux, uy = math.cos(th), math.sin(th); vx, vy = -uy, ux
    if (u1 - u0) > (v1 - v0):                    # portrait sheet: u is width, v is height
        ux, uy, vx, vy = vx, vy, ux, uy
        u0, u1, v0, v1 = v0, v1, u0, u1
    mu, mv = (u0 + u1) / 2, (v0 + v1) / 2
    du = (u1 - u0) / 2 * grow; dv = (v1 - v0) / 2 * grow
    pts = [(mu - du, mv - dv), (mu + du, mv - dv), (mu + du, mv + dv), (mu - du, mv + dv)]
    return _canon([(a * ux + b * vx, a * uy + b * vy) for a, b in pts])


def find_sheets(scene, n, lum=185, sat=34):
    """The n largest bright, unsaturated blobs = blank sheets, left to right, each [TL,TR,BR,BL]."""
    sm = scene.convert("RGB").copy(); sm.thumbnail((400, 400)); w, h = sm.size; px = sm.load(); k = scene.width / w
    ok = [[(lambda r, g, b: (.299*r+.587*g+.114*b) > lum and max(r, g, b)-min(r, g, b) < sat)(*px[x, y]) for x in range(w)] for y in range(h)]
    seen = [[False]*w for _ in range(h)]; comps = []
    for y in range(h):
        for x in range(w):
            if ok[y][x] and not seen[y][x]:
                c = []; st = [(x, y)]; seen[y][x] = True
                while st:
                    cx, cy = st.pop(); c.append((cx, cy))
                    for nx, ny in ((cx+1, cy), (cx-1, cy), (cx, cy+1), (cx, cy-1)):
                        if 0 <= nx < w and 0 <= ny < h and ok[ny][nx] and not seen[ny][nx]: seen[ny][nx] = True; st.append((nx, ny))
                comps.append(c)
    comps = sorted(comps, key=len, reverse=True)[:n]
    if len(comps) < n or len(comps[-1]) < w*h*0.04: raise SystemExit("could not find the blank sheets - give 'corners' by hand or use another scene")
    out = []
    for c in comps:
        # min-area rectangle of the sheet's own pixels: blob extremes twist the quad as soon as a
        # hand bites a corner, and a twisted quad renders a page that is not square to the paper
        out.append(_rect_quad([(x * k + k / 2, y * k + k / 2) for x, y in c], grow=1.004))
    out = [list(map(tuple, o)) for o in out]
    return sorted(out, key=lambda q: q[0][0])


SEAM_PROTECT = True     # keep the paper's contact shadow off the hand (tests flip this off)
NEUTRAL_LIGHT = False   # sheetless scenes: pin the pasted page target to clean white


# ---- child's hand on top of the real page (default since Nov 2026) ----
HAND_SIDES = {"right": (0.62, 0.40, 1.0, 1.0), "bottom-right": (0.60, 0.45, 1.0, 1.0), "left": (0.0, 0.40, 0.38, 1.0), "bottom-left": (0.0, 0.45, 0.40, 1.0)}
def paper_mask(scene, sat_max=23, lum_min=110):
    """Pixels that read as blank paper (low saturation, bright) - the inverse of what a hand covers."""
    hsv = scene.convert("HSV"); _, S_, V_ = hsv.split()
    return ImageChops.multiply(S_.point(lambda v: 255 if v < sat_max * 2.55 else 0),
                               V_.point(lambda v: 255 if v > lum_min else 0))


def occluder(scene, quads, sat_max=23, lum_min=110, box=None, exclude=None, clip_sheets=True):
    """mask (L) of non-paper pixels inside the sheets (hand, pencil, sleeve), largest blobs only"""
    hsv = scene.convert("HSV"); _, S, V = hsv.split()
    paper = ImageChops.multiply(S.point(lambda v: 255 if v < sat_max*255/100*2.55/2.55 else 0), V.point(lambda v: 255 if v > lum_min else 0))
    inside = Image.new("L", scene.size, 0); d = ImageDraw.Draw(inside)
    for q in quads: d.polygon([tuple(p) for p in q], fill=255)
    if box:      # feathered: a hard box cut shows up as a straight edge pasted onto the page
        b = Image.new("L", scene.size, 0); ImageDraw.Draw(b).rectangle(box, fill=255)
        b = b.filter(ImageFilter.GaussianBlur(max(6, scene.width // 90)))
        inside = ImageChops.multiply(inside, b.point(lambda v: 255 if v > 40 else 0).filter(ImageFilter.GaussianBlur(2)))
    rim = max(3, (scene.width // 300) | 1)          # shrink the containment: the grown page quad
    inside = inside.filter(ImageFilter.MinFilter(rim))   # overhangs the sheet into bare wood
    if not clip_sheets:
        # the hand crosses the page edge: a mask that stops at the paper cuts the wrist with a
        # straight line. Off the paper the paste is scene-over-scene, so it costs nothing.
        inside = Image.new("L", scene.size, 255)
        if box:
            b = Image.new("L", scene.size, 0); ImageDraw.Draw(b).rectangle(box, fill=255)
            inside = b.filter(ImageFilter.GaussianBlur(max(6, scene.width // 90))).point(lambda v: 255 if v > 40 else 0)
    occ = ImageChops.multiply(inside, ImageChops.invert(paper))
    if exclude:
        ex = Image.new('L', scene.size, 255); dx = ImageDraw.Draw(ex)
        for p in exclude: dx.polygon([tuple(q) for q in p], fill=0)
        occ = ImageChops.multiply(occ, ex)
    occ = occ.filter(ImageFilter.MedianFilter(5)).filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.MinFilter(3))
    return occ

def hand_mask(scene, quads, asset):
    """hand+pencil mask in scene px, or None (hand-free fallback) if masking looks wrong"""
    box = asset.get("hand_box")
    if not box:
        side = asset.get("hand_side")
        if not side:
            raise SystemExit(f"{asset.get('name')}: scene promises a hand but no hand_side is set - "
                             "the mask would look at a guessed corner and paint the wrong part of the page")
        fx0, fy0, fx1, fy1 = HAND_SIDES[side]
        box = [int(fx0*scene.width), int(fy0*scene.height), int(fx1*scene.width), int(fy1*scene.height)]
    try:
        # NOT clipped to the paper: the hand crosses the page edge, and a mask that stops there cuts
        # the wrist with a straight line (owner, Nov 2026). Pasting the scene over the scene off-page
        # is a no-op, so the unclipped mask costs nothing.
        occ = occluder(scene, quads, sat_max=asset.get("hand_sat", 23), lum_min=asset.get("hand_lum", 110),
                       box=box, exclude=asset.get("hand_exclude"), clip_sheets=False)
    except Exception as e:
        print(f"  hand mask failed ({e}) - hand-free fallback"); return None
    inside = Image.new("L", scene.size, 0); d = ImageDraw.Draw(inside)
    for q in quads: d.polygon([tuple(p) for p in q], fill=255)
    rim = max(3, (scene.width // 300) | 1)
    inside = inside.filter(ImageFilter.MinFilter(rim))
    on_sheet = ImageChops.multiply(occ, inside)          # the guards only count the part over paper
    a_in = sum(inside.histogram()[128:]) or 1; a_occ = sum(on_sheet.histogram()[128:])
    frac = a_occ / a_in
    # a real hand or crayon is strongly coloured or very dark; wood, paper and cast shadow are not
    hsv2 = scene.convert("HSV"); S2 = hsv2.getchannel("S"); V2 = hsv2.getchannel("V")
    skin = ImageChops.lighter(S2.point(lambda v: 255 if v >= 55 else 0), V2.point(lambda v: 255 if v <= 90 else 0))
    got = sum(ImageChops.multiply(on_sheet, skin).histogram()[128:])
    area = sum(on_sheet.histogram()[128:])
    hand_share = got / max(1, area)
    asset["_hand_share"] = round(hand_share, 3)
    if area and hand_share < 0.60:
        raise SystemExit(f"{asset.get('name')}: the masked region is only {hand_share:.0%} skin/crayon - "
                         f"the mask is on wood or shadow, not the hand (hand_side={asset.get('hand_side')})")
    if frac < 0.003 or frac > 0.15:
        raise SystemExit(f"{asset.get('name')}: hand mask covers {frac:.1%} of the sheets - the pose "
                         f"(hand_side={asset.get('hand_side')}) does not match the photo; fix the scene "
                         "or its meta.json, do not ship a thumbnail with a phantom hand")
    # the mask keeps every non-paper pixel of the hand region, sleeve included: restricting it to
    # skin tones left the cream sleeve under the page, so the print showed through the cuff
    occ = ImageChops.multiply(occ, skin.point(lambda v: 255)).filter(ImageFilter.MedianFilter(3)).filter(ImageFilter.MaxFilter(3))
    soft = on_sheet.filter(ImageFilter.MaxFilter(max(5, (scene.width // 120) | 1)))   # the sleeve next to the skin
    grown = ImageChops.multiply(ImageChops.difference(soft, skin.point(lambda v: 0)), on_sheet)
    occ = ImageChops.lighter(occ, ImageChops.multiply(grown, ImageChops.invert(paper_mask(scene))))
    return occ

def _quad_mask(size, quad, ss=4):
    """anti-aliased polygon mask (supersampled)"""
    w, h = size
    m = Image.new("L", (w*ss, h*ss), 0)
    ImageDraw.Draw(m).polygon([(p[0]*ss, p[1]*ss) for p in quad], fill=255)
    return m.resize((w, h), Image.LANCZOS)

def _masked_blur(im, m, r):
    """blur im using only pixels where m is on (normalised convolution): desk colour never
    bleeds into the paper's light map, which is what turned page edges grey."""
    mb = m.filter(ImageFilter.GaussianBlur(r))
    num = ImageChops.multiply(im, Image.merge("RGB", (m, m, m))).filter(ImageFilter.GaussianBlur(r))
    import numpy as _np
    n = _np.asarray(num, dtype=_np.float32); d = _np.asarray(mb, dtype=_np.float32)[..., None]
    return _np.where(d > 1, n * 255.0 / _np.maximum(d, 1), 0)

def _grow(q, f):
    """Scale a page quad about its own centre: f=0.02 covers a 2 % paper sliver."""
    cx = sum(p[0] for p in q) / len(q); cy = sum(p[1] for p in q) / len(q)
    return [(p[0] + (p[0] - cx) * f, p[1] + (p[1] - cy) * f) for p in q]

def sheet_ghost(scene, quad, lum=185, sat=40):
    """Share of the sheet that still shows the scene's blank paper just outside the printed page.

    The same measure composite() reports, but per quad and without rendering the page: a page
    that does not reach the sheet's edge leaves a white sliver that reads as a second edge, and
    the agent used to hand-set corners or regenerate the scene to get rid of it. Measured on a
    downscaled copy: it is a ratio, and a full-res scene per candidate costs seconds."""
    k = min(1.0, 900.0 / max(1, scene.width))
    sw, sh = max(1, int(scene.width * k)), max(1, int(scene.height * k))
    if k < 1.0:
        scene = scene.resize((sw, sh), Image.LANCZOS); quad = [(x * k, y * k) for x, y in quad]
    hsv = scene.convert("HSV").split()
    paper = ImageChops.multiply(scene.convert("L").point(lambda v: 255 if v > lum else 0),
                                hsv[1].point(lambda v: 255 if v < sat else 0))
    mask = _quad_mask((sw, sh), quad)
    mb = mask.point(lambda v: 255 if v > 250 else 0)
    ring = ImageChops.subtract(mask.filter(ImageFilter.MaxFilter(max(3, int(round(15 * k))) | 1)), mb)
    g = ImageChops.multiply(ring, paper).point(lambda v: 255 if v > 128 else 0).histogram()[255]
    return g / max(1, mb.histogram()[255])

def _nudge(q, dx, dy):
    return [(p[0] + dx, p[1] + dy) for p in q]

def _deoverlap(quads, gutter=None):
    """Re-space equal-height side-by-side quads so they never overlap.

    fit_sheets grows each quad about its OWN centre, so after an equal_sheets pass (gutter
    ~2% of the page width) the two inner edges can collide — the pair then composites with a
    doubled edge and a white sliver down the middle (thumb-1 of math-winter-activities-k,
    Nov 2026). Keep each quad's size and cy, lay them left-to-right on the pair's midpoint
    with the same gutter equal_sheets used, and accept the few-px inner sliver: it is far
    under the GHOST_MAX cap, while a 20px page-on-page overlap is a visible seam.
    """
    if len(quads) < 2: return quads
    order = sorted(range(len(quads)), key=lambda i: sum(p[0] for p in quads[i]) / 4)
    geo = []
    for i in order:
        q = quads[i]
        geo.append({"w": max(p[0] for p in q) - min(p[0] for p in q),
                    "cy": sum(p[1] for p in q) / 4})
    gap = gutter if gutter else max(10.0, geo[0]["w"] * 0.02)
    total = sum(g["w"] for g in geo) + gap * (len(geo) - 1)
    mid = (min(min(p[0] for p in quads[i]) for i in order) +
           max(max(p[0] for p in quads[i]) for i in order)) / 2
    x = mid - total / 2
    out = [list(map(tuple, q)) for q in quads]
    for g, i in zip(geo, order):
        w, cy = g["w"], g["cy"]
        q = quads[i]; h = max(p[1] for p in q) - min(p[1] for p in q)
        out[i] = [(x, cy - h / 2), (x + w, cy - h / 2), (x + w, cy + h / 2), (x, cy + h / 2)]
        x += w + gap
    # only rewrite when it actually removes an overlap; a clean pair is returned untouched
    xs1 = sorted(p[0] for p in quads[order[0]]); xs2 = sorted(p[0] for p in quads[order[1]])
    if xs1[2] <= xs2[1] + 0.5: return quads
    return out


def fit_sheets(scene, quads, target=GHOST_TARGET):
    """Grow (and, if growth stalls, shift) the page quads until the page covers its sheet.

    Detection lands a few pixels inside the paper, so a sliver of the blank sheet stays visible
    beside the warped page and QA rejects the thumbnail. Growth is <= 5 % of the sheet and a shift
    is <= 2 %, so the framing never moves appreciably. A quad that already covers its sheet is
    returned untouched."""
    cur = max(sheet_ghost(scene, q) for q in quads)
    if cur <= target: return quads
    best = (cur, _deoverlap(quads))
    shifts = ((0, 0), (-0.015, 0), (0.015, 0), (0, -0.015), (0, 0.015),
              (-0.015, -0.015), (0.015, -0.015), (-0.015, 0.015), (0.015, 0.015))
    for f in (0.0, 0.01, 0.02, 0.03, 0.05):
        grown = [(_grow(q, f) if f else [tuple(p) for p in q]) for q in quads]
        for dx, dy in shifts:
            cand = []
            for q in grown:
                w = max(p[0] for p in q) - min(p[0] for p in q); h = max(p[1] for p in q) - min(p[1] for p in q)
                cand.append(_nudge(q, dx * w, dy * h))
            g = max(sheet_ghost(scene, q) for q in cand)
            if g < best[0]: best = (g, _deoverlap(cand))
            if g <= target: return best[1]
    return best[1]


def equal_sheets(quads, gutter=None):
    """Two pages on one desk must read the same size.

    The desk photos put their sheets at slightly different depths, so a fitted pair came out as
    697x903 beside 759x982 - 9% apart, which reads as one big page and one small one (owner report).
    Every quad is resized to the pair's mean size and the row is re-spaced on its own centre with a
    constant gutter, so the pages are identical and cannot overlap however close the photo's sheets
    were. A single page is returned untouched.
    """
    if len(quads) < 2: return quads
    geo = []
    for q in quads:
        e = [((q[i][0]-q[(i+1) % 4][0])**2 + (q[i][1]-q[(i+1) % 4][1])**2) ** 0.5 for i in range(4)]
        geo.append({"w": (e[0]+e[2])/2, "h": (e[1]+e[3])/2,
                    "cx": sum(p[0] for p in q)/4, "cy": sum(p[1] for p in q)/4})
    W = sum(g["w"] for g in geo)/len(geo); H = sum(g["h"] for g in geo)/len(geo)
    # level the row: a pair that sits a few pixels out of line also reads as "one big, one small"
    cy = sum(g["cy"] for g in geo)/len(geo)
    gap = gutter if gutter else max(10.0, W*0.02)
    geo.sort(key=lambda g: g["cx"])
    total = W*len(geo) + gap*(len(geo)-1)
    mid = (geo[0]["cx"] + geo[-1]["cx"])/2
    x = mid - total/2
    out = []
    for g in geo:
        out.append([(x, cy-H/2), (x+W, cy-H/2), (x+W, cy+H/2), (x, cy+H/2)])
        x += W + gap
    return out


def composite(scene, sheets, occ=None):
    """sheets: [(page_img, quad)] -> photo with the real pages lying on the desk.

    Nov 2026 rework (owner: "grey shadow with a light blue behind the interiors"):
    the old code laid each page axis-aligned over the tilted sheet's bounding box and
    multiplied it by the scene's GREY luminance, so every corner that covered desk came
    out as a flat grey/blue-grey wedge with wood grain in it. Now the page is warped onto
    the sheet's real quad (natural perspective, the scene's own shadows stay around it),
    lit by a COLOUR light map taken only from paper pixels (warm white of the scene, no
    grey), with a warm desk-coloured contact shadow, faint edge occlusion and a gentle
    curl/lift gradient. Content stays sharp.
    """
    import numpy as np
    scene = scene.convert("RGB"); sw, sh = scene.size
    S = np.asarray(scene, dtype=np.float32)
    out = S.copy(); ghosts = []; pages_m = Image.new("L", (sw, sh), 0)
    prot = None
    if occ is not None and SEAM_PROTECT:
        # nothing the paper casts may land on the hand: where it crossed the page edge the shadowed
        # sleeve met the raw pasted hand and read as a straight seam through the wrist
        bb = occ.point(lambda v: 255 if v > 100 else 0).getbbox()
        if bb:
            pad = int(sw * 0.012)
            prot = Image.new("L", (sw, sh), 0)
            ImageDraw.Draw(prot).rectangle([bb[0] - pad, bb[1] - pad, bb[2] + pad, bb[3] + pad], fill=255)
            prot = ImageChops.invert(prot.filter(ImageFilter.GaussianBlur(max(8, sw / 50))))
    hsv = scene.convert("HSV").split()
    paper = ImageChops.multiply(scene.convert("L").point(lambda v: 255 if v > 185 else 0), hsv[1].point(lambda v: 255 if v < 40 else 0))
    for page, quad in sheets:
        page = page.convert("RGB")
        quad = [tuple(map(float, p)) for p in quad]
        pw_, ph_ = page.size
        # supersample the page once so the perspective resample stays crisp
        k = max(1.0, 1.6 * max(abs(quad[1][0]-quad[0][0]), abs(quad[2][1]-quad[1][1])) / max(pw_, ph_))
        if k > 1.0:
            page = page.resize((int(pw_*k), int(ph_*k)), Image.LANCZOS); pw_, ph_ = page.size
        cf = coeffs(quad, [(0, 0), (pw_, 0), (pw_, ph_), (0, ph_)])
        warped = page.transform((sw, sh), Image.PERSPECTIVE, cf, Image.BICUBIC, fillcolor=(255, 255, 255))
        mask = _quad_mask((sw, sh), quad).filter(ImageFilter.GaussianBlur(0.6))
        mb = mask.point(lambda v: 255 if v > 250 else 0)
        # --- colour light map from the blank sheet only (eroded so its edge never counts)
        core = mb.filter(ImageFilter.MinFilter(max(3, (sw // 200) | 1)))
        r = max(4, sw / 90)
        light = _masked_blur(scene, core, r)
        cm = np.asarray(core) > 128
        if cm.sum() < 50: cm = np.asarray(mb) > 128
        ref = np.percentile(S[cm], 90, axis=0)                     # brightest open paper colour
        # target paper white: the scene's paper hue, lifted to clean warm white
        if NEUTRAL_LIGHT:
            # sheetless scenes (baked sheets erased to wood): the light map samples wood, so the
            # paper-hue path would tint the pasted pages beige — pin the target to clean white.
            tgt = np.array([252.0, 249.0, 242.0])
        else:
            tgt = ref / max(ref.max(), 1) * 249.0
            tgt = 0.4 * tgt + 0.6 * np.array([252.0, 249.0, 242.0])
        lum = light.mean(axis=2, keepdims=True); refl = ref.mean()
        rel = np.clip(lum / max(refl, 1), 0.0, 1.08)
        med = float(np.median(rel[cm])) or 1.0
        rel = np.clip(rel / med, 0.0, 1.04)                        # open paper = clean white, not grey
        # A pasted page is white paper, not a window onto the desk's shadow. The light map is
        # sampled from the sheet in the photo, and that sheet's own edges are already shadowed by
        # the neighbouring sheet, so an unclamped rel painted a broad grey band straight over the
        # print of the page underneath (owner: "black shadow in the interiors"). Floor it: the
        # photo may only tint the page, never darken it by more than ~7%.
        rel = np.clip(rel, 0.90, 1.02)
        rel = 0.45 * rel + 0.55
        # curl/lift: the far edge from the light catches a touch more shade
        yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
        x0, x1 = min(p[0] for p in quad), max(p[0] for p in quad)
        y0, y1 = min(p[1] for p in quad), max(p[1] for p in quad)
        u = np.clip((xx - x0) / max(1, x1 - x0), 0, 1); v = np.clip((yy - y0) / max(1, y1 - y0), 0, 1)
        curl = 1.0 - 0.035 * (u * v) ** 2 - 0.012 * v
        # ambient occlusion: a faint darkening right at the paper edge where it meets the desk
        edge = np.asarray(mb.filter(ImageFilter.MinFilter(max(3, (sw // 300) | 1))).filter(ImageFilter.GaussianBlur(max(2, sw / 500))), dtype=np.float32) / 255
        ao = 0.94 + 0.06 * edge
        lit = np.asarray(warped, dtype=np.float32) / 255.0 * tgt * rel * curl[..., None] * ao[..., None]
        lit = np.clip(lit, 0, 255)
        # --- contact shadow on the desk: desk colour, darkened (multiply), tight and soft,
        # offset away from the light (light from upper-left)
        off = Image.new("L", (sw, sh), 0); off.paste(mb, (int(round(sw*0.0025)), int(round(sw*0.004))))
        cs = np.asarray(off.filter(ImageFilter.GaussianBlur(max(2, sw/260))), dtype=np.float32) / 255
        wide = np.asarray(mb.filter(ImageFilter.GaussianBlur(max(4, sw/90))), dtype=np.float32) / 255
        shade = np.clip(0.42 * cs + 0.12 * wide, 0, 0.45)[..., None]
        warm = np.array([0.80, 0.72, 0.64], dtype=np.float32)          # multiply-like, warm on wood
        if prot is not None:
            shade = shade * (np.asarray(prot, dtype=np.float32) / 255)[..., None]
        out = out * (1 - shade + shade * warm)
        m = (np.asarray(mask, dtype=np.float32) / 255)[..., None]
        out = out * (1 - m) + lit * m
        pages_m = ImageChops.lighter(pages_m, mask)
        ring = mask.filter(ImageFilter.MaxFilter(15)); ring = ImageChops.subtract(ring, mb)
        g = ImageChops.multiply(ring, paper).point(lambda v: 255 if v > 128 else 0).histogram()[255]
        ghosts.append(round(g / max(1, mb.histogram()[255]), 4))
    out = Image.fromarray(np.clip(out, 0, 255).astype("uint8"))
    if occ is not None:   # hand/pencil on top of the page + its soft shadow on the page
        # a hand cut on a 1 px edge over a 9% wash reads as a sticker floating above the sheet
        # (owner: "you still fail at the child hand"). Shadow it like a body resting on paper: a
        # wider, stronger contact shadow, then a feathered paste so the sleeve blends into the print.
        sh_ = Image.new("L", (sw, sh), 0); sh_.paste(occ, (int(sw*0.006), int(sw*0.009)))
        sh_ = ImageChops.multiply(sh_.filter(ImageFilter.GaussianBlur(max(6, sw/110))), pages_m).point(lambda v: 255-int(v*0.20))
        out = ImageChops.multiply(out, Image.merge("RGB", (sh_, sh_, sh_)))
        # contact shadow: the last few pixels of paper around the skin go dark. It has to be a RING
        # outside the mask - anything painted under the hand is covered again when the hand is pasted,
        # which is why the first attempt left the hand looking airbrushed onto the page.
        ring = ImageChops.subtract(occ.filter(ImageFilter.GaussianBlur(max(2, sw/700))), occ)
        ring = ImageChops.multiply(ring, pages_m).point(lambda v: 255-int(v*0.38))
        out = ImageChops.multiply(out, Image.merge("RGB", (ring, ring, ring)))
        # a hard mask: a semi-transparent edge painted the desk photo over the print as a grey haze
        hand = scene
        try:   # a vertical band in the source photo would reappear across the wrist: flatten it here only
            import numpy as _np
            g = _np.asarray(scene.convert("L"), dtype=_np.float32)
            colp = g[int(sh*0.25):int(sh*0.85)].mean(axis=0)
            sm_ = _np.convolve(colp, _np.ones(5)/5, mode="same")
            band = _np.clip(-(sm_ - _np.convolve(sm_, _np.ones(81)/81, mode="same")), -6, 6)
            if float(_np.abs(band).max()) > 0.8:
                arr = _np.asarray(scene, dtype=_np.float32) + band[None, :, None]
                hand = Image.fromarray(_np.clip(arr, 0, 255).astype("uint8"))
        except Exception:
            hand = scene
        # feathered alpha, not a binary cut: the old >96 threshold left a hard digital edge around
        # the wrist and fingers that read as a collage cut-out
        al = occ.point(lambda v: 0 if v <= 20 else (255 if v >= 110 else int(255 * (v - 20) / 90)))
        out.paste(hand, (0, 0), al.filter(ImageFilter.GaussianBlur(max(1.8, sw/900))))
    # deterministic grain: effect_noise() is unreachable from random.seed(), so identical builds
    # produced different pixels. common.noise_l is seeded and gives the same grain every run.
    noise = _C.noise_l(sw, sh, 10).convert("RGB")
    out = Image.blend(out, ImageChops.overlay(out, noise), 0.06)
    composite.ghosts = ghosts
    return out

def frame_check(quads, w, h, box=None):
    """Share of each page's bounding box that falls outside the visible panel (canvas edge or band).
    box = (x0, y0, x1, y1) of the visible area inside the panel (default: the whole panel)."""
    x0b, y0b, x1b, y1b = box or (0, 0, w, h); res = []
    for q in quads:
        xs = [p[0] for p in q]; ys = [p[1] for p in q]
        a = max(1.0, (max(xs)-min(xs))*(max(ys)-min(ys)))
        ix = max(0.0, min(max(xs), x1b) - max(min(xs), x0b)); iy = max(0.0, min(max(ys), y1b) - max(min(ys), y0b))
        res.append(round(1 - ix*iy/a, 4))
    return res

BARE_PACK = "desk-bare-sheets"


def _bare_page_scene(asset: dict) -> bool:
    """Do this asset's pages print on the bare-desk pack?

    Every themed pack frames the shot with supplies - desk-empty keeps purple and green notebooks at
    its edges - so a page laid near an edge lands on a notebook and reads as page-on-page (owner
    rule). Page composites therefore always use the bare desk, whatever pack the spec names.
    """
    return bool(asset.get("pages")) and _SB.get(BARE_PACK, "hero") is not None


def _bare_slot(asset: dict) -> str:
    return (asset.get("scene") or "").rstrip("/").rsplit("/", 1)[-1] or "hero"


def _bank_corners(asset: dict):
    """Corners for this asset: a bank scene's calibrated ones win over a spec's hand-set corners.

    A spec written for an older photo keeps its own corners; if the scene is swapped to a bank slot
    those corners point at the wrong sheets and the second page is silently dropped."""
    if (asset.get("scene") or "").startswith("@bank/") and _bare_page_scene(asset):
        m = _SB.slot_meta(BARE_PACK, _bare_slot(asset)) or {}
        if m.get("corners"):
            return m["corners"]
    return _SB.corners(asset.get("scene"), asset.get("_pack")) or asset.get("corners")


def _scene_file(base, asset):
    """Where this asset's desk photo lives: a local `scenes/x.png` or a bank slot `@bank/<slot>`."""
    sc = asset.get("scene") or ""
    if sc.startswith("@bank/"):
        if _bare_page_scene(asset):
            p = _SB.get(BARE_PACK, _bare_slot(asset))
            if p:
                return p
        return _SB.resolve(sc, asset.get("_pack"))
    return Path(base) / sc

def scene_hand(base, asset):
    """What the desk photo really contains: True/False from <scene>.meta.json (written by
    oakwonder.art or the scene bank), None when the scene predates metadata (unknown)."""
    sc = asset.get("scene") or ""
    if not sc: return None
    mp = _scene_file(base, asset).with_suffix(".meta.json")
    try: return bool(json.loads(mp.read_text(encoding="utf-8")).get("hand"))
    except Exception: return None

def hand_status(base, asset, want, mask_found):
    """Honest hand status: on | expected-missing | expected-unverified | fallback | off."""
    if not want: return "off"
    sh = scene_hand(base, asset)
    if sh is False: return "expected-missing"
    if not mask_found: return "fallback"
    return "on" if sh else "expected-unverified"

def photo_area(scene, sheets_quads, out_h, pad=0.06, page_aspect=None):
    """Rectified desk photo that keeps EVERY sheet fully in frame (Nov 2026 crop fix):
    the first sheet is squared to the frame; if the other sheets would then run off the
    canvas the whole layout is scaled down (never up) and centred on the union of sheets.

    page_aspect: the REAL page's width/height. Without it the destination rectangle takes
    its aspect from the detected sheet quad, and on a 1K scene with perspective the quad's
    bounding box is close to square (measured 0.97 for a 0.7723 US-Letter page), so the
    printed interior renders squashed/square instead of portrait.
    """
    im, qs = _photo_area1(scene, sheets_quads, out_h, pad, page_aspect=page_aspect)
    if len(sheets_quads) < 2:
        return im, qs
    xs = [p[0] for q in qs for p in q]; ys = [p[1] for q in qs for p in q]
    ux0, ux1, uy0, uy1 = min(xs), max(xs), min(ys), max(ys)
    m = 0.035
    s = min(1.0, W*(1-2*m)/max(1.0, ux1-ux0), out_h*(1-2*m)/max(1.0, uy1-uy0))
    if s >= 0.999 and ux0 >= W*m*0.5 and ux1 <= W*(1-m*0.5) and uy0 >= out_h*m*0.5 and uy1 <= out_h*(1-m*0.5):
        return im, qs
    cx, cy = (ux0+ux1)/2.0, (uy0+uy1)/2.0
    tx = lambda p: ((p[0]-cx)*s + W/2.0, (p[1]-cy)*s + out_h/2.0)
    return _photo_area1(scene, sheets_quads, out_h, pad, dst0=[tx(p) for p in qs[0]],
                        page_aspect=page_aspect)

def _needs_pad(size, cf, out_h):
    """True when the panel's corners map outside the photo, i.e. the warp needs invented pixels."""
    a, b, c, d, e, f, g, h = cf
    pts = []
    for u, v in ((0, 0), (W, 0), (0, out_h), (W, out_h)):
        z = g*u + h*v + 1
        pts.append(((a*u+b*v+c)/z, (d*u+e*v+f)/z))
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    m = 2.0
    return not (min(xs) >= -m and min(ys) >= -m and max(xs) <= size[0] + m and max(ys) <= size[1] + m)


def _fit_dst(size, dst, q, out_h):
    """Return (dst, cf) that samples only real photo pixels, growing the page a little if needed.

    The panel is 1600 x out_h while a 1K photo is only 1152/1280 wide, so squaring a sheet that
    fills most of the frame into the panel can require pixels outside the photo. Growing the
    destination rectangle slightly reduces how much source it needs (shrinking makes it worse --
    measured). Growing is capped by the panel itself: a page taller than out_h would be cropped
    by the header and footer.

    If even a page that fills the panel needs out-of-frame pixels, the photo does not contain
    enough table around the sheet. That is a scene problem and it raises: shipping a flat-colour
    or mirrored patch is exactly what produced "blank space" and duplicated hands.
    """
    cf = coeffs(dst, q)
    if not _needs_pad(size, cf, out_h):
        return dst, cf
    cx = sum(p[0] for p in dst) / 4.0
    cy = sum(p[1] for p in dst) / 4.0
    base_h = max(p[1] for p in dst) - min(p[1] for p in dst)
    hi = max(1.0, out_h / max(1.0, base_h))          # page may not exceed the panel height
    lo, best = 1.0, None
    for _ in range(16):
        f = (lo + hi) / 2.0
        cand = [(cx + (x - cx) * f, cy + (y - cy) * f) for x, y in dst]
        ccf = coeffs(cand, q)
        if _needs_pad(size, ccf, out_h):
            lo = f
        else:
            lo, best = f, (cand, ccf)
    if best:
        return best
    return dst, cf          # caller falls back to edge replication


def _overshoot(size, cf, out_h):
    """How far outside the photo the panel maps, as (left, right, top, bottom) in pixels."""
    a, b, c, d, e, f, g, h = cf
    pts = []
    for u, v in ((0, 0), (W, 0), (0, out_h), (W, out_h)):
        z = g*u + h*v + 1
        pts.append(((a*u+b*v+c)/z, (d*u+e*v+f)/z))
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    m = 3
    return (int(max(0, -min(xs))) + m, int(max(0, max(xs) - size[0])) + m,
            int(max(0, -min(ys))) + m, int(max(0, max(ys) - size[1])) + m)


def _replicate_pad(scene, l, r, t, b):
    """Extend a photo by repeating its edge rows/columns, returning (image, shift_x, shift_y).

    Last resort only, for scenes that cannot cover the panel (a tight fixture, an old photo).
    A 1-px edge stretched outward reads as a smooth colour streak, which is far less wrong than
    the two things this replaced: flat average colour (pale blank wedges) and mirrored edges
    (a duplicated hand and duplicated leaves).
    """
    w, h = scene.size
    out = Image.new(scene.mode, (w + l + r, h + t + b))
    out.paste(scene, (l, t))
    if l:
        out.paste(scene.crop((0, 0, 1, h)).resize((l, h), Image.BICUBIC), (0, t))
    if r:
        out.paste(scene.crop((w - 1, 0, w, h)).resize((r, h), Image.BICUBIC), (l + w, t))
    full_w = out.width
    if t:
        out.paste(out.crop((0, t, full_w, t + 1)).resize((full_w, t), Image.BICUBIC), (0, 0))
    if b:
        out.paste(out.crop((0, out.height - b - 1, full_w, out.height - b)).resize((full_w, b), Image.BICUBIC),
                  (0, out.height - b))
    return out, l, t


def _photo_area1(scene, sheets_quads, out_h, pad=0.06, dst0=None, page_aspect=None, probe=False):
    """Rectify the desk photo so the first sheet becomes an exact axis-aligned rectangle at the
    centre of the W x out_h frame. Rotating the photo leaves the printed rows sloping whenever the
    phone shot has any perspective; a homography makes the paper square to the frame instead.

    probe=True skips the edge-replication fallback and returns (None, quads, overshoot) so callers
    can measure how much of the panel the photo cannot cover without actually building it.
    """
    q = sheets_quads[0]
    xs = [p[0] for p in q]; ys = [p[1] for p in q]
    asp = float(page_aspect) if page_aspect else (max(xs)-min(xs))/max(1.0, (max(ys)-min(ys)))
    h = out_h*(1-2*pad); w = h*asp
    if w > W*(1-2*pad): w = W*(1-2*pad); h = w/asp
    x0, y0 = (W-w)/2.0, (out_h-h)/2.0
    dst = dst0 or [(x0, y0), (x0+w, y0), (x0+w, y0+h), (x0, y0+h)]
    dst, cf = _fit_dst(scene.size, dst, q, out_h)
    if _needs_pad(scene.size, cf, out_h):
        _ov = _overshoot(scene.size, cf, out_h)
        if probe:
            return None, sheets_quads, _ov
        _l, _r, _t, _b = _ov
        scene, _px, _py = _replicate_pad(scene, _l, _r, _t, _b)
        sheets_quads = [[(p[0] + _px, p[1] + _py) for p in qq] for qq in sheets_quads]
        q = sheets_quads[0]
        cf = coeffs(dst, q)
    fill = scene.resize((1, 1)).getpixel((0, 0))
    im = scene.transform((W, out_h), Image.PERSPECTIVE, cf, Image.BICUBIC, fillcolor=fill)
    a_, b_, c_, d_, e_, f_, g_, h_ = cf                   # output -> scene homography
    det = a_*(e_-f_*h_) - b_*(d_-f_*g_) + c_*(d_*h_-e_*g_)
    Mi = [[(e_-f_*h_)/det, (c_*h_-b_)/det, (b_*f_-c_*e_)/det],
          [(f_*g_-d_)/det, (a_-c_*g_)/det, (c_*d_-a_*f_)/det],
          [(d_*h_-e_*g_)/det, (b_*g_-a_*h_)/det, (a_*e_-b_*d_)/det]]
    def fwd(p):                                           # scene -> output, for the other sheets
        x = Mi[0][0]*p[0]+Mi[0][1]*p[1]+Mi[0][2]
        y = Mi[1][0]*p[0]+Mi[1][1]*p[1]+Mi[1][2]
        z = Mi[2][0]*p[0]+Mi[2][1]*p[1]+Mi[2][2]
        return (x/z, y/z)
    out_qs = [[fwd(p) for p in qq] for qq in sheets_quads]
    if page_aspect:
        # Extra sheets are mapped by the first sheet's homography, so their quads keep the
        # scene's own perspective error. Square each one to the real page aspect, centred on
        # where the photo put it, so no printed page renders squashed.
        for i in range(1, len(out_qs)):
            qq = out_qs[i]
            xs2 = [p[0] for p in qq]; ys2 = [p[1] for p in qq]
            cx = (min(xs2) + max(xs2)) / 2.0; cy = (min(ys2) + max(ys2)) / 2.0
            hh = max(ys2) - min(ys2); ww = hh * float(page_aspect)
            out_qs[i] = [(cx - ww/2, cy - hh/2), (cx + ww/2, cy - hh/2),
                         (cx + ww/2, cy + hh/2), (cx - ww/2, cy + hh/2)]
    if probe:
        return None, out_qs, (0, 0, 0, 0)
    return im, out_qs

# ---------------------------------------------------------------- type
def tw(t, f): return sum(f.getlength(ch) for ch in t) + TRACK*f.size*(len(t)-1)
def fit_title(lines, maxw, maxh):
    s = 330
    while s > 40:
        f = FF(s, 700, WIDTH); cap = f.getbbox("H")[3]-f.getbbox("H")[1]
        if max(tw(l, f) for l in lines) <= maxw and cap+(len(lines)-1)*s*LH <= maxh: return f
        s -= 2
    return FF(40, 700, WIDTH)
def fitw(t, maxw, s, w=700):
    while s > 12:
        f = FF(s, w)
        if f.getlength(t) <= maxw: return f
        s -= 1
    return FF(12, w)
def spaced(d, xy, t, f, fill, sp, anchor):
    width = sum(f.getlength(c) for c in t)+sp*(len(t)-1); x, y = xy
    x = x if anchor == "l" else x-width
    for c in t: d.text((x, y), c, font=f, fill=fill, anchor="lm"); x += f.getlength(c)+sp

def centred_page(scene, quad, page, out_w, out_h, fill=0.86):
    """The niche scene stays (wood, pumpkins, crayons), but the sheet is ours: zoom the photo around
    the sheet, then drop one page dead centre with equal margins. The page keeps its own aspect."""
    asp = page.width/page.height
    h = out_h*fill; w = h*asp
    if w > out_w*fill: w = out_w*fill; h = w/asp
    px0, py0 = (out_w-w)/2.0, (out_h-h)/2.0
    xs = [p[0] for p in quad]; ys = [p[1] for p in quad]
    bw, bh = max(xs)-min(xs), max(ys)-min(ys)
    cx_, cy_ = (min(xs)+max(xs))/2.0, (min(ys)+max(ys))/2.0
    # one scale for both axes: the photo's sheet must end just inside the printed page, or a white
    # sliver of the blank sheet shows beside it and reads as a second edge
    sc = min(0.97*w/bw, 0.97*h/bh)
    cw, ch = out_w/sc, out_h/sc
    b = int(max(cw, ch)*0.5)+2
    fillc = scene.resize((1, 1)).getpixel((0, 0))
    big = Image.new("RGB", (scene.width+2*b, scene.height+2*b), fillc); big.paste(scene, (b, b))
    x0, y0 = cx_+b-cw/2, cy_+b-ch/2
    crop = big.crop((int(round(x0)), int(round(y0)), int(round(x0+cw)), int(round(y0+ch)))).resize((out_w, out_h), Image.LANCZOS)
    iw, ih = int(round(w)), int(round(h))
    pg = page.convert("RGB").resize((iw, ih), Image.LANCZOS)
    L = crop.convert("L").filter(ImageFilter.GaussianBlur(max(2, out_w/300)))
    vals = sorted(np_flat(L.crop((int(px0), int(py0), int(px0)+iw, int(py0)+ih)).resize((60, 60))))
    ref = vals[int(len(vals)*0.9)] if vals else 240
    # The page is a PRINTED SHEET, not a photo of one: open paper must read white. Scaling by the
    # scene's own light made 53 % of the page sit below 200 (median 198) and the interior looked
    # shadowed/dirty. Keep a whisper of the desk's shading (~7 %) and nothing more.
    rel = L.point(lambda v: min(255, int(v * 255 / max(1, ref))))
    light = rel.point(lambda v: int(236 + 19 * v / 255))
    pg = ImageChops.multiply(pg, Image.merge("RGB", (light, light, light)))
    crop.paste(pg, (int(px0), int(py0)))
    return crop

def np_flat(im):
    return im.get_flattened_data() if hasattr(im, "get_flattened_data") else list(im.getdata())

def plain_page(page, out_w, out_h, side=0.09, top=0.06):
    """One white page, dead centre, on a plain table. No photo, no props, no hand: the only way
    to guarantee the printed content is symmetric with the frame."""
    bg = Image.new("RGB", (out_w, out_h), (247, 243, 236))
    h = out_h*(1-2*top); w = h*page.width/page.height
    if w > out_w*(1-2*side): w = out_w*(1-2*side); h = w*page.height/page.width
    x0, y0 = int(round((out_w-w)/2)), int(round((out_h-h)/2))
    sh = Image.new("L", (out_w, out_h), 0)
    ImageDraw.Draw(sh).rectangle([x0+5, y0+9, x0+int(w)+5, y0+int(h)+9], fill=95)
    sh = sh.filter(ImageFilter.GaussianBlur(16))
    bg = Image.composite(Image.new("RGB", bg.size, (146, 136, 116)), bg, sh)
    bg.paste(page.convert("RGB").resize((int(w), int(h)), Image.LANCZOS), (x0, y0))
    return bg

def build(asset, base: Path, grade_label, pages, out: Path, H=W, fname=None, final=None):
    lines = asset["title"].split("|"); HB = 470 if len(lines) > 1 else 410
    c = Image.new("RGBA", (W, H), CORAL); d = ImageDraw.Draw(c)
    ft = fit_title(lines, W-2*MX, HB-212)
    fs = fitw(asset["sub"], W-2*MX-220, 74); bs = d.textbbox((0, 0), asset["sub"], font=fs)
    ph = 40; gap = 34+ph//2
    T = Image.new("RGBA", (W, int(HB*1.6)), (0, 0, 0, 0)); dt = ImageDraw.Draw(T)
    for i, l in enumerate(lines):
        x = W/2-tw(l, ft)/2; y = 40+i*ft.size*LH
        for ch in l: dt.text((x, y), ch, font=ft, fill=TITLE_FILL); x += ft.getlength(ch)+TRACK*ft.size
    bb = T.getbbox(); T = T.crop((0, bb[1], W, bb[3]))
    th = T.height+gap+(bs[3]-bs[1])+ph; y = (HB-th)/2
    c.alpha_composite(T, (0, int(y))); d = ImageDraw.Draw(c)
    sy = y+T.height+gap; pw = (bs[2]-bs[0])+2*56; pt = sy-ph/2; hh = (bs[3]-bs[1])+ph
    d.rounded_rectangle([W/2-pw/2, pt, W/2+pw/2, pt+hh], hh//2, fill=BRICK)
    d.text((W/2-(bs[0]+bs[2])/2, sy-bs[1]), asset["sub"], font=fs, fill=CREAM)
    # photo
    pgs = [Image.open(base/p) for p in asset["pages"]]
    asset["_hand"] = "off"
    if asset.get("plain"):
        ph_img = plain_page(pgs[0], W, H-FH-HB)
        composite.ghosts = [0.0]
    elif asset.get("centred"):
        scene = Image.open(_scene_file(base, asset)).convert("RGB")
        _bank = _SB.pose(asset.get("scene"), asset.get("_pack"))           # a bank scene knows its hand
        for _k in ("hand_side", "hand_box"):
            if _bank.get(_k): asset[_k] = _bank[_k]      # the photo owns its pose, not the spec
        given = _bank_corners(asset)
        quads = [list(map(tuple, q)) for q in given] if given else find_sheets(scene, len(pgs))
        ph_img = centred_page(scene, quads[0], pgs[0], W, H-FH-HB)
        composite.ghosts = [0.0]
    else:
        scene = Image.open(_scene_file(base, asset)).convert("RGB")
        _bank = _SB.pose(asset.get("scene"), asset.get("_pack"))           # a bank scene knows its hand
        for _k in ("hand_side", "hand_box"):
            if _bank.get(_k): asset[_k] = _bank[_k]      # the photo owns its pose, not the spec
        given = _bank_corners(asset)
        quads = [list(map(tuple, q)) for q in given] if given else find_sheets(scene, len(pgs))
        if len(pgs) > len(quads):
            raise SystemExit(f"{asset.get('name')}: the scene shows {len(quads)} sheet(s) but the asset lists "
                             f"{len(pgs)} pages - the extra page would be dropped silently. Use a scene with one "
                             f"sheet per page (bank slots two-a..two-d have two), or remove the page.")
        # equal_sheets normalises the pair to its mean size, which SHRINKS the larger sheet's
        # coverage and puts a blank-paper sliver back outside the page (neutral two-b/two-d
        # measured 2.6% ghost vs the 2.5% cap on winter-k). Grow again after equalising so the
        # pages cover their sheets; fit_sheets scales all quads by the same factor, so the
        # equalised sizes survive.
        quads = fit_sheets(scene, equal_sheets(fit_sheets(scene, quads)))
        _pa = pgs[0].width / pgs[0].height      # the real page's aspect, never the quad's
        crop, q2 = photo_area(scene, quads, H-FH-HB, pad=0.05, page_aspect=_pa)
        occ = None; asset["_frame"] = frame_check(q2, W, H-FH-HB)
        want = _BRAND.get("hand", True) is not False and asset.get("hand", True) is not False and asset.get("hand_side") != "none"
        asset["_hand_expected"] = want
        if want and scene_hand(base, asset) is not False:
            mpath = asset.get("hand_mask")
            if mpath:
                # a pre-segmented hand mask (e.g. rembg on a sheetless desk photo where the
                # paper-vs-skin HSV trick has nothing to contrast against)
                hm = Image.open(Path(base) / mpath).convert("L")
            else:
                hm = hand_mask(scene, given and [list(map(tuple, q)) for q in given] or quads, asset)
            if hm is not None:
                # the mask MUST be rectified with the exact same parameters as the pages pass
                # above (pad, page_aspect): a different homography here shifts the hand against
                # the painted pages and reads as a jagged white halo / hard seam at the hand
                occ, _ = photo_area(hm, quads, H-FH-HB, pad=0.05, page_aspect=_pa); occ = occ.point(lambda v: 255 if v > 128 else 0)
            asset["_hand"] = hand_status(base, asset, want, hm is not None)
        else: asset["_hand"] = hand_status(base, asset, want, False)
        ph_img = composite(crop, list(zip(pgs, q2)), occ)
    c.paste(ph_img, (0, HB)); d = ImageDraw.Draw(c)
    d.rectangle([0, HB-3, W, HB+3], fill=BRICK)
    bot = H-FH; d.rectangle([0, bot, W/2, H], fill=WHITE); d.rectangle([W/2, bot, W, H], fill=CHAR); d.rectangle([0, bot-3, W/2, bot+2], fill=CHAR)
    right = f"{grade_label} • {pages} PAGES"; f = fitw(right, W/2-2*MX, 50); fy = bot+FH/2
    spaced(d, (MX, fy), STUDIO_LABEL, f, CHAR, 2, "l"); spaced(d, (W-MX, fy), right, f, WHITE, 2, "r")
    d.rectangle([0, 0, W-1, H-1], outline=CHAR, width=FRAMEW)
    out.mkdir(parents=True, exist_ok=True); c = c.convert("RGB")
    if final: c.resize(final, Image.LANCZOS).save(out/fname, optimize=True); return None
    c.save(out/f"{asset['name']}.png", optimize=True); c.resize((820, 820), Image.LANCZOS).save(out/f"{asset['name']}-820.png")
    return {"asset": asset["name"], "title": asset["title"].replace("|", " "), "sub": asset["sub"], "pages": asset["pages"], "scene": asset.get("scene", ""), "ghost": composite.ghosts, "header_h": HB, "footer_h": FH, "style": "coral", "hand": asset.get("_hand", "off"), "hand_expected": asset.get("_hand_expected", False), "frame": asset.get("_frame", [])}

def cover_page_asset(spec: dict, cov: dict, base=None) -> dict:
    """The portrait PDF page 1 shows the SAME worksheet as the listing cover.

    A buyer's first PDF page must be the page the thumbnail promised, and it must never be the
    contents page (that repeats packet page 2). `spec["cover_page_pages"]` still overrides this.
    """
    a = dict(cov)
    if spec.get("cover_page_pages"):
        a["pages"] = list(spec["cover_page_pages"])[:len(cov.get("pages") or []) or 1]
    return a

def render(spec_path, out=None):
    """Render the set described by a spec file. The one entry point builds call (thumbs.py)."""
    sp = Path(spec_path).resolve(); S = json.loads(sp.read_text(encoding="utf-8")); base = sp.parent
    for _a in S.get("assets", []):          # a bank slot resolves against the spec's pack
        _a["_pack"] = S.get("pack")
    # sheetless scenes (bare desk photos, no baked blank paper): the light map would sample wood
    # and tint the pasted pages beige — pin the page target to clean white for this render.
    global NEUTRAL_LIGHT
    NEUTRAL_LIGHT = bool(S.get("neutral_light"))
    out = Path(out) if out else base/S.get("out_dir", "marketing/coral")
    # Re-read at render time. The import snapshot is coded coral when this process
    # started without the brand file, and that is how a saved signature was skipped.
    brand = _BP.active()
    sig = brand.get("signature")
    studio = (brand.get("store_name") or "Oak & Wonder Studio").strip() == "Oak & Wonder Studio"
    # A store's signature look is data-driven. The studio used to be excluded here on the
    # assumption that its band-top look was fixed in code; that made the owner's Brand panel inert —
    # it saved a signature and this check threw it away. The exclusion is now narrow: the studio only
    # keeps the studio path while it has no signature, so its defaults stay byte-identical until the
    # owner actually saves a look. A signature with source "studio-admin" is the owner editing from
    # the panel, and must always be honoured.
    if not sig:
        # OWNER RULE: marketing art is print-on-paper only. The studio's legacy coral path pasted
        # pages onto photographed sheets (and a child's hand), so a brand with no saved signature
        # now renders on the built-in print look instead of falling back to it.
        from . import layouts as _L
        sig = dict(_L.DEFAULT_SIG, source="studio-default")
    if sig and (brand.get("signature_owner") is True or not studio or sig.get("source") == "studio-default"):
        # a seller with a signature look: data-driven layout (Oak & Wonder never takes this path)
        import os
        from . import layouts
        bp = _BP.workspace_brand_path() or os.environ.get("OAK_BRAND") or ""
        extra = [Path(bp).parent / "fonts"] if bp else []
        only = [x for x in os.environ.get("OW_ONLY", "").split(",") if x] or None
        for a in S["assets"]:      # the signature path opens scene files: resolve a bank slot first,
            sc = a.get("scene") or ""      # and let the scene's own pose drive the hand mask
            pose = _SB.pose(sc, a.get("_pack"))
            if pose.get("hand_side"): a["hand_side"] = pose["hand_side"]     # the photo owns its pose
            c = _SB.corners(sc, a.get("_pack"))
            if c: a["corners"] = c          # a bank scene owns its sheets, whatever the spec says
            a["scene"] = str(_scene_file(base, a))
            # interior-3up IS a three-page grid. A build spec normally carries one page per
            # asset, so the approved grid silently degraded to a single full-bleed page and the
            # owner saw a look that was not the template they picked. Top up to three DISTINCT
            # real pages from the same build, skipping answer keys, exactly as the panel preview
            # does. Only inside this template: every other layout is happy with one page.
            if (sig.get("template") == "interior-3up" and len(a.get("pages") or []) < 3):
                if a["name"] == "cover":
                    S.setdefault("_cover_orig_pages", list(a["pages"] or []))
                a["pages"] = layouts._topup_pages(base, a.get("pages") or [], 3)
        st = layouts.render_set(S, base, out, sig, brand.get("store_name") or "My Store", only=only, extra_dirs=extra)
        for a in S["assets"]:
            if not only or a["name"] in only: print("ok", out/f"{a['name']}.png", "(%s)" % st.template)
        if (out/"cover-page.png").exists(): print("ok", out/"cover-page.png", "(PDF page 1)")
        return {"spec": S, "out": out, "rec": [], "qa": {}, "style": st.template}
    random.seed(1); rec = [build(a, base, S["grade_label"], S["pages"], out) for a in S["assets"]]
    # The palette the set was rendered with belongs IN the artifact: QA must grade the file it is
    # looking at, not whatever OAK_BRAND happens to be set in the shell that runs the check.
    brand_rec = {"store": STUDIO_LABEL, "copyright": (_BRAND.get("store_name") or STUDIO_LABEL).strip() or STUDIO_LABEL, "style": "studio" if _STUDIO else "seller",
                 "header": "#%02X%02X%02X" % CORAL, "pill": "#%02X%02X%02X" % BRICK,
                 "cream": "#%02X%02X%02X" % CREAM, "ink": "#%02X%02X%02X" % CHAR}
    (out/"_coral.json").write_text(json.dumps({"style": "coral", "brand": brand_rec, "assets": rec}, indent=1), encoding="utf-8")
    # same shape tools/ow mqa reads (marketing/_qa.json)
    qa = {r["asset"]: {"title": r["title"], "strip": r["sub"], "style": "coral", "header_h": r["header_h"], "hand": r.get("hand", "off"), "hand_expected": r.get("hand_expected", False), "frame": r.get("frame", []), "panels": [{"scene": r["scene"], "pages": r["pages"], "ghost": r["ghost"]}]} for r in rec}
    qa["brand"] = brand_rec
    (out/"_qa.json").write_text(json.dumps(qa, indent=1), encoding="utf-8")
    cov = next((a for a in S["assets"] if a["name"] == "cover"), None)
    if cov:   # portrait PDF page 1 (letter, 1632x2112) in the same style: tools/ow packet --cover <out>/cover-page.png
        cp = cover_page_asset(S, cov, base)
        build(cp, base, S["grade_label"], S["pages"], out, H=2070, fname="cover-page.png", final=(1632, 2112))
        qa["cover-page"] = {"title": cp["title"].replace("|", " "), "strip": cp["sub"], "style": "coral", "pages": cp["pages"],
                            "cover_pages": cov["pages"], "hand": cp.get("_hand", "off"), "hand_expected": cp.get("_hand_expected", False), "frame": cp.get("_frame", [])}
        (out/"_qa.json").write_text(json.dumps(qa, indent=1), encoding="utf-8")
    for r in rec: print("ok", out/f"{r['asset']}.png")
    if cov: print("ok", out/"cover-page.png", "(PDF page 1)")
    return {"spec": S, "out": out, "rec": rec, "qa": qa, "style": "coral"}

def main():
    if len(sys.argv) < 2: raise SystemExit(__doc__)
    render(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)

if __name__ == "__main__": main()
