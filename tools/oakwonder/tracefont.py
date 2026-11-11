"""One-line tracing guides for Andika.

Stroking a font outline draws both edges of every stroke, so a child traces two
parallel dashes instead of one line. This renders each glyph filled, thins it to
its centerline, and returns that as a dashed SVG path. Cached per character.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

_FONT = Path(__file__).resolve().parents[2] / "brand-vault" / "fonts" / "Andika-Regular.ttf"
_RENDER = 180          # px em the skeleton is built at; output is in em units
_SPUR = 8              # drop thinning spurs shorter than this (px at _RENDER)


def _font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(_FONT), size)


def _canvas():
    """Bitmap big enough for Andika's real ascent. A fixed pad clips capitals and the i-dot."""
    font = _font(_RENDER)
    ascent, descent = font.getmetrics()
    return font, ascent + 12, 24, ascent + descent + 36, _RENDER + 80


def _thin(mask: np.ndarray) -> np.ndarray:
    """Zhang-Suen thinning. mask is bool, True = ink."""
    img = mask.astype(np.uint8)
    h, w = img.shape
    changed = True
    while changed:
        changed = False
        for step in (0, 1):
            kill = []
            ys, xs = np.where(img[1:h - 1, 1:w - 1])
            for y, x in zip(ys + 1, xs + 1):
                p = (img[y - 1, x], img[y - 1, x + 1], img[y, x + 1], img[y + 1, x + 1],
                     img[y + 1, x], img[y + 1, x - 1], img[y, x - 1], img[y - 1, x - 1])
                n = sum(p)
                if n < 2 or n > 6:
                    continue
                ring = p + p[:1]
                if sum(a == 0 and b == 1 for a, b in zip(ring, ring[1:])) != 1:
                    continue
                if step == 0:
                    if p[0] * p[2] * p[4] or p[2] * p[4] * p[6]:
                        continue
                elif p[0] * p[2] * p[6] or p[0] * p[4] * p[6]:
                    continue
                kill.append((y, x))
            if kill:
                changed = True
                for y, x in kill:
                    img[y, x] = 0
    return img.astype(bool)


def _components(mask: np.ndarray) -> list[np.ndarray]:
    h, w = mask.shape
    seen = np.zeros_like(mask, dtype=bool)
    out = []
    ys, xs = np.where(mask)
    for y0, x0 in zip(ys, xs):
        if seen[y0, x0]:
            continue
        stack = [(int(y0), int(x0))]
        seen[y0, x0] = True
        pts = []
        while stack:
            y, x = stack.pop()
            pts.append((y, x))
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    if dy == dx == 0:
                        continue
                    ny, nx = y + dy, x + dx
                    if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                        seen[ny, nx] = True
                        stack.append((ny, nx))
        comp = np.zeros_like(mask)
        for y, x in pts:
            comp[y, x] = True
        out.append(comp)
    return out


def _chains(mask: np.ndarray) -> list[list[tuple[int, int]]]:
    pts = {(int(y), int(x)) for y, x in zip(*np.where(mask))}
    if not pts:
        return []

    def nbrs(p):
        y, x = p
        return [q for dy in (-1, 0, 1) for dx in (-1, 0, 1)
                if not (dy == dx == 0) and (q := (y + dy, x + dx)) in pts]

    deg = {p: nbrs(p) for p in pts}
    nodes = [p for p, n in deg.items() if len(n) != 2] or [next(iter(pts))]
    used = set()

    def key(a, b):
        return (a, b) if a <= b else (b, a)

    chains = []
    for start in nodes:
        for nxt in deg[start]:
            if key(start, nxt) in used:
                continue
            chain = [start]
            prev, cur = start, nxt
            used.add(key(prev, cur))
            chain.append(cur)
            while len(deg[cur]) == 2 and cur != start:
                a, b = deg[cur]
                nxt = a if b == prev else b
                if key(cur, nxt) in used:
                    break
                used.add(key(cur, nxt))
                prev, cur = cur, nxt
                chain.append(cur)
                if cur == start:
                    break
            chains.append(chain)
    return chains


