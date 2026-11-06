"""Signature layouts: data-driven cover + thumbnails for a store's own brand.

Oak & Wonder Studio never comes through here: its coral set is rendered by
marketing_coral.build() exactly as before. A seller whose brand.json has a
"signature" block is rendered by render_set() in the template it names.

Templates (all: cover 1600x1600, cover-page 1632x2112 portrait, thumb-1..4 1600x1600):
  band-top            colour band on top (title + badge), desk photo, footer
  band-bottom         desk photo on top, colour band below with title + badge, footer
  split-side          colour panel left with stacked title + badge, photo right, footer
  full-photo-overlay  full-bleed desk photo, title on a rounded card above the pages, footer
  frame-border        thick colour border, title top, photo window, badge bottom, footer
  minimal-clean       light background, accent bar, title, real pages flat with shadow (no photo)
Real pages only, never text on the photo except inside the title card / footer.
"""
from __future__ import annotations
import json, os, random
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageChops

from . import marketing_coral as MC

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
W = 1600
TEMPLATES = ["band-top", "band-bottom", "split-side", "full-photo-overlay", "frame-border", "minimal-clean"]
FONT_DIRS = [HERE / "fonts", ROOT / "brand-vault" / "fonts", ROOT / "control-center" / "static" / "fonts"]

# ------------------------------------------------------------------ fonts
def _font_key(stem: str) -> str:
    s = stem.split("[")[0]
    for suf in ("-VariableFont_wdth,wght", "-VariableFont_wght", "-Regular", "-Bold", "-ExtraBold", "-Black"):
        if s.endswith(suf): s = s[: -len(suf)]
    return s.replace("-", " ").strip()

def available_fonts(extra_dirs=()) -> dict:
    """display name -> file. Bold/ExtraBold files win over Regular for the same family."""
    out = {}
    for d in list(extra_dirs) + FONT_DIRS:
        d = Path(d)
        if not d.is_dir(): continue
        for f in sorted(d.iterdir()):
            if f.suffix.lower() not in (".ttf", ".otf"): continue
            name = _font_key(f.stem)
            pref = 2 if ("Bold" in f.stem or "[" in f.stem or "Variable" in f.stem) else 1
            if name not in out or pref > out[name][1]:
                out[name] = (str(f), pref)
    return {k: v[0] for k, v in sorted(out.items())}

def font(name, size, weight=700, extra_dirs=()):
    fonts = available_fonts(extra_dirs)
    path = fonts.get(name) or fonts.get("Poppins") or str(MC.FONT)
    f = ImageFont.truetype(path, int(size))
    try:
        axes = f.get_variation_axes(); vals = []
        for a in axes:
            nm = str(a.get("name") or "").lower()
            lo, hi = a.get("minimum", 0), a.get("maximum", 1000)
            v = weight if "eight" in nm else (100 if "idth" in nm else a.get("default", lo))
            vals.append(max(lo, min(hi, v)))
        f.set_variation_by_axes(vals)
    except Exception:
        pass
    return f

# ------------------------------------------------------------------ colour helpers
def rgb(h, fb=(0, 0, 0)):
    try:
        h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return fb

def lum(c):
    def ch(v):
        v /= 255; return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * ch(c[0]) + 0.7152 * ch(c[1]) + 0.0722 * ch(c[2])

def contrast(a, b):
    la, lb = sorted((lum(a), lum(b)), reverse=True); return (la + 0.05) / (lb + 0.05)

def on(bg, *cands):
    """The first candidate readable on bg (>= 4.5:1), else black/white, whichever is better."""
    for c in cands:
        if c and contrast(bg, c) >= 4.5: return c
    return (255, 255, 255) if contrast(bg, (255, 255, 255)) >= contrast(bg, (20, 20, 20)) else (20, 20, 20)

# ------------------------------------------------------------------ style
DEFAULT_SIG = {
    "template": "band-top",
    "colors": {"primary": "#2E5E8C", "accent": "#F2C14E", "accent_text": "#1F1F1F", "title_text": "#FFFFFF",
               "background": "#FFF8EE", "footer_bg": "#1F1F1F", "footer_text": "#FFFFFF", "ink": "#1F1F1F"},
    "title_font": "Anton", "body_font": "Poppins", "title_case": "upper", "title_weight": 700,
    "badge": "pill", "footer": "split", "frame": True, "hand": True,
}

