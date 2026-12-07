"""Oak & Wonder BOLD cover (3-up, v3): seasonal band, a crayon-coloured hero page, themed props, a corner sticker.

An extra cover style next to the default coral one (marketing_coral is untouched). Layout: thin charcoal frame, title band,
subtitle pill, lime hairline + gutters, a ~60% left panel with ONE large page and two smaller pages stacked on the right, all
lying on light honey oak, then a split footer (white "OAK & WONDER STUDIO" | charcoal "<GRADE> \u2022 <N> PAGES").

  tools/ow marketing_bold build/<slug>                 # -> build/<slug>/marketing-bold/cover-bold.png (+ -820, _bold.json)
  tools/ow marketing_bold build/<slug> --check         # print the derived spec (season, badge, pages), write nothing
  tools/ow marketing_bold build/<slug> --out /tmp/x --size 2000
  tools/ow thumbs build/<slug> --style bold            # same renderer, through the thumbs CLI

Automatic and data-driven (nothing is edited per product):
  title / grade / page count      content.json + meta.json (same words as the coral cover)
  season -> band colour, pill, props, band doodles      tools/config/cover_seasons.json, picked from the product's own text
  the three pages                 the packet's most striking worksheet pages (hi/p-NN.png), best one goes big
  hero page colouring             cover_color.py: colour-by-code pages get the answer key's real fill colours on some regions;
                                  other pages get crayon-filled pictures + pencil answers copied from the answer key
  corner sticker                  ANSWER KEYS INCLUDED / COLOR BY CODE / N ACTIVITIES, whichever the data supports first
  props                           shared/scenes/props/cover/*.png (tools/ow cover_props), crayons + pencil drawn in code
Text auto-fits; FitError is raised rather than overflow. Deterministic per product (seeded by its slug).
Wood: shared/scenes/textures/oak-light.jpg (the studio's generated bare-desk photo). Font: Fredoka (OFL).
"""
from __future__ import annotations
import argparse, json, math, os, re, sys, zlib
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageChops, ImageEnhance

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("OAK_ROOT") or HERE.parents[1]).resolve()
SIZE = 2000
K = SIZE / 1600.0                         # coral is designed at 1600; its metrics below are x K

CHAR = (40, 40, 40); WHITE = (255, 255, 255); CREAM_PAPER = (252, 250, 244)
FRAMEW = int(round(6 * K)); MX = int(60 * K); FH = int(120 * K); GUTTER = 10
TRACK = -0.02; WIDTH = 85; LH = 0.92

class FitError(Exception):
    pass

# ---------------------------------------------------------------- config / season
def _hex(h):
    h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))

def load_config():
    for base in (ROOT, HERE.parents[1], Path("/opt/tpt/TPT")):
        p = base / "tools" / "config" / "cover_seasons.json"
        if p.is_file(): return json.loads(p.read_text(encoding="utf-8"))
    raise FileNotFoundError("tools/config/cover_seasons.json not found")

def pick_season(C, slug, cfg):
    """The season whose keywords hit the product's own text most; ties -> config order; none -> 'default'."""
    blob = " ".join(str(x) for x in [C.get("term"), C.get("theme"), C.get("title"), slug, " ".join(C.get("decor_art") or [])]).lower().replace("-", " ")
    best, best_n = None, 0
    for name in cfg.get("season_order") or list(cfg["seasons"]):
        n = sum(len(re.findall(r"\b%s\b" % re.escape(k.replace("-", " ").lower()), blob)) for k in cfg["seasons"][name]["keywords"])
        if n > best_n: best, best_n = name, n
    return best or "default"

def lum_rel(rgb):
    def f(c):
        c /= 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (f(v) for v in rgb); return 0.2126 * r + 0.7152 * g + 0.0722 * b

def contrast(a, b):
    la, lb = lum_rel(a), lum_rel(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)

def palette_for(season, cfg):
    s = dict(cfg["default"]); s.update(cfg["seasons"].get(season, {}))
    band, deep = _hex(s["band"]), _hex(s["deep"])
    pill, ptxt = _hex(s["pill"]), _hex(s["pill_text"])
    if contrast(pill, band) < 1.8: pill, ptxt = WHITE, deep           # pill must stand off the band
    title = _hex(s["title"]) if s.get("title") else (WHITE if contrast(WHITE, band) >= 2.3 else (38, 24, 18))
    return {"season": season, "band": band, "deep": deep, "pill": pill, "pill_text": ptxt, "title": title,
            "props": list(s.get("props") or []), "accents": list(s.get("accents") or []),
            "crayons": [_hex(c) for c in cfg.get("crayon_colors", [])]}

