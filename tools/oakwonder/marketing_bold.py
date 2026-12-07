"""Oak & Wonder BOLD cover (3-up): coral band, lime pill, three flat pages on real honey-oak panels.

Matches the owner's approved cover: thin charcoal frame, vivid orange-red title band (white Fredoka
title, lime pill "NO PREP <GRADE> PACKET"), a lime hairline + lime gutters, a ~60% left panel with ONE large
flat page and two small flat pages stacked on the right, all on clean oak, then a split footer
(white "OAK & WONDER STUDIO" | charcoal "<GRADE> \u2022 <N> PAGES").

  tools/ow marketing_bold build/<slug>                 # -> build/<slug>/marketing-bold/cover-bold.png (+ -820)
  tools/ow marketing_bold build/<slug> --check         # print the derived spec, write nothing
  tools/ow marketing_bold build/<slug> --out /tmp/x --size 2000
  tools/ow thumbs build/<slug> --style bold            # same renderer, through the thumbs CLI

The default coral cover (marketing_coral) is untouched; this is an extra style.

Everything on the cover comes from content.json + meta.json + the packet's own page renders
(build/<slug>/hi/p-NN.png): title from the order's term, grade, real page count, real pages. The three pages
are the packet's most striking worksheet pages (ink-balance score, distinct activity types, never answer keys,
the best one goes big). Text auto-fits; the renderer raises FitError rather than overflow.
Wood: shared/scenes/textures/oak-light.jpg (the studio's own generated bare-desk photo, crops of it per panel).
A few realistic classroom props sit in the wood margins (may tuck under a page edge, never over titles or content); 3-5 items, seeded by the product slug. Photo cutouts from the studio desk-prop photographs, the rest drawn in code. No seasonal colours, no kawaii stickers, no page colouring.
Font: Fredoka (OFL), tools/oakwonder/fonts. Deterministic: same build -> same pixels.
"""
from __future__ import annotations
import argparse, json, os, re, sys, zlib
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageChops, ImageEnhance

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("OAK_ROOT") or HERE.parents[1]).resolve()
SIZE = 2000
K = SIZE / 1600.0                         # coral is designed at 1600; every metric below is coral's x K

BAND = (255, 67, 22)                      # #FF4316
BAND_DEEP = (176, 40, 12)
LIME = (230, 255, 46)                     # #E6FF2E
CHAR = (40, 40, 40)
WHITE = (255, 255, 255)
CREAM_PAPER = (252, 250, 244)
FRAMEW = int(round(6 * K)); MX = int(60 * K); FH = int(120 * K)
GUTTER = 10
TRACK = -0.02; WIDTH = 85; LH = 0.92

class FitError(Exception):
    pass

# ---------------------------------------------------------------- fonts / text
def _font_file():
    for d in (HERE / "fonts", ROOT / "tools" / "oakwonder" / "fonts", Path("/opt/tpt/TPT/tools/oakwonder/fonts")):
        p = d / "Fredoka-VariableFont_wdth,wght.ttf"
        if p.is_file(): return p
    raise FileNotFoundError("Fredoka font not found in tools/oakwonder/fonts")

def FF(size, weight=700, width=100):
    f = ImageFont.truetype(str(_font_file()), int(size))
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

# ---------------------------------------------------------------- derive (title logic = thumbs.py's, plus a long-theme rule)
GENERIC = ("activities", "activity", "packet", "set", "pack", "unit", "bundle", "worksheets", "printables")
DROP = ("and", "the", "a", "of", "no", "prep", "preschool", "prek", "pre-k", "kindergarten", "grade", "1st", "2nd", "3rd", "k")

def _theme_words(C):
    raw = (C.get("term") or C.get("theme") or "").split("/")[0].split(",")[0].strip()
    words = [w for w in raw.split() if w.lower() not in DROP]
    while len(words) > 1 and words[-1].lower() in GENERIC: words.pop()
    return [w.upper() for w in words[:4]] or [str(C.get("slug") or "ACTIVITIES").split("-")[0].upper()]

def cover_title(C):
    """Two lines. "DECEMBER MORNING WORK|ACTIVITIES" like the coral cover; a theme of 3+ words that already names
    what the product is (THANKSGIVING READING COMPREHENSION) is split in two instead of getting ACTIVITIES added."""
    words = [w for w in _theme_words(C) if w not in ("ACTIVITIES", "ACTIVITY")]
    had_generic = any(w.lower() in ("activities", "activity") for w in (C.get("term") or "").split())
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
    score = max(0.0, 1.0 - abs(cov - 0.15) / 0.15)           # ink balance: art-rich but not a wall of text
    mid = body[int(body.shape[0] * 0.25):int(body.shape[0] * 0.8)]
    score += 0.35 * min(1.0, float((mid < 0.5).mean()) / 0.10)  # big dark shapes = clipart, readable when shrunk
    if typ in ART_TYPES: score += 0.35
    if typ in TEXTY: score -= 0.5
    return score