def _rdp(points: list[tuple[float, float]], eps: float) -> list[tuple[float, float]]:
    if len(points) < 3:
        return points
    ax, ay = points[0]
    bx, by = points[-1]
    dx, dy = bx - ax, by - ay
    span = (dx * dx + dy * dy) ** 0.5 or 1.0
    far, idx = 0.0, 0
    for i, (x, y) in enumerate(points[1:-1], 1):
        dist = abs(dy * x - dx * y + bx * ay - by * ax) / span
        if dist > far:
            far, idx = dist, i
    if far <= eps:
        return [points[0], points[-1]]
    return _rdp(points[:idx + 1], eps)[:-1] + _rdp(points[idx:], eps)


def _prune_spurs(mask: np.ndarray, min_len: int) -> np.ndarray:
    """Delete short branches off a junction. Real stroke ends are kept."""
    img = mask.copy()
    changed = True
    while changed:
        changed = False
        pts = {(int(y), int(x)) for y, x in zip(*np.where(img))}

        def nbrs(p):
            y, x = p
            return [q for dy in (-1, 0, 1) for dx in (-1, 0, 1)
                    if not (dy == dx == 0) and (q := (y + dy, x + dx)) in pts]

        for ep in [p for p in pts if len(nbrs(p)) <= 1]:
            path = [ep]
            prev, cur = None, ep
            while True:
                ns = [q for q in nbrs(cur) if q != prev]
                if len(ns) != 1:
                    break
                prev, cur = cur, ns[0]
                path.append(cur)
                if len(path) > min_len:
                    break
            if len(path) <= min_len and len(nbrs(cur)) >= 3:
                for p in path[:-1]:
                    img[p] = False
                changed = True
                break
    return img


def _blur_chain(chain: list[tuple[int, int]], radius: int = 12) -> list[tuple[float, float]]:
    n = len(chain)
    if n < 3:
        return [(float(y), float(x)) for y, x in chain]
    closed = chain[0] == chain[-1]
    m = n - 1 if closed else n
    out = []
    for i in range(m):
        sy = sx = 0.0
        for k in range(-radius, radius + 1):
            j = (i + k) % m if closed else min(m - 1, max(0, i + k))
            sy += chain[j][0]
            sx += chain[j][1]
        out.append((sy / (2 * radius + 1), sx / (2 * radius + 1)))
    if closed and out:
        out.append(out[0])
    return out


def _smooth(points: list[tuple[float, float]], passes: int = 3) -> list[tuple[float, float]]:
    """Chaikin corner-cut so a pixel skeleton becomes a curve a child can follow."""
    if len(points) < 3:
        return points
    closed = abs(points[0][0] - points[-1][0]) < 1e-6 and abs(points[0][1] - points[-1][1]) < 1e-6
    pts = points
    for _ in range(passes):
        seq = pts[:-1] if closed else pts
        nxt = seq[1:] + (seq[:1] if closed else [])
        out = [] if closed else [seq[0]]
        for a, b in zip(seq, nxt):
            out.append((0.75 * a[0] + 0.25 * b[0], 0.75 * a[1] + 0.25 * b[1]))
            out.append((0.25 * a[0] + 0.75 * b[0], 0.25 * a[1] + 0.75 * b[1]))
        if not closed:
            out.append(seq[-1])
        else:
            out.append(out[0])
        pts = out
    return pts


