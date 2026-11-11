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
        sk = _thin(comp)
        sy, sx = np.where(sk)
        if len(sx) < 8 or tall < _RENDER * 0.22:
            cy, cx = np.argwhere(comp).mean(axis=0)
            r = 0.04
            paths.append(_path([((cx - origin_x) / _RENDER - r, (cy - origin_y) / _RENDER),
                                ((cx - origin_x) / _RENDER + r, (cy - origin_y) / _RENDER)]))
            continue
        for chain in _chains(sk):
            if len(chain) < _SPUR and len(sx) > 24:
                continue
            pts = [((x - origin_x) / _RENDER, (y - origin_y) / _RENDER) for y, x in chain]
            paths.append(_path(_rdp(pts, 1.6 / _RENDER)))
    return advance, tuple(p for p in paths if p)


def trace_svg(text: str, x: float, y: float, size: float, anchor: str = "middle", col: str = "#666") -> str:
    """Dashed centerline of `text`, sitting on the same baseline as an SVG <text> at (x, y)."""
    glyphs = [_glyph(ch) for ch in text]
    width = sum(adv for adv, _ in glyphs) * size
    ox = x - (width if anchor == "end" else width / 2 if anchor == "middle" else 0)
    parts = []
    pen = 0.0
    for adv, paths in glyphs:
        for d in paths:
            parts.append(f"<path d='{d}' transform='translate({ox + pen * size:.1f} {y}) scale({size})'/>")
        pen += adv
    if not parts:
        return ""
    sw = 2.4 / size
    dash = f"{0.055:.3f} {0.038:.3f}"
    return (f"<g fill='none' stroke='{col}' stroke-width='{sw:.4f}' stroke-linecap='round' "
            f"stroke-linejoin='round' stroke-dasharray='{dash}'>{''.join(parts)}</g>")
