"""Colour a worksheet page in, as if a child had started it with crayons and a pencil.

Used by the bold cover for its hero page (and lightly for the small pages). Everything comes from the product's own
render data, nothing is hand-placed:

  * colour-by-code page + its answer-key page  -> some of the key's fill regions are copied onto the worksheet, in the
    legend's real colours (the key page already shows the finished picture); the rest stays blank.
  * any other page -> enclosed clipart regions are flat-filled with a season/crayon palette (whole pictures at a time,
    reading order, so it looks like they were started from the top), and the answer-key page's red marks, if there is a key,
    are copied over as pencil-grey, slightly wobbly handwriting for the first few answers.

Crayon look: diagonal hatch + grain, white paper speckle, a ragged rim next to the outlines. Needs numpy + scipy.
Deterministic for a given seed.
"""
from __future__ import annotations
import numpy as np
from PIL import Image, ImageFilter
from scipy import ndimage as ndi

EIGHT = np.ones((3, 3), bool)

def _lum(a):
    return a[..., 0] * 0.299 + a[..., 1] * 0.587 + a[..., 2] * 0.114

def _hex(h):
    h = h.lstrip("#"); return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], np.float32)

def crayon_texture(h, w, rng):
    """(h,w) multiplier ~0.82..1.0 and a (h,w) 0..1 speckle (paper showing through)."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    ang = np.deg2rad(38 + rng.uniform(-4, 4))
    u = xx * np.cos(ang) + yy * np.sin(ang)
    lo = np.asarray(Image.fromarray((rng.random((max(2, h // 40), max(2, w // 40))) * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC), np.float32) / 255
    hatch = 0.5 + 0.5 * np.sin(u * 0.62 + lo * 5.0)
    grain = rng.random((h, w)).astype(np.float32)
    grain = np.asarray(Image.fromarray((grain * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.9)), np.float32) / 255
    mult = 1.0 - 0.13 * hatch - 0.07 * (1 - grain) * 2
    speck = np.clip((grain - 0.66) * 4.0, 0, 1) * 0.55
    return np.clip(mult, 0.7, 1.0), speck

def _ragged(mask, rng):
    """Erode a fill mask by 0..4 px with noise: crayon never reaches the line everywhere."""
    if not mask.any(): return mask
    dist = ndi.distance_transform_edt(mask)
    h, w = mask.shape
    n = np.asarray(Image.fromarray((rng.random((max(2, h // 14), max(2, w // 14))) * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC), np.float32) / 255
    t = np.minimum(0.8 + n * 4.2, 0.2 * dist.max())
    return mask & (dist > t)

def _order(items):
    """Reading order: rows of ~6% page height, then left to right. items = [(cy, cx, ...)]."""
    return sorted(items, key=lambda t: (int(t[0] // 110), t[1]))

def _paint(out, W, mask, color_rgb, tex, speck, from_key=None):
    """Write crayon colour into out where mask: multiply colour into the page (keeps the ink), then texture."""
    m = mask & (_lum(W) > 90)
    if from_key is not None:
        base = from_key[m]
    else:
        base = color_rgb[None, :] * (_lum(W)[m] / 255.0)[:, None]
    val = base * tex[m][:, None]
    s = speck[m][:, None]
    val = val * (1 - s) + 255 * s
    out[m] = val

def colourize(page, key=None, kind=None, palette=None, amount=0.5, answers=0.5, seed=1):
    W = np.asarray(Image.open(page).convert("RGB")).astype(np.float32)
    H, Wd = W.shape[:2]
    rng = np.random.default_rng(seed)
    out = W.copy()
    tex, speck = crayon_texture(H, Wd, rng)
    K = np.asarray(Image.open(key).convert("RGB")).astype(np.float32) if key else None
    if K is not None and K.shape != W.shape: K = None
    top = int(0.14 * H)
    if kind == "color_by_code" and K is not None and amount > 0:
        diff = np.abs(K - W).max(-1) > 50; diff[:top] = False
        diff = ndi.binary_closing(diff, iterations=2)
        lab, n = ndi.label(diff, structure=EIGHT)
        comps = []
        for i in range(1, n + 1):
            m = lab == i; a = int(m.sum())
            if a < 350: continue
            ys, xs = np.nonzero(m); col = K[m].mean(0)
            mx = col.max(); sat = (mx - col.min()) / (mx + 1e-6)
            comps.append({"m": m, "cy": ys.mean(), "cx": xs.mean(), "area": a, "sat": sat, "lum": float(_lum(col))})
        elig = [c for c in comps if c["lum"] >= 70] or comps
        elig = _order([(c["cy"], c["cx"], c) for c in elig])
        elig = [t[2] for t in elig]
        keep = max(1, int(round(amount * len(elig))))
        colourful = [c for c in elig if c["sat"] > 0.35]
        chosen = colourful[:keep] if len(colourful) >= keep else (colourful + [c for c in elig if c not in colourful])[:keep]
        mask = np.zeros((H, Wd), bool)
        for c in chosen: mask |= c["m"]
        share = sum(c["area"] for c in chosen) / float(sum(c["area"] for c in comps) or 1)
        if share < 0.25:                                    # too little colour to read as "started": a big region is half done
            rest = sorted([c for c in comps if id(c) not in {id(x) for x in chosen}], key=lambda c: -c["area"])[:1]
            for c in rest:
                ys, xs = np.nonzero(c["m"]); y0, y1, x0, x1 = ys.min(), ys.max(), xs.min(), xs.max()
                yy, xx = np.mgrid[0:H, 0:Wd].astype(np.float32)
                wob = np.asarray(Image.fromarray((rng.random((max(2, H // 90), max(2, Wd // 90))) * 255).astype(np.uint8)).resize((Wd, H), Image.BICUBIC), np.float32) / 255
                sweep = (yy - y0) / max(1, y1 - y0) + 0.30 * (xx - x0) / max(1, x1 - x0) + 0.16 * (wob - 0.5)
                mask |= c["m"] & (sweep < 0.62)
        mask = ndi.binary_dilation(mask, iterations=3)
        _paint(out, W, _ragged(mask, rng), None, tex, speck, from_key=K)
    elif amount > 0 or answers > 0:
        pal = [_hex(c) for c in (palette or ["#E53935", "#F57C00", "#F9C80E", "#43A047", "#1E88E5", "#8E24AA"])]
        lum = _lum(W)
        white = lum > 235
        lab, n = ndi.label(white)
        border = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])).tolist())
        ink = ndi.binary_dilation(lum < 110, iterations=2)
        ilab, _ = ndi.label(ink)
        regions = []
        for i, sl in enumerate(ndi.find_objects(lab), start=1):
            if sl is None or i in border: continue
            m = lab[sl] == i; a = int(m.sum())
            bh, bw = m.shape
            cy = sl[0].start + bh / 2; cx = sl[1].start + bw / 2
            if a < 900 or a > 120000 or not (top <= cy <= 0.95 * H): continue
            fill = a / float(bh * bw)
            if fill > 0.84 and min(bh, bw) > 18: continue                 # answer boxes, ten-frame cells, table cells
            if max(bh / bw, bw / bh) > 4.5: continue
            pad = 5
            y0, y1 = max(0, sl[0].start - pad), min(H, sl[0].stop + pad); x0, x1 = max(0, sl[1].start - pad), min(Wd, sl[1].stop + pad)
            sub = np.zeros((y1 - y0, x1 - x0), bool); sub[sl[0].start - y0:sl[0].stop - y0, sl[1].start - x0:sl[1].stop - x0] = m
            ring = ndi.binary_dilation(sub, iterations=4) & ~sub
            ids = ilab[y0:y1, x0:x1][ring]; ids = ids[ids > 0]
            obj = int(np.bincount(ids).argmax()) if ids.size else -i
            regions.append({"sl": sl, "m": m, "area": a, "cy": cy, "cx": cx, "obj": obj})
        objs = {}
        for r in regions: objs.setdefault(r["obj"], []).append(r)
        order = _order([(np.mean([r["cy"] for r in v]), np.mean([r["cx"] for r in v]), k) for k, v in objs.items()])
        keep = max(1, int(round(amount * len(order)))) if (order and amount > 0) else 0
        picked = [t[2] for t in order[:keep]]
        if len(picked) > 3:
            picked = [k for j, k in enumerate(picked) if j % 6 != 4]
        start = int(rng.integers(0, len(pal)))
        mask = np.zeros((H, Wd), bool); colour_of = {}
        full = np.zeros((H, Wd), np.int16) - 1
        for oi, k in enumerate(picked):
            regs = sorted(objs[k], key=lambda r: -r["area"])
            for rank, r in enumerate(regs):
                col = pal[(start + oi * 2 + (rank % 2)) % len(pal)]
                m = np.zeros((H, Wd), bool); m[r["sl"]] = r["m"]
                m = ndi.binary_dilation(m, iterations=2) & (lum > 90)
                m = _ragged(m, rng)
                _paint(out, W, m, col, tex, speck)
        if K is not None and answers > 0:
            red = np.clip((K[..., 0] - np.maximum(K[..., 1], K[..., 2])) / 150.0, 0, 1)
            red[:int(0.08 * H)] = 0
            marks = red > 0.25
            dil = ndi.binary_dilation(marks, iterations=14)
            alab, an = ndi.label(dil)
            items = []
            for i, sl in enumerate(ndi.find_objects(alab), start=1):
                if sl is None: continue
                if int((marks[sl] & (alab[sl] == i)).sum()) < 25: continue
                items.append(((sl[0].start + sl[0].stop) / 2, (sl[1].start + sl[1].stop) / 2, sl))
            items = _order(items)
            nk = max(1, int(round(answers * len(items)))) if items else 0
            graphite = np.array([78, 82, 92], np.float32)
            for (_, _, sl) in items[:nk]:
                y0, y1 = max(0, sl[0].start - 6), min(H, sl[0].stop + 6); x0, x1 = max(0, sl[1].start - 6), min(Wd, sl[1].stop + 6)
                al = Image.fromarray((red[y0:y1, x0:x1] * 255).astype(np.uint8))
                al = al.rotate(float(rng.uniform(-3, 3)), resample=Image.BICUBIC).filter(ImageFilter.GaussianBlur(0.7))
                a = np.asarray(al, np.float32)[..., None] / 255 * 0.88
                dx, dy = int(rng.integers(-2, 3)), int(rng.integers(-2, 3))
                ys0, xs0 = y0 + dy, x0 + dx
                if ys0 < 0 or xs0 < 0 or ys0 + a.shape[0] > H or xs0 + a.shape[1] > Wd: continue
                reg = out[ys0:ys0 + a.shape[0], xs0:xs0 + a.shape[1]]
                gr = graphite * (0.9 + 0.2 * speck[ys0:ys0 + a.shape[0], xs0:xs0 + a.shape[1], None])
                out[ys0:ys0 + a.shape[0], xs0:xs0 + a.shape[1]] = reg * (1 - a) + gr * a
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGB")


def colour_potential(page, key=None, kind=None):
    """How many separate pictures on this page the colouriser could fill (cheap, quarter-resolution). 0 = nothing to colour."""
    if kind == "color_by_code" and key: return 4
    im = Image.open(page).convert("L"); im = im.resize((im.width // 4, im.height // 4), Image.BILINEAR)
    a = np.asarray(im, np.float32); H, Wd = a.shape
    lab, n = ndi.label(a > 235)
    border = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])).tolist())
    cnt = 0
    for i, sl in enumerate(ndi.find_objects(lab), start=1):
        if sl is None or i in border: continue
        bh, bw = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        area = int((lab[sl] == i).sum()); cy = sl[0].start + bh / 2
        if area < 56 or area > 7500 or not (0.14 * H <= cy <= 0.95 * H): continue
        if area / float(bh * bw) > 0.84 and min(bh, bw) > 4: continue
        if max(bh / bw, bw / bh) > 4.5: continue
        cnt += 1
    return cnt
