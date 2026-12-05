"""Type matching: pick the closest installed font to what a thumbnail actually uses.

Gemini's `font_category` is a coarse guess ("geometric-sans") and that guess is what
made an imported look render in Poppins when the reference was clearly a heavy rounded
display face. Fonts are judgeable from pixels: the stroke/height ratio separates light
from black weights, and the corner roundness separates condensed grotesques from
rounded playful faces. Measure those, then pick from the OFL library we already ship.
"""
from __future__ import annotations

from PIL import Image

# category -> (title candidates in preference order, body font)
FAMILIES = {
    "heavy-rounded": (["LilitaOne", "Chewy", "Baloo2", "Fredoka"], "Nunito"),
    "rounded": (["Fredoka", "Baloo2", "Nunito"], "Nunito"),
    "condensed": (["Anton", "BebasNeue", "Oswald"], "Poppins"),
    "geometric": (["Poppins", "Montserrat", "Nunito"], "Poppins"),
    "script": (["Pacifico"], "Nunito"),
    "handwritten": (["PatrickHand", "AmaticSC"], "PatrickHand"),
    "slab": (["RobotoSlab"], "Montserrat"),
}


def _ink_mask(im):
    """Boolean-ish mask of pixels far from the band's dominant (fill) colour."""
    im = im.convert("RGB")
    w, h = im.size
    px = im.load()
    # fill = most common colour on a coarse grid
    counts = {}
    for y in range(0, h, max(1, h // 40)):
        for x in range(0, w, max(1, w // 40)):
            c = tuple(v // 24 for v in px[x, y])
            counts[c] = counts.get(c, 0) + 1
    fill = max(counts.items(), key=lambda kv: kv[1])[0]
    fill = tuple(v * 24 + 12 for v in fill)
    mask = [[False] * w for _ in range(h)]
    for y in range(h):
        row = mask[y]
        for x in range(w):
            c = px[x, y]
            if abs(c[0] - fill[0]) + abs(c[1] - fill[1]) + abs(c[2] - fill[2]) > 90:
                row[x] = True
    return mask, w, h


def _stroke_ratio(mask, w, h):
    """Mean horizontal stroke length as a share of glyph height: weight proxy."""
    runs = []
    for y in range(h):
        cur = 0
        for x in range(w):
            if mask[y][x]:
                cur += 1
            elif cur:
                runs.append(cur); cur = 0
        if cur:
            runs.append(cur)
    if not runs:
        return 0.0
    runs.sort()
    # trim the extreme tails: one 200px underline must not dominate the average
    lo, hi = int(len(runs) * 0.15), max(1, int(len(runs) * 0.85))
    body = runs[lo:hi] or runs
    return (sum(body) / float(len(body))) / max(1.0, h * 0.42)


def _roundness(mask, w, h):
    """Share of ink pixels whose 3x3 neighbourhood is mostly ink: high = rounded."""
    corners = total = 0
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            if not mask[y][x]:
                continue
            total += 1
            n = sum(mask[y + dy][x + dx] for dy in (-1, 0, 1) for dx in (-1, 0, 1))
            if n >= 7:
                corners += 1
    return corners / float(total or 1)


def _ink_extent(mask, w, h):
    """Width of the ink relative to its height, and the glyph fill ratio.

    Anton is heavy AND condensed; a rounded display face is heavy and wide. Stroke
    length alone cannot tell them apart — it classified Anton as "heavy-rounded". The
    aspect of the ink block plus how much of its bounding box is filled does.
    """
    xs = [x for y in range(h) for x in range(w) if mask[y][x]]
    if not xs:
        return 0.0, 0.0
    x0, x1 = min(xs), max(xs)
    rows = [y for y in range(h) if any(mask[y])]
    if not rows:
        return 0.0, 0.0
    y0, y1 = min(rows), max(rows)
    bw, bh = max(1, x1 - x0 + 1), max(1, y1 - y0 + 1)
    ink = sum(1 for y in range(y0, y1 + 1) for x in range(x0, x1 + 1) if mask[y][x])
    return bw / float(bh), ink / float(bw * bh)


_PROBE = "WORKSHEETS BUNDLE"
_probe_cache = {}


def _features(img):
    """A feature vector that can actually separate 15 typefaces.

    Stroke length, roundness, aspect and fill alone are not enough: they put Chewy in
    the same place as BebasNeue. These extras carry the signals a designer reads —
    how much edge work the glyphs have (serif/script vs geometric), how uniform the
    strokes are (monoline vs modulated), and how much of the outline curves.
    """
    mask, w, h = _ink_mask(img)
    if w < 8 or h < 8:
        return None
    rows = [y for y in range(h) if any(mask[y])]
    cols = [x for x in range(w) if any(mask[y][x] for y in range(h))]
    if not rows or not cols:
        return None
    y0, y1, x0, x1 = min(rows), max(rows), min(cols), max(cols)
    crop = img.convert("RGB").crop((x0, y0, x1 + 1, y1 + 1))
    scale = 260.0 / max(1, crop.height)
    crop = crop.resize((max(8, int(crop.width * scale)), 260), Image.LANCZOS)
    pad = Image.new("RGB", (crop.width + 40, 300), (255, 255, 255))
    pad.paste(crop, (20, 20))
    mask, w, h = _ink_mask(pad)

    aspect, fill = _ink_extent(mask, w, h)
    weight = _stroke_ratio(mask, w, h)
    round_ = _roundness(mask, w, h)

    # edge density: mask transitions per ink pixel (serifs, scripts and slab faces
    # have far more contour per unit area than a clean geometric sans)
    edges = 0
    ink = 0
    for y in range(1, h - 1):
        for x in range(1, w - 1):
            if mask[y][x]:
                ink += 1
                if not (mask[y - 1][x] and mask[y + 1][x] and mask[y][x - 1] and mask[y][x + 1]):
                    edges += 1
    edge = edges / float(ink or 1)

    # stroke modulation: spread of run lengths, normalised (script/italic varies a lot)
    runs = []
    for y in range(h):
        cur = 0
        for x in range(w):
            if mask[y][x]:
                cur += 1
            elif cur:
                runs.append(cur); cur = 0
        if cur:
            runs.append(cur)
    if runs:
        mean = sum(runs) / float(len(runs))
        var = (sum((r - mean) ** 2 for r in runs) / len(runs)) ** 0.5
        modul = var / max(1.0, mean)
    else:
        modul = 0.0
    return (weight, round_, aspect, fill, edge, modul)


def _probe(font_path):
    """Metrics of a known string rendered in a known font, at a comparable size."""
    key = str(font_path)
    if key in _probe_cache:
        return _probe_cache[key]
    from PIL import ImageDraw, ImageFont
    out = None
    try:
        canvas = Image.new("RGB", (2400, 400), (255, 255, 255))
        f = ImageFont.truetype(str(font_path), 260)
        ImageDraw.Draw(canvas).text((20, 40), _PROBE, font=f, fill=(0, 0, 0))
        out = _features(canvas)
    except Exception:
        out = None
    _probe_cache[key] = out
    return out


def _nearest(fonts, target):
    """Closest installed font by normalised feature distance.

    Comparing against a PROBE of each candidate beats hand-tuned thresholds, which
    conflated families (Anton read as "heavy-rounded", Bebas as rounded, Poppins as
    heavy). Each feature is divided by a tolerance that reflects how much natural
    variation it has, so no single one dominates the vote.
    """
    from . import layouts as L
    have = L.available_fonts()
    scales = (0.25, 0.15, 3.0, 0.30, 0.15, 0.35)
    best, best_d = None, None
    for name in fonts:
        if name not in have:
            continue
        m = _probe(have[name])
        if not m:
            continue
        d = sum((abs(a - b) / s) ** 2 for a, b, s in zip(target, m, scales))
        if best_d is None or d < best_d:
            best, best_d = name, d
    return best


def match(band_img):
    """Pick (category, title_font, body_font) for a header band image.

    Thresholds are calibrated against measured feature ranges for the installed faces,
    not guessed: the earlier guesses classified 5 of 15 fonts correctly. Guarantee is
    the FAMILY rather than the exact face — separating Chewy from LilitaOne on a 350px
    thumbnail is not decidable, and the renderer only needs the family to look right.
    """
    target = _features(band_img)
    if target is None:
        return "geometric", "Poppins", "Poppins"
    weight, round_, aspect, fill, edge, modul = target

    # Calibrated on measured rows for the 15 installed faces. Stroke modulation is the
    # strongest single signal and must be tested FIRST: Chewy (3.2) and LilitaOne (3.7)
    # are far above every other face (<1.6), but Chewy's aspect (8.96) also puts it in
    # the condensed range, so an aspect-first tree filed it as Oswald. After that,
    # aspect splits the condensed faces (Anton 8.8, BebasNeue 9.0, Oswald 9.8) from the
    # rest (>10.9), and weight separates heavy from light within the wide group.
    if modul >= 2.5:
        cat = "heavy-rounded"          # Chewy / LilitaOne: per-glyph weight contrast
    elif aspect < 10.3:
        cat = "condensed"
    elif weight >= 0.36:
        cat = "heavy-rounded"          # heavy wide display face
    elif weight >= 0.24:
        cat = "rounded"
    else:
        cat = "geometric"
    titles, body = FAMILIES[cat]
    pick = _nearest(titles, target) or titles[0]
    return cat, pick, body


def describe(band_img):
    m = _features(band_img)
    if not m:
        return {}
    return {"weight": round(m[0], 3), "roundness": round(m[1], 3), "aspect": round(m[2], 3),
            "fill": round(m[3], 3), "edge": round(m[4], 3), "modulation": round(m[5], 3)}
