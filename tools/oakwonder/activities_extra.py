"""Seventeen page types added Nov 2026, registered into packet.TYPES.

Same contract as every built-in type in packet.py: act_<type>(art, params) returns fn(key) ->
(base_svg, answer_svg). The base is identical with and without the key; the key adds red answers
on top, so a key page can never drift from its activity. Content area x 60..756, y 182..990.
Everything is no-prep, black and white, answered with a pencil or crayon.

PreK   trace_shapes, bigger_smaller, dot_to_dot, find_and_color, order_by_size
K      picture_graph, shape_hunt, beginning_sound, position_words
1st    clock_time, tens_ones, measure_length, digraph_sort
2nd    count_money, arrays, read_bar_graph, compound_words

Shapes, clocks, coins, base-ten blocks, graphs and dot-to-dot outlines are drawn as vectors; the
types that show objects use the build's own clipart (art names from art_plan.json).
Params are validated here: a plan the page cannot show correctly raises ValueError with the reason
(packet.build turns that into a build error), instead of rendering a page with a wrong answer.
"""
from __future__ import annotations

import math
import random

from .common import ANSWER, PAGE_W as W, esc
from .packet import T, TR, A, AO, AL, AT, box, dot, ln, fill_rows, pic_grid, fit_size, WORK_TOP, WORK_BOT

GRAY = "#8a8a8a"


def _need(cond, msg):
    if not cond:
        raise ValueError(msg)


# ------------------------------------------------------------------ vector shapes
SHAPES_2D = ("circle", "square", "triangle", "rectangle", "oval", "star", "heart", "diamond", "hexagon")
SHAPES_3D = ("cube", "cylinder", "cone", "sphere")


def _pts(kind, cx, cy, s):
    """Outline points of a 2D shape of size s (fits in an s x s box) centred at cx, cy."""
    r = s / 2
    if kind == "square":
        return [(cx - r, cy - r), (cx + r, cy - r), (cx + r, cy + r), (cx - r, cy + r)]
    if kind == "rectangle":
        return [(cx - r, cy - r * 0.6), (cx + r, cy - r * 0.6), (cx + r, cy + r * 0.6), (cx - r, cy + r * 0.6)]
    if kind == "triangle":
        return [(cx, cy - r), (cx + r, cy + r * 0.8), (cx - r, cy + r * 0.8)]
    if kind == "diamond":
        return [(cx, cy - r), (cx + r * 0.7, cy), (cx, cy + r), (cx - r * 0.7, cy)]
    if kind == "hexagon":
        return [(cx + r * math.cos(math.radians(60 * i)), cy + r * math.sin(math.radians(60 * i))) for i in range(6)]
    if kind == "star":
        out = []
        for i in range(10):
            rr = r if i % 2 == 0 else r * 0.42
            a = math.radians(-90 + 36 * i)
            out.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
        return out
    raise ValueError(kind)


def shape(kind, cx, cy, s, stroke="#000", sw=3.0, dash=None, fill="none", rot=0):
    """SVG for a 2D or 3D shape. dash='6 6' draws it as a dotted tracing guide."""
    da = f" stroke-dasharray='{dash}'" if dash else ""
    st = f"fill='{fill}' stroke='{stroke}' stroke-width='{sw}' stroke-linejoin='round' stroke-linecap='round'{da}"
    tr = f" transform='rotate({rot} {cx:.1f} {cy:.1f})'" if rot else ""
    r = s / 2
    if kind == "circle":
        return f"<circle cx='{cx:.1f}' cy='{cy:.1f}' r='{r:.1f}' {st}/>"
    if kind == "oval":
        return f"<ellipse cx='{cx:.1f}' cy='{cy:.1f}' rx='{r:.1f}' ry='{r * 0.62:.1f}' {st}{tr}/>"
    if kind == "heart":
        x, y = cx, cy + r * 0.85
        d = (f"M{x:.1f},{y:.1f} C{x - r * 1.25:.1f},{y - r * 0.75:.1f} {x - r * 0.95:.1f},{y - r * 1.9:.1f} {x:.1f},{y - r * 1.25:.1f} "
             f"C{x + r * 0.95:.1f},{y - r * 1.9:.1f} {x + r * 1.25:.1f},{y - r * 0.75:.1f} {x:.1f},{y:.1f} Z")
        return f"<path d='{d}' {st}{tr}/>"
    if kind in ("cube", "cylinder", "cone", "sphere"):
        g = f"<g{tr}>"
        if kind == "cube":
            a, o = r * 1.25, r * 0.45
            x0, y0 = cx - a / 2 - o / 2, cy - a / 2 + o / 2
            g += (f"<rect x='{x0:.1f}' y='{y0:.1f}' width='{a:.1f}' height='{a:.1f}' {st}/>"
                  f"<path d='M{x0:.1f},{y0:.1f} l{o:.1f},{-o:.1f} h{a:.1f} v{a:.1f} l{-o:.1f},{o:.1f} M{x0 + a:.1f},{y0:.1f} l{o:.1f},{-o:.1f}' {st}/>")
        elif kind == "cylinder":
            w, h, e = r * 1.2, r * 1.6, r * 0.28
            g += (f"<ellipse cx='{cx:.1f}' cy='{cy - h / 2:.1f}' rx='{w / 2:.1f}' ry='{e:.1f}' {st}/>"
                  f"<path d='M{cx - w / 2:.1f},{cy - h / 2:.1f} v{h:.1f} a{w / 2:.1f},{e:.1f} 0 0 0 {w:.1f},0 v{-h:.1f}' {st}/>")
        elif kind == "cone":
            w, h, e = r * 1.3, r * 1.7, r * 0.26
            g += (f"<path d='M{cx:.1f},{cy - h / 2:.1f} L{cx - w / 2:.1f},{cy + h / 2:.1f} M{cx:.1f},{cy - h / 2:.1f} L{cx + w / 2:.1f},{cy + h / 2:.1f}' {st}/>"
                  f"<ellipse cx='{cx:.1f}' cy='{cy + h / 2:.1f}' rx='{w / 2:.1f}' ry='{e:.1f}' {st}/>")
        else:
            g += (f"<circle cx='{cx:.1f}' cy='{cy:.1f}' r='{r * 0.85:.1f}' {st}/>"
                  f"<ellipse cx='{cx:.1f}' cy='{cy:.1f}' rx='{r * 0.85:.1f}' ry='{r * 0.25:.1f}' fill='none' stroke='{stroke}' stroke-width='{sw * 0.6:.1f}' stroke-dasharray='5 4'/>")
        return g + "</g>"
    pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in _pts(kind, cx, cy, s))
    return f"<polygon points='{pts}' {st}{tr}/>"


