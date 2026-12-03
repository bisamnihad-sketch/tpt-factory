"""Clean generated coloring-book art and color it in (port of art/process.py + imgart.py).

clean():   raw model output -> bold, uniform black lines on a transparent background, cropped.
color_in(): flat-fill enclosed regions at seed points (used for colored answer keys and
            colored marketing samples). Lines stay crisp because only white regions are filled.
Pure Pillow; no numpy/scipy needed.
"""
from __future__ import annotations
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageOps
from . import common as _C

def clean(src: Path, dst: Path, thicken: int = 2, ink_threshold: int = 150, pad: int = 6) -> Path:
    g = Image.open(src).convert("L")
    ink = g.point(lambda v: 0 if v < ink_threshold else 255)            # 0 = ink
    ink = ink.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.MinFilter(3))   # drop specks (opening)
    if thicken: ink = ink.filter(ImageFilter.MinFilter(2 * thicken + 1))        # bold, uniform lines
    bbox = ImageOps.invert(ink).getbbox()
    if not bbox: raise ValueError(f"{src}: no line art found")
    x0, y0, x1, y1 = bbox; W, H = ink.size
    ink = ink.crop((max(0, x0 - pad), max(0, y0 - pad), min(W, x1 + pad), min(H, y1 + pad)))
    # outside background -> transparent; enclosed white stays white (so it can be colored)
    work = ink.copy(); W, H = work.size
    for x in range(0, W, max(1, W // 40)):
        for y in (0, H - 1):
            if work.getpixel((x, y)) == 255: ImageDraw.floodfill(work, (x, y), 128)
    for y in range(0, H, max(1, H // 40)):
        for x in (0, W - 1):
            if work.getpixel((x, y)) == 255: ImageDraw.floodfill(work, (x, y), 128)
    alpha = work.point(lambda v: 0 if v == 128 else 255)
    rgb = Image.merge("RGB", [ink.point(lambda v: 0 if v == 0 else 255)] * 3)
    out = rgb.convert("RGBA"); out.putalpha(alpha)
    dst.parent.mkdir(parents=True, exist_ok=True); out.save(dst); return dst

def hexrgb(h: str): h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))

def regions(png: Path, min_px: int = 400):
    """List enclosed white regions as (seed_x_frac, seed_y_frac, area) - helps pick seeds."""
    im = Image.open(png).convert("RGBA"); small = im.copy(); small.thumbnail((300, 300))
    W, H = small.size; px = small.load(); seen = set(); out = []
    for y in range(H):
        for x in range(W):
            if (x, y) in seen: continue
            r, g, b, a = px[x, y]
            if a == 0 or r < 128: continue
            stack = [(x, y)]; seen.add((x, y)); n = 0; sx = sy = 0; pts = []
            while stack:
                cx, cy = stack.pop(); n += 1; sx += cx; sy += cy; pts.append((cx, cy))
                for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                    if 0 <= nx < W and 0 <= ny < H and (nx, ny) not in seen:
                        rr, gg, bb, aa = px[nx, ny]
                        if aa and rr >= 128: seen.add((nx, ny)); stack.append((nx, ny))
            scale = (im.width / W) * (im.height / H)
            if n * scale >= min_px:
                mx, my = sx / n, sy / n; ps = set(pts)
                inner = [q for q in pts if all((q[0] + d, q[1] + e) in ps for d in (-3, 0, 3) for e in (-3, 0, 3))] or pts
                bx, by = min(inner, key=lambda q: (q[0] - mx) ** 2 + (q[1] - my) ** 2)   # point inside, nearest the middle
                out.append(((bx + .5) / W, (by + .5) / H, int(n * scale)))
    return sorted(out, key=lambda r: -r[2])

def color_in(png: Path, dst: Path, fills: list[tuple[float, float, str]]) -> Path:
    """fills: (x_frac, y_frac, '#hex') seed points inside the regions to color."""
    im = Image.open(png).convert("RGBA"); alpha = im.getchannel("A"); rgb = im.convert("RGB")
    for fx, fy, col in fills:
        p = (int(fx * (rgb.width - 1)), int(fy * (rgb.height - 1)))
        if rgb.getpixel(p)[0] > 128: ImageDraw.floodfill(rgb, p, hexrgb(col), thresh=60)
    out = rgb.convert("RGBA"); out.putalpha(alpha); dst.parent.mkdir(parents=True, exist_ok=True); out.save(dst); return dst

def auto_color(png: Path, dst: Path, palette=("#E03A2F", "#F28C28", "#F6D23A", "#4CAF50", "#8B5A2B", "#8E5CC4"), max_regions=12) -> Path:
    rs = regions(png)[:max_regions]
    return color_in(png, dst, [(x, y, palette[i % len(palette)]) for i, (x, y, _) in enumerate(rs)])

def finish_key(src: Path, dst: Path, palette=("#E03A2F", "#F28C28", "#F6D23A", "#4CAF50", "#8B5A2B", "#8E5CC4")) -> Path:
    """Fill every enclosed region still white, so a coloring KEY is fully colored.

    The planner only seeds the regions it wrote codes for, and it cannot see how many
    regions the generated art actually has - 17 uncolored parts is a failed key page,
    not a style choice."""
    rs = regions(src)
    im = Image.open(dst).convert("RGBA"); alpha = im.getchannel("A"); rgb = im.convert("RGB")
    n = 0
    for i, (x, y, _a) in enumerate(rs):
        p = (int(x * (rgb.width - 1)), int(y * (rgb.height - 1)))
        if all(c > 200 for c in rgb.getpixel(p)):
            ImageDraw.floodfill(rgb, p, hexrgb(palette[i % len(palette)]), thresh=60); n += 1
    if not n:
        return dst
    out = rgb.convert("RGBA"); out.putalpha(alpha); out.save(dst)
    return dst


def crayon_texture(colored_page: Path, plain_page: Path, dst: Path) -> Path:
    """Make a flat-colored page render look hand-colored (port of color23.py, Pillow only)."""
    import random
    a = Image.open(colored_page).convert("RGB"); p = Image.open(plain_page).convert("RGB").resize(a.size)
    noise = _C.noise_l(max(1, a.width // 4), a.height, 60).resize(a.size).filter(ImageFilter.GaussianBlur(1))
    tex = noise.point(lambda v: int(185 + 70 * v / 255))                         # 0.72..1.0
    blended = Image.composite(a, Image.blend(p, a, 0.75), tex.point(lambda v: 255 if v > 230 else 0))
    sat = Image.eval(a.convert("HSV").getchannel("S"), lambda v: 255 if v > 40 else 0)
    out = Image.composite(blended, p, sat); out.save(dst); return dst