class Style:
    def __init__(self, sig: dict, store: str, extra_dirs=()):
        s = json.loads(json.dumps(DEFAULT_SIG)); s.update({k: v for k, v in (sig or {}).items() if k != "colors"})
        s["colors"].update((sig or {}).get("colors") or {})
        self.s = s; self.store = store; self.extra = extra_dirs
        c = {k: rgb(v) for k, v in s["colors"].items()}
        self.primary, self.accent, self.bg, self.ink = c["primary"], c["accent"], c["background"], c["ink"]
        self.title_on_primary = on(self.primary, c["title_text"], (255, 255, 255), self.ink)
        self.title_on_bg = on(self.bg, self.primary, self.ink)
        self.accent_text = on(self.accent, c["accent_text"], self.ink, (255, 255, 255))
        self.footer_bg = c["footer_bg"]; self.footer_text = on(self.footer_bg, c["footer_text"], (255, 255, 255), self.ink)
        self.template = s["template"] if s["template"] in TEMPLATES else "band-top"

    def tf(self, size): return font(self.s["title_font"], size, int(self.s.get("title_weight") or 700), self.extra)
    def bf(self, size, weight=700): return font(self.s["body_font"], size, weight, self.extra)
    def case(self, t):
        m = self.s.get("title_case")
        return t.upper() if m == "upper" else (t.title() if m == "title" else t)

# ------------------------------------------------------------------ text
def fit_lines(lines, S, maxw, maxh, start=320, fn=None):
    fn = fn or S.tf
    size = start
    while size > 30:
        f = fn(size)
        hs = [f.getbbox(l)[3] - f.getbbox(l)[1] for l in lines]
        lh = size * 1.02
        tot = max(hs) + lh * (len(lines) - 1)
        if max(f.getlength(l) for l in lines) <= maxw and tot <= maxh:
            return f, lh
        size -= 4
    return fn(30), 31

def draw_title(c, box, lines, S, fill, align="center", start=320):
    x0, y0, x1, y1 = box; d = ImageDraw.Draw(c)
    f, lh = fit_lines(lines, S, x1 - x0, y1 - y0, start)
    # measure the real ink box of the block, then centre it vertically in the box
    T = Image.new("L", (int(x1 - x0), int((y1 - y0) * 2 + 400)), 0); dt = ImageDraw.Draw(T)
    for i, l in enumerate(lines):
        w = f.getlength(l); xx = {"center": (T.width - w) / 2, "left": 0, "right": T.width - w}[align]
        dt.text((xx, 100 + i * lh), l, font=f, fill=255)
    bb = T.getbbox()
    if not bb: return y0
    T = T.crop((0, bb[1], T.width, bb[3]))
    ty = int(y0 + (y1 - y0 - T.height) / 2)
    c.paste(Image.new("RGB", T.size, fill), (int(x0), ty), T)
    return ty + T.height

