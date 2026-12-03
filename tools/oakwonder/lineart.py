"""Clean generated coloring-book art and color it in (port of art/process.py + imgart.py).

clean():   raw model output -> bold, uniform black lines on a transparent background, cropped.
color_in(): flat-fill enclosed regions at seed points (used for colored answer keys and
            colored marketing samples). Lines stay crisp because only white regions are filled.
Pure Pillow; no numpy/scipy needed.
"""
from __future__ import annotations
from pathlib import Path
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps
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

FILLED_LIMIT = 0.30      # more dark ink than this and a picture cannot be coloured in


def ink_share(png: Path, size: int = 240) -> float:
    """Share (0..1) of the picture's opaque pixels that are already dark ink.

    One definition for every caller (content gate, art audit, cache screen), so a picture the
    art step accepts is a picture the content gate accepts."""
    im = Image.open(png).convert("RGBA")
    im.thumbnail((size, size))
    px = im.load()
    solid = dark = 0
    for y in range(im.size[1]):
        for x in range(im.size[0]):
            r, g, b, a = px[x, y]
            if a > 0:
                solid += 1
                if r < 100 and g < 100 and b < 100:
                    dark += 1
    return dark / solid if solid else 0.0


def is_filled(png: Path, limit: float = FILLED_LIMIT) -> bool:
    try:
        return ink_share(png) > limit
    except Exception:  # noqa: BLE001 - an unreadable picture is not "filled", the other checks name it
        return False


def to_outline(src: Path, dst: Path, line: int = 3) -> Path:
    """Turn a filled silhouette into a colourable outline: keep a `line`-px contour of the dark
    ink, hollow out everything inside it. Deterministic, no model call. Used when a regenerated
    picture still comes back filled, so a build is not lost to one stubborn clipart."""
    im = Image.open(src).convert("RGBA")
    alpha = im.getchannel("A")
    g = im.convert("L")
    ink = Image.eval(g, lambda v: 255 if v < 100 else 0)
    ink = Image.composite(ink, Image.new("L", ink.size, 0), alpha.point(lambda v: 255 if v > 0 else 0))
    shape = ink.filter(ImageFilter.MaxFilter(2 * line + 1))                 # close hairline gaps
    inner = shape.filter(ImageFilter.MinFilter(2 * line + 1))
    contour = ImageChops.subtract(shape, inner)
    pad = line * 2
    solid = ImageChops.lighter(contour, Image.eval(alpha, lambda v: 0))
    bbox = solid.getbbox()
    if not bbox:
        raise ValueError(f"{src}: no shape to outline")
    out = Image.new("RGBA", im.size, (255, 255, 255, 0))
    mask_in = shape.point(lambda v: 255 if v else 0)                          # enclosed area stays white
    out.paste(Image.new("RGBA", im.size, (255, 255, 255, 255)), (0, 0), mask_in)
    out.paste(Image.new("RGBA", im.size, (0, 0, 0, 255)), (0, 0), contour)
    x0, y0, x1, y1 = bbox
    out = out.crop((max(0, x0 - pad), max(0, y0 - pad), min(im.width, x1 + pad), min(im.height, y1 + pad)))
    dst.parent.mkdir(parents=True, exist_ok=True)
    out.save(dst)
    return dst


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

def cbc_components(png: Path, min_px: int = 600):
    """Real enclosed white regions of an outline picture, with an interior point and inscribed radius.

    Returns (comps, labels, (W, H)). comps: [{id, area, x, y, r}] where x,y are fractions of the picture of
    the point deepest inside the region and r its inscribed radius in picture pixels. Regions that touch
    the picture edge or the transparent background are outside, not regions."""
    import numpy as np
    from scipy import ndimage
    im = Image.open(png).convert("RGBA"); a = np.asarray(im)
    solid = a[..., 3] > 0
    white = (a[..., :3] > 200).all(axis=2) & solid
    lab, cnt = ndimage.label(white)
    H, W = white.shape
    outside = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])).tolist())
    near_bg = ndimage.binary_dilation(~solid, iterations=2) & white
    outside |= set(np.unique(lab[near_bg]).tolist())
    dist = ndimage.distance_transform_edt(white)
    comps = []
    for i, sl in enumerate(ndimage.find_objects(lab), 1):
        if i in outside or sl is None:
            continue
        m = lab[sl] == i
        area = int(m.sum())
        if area < min_px:
            continue
        d = np.where(m, dist[sl], 0)
        k = int(d.argmax()); yy, xx = divmod(k, d.shape[1])
        comps.append({"id": i, "area": area, "x": (sl[1].start + xx + .5) / W, "y": (sl[0].start + yy + .5) / H, "r": float(d.max())})
    comps.sort(key=lambda c: -c["area"])
    return comps, lab, (W, H)