def pick_pages(base, toc, acts, n=3):
    """Best page first (it goes big), then the best pages of other activity types."""
    ranked = sorted(((page_score(base / "hi" / ("p-%02d.png" % p), a.get("type")), -i, p, a.get("type"))
                     for i, (p, a) in enumerate(zip(toc, acts))), reverse=True)
    out, types = [], set()
    for s, _, p, t in ranked:
        if len(out) < n and t not in types: out.append(p); types.add(t)
    for s, _, p, t in ranked:
        if len(out) < n and p not in out: out.append(p)
    return out

def derive(build):
    b = Path(build)
    C = json.loads((b / "content.json").read_text(encoding="utf-8"))
    M = json.loads((b / "meta.json").read_text(encoding="utf-8"))
    acts = C.get("activities") or []
    if not acts: raise SystemExit("content.json has no activities")
    NP = int(M.get("NP") or 0); toc = [int(r[0]) for r in M["TOC"]]
    missing = [p for p in toc if not (b / "hi" / ("p-%02d.png" % p)).is_file()]
    if missing: raise SystemExit("missing page renders for pages %s" % missing[:5])
    g = grade_short(C); pages = pick_pages(b, toc, acts)
    return {"slug": C.get("slug") or b.name, "title": cover_title(C), "sub": "NO PREP %s PACKET" % g,
            "footer_right": "%s \u2022 %d PAGES" % (g, NP), "grade": g, "pages": NP,
            "show_page_numbers": pages, "show_pages": [str(b / "hi" / ("p-%02d.png" % p)) for p in pages]}

# ---------------------------------------------------------------- wood
def _texture():
    for p in (ROOT / "shared/scenes/textures/oak-light.jpg", HERE.parents[1] / "shared/scenes/textures/oak-light.jpg",
              Path("/opt/tpt/TPT/shared/scenes/textures/oak-light.jpg"), ROOT / "shared/scenes/packs/desk-bare/hero.png"):
        if p.is_file(): return Image.open(p).convert("RGB")
    return None

