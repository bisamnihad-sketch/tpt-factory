"""Composition traits of marketing reference images. Pure Pillow, deterministic.

Nothing renders from this yet: it is a shadow read of the references a seller
uploads, so the traits can be inspected before any layout depends on them.
Each heuristic is one line, measured on a small thumbnail so the cost is flat.
"""
from __future__ import annotations

from PIL import Image, ImageStat

STYLES = ("band", "collage", "photo_led", "type_led")
ZONES = ("top", "middle", "bottom")
THUMB = 256             # every measurement is taken at this width
ROW_SPREAD = 12         # grey range inside a row that still counts as one flat colour
BG_DISTANCE = 28        # how far a band must sit from the page background, 0-441
BAND_MIN = 0.05         # thinner than 5% of the height is a border, not a band
BAND_SPLIT = 14         # a neighbouring row this different starts a new flat run
FRAME_MIN = 0.20        # an edge band must differ from the inside by this much
DARK = 70               # near-black pixels: ink + type
TEXT_FULL = 0.15        # 15% near-black pixels counts as full text density


def _hex(rgb) -> str:
    return "#%02X%02X%02X" % tuple(max(0, min(255, int(round(v)))) for v in rgb[:3])


def _dist(a, b) -> float:
    return sum(abs(float(a[i]) - float(b[i])) for i in range(3))


def _thumb(im):
    im = im.convert("RGB")
    if im.width != THUMB:
        im = im.resize((THUMB, max(1, round(im.height * THUMB / im.width))), Image.BILINEAR)
    return im


def _background(im):
    """The page colour: the most common of four quantised colours, not the mean.

    A mean sits between the band and the page, so both would look "different"
    from it and a white margin would be read as a band.
    """
    small = im.resize((32, 32), Image.BILINEAR).quantize(colors=4, method=Image.MEDIANCUT)
    pal = small.getpalette() or []
    colors = small.getcolors() or [(0, 0)]
    _n, idx = max(colors, key=lambda c: c[0])
    return tuple(pal[idx * 3:idx * 3 + 3]) if len(pal) >= idx * 3 + 3 else (255, 255, 255)


def _rows(im):
    """Per-row (mean colour, grey spread). A flat band is one row of low spread."""
    out = []
    px = im.load()
    for y in range(im.height):
        r = g = b = 0
        lo, hi = 255, 0
        for x in range(im.width):
            pr, pg, pb = px[x, y][:3]
            r += pr; g += pg; b += pb
            grey = (pr * 299 + pg * 587 + pb * 114) // 1000
            lo = min(lo, grey); hi = max(hi, grey)
        out.append(((r / im.width, g / im.width, b / im.width), hi - lo))
    return out


def _bands(rows):
    """Flat horizontal runs that differ from the largest flat area (the page)."""
    H = len(rows)
    runs, start, base = [], None, None
    for y, (c, spread) in enumerate(rows):
        flat = spread <= ROW_SPREAD
        if start is not None and flat and _dist(c, base) <= BAND_SPLIT:
            continue
        if start is not None:
            runs.append((start, y))
            start = None
        if flat:
            start, base = y, c
    if start is not None:
        runs.append((start, H))
    if not runs:
        return []

    def mean_colour(run):
        n = float(run[1] - run[0])
        return tuple(sum(rows[y][0][i] for y in range(*run)) / n for i in range(3))

    page = max(runs, key=lambda r: r[1] - r[0])
    page_colour = mean_colour(page)
    return [r for r in runs
            if r != page and (r[1] - r[0]) / H >= BAND_MIN
            and _dist(mean_colour(r), page_colour) >= BG_DISTANCE]


def _zone(band, H):
    a, b = band
    if a <= H * 0.02:
        return "top"
    if b >= H * 0.98:
        return "bottom"
    return "middle"