def parts(lab, comps, dist, rmin: float, neck: float = 0.5):
    """The distinct parts a child must colour inside each connected region. Candidate peaks are the deepest
    points, deepest first. A peak starts a new part only when, shrinking the region to the points at least
    `neck` x that peak's depth from the outline, it is cut off from every deeper peak already kept: i.e. a
    narrow neck separates it. A blob, a slat or a long even runner is therefore one part; a ring that runs out
    into wings and feet is several. Returns [(comp_id, x_px, y_px, r_px)]."""
    import numpy as np
    from scipy import ndimage
    out = []
    for c in comps:
        sl = ndimage.find_objects((lab == c["id"]).astype(int))[0]
        sl = (slice(max(0, sl[0].start - 1), sl[0].stop + 1), slice(max(0, sl[1].start - 1), sl[1].stop + 1))
        m = lab[sl] == c["id"]; d = np.where(m, dist[sl], 0.0)
        pk = (d == ndimage.maximum_filter(d, size=9)) & (d >= rmin)
        ys, xs = np.nonzero(pk)
        order = np.argsort(-d[ys, xs])[:80]
        kept = []
        for i in order:
            y, x = int(ys[i]), int(xs[i]); r = float(d[y, x])
            if kept:
                pl, _n = ndimage.label(d >= neck * r)
                if pl[y, x] and any(pl[ky, kx] == pl[y, x] for ky, kx, _kr in kept):
                    continue                  # joined to a deeper part without a neck: the same part
            if any(((y - ky) ** 2 + (x - kx) ** 2) ** .5 < 2.0 * (r + kr) for ky, kx, kr in kept):
                continue                      # crowded against a deeper part (the bits round a smile): same part
            kept.append((y, x, r))
        if not kept:
            continue
        for y, x, r in kept:
            out.append((c["id"], float(x + sl[1].start), float(y + sl[0].start), r))
    return out


def place_labels(lab, comps, size, rmin: float, spacing: float = 0.0):
    """Where the numerals go: one per distinct part (see parts()), at its deepest point, and always one at each
    region's own interior point. Returns ({comp_id: [(x_frac, y_frac, r_px)]}, distance_map)."""
    import numpy as np
    from scipy import ndimage
    W, H = size
    dist = ndimage.distance_transform_edt(np.isin(lab, [c["id"] for c in comps]))
    out = {c["id"]: [] for c in comps}
    for cid, x, y, r in parts(lab, comps, dist, rmin):
        out[cid].append(((x + .5) / W, (y + .5) / H, r))
    for c in comps:
        if not out[c["id"]]:
            out[c["id"]] = [(c["x"], c["y"], c["r"])]
    return out, dist


def assign_codes(comps, lab, size, seeds, codes):
    """One code per region. The planner's seeds decide the regions they land in; every other region gets
    the least-used code, so each code of the key ends up on the picture at least once. Returns
    ({comp_id: code}, [codes actually used])."""
    import numpy as np
    from scipy import ndimage
    W, H = size
    codes = [str(c) for c in codes]
    if not comps or not codes:
        return {}, []
    ids = {c["id"] for c in comps}
    valid = np.isin(lab, list(ids))
    idx = ndimage.distance_transform_edt(~valid, return_distances=False, return_indices=True)
    votes = {i: {} for i in ids}
    for x, y, c in seeds or []:
        c = str(c)
        if c not in codes:
            continue
        px, py = min(W - 1, max(0, int(x * (W - 1)))), min(H - 1, max(0, int(y * (H - 1))))
        cid = int(lab[idx[0][py, px], idx[1][py, px]])
        if cid in votes:
            votes[cid][c] = votes[cid].get(c, 0) + 1
    out, seeded = {}, set()
    for cid, v in votes.items():
        if v:
            out[cid] = max(v, key=lambda k: (v[k], -codes.index(k))); seeded.add(cid)
    use = {c: 0 for c in codes}
    for c in out.values():
        use[c] += 1
    for comp in comps:                                  # largest first
        if comp["id"] not in out:
            c = min(codes, key=lambda k: (use[k], codes.index(k)))
            out[comp["id"]] = c; use[c] += 1
    for c in codes:                                     # a code with no region: take one from the busiest code
        if use[c] == 0:
            donors = [k for k in codes if use[k] > 1]
            if not donors:
                break
            d = max(donors, key=lambda k: use[k])
            pick = next((cp for cp in comps if out[cp["id"]] == d and cp["id"] not in seeded), None) \
                or next((cp for cp in comps if out[cp["id"]] == d), None)
            out[pick["id"]] = c; use[d] -= 1; use[c] += 1
    return out, [c for c in codes if use[c] > 0]