def _noise(w, h, sx, sy, rng):
    small = rng.random((max(2, h // sy + 2), max(2, w // sx + 2))).astype(np.float32)
    return np.asarray(Image.fromarray((small * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC), dtype=np.float32) / 255.0

def procedural_wood(w, h, seed=1, plank=250):
    """Fallback only (texture file missing): drawn oak planks."""
    rng = np.random.default_rng(seed)
    yy = np.arange(h, dtype=np.float32)[:, None] * np.ones((1, w), np.float32)
    g = 0.5 * _noise(w, h, 420, 14, rng) + 0.3 * _noise(w, h, 160, 6, rng) + 0.2 * _noise(w, h, 60, 3, rng)
    rings = 0.5 + 0.5 * np.sin(yy * 0.055 + g * 16 + _noise(w, h, 700, 90, rng) * 9)
    tone = 0.45 * g + 0.30 * rings + 0.25 * _noise(w, h, 900, 200, rng)
    light, dark = np.array([226, 182, 128], np.float32), np.array([170, 120, 74], np.float32)
    img = dark + (light - dark) * tone[..., None]
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGB")

# (x, y, flip) crop origins in the 2400x1792 oak photo, one per panel, chosen so no two panels share wood
CROPS = {"left": (80, 330, False), "top": (1480, 40, True), "bottom": (1380, 1060, False)}

def wood_panel(name, w, h):
    tex = _texture()
    if tex is None or tex.width < w or tex.height < h:
        return procedural_wood(w, h, seed={"left": 11, "top": 22, "bottom": 33}[name])
    x, y, flip = CROPS[name]
    x = min(x, tex.width - w); y = min(y, tex.height - h)
    im = tex.crop((x, y, x + w, y + h))
    if flip: im = im.transpose(Image.FLIP_LEFT_RIGHT)
    im = ImageEnhance.Brightness(im).enhance(1.18)
    return ImageEnhance.Color(im).enhance(0.80)

def place_flat(panel, page_path, height_frac, dy=0):
    """One real page, dead flat and centred, cream paper, soft subtle shadow."""
    pw, ph = panel.size
    pg = Image.open(page_path).convert("RGB")
    h = int(ph * height_frac); w = int(pg.width * h / pg.height)
    if w > pw * 0.9: w = int(pw * 0.9); h = int(pg.height * w / pg.width)
    pg = pg.resize((w, h), Image.LANCZOS)
    pg = ImageChops.multiply(pg, Image.new("RGB", pg.size, CREAM_PAPER))
    x0 = (pw - w) // 2; y0 = (ph - h) // 2 + dy
    sh = Image.new("L", panel.size, 0)
    sh.paste(150, (x0 + 4, y0 + 10, x0 + w + 4, y0 + h + 10))
    sh = sh.filter(ImageFilter.GaussianBlur(max(10, w // 40)))
    panel.paste(Image.new("RGB", panel.size, (70, 42, 16)), (0, 0), sh.point(lambda v: int(v * 0.55)))
    tight = Image.new("L", panel.size, 0); tight.paste(120, (x0 + 1, y0 + 2, x0 + w + 1, y0 + h + 2))
    panel.paste(Image.new("RGB", panel.size, (70, 42, 16)), (0, 0), tight.filter(ImageFilter.GaussianBlur(2.5)).point(lambda v: int(v * 0.5)))
    panel.paste(pg, (x0, y0))
    ImageDraw.Draw(panel).rectangle([x0, y0, x0 + w - 1, y0 + h - 1], outline=(214, 208, 196), width=1)
    return panel

# ---------------------------------------------------------------- compose
def render_image(spec):
    W = SIZE; H = SIZE
    lines = spec["title"].split("|"); HB = int((470 if len(lines) > 1 else 410) * K)
    c = Image.new("RGBA", (W, H), BAND); d = ImageDraw.Draw(c)
    ft = fit_title(lines, W - 2 * MX, HB - int(212 * K))
    fs = fitw(spec["sub"], W - 2 * MX - int(220 * K), int(74 * K)); bs = d.textbbox((0, 0), spec["sub"], font=fs)
    ph = int(40 * K); gap = int(34 * K) + ph // 2
    T = Image.new("RGBA", (W, int(HB * 1.6)), (0, 0, 0, 0)); dt = ImageDraw.Draw(T)
    S = Image.new("RGBA", T.size, (0, 0, 0, 0)); ds = ImageDraw.Draw(S)
    for i, l in enumerate(lines):
        x = W / 2 - tw(l, ft) / 2; y = int(40 * K) + i * ft.size * LH
        for ch in l:
            ds.text((x, y + 7 * K), ch, font=ft, fill=BAND_DEEP + (200,)); dt.text((x, y), ch, font=ft, fill=WHITE)
            x += ft.getlength(ch) + TRACK * ft.size
    S = S.filter(ImageFilter.GaussianBlur(2.2 * K)); S.alpha_composite(T); T = S
    bb = T.getbbox(); T = T.crop((0, bb[1], W, bb[3]))
    th = T.height + gap + (bs[3] - bs[1]) + ph; y = (HB - th) / 2
    c.alpha_composite(T, (0, int(y))); d = ImageDraw.Draw(c)
    sy = y + T.height + gap; pw_ = (bs[2] - bs[0]) + 2 * int(56 * K); pt = sy - ph / 2; hh = (bs[3] - bs[1]) + ph
    d.rounded_rectangle([W / 2 - pw_ / 2, pt, W / 2 + pw_ / 2, pt + hh], hh // 2, fill=LIME)
    d.text((W / 2 - (bs[0] + bs[2]) / 2, sy - bs[1]), spec["sub"], font=fs, fill=(10, 10, 10))
    # photo area: lime hairline + lime gutters; three panels
    top = HB; bot = H - FH; ah = bot - top
    d.rectangle([0, top, W, bot], fill=LIME)
    line = 5; y0 = top + line
    lw = int((W - GUTTER) * 0.6); rw = W - lw - GUTTER
    rh1 = (bot - y0 - GUTTER) // 2; rh2 = bot - y0 - GUTTER - rh1
    big, p2, p3 = spec["show_pages"][0], spec["show_pages"][1 % len(spec["show_pages"])], spec["show_pages"][2 % len(spec["show_pages"])]
    from . import cover_classroom as _CC
    rng = np.random.default_rng(zlib.crc32((spec.get("slug") or "").encode()) & 0xffffffff)
    props = _CC.pick(spec.get("slug") or "")
    spec["props"] = {k: [i[0] for i in v] for k, v in props.items()}
    def _panel(name, w, h, page, frac):
        panel = wood_panel(name, w, h)
        box = _CC.page_box(w, h, page, frac)
        _CC.place(panel, box, props.get(name) or [], rng)
        return place_flat(panel, page, frac)
    left = _panel("left", lw, bot - y0, big, 0.88)
    tp = _panel("top", rw, rh1, p2, 0.70)
    bp = _panel("bottom", rw, rh2, p3, 0.70)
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
    (out / "_bold.json").write_text(json.dumps(spec, indent=1, ensure_ascii=False), encoding="utf-8")
    return [p]

def main(argv=None):
    ap = argparse.ArgumentParser(prog="tools/ow marketing_bold")
    ap.add_argument("build"); ap.add_argument("--out"); ap.add_argument("--size", type=int, default=SIZE)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    if a.check:
        print(json.dumps(derive(a.build), indent=1, ensure_ascii=False)); return 0
    for p in render(a.build, a.out, a.size): print("wrote", p)
    return 0

if __name__ == "__main__":
    sys.exit(main())