def _dots(d: str, step: float) -> list[tuple[float, float]]:
    """Evenly spaced points along an M/L path, in em."""
    nums = d.replace("M", " ").replace("L", " ").split()
    pts = [(float(nums[i]), float(nums[i + 1])) for i in range(0, len(nums), 2)]
    if len(pts) == 1:
        return pts
    closed = abs(pts[0][0] - pts[-1][0]) < 1e-4 and abs(pts[0][1] - pts[-1][1]) < 1e-4
    if closed:
        pts = pts[:-1]
    length = 0.0
    for a, b in zip(pts, pts[1:] + (pts[:1] if closed else [])):
        length += ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5
    if length < step * 0.8:
        return [pts[len(pts) // 2]]
    out = []
    acc = 0.0
    target = step * 0.5
    segs = list(zip(pts, pts[1:] + (pts[:1] if closed else [])))
    for a, b in segs:
        seg = ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5
        while acc + seg >= target and seg > 1e-9:
            t = (target - acc) / seg
            out.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
            a = out[-1]
            seg = ((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5
            acc = 0.0
            target = step
        acc += seg
    return out or [pts[0]]


def _path(points: list[tuple[float, float]]) -> str:
    x0, y0 = points[0]
    d = f"M{x0:.3f} {y0:.3f}"
    for x, y in points[1:]:
        d += f"L{x:.3f} {y:.3f}"
    return d


@lru_cache(maxsize=256)
def _glyph(ch: str) -> tuple[float, tuple[str, ...]]:
    """(advance in em, centerline paths in em; pen at x=0, baseline at y=0, y down)."""
    font, origin_y, origin_x, height, width = _canvas()
    advance = font.getlength(ch) / _RENDER
    if not ch.strip():
        return advance, ()
    im = Image.new("L", (width, height), 255)
    ImageDraw.Draw(im).text((origin_x, origin_y), ch, font=font, fill=0, anchor="ls")
    ink = np.asarray(im) < 128
    if not ink.any():
        return advance, ()
    paths = []
    for comp in _components(ink):
        ys, xs = np.where(comp)
        tall = int(ys.max() - ys.min())
        sk = _prune_spurs(_thin(comp), 16)
        sy, sx = np.where(sk)
        if len(sx) < 8 or tall < _RENDER * 0.22:
            cy, cx = np.argwhere(comp).mean(axis=0)
            r = 0.035
            paths.append(_path([((cx - origin_x) / _RENDER - r, (cy - origin_y) / _RENDER),
                                ((cx - origin_x) / _RENDER + r, (cy - origin_y) / _RENDER)]))
            continue
        for chain in _chains(sk):
            if len(chain) < 12 and len(sx) > 24:
                continue
            blurred = _blur_chain(chain)
            pts = [((x - origin_x) / _RENDER, (y - origin_y) / _RENDER) for y, x in blurred]
            paths.append(_path(_smooth(_rdp(pts, 0.9 / _RENDER), 5)))
    return advance, tuple(p for p in paths if p)


def trace_svg(text: str, x: float, y: float, size: float, anchor: str = "middle", col: str = "#2c2c2c") -> str:
    """Even round dots along a handwriting stroke, on the same baseline as SVG text at (x, y)."""
    from .traceshapes import stroke_glyph
    glyphs = []
    for ch in text:
        hit = stroke_glyph(ch)
        glyphs.append(hit if hit is not None else _glyph(ch))
    width = sum(adv for adv, _ in glyphs) * size
    ox = x - (width if anchor == "end" else width / 2 if anchor == "middle" else 0)
    radius = min(5.5, max(3.2, size * 0.055))
    step = (radius * 1.9) / size
    circles = []
    pen = 0.0
    seen: list[tuple[float, float]] = []
    min_d = radius * 0.85
    for adv, paths in glyphs:
        for d in paths:
            for px, py in _dots(d, step):
                cx, cy = ox + (pen + px) * size, y + py * size
                if any((cx - a) ** 2 + (cy - b) ** 2 < min_d * min_d for a, b in seen):
                    continue
                seen.append((cx, cy))
                circles.append(f"<circle cx='{cx:.1f}' cy='{cy:.1f}' r='{radius:.1f}'/>")
        pen += adv
    if not circles:
        return ""
    return f"<g fill='{col}'>{''.join(circles)}</g>"