# ================================================================== PreK
def act_trace_shapes(art, p):
    """Trace the shapes: a small solid model, then a big dotted shape to trace (two per row).
    params: shapes [circle|square|triangle|rectangle|oval|star|heart|diamond|hexagon] (up to 6),
            art - optional theme picture drawn in the first card, because pages get titled
            "Trace the Boat Shapes" and a title that names a picture must show it."""
    shapes = [str(s).lower() for s in (p.get("shapes") or ["circle", "square", "triangle", "star"])][:6]
    for s in shapes:
        _need(s in SHAPES_2D, f"trace_shapes: '{s}' is not a shape ({', '.join(SHAPES_2D)})")
    theme = str(p.get("art") or "")

    def fn(k):
        b = o = ""
        rows = fill_rows(-(-len(shapes) // 2), 400)   # a 252 cap left the lower half of a 4-shape page blank
        for i, s in enumerate(shapes):
            x = 60 + (i % 2) * 360; y, h = rows[i // 2]
            b += box(x, y, 336, h)
            b += T(x + 54, y + 34, s, 20, bold=True)
            b += shape(s, x + 54, y + 34 + h * 0.22, min(56, h * 0.26), sw=3, fill="#000")
            big = min(230, h * 0.55)          # a 196px shape in a 398px card left the cards looking empty
            b += shape(s, x + 200, y + h * 0.58, big, stroke=GRAY, sw=4, dash="2 9")
            o += shape(s, x + 200, y + h * 0.58, big, stroke=ANSWER, sw=6)
            if theme:
                # the same small picture in every card reads as a theme, not a stray icon; one
                # card only looked like a mistake to the page reviewer (p5, gratitude preschool)
                b += art.img(x + 16, y + h - 66, 52, 52, theme)     # under the dotted shape, clear of it
        return b, o
    return fn


def act_bigger_smaller(art, p):
    """Circle the bigger (or smaller) one: the same picture twice, at two sizes.
    params: ask "bigger"|"smaller" (default bigger), items [{art, ask?, bigger_side?: left|right}] (up to 4)."""
    items = (p.get("items") or [])[:4]
    _need(items, "bigger_smaller: needs items")
    ask0 = str(p.get("ask") or "bigger").lower()

    def fn(k):
        b = o = ""
        rows = fill_rows(len(items), 186)
        for i, it in enumerate(items):
            y, h = rows[i]; b += box(60, y, 696, h)
            ask = str(it.get("ask") or ask0).lower()
            _need(ask in ("bigger", "smaller"), f"bigger_smaller: ask must be bigger or smaller, not '{ask}'")
            side = it.get("bigger_side") or ("left" if i % 2 == 0 else "right")
            b += T(150, y + h / 2 + 10, ask, int(min(30, h * 0.18)), bold=True)
            big, small = h * 0.84, h * 0.44
            for j, sz in enumerate((big, small) if side == "left" else (small, big)):
                cx = 380 + j * 230
                b += art.img(cx - sz / 2, y + (h - sz) / 2, sz, sz, it["art"])
                is_big = sz == big
                if (ask == "bigger") == is_big:
                    o += AO(cx, y + h / 2, sz * 0.62, sz * 0.56)
        return b, o
    return fn


# closed outlines on a unit box (0..1), resampled to N numbered dots
_OUTLINES = {
    "star": [(0.5, 0.0), (0.62, 0.36), (1.0, 0.38), (0.69, 0.6), (0.81, 0.98), (0.5, 0.75), (0.19, 0.98),
             (0.31, 0.6), (0.0, 0.38), (0.38, 0.36)],
    "heart": [(0.5, 0.3), (0.62, 0.08), (0.82, 0.02), (0.98, 0.18), (0.95, 0.42), (0.5, 0.98), (0.05, 0.42),
              (0.02, 0.18), (0.18, 0.02), (0.38, 0.08)],
    "house": [(0.5, 0.0), (1.0, 0.42), (0.86, 0.42), (0.86, 1.0), (0.14, 1.0), (0.14, 0.42), (0.0, 0.42)],
    "fish": [(0.0, 0.5), (0.2, 0.22), (0.5, 0.12), (0.75, 0.3), (1.0, 0.1), (0.9, 0.5), (1.0, 0.9), (0.75, 0.7),
             (0.5, 0.88), (0.2, 0.78)],
    "apple": [(0.5, 0.18), (0.7, 0.08), (0.92, 0.22), (0.98, 0.5), (0.85, 0.85), (0.62, 1.0), (0.5, 0.92),
              (0.38, 1.0), (0.15, 0.85), (0.02, 0.5), (0.08, 0.22), (0.3, 0.08)],
    "leaf": [(0.5, 0.0), (0.78, 0.18), (0.95, 0.45), (0.85, 0.75), (0.55, 0.95), (0.5, 1.0), (0.45, 0.95),
             (0.15, 0.75), (0.05, 0.45), (0.22, 0.18)],
    "boat": [(0.5, 0.0), (0.5, 0.6), (1.0, 0.6), (0.82, 0.95), (0.18, 0.95), (0.0, 0.6), (0.45, 0.6), (0.1, 0.55)],
    "tree": [(0.5, 0.0), (0.85, 0.4), (0.68, 0.4), (0.95, 0.72), (0.58, 0.72), (0.58, 1.0), (0.42, 1.0),
             (0.42, 0.72), (0.05, 0.72), (0.32, 0.4), (0.15, 0.4)],
    "kite": [(0.5, 0.0), (0.9, 0.38), (0.5, 1.0), (0.1, 0.38)],
    "pumpkin": [(0.45, 0.05), (0.55, 0.05), (0.56, 0.18), (0.82, 0.16), (1.0, 0.45), (0.92, 0.85), (0.6, 1.0),
                (0.4, 1.0), (0.08, 0.85), (0.0, 0.45), (0.18, 0.16), (0.44, 0.18)],
}


def _resample(pts, n):
    """n dots along the closed outline. Every corner is a dot when n allows it (a star must turn at its
    points); the remaining dots are shared out along the sides by length."""
    m = len(pts)
    if n < m:
        idx = [round(k * m / n) % m for k in range(n)]
        return [pts[i] for i in idx]
    seg = [(pts[i], pts[(i + 1) % m]) for i in range(m)]
    lens = [math.dist(a, b) for a, b in seg]; total = sum(lens) or 1
    extra = n - m
    share = [int(extra * L / total) for L in lens]
    for i in sorted(range(m), key=lambda i: -(extra * lens[i] / total - share[i]))[:extra - sum(share)]:
        share[i] += 1
    out = []
    for (a, b), k in zip(seg, share):
        out.append(a)
        for t in range(1, k + 1):
            f = t / (k + 1); out.append((a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f))
    return out


def act_dot_to_dot(art, p):
    """Connect the dots in number order to make a picture.
    params: picture (star|heart|house|fish|apple|leaf|boat|tree|kite|pumpkin), max_num 5..20 (default 10),
    art? (shown small in the corner of the key as 'it is a ...')."""
    pic = str(p.get("picture") or "star").lower()
    _need(pic in _OUTLINES, f"dot_to_dot: picture must be one of {', '.join(_OUTLINES)}")
    n = int(p.get("max_num") or 10); _need(5 <= n <= 20, "dot_to_dot: max_num must be 5..20")
    corners = len(_OUTLINES[pic])
    # Fewer dots than corners cannot show the shape: a 10-corner star at max_num 5 is drawn
    # as a pentagon and the key still says "star" (page 18, order 46812f64). Refuse instead.
    _need(n >= corners, f"dot_to_dot: '{pic}' has {corners} corners, so max_num must be at least "
                        f"{corners}; {n} dots would draw a different shape")
    x0, y0, s = 168, 238, 480
    pts = [(x0 + u * s, y0 + v * s) for u, v in _resample(_OUTLINES[pic], n)]
    cx, cy = x0 + s / 2, y0 + s / 2

    def fn(k):
        b = box(60, 200, 696, 610)
        for i, (x, y) in enumerate(pts, 1):
            b += dot(x, y, 7)
            dx, dy = x - cx, y - cy; d = math.hypot(dx, dy) or 1
            lx, ly = x + dx / d * 26, y + dy / d * 26 + 8
            b += T(round(lx, 1), round(ly, 1), str(i), 22, bold=True)
        b += box(60, 828, 696, 150) + T(408, 878, "My picture is a", 26, bold=True) + ln(250, 950, 316, 2)
        o = ""
        for i in range(n):
            (a1, b1), (a2, b2) = pts[i], pts[(i + 1) % n]
            # stop short of each dot: the key must show the path without painting over the dots
            d = math.dist((a1, b1), (a2, b2)) or 1; ux, uy = (a2 - a1) / d, (b2 - b1) / d; g = min(12, d * 0.3)
            o += AL(round(a1 + ux * g, 1), round(b1 + uy * g, 1), round(a2 - ux * g, 1), round(b2 - uy * g, 1), 4)
        o += AT(408, 940, pic, 34)
        return b, o
    return fn


def act_find_and_color(art, p):
    """Find and color every <target> in a mixed grid, then circle how many there are.
    params: target_art, others [art, ...] (2-4 other pictures), count (2-8), size 4|5 (grid), seed?"""
    target = p.get("target_art") or p.get("target")
    others = [x for x in (p.get("others") or []) if x and x != target][:4]
    _need(target and others, "find_and_color: needs target_art and others")
    g = int(p.get("size") or 4); _need(g in (4, 5), "find_and_color: size must be 4 or 5")
    n = int(p.get("count") or 4); _need(2 <= n <= min(8, g * g - 4), "find_and_color: count must be 2..8")
    rng = random.Random(int(p.get("seed") or 11))
    cells = [target] * n + [others[i % len(others)] for i in range(g * g - n)]
    rng.shuffle(cells)
    choices = sorted({n, max(1, n - 1), n + 1}) if n > 1 else [1, 2, 3]

    def fn(k):
        b = box(60, 190, 696, 92) + T(150, 248, "Find:", 30, bold=True) + art.img(220, 196, 80, 80, target)
        b += T(470, 248, "How many?", 28, bold=True)
        for ci, c in enumerate(choices):
            b += T(620 + ci * 52, 250, str(c), 34, bold=True)
        o = AO(620 + choices.index(n) * 52, 238, 24)
        top, bot = 298, 986; cs = min((696 - 8) / g, (bot - top) / g)
        gx = 60 + (696 - cs * g) / 2
        for i, a in enumerate(cells):
            r, c = divmod(i, g); x, y = gx + c * cs, top + r * cs
            b += box(x + 3, y + 3, cs - 6, cs - 6, 10, 1.6) + art.img(x + 12, y + 12, cs - 24, cs - 24, a)
            if a == target:
                o += AO(x + cs / 2, y + cs / 2, cs * 0.44)
        return b, o
    return fn


def act_order_by_size(art, p):
    """Small, middle or big: three sizes of one picture in mixed order; draw a line from each picture
    to its size box (a dot of that size marks each box, so it works before reading). Default directions:
    "Draw a line from each picture to its size." params: items [{art, order?: [slot of small, slot of middle, slot of big]}] (up to 3)."""
    items = (p.get("items") or [])[:3]
    _need(items, "order_by_size: needs items")
    patterns = ([1, 2, 0], [2, 0, 1], [0, 2, 1])
    WORDS = ("small", "middle", "big")

    def fn(k):
        b = o = ""
        rows = fill_rows(len(items), 252)
        for i, it in enumerate(items):
            y, h = rows[i]; b += box(60, y, 696, h)
            order = it.get("order") or patterns[i % len(patterns)]      # order[size_rank] = slot
            _need(sorted(order) == [0, 1, 2], "order_by_size: order must be a permutation of 0,1,2")
            sizes = [h * 0.17, h * 0.28, h * 0.4]
            top_dot, bot_dot = y + h * 0.5, y + h * 0.73
            pic_dot = {}
            for r in range(3):
                sl = order[r]; cx = 200 + sl * 210; sz = sizes[r]
                b += art.img(cx - sz / 2, y + h * 0.45 - sz, sz, sz, it["art"])
                b += dot(cx, top_dot, 8); pic_dot[r] = (cx, top_dot)
            for r, wd in enumerate(WORDS):
                cx = 200 + r * 210
                b += dot(cx, bot_dot, 8) + box(cx - 70, y + h * 0.79, 140, h * 0.17, 12, 2)
                # a size cue beside the word, so a child who cannot read still knows which box is which
                rr = (5, 9, 13)[r]
                b += f"<circle cx='{cx - 46}' cy='{y + h * 0.875:.1f}' r='{rr}' fill='#000'/>"
                b += T(cx + 12, y + h * 0.79 + h * 0.12, wd, int(min(24, h * 0.1)), bold=True)
                (x1, y1) = pic_dot[r]
                o += AL(x1, y1 + 10, cx, bot_dot - 10, 5)
        return b, o
    return fn


# ================================================================== Kindergarten
def act_picture_graph(art, p):
    """Count each picture in the scene, color one box per picture in the graph, circle which has the most.
    params: categories [{art, count}] (3-4 kinds, count 1..8), seed?"""
    cats = (p.get("categories") or [])[:4]
    _need(3 <= len(cats) <= 4, "picture_graph: needs 3 or 4 categories")
    counts = [int(c["count"]) for c in cats]
    _need(all(1 <= c <= 8 for c in counts), "picture_graph: counts must be 1..8")
    _need(counts.count(max(counts)) == 1, "picture_graph: one category must have the most (no tie)")
    rng = random.Random(int(p.get("seed") or 5))
    pics = [c["art"] for c in cats for _ in range(int(c["count"]))]
    rng.shuffle(pics)
    most = counts.index(max(counts))

    def fn(k):
        b = box(60, 188, 696, 268); o = ""
        cols = 9; cs = 66
        for i, a in enumerate(pics):
            r, c = divmod(i, cols)
            jx = rng_j[i][0]; jy = rng_j[i][1]
            b += art.img(78 + c * 74 + jx, 198 + r * 82 + jy, cs, cs, a)
        n = len(cats); colw = 696 / n; gy0, cell = 480, 52
        for ci, cat in enumerate(cats):
            x = 60 + ci * colw + (colw - 92) / 2
            for r in range(8):
                y = gy0 + (7 - r) * cell
                b += box(x, y, 92, cell - 4, 4, 1.8)
                if r < counts[ci]:
                    o += f"<rect x='{x + 5:.1f}' y='{y + 5:.1f}' width='82' height='{cell - 14}' rx='3' fill='{ANSWER}' fill-opacity='0.8'/>"
            b += art.img(x + 14, gy0 + 8 * cell + 4, 64, 64, cat["art"])
            if ci == most:
                o += AO(x + 46, gy0 + 8 * cell + 36, 42)
        return b, o
    rng_j = [(rng.randint(-4, 4), rng.randint(-6, 6)) for _ in pics]
    _need(len(pics) <= 27, "picture_graph: at most 27 pictures in the scene (3 rows of 9)")
    return fn


def act_shape_hunt(art, p):
    """Circle every shape that matches the one in the box. 2D and 3D shapes, at different sizes and turns.
    params: rows [{target, shapes?: [5 shape names], seed?}] (up to 4). With no shapes list, a mix is chosen."""
    raw_rows = p.get("rows")
    _need(isinstance(raw_rows, list) and raw_rows, "shape_hunt: params.rows must be a list of {target, shapes?} objects")
    rows_p = raw_rows[:4]
    built = []
    for i, r in enumerate(rows_p):
        _need(isinstance(r, dict), "shape_hunt: each row in params.rows must be a dict like {'target': 'circle', 'shapes': [...]}")
        t = str(r.get("target") or "").lower()
        _need(t in SHAPES_2D + SHAPES_3D, f"shape_hunt: '{t}' is not a shape")
        pool = SHAPES_3D if t in SHAPES_3D else ("circle", "square", "triangle", "rectangle", "oval", "hexagon")
        shp = [str(x).lower() for x in (r.get("shapes") or [])][:5]
        if not shp:
            rng = random.Random(int(r.get("seed") or (7 + i)))
            others = [x for x in pool if x != t]
            shp = [t, t] + [rng.choice(others) for _ in range(3)]
            rng.shuffle(shp)
        _need(t in shp, f"shape_hunt row {i + 1}: none of the shapes is a {t}")
        built.append((t, shp))

    def fn(k):
        b = o = ""
        rows = fill_rows(len(built), 186)
        for i, (t, shp) in enumerate(built):
            y, h = rows[i]; b += box(60, y, 696, h)
            b += box(72, y + 10, 118, h - 20, 12, 3) + shape(t, 131, y + h / 2 + 6, min(70, h * 0.42), fill="#ddd")
            b += T(131, y + 32, t, 17, bold=True)
            for j, s in enumerate(shp):
                cx = 262 + j * 106; sz = min(80, h * 0.5) * (0.75 + 0.25 * ((i + j) % 2))
                b += shape(s, cx, y + h / 2, sz, rot=(0 if s in ("circle", "sphere") else (15 if (i + j) % 3 == 1 else 0)))
                if s == t:
                    o += AO(cx, y + h / 2, 48)
        return b, o
    return fn


def act_beginning_sound(art, p):
    """Circle every picture that starts with the letter in the box.
    params: rows [{letter, items: [{art, word}]}] (up to 4 rows of 3-4 pictures). The word decides the
    answer and is not printed (the child listens for the sound)."""
    rows_p = (p.get("rows") or [])[:4]
    _need(rows_p, "beginning_sound: needs rows")
    for r in rows_p:
        L = str(r.get("letter") or "").lower()
        _need(len(L) == 1 and L.isalpha(), "beginning_sound: each row needs one letter")
        its = (r.get("items") or [])[:4]
        _need(len(its) >= 3, "beginning_sound: 3-4 pictures per row")
        hits = [it for it in its if str(it.get("word") or "").lower().startswith(L)]
        _need(1 <= len(hits) < len(its), f"beginning_sound row '{L}': at least one picture must start with "
                                          f"'{L}' and at least one must not")

    def fn(k):
        b = o = ""
        rows = fill_rows(len(rows_p), 186)
        for i, r in enumerate(rows_p):
            y, h = rows[i]; L = str(r["letter"]).lower(); its = r["items"][:4]
            b += box(60, y, 696, h)
            b += box(74, y + 12, 110, h - 24, 14, 3) + T(129, y + h / 2 + 30, L.upper() + L, int(min(70, h * 0.42)), bold=True)
            step = 560 / len(its)
            for j, it in enumerate(its):
                cx = 200 + step * j + step / 2; sz = min(120, h * 0.78, step - 16)
                b += art.img(cx - sz / 2, y + (h - sz) / 2, sz, sz, it["art"])
                if str(it.get("word") or "").lower().startswith(L):
                    o += AO(cx, y + h / 2, sz * 0.58)
        return b, o
    return fn


def act_position_words(art, p):
    """Read the position word, circle the picture that shows it.
    params: items [{art, ref_art, position: above|below|beside, word?: sentence}] (up to 4). Each row shows
    three small scenes (thing above, below and beside the reference picture)."""
    items = (p.get("items") or [])[:4]
    _need(items, "position_words: needs items")
    POS = ("above", "below", "beside")
    for it in items:
        _need(str(it.get("position") or "").lower() in POS, "position_words: position must be above, below or beside")

    def fn(k):
        b = o = ""
        rows = fill_rows(len(items), 186)
        for i, it in enumerate(items):
            y, h = rows[i]; pos = it["position"].lower()
            b += box(60, y, 696, h)
            b += T(140, y + h / 2 - 6, pos, int(min(30, h * 0.17)), bold=True)
            if it.get("word"):
                # the sentence used to be cut at 22 chars ("The gumdrop is above t"): wrap it inside
                # the left column instead, shrinking only when it still will not fit
                from .packet import _fit_lines
                lines, lsize = _fit_lines(str(it["word"]), 190, 15, 11, max_lines=2)
                if len(lines) > 1:
                    b += T(140, y + h / 2 + 14, lines[0], lsize) + T(140, y + h / 2 + 30, lines[1], lsize)
                else:
                    b += T(140, y + h / 2 + 26, lines[0], lsize)
            order = [POS[(i + j) % 3] for j in range(3)]
            for j, q in enumerate(order):
                px = 250 + j * 168; pw, ph = 156, h - 20
                b += box(px, y + 10, pw, ph, 12, 1.6)
                rs = min(pw * 0.5, ph * 0.42); ts = rs * 0.62
                rx, ry = px + pw / 2 - rs / 2, y + 10 + ph / 2 - rs / 2
                if q == "beside":
                    rx = px + 8; ry = y + 10 + ph - rs - 8
                b += art.img(rx, ry, rs, rs, it["ref_art"])
                if q == "above":
                    tx, ty = px + pw / 2 - ts / 2, ry - ts - 2
                elif q == "below":
                    tx, ty = px + pw / 2 - ts / 2, ry + rs + 2
                else:
                    tx, ty = rx + rs + 6, ry + rs - ts
                b += art.img(tx, ty, ts, ts, it["art"])
                if q == pos:
                    o += f"<rect x='{px - 4}' y='{y + 6}' width='{pw + 8}' height='{ph + 8}' rx='16' fill='none' stroke='{ANSWER}' stroke-width='5'/>"
        return b, o
    return fn


# ================================================================== 1st grade
def _clock(cx, cy, r, hour=None, minute=None, col="#000", hands_only=False):
    out = ""
    if not hands_only:
        out += f"<circle cx='{cx}' cy='{cy}' r='{r}' fill='none' stroke='#000' stroke-width='3'/>"
        for n in range(1, 13):
            a = math.radians(n * 30 - 90)
            out += T(round(cx + r * 0.78 * math.cos(a), 1), round(cy + r * 0.78 * math.sin(a) + r * 0.08, 1), str(n), int(r * 0.2), bold=True)
            out += (f"<line x1='{cx + r * 0.93 * math.cos(a):.1f}' y1='{cy + r * 0.93 * math.sin(a):.1f}' "
                    f"x2='{cx + r * math.cos(a):.1f}' y2='{cy + r * math.sin(a):.1f}' stroke='#000' stroke-width='2'/>")
        out += f"<circle cx='{cx}' cy='{cy}' r='4' fill='#000'/>"
    if hour is not None:
        ha = math.radians((hour % 12 + minute / 60) * 30 - 90); ma = math.radians(minute * 6 - 90)
        out += (f"<line x1='{cx}' y1='{cy}' x2='{cx + r * 0.48 * math.cos(ha):.1f}' y2='{cy + r * 0.48 * math.sin(ha):.1f}' "
                f"stroke='{col}' stroke-width='7' stroke-linecap='round'/>"
                f"<line x1='{cx}' y1='{cy}' x2='{cx + r * 0.74 * math.cos(ma):.1f}' y2='{cy + r * 0.74 * math.sin(ma):.1f}' "
                f"stroke='{col}' stroke-width='4' stroke-linecap='round'/>")
    return out


def act_clock_time(art, p):
    """Tell time to the hour, half hour or nearest five minutes (two clocks per row).
    params: items [{hour 1..12, minute 0..55 in steps of 5}] (up to 6), mode "read" (write the time under the clock,
    default) or "draw" (the time is printed, draw the hands)."""
    items = (p.get("items") or [])[:6]
    _need(items, "clock_time: needs items")
    mode = str(p.get("mode") or "read").lower()
    for it in items:
        # minute is any multiple of five (0..59): _clock draws the hour hand offset by minute/60,
        # so 3:05 and 3:50 are correct. The old 0|30 gate capped every clock_time page at grade 1
        # while the standard most packets claim (2.MD.C.7) asks for the nearest five minutes.
        _need(1 <= int(it.get("hour", 0)) <= 12 and 0 <= int(it.get("minute", 0)) <= 59
              and int(it.get("minute", 0)) % 5 == 0,
              "clock_time: hour 1..12 and minute a multiple of 5 (0..55)")

    def fn(k):
        b = o = ""
        rows = fill_rows(-(-len(items) // 2), 252)
        for i, it in enumerate(items):
            x = 60 + (i % 2) * 360; y, h = rows[i // 2]
            hr, mn = int(it["hour"]), int(it.get("minute", 0)); txt = f"{hr}:{mn:02d}"
            b += box(x, y, 336, h)
            r = min(126, h * 0.33); cx, cy = x + 168, y + 14 + r
            if mode == "draw":
                b += _clock(cx, cy, r)
                o += _clock(cx, cy, r, hr, mn, ANSWER, hands_only=True)
                b += T(x + 168, y + h - 22, txt, int(min(40, h * 0.17)), bold=True)
            else:
                b += _clock(cx, cy, r, hr, mn)
                bh = min(70, h * 0.2); by = y + h - bh - 14
                b += box(x + 98, by, 60, bh, 8, 2.5) + T(x + 168, by + bh * 0.72, ":", int(bh * 0.7), bold=True) + box(x + 178, by, 60, bh, 8, 2.5)
                o += A(x + 128, by + bh * 0.84, str(hr), int(bh * 0.9)) + A(x + 208, by + bh * 0.84, f"{mn:02d}", int(bh * 0.9))
        return b, o
    return fn


def act_tens_ones(art, p):
    """Count the base-ten blocks: write the tens, the ones and the number (two per row).
    params: items [{number 11..99}] (up to 6)."""
    items = (p.get("items") or [])[:6]
    _need(items, "tens_ones: needs items")
    for it in items:
        _need(11 <= int(it.get("number", 0)) <= 99, "tens_ones: numbers 11..99")

    def fn(k):
        b = o = ""
        rows = fill_rows(-(-len(items) // 2), 252)
        for i, it in enumerate(items):
            x = 60 + (i % 2) * 360; y, h = rows[i // 2]
            n = int(it["number"]); t, u = divmod(n, 10)
            b += box(x, y, 336, h)
            bh = h * 0.62; cell = bh / 10; rw = min(cell, 18)
            for j in range(t):
                rx = x + 16 + j * (rw + 5)
                b += f"<rect x='{rx:.1f}' y='{y + 12:.1f}' width='{rw:.1f}' height='{bh:.1f}' fill='none' stroke='#000' stroke-width='2'/>"
                for s in range(1, 10):
                    b += f"<line x1='{rx:.1f}' y1='{y + 12 + s * cell:.1f}' x2='{rx + rw:.1f}' y2='{y + 12 + s * cell:.1f}' stroke='#000' stroke-width='1'/>"
            ux = x + 16 + max(t, 1) * (rw + 5) + 18
            for j in range(u):
                r_, c_ = divmod(j, 3)
                b += f"<rect x='{ux + c_ * (rw + 5):.1f}' y='{y + 12 + bh - (r_ + 1) * (rw + 5):.1f}' width='{rw:.1f}' height='{rw:.1f}' fill='none' stroke='#000' stroke-width='2'/>"
            ly = y + h - 22; fs = int(min(20, h * 0.085)); bw = 44; bht = min(46, h * 0.19)
            b += box(x + 14, ly - bht + 8, bw, bht, 6, 2) + T(x + 86, ly, "tens", fs, bold=True)
            b += box(x + 122, ly - bht + 8, bw, bht, 6, 2) + T(x + 196, ly, "ones", fs, bold=True)
            b += T(x + 240, ly, "=", fs + 6, bold=True) + box(x + 256, ly - bht + 8, 66, bht, 6, 2)
            ay = ly + 2; az = int(bht * 0.9)
            o += A(x + 36, ay, str(t), az) + A(x + 144, ay, str(u), az) + A(x + 289, ay, str(n), az)
        return b, o
    return fn


def act_measure_length(art, p):
    """Measure each picture with the cubes under it and write how many cubes long it is.
    params: items [{art, length 2..10}] (up to 4), unit "cubes" (default)."""
    items = (p.get("items") or [])[:4]
    _need(items, "measure_length: needs items")
    for it in items:
        _need(2 <= int(it.get("length", 0)) <= 10, "measure_length: length 2..10 units")
    unit = str(p.get("unit") or "cubes")

    def fn(k):
        b = o = ""
        rows = fill_rows(len(items), 186)
        for i, it in enumerate(items):
            y, h = rows[i]; L = int(it["length"]); b += box(60, y, 696, h)
            iw, ih = art.size(it["art"])
            u = min(48, 470 / 11, (h * 0.5) * iw / (ih * L))
            pw = L * u; ph = pw * ih / iw; x0 = 84
            b += art.img(x0, y + h * 0.56 - ph, pw, ph, it["art"])
            b += (f"<line x1='{x0}' y1='{y + 10:.1f}' x2='{x0}' y2='{y + h * 0.58:.1f}' stroke='#000' stroke-width='1.5' stroke-dasharray='4 3'/>"
                  f"<line x1='{x0 + pw:.1f}' y1='{y + 10:.1f}' x2='{x0 + pw:.1f}' y2='{y + h * 0.58:.1f}' stroke='#000' stroke-width='1.5' stroke-dasharray='4 3'/>")
            for j in range(11):
                b += f"<rect x='{x0 + j * u:.1f}' y='{y + h * 0.6:.1f}' width='{u:.1f}' height='{u:.1f}' fill='none' stroke='#000' stroke-width='2'/>"
            bx, bw, bh = 600, 70, min(64, h * 0.36)
            b += box(bx, y + h * 0.3, bw, bh, 8, 2.5) + T(bx + bw + 10, y + h * 0.3 + bh * 0.68, unit, 18, "start", True)
            b += T(bx + 40, y + h * 0.3 - 10, "how long?", 16, bold=True)
            o += A(bx + bw / 2, y + h * 0.3 + bh * 0.86, str(L), int(bh * 0.9))
        return b, o
    return fn


def act_digraph_sort(art, p):
    """Read each word in the bank and write it under its digraph (sh, ch, th, wh...).
    params: digraphs [2-3 of sh|ch|th|wh|ph|ck], words [str] (4-9, each holds exactly one of them)."""
    dg = [str(x).lower() for x in (p.get("digraphs") or ["sh", "ch", "th"])][:3]
    _need(2 <= len(dg) <= 3, "digraph_sort: 2 or 3 digraphs")
    words = [str(w).lower() for w in (p.get("words") or [])][:9]
    _need(4 <= len(words) <= 9, "digraph_sort: 4-9 words")
    where = {}
    for w in words:
        hit = [d for d in dg if d in w]
        _need(len(hit) == 1, f"digraph_sort: '{w}' must contain exactly one of {', '.join(dg)}")
        where[w] = hit[0]

    def fn(k):
        b = box(60, 188, 696, 150) + T(408, 220, "Word Bank", 22, bold=True)
        per = -(-len(words) // 2) if len(words) > 4 else len(words)
        for i, w in enumerate(words):
            r, c = divmod(i, per); cw = 696 / per
            b += T(60 + cw * c + cw / 2, 262 + r * 50, w, 30, bold=True)
        o = ""; n = len(dg); colw = 696 / n
        slots = max(sum(1 for w in words if where[w] == d) for d in dg) + 1
        for ci, d in enumerate(dg):
            x = 60 + ci * colw
            b += box(x + 6, 356, colw - 12, 626, 14, 2.5) + T(x + colw / 2, 410, d, 44, bold=True)
            b += f"<line x1='{x + 20:.1f}' y1='428' x2='{x + colw - 20:.1f}' y2='428' stroke='#000' stroke-width='2'/>"
            gap = (950 - 470) / max(slots, 1)
            for s in range(slots):
                b += ln(x + 24, 486 + s * gap, colw - 48, 1.5)
            for s, w in enumerate([w for w in words if where[w] == d]):
                o += A(x + colw / 2, 480 + s * gap, w, 40)
        return b, o
    return fn


# ================================================================== 2nd grade
COINS = {"q": ("25¢", 1.0), "d": ("10¢", 0.68), "n": ("5¢", 0.82), "p": ("1¢", 0.74)}
COIN_VAL = {"q": 25, "d": 10, "n": 5, "p": 1}


def act_count_money(art, p):
    """Count the coins and write the total in cents (two per row).
    params: items [{coins: ["q","d","n","p", ...]}] (up to 6, at most 8 coins, total 100¢ or less)."""
    items = (p.get("items") or [])[:6]
    _need(items, "count_money: needs items")
    for it in items:
        cs = [str(c).lower()[:1] for c in it.get("coins") or []]
        _need(cs and all(c in COINS for c in cs) and len(cs) <= 8, "count_money: coins are q, d, n, p (up to 8)")
        _need(sum(COIN_VAL[c] for c in cs) <= 100, "count_money: total must be 100¢ or less")

    def fn(k):
        b = o = ""
        rows = fill_rows(-(-len(items) // 2), 252)
        for i, it in enumerate(items):
            x = 60 + (i % 2) * 360; y, h = rows[i // 2]
            cs = sorted((str(c).lower()[:1] for c in it["coins"]), key=lambda c: -COIN_VAL[c])
            b += box(x, y, 336, h)
            per = 3; R = min(46, (h * 0.7) / (2 * (-(-len(cs) // per))) - 6, 50)
            for j, c in enumerate(cs):
                r_, c_ = divmod(j, per); rr = R * COINS[c][1]
                cx, cy = x + 66 + c_ * 102, y + 16 + R + r_ * (2 * R + 10)
                b += f"<circle cx='{cx:.1f}' cy='{cy:.1f}' r='{rr:.1f}' fill='none' stroke='#000' stroke-width='3'/>"
                b += f"<circle cx='{cx:.1f}' cy='{cy:.1f}' r='{rr - 5:.1f}' fill='none' stroke='#000' stroke-width='1' stroke-dasharray='2 3'/>"
                b += T(round(cx, 1), round(cy + rr * 0.3, 1), COINS[c][0], int(rr * 0.7), bold=True)
            bh = min(60, h * 0.26); by = y + h - bh - 14
            b += T(x + 96, by + bh * 0.68, "Total:", 22, bold=True) + box(x + 150, by, 100, bh, 8, 2.5) + T(x + 268, by + bh * 0.7, "¢", 30, bold=True)
            o += A(x + 200, by + bh * 0.86, str(sum(COIN_VAL[c] for c in cs)), int(bh * 0.9))
        return b, o
    return fn


def act_arrays(art, p):
    """Look at the array: write the rows, the columns, the repeated addition and the total.
    params: items [{rows 2..5, cols 2..5, art?}] (up to 4). Without art the array is dots."""
    items = (p.get("items") or [])[:4]
    _need(items, "arrays: needs items")
    for it in items:
        _need(2 <= int(it.get("rows", 0)) <= 5 and 2 <= int(it.get("cols", 0)) <= 5, "arrays: rows and cols 2..5")

    def fn(k):
        b = o = ""
        rows = fill_rows(len(items), 200)
        for i, it in enumerate(items):
            y, h = rows[i]; R, C = int(it["rows"]), int(it["cols"])
            b += box(60, y, 696, h)
            cs = min(44, (h - 24) / R, 260 / C)
            for r in range(R):
                for c in range(C):
                    cx, cy = 80 + c * cs + cs / 2, y + (h - R * cs) / 2 + r * cs + cs / 2
                    if it.get("art"):
                        b += art.img(cx - cs * 0.44, cy - cs * 0.44, cs * 0.88, cs * 0.88, it["art"])
                    else:
                        b += dot(round(cx, 1), round(cy, 1), cs * 0.3)
            fs = int(min(24, h * 0.13)); bw, bh = 46, min(44, h * 0.24)
            l1 = y + h * 0.36; l2 = y + h * 0.8
            b += box(380, l1 - bh * 0.75, bw, bh, 6, 2) + T(470, l1, "rows of", fs, bold=True) + box(520, l1 - bh * 0.75, bw, bh, 6, 2)
            o += A(380 + bw / 2, l1 + bh * 0.18, str(R), int(bh * 0.9)) + A(520 + bw / 2, l1 + bh * 0.18, str(C), int(bh * 0.9))
            xs = 380
            for r in range(R):
                b += box(xs, l2 - bh * 0.75, 40, bh, 6, 2); o += A(xs + 20, l2 + bh * 0.18, str(C), int(bh * 0.8))
                xs += 40
                b += T(xs + 9, l2, "+" if r < R - 1 else "=", fs, bold=True); xs += 18
            b += box(xs, l2 - bh * 0.75, 56, bh, 6, 2); o += A(xs + 28, l2 + bh * 0.18, str(R * C), int(bh * 0.9))
        return b, o
    return fn


def _questions(cats):
    vals = [int(c["value"]) for c in cats]; lab = [str(c["label"]) for c in cats]
    hi = vals.index(max(vals)); lo = vals.index(min(vals))
    qs = [(f"How many chose {lab[0]}?", str(vals[0])),
          ("Which has the most?", lab[hi]),
          ("Which has the fewest?", lab[lo])]
    a, b_ = hi, lo
    qs.append((f"How many more chose {lab[a]} than {lab[b_]}?", str(vals[a] - vals[b_])))
    return qs


def act_read_bar_graph(art, p):
    """Read the bar graph and answer the questions.
    params: title?, categories [{label, value 1..10, art?}] (3-5), questions? [{q, answer}] (default: four
    questions built from the data, which must have one most and one fewest)."""
    cats = (p.get("categories") or [])[:5]
    _need(3 <= len(cats) <= 5, "read_bar_graph: 3-5 categories")
    vals = [int(c.get("value", 0)) for c in cats]
    _need(all(1 <= v <= 10 for v in vals), "read_bar_graph: values 1..10")
    qs = [(q["q"], str(q["answer"])) for q in (p.get("questions") or [])][:4]
    if not qs:
        _need(vals.count(max(vals)) == 1 and vals.count(min(vals)) == 1,
              "read_bar_graph: needs one most and one fewest, or write the questions yourself")
        qs = _questions(cats)

    def fn(k):
        b = box(60, 188, 696, 470); o = ""
        if p.get("title"):
            b += T(408, 222, str(p["title"])[:40], 24, bold=True)
        gx0, gy0, gy1 = 130, 620, 250; step = (gy0 - gy1) / 10
        for v in range(11):
            yy = gy0 - v * step
            b += T(118, round(yy + 6, 1), str(v), 16, "end") + f"<line x1='{gx0}' y1='{yy:.1f}' x2='740' y2='{yy:.1f}' stroke='#ccc' stroke-width='1'/>"
        b += f"<line x1='{gx0}' y1='{gy1}' x2='{gx0}' y2='{gy0}' stroke='#000' stroke-width='2.5'/><line x1='{gx0}' y1='{gy0}' x2='740' y2='{gy0}' stroke='#000' stroke-width='2.5'/>"
        bw = (740 - gx0) / len(cats)
        for i, c in enumerate(cats):
            x = gx0 + i * bw + bw * 0.2; v = int(c["value"])
            b += f"<rect x='{x:.1f}' y='{gy0 - v * step:.1f}' width='{bw * 0.6:.1f}' height='{v * step:.1f}' fill='#bdbdbd' stroke='#000' stroke-width='2'/>"
            b += T(round(x + bw * 0.3, 1), gy0 + 26, str(c["label"])[:12], 17, bold=True)
        top = 676; qh = (986 - top) / len(qs)
        for i, (q, a) in enumerate(qs):
            yy = top + i * qh
            b += box(60, yy, 696, qh - 8, 10, 2) + T(80, yy + qh * 0.58, q, 21, "start", True) + ln(560, yy + qh * 0.66, 176, 2)
            o += A(648, yy + qh * 0.62, a, int(min(40, qh * 0.6)))
        return b, o
    return fn


def act_compound_words(art, p):
    """Put two words together to make a compound word and write it.
    params: items [{a, b, art_a?, art_b?, word?}] (up to 6). word defaults to a+b."""
    items = (p.get("items") or [])[:6]
    _need(items, "compound_words: needs items")

    def fn(k):
        b = o = ""
        rows = fill_rows(len(items), 150)
        for i, it in enumerate(items):
            y, h = rows[i]; b += box(60, y, 696, h)
            wa, wb = str(it["a"]), str(it["b"]); word = str(it.get("word") or (wa + wb))
            _need(word.lower() == (wa + wb).lower(), f"compound_words: '{word}' is not '{wa}' + '{wb}'")
            isz = min(70, h * 0.5); fs = int(min(26, h * 0.2))
            for j, (wd, im) in enumerate(((wa, it.get("art_a")), (wb, it.get("art_b")))):
                cx = 130 + j * 170
                if im:
                    b += art.img(cx - isz / 2, y + 8, isz, isz, im)
                b += T(cx, y + (h - 14 if im else h / 2 + 10), wd, fs, bold=True)
            b += T(215, y + h / 2 + 10, "+", 34, bold=True) + T(385, y + h / 2 + 10, "=", 34, bold=True)
            b += ln(420, y + h * 0.7, 310, 2) + f"<line x1='420' y1='{y + h * 0.7 - h * 0.22:.1f}' x2='730' y2='{y + h * 0.7 - h * 0.22:.1f}' stroke='#999' stroke-width='1.2' stroke-dasharray='6 4'/>"
            o += A(575, y + h * 0.66, word, int(min(48, h * 0.36)))
        return b, o
    return fn


def _wline(x, y, w, h=34):
    """Primary writing line stack with solid baseline y, dashed midline, and faint top guide."""
    return (
        f"<line x1='{x}' y1='{y - h:.1f}' x2='{x + w}' y2='{y - h:.1f}' stroke='#bbb' stroke-width='1.1'/>"
        f"<line x1='{x}' y1='{y - h / 2:.1f}' x2='{x + w}' y2='{y - h / 2:.1f}' stroke='#999' stroke-width='1.2' stroke-dasharray='6 5'/>"
        + ln(x, y, w, 2)
    )


def _wrap_lines(text, max_chars=36, max_lines=2):
    """Word-wrap text into up to max_lines without dropping words (remainder stays on last line)."""
    words = str(text or "").split()
    if not words:
        return [""]
    lines, cur = [], ""
    for i, w in enumerate(words):
        trial = w if not cur else cur + " " + w
        if len(trial) <= max_chars or not cur:
            cur = trial
        elif len(lines) + 1 < max_lines:
            lines.append(cur)
            cur = w
        else:
            cur = cur + " " + " ".join(words[i:])
            break
    if cur:
        lines.append(cur)
    return lines[:max_lines]


def _bank_words(raw, limit=6):
    out = []
    for w in (raw or [])[:limit]:
        s = w.get("word") if isinstance(w, dict) else str(w)
        s = str(s or "").strip()
        if s:
            out.append(s)
    return out


def act_picture_sentence(art, p):
    """Look at each picture and write a complete sentence about it.
    params: items [{art, word?, sample}] (3-4 rows), words? [str] (optional word bank, up to 6)."""
    raw_items = p.get("items") or []
    _need(3 <= len(raw_items) <= 4, "picture_sentence: 3-4 items")
    items = []
    for it in raw_items:
        _need(isinstance(it, dict), "picture_sentence: each item must be a dict")
        im = str(it.get("art") or "").strip()
        sample = str(it.get("sample") or it.get("sample_sentence") or it.get("sentence") or "").strip()
        _need(im, "picture_sentence: each item needs art")
        _need(sample, "picture_sentence: each item needs sample sentence")
        items.append({"art": im, "word": str(it.get("word") or "").strip(), "sample": sample})
    words = _bank_words(p.get("words"))

    def fn(k):
        b = o = ""
        top = WORK_TOP
        if words:
            b += box(60, 182, 696, 68, r=12) + T(84, 223, "Word Bank:", 19, "start", True)
            step = (734 - 210) / len(words)
            for idx, w in enumerate(words):
                b += T(round(210 + (idx + 0.5) * step, 1), 223, w, fit_size(w, step - 12, 20), bold=True)
            top = 262
        rows = fill_rows(len(items), 186, top=top, bottom=WORK_BOT)
        for i, it in enumerate(items):
            y, h = rows[i]
            b += box(60, y, 696, h, r=12)
            has_lbl = bool(it["word"])
            pic_s = min(118, int(h - (44 if has_lbl else 24)))
            px = 78 + (120 - pic_s) / 2
            py = y + (h - pic_s - (18 if has_lbl else 0)) / 2
            b += art.img(px, py, pic_s, pic_s, it["art"])
            if has_lbl:
                b += T(138, round(y + h - 12, 1), it["word"][:18], fit_size(it["word"], 124, 17), bold=True)
            lx, lw = 216, 520
            lh = min(34, h * 0.23)
            ly1, ly2 = y + h * 0.43, y + h * 0.83
            b += _wline(lx, ly1, lw, lh) + _wline(lx, ly2, lw, lh)
            lines = _wrap_lines(it["sample"], 36, 2)
            for li, line in enumerate(lines):
                ly = (ly1, ly2)[li]
                o += A(lx + 8, round(ly - 7, 1), line, fit_size(line, lw - 16, 28), "start")
        return b, o
    return fn


def act_how_to_writing(art, p):
    """Write step-by-step how-to instructions using First, Next, Then, Last.
    params: topic str, art? str, words? [str] (up to 6), steps [{label?, sample}] (3-4 steps)."""
    topic = str(p.get("topic") or p.get("heading") or "").strip()
    _need(topic, "how_to_writing: needs topic")
    raw_steps = p.get("steps") or p.get("items") or []
    _need(3 <= len(raw_steps) <= 4, "how_to_writing: 3-4 steps")
    defaults = ("First,", "Next,", "Then,", "Last,") if len(raw_steps) == 4 else ("First,", "Next,", "Last,")
    steps = []
    for i, st in enumerate(raw_steps):
        if isinstance(st, dict):
            sample = str(st.get("sample") or st.get("text") or st.get("sentence") or "").strip()
            lbl = str(st.get("label") or defaults[i]).strip()
        else:
            sample = str(st or "").strip()
            lbl = defaults[i]
        _need(sample, f"how_to_writing: step {i + 1} needs sample text")
        steps.append({"label": lbl, "sample": sample})
    words = _bank_words(p.get("words"))
    head = topic if topic.lower().startswith("how to") else f"How to {topic}"

    def fn(k):
        b = box(60, 182, 696, 106, r=12) + (art.img(74, 192, 86, 86, p["art"]) if p.get("art") else "")
        cx = 448 if p.get("art") else 408
        tx0 = 174 if p.get("art") else 80
        ty = 222 if words else 244
        b += T(cx, ty, head, fit_size(head, 738 - tx0, 26), bold=True)
        if words:
            b += T(tx0, 266, "Words:", 17, "start", True)
            wx0 = tx0 + 68
            step_w = (740 - wx0) / len(words)
            for idx, w in enumerate(words):
                b += T(round(wx0 + (idx + 0.5) * step_w, 1), 266, w, fit_size(w, step_w - 8, 17), bold=True)
        o = ""
        top, bot, gap = 300, 988, 12
        ch = (bot - top - gap * (len(steps) - 1)) / len(steps)
        for i, st in enumerate(steps):
            y = top + i * (ch + gap)
            b += box(60, round(y, 1), 696, round(ch, 1), r=12)
            b += box(76, round(y + 10, 1), 114, round(ch - 20, 1), r=10, sw=1.8, dash=True)
            b += T(133, round(y + ch / 2 + 6, 1), "Draw", 15, fill="#999")
            b += T(208, round(y + 28, 1), st["label"], 20, "start", True)
            lx, lw = 208, 530
            lh = min(30, ch * 0.22)
            ly1, ly2 = y + ch * 0.55, y + ch * 0.87
            b += _wline(lx, ly1, lw, lh) + _wline(lx, ly2, lw, lh)
            for li, line in enumerate(_wrap_lines(st["sample"], 38, 2)):
                ly = (ly1, ly2)[li]
                o += A(lx + 8, round(ly - 6, 1), line, fit_size(line, lw - 16, 26), "start")
        return b, o
    return fn


def act_opinion_writing(art, p):
    """Choose an option and write an opinion with reasons and a closing.
    params: prompt str, choices [str, str], art? str, words? [str] (up to 6), sample {choice_index? 0|1, opinion, reason1, reason2?, closing?}."""
    prompt = str(p.get("prompt") or p.get("question") or "").strip()
    _need(prompt, "opinion_writing: needs prompt")
    raw_choices = p.get("choices") or []
    choices = [str(c or "").strip() for c in raw_choices if str(c or "").strip()]
    _need(len(choices) == 2, "opinion_writing: needs exactly 2 choices")
    sample = p.get("sample")
    _need(isinstance(sample, dict), "opinion_writing: needs sample dict")
    opinion = str(sample.get("opinion") or "").strip()
    reason1 = str(sample.get("reason1") or "").strip()
    reason2 = str(sample.get("reason2") or "").strip()
    closing = str(sample.get("closing") or "").strip()
    _need(opinion and reason1, "opinion_writing: sample needs opinion and reason1")
    ci = int(sample.get("choice_index", 0) or 0)
    _need(ci in (0, 1), "opinion_writing: choice_index must be 0 or 1")
    words = _bank_words(p.get("words"))

    def fn(k):
        has_art = bool(p.get("art"))
        b = box(60, 182, 696, 152, r=12) + (art.img(652, 194, 88, 88, p["art"]) if has_art else "")
        pw = 560 if has_art else 660
        pcx = 352 if has_art else 408
        b += T(pcx, 218, prompt, fit_size(prompt, pw, 24), bold=True)
        b += T(pcx, 248, "Circle your choice:", 17, fill="#555")
        bw = 220 if has_art else 260
        bx0 = (86, 344) if has_art else (106, 450)
        for idx, ch in enumerate(choices):
            bx = bx0[idx]
            b += box(bx, 262, bw, 54, r=14, sw=2)
            b += T(bx + bw / 2, 297, ch, fit_size(ch, bw - 20, 22), bold=True)
        o = AO(bx0[ci] + bw / 2, 289, bw / 2 + 8, 30)

        frame_top = 346
        if words:
            b += box(60, 346, 696, 48, r=10) + T(80, 376, "Word Bank:", 17, "start", True)
            step = (738 - 196) / len(words)
            for idx, w in enumerate(words):
                b += T(round(196 + (idx + 0.5) * step, 1), 376, w, fit_size(w, step - 8, 18), bold=True)
            frame_top = 404

        frame_h = 988 - frame_top
        b += box(60, frame_top, 696, frame_h, r=12)
        sections = [
            ("My opinion:", _wrap_lines(opinion, 42, 2), 2),
            ("Reason 1:", _wrap_lines(reason1, 42, 2), 2),
            ("Reason 2:", _wrap_lines(reason2, 42, 2) if reason2 else [], 2),
            ("Closing:", [closing] if closing else [], 1),
        ]
        total_lines = sum(n for _, _, n in sections)
        pitch = (frame_h - 30) / total_lines
        lx, lw = 82, 652
        lh = min(28, pitch * 0.42)
        cur_y = frame_top + 28
        for title, ans_lines, nlines in sections:
            b += T(lx, round(cur_y, 1), title, 18, "start", True)
            for li in range(nlines):
                ly = cur_y + 28 + li * (pitch - 6 if li > 0 else 0)
                if li > 0:
                    ly = cur_y + 28 + li * (pitch * 0.78)
                b += _wline(lx, ly, lw, lh)
                if li < len(ans_lines) and ans_lines[li]:
                    o += A(lx + 8, round(ly - 6, 1), ans_lines[li], fit_size(ans_lines[li], lw - 16, 24), "start")
            cur_y += nlines * pitch + 2
        return b, o
    return fn


def act_fix_sentence(art, p):
    """Find and fix the mistakes in each sentence, then rewrite it correctly.
    params: items [{wrong, right, art?}] (4-5 rows)."""
    raw = p.get("items") or []
    _need(4 <= len(raw) <= 5, "fix_sentence: 4-5 items")
    items = []
    for it in raw:
        _need(isinstance(it, dict), "fix_sentence: each item must be a dict")
        wrong = str(it.get("wrong") or "").strip()
        right = str(it.get("right") or "").strip()
        _need(wrong and right, "fix_sentence: each item needs wrong and right")
        _need(wrong != right, "fix_sentence: wrong and right must differ")
        items.append({"wrong": wrong, "right": right, "art": str(it.get("art") or "").strip()})

    def fn(k):
        b = o = ""
        rows = fill_rows(len(items), 150)
        for i, it in enumerate(items):
            y, h = rows[i]
            b += box(60, y, 696, h, r=12)
            has_art = bool(it["art"])
            if has_art:
                isz = min(64, int(h - 24))
                b += art.img(676, y + (h - isz) / 2, isz, isz, it["art"])
            text_w = 550 if has_art else 620
            lw = 556 if has_art else 634
            b += T(82, round(y + h * 0.34, 1), f"{i + 1}.", 20, "start", True)
            b += T(110, round(y + h * 0.34, 1), it["wrong"], fit_size(it["wrong"], text_w, 22), "start")
            ly = y + h * 0.80
            b += _wline(96, ly, lw, min(32, h * 0.25))
            o += A(104, round(ly - 6, 1), it["right"], fit_size(it["right"], lw - 16, 26), "start")
        return b, o
    return fn


def act_friendly_letter(art, p):
    """Write a friendly letter using all five parts (date, greeting, body, closing, signature).
    params: recipient str, prompt? str, art? str, words? [str] (up to 6), sample {date?, greeting?, body [str] (2..4 lines), closing?, signature?}."""
    recipient = str(p.get("recipient") or "").strip()
    _need(recipient, "friendly_letter: needs recipient")
    sample = p.get("sample")
    _need(isinstance(sample, dict), "friendly_letter: needs sample dict")
    raw_body = sample.get("body") or []
    if isinstance(raw_body, str):
        raw_body = [s.strip() for s in raw_body.splitlines() if s.strip()]
    body = [str(x or "").strip() for x in raw_body if str(x or "").strip()][:5]
    _need(len(body) >= 2, "friendly_letter: sample body needs at least 2 lines")
    words = _bank_words(p.get("words"))
    prompt = str(p.get("prompt") or f"Write a friendly letter to {recipient}.").strip()
    s_date = str(sample.get("date") or "December 10").strip()
    s_greet = str(sample.get("greeting") or recipient).strip()
    s_close = str(sample.get("closing") or "Your friend").strip()
    s_sig = str(sample.get("signature") or "Sam").strip()

    def fn(k):
        b = box(60, 182, 696, 86, r=12)
        b += T(408, 214 if words else 233, prompt, fit_size(prompt, 660, 22), bold=True)
        if words:
            b += T(84, 250, "Words:", 17, "start", True)
            step = (738 - 160) / len(words)
            for idx, w in enumerate(words):
                b += T(round(160 + (idx + 0.5) * step, 1), 250, w, fit_size(w, step - 8, 17), bold=True)

        b += box(60, 280, 696, 708, r=14)
        if p.get("art"):
            b += art.img(644, 294, 92, 92, p["art"])

        b += T(96, 342, "Date:", 20, "start", True) + _wline(166, 342, 260, 28) + T(442, 342, "(Date)", 14, "start", fill="#777")
        b += T(96, 414, "Dear", 20, "start", True) + _wline(166, 414, 340, 28) + T(514, 414, ",", 24, "start", True) + T(534, 414, "(Greeting)", 14, "start", fill="#777")
        b += T(722, 464, "(Body)", 14, "end", fill="#777")
        body_ys = (490, 562, 634, 706, 778)
        for by in body_ys:
            b += _wline(96, by, 624, 30)
        b += T(390, 860, "(Closing)", 14, "end", fill="#777") + _wline(406, 860, 290, 28) + T(704, 860, ",", 24, "start", True)
        b += T(390, 940, "(Signature)", 14, "end", fill="#777") + _wline(406, 940, 290, 28)

        o = A(176, 336, s_date, fit_size(s_date, 240, 26), "start")
        o += A(176, 408, s_greet, fit_size(s_greet, 320, 26), "start")
        for idx, line in enumerate(body[:len(body_ys)]):
            o += A(106, body_ys[idx] - 6, line, fit_size(line, 604, 26), "start")
        o += A(416, 854, s_close, fit_size(s_close, 270, 26), "start")
        o += A(416, 934, s_sig, fit_size(s_sig, 270, 26), "start")
        return b, o
    return fn


TYPES = {
    "trace_shapes": act_trace_shapes, "bigger_smaller": act_bigger_smaller, "dot_to_dot": act_dot_to_dot,
    "find_and_color": act_find_and_color, "order_by_size": act_order_by_size,
    "picture_graph": act_picture_graph, "shape_hunt": act_shape_hunt, "beginning_sound": act_beginning_sound,
    "position_words": act_position_words,
    "clock_time": act_clock_time, "tens_ones": act_tens_ones, "measure_length": act_measure_length,
    "digraph_sort": act_digraph_sort,
    "count_money": act_count_money, "arrays": act_arrays, "read_bar_graph": act_read_bar_graph,
    "compound_words": act_compound_words,
    "picture_sentence": act_picture_sentence, "how_to_writing": act_how_to_writing,
    "opinion_writing": act_opinion_writing, "fix_sentence": act_fix_sentence,
    "friendly_letter": act_friendly_letter,
}

# The grade each type is written for (the blueprint bands and the docs read this).
GRADE_OF = {"trace_shapes": "prek", "bigger_smaller": "prek", "dot_to_dot": "prek", "find_and_color": "prek",
            "order_by_size": "prek", "picture_graph": "k", "shape_hunt": "k", "beginning_sound": "k",
            "position_words": "k", "clock_time": "1", "tens_ones": "1", "measure_length": "1", "digraph_sort": "1",
            "count_money": "2", "arrays": "2", "read_bar_graph": "2", "compound_words": "2",
            "picture_sentence": ("K", "1", "2"), "how_to_writing": ("1", "2"),
            "opinion_writing": ("1", "2"), "fix_sentence": ("1", "2"), "friendly_letter": ("1", "2")}

# Register here as well as in packet.py: whichever module is imported first, the other is only
# partly loaded at that moment, so both sides add the types once they exist (update is idempotent).
from . import packet as _P  # noqa: E402
_P.TYPES.update(TYPES)