def badge(c, cx, cy, text, S, maxw, size=70, anchor="center", behind=None):
    d = ImageDraw.Draw(c); style = S.s.get("badge", "pill")
    s = size
    while s > 18 and S.bf(s).getlength(text) > maxw - 110: s -= 2
    f = S.bf(s); bb = d.textbbox((0, 0), text, font=f); tw, th = bb[2] - bb[0], bb[3] - bb[1]
    pw, ph = tw + 100, th + 46
    x0 = cx - pw / 2 if anchor == "center" else cx
    y0 = cy - ph / 2
    if style == "none":
        bk = behind or S.bg
        col = S.accent if contrast(S.accent, bk) >= 3 else on(bk, S.ink, (255, 255, 255))
        d.text(((x0 + 50 if anchor == "center" else x0) - bb[0], y0 + 23 - bb[1]), text, font=f, fill=col); return y0 + ph
    if style == "pill": d.rounded_rectangle([x0, y0, x0 + pw, y0 + ph], ph // 2, fill=S.accent)
    elif style == "box": d.rectangle([x0, y0, x0 + pw, y0 + ph], fill=S.accent)
    else:  # ribbon
        n = ph * 0.35
        d.polygon([(x0 - n, y0), (x0 + pw + n, y0), (x0 + pw, y0 + ph / 2), (x0 + pw + n, y0 + ph), (x0 - n, y0 + ph), (x0, y0 + ph / 2)], fill=S.accent)
    d.text((x0 + 50 - bb[0], y0 + 23 - bb[1]), text, font=f, fill=S.accent_text)
    return y0 + ph

def footer(c, y0, h, S, right, x0=0, x1=None):
    x1 = W if x1 is None else x1; d = ImageDraw.Draw(c); st = S.s.get("footer", "split")
    left = S.store.upper(); mx = 56
    f = S.bf(52)
    while (f.getlength(left) > (x1 - x0) / 2 - 2 * mx or f.getlength(right) > (x1 - x0) / 2 - 2 * mx) and f.size > 20:
        f = S.bf(f.size - 2)
    cy = y0 + h / 2
    if st == "split":
        mid = (x0 + x1) / 2
        d.rectangle([x0, y0, mid, y0 + h], fill=(255, 255, 255)); d.rectangle([mid, y0, x1, y0 + h], fill=S.footer_bg)
        d.rectangle([x0, y0, mid, y0 + 4], fill=S.footer_bg)
        d.text((x0 + mx, cy), left, font=f, fill=on((255, 255, 255), S.footer_bg, S.ink), anchor="lm")
        d.text((x1 - mx, cy), right, font=f, fill=S.footer_text, anchor="rm")
    elif st == "solid":
        d.rectangle([x0, y0, x1, y0 + h], fill=S.footer_bg)
        d.text((x0 + mx, cy), left, font=f, fill=S.footer_text, anchor="lm")
        d.text((x1 - mx, cy), right, font=f, fill=S.footer_text, anchor="rm")
    else:  # minimal
        d.rectangle([x0, y0, x1, y0 + h], fill=S.bg); d.rectangle([x0 + mx, y0 + 6, x1 - mx, y0 + 12], fill=S.accent)
        col = on(S.bg, S.ink)
        d.text((x0 + mx, cy + 6), left, font=f, fill=col, anchor="lm")
        d.text((x1 - mx, cy + 6), right, font=f, fill=col, anchor="rm")

# ------------------------------------------------------------------ photo
def _union(quads):
    xs = [p[0] for q in quads for p in q]; ys = [p[1] for q in quads for p in q]
    return [(min(xs), min(ys)), (max(xs), min(ys)), (max(xs), max(ys)), (min(xs), max(ys))]

def photo(asset, base: Path, pw, ph, box=None, S=None, pad=0.05):
    """Desk photo pw x ph with the REAL pages laid on its blank sheets. box = where the
    sheets' union should land (x0,y0,x1,y1 in panel px); default = centred with pad."""
    pgs = [Image.open(base / p) for p in asset["pages"]]
    scene = Image.open(base / asset["scene"]).convert("RGB")
    quads = [list(map(tuple, q)) for q in asset["corners"]] if asset.get("corners") else MC.find_sheets(scene, len(pgs))
    # same rule as the studio renderer: grow the page until it covers its sheet, so no blank
    # rim of paper is left beside the print (the seller layouts used to skip this and show a rim)
    quads = MC.fit_sheets(scene, quads)
    u = _union(quads); asp = (u[1][0] - u[0][0]) / max(1.0, u[2][1] - u[1][1])
    bx0, by0, bx1, by1 = box or (pw * pad, ph * pad, pw * (1 - pad), ph * (1 - pad))
    bw, bh = bx1 - bx0, by1 - by0
    h = bh; w = h * asp
    if w > bw: w = bw; h = w / asp
    uw, uh = u[1][0] - u[0][0], u[2][1] - u[1][1]
    k = w / uw
    kmin = max(pw / scene.width, ph / scene.height)   # below this the scene can't cover the panel
    x0, y0 = bx0 + (bw - w) / 2, by0 + (bh - h) / 2
    # keep the panel's window inside the scene (no empty fill at the edges)
    sx0 = u[0][0] - x0 / k; sy0 = u[0][1] - y0 / k
    if k >= kmin:
        sx0 = min(max(sx0, 0), scene.width - pw / k); sy0 = min(max(sy0, 0), scene.height - ph / k)
    x0 = (u[0][0] - sx0) * k; y0 = (u[0][1] - sy0) * k
    dst = [(x0, y0), (x0 + w, y0), (x0 + w, y0 + h), (x0, y0 + h)]
    cf = MC.coeffs(dst, u)
    # the scene is scaled (not cropped) around the sheets; keep the margins photographic
    fill = scene.resize((1, 1)).getpixel((0, 0))
    im = scene.transform((int(pw), int(ph)), Image.PERSPECTIVE, cf, Image.BICUBIC, fillcolor=fill)
    if k < kmin:  # sheets need the room: fill the uncovered edges with a soft blurred copy of the desk
        valid = Image.new("L", scene.size, 255).transform((int(pw), int(ph)), Image.PERSPECTIVE, cf, Image.BILINEAR, fillcolor=0)
        # same view, zoomed until it covers the panel (centred on the sheets), then blurred
        cx, cy = x0 + w / 2, y0 + h / 2; ucx, ucy = (u[0][0] + u[1][0]) / 2, (u[0][1] + u[2][1]) / 2
        z = kmin * 1.02
        sx = min(max(ucx - cx / z, 0), scene.width - pw / z); sy = min(max(ucy - cy / z, 0), scene.height - ph / z)
        bgim = scene.crop((int(sx), int(sy), int(sx + pw / z), int(sy + ph / z))).resize((int(pw), int(ph)), Image.BILINEAR)
        bgim = bgim.filter(ImageFilter.GaussianBlur(10))
        bgim = Image.blend(bgim, Image.new("RGB", bgim.size, (0, 0, 0)), 0.12)
        im = Image.composite(im, bgim, valid.filter(ImageFilter.GaussianBlur(3)))
    sx = w / (u[1][0] - u[0][0]); sy = h / (u[2][1] - u[1][1])
    q2 = [[(x0 + (p[0] - u[0][0]) * sx, y0 + (p[1] - u[0][1]) * sy) for p in q] for q in quads]
    occ = None
    asset["_frame"] = MC.frame_check(q2, pw, ph, box)
    want_hand = (S is None or S.s.get("hand", True)) and asset.get("hand", True) is not False and asset.get("hand_side") != "none"
    asset["_hand_expected"] = want_hand
    hm = None
    if want_hand and MC.scene_hand(base, asset) is not False:
        hm = MC.hand_mask(scene, quads, asset)
        if hm is not None:
            occ = hm.transform((int(pw), int(ph)), Image.PERSPECTIVE, cf, Image.BICUBIC).point(lambda v: 255 if v > 128 else 0)
    asset["_hand"] = MC.hand_status(base, asset, want_hand, hm is not None)
    out = MC.composite(im, list(zip(pgs, q2)), occ)
    return out

def flat_pages(asset, base, pw, ph, bg, pad=0.07):
    """minimal-clean: real pages flat on the background with a soft shadow, no photo."""
    pgs = [Image.open(base / p).convert("RGB") for p in asset["pages"]][:2]
    c = Image.new("RGB", (int(pw), int(ph)), bg); n = len(pgs)
    gap = pw * 0.035
    avail_w = pw * (1 - 2 * pad) - gap * (n - 1); avail_h = ph * (1 - 2 * pad)
    asp = pgs[0].width / pgs[0].height
    h = min(avail_h, avail_w / n / asp); w = h * asp
    tot = w * n + gap * (n - 1); x = (pw - tot) / 2; y = (ph - h) / 2
    for i, p in enumerate(pgs):
        sh = Image.new("L", c.size, 0); ImageDraw.Draw(sh).rectangle([x + 10, y + 16, x + w + 10, y + h + 16], fill=110)
        sh = sh.filter(ImageFilter.GaussianBlur(18))
        # shadow = the background colour darkened (multiply-like), never a flat grey
        sc = tuple(int(v * 0.55) for v in (bg if isinstance(bg, tuple) else rgb(bg)))
        c = Image.composite(Image.new("RGB", c.size, sc), c, sh)
        c.paste(p.resize((int(w), int(h)), Image.LANCZOS), (int(x), int(y)))
        x += w + gap
    return c

def rounded_paste(c, im, xy, r):
    m = Image.new("L", im.size, 0); ImageDraw.Draw(m).rounded_rectangle([0, 0, im.width - 1, im.height - 1], r, fill=255)
    c.paste(im, xy, m)

# ------------------------------------------------------------------ templates
FH = 120

def _title_lines(asset, S):
    return [S.case(l.strip()) for l in asset["title"].split("|") if l.strip()]

def t_band_top(asset, base, S, H, right):
    lines = _title_lines(asset, S); HB = 480 if len(lines) > 1 else 410
    c = Image.new("RGB", (W, H), S.primary)
    ty = draw_title(c, (70, 34, W - 70, HB - 150), lines, S, S.title_on_primary)
    badge(c, W / 2, (ty + HB) / 2 + 4, S.case(asset["sub"]), S, W - 200, behind=S.primary)
    c.paste(photo(asset, base, W, H - FH - HB, S=S), (0, HB))
    ImageDraw.Draw(c).rectangle([0, HB - 3, W, HB + 3], fill=S.accent)
    footer(c, H - FH, FH, S, right); return c

def t_band_bottom(asset, base, S, H, right):
    lines = _title_lines(asset, S); HB = 470 if len(lines) > 1 else 400
    c = Image.new("RGB", (W, H), S.primary)
    ph = H - FH - HB
    c.paste(photo(asset, base, W, ph, S=S), (0, 0))
    ImageDraw.Draw(c).rectangle([0, ph - 3, W, ph + 3], fill=S.accent)
    ty = draw_title(c, (70, ph + 40, W - 70, ph + HB - 150), lines, S, S.title_on_primary)
    badge(c, W / 2, (ty + ph + HB) / 2 + 2, S.case(asset["sub"]), S, W - 200, behind=S.primary)
    footer(c, H - FH, FH, S, right); return c

def t_split_side(asset, base, S, H, right):
    lines = [w for l in _title_lines(asset, S) for w in l.split(" ")]
    PW = int(W * (0.30 if len(asset["pages"]) > 1 else 0.40)); c = Image.new("RGB", (W, H), S.primary)
    c.paste(photo(asset, base, W - PW, H - FH, S=S, pad=0.045), (PW, 0))
    ImageDraw.Draw(c).rectangle([PW - 3, 0, PW + 3, H - FH], fill=S.accent)
    top = int((H - FH) * 0.08)
    ty = draw_title(c, (60, top, PW - 50, int((H - FH) * 0.66)), lines, S, S.title_on_primary, align="left", start=420)
    # badge: stacked words fit the panel; wrap the subtitle into up to 3 short lines
    words = S.case(asset["sub"]).split(); rows, cur = [], ""
    fB = S.bf(50)
    for w_ in words:
        t = (cur + " " + w_).strip()
        if fB.getlength(t) > PW - 190 and cur: rows.append(cur); cur = w_
        else: cur = t
    rows.append(cur)
    y = ty + 70
    for r in rows[:3]:
        y = badge(c, 60, y + 40, r, S, PW - 110, size=50, anchor="left", behind=S.primary) + 14
    footer(c, H - FH, FH, S, right); return c

def t_full_photo_overlay(asset, base, S, H, right):
    lines = _title_lines(asset, S)
    CH = 450 if len(lines) > 1 else 380; M = 70
    c = Image.new("RGB", (W, H), S.bg)
    ph = H - FH
    c.paste(photo(asset, base, W, ph, box=(W * 0.08, CH + 2 * M - 10, W * 0.92, ph - 40), S=S), (0, 0))
    card = Image.new("RGBA", (W, H), (0, 0, 0, 0)); dc = ImageDraw.Draw(card)
    dc.rounded_rectangle([M + 8, M + 14, W - M + 8, M + CH + 14], 48, fill=(0, 0, 0, 70))
    card = card.filter(ImageFilter.GaussianBlur(14)); c.paste(card, (0, 0), card)
    d = ImageDraw.Draw(c)
    d.rounded_rectangle([M, M, W - M, M + CH], 48, fill=S.bg, outline=S.primary, width=8)
    ty = draw_title(c, (M + 60, M + 30, W - M - 60, M + CH - 140), lines, S, S.title_on_bg)
    badge(c, W / 2, (ty + M + CH) / 2 + 2, S.case(asset["sub"]), S, W - 2 * M - 160, size=64)
    footer(c, H - FH, FH, S, right); return c

def t_frame_border(asset, base, S, H, right):
    lines = _title_lines(asset, S); B = 46
    c = Image.new("RGB", (W, H), S.primary); d = ImageDraw.Draw(c)
    d.rounded_rectangle([B, B, W - B, H - FH - B // 2], 36, fill=S.bg)
    TH = 400 if len(lines) > 1 else 320
    draw_title(c, (B + 70, B + 36, W - B - 70, B + TH - 10), lines, S, S.title_on_bg)
    py0 = B + TH; by = H - FH - B // 2 - 130
    pim = photo(asset, base, W - 2 * B - 80, by - py0 - 30, S=S, pad=0.04)
    rounded_paste(c, pim, (B + 40, py0), 28)
    badge(c, W / 2, by + 62, S.case(asset["sub"]), S, W - 2 * B - 120, size=62)
    footer(c, H - FH, FH, S, right); return c

def t_minimal_clean(asset, base, S, H, right):
    lines = _title_lines(asset, S)
    c = Image.new("RGB", (W, H), S.bg); d = ImageDraw.Draw(c)
    d.rectangle([0, 0, W, 26], fill=S.primary)
    TH = 430 if len(lines) > 1 else 330
    ty = draw_title(c, (90, 70, W - 90, 70 + TH - 130), lines, S, S.title_on_bg)
    y = badge(c, W / 2, ty + 70, S.case(asset["sub"]), S, W - 260, size=60)
    top = int(y + 20)
    c.paste(flat_pages(asset, base, W, H - FH - top, S.bg, pad=0.05), (0, top))
    footer(c, H - FH, FH, S, right); return c

RENDER = {"band-top": t_band_top, "band-bottom": t_band_bottom, "split-side": t_split_side,
          "full-photo-overlay": t_full_photo_overlay, "frame-border": t_frame_border, "minimal-clean": t_minimal_clean}

def render(asset, base, S: Style, grade_label, pages, H=W):
    right = f"{grade_label} • {pages} PAGES"
    random.seed(1)
    ac = dict(asset); c = RENDER[S.template](ac, base, S, H, right)
    for k in ("_hand", "_hand_expected", "_frame"):      # photo() records these on the copy
        if k in ac: asset[k] = ac[k]
    if S.s.get("frame", True):
        ImageDraw.Draw(c).rectangle([0, 0, W - 1, H - 1], outline=S.ink, width=6)
    return c

def render_set(spec: dict, base: Path, out: Path, sig: dict, store: str, only=None, extra_dirs=()):
    """Writes cover.png, thumb-1..4.png (1600), *-820 previews, cover-page.png (1632x2112), _qa.json."""
    S = Style(sig, store, extra_dirs); out.mkdir(parents=True, exist_ok=True); qa = {}
    for a in spec["assets"]:
        if only and a["name"] not in only: continue
        im = render(a, base, S, spec["grade_label"], spec["pages"])
        im.save(out / f"{a['name']}.png", optimize=True); im.resize((820, 820), Image.LANCZOS).save(out / f"{a['name']}-820.png")
        qa[a["name"]] = {"title": a["title"].replace("|", " "), "strip": a["sub"], "style": "signature", "template": S.template,
                         "hand": a.get("_hand", "off"), "hand_expected": a.get("_hand_expected", False), "frame": a.get("_frame", []), "panels": [{"scene": a.get("scene", ""), "pages": a["pages"], "ghost": getattr(MC.composite, "ghosts", [])}]}
        if a["name"] == "cover":
            cp = MC.cover_page_asset(spec, a, base)          # never the same interior page as the cover
            cp = dict(cp); im2 = render(cp, base, S, spec["grade_label"], spec["pages"], H=2070)
            im2.resize((1632, 2112), Image.LANCZOS).save(out / "cover-page.png", optimize=True)
            qa["cover-page"] = {"title": cp["title"].replace("|", " "), "strip": cp["sub"], "style": "signature",
                                "template": S.template, "pages": cp["pages"], "cover_pages": a["pages"], "hand": cp.get("_hand", "off"), "hand_expected": cp.get("_hand_expected", False), "frame": cp.get("_frame", [])}
    # record the palette the set was RENDERED with: QA has to grade the artifact, not the shell env
    col = S.s["colors"]
    rec = {"store": (store or "My Store").upper(), "copyright": (store or "My Store"),
           "style": "signature", "template": S.template, "header": col.get("primary"), "pill": col.get("accent"),
           "cream": col.get("background"), "ink": col.get("ink"), "footer_bg": col.get("footer_bg")}
    qa["brand"] = rec
    (out / "_qa.json").write_text(json.dumps(qa, indent=1), encoding="utf-8")
    (out / "_coral.json").write_text(json.dumps({"style": "signature", "template": S.template, "brand": rec,
                                                 "assets": [k for k in qa if k != "brand"]}, indent=1), encoding="utf-8")
    return S
