"""Desk-photo library for the bold cover: real top-down flat-lay classroom desks (honey oak, props only at the edges).

The photos in shared/scenes/cover-desks/ were generated once by tools/scripts/gen_cover_desks.py (the repo's own image
lane, no stock photos, no third-party imagery): big-NN.jpg (4:5) for the large panel, small-NN.jpg (1:1) for the two
small panels, and manifest.json (kind, tags of what each photo shows).

  pick(slug)                       -> (big, small_a, small_b) names, deterministic per product slug, no repeated hero prop
  panel(name, w, h)                -> the photo cover-cropped to the panel size (RGB)
  prop_mask(img)                   -> boolean mask (low-res) of everything on the desk that is not bare wood (props + shadows)
  place_rect(img, pw, ph, ...)     -> (x, y, pw, ph) of the page: nearest to the centre where the page + a shadow pad
                                      touches no prop; shrinks the page a little if it cannot fit (never below min_scale)
"""
from __future__ import annotations
import hashlib, json, os
from pathlib import Path
import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("OAK_ROOT") or HERE.parents[1]).resolve()
LIB_CANDIDATES = (ROOT / "shared/scenes/cover-desks", HERE.parents[1] / "shared/scenes/cover-desks",
                  Path("/opt/tpt/TPT/shared/scenes/cover-desks"))
LOW = 160                                   # analysis width (px)

def lib_dir():
    for d in LIB_CANDIDATES:
        if (d / "manifest.json").is_file(): return d
    return None

def manifest():
    d = lib_dir()
    return json.loads((d / "manifest.json").read_text(encoding="utf-8")) if d else {}

def names(kind):
    return sorted(n for n, v in manifest().items() if v.get("kind") == kind)

def pick(slug):
    """(big, small_a, small_b). Deterministic from the slug; the small photos never repeat the big one's hero prop
    (or each other's) when the library has a choice."""
    HERO = {"apple", "plant", "mug", "ruler"}                      # the eye-catching props: never twice on one cover
    big, small = names("big"), names("small")
    if not big or len(small) < 2: return None
    M = manifest()
    h = int(hashlib.sha1(("desk:" + slug).encode()).hexdigest(), 16)
    b = big[h % len(big)]; used = set(M[b].get("tags", [])) & HERO
    order = [small[(h // 7 + i) % len(small)] for i in range(len(small))]
    chosen = []
    for strict in (True, False):
        for s in order:
            if s in chosen: continue
            t = set(M[s].get("tags", [])) & HERO
            if strict and (t & used): continue
            chosen.append(s); used |= t
            if len(chosen) == 2: break
        if len(chosen) == 2: break
    return b, chosen[0], chosen[1]

def photo(name):
    return Image.open(lib_dir() / (name + ".jpg")).convert("RGB")

def panel(name, w, h):
    """Scale-to-cover then centre-crop, so the props stay where the photo put them (edges)."""
    im = photo(name); s = max(w / im.width, h / im.height)
    im = im.resize((max(w, round(im.width * s)), max(h, round(im.height * s))), Image.LANCZOS)
    x = (im.width - w) // 2; y = (im.height - h) // 2
    im = im.crop((x, y, x + w, y + h))
    # a touch lighter and calmer so every pick reads as the same light honey oak
    return ImageEnhance.Color(ImageEnhance.Brightness(im).enhance(1.05)).enhance(0.92)

def prop_mask(img, thresh=26.0, lum_drop=20.0):
    """True where the desk is NOT bare wood: a prop, or the shadow it casts. Colour distance (opponent channels) from the
    photo's own median wood, plus a luminance drop for shadows; both on a blurred low-res copy so oak grain never trips it."""
    w = LOW; h = max(8, round(img.height * w / img.width))
    sm = img.convert("RGB").resize((w, h), Image.BILINEAR).filter(ImageFilter.GaussianBlur(1.1))
    a = np.asarray(sm, np.float32)
    med = np.median(a.reshape(-1, 3), axis=0)
    def opp(x):
        r, g, b = x[..., 0], x[..., 1], x[..., 2]
        return np.stack([r - g, g - b, (r + g + b) / 3.0], -1)
    d = opp(a) - opp(med[None, None, :])
    colour = np.sqrt(d[..., 0] ** 2 + d[..., 1] ** 2) * 1.6
    lum = (a.mean(-1) - med.mean())
    m = (colour > thresh) | (lum < -lum_drop) | (lum > 38)
    return m

def _integral(m):
    return np.pad(np.cumsum(np.cumsum(m.astype(np.int32), 0), 1), ((1, 1), (1, 0)))[:-1] if False else \
        np.pad(np.cumsum(np.cumsum(m.astype(np.int32), 0), 1), ((1, 0), (1, 0)))

def place_rect(img, pw, ph, pad_frac=0.035, min_scale=0.78, steps=14):
    """Where the page goes on this photo. (x, y, w, h) in img pixels: the position nearest the centre at which the page
    plus a shadow pad overlaps no prop mask pixel; if none exists the page is shrunk step by step (min_scale of asked)."""
    W, H = img.size
    m = prop_mask(img); mh, mw = m.shape; sx = mw / W; sy = mh / H
    # grow the mask a touch so a page edge never kisses a prop
    grow = Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(3))
    m = np.asarray(grow) > 0
    I = _integral(m)
    def free(x0, y0, x1, y1):
        x0 = max(0, int(np.floor(x0 * sx))); y0 = max(0, int(np.floor(y0 * sy)))
        x1 = min(mw, int(np.ceil(x1 * sx))); y1 = min(mh, int(np.ceil(y1 * sy)))
        return I[y1, x1] - I[y0, x1] - I[y1, x0] + I[y0, x0] == 0
    cx, cy = W / 2, H / 2
    for k in range(steps + 1):
        s = 1.0 - (1.0 - min_scale) * k / steps
        w, h = pw * s, ph * s; pad = pad_frac * min(W, H)
        best = None
        for gy in np.linspace(-0.12, 0.12, 25):
            for gx in np.linspace(-0.12, 0.12, 25):
                x = cx + gx * W - w / 2; y = cy + gy * H - h / 2
                if x - pad < 0 or y - pad < 0 or x + w + pad > W or y + h + pad > H: continue
                if not free(x - pad, y - pad, x + w + pad, y + h + pad): continue
                dist = (gx * W) ** 2 + (gy * H) ** 2
                if best is None or dist < best[0]: best = (dist, x, y)
        if best: return int(round(best[1])), int(round(best[2])), int(round(w)), int(round(h))
    return None
