"""Print pages onto photographed paper.

The default page compositor: one real paper texture, an exact letter rect, dead centre,
ink multiplied in so the paper's own light and grain show through. No page is ever laid on
top of another page - every call starts from a clean background panel.

Geometry is deliberate rather than detected: a detected sheet quad is what produced covers
with squashed, tilted, off-centre pages, so the rect is computed and the paper is sampled
from the middle of a real sheet instead.
"""
from __future__ import annotations

import os

import cv2
import numpy as np
from PIL import Image, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
TEXTURE = os.path.join(REPO, "shared", "scenes", "paper", "paper-texture.png")

LETTER_ASPECT = 1275 / 1651        # w / h
DEFAULTS = {
    "mode": "print",
    "w_frac": 0.38,                # page width as a fraction of the panel width
    "y_off": 0.0,                  # vertical nudge, fraction of panel height
    "shadow": 0.55,                # contact + cast shadow strength
    "gap": 0.045,                  # gap between pages, fraction of panel width
    "cover_scale": 1.56, "desk": "desk-empty", "cover_desk": "", "thumb_scale": 1.0,           # the portrait PDF page 1 shows the interior 30% larger
}

_tex_cache: dict[tuple[str, int, int], Image.Image] = {}


def options(sig: dict | None) -> dict:
    """Placement settings from a signature, clamped to something renderable."""
    o = dict(DEFAULTS)
    raw = ((sig or {}).get("page") or {}) if isinstance(sig, dict) else {}
    if not isinstance(raw, dict):
        return o
    # "overlay" is retired: it pasted our page onto a photographed sheet, which is the
    # page-on-a-page the owner forbids. Any stored signature asking for it renders as print.
    if raw.get("mode") == "print":
        o["mode"] = "print"
    for key, lo, hi in (("w_frac", 0.18, 0.62), ("y_off", -0.20, 0.20),
                        ("shadow", 0.0, 1.0), ("gap", 0.0, 0.08),
                        ("cover_scale", 1.0, 2.10), ("thumb_scale", 1.0, 1.6)):
        v = raw.get(key)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            o[key] = min(hi, max(lo, float(v)))
    for k in ("desk", "cover_desk"):
        if isinstance(raw.get(k), str) and raw[k].strip():
            o[k] = raw[k].strip()
    return o


def paper(size: tuple[int, int]) -> Image.Image:
    """The paper texture at the requested size."""
    key = (TEXTURE, size[0], size[1])
    if key not in _tex_cache:
        with Image.open(TEXTURE) as im:
            _tex_cache[key] = im.convert("RGB").resize(size, Image.LANCZOS)
    return _tex_cache[key]


def _print(pages: list[Image.Image], size: tuple[int, int]) -> Image.Image:
    """Ink multiplied into the paper, at print resolution, then softened to photo quality."""
    t = np.asarray(paper(size)).astype(np.float32)
    out = t.copy()
    for pg in pages:
        art = np.asarray(pg.convert("RGB").resize(size, Image.LANCZOS)).astype(np.float32)
        art = np.maximum(art, 14)                          # print ink is not pure black
        art = np.asarray(Image.fromarray(art.astype(np.uint8))
                         .filter(ImageFilter.GaussianBlur(0.45))).astype(np.float32)
        art += np.random.default_rng(5).normal(0, 3.0, art.shape).astype(np.float32)
        out = out * (np.clip(art, 0, 255) / 255.0)
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))


