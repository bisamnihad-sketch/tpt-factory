"""Layout recipes: the DESIGN of a seller's thumbnail, measured — not its artwork.

The deliverable is a reusable template: exact colours by role, band geometry, tile
arrangement, component treatment and a font match drawn from our own OFL library.

The one boundary held: no reference pixel is ever embedded in a rendered cover, and no
commercial font file is shipped. A template is a set of numbers and role assignments
that our renderer re-draws with the tenant's own page content. That is what makes this
a template rather than a copy — and it is also why it generalises across products.

Measurement is deliberately row-based: a TpT thumbnail is built in horizontal zones,
and a zone keeps its dominant colour even when the text inside it is white.
Segmenting on "is this row flat" instead would split a red header into four pieces
at every line of type (that is exactly the failure the old `look._bands` had — it
reported band_ratio 0.0 on every real thumbnail, because a real band always has
text in it).

Everything here is pure Pillow and deterministic. No network, no model calls.
"""
from __future__ import annotations

from PIL import Image
from .common import img_pixels

# 20-step quantisation: coarse enough to merge JPEG noise, fine enough to keep a
# red band and a yellow strip apart (they differ by ~200 in summed channel distance).
STEP = 20
ROWS = 120                 # every measurement is taken at this height
MARGIN = 0.12              # band colour is sampled from the outer 12% of each row
ZONE_SPLIT = 48            # summed RGB distance that starts a new horizontal zone
MIN_ZONE = 0.03            # thinner than this is a border sliver, merged into a neighbour
HEADER_MIN = 0.06          # a header band must be at least 6% of the height
MAX_HEADER = 0.60          # ...and leave real room for content below it
FOOTER_MAX = 0.20          # a footer strip can be at most 20%
STRIP_MIN, STRIP_MAX = 0.02, 0.14

DEFAULT_LAYOUT = {"header": 0.30, "strip": 0.0, "footer": 0.07, "content": 0.63,
                  "pages": 1, "style": "band"}