# ---------------------------------------------------------------- fonts / text
def _font_file():
    for d in (HERE / "fonts", ROOT / "tools" / "oakwonder" / "fonts", Path("/opt/tpt/TPT/tools/oakwonder/fonts")):
        p = d / "Fredoka-VariableFont_wdth,wght.ttf"
        if p.is_file(): return p
    raise FileNotFoundError("Fredoka font not found in tools/oakwonder/fonts")

def FF(size, weight=700, width=100):
    f = ImageFont.truetype(str(_font_file()), max(1, int(size)))
    try:
        ax = f.get_variation_axes()
        f.set_variation_by_axes([weight if "eight" in str(a.get("name")) else width for a in ax])
    except Exception:
        pass
    return f

def tw(t, f): return sum(f.getlength(ch) for ch in t) + TRACK * f.size * (len(t) - 1)

def fit_title(lines, maxw, maxh, floor=60):
    s = int(330 * K)
    while s >= floor:
        f = FF(s, 700, WIDTH); cap = f.getbbox("H")[3] - f.getbbox("H")[1]
        if max(tw(l, f) for l in lines) <= maxw and cap + (len(lines) - 1) * s * LH <= maxh: return f
        s -= 2
    raise FitError("title does not fit: %r" % (lines,))

def fitw(t, maxw, s, w=700, floor=16):
    while s >= floor:
        f = FF(s, w)
        if f.getlength(t) <= maxw: return f
        s -= 1
    raise FitError("text does not fit: %r in %d" % (t, maxw))

def spaced(d, xy, t, f, fill, sp, anchor):
    width = sum(f.getlength(c) for c in t) + sp * (len(t) - 1); x, y = xy
    x = x if anchor == "l" else x - width
    for c in t:
        d.text((x, y), c, font=f, fill=fill, anchor="lm"); x += f.getlength(c) + sp

# ---------------------------------------------------------------- derive
GENERIC = ("activities", "activity", "packet", "set", "pack", "unit", "bundle", "worksheets", "printables")
DROP = ("and", "the", "a", "of", "no", "prep", "preschool", "prek", "pre-k", "kindergarten", "grade", "1st", "2nd", "3rd", "k")

def _theme_words(C):
    raw = (C.get("term") or C.get("theme") or "").split("/")[0].split(",")[0].strip()
    words = [w for w in raw.split() if w.lower() not in DROP]
    while len(words) > 1 and words[-1].lower() in GENERIC: words.pop()
    return [w.upper() for w in words[:4]] or [str(C.get("slug") or "ACTIVITIES").split("-")[0].upper()]

def cover_title(C):
    """Two lines: "DECEMBER MORNING WORK|ACTIVITIES" like the coral cover; a long theme that already names the product is split instead."""
    words = [w for w in _theme_words(C) if w not in ("ACTIVITIES", "ACTIVITY")]
    if len(words) <= 2 or (len(words) == 3 and len(" ".join(words)) <= 22):
        return " ".join(words) + "|ACTIVITIES"
    cut = min(range(1, len(words)), key=lambda i: abs(len(" ".join(words[:i])) - len(" ".join(words[i:]))))
    return " ".join(words[:cut]) + "|" + " ".join(words[cut:])

def grade_short(C):
    g = str((C.get("grade") or (C.get("grades") or ["K"])[0])).strip().upper().replace(".", "")
    return {"KINDERGARTEN": "K", "PRE-K": "PREK", "PRESCHOOL": "PREK"}.get(g, g)

ART_TYPES = {"color_by_code", "dot_to_dot", "addition_pictures", "count_and_write", "ten_frames", "picture_graph"}
TEXTY = {"reading_comprehension", "list_writing", "fill_in_the_blank", "trace_sentences", "sequence_123"}

def page_score(path, typ):
    im = Image.open(path).convert("L"); im.thumbnail((170, 220))
    a = np.asarray(im, dtype=np.float32) / 255.0; h = a.shape[0]
    body = a[int(h * 0.14):int(h * 0.94), int(a.shape[1] * 0.04):int(a.shape[1] * 0.96)]
    cov = float((body < 0.78).mean())
    score = max(0.0, 1.0 - abs(cov - 0.15) / 0.15)
    mid = body[int(body.shape[0] * 0.25):int(body.shape[0] * 0.8)]
    score += 0.35 * min(1.0, float((mid < 0.5).mean()) / 0.10)
    if typ in ART_TYPES: score += 0.35
    if typ == "color_by_code": score += 0.3                       # the hero page should be one we can colour in
    if typ in TEXTY: score -= 0.5
    return score