def rects(panel: tuple[int, int], n: int, cfg: dict) -> list[tuple[int, int, int, int]]:
    """Where each page lands: exact letter rects, centred as a group, optional vertical nudge."""
    W, H = panel
    pad = 3
    frac = (cfg["w_frac"] if n == 1 else cfg["w_frac"] * 0.80) * float(cfg.get("scale", 1.0))
    pw = int(W * frac)
    ph = int(pw / LETTER_ASPECT)
    # an enlarged cover may sit closer to the photo edge (2% margin) so the growth is not
    # silently eaten by the height cap; normal pages keep the roomier 6% margin
    cap = 0.96 if float(cfg.get("scale", 1.0)) > 1.0 else 0.94
    max_h = min(int(H * cap), max(1, H - 2 * pad))
    if ph > max_h:
        ph = max_h
        pw = int(ph * LETTER_ASPECT)
    gap = int(W * cfg["gap"]) if n > 1 else 0
    total = pw * n + gap * (n - 1)
    if total > max(1, W - 2 * pad):
        scale_w = max(1, W - 2 * pad) / max(1, total)
        pw = max(1, int(pw * scale_w))
        ph = max(1, int(pw / LETTER_ASPECT))
        gap = int(gap * scale_w) if n > 1 else 0
        total = pw * n + gap * (n - 1)
    x = max(pad, min(W - total - pad, (W - total) // 2))
    y = max(pad, min(H - ph - pad, (H - ph) // 2 + int(H * cfg["y_off"])))
    out = []
    for _ in range(n):
        out.append((x, y, pw, ph))
        x += pw + gap
    return out


def place(panel: Image.Image, pages: list[Image.Image], cfg: dict | None = None) -> Image.Image:
    """Composite pages onto a clean panel. Never reads a previous composite."""
    cfg = dict(DEFAULTS, **(cfg or {}))
    if not pages:
        return panel
    W, H = panel.size
    boxes = rects((W, H), len(pages), cfg)
    base = np.asarray(panel.convert("RGB")).astype(np.float32)

    mask = np.zeros((H, W), np.float32)
    printed = np.zeros((H, W, 3), np.float32)
    for pg, (x, y, w, h) in zip(pages, boxes):
        page = _print([pg], (w, h))
        arr = np.asarray(page).astype(np.float32)
        pad = 3
        mask[y - pad:y + h + pad, x - pad:x + w + pad] = 1.0
        # replicate the edge outwards so the feathered mask never mixes in black
        printed[y - pad:y + h + pad, x - pad:x + w + pad] = np.pad(
            arr, ((pad, pad), (pad, pad), (0, 0)), mode="edge")

    mask = np.asarray(Image.fromarray((mask * 255).astype(np.uint8))
                      .filter(ImageFilter.GaussianBlur(1.1))).astype(np.float32) / 255.0

    s = float(cfg["shadow"])
    if s > 0:
        sh = np.asarray(Image.fromarray((mask * 255).astype(np.uint8))
                        .filter(ImageFilter.GaussianBlur(2.4))).astype(np.float32) / 255.0
        sh = np.roll(np.roll(sh, 3, axis=0), 2, axis=1) * (0.55 * s)
        wide = np.asarray(Image.fromarray((mask * 255).astype(np.uint8))
                          .filter(ImageFilter.GaussianBlur(26))).astype(np.float32) / 255.0
        wide = np.roll(np.roll(wide, 14, axis=0), 9, axis=1) * (0.30 * s)
        for layer, col in ((wide, (56, 47, 38)), (sh, (44, 37, 30))):
            l3 = np.clip(layer, 0, 1)[:, :, None]
            base = base * (1 - l3) + np.array(col, np.float32) * l3

    m3 = mask[:, :, None]
    out = base * (1 - m3) + printed * m3
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))


def aracraft_desk(sig: dict | None, store: str | None) -> bool:
    # Use the saved preference the running Brand panel already round-trips; no restart needed.
    sig = sig or {}
    return (store == "AraCraft Co" and sig.get("template") == "band-top"
            and sig.get("prefs") == "aracraft-natural-desk-v1")


def natural_desk(panel: Image.Image, pages: list[Image.Image], cfg: dict):
    """Approved AraCraft layout: crop only the bare desk, then light and place the real pages."""
    w, h = panel.size
    dx, dy = round(.07 * w), round(.07 * h)
    desk = panel.crop((dx, dy, w - dx, h - dy)).resize((w, h), Image.Resampling.LANCZOS)
    pair = len(pages) == 2
    placements = rects(desk.size, len(pages), dict(cfg, scale=cfg["thumb_scale"]))
    layers, boxes = [], []
    cast = Image.new("L", desk.size)
    contact = cast.copy()
    for pg, (x, y, pw, ph), angle, nudge in zip(
            pages, placements, (2.5, -2), (-19, 23) if pair else (0,)):
        ink = np.asarray(_print([pg], (pw, ph))).astype(np.float32)
        yy, xx = np.ogrid[:ph, :pw]
        ink *= (1.012 - .029 * yy / ph - .012 * xx / pw)[:, :, None] * np.array([1.005, 1, .991])
        tile = Image.fromarray(np.clip(ink, 0, 255).astype(np.uint8)).convert("RGBA")
        tile = tile.rotate(angle, expand=True, resample=Image.Resampling.BICUBIC)
        x += (pw - tile.width) // 2
        y += (ph - tile.height) // 2 + nudge
        alpha = tile.getchannel("A")
        bounds = alpha.getbbox()
        if bounds is None:
            raise ValueError("AraCraft desk layout has an empty worksheet layer")
        left, top, right, bottom = bounds
        box = (x + left, y + top, right - left, bottom - top)
        bx, by, bw, bh = box
        if bx < 0 or by < 0 or bx + bw > w or by + bh > h or (boxes and boxes[-1][0] + boxes[-1][2] >= bx):
            raise ValueError("AraCraft desk layout would clip or overlap a worksheet")
        boxes.append(box)
        cast.paste(alpha, (x + 13, y + 18))
        contact.paste(alpha, (x + 3, y + 4))
        layers.append((tile, x, y))
    for mask, radius, strength in ((cast, 18, .28), (contact, 2.8, .50)):
        mask = mask.filter(ImageFilter.GaussianBlur(radius)).point(lambda a: round(a * strength))
        desk.paste((64, 44, 32), (0, 0, w, h), mask)
    for tile, x, y in layers:
        desk.paste(tile, (x, y), tile.getchannel("A").filter(ImageFilter.GaussianBlur(.52)))
    return desk, boxes


def has_paper(im: Image.Image) -> bool:
    """True when the photo already shows a sheet of paper.

    Print mode exists for an EMPTY desk. Printing onto a photo that already holds a sheet puts
    one page on top of another, so callers must fall back to overlay when this returns True.
    Detection is a large near-white blob: measured 0.5% on an empty beige desk versus 10-17%
    on photos that hold paper, so a 3% threshold separates them cleanly.
    """
    small = im.convert("RGB").resize((480, 480), Image.BILINEAR)
    a = np.asarray(small).astype(np.int16)
    lum = a.mean(axis=2)
    sat = a.max(axis=2) - a.min(axis=2)
    m = ((lum > 235) & (sat < 12)).astype(np.uint8) * 255
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(m, 8)
    if n < 2:
        return False
    biggest = max(stats[1:, cv2.CC_STAT_AREA])
    # measured: an empty beige desk scores under 1% here, a photo with paper scores 10-17%
    return biggest > 0.03 * 480 * 480


def is_print_mode(sig: dict | None) -> bool:
    return options(sig).get("mode") == "print"