def _frame(im):
    """All four edges are a flat colour that differs from the inside: a framed page."""
    t = max(2, min(24, min(im.width, im.height) // 40))
    W, H = im.size
    edges = [im.crop((0, 0, W, t)), im.crop((0, H - t, W, H)),
             im.crop((0, 0, t, H)), im.crop((W - t, 0, W, H))]
    inside = im.crop((t * 2, t * 2, W - t * 2, H - t * 2))
    means = [ImageStat.Stat(e).mean for e in edges]
    spreads = [max(ImageStat.Stat(e).stddev) for e in edges]
    inner = ImageStat.Stat(inside).mean
    if max(spreads) > 12:
        return False
    if any(_dist(m, inner) < FRAME_MIN * 3 for m in means):
        return False
    return _dist(max(means, key=lambda m: _dist(m, inner)), min(means, key=lambda m: _dist(m, inner))) <= 90


def _dark_fraction(im):
    inset = max(1, min(im.size) // 10)
    im = im.crop((inset, inset, im.width - inset, im.height - inset))
    grey = im.convert("L")
    hist = grey.histogram()
    total = float(im.width * im.height) or 1.0
    return sum(hist[:DARK]) / total


def _palette(im):
    small = im.resize((48, 48), Image.BILINEAR).quantize(colors=8, method=Image.MEDIANCUT)
    pal = small.getpalette() or []
    counts = sorted(small.getcolors() or [], reverse=True)
    out = []
    for _n, idx in counts:
        c = _hex(pal[idx * 3:idx * 3 + 3] if len(pal) >= idx * 3 + 3 else (128, 128, 128))
        if c not in out:
            out.append(c)
        if len(out) >= 5:
            break
    return out


def _one(path):
    im = _thumb(Image.open(path))
    bg = _background(im)
    rows = _rows(im)
    bands = _bands(rows)
    H = im.height
    flat_share = sum(1 for _c, s in rows if s <= ROW_SPREAD) / float(H or 1)
    busy = 1.0 - flat_share

    if len(bands) >= 3:
        style = "collage"
    elif bands:
        style = "band"
    elif busy >= 0.5 and _dist(bg, (255, 255, 255)) > 40:
        style = "photo_led"
    else:
        style = "type_led"

    band = max(bands, key=lambda b: b[1] - b[0]) if bands else None
    zone = _zone(band, H) if band else "top"
    ratio = round((band[1] - band[0]) / float(H), 3) if band else 0.0
    density = round(min(1.0, _dark_fraction(im) / TEXT_FULL), 3)
    framed = _frame(im)

    conf = 0.35
    if band:
        conf += 0.25 + min(0.2, ratio)
    if style == "photo_led":
        conf += 0.25
    if style == "collage":
        conf += 0.3
    if framed:
        conf += 0.1
    return {"style_guess": style, "palette": _palette(im), "title_zone": zone,
            "band_ratio": ratio, "frame": framed, "text_density": density,
            "confidence": round(min(1.0, conf), 2)}


def _neutral():
    return {"style_guess": "type_led", "palette": [], "title_zone": "top",
            "band_ratio": 0.0, "frame": False, "text_density": 0.0, "confidence": 0.0}


def _mode(values):
    counts = {}
    for v in values:
        counts[v] = counts.get(v, 0) + 1
    return max(counts, key=lambda v: (counts[v], -values.index(v)))


def extract(paths) -> dict:
    """Average/majority traits over the reference images that could be read."""
    traits = []
    for p in (paths or []):
        try:
            traits.append(_one(p))
        except Exception:
            continue
    if not traits:
        return _neutral()
    n = float(len(traits))
    style = _mode([t["style_guess"] for t in traits])
    zone = _mode([t["title_zone"] for t in traits])
    agreement = sum(1 for t in traits if t["style_guess"] == style) / n
    palette = []
    for t in traits:
        for c in t["palette"]:
            if c not in palette:
                palette.append(c)
    conf = sum(t["confidence"] for t in traits) / n
    return {
        "style_guess": style,
        "palette": palette[:5],
        "title_zone": zone,
        "band_ratio": round(sum(t["band_ratio"] for t in traits) / n, 3),
        "frame": sum(1 for t in traits if t["frame"]) * 2 >= len(traits),
        "text_density": round(sum(t["text_density"] for t in traits) / n, 3),
        "confidence": round(min(1.0, (0.5 * agreement + 0.5 * conf) * (0.6 + 0.4 * min(len(traits), 3) / 3.0)), 2),
    }