def pick_pages(base, toc, acts, n=3, keymap=None):
    """Most striking pages (ink balance + art + something the colouriser can fill), one per activity type, best first."""
    from . import cover_color as CC
    def pot(p, a):
        kp = (keymap or {}).get(p); kf = base / "hi" / ("p-%02d.png" % kp) if kp else None
        try: c = CC.colour_potential(base / "hi" / ("p-%02d.png" % p), kf, a.get("type"))
        except Exception: c = 0
        return 0.45 * min(1.0, c / 4.0)
    ranked = sorted(((page_score(base / "hi" / ("p-%02d.png" % p), a.get("type")) + pot(p, a), -i, p, a.get("type"))
                     for i, (p, a) in enumerate(zip(toc, acts))), reverse=True)
    out, types = [], set()
    for s, _, p, t in ranked:
        if len(out) < n and t not in types: out.append(p); types.add(t)
    for s, _, p, t in ranked:
        if len(out) < n and p not in out: out.append(p)
    return out

def badge_lines(keys, n_act, acts, cfg):
    """One real selling point, first one the data supports (order from config 'badge_priority')."""
    types = {a.get("type") for a in acts}
    for k in cfg.get("badge_priority", ["answer_keys", "color_by_code", "activities"]):
        if k == "answer_keys" and keys and keys >= 0.8 * n_act: return [("ANSWER", 1.0), ("KEYS", 1.3), ("INCLUDED", 0.78)], k
        if k == "color_by_code" and "color_by_code" in types: return [("COLOR", 1.0), ("BY", 0.8), ("CODE", 1.3)], k
        if k == "activities": return [(str(n_act), 2.2), ("ACTIVITIES", 0.62)], k
    return [(str(n_act), 2.2), ("ACTIVITIES", 0.62)], "activities"

def derive(build):
    b = Path(build); cfg = load_config()
    C = json.loads((b / "content.json").read_text(encoding="utf-8"))
    M = json.loads((b / "meta.json").read_text(encoding="utf-8"))
    acts = C.get("activities") or []
    if not acts: raise SystemExit("content.json has no activities")
    NP = int(M.get("NP") or 0); toc = [int(r[0]) for r in M["TOC"]]
    missing = [p for p in toc if not (b / "hi" / ("p-%02d.png" % p)).is_file()]
    if missing: raise SystemExit("missing page renders for pages %s" % missing[:5])
    keymap = {int(k): int(v) for k, v in (M.get("KEYMAP") or {}).items()}
    g = grade_short(C); pages = pick_pages(b, toc, acts, keymap=keymap)
    slug = C.get("slug") or b.name; season = pick_season(C, slug, cfg)
    by_page = {p: a for p, a in zip(toc, acts)}
    info = []
    for p in pages:
        a = by_page[p]; kp = keymap.get(p); kf = b / "hi" / ("p-%02d.png" % kp) if kp else None
        info.append({"page": p, "type": a.get("type"), "path": str(b / "hi" / ("p-%02d.png" % p)),
                     "key": str(kf) if kf and kf.is_file() else None})
    bl, why = badge_lines(len(keymap), int(M.get("activities") or len(acts)), acts, cfg)
    pal = palette_for(season, cfg)
    return {"slug": slug, "title": cover_title(C), "sub": "NO PREP %s PACKET" % g,
            "footer_right": "%s \u2022 %d PAGES" % (g, NP), "grade": g, "pages": NP,
            "season": season, "props": pal["props"], "accents": pal["accents"],
            "band": "#%02X%02X%02X" % pal["band"], "badge": [t for t, _ in bl], "badge_reason": why,
            "page_info": info, "show_page_numbers": pages, "show_pages": [i["path"] for i in info],
            "_badge_lines": bl}

# ---------------------------------------------------------------- wood
def _texture():
    for p in (ROOT / "shared/scenes/textures/oak-light.jpg", HERE.parents[1] / "shared/scenes/textures/oak-light.jpg",
              Path("/opt/tpt/TPT/shared/scenes/textures/oak-light.jpg"), ROOT / "shared/scenes/packs/desk-bare/hero.png"):
        if p.is_file(): return Image.open(p).convert("RGB")
    return None