def _q(c):
    return tuple(min(255, (int(v) // STEP) * STEP + STEP // 2) for v in c[:3])


def _dist(a, b):
    return sum(abs(int(a[i]) - int(b[i])) for i in range(3))


def _sat(c):
    hi, lo = max(c), min(c)
    return 0 if hi == 0 else (hi - lo) / float(hi)


def _full_bands(im, min_h=0.010, min_share=0.86):
    """Genuine FULL-WIDTH bands, as (y0, y1, colour) fractions.

    Margin sampling answers "what colour frames this row", which is right for banded
    covers but reads collage artwork on full-bleed designs. This store's covers put the
    title straight on the page and carry their brand colour in a THIN band that spans the
    entire width — invisible to a margin reader (it saw the artwork beside it) and thinner
    than MIN_ZONE (so _zones merged it away and the cover measured as colourless cream).

    A real design band spans the full width and reaches both edges, so test exactly that.
    The outer INSET is skipped because thumbnails carry a border and photos bleed to it.
    """
    import numpy as _np
    W, H = im.size
    small = im.resize((160, 160), Image.BILINEAR)
    a = _np.asarray(small).astype(_np.int16)
    inset = int(160 * 0.06)
    core = a[:, inset:160 - inset, :]
    n = core.shape[1]
    out, run = [], []
    for y in range(core.shape[0]):
        row = core[y]
        # modal colour of the row, quantised coarse enough to ignore dithering
        q = (row // 20)
        keys, counts = _np.unique(q.reshape(-1, 3), axis=0, return_counts=True)
        k = keys[int(counts.argmax())]
        mask = _np.all(q == k, axis=1)
        if mask.mean() < min_share:
            if len(run) >= 2:
                out.append(run)
            run = []
            continue
        # both edges must carry the band colour, or it is artwork touching one side
        if not (mask[0] and mask[-1]):
            if len(run) >= 2:
                out.append(run)
            run = []
            continue
        px = row[mask]
        run.append((y, tuple(int(v) for v in px.mean(axis=0))))
    if len(run) >= 2:
        out.append(run)

    bands = []
    for r in out:
        y0, y1 = r[0][0] / 160.0, (r[-1][0] + 1) / 160.0
        if (y1 - y0) < min_h:
            continue
        band = core[r[0][0]:r[-1][0] + 1]
        # The band's FILL, taken from the pixels that dominate its EDGES. Taking the modal
        # bucket across the whole band let the white page inside a thin strip win, so a
        # black subtitle bar reported #FDFDFD (near-white) and the clone lost its brand
        # colour entirely. A band's fill always reaches its left and right edges; its text
        # does not.
        edges = _np.concatenate([band[:, :max(2, band.shape[1] // 12)],
                                 band[:, -max(2, band.shape[1] // 12):]], axis=1)
        eq = (edges.reshape(-1, 3) // 16)
        ekeys, ecounts = _np.unique(eq, axis=0, return_counts=True)
        ek = ekeys[int(ecounts.argmax())]
        esel = edges.reshape(-1, 3)[_np.all(eq == ek, axis=1)]
        col = tuple(int(v) for v in esel.mean(axis=0))
        bands.append((round(y0, 3), round(y1, 3), _hex(col)))
    return bands


def _region_fill(im, y0, y1, prefer_dark=False):
    """Dominant NON-PAGE fill colour inside a region, ignoring white paper.

    These covers put their title on a coloured PANEL that does not span the full width
    (a peach block, a black bar behind part of the title), so band detection snaps to the
    white gaps between photo rows instead. Sampling INSIDE the region vision located, and
    ignoring near-white pixels, finds the panel's actual fill.
    """
    W, H = im.size
    a, b = max(0, int(y0 * H)), min(H, max(1, int(y1 * H)))
    if b - a < 2:
        return None
    crop = im.crop((int(W * 0.03), a, int(W * 0.97), b)).convert("RGB")
    crop.thumbnail((140, 60), Image.BILINEAR)
    px = list(img_pixels(crop))
    if not px:
        return None
    # bucket, then weight each bucket by area and saturation/darkness
    buckets = {}
    for r, g, b2 in px:
        lum = (r + g + b2) / 3.0
        if lum > 238:            # page paper
            continue
        if lum > 225 and max(r, g, b2) - min(r, g, b2) < 12:
            continue
        k = (r // 24, g // 24, b2 // 24)
        acc = buckets.setdefault(k, [0, 0, 0, 0])
        acc[0] += r; acc[1] += g; acc[2] += b2; acc[3] += 1
    if not buckets:
        return None
    best = max(buckets.values(), key=lambda v: v[3])
    n = best[3]
    col = tuple(v // n for v in best[:3])
    return _hex(col)


def _snap_band(im, y0, y1, tol=0.05):
    """Snap an approximate extent onto the nearest real full-width band.

    Vision reads a cover's STRUCTURE reliably but cannot give exact geometry — it put a
    strip at 0.175-0.205 where the actual band runs 0.143-0.150. Validating its numbers
    strictly rejected every region; snapping them onto a band the pixels actually contain
    keeps vision's judgement ("there IS a strip here") while taking the geometry from
    measurement. Returns (y0, y1, colour) or None.
    """
    best, best_d = None, 1e9
    for b0, b1, col in _full_bands(im, min_h=0.006):
        mid = (b0 + b1) / 2.0
        if y0 - tol <= mid <= y1 + tol:
            d = abs(mid - (y0 + y1) / 2.0)
            if d < best_d:
                best, best_d = (b0, b1, col), d
    return best


def _corner_tag(im):
    """Detect a footer credit TAG in a bottom corner (not a full-width band).

    A corner tag is how this class of store signs its work. It is usually a small light
    box with dark text on an equally light page, so a colour-contrast test finds nothing
    (the fill matches the page). The reliable signal is the SPAN of the ink: a tab's type
    huddles in one corner, while a full-width band's type is spread across the canvas.
    """
    W, H = im.size
    # The tag often OVERLAPS the collage photo, so "does it differ from the page" is the
    # wrong question — it differs hugely. What identifies it is a light, bordered box: the
    # paper fill surrounded by a distinct outline, with the credit text inside.
    band_top = int(H * 0.90)
    crop = im.crop((0, band_top, W, H)).convert("RGB")
    cw, chh = crop.size
    if cw < 20 or chh < 10:
        return None
    small = crop.resize((200, max(2, chh * 200 // cw)), Image.BILINEAR)
    px = small.load()
    sw, sh = small.size

    def light(x, y):
        r, g, b = px[x, y]
        return r > 200 and g > 200 and b > 200

    # find the largest light run per row, then look for a light BLOCK (many such rows)
    best = None
    for y in range(sh):
        run_start = None
        for x in range(sw + 1):
            is_lt = x < sw and light(x, y)
            if is_lt and run_start is None:
                run_start = x
            elif not is_lt and run_start is not None:
                if best is None or (x - run_start) > (best[1] - best[0]):
                    best = (run_start, x, y)
                run_start = None
    if not best:
        return None
    x0, x1, _ = best
    span = (x1 - x0) / float(sw)
    if not (0.06 <= span <= 0.62):
        return None                      # too wide to be a tab, too small to be text
    # the tab must contain dark ink (the credit text)
    ink = 0
    for y in range(sh):
        for x in range(x0, x1):
            r, g, b = px[x, y]
            if r < 110 and g < 110 and b < 110:
                ink += 1
    if ink < 3:
        return None
    side = "right" if (x0 + x1) / 2.0 > sw / 2 else "left"
    return {"side": side, "color": "#FFFFFF", "span": round(span, 3)}


def _rows(im):
    """(dominant colour, its coverage) per row, at ROWS resolution.

    The colour is read from the row's LEFT AND RIGHT MARGINS, not the whole row.
    A band spans the full width while its text is inset, so the margins carry the
    band's true fill. Taking the whole row instead lets a large bold title own the
    dominant colour, which flips the row to ink and chops the band into fragments —
    that is what made a rendered 25% header measure back as 6%.
    """
    sm = im.resize((ROWS, ROWS), Image.BILINEAR)
    px = sm.load()
    m = max(2, int(round(ROWS * MARGIN)))
    out = []
    for y in range(ROWS):
        cols = [px[x, y] for x in list(range(0, m)) + list(range(ROWS - m, ROWS))]
        counts = {}
        for c in cols:
            q = _q(c)
            counts[q] = counts.get(q, 0) + 1
        col = max(counts.items(), key=lambda kv: kv[1])[0]
        # how much of the whole row matches that margin colour (0..1)
        cover = sum(1 for x in range(ROWS) if _dist(_q(px[x, y]), col) <= STEP) / float(ROWS)
        out.append((col, cover))
    return out


def _zones(rows):
    """Horizontal zones: runs of rows sharing a dominant colour."""
    H = len(rows)
    segs, start = [], 0
    for y in range(1, H):
        if _dist(rows[y][0], rows[start][0]) > ZONE_SPLIT:
            segs.append((start, y))
            start = y
    segs.append((start, H))

    # merge slivers into the neighbour whose colour is closest, not just the previous
    # one: a 2% border sliver beside a band belongs to the band, not to nothing
    changed = True
    while changed and len(segs) > 1:
        changed = False
        for i, (a, b) in enumerate(segs):
            if (b - a) / float(H) >= MIN_ZONE:
                continue
            cands = [j for j in (i - 1, i + 1) if 0 <= j < len(segs)]
            j = min(cands, key=lambda j: _dist(rows[a][0], rows[segs[j][0]][0]))
            lo, hi = min(i, j), max(i, j)
            segs[lo:hi + 1] = [(segs[lo][0], segs[hi][1])]
            changed = True
            break

    out = []
    for a, b in segs:
        col = rows[a][0]
        cov = sum(rows[y][1] for y in range(a, b)) / float(b - a)
        out.append({"y0": a / float(H), "y1": b / float(H), "h": (b - a) / float(H),
                    "color": "#%02X%02X%02X" % col, "coverage": cov,
                    "saturation": _sat(col), "lum": sum(col) / 3.0})
    return out


def _pick(zones):
    """Assign roles: header (top), footer (bottom), optional accent strip.

    The page colour is whichever colour covers the most rows IN TOTAL (not the tallest
    single zone): a cover's body is the page colour showing between the artwork, and it
    appears as several separated white runs. The content block is then the contiguous
    span of that colour, the header is the first non-page run above it, and the footer is
    the last non-page run below it.

    Two earlier models were wrong on real thumbnails: edge heuristics split a band that
    contained an interior line of reversed text (a black header measured 10.8% instead of
    17.5%), and "tallest zone is the content" picked a coloured header as the content on
    covers whose page was broken into small white bands, reporting header 0 and footer 0.
    """
    zs = [dict(z) for z in zones]
    if not zs:
        return dict(DEFAULT_LAYOUT), []

    # page colour = most total rows, ties broken by the tallest single run
    totals = {}
    for z in zs:
        if z["h"] < MIN_ZONE:
            continue
        k = z["color"]
        totals[k] = totals.get(k, 0.0) + z["h"]
    if not totals:
        return dict(DEFAULT_LAYOUT), []
    page = max(totals, key=lambda k: (totals[k], max(z["h"] for z in zs if z["color"] == k)))

    same = [z for z in zs if z["color"] == page and z["h"] >= MIN_ZONE]
    body = max(same, key=lambda z: z["h"])
    lo, hi = body["y0"], body["y1"]
    changed = True
    while changed:
        changed = False
        for z in same:
            if z is body:
                continue
            if abs(z["y1"] - lo) <= 1e-6 or abs(z["y0"] - hi) <= 1e-6:
                lo, hi = min(lo, z["y0"]), max(hi, z["y1"])
                changed = True

    above = [z for z in zs if z["y1"] <= lo + 1e-6 and z["h"] >= MIN_ZONE]
    below = [z for z in zs if z["y0"] >= hi - 1e-6 and z["h"] >= MIN_ZONE]

    # the header is the stack above the content, minus a thin accent strip sitting
    # immediately on top of the content that differs from the band's own colour
    header_h = sum(z["h"] for z in above)
    strip = None
    if above and len(above) > 1:
        last = above[-1]
        rest = above[:-1]
        dom = max(rest, key=lambda z: z["h"])
        if (STRIP_MIN <= last["h"] <= STRIP_MAX
                and _dist(_hex2rgb(last["color"]), _hex2rgb(dom["color"])) > 90):
            strip = last
            header_h -= last["h"]

    # a band covering most of the canvas is not a header — it is a solid image or a
    # thumbnail that failed to load
    if header_h > MAX_HEADER or header_h < HEADER_MIN:
        header_h, strip = 0.0, None

    footer_h = sum(z["h"] for z in below)
    if footer_h > FOOTER_MAX:
        footer_h = 0.0

    h, s = header_h, (strip["h"] if strip else 0.0)
    f = footer_h
    # content is always the RESIDUAL of the canvas, never an independent measurement
    c = max(0.05, 1.0 - h - s - f)

    style = "collage" if len([z for z in zs if z["h"] >= MIN_ZONE]) >= 5 else ("strip" if s else "band")
    pages = 2 if style == "collage" else 1

    layout = {"header": round(h, 3), "strip": round(s, 3), "footer": round(f, 3),
              "content": round(c, 3), "pages": pages, "style": style}
    return layout, zs


def _hex2rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _hex(rgb):
    return "#%02X%02X%02X" % tuple(max(0, min(255, int(round(v)))) for v in rgb[:3])


def _real_colour(im, y0, y1, fallback):
    """The true fill colour of a band: the most common pixel across a horizontal slice.

    The zone colour is a 20-step quantisation used for grouping; using it as a palette
    value would bake in up to 20 levels of error per channel, which is visible as a
    "nearly but not quite their red" band. This reads the real pixel values instead.
    """
    W, H = im.size
    y0, y1 = max(0, int(y0 * H)), min(H, max(1, int(y1 * H)))
    if y1 <= y0:
        return fallback
    strip = im.crop((int(W * 0.06), y0, int(W * 0.94), y1))
    strip.thumbnail((160, 40), Image.BILINEAR)
    q = strip.quantize(colors=8, method=Image.MEDIANCUT)
    pal = q.getpalette() or []
    counts = q.getcolors() or []
    if not counts or len(pal) < 3:
        return fallback
    n, idx = max(counts, key=lambda c: c[0])
    return _hex(pal[idx * 3:idx * 3 + 3])


def _text_colour(im, y0, y1, fill):
    """Colour of the text inside a band: the pixel furthest from the band's fill.

    Measured, not guessed: a band's type may be white, black or an accent, and getting
    this wrong is immediately visible. Runs of the extreme 2% are taken so antialiasing
    does not skew the result toward the fill.
    """
    W, H = im.size
    y0, y1 = max(0, int(y0 * H)), min(H, max(1, int(y1 * H)))
    if y1 <= y0:
        return "#FFFFFF"
    box = im.crop((int(W * 0.04), y0, int(W * 0.96), y1))
    box.thumbnail((200, 60), Image.BILINEAR)
    f = _hex2rgb(fill)
    best, dist = None, -1
    for px in img_pixels(box):
        d = _dist(px, f)
        if d > dist:
            best, dist = px, d
    # a band whose "type" is only 3 levels off its fill has no readable text at all
    if best is None or dist < 60:
        return "#FFFFFF" if sum(f) / 3 < 128 else "#1F1F1F"
    return _hex(best)


def _tiles(im, header_h, strip_h, footer_h):
    """How the content area is divided: (cols, rows) of preview tiles, plus framing.

    Works on the content band only. A column profile with gaps between page previews
    shows up as runs of background separated by non-background; counting those runs
    gives the column count without needing to know what the artwork is.
    """
    W, H = im.size
    y0 = int((header_h + strip_h) * H)
    y1 = int((1.0 - footer_h) * H)
    if y1 - y0 < 40:
        return {"cols": 1, "rows": 1, "shadow": True, "frame": False}
    band = im.crop((0, y0, W, y1)).convert("RGB")
    band.thumbnail((260, 260), Image.BILINEAR)
    w, h = band.size
    px = band.load()
    # background = the most common colour in the content area
    counts = {}
    for y in range(0, h, 3):
        for x in range(0, w, 3):
            c = _q(px[x, y])
            counts[c] = counts.get(c, 0) + 1
    bg = max(counts.items(), key=lambda kv: kv[1])[0]
    busy = [sum(1 for x in range(w) if _dist(_q(px[x, y]), bg) > 60) for y in range(h)]
    cols_px = [sum(1 for y in range(h) if _dist(_q(px[x, y]), bg) > 60) for x in range(w)]
    def runs(profile, thresh):
        out, cur = 0, 0
        for v in profile:
            if v > thresh:
                cur += 1
            elif cur:
                if cur >= 4:
                    out += 1
                cur = 0
        if cur >= 4:
            out += 1
        return out
    cols = max(1, min(4, runs(cols_px, max(2, h * 0.10))))
    rows = max(1, min(4, runs(busy, max(2, w * 0.10))))
    return {"cols": cols, "rows": rows, "shadow": True, "frame": False}


def _bg_colour(im, y0, y1, fallback):
    """The page background: the LIGHTEST frequent colour in the content margins.

    Sampling the middle of the content band returns the preview artwork (a tan mockup,
    a grey photo), which then gets rendered as the page background and the cover goes
    muddy. Even the margins are not safe on a photo-led reference, where the sides can
    be a grey backdrop — so among the frequent margin colours take the lightest, since
    page paper reads light and a backdrop reads mid-grey.
    """
    W, H = im.size
    y0, y1 = max(0, int(y0 * H)), min(H, max(1, int(y1 * H)))
    if y1 <= y0:
        return fallback
    side = max(2, int(W * 0.10))
    sl = im.crop((0, y0, side, y1)); sr = im.crop((W - side, y0, W, y1))
    box = Image.new("RGB", (side * 2, y1 - y0), (255, 255, 255))
    box.paste(sl, (0, 0)); box.paste(sr, (side, 0))
    box.thumbnail((80, 120), Image.BILINEAR)
    q = box.quantize(colors=6, method=Image.MEDIANCUT)
    pal = q.getpalette() or []
    counts = q.getcolors() or []
    if not counts or len(pal) < 3:
        return fallback
    cands = []
    for n, idx in sorted(counts, reverse=True)[:4]:
        c = tuple(pal[idx * 3:idx * 3 + 3])
        cands.append(c)
    if not cands:
        return fallback
    lightest = max(cands, key=lambda c: sum(c))
    if min(lightest) <= 200:
        full = im.crop((0, y0, W, y1))
        full.thumbnail((120, 120), Image.BILINEAR)
        fq = full.quantize(colors=8, method=Image.MEDIANCUT)
        fpal, fcnt = fq.getpalette() or [], fq.getcolors() or []
        fcands = [tuple(fpal[idx * 3:idx * 3 + 3]) for _, idx in sorted(fcnt, reverse=True)[:5] if len(fpal) >= (idx + 1) * 3]
        if fcands:
            lightest = max(fcands, key=lambda c: sum(c))
    if min(lightest) <= 200:
        return fallback
    return _hex(lightest)


def _footer_style(im, f):
    """split when the footer band is two different colours, else solid."""
    if f <= 0:
        return "minimal"
    W, H = im.size
    y0, y1 = int((1.0 - f) * H), H
    band = im.crop((0, y0, W, y1))
    mid = band.height // 2
    left = _real_colour(band.crop((0, 0, W // 2, band.height)), 0, 1, "#FFFFFF")
    right = _real_colour(band.crop((W // 2, 0, W, band.height)), 0, 1, "#FFFFFF")
    return "split" if _dist(_hex2rgb(left), _hex2rgb(right)) > 60 else "solid"


def measure_one(path, regions=None):
    """Full design of a single thumbnail: geometry, colours by role, tiles."""
    im = Image.open(path).convert("RGB")
    zones = _zones(_rows(im))
    layout, zs = _pick(zones)
    if regions:
        layout["_vision_regions"] = regions
    h, s, f = layout["header"], layout["strip"], layout["footer"]

    # THIN FULL-WIDTH BANDS are the authority for this whole class of store: the title
    # sits on the page and the brand colour lives in a narrow bar that spans the entire
    # canvas. The margin-based zone reader cannot see those (it samples the artwork
    # beside the bar) and _zones merges anything under MIN_ZONE away, so such a cover
    # measured as "no bands, near-white palette" and cloned into a blank page.
    bands = _full_bands(im)
    thin = [b for b in bands if 0.012 <= (b[1] - b[0]) <= 0.16]
    # page colour first: a candidate strip must CONTRAST with it, otherwise the bar is
    # just the page and cloning it as the brand colour yields an invisible band
    page = _bg_colour(im, 0.0, 0.34, "#FFFFFF")
    strip_band, header_band = None, None
    # Vision's judgement wins over the zone reader when it is available: it correctly
    # reports "the title sits on the page" and "there is a thin strip here" on covers the
    # pixel heuristics cannot segment. Its EXTENTS are approximate, so snap them onto a
    # band the pixels actually contain.
    vr = (layout.get("_vision_regions") or {}) if isinstance(layout, dict) else {}
    if vr:
        for name in ("strip", "header"):
            rg = vr.get(name) or {}
            try:
                ry0, ry1 = float(rg.get("y0") or 0), float(rg.get("y1") or 0)
            except (TypeError, ValueError):
                continue
            if not (0.0 <= ry0 < ry1 <= 1.0) or (ry1 - ry0) < 0.006:
                continue
            fill = _region_fill(im, ry0, ry1)
            if not fill or _dist(_hex2rgb(fill), _hex2rgb(page)) <= 60:
                # region holds no colour of its own: try snapping to a real band
                cand = _snap_band(im, ry0, ry1)
                if cand and _dist(_hex2rgb(cand[2]), _hex2rgb(page)) > 60:
                    fill, ry0, ry1 = cand[2], cand[0], cand[1]
                else:
                    continue
            if name == "strip":
                strip_band = (ry0, ry1, fill)
            elif rg.get("filled") is not False or fill:
                header_band = (ry0, ry1, fill)
    if strip_band is None:
        for y0, y1, col in thin:
            if y0 <= 0.34 and h == 0.0 and _dist(_hex2rgb(col), _hex2rgb(page)) > 60:
                strip_band = (y0, y1, col)
                break
    if header_band:
        h = round(header_band[1] - header_band[0], 3)
        layout["header"] = h
    if strip_band:
        s = round(strip_band[1] - strip_band[0], 3)
        layout["strip"] = s
    if header_band or strip_band:
        layout["content"] = round(max(0.05, 1.0 - h - s - f), 3)

    # role colours read from the real pixels of each zone
    # Page colour: sample the TOP of the canvas, not the content band. On full-bleed
    # collage covers the artwork bleeds into the content margins, so measuring there
    # returned cream (#FEFEE6) for a cover whose page is plainly white; the top margin is
    # where the page still shows. Fall back to the content band only if the top is not
    # plausibly a page colour.
    background = _bg_colour(im, 0.0, 0.34, "#FEFBF4")
    if not background or min(_hex2rgb(background)) < 180:
        background = _bg_colour(im, h + s, max(h + s + 0.02, 1.0 - f), "#FEFBF4")
    if h > 0:
        primary = _real_colour(im, 0.0, h, "#1F1F1F")
        title_text = _text_colour(im, 0.0, h, primary)
    elif strip_band:
        # title on the page, brand colour carried by the thin band
        primary = strip_band[2]
        title_text = _text_colour(im, 0.0, max(0.10, strip_band[0]), primary)
    else:
        # No header zone at all (the title sits on the page colour). There is still a
        # brand colour to clone — it lives in the footer or the accent banner — so take
        # it from there instead of inventing black, which produced a black-on-black
        # "header" for a cream cover with a teal footer.
        primary = _real_colour(im, 1.0 - max(f, 0.06), 1.0, "#1F1F1F") if f > 0 else "#1F1F1F"
        title_text = _text_colour(im, 0.0, max(0.10, h or 0.10), background)
    # With no accent strip in the source there is no accent to measure: derive a
    # harmonious one from the primary rather than shipping an unrelated default beige.
    accent, accent_text = _derive_accent(primary)
    if s > 0:
        accent = _real_colour(im, h, h + s, accent)
        accent_text = _text_colour(im, h, h + s, accent)
    if f > 0:
        footer_bg = _real_colour(im, 1.0 - f, 1.0, primary)
        footer_text = _text_colour(im, 1.0 - f, 1.0, footer_bg)
    else:
        footer_bg, footer_text = primary, title_text

    # Many TpT covers have NO header band: the title simply sits on the page colour.
    # If the "band" fill is within noise of the background, there is no band to clone —
    # forcing one produced a cover whose header and body were 1 RGB level apart, i.e. an
    # invisible band. Collapse it and let the title sit on the page colour instead,
    # keeping the brand colour found above for accents and the footer.
    if h > 0 and _dist(_hex2rgb(primary), _hex2rgb(background)) <= 40:
        title_text = _text_colour(im, 0.0, max(0.06, h), background)
        primary = footer_bg if footer_bg and _dist(_hex2rgb(footer_bg), _hex2rgb(background)) > 40 else background
        h = 0.0
        layout["header"] = 0.0
        layout["content"] = round(max(0.05, 1.0 - s - f), 3)

    layout["colors"] = {"primary": primary, "accent": accent, "accent_text": accent_text,
                        "title_text": title_text, "background": background,
                        "footer_bg": footer_bg, "footer_text": footer_text,
                        "ink": "#1F1F1F",
                        # was the accent read from pixels, or synthesised by _derive_accent?
                        "accent_measured": bool(s > 0)}
    # remembered separately so the store-wide vote can tell the full-width BAND apart from
    # a title-region fill (a peach panel is a region; the black subtitle bar is the band)
    if strip_band:
        layout["colors"]["strip_bg"] = strip_band[2]
    # A corner credit TAG is a footer treatment in its own right. If there is no
    # full-width footer band but the bottom corner holds a solid credit block, record it:
    # otherwise the clone reports "no footer" for a store that always signs its covers.
    tag = _corner_tag(im)
    layout["footer_tag"] = tag
    if tag:
        layout["footer_style"] = "corner-tag"
        layout["colors"]["footer_bg"] = tag["color"]
        layout["colors"]["footer_text"] = _text_colour(im, 0.95, 1.0, tag["color"])
    else:
        layout["footer_style"] = _footer_style(im, f)
    layout["tiles"] = _tiles(im, h, s, f)
    layout.pop("_vision_regions", None)   # internal input, never part of the design
    return layout, zones


def _derive_accent(primary):
    """A saturation-matched accent from the primary, with a readable text colour.

    Hue-rotated 150 degrees: far enough to read as a second colour, close enough to
    belong to the same palette. Only used when the source has no strip to measure.
    """
    import colorsys
    r, g, b = [v / 255.0 for v in _hex2rgb(primary)]
    hh, ll, ss = colorsys.rgb_to_hls(r, g, b)
    acc = colorsys.hls_to_rgb((hh + 0.42) % 1.0, min(0.72, max(0.45, ll)), max(0.55, ss))
    acc = tuple(int(round(v * 255)) for v in acc)
    lum = sum(acc) / 3.0
    return _hex(acc), ("#1F1F1F" if lum > 140 else "#FFFFFF")


def measure(paths, regions=None):
    """Median geometry across a store's thumbnails.

    Median, not mean: one outlier thumbnail (a screenshot, a bundle banner) should
    not drag the whole layout off. `regions` is an optional per-path list of the vision
    region maps (see _snap_band); when omitted the measurement is pixel-only.
    """
    got, zones = [], []
    paths = list(paths or [])
    for i, p in enumerate(paths):
        try:
            rg = None
            if regions and i < len(regions):
                rg = regions[i]
            lay, zs = measure_one(p, regions=rg)
            got.append(lay)
            zones.append(zs)
        except Exception:
            continue
    if not got:
        return {"layout": dict(DEFAULT_LAYOUT), "zones": [], "samples": 0, "agree": 0.0}

    def med(key):
        vals = sorted(g[key] for g in got)
        return vals[len(vals) // 2]

    def med_pos(key, min_pos=2):
        """Median of the POSITIVE values for a feature some covers show and some don't.

        A zero here means "not detected on this cover", not "the store draws it 0% tall".
        Taking the plain median let two undetected strips drag a store whose real subtitle
        bars measure 3.3-5.8% down to 1.2%, and the clone rendered a thin stripe where the
        store has a real band.
        """
        vals = sorted(g[key] for g in got if g[key] > 0)
        if len(vals) >= min_pos:
            return vals[len(vals) // 2]
        return med(key)

    layout = {k: round(med(k), 3) for k in ("header", "footer", "content")}
    layout["strip"] = round(min(0.020, med_pos("strip")), 3)
    # The median is taken PER KEY, so the four values can fail to sum to the canvas
    # (0 + 0.05 + 0 + 0.86 = 0.91) and the template then leaves a dead band. Content is
    # the residual by definition -- recompute it from the median bands, never take it
    # from the median of residuals.
    layout["content"] = round(max(0.05, 1.0 - layout["header"] - layout["strip"] - layout["footer"]), 3)
    layout["pages"] = max(1, min(2, int(round(med("pages")))))
    styles = [g["style"] for g in got]
    layout["style"] = max(set(styles), key=styles.count)
    agree = styles.count(layout["style"]) / float(len(styles))
    clearest = max(zones, key=lambda zs: len(zs)) if zones else []

    # The palette and tile grid are the reason this runs at all, and they only exist on
    # the per-image result. Taking them from a different image than the geometry would
    # mix a cream header with a 34% band measured elsewhere, so pick the sample CLOSEST
    # to the median geometry and take all of its design values together: internally
    # consistent, while still robust to one odd thumbnail.
    from collections import Counter

    def drift(g):
        return sum(abs(g[k] - layout[k]) for k in ("header", "strip", "footer"))

    src = min(got, key=drift)
    layout["colors"] = dict(src.get("colors") or {})
    layout["tiles"] = dict(src.get("tiles") or {})
    fs = Counter(g.get("footer_style") for g in got if g.get("footer_style"))
    if fs:
        layout["footer_style"] = fs.most_common(1)[0][0]

    # ---- palette voting -------------------------------------------------------------
    # A store's covers are individual designs, so the palette is voted store-wide instead
    # of inherited from whichever sample landed closest to the median geometry (that made
    # a white-with-black store report a cream primary).
    #
    # Two roles, decided once:
    #   page   = most common background
    #   accent = most common VIVID colour (the badge/callout seal; yellow on this store)
    #   primary= most common NON-page, NON-accent colour that carries mass
    # Black is the page's INK, not a brand colour, so it is only allowed to be the primary
    # when nothing vivid exists at all (genuinely monochrome designs).
    from collections import Counter as _C

    def _vivid(v):
        try:
            r, g, b = _hex2rgb(v)
        except Exception:
            return False
        hi, lo = max(r, g, b), min(r, g, b)
        return hi >= 120 and hi > 0 and (hi - lo) / float(hi) >= 0.45

    def _black(v):
        try:
            return max(_hex2rgb(v)) < 90
        except Exception:
            return False

    bgs = _C((g.get("colors") or {}).get("background") for g in got
             if (g.get("colors") or {}).get("background"))
    page = bgs.most_common(1)[0][0] if bgs else "#FFFFFF"
    layout["colors"]["background"] = page

    # vivid colours, from the flat palette (badge) and measured bands alike
    vivid = _C()
    # Only MEASURED colours vote. measure_one synthesises a harmonious accent when the
    # source has no strip; feeding that invention into the vote let a hue-rotated green
    # (made up from a black primary) outvote the store's real badge yellow.
    for g in got:
        c = g.get("colors") or {}
        if c.get("accent_measured"):
            v = c.get("accent")
            if v and _vivid(v) and _dist(_hex2rgb(v), _hex2rgb(page)) > 60:
                vivid[v.upper()] += 1
    try:
        from . import style_extract as _SE
        for p in paths:
            pal = _SE.palette([p]) or {}
            for role in ("primary", "accent"):
                v = (pal.get(role) or "").upper()
                if v.startswith("#") and _vivid(v) and _dist(_hex2rgb(v), _hex2rgb(page)) > 60:
                    vivid[v] += 1
    except Exception:
        pass
    accent = vivid.most_common(1)[0][0] if vivid else None
    if accent:
        layout["colors"]["accent"] = accent
        layout["colors"]["accent_text"] = "#1F1F1F" if sum(_hex2rgb(accent)) > 400 else "#FFFFFF"

    band = _C()
    for g in got:
        v = (g.get("colors") or {}).get("strip_bg")
        if v and _dist(_hex2rgb(v), _hex2rgb(page)) > 60:
            band[v.upper()] += 2            # the full-width brand band outranks a region
    brand = _C()
    for g in got:
        for v in ((g.get("colors") or {}).get(k) for k in ("primary", "footer_bg")):
            if not v or _dist(_hex2rgb(v), _hex2rgb(page)) <= 60:
                continue
            if accent and str(v).upper() == accent:
                continue                       # the seal belongs to accent, not primary
            brand[v.upper()] += 1
    if brand or band:
        primary = (band + brand).most_common(1)[0][0]
    elif accent:
        primary = accent                       # monochrome brand: reuse the vivid colour
    else:
        primary = "#1F1F1F"
    layout["colors"]["primary"] = primary
    # Type colour is chosen for CONTRAST against the band it sits on, not by brightness
    # heuristics: a black band gets white type, a pale band gets dark type.
    layout["colors"]["title_text"] = ("#FFFFFF" if sum(_hex2rgb(primary)) < 380 else "#1F1F1F")

    return {"layout": layout, "zones": clearest, "samples": len(got), "agree": round(agree, 2)}