def paint_regions(png: Path, dst: Path, lab, fills: dict) -> Path:
    """Fill each region (comp_id -> '#hex') with exactly that colour; the soft edge pixels beside the
    ink take it too, so no pale halo is left."""
    import numpy as np
    from scipy import ndimage
    im = Image.open(png).convert("RGBA"); a = np.asarray(im).copy()
    light = a[..., :3].min(axis=2) > 110
    for cid, hx in fills.items():
        m = lab == cid
        m = ndimage.binary_dilation(m, iterations=2) & (light | m) & (a[..., 3] > 0)
        a[m, :3] = hexrgb(hx)
    out = Image.fromarray(a, "RGBA"); dst.parent.mkdir(parents=True, exist_ok=True); out.save(dst); return dst


def norm_regions(regs):
    """Region seeds are fractions of the picture (0..1). A planner that writes percentages (20, 80) or
    drifts a hair past an edge would index a pixel outside the image; that was the whole of the
    "image index out of range" refusal on both colour-by-number pages of d3a14dba. Percentages become
    fractions and everything is clamped into the picture."""
    out = []
    for r in regs or []:
        try:
            x, y, c = r[0], r[1], r[2]
            x, y = float(x), float(y)
        except (TypeError, ValueError, IndexError):
            continue
        if max(x, y) > 1.0 and max(x, y) <= 100.0:
            x, y = x / 100.0, y / 100.0
        out.append([min(1.0, max(0.0, x)), min(1.0, max(0.0, y)), c])
    return out


def color_in(png: Path, dst: Path, fills: list[tuple[float, float, str]]) -> Path:
    """fills: (x_frac, y_frac, '#hex') seed points inside the regions to color."""
    im = Image.open(png).convert("RGBA"); alpha = im.getchannel("A"); rgb = im.convert("RGB")
    for fx, fy, col in fills:
        fx, fy = min(1.0, max(0.0, fx)), min(1.0, max(0.0, fy))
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
    n += _fill_enclosed(rgb, alpha, palette, n)
    if not n:
        return dst
    out = rgb.convert("RGBA"); out.putalpha(alpha); out.save(dst)
    return dst


def _fill_enclosed(rgb, alpha, palette, start: int = 0, min_px: int = 150) -> int:
    """Colour every white pocket still enclosed by the outline. The seeded pass trusts a seed point
    found on a thumbnail; a thin region (a sled's rope loop) puts that seed on an anti-aliased edge and
    is skipped, which left a white hole in the answer key and failed the page. This pass works on the
    real pixels and does not need a seed."""
    try:
        import numpy as np
        from scipy import ndimage
    except Exception:  # noqa: BLE001 - without them the seeded pass above is all there is
        return 0
    a = np.asarray(rgb).copy()
    solid = np.asarray(alpha) > 0
    white = (a > 200).all(axis=2) & solid
    lab, cnt = ndimage.label(white)
    if not cnt:
        return 0
    border = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])).tolist())
    # transparent pixels around the picture are outside as well: a pocket touching them is not enclosed
    outside = ndimage.binary_dilation(~solid, iterations=2)
    border |= set(np.unique(lab[outside & white]).tolist())
    sizes = ndimage.sum(white, lab, index=range(1, cnt + 1))
    done = 0
    for i, size in enumerate(sizes, 1):
        if i in border or size < min_px:
            continue
        a[lab == i] = hexrgb(palette[(start + done) % len(palette)])
        done += 1
    if done:
        rgb.paste(Image.fromarray(a))
    return done


def crayon_texture(colored_page: Path, plain_page: Path, dst: Path) -> Path:
    """Make a flat-colored page render look hand-colored (port of color23.py, Pillow only)."""
    import random
    a = Image.open(colored_page).convert("RGB"); p = Image.open(plain_page).convert("RGB").resize(a.size)
    noise = _C.noise_l(max(1, a.width // 4), a.height, 60).resize(a.size).filter(ImageFilter.GaussianBlur(1))
    tex = noise.point(lambda v: int(185 + 70 * v / 255))                         # 0.72..1.0
    blended = Image.composite(a, Image.blend(p, a, 0.75), tex.point(lambda v: 255 if v > 230 else 0))
    sat = Image.eval(a.convert("HSV").getchannel("S"), lambda v: 255 if v > 40 else 0)
    out = Image.composite(blended, p, sat); out.save(dst); return dst