def _noise(w, h, sx, sy, rng):
    small = rng.random((max(2, h // sy + 2), max(2, w // sx + 2))).astype(np.float32)
    return np.asarray(Image.fromarray((small * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC), dtype=np.float32) / 255.0

def procedural_wood(w, h, seed=1):
    """Fallback only (texture file missing)."""
    rng = np.random.default_rng(seed)
    yy = np.arange(h, dtype=np.float32)[:, None] * np.ones((1, w), np.float32)
    g = 0.5 * _noise(w, h, 420, 14, rng) + 0.3 * _noise(w, h, 160, 6, rng) + 0.2 * _noise(w, h, 60, 3, rng)
    rings = 0.5 + 0.5 * np.sin(yy * 0.055 + g * 16 + _noise(w, h, 700, 90, rng) * 9)
    tone = 0.45 * g + 0.30 * rings + 0.25 * _noise(w, h, 900, 200, rng)
    light, dark = np.array([236, 200, 150], np.float32), np.array([190, 142, 92], np.float32)
    return Image.fromarray(np.clip(dark + (light - dark) * tone[..., None], 0, 255).astype(np.uint8), "RGB")

CROPS = {"left": (80, 330, False), "top": (1480, 40, True), "bottom": (1380, 1060, False)}
LIGHTEN = (1.22, 0.74, 0.10)              # brightness, saturation, blend toward pale honey

def wood_panel(name, w, h):
    tex = _texture()
    if tex is None or tex.width < w or tex.height < h:
        return procedural_wood(w, h, seed={"left": 11, "top": 22, "bottom": 33}[name])
    x, y, flip = CROPS[name]
    x = min(x, tex.width - w); y = min(y, tex.height - h)
    im = tex.crop((x, y, x + w, y + h))
    if flip: im = im.transpose(Image.FLIP_LEFT_RIGHT)
    im = ImageEnhance.Color(ImageEnhance.Brightness(im).enhance(LIGHTEN[0])).enhance(LIGHTEN[1])
    return Image.blend(im, Image.new("RGB", im.size, (238, 212, 168)), LIGHTEN[2])

# ---------------------------------------------------------------- sprites: props, crayons, pencil
def _props_dir():
    for base in (ROOT, HERE.parents[1], Path("/opt/tpt/TPT")):
        d = base / "shared" / "scenes" / "props" / "cover"
        if d.is_dir(): return d
    return None

def load_prop(name):
    d = _props_dir()
    p = d / (name + ".png") if d else None
    return Image.open(p).convert("RGBA") if p and p.is_file() else None

def drawn_crayon(color, length=420, thick=62):
    s = 3; L, T = length * s, thick * s; im = Image.new("RGBA", (L + 8 * s, T + 8 * s), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    o = 4 * s; dark = tuple(int(c * 0.72) for c in color); light = tuple(min(255, int(c * 1.18 + 14)) for c in color)
    d.rounded_rectangle([o + 0.26 * L, o, o + L, o + T], radius=T * 0.18, fill=color)
    d.rectangle([o + 0.30 * L, o + T * 0.16, o + L - T * 0.2, o + T * 0.30], fill=light)
    d.rectangle([o + 0.36 * L, o, o + 0.40 * L, o + T], fill=dark); d.rectangle([o + 0.88 * L, o, o + 0.92 * L, o + T], fill=dark)
    d.polygon([(o, o + T / 2), (o + 0.26 * L, o + T * 0.04), (o + 0.26 * L, o + T * 0.96)], fill=color)
    d.polygon([(o, o + T / 2), (o + 0.075 * L, o + T * 0.36), (o + 0.075 * L, o + T * 0.64)], fill=dark)
    return im.resize((im.width // s, im.height // s), Image.LANCZOS)

def drawn_pencil(color, length=520, thick=50):
    s = 3; L, T = length * s, thick * s; im = Image.new("RGBA", (L + 8 * s, T + 8 * s), (0, 0, 0, 0)); d = ImageDraw.Draw(im); o = 4 * s
    d.rectangle([o + 0.17 * L, o, o + 0.90 * L, o + T], fill=color)
    d.rectangle([o + 0.17 * L, o + T * 0.40, o + 0.90 * L, o + T * 0.58], fill=tuple(min(255, int(c * 1.2 + 16)) for c in color))
    d.rectangle([o + 0.90 * L, o, o + 0.955 * L, o + T], fill=(190, 190, 198)); d.rectangle([o + 0.955 * L, o + T * 0.04, o + L, o + T * 0.96], fill=(236, 134, 154))
    d.polygon([(o, o + T / 2), (o + 0.17 * L, o), (o + 0.17 * L, o + T)], fill=(240, 208, 162)); d.polygon([(o, o + T / 2), (o + 0.05 * L, o + T * 0.40), (o + 0.05 * L, o + T * 0.60)], fill=CHAR)
    return im.resize((im.width // s, im.height // s), Image.LANCZOS)

def _fit_side(im, side):
    sc = side / max(im.size); return im.resize((max(1, int(im.width * sc)), max(1, int(im.height * sc))), Image.LANCZOS)

def _shadow_paste(panel, spr, pos, blur=10, off=(8, 14), op=0.45):
    a = spr.getchannel("A"); sh = Image.new("L", panel.size, 0); sh.paste(a, (pos[0] + off[0], pos[1] + off[1]))
    sh = sh.filter(ImageFilter.GaussianBlur(blur)).point(lambda v: int(v * op))
    panel.paste(Image.new("RGB", panel.size, (70, 42, 16)), (0, 0), sh)
    panel.paste(spr.convert("RGB"), pos, a)

def scatter_props(panel, sprites, page_mask, rng, avoid=None, tuck=0.22, scale=8, min_vis=None):
    """Place sprites near the panel edges: mostly clear of the page (they may tuck under its edge), never over each other.
    Drawn BEFORE the page, so whatever overlaps the paper is simply underneath it. page_mask: L image, 255 on the page."""
    pw, ph = panel.size; d = scale
    occ = np.asarray(page_mask.resize((pw // d + 1, ph // d + 1), Image.BILINEAR), np.float32) / 255.0
    if avoid is not None: occ = np.maximum(occ, np.asarray(avoid.resize((pw // d + 1, ph // d + 1), Image.BILINEAR), np.float32) / 255.0)
    placed = []
    for si, spr in enumerate(sprites):
        need = (min_vis[si] if min_vis else 0.97)
        a = np.asarray(spr.getchannel("A").resize((max(1, spr.width // d), max(1, spr.height // d)), Image.BILINEAR), np.float32) / 255.0
        sh_, sw_ = a.shape; best = None
        rad = max(spr.size) / 2
        for relax in (tuck, 0.5):
            for cy in range(0, ph + 1, 3 * d):
                for cx in range(0, pw + 1, 3 * d):
                    x0, y0 = int(cx / d - sw_ / 2), int(cy / d - sh_ / 2)
                    xa, ya, xb, yb = max(0, x0), max(0, y0), min(occ.shape[1], x0 + sw_), min(occ.shape[0], y0 + sh_)
                    if xb <= xa or yb <= ya: continue
                    sub = a[ya - y0:yb - y0, xa - x0:xb - x0]
                    vis = sub.sum() / (a.sum() + 1e-6)
                    if vis < need: continue
                    ov = float((sub * occ[ya:yb, xa:xb]).sum() / (a.sum() + 1e-6))
                    if ov > relax: continue
                    if any(math.hypot(cx - px, cy - py) < 0.62 * (rad + pr) for px, py, pr in placed): continue
                    edge = min(cx, pw - cx, cy, ph - cy)
                    near = min([math.hypot(cx - px, cy - py) for px, py, _ in placed] or [600])
                    score = edge + 260 * ov + rng.uniform(0, 70) - 0.25 * min(near, 600)
                    if best is None or score < best[0]: best = (score, cx, cy)
            if best: break
        if best:
            _, cx, cy = best; pos = (int(cx - spr.width / 2), int(cy - spr.height / 2))
            _shadow_paste(panel, spr, pos, blur=max(6, int(rad / 18)), off=(int(rad / 22) + 3, int(rad / 14) + 4))
            placed.append((cx, cy, rad))
    return panel

def rot_sprite(spr, angle):
    return spr.rotate(angle, resample=Image.BICUBIC, expand=True)

# ---------------------------------------------------------------- page on the desk
def place_flat(panel, page_img, height_frac, angle=0.0, dy=0, draw=True):
    """One real page, cream paper, soft shadow, slight tilt. Returns (panel, page_mask L, ink_mask L) in panel coordinates."""
    pw, ph = panel.size
    pg = page_img.convert("RGB")
    h = int(ph * height_frac); w = int(pg.width * h / pg.height)
    if w > pw * 0.9: w = int(pw * 0.9); h = int(pg.height * w / pg.width)
    pg = pg.resize((w, h), Image.LANCZOS)
    pg = ImageChops.multiply(pg, Image.new("RGB", pg.size, CREAM_PAPER))
    ImageDraw.Draw(pg).rectangle([0, 0, w - 1, h - 1], outline=(214, 208, 196), width=1)
    rgba = pg.convert("RGBA"); ink = pg.convert("L").point(lambda v: 255 if v < 150 else 0)
    if angle:
        rgba = rgba.rotate(angle, resample=Image.BICUBIC, expand=True); ink = ink.rotate(angle, resample=Image.BICUBIC, expand=True)
    x0 = (pw - rgba.width) // 2; y0 = (ph - rgba.height) // 2 + dy
    mask = Image.new("L", panel.size, 0); mask.paste(rgba.getchannel("A") if angle else Image.new("L", rgba.size, 255), (x0, y0))
    inkm = Image.new("L", panel.size, 0); inkm.paste(ink, (x0, y0))
    if draw:
        a = rgba.getchannel("A") if angle else None
        sh = Image.new("L", panel.size, 0)
        sh.paste(a if a is not None else Image.new("L", rgba.size, 150), (x0 + 4, y0 + 10)) if a is None else sh.paste(a.point(lambda v: int(v * 0.6)), (x0 + 4, y0 + 10))
        sh = sh.filter(ImageFilter.GaussianBlur(max(10, w // 40)))
        panel.paste(Image.new("RGB", panel.size, (70, 42, 16)), (0, 0), sh.point(lambda v: int(v * 0.55)))
        tight = Image.new("L", panel.size, 0); tight.paste(a.point(lambda v: int(v * 0.5)) if a is not None else Image.new("L", rgba.size, 120), (x0 + 1, y0 + 2))
        panel.paste(Image.new("RGB", panel.size, (70, 42, 16)), (0, 0), tight.filter(ImageFilter.GaussianBlur(2.5)).point(lambda v: int(v * 0.5)))
        panel.paste(rgba.convert("RGB"), (x0, y0), a)
    return panel, mask, inkm

# ---------------------------------------------------------------- sticker badge
def starburst(R, points=22, inner=0.90):
    pts = []
    for i in range(points * 2):
        ang = math.pi * i / points - math.pi / 2; r = R if i % 2 == 0 else R * inner
        pts.append((R + r * math.cos(ang), R + r * math.sin(ang)))
    return pts

def make_badge(lines, R, pal):
    """Starburst sticker, pill-coloured with band-deep text; text auto-fitted inside the inner ring."""
    s = 3; N = int(2 * R * s) + 24; im = Image.new("RGBA", (N, N), (0, 0, 0, 0)); d = ImageDraw.Draw(im); Rs = R * s; c = N / 2
    off = (N - 2 * Rs) / 2
    d.polygon([(x + off, y + off) for x, y in starburst(Rs)], fill=pal["pill"])
    rin = Rs * 0.80
    d.ellipse([c - rin, c - rin, c + rin, c + rin], outline=pal["deep"], width=int(6 * s * R / 130))
    rt = rin * 0.86
    size = int(rt * 0.9)
    while size > 12:
        fonts = [FF(size * sc, 700, 90) for _, sc in lines]
        hs = [f.getbbox("H")[3] - f.getbbox("H")[1] for f in fonts]; gap = size * 0.16
        total = sum(hs) + gap * (len(lines) - 1); y = -total / 2; ok = total <= 1.5 * rt
        for (t, _), f, hh in zip(lines, fonts, hs):
            yc = y + hh / 2; chord = 2 * math.sqrt(max(0, rt * rt - (abs(yc) + hh / 2) ** 2)) * 0.97
            if f.getlength(t) > chord: ok = False
            y += hh + gap
        if ok: break
        size -= 3
    else:
        raise FitError("badge text does not fit: %r" % (lines,))
    y = c - total / 2
    for (t, _), f, hh in zip(lines, fonts, hs):
        d.text((c, y - f.getbbox("H")[1]), t, font=f, fill=pal["deep"], anchor="ma"); y += hh + gap
    im = im.resize((N // s, N // s), Image.LANCZOS)
    return im.rotate(-9, resample=Image.BICUBIC, expand=True)

def place_badge(panel, badge_fn, R0, ink_mask, margin=14):
    """Top-right of the panel, as large as fits without touching any page ink (ink dilated by ~14 px)."""
    pw, ph = panel.size; d = 4
    ink = ink_mask.resize((pw // d + 1, ph // d + 1), Image.BILINEAR).filter(ImageFilter.MaxFilter(7))
    ink = np.asarray(ink) > 40
    R = R0
    while R >= 70:
        r = int(R * 1.03)
        ys, xs = np.mgrid[-r // d:r // d + 1, -r // d:r // d + 1]; disc = (xs ** 2 + ys ** 2) <= (r / d) ** 2
        cands = []
        for cy in range(r + margin, min(ph - r, r + margin + 420), 12):
            for cx in range(pw - r - margin, max(r, pw - r - margin - 420), -12):
                cands.append((math.hypot(pw - cx, cy), cx, cy))
        for _, cx, cy in sorted(cands):
            x0, y0 = int(cx / d) - disc.shape[1] // 2, int(cy / d) - disc.shape[0] // 2
            if x0 < 0 or y0 < 0: continue
            sub = ink[y0:y0 + disc.shape[0], x0:x0 + disc.shape[1]]
            if sub.shape != disc.shape or (sub & disc).any(): continue
            spr = badge_fn(R); pos = (int(cx - spr.width / 2), int(cy - spr.height / 2))
            _shadow_paste(panel, spr, pos, blur=9, off=(6, 10), op=0.5)
            return (cx, cy, R)
        R = int(R * 0.93)
    return None

# ---------------------------------------------------------------- band doodles
def doodle(name, side, alpha=0.40):
    """White outline doodle of a prop (its ink lines only), for the band."""
    p = load_prop(name)
    if p is None: return None
    a = np.asarray(p).astype(np.float32); lum = a[..., :3].mean(-1)
    ink = ((a[..., 3] > 200) & (lum < 90)).astype(np.float32)
    out = np.zeros(a.shape, np.float32); out[..., :3] = 255; out[..., 3] = ink * 255 * alpha
    im = Image.fromarray(out.astype(np.uint8), "RGBA"); bb = im.getchannel("A").getbbox()
    return _fit_side(im.crop(bb), side) if bb else None

def scatter_doodles(band_img, names, occupied, rng, n=8, d=6):
    """Spread n doodles over the band, away from the title/pill (occupied mask, dilated) and from each other."""
    if not names: return
    W_, H_ = band_img.size
    occ = np.asarray(occupied.filter(ImageFilter.MaxFilter(2 * 28 + 1)).resize((W_ // d + 1, H_ // d + 1), Image.BILINEAR)) > 30
    taken = []
    for i in range(n):
        spr = doodle(names[i % len(names)], int(rng.integers(110, 190)))
        if spr is None: continue
        spr = spr.rotate(float(rng.uniform(-40, 40)), resample=Image.BICUBIC, expand=True)
        sw, sh = max(1, spr.width // d), max(1, spr.height // d); best = None
        for cy in range(30, H_ - 30, 3 * d):
            for cx in range(30, W_ - 30, 3 * d):
                x0, y0 = int(cx / d - sw / 2), int(cy / d - sh / 2)
                if x0 < 0 or y0 < 0 or x0 + sw > occ.shape[1] or y0 + sh > occ.shape[0]: continue
                if occ[y0:y0 + sh, x0:x0 + sw].any(): continue
                far = min([math.hypot(cx - tx, cy - ty) for tx, ty in taken] or [1e9])
                score = far + rng.uniform(0, 60)
                if far < 200: continue
                if best is None or score > best[0]: best = (score, cx, cy)
        if best:
            _, cx, cy = best; band_img.alpha_composite(spr, (int(cx - spr.width / 2), int(cy - spr.height / 2))); taken.append((cx, cy))

# ---------------------------------------------------------------- compose
def _colourised(info, season_palette, amount, answers, seed):
    from . import cover_color as CC
    pal = ["#%02X%02X%02X" % c for c in season_palette["crayons"]]
    try:
        return CC.colourize(info["path"], info["key"], info["type"], palette=pal, amount=amount, answers=answers, seed=seed)
    except Exception as e:                               # never lose a cover over decoration
        print("colourize skipped (%s): %s" % (info["page"], e), file=sys.stderr)
        return Image.open(info["path"]).convert("RGB")

def render_image(spec):
    W = SIZE; H = SIZE; cfg = load_config(); pal = palette_for(spec["season"], cfg)
    seed = zlib.crc32(spec["slug"].encode()) & 0xffffffff; rng = np.random.default_rng(seed)
    lines = spec["title"].split("|"); HB = int((470 if len(lines) > 1 else 410) * K)
    c = Image.new("RGBA", (W, H), pal["band"]); d = ImageDraw.Draw(c)
    ft = fit_title(lines, W - 2 * MX, HB - int(212 * K))
    fs = fitw(spec["sub"], W - 2 * MX - int(220 * K), int(74 * K)); bs = d.textbbox((0, 0), spec["sub"], font=fs)
    ph = int(40 * K); gap = int(34 * K) + ph // 2
    T = Image.new("RGBA", (W, int(HB * 1.6)), (0, 0, 0, 0)); dt = ImageDraw.Draw(T)
    S = Image.new("RGBA", T.size, (0, 0, 0, 0)); ds = ImageDraw.Draw(S)
    for i, l in enumerate(lines):
        x = W / 2 - tw(l, ft) / 2; y = int(40 * K) + i * ft.size * LH
        for ch in l:
            ds.text((x, y + 7 * K), ch, font=ft, fill=pal["deep"] + (200,)); dt.text((x, y), ch, font=ft, fill=pal["title"])
            x += ft.getlength(ch) + TRACK * ft.size
    S = S.filter(ImageFilter.GaussianBlur(2.2 * K)); S.alpha_composite(T); T = S
    bb = T.getbbox(); T = T.crop((0, bb[1], W, bb[3]))
    th = T.height + gap + (bs[3] - bs[1]) + ph; y = (HB - th) / 2
    sy = y + T.height + gap; pw_ = (bs[2] - bs[0]) + 2 * int(56 * K); pt = sy - ph / 2; hh = (bs[3] - bs[1]) + ph
    # seasonal doodles first (under the title), kept off the title and the pill
    occ = Image.new("L", (W, HB), 0); occ.paste(T.getchannel("A").point(lambda v: 255 if v > 12 else 0), (0, int(y)))
    ImageDraw.Draw(occ).rounded_rectangle([W / 2 - pw_ / 2, pt, W / 2 + pw_ / 2, pt + hh], hh // 2, fill=255)
    ImageDraw.Draw(occ).rectangle([0, 0, W, int(6 * K)], fill=255); ImageDraw.Draw(occ).rectangle([0, HB - int(30 * K), W, HB], fill=255)
    band = c.crop((0, 0, W, HB)); scatter_doodles(band, pal["accents"], occ, rng, n=10); c.paste(band, (0, 0))
    c.alpha_composite(T, (0, int(y))); d = ImageDraw.Draw(c)
    d.rounded_rectangle([W / 2 - pw_ / 2, pt, W / 2 + pw_ / 2, pt + hh], hh // 2, fill=pal["pill"])
    d.text((W / 2 - (bs[0] + bs[2]) / 2, sy - bs[1]), spec["sub"], font=fs, fill=pal["pill_text"])
    # photo area
    top = HB; bot = H - FH
    d.rectangle([0, top, W, bot], fill=(230, 255, 46)); line = 5; y0 = top + line
    lw = int((W - GUTTER) * 0.6); rw = W - lw - GUTTER
    rh1 = (bot - y0 - GUTTER) // 2; rh2 = bot - y0 - GUTTER - rh1
    pinfo = spec["page_info"]; n = len(pinfo)
    big = _colourised(pinfo[0], pal, 0.55, 0.55, seed)
    p2 = _colourised(pinfo[1 % n], pal, 0.30, 0.0, seed + 1); p3 = _colourised(pinfo[2 % n], pal, 0.30, 0.0, seed + 2)
    crayon_cols = pal["crayons"] or [(229, 57, 53), (67, 160, 71), (30, 136, 229)]
    def crayon(i, ln=380, th=56): return drawn_crayon(crayon_cols[i % len(crayon_cols)], ln, th)
    names = list(pal["props"]) or ["star"]
    def prop(i, side):
        p = load_prop(names[i % len(names)]); return _fit_side(p, side) if p is not None else None
    panels = []
    for key, (w_, h_, pg, frac, ang) in {"left": (lw, bot - y0, big, 0.86, -0.8), "top": (rw, rh1, p2, 0.80, 3.0), "bottom": (rw, rh2, p3, 0.80, -2.6)}.items():
        panel = wood_panel(key, w_, h_)
        _, mask, ink = place_flat(panel.copy(), pg, frac, ang, draw=False)
        big_p = key == "left"; sc = 1.0 if big_p else 0.62
        spr = []
        if big_p:
            spr = [(prop(0, 250), 0.97), (crayon(0, 400, 54), 0.6), (prop(1, 215), 0.97)]
        elif key == "top":
            spr = [(drawn_pencil(crayon_cols[2 % len(crayon_cols)], 330, 36), 0.6), (prop(2, 160), 0.97)]
        else:
            spr = [(prop(3, 165), 0.97), (crayon(3, 300, 42), 0.6)]
        spr = [(rot_sprite(s_, float(rng.uniform(-50, 50))), v) for s_, v in spr if s_ is not None]
        scatter_props(panel, [s_ for s_, _ in spr], mask, rng, min_vis=[v for _, v in spr])
        panel, mask, ink = place_flat(panel, pg, frac, ang)
        if big_p:
            bl = spec["_badge_lines"]
            place_badge(panel, lambda R: make_badge(bl, R, pal), 140, ink)
        panels.append(panel)
    left, tp, bp = panels
    c.paste(left, (0, y0)); c.paste(tp, (lw + GUTTER, y0)); c.paste(bp, (lw + GUTTER, y0 + rh1 + GUTTER))
    d = ImageDraw.Draw(c)
    d.rectangle([0, bot, W / 2, H], fill=WHITE); d.rectangle([W / 2, bot, W, H], fill=CHAR); d.rectangle([0, bot - 3, W / 2, bot + 2], fill=CHAR)
    right = spec["footer_right"]; f = fitw(right, W / 2 - 2 * MX, int(50 * K)); fy = bot + FH / 2
    spaced(d, (MX, fy), "OAK & WONDER STUDIO", f, CHAR, 2 * K, "l"); spaced(d, (W - MX, fy), right, f, WHITE, 2 * K, "r")
    d.rectangle([0, 0, W - 1, H - 1], outline=CHAR, width=FRAMEW)
    return c.convert("RGB")

def render(build, out=None, size=SIZE):
    spec = derive(build)
    out = Path(out) if out else Path(build) / "marketing-bold"
    out.mkdir(parents=True, exist_ok=True)
    img = render_image(spec)
    if size != SIZE: img = img.resize((size, size), Image.LANCZOS)
    p = out / "cover-bold.png"; img.save(p, optimize=True)
    img.resize((820, 820), Image.LANCZOS).save(out / "cover-bold-820.png")
    pub = {k: v for k, v in spec.items() if not k.startswith("_")}
    (out / "_bold.json").write_text(json.dumps(pub, indent=1, ensure_ascii=False), encoding="utf-8")
    return [p]

def main(argv=None):
    ap = argparse.ArgumentParser(prog="tools/ow marketing_bold")
    ap.add_argument("build"); ap.add_argument("--out"); ap.add_argument("--size", type=int, default=SIZE)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    if a.check:
        print(json.dumps({k: v for k, v in derive(a.build).items() if not k.startswith("_")}, indent=1, ensure_ascii=False)); return 0
    for p in render(a.build, a.out, a.size): print("wrote", p)
    return 0

if __name__ == "__main__":
    sys.exit(main())
