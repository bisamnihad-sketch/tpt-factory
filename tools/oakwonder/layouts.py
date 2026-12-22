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
  split-right         mirror of split-side: photo left, colour panel right, title left-aligned
  diagonal-split      angled colour wedge with the title, photo to one side, footer
  center-band         thin title band across the middle of a full-bleed photo, footer
  corner-tabs         small colour tabs in two corners with the title, photo between, footer
  stacked-cards       two real pages as overlapping cards on a colour field, title above
  badge-hero          colour field, title top, badge strip, one real page hero with shadow
Real pages only, never text on the photo except inside the title card / footer.
Every template must fill the full 1600xH canvas: unlike Oak & Wonder's fixed coral set,
a seller's cover-page render is 1632x2112 after a non-uniform resize, so a template that
quietly sizes itself by width (H=W) leaves a blank strip at the bottom of the PDF page.
"""
from __future__ import annotations
import json, os, random
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageChops

from . import marketing_coral as MC
from . import pageprint

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
W = 1600
TEMPLATES = ["band-top", "band-bottom", "split-side", "full-photo-overlay", "frame-border", "minimal-clean",
             "split-right", "diagonal-split", "center-band", "corner-tabs", "stacked-cards", "badge-hero",
             "from-store", "interior-3up"]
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
    "badge": "pill", "footer": "split", "footer_pos": "bottom", "frame": True, "hand": False,
    # Type scale and the bold face. All four default to "no opinion" so every existing product renders
    # byte-identically: scale 1.0 multiplies nothing and an empty bold_font falls back to body_font.
    "title_scale": 1.0, "body_scale": 1.0, "footer_scale": 1.0, "bold_font": "",
    # Band heights, as multipliers of each template's own measured default. Ratios rather than
    # pixels because the same look is rendered at 1600x1600 (thumbs) and 1600x2070 (cover page);
    # an absolute height would be correct on one canvas and wrong on the other.
    "header_h_scale": 1.0, "footer_h_scale": 1.0,
    # Page placement. "print" is the studio default: one photographed paper texture, exact
    # letter rects, dead centre, ink multiplied in - never a page laid over another page.
    # "overlay" is the legacy path that fits pages to detected sheet quads.
    "page": {"mode": "print", "w_frac": 0.38, "y_off": 0.0, "shadow": 0.55, "gap": 0.045,
             "cover_scale": 1.56},
}

class Style:
    def __init__(self, sig: dict, store: str, extra_dirs=()):
        s = json.loads(json.dumps(DEFAULT_SIG)); s.update({k: v for k, v in (sig or {}).items() if k != "colors"})
        s["colors"].update((sig or {}).get("colors") or {})
        self.s = s; self.store = store; self.extra = extra_dirs
        c = {k: rgb(v) for k, v in s["colors"].items()}
        self.primary, self.accent, self.bg, self.ink = c["primary"], c["accent"], c["background"], c["ink"]
        # The operator's explicit colour wins. `on()` keeps whatever it is given once it clears
        # 4.5:1 and otherwise silently substitutes white/ink — so on a mid-tone primary (teal at
        # 2.99:1) EVERY explicit title colour collapsed to ink and "change the title colour" looked
        # broken. Honour the pick and record the contrast instead, so the UI can warn without lying.
        self.colors = c
        self.title_on_primary = c["title_text"] or on(self.primary, (255, 255, 255), self.ink)
        self.title_on_bg = on(self.bg, self.primary, self.ink)
        self.accent_text = c["accent_text"] or on(self.accent, self.ink, (255, 255, 255))
        self.footer_bg = c["footer_bg"]; self.footer_text = on(self.footer_bg, c["footer_text"], (255, 255, 255), self.ink)
        self.template = s["template"] if s["template"] in TEMPLATES else "band-top"
        self.footer_pos = "top" if s.get("footer_pos") == "top" else "bottom"

    def contrast_warnings(self) -> list:
        """Readable-but-low-contrast combinations worth telling the operator about.

        Not a refusal: the operator may want a deliberately low-contrast look. The
        preview surfaces these so a failed WCAG check is a visible choice, not a
        silent substitution after the fact.
        """
        out = []
        for label, fg, bg in (("title on main", self.title_on_primary, self.primary),
                              ("badge text", self.accent_text, self.accent),
                              ("footer text", self.footer_text, self.footer_bg)):
            k = contrast(fg, bg)
            if k < 4.5:
                out.append({"pair": label, "ratio": round(k, 2),
                            "fg": "#%02X%02X%02X" % tuple(fg), "bg": "#%02X%02X%02X" % tuple(bg)})
        return out


    def tf(self, size):
        """Title face, scaled by the operator's title_scale.

        The scale multiplies the size the LAYOUT asked for, never a previous result: scaling a
        fitted size would compound every time fit_lines stepped down, so a 1.1 setting would drift
        instead of sitting 10% larger.
        """
        return font(self.s["title_font"], size * self.tsc, int(self.s.get("title_weight") or 700), self.extra)
    def bf(self, size, weight=700):
        """Body face, scaled by body_scale.

        A non-empty bold_font replaces the body face wherever text is set bold, which is how a
        design tool's "body + bold" pair behaves: one family for running text, another for emphasis.
        Empty (the default) keeps the single-face look every existing product has.
        """
        fam = self.s["body_font"]
        if weight >= 700 and self.s.get("bold_font"):
            fam = self.s["bold_font"]
        return font(fam, size * self.bsc, weight, self.extra)
    def ff(self, size, weight=700):
        """Footer face: its own size, its own scale, and the operator's bold face."""
        fam = self.s.get("bold_font") or self.s["body_font"]
        return font(fam, size * self.fsc, weight, self.extra)

    @property
    def tsc(self):
        return float(self.s.get("title_scale") or 1.0)

    @property
    def bsc(self):
        return float(self.s.get("body_scale") or 1.0)

    @property
    def fsc(self):
        return float(self.s.get("footer_scale") or 1.0)

    @property
    def hsc(self):
        """Header band height multiplier."""
        return float(self.s.get("header_h_scale") or 1.0)

    def hb(self, base_h):
        """The header band height this layout would use, adjusted by the operator.

        Applied to each template's OWN measured default, never to a shared constant: band-bottom
        sits its band at the bottom of the canvas and band-top at the top, and they use different
        numbers (470/400 vs 480/410). One global height would break all but one template.

        Clamped so a tall band can never eat the photo area or the footer outright.
        """
        v = int(round(base_h * self.hsc))
        return max(140, min(int(W * 0.55), v))

    def fhb(self, canvas_h):
        """The footer band height for this canvas, adjusted by the operator, and set for the pass.

        FH is read directly by every template and by footer(), so the only reliable way to change
        it for one render is to set it before that template runs. render() resets it in a finally.
        """
        v = int(round(FH * self.fhs))
        return max(60, min(int(canvas_h * 0.22), v))

    @property
    def fhs(self):
        """Footer band height multiplier."""
        return float(self.s.get("footer_h_scale") or 1.0)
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
    elif style == "starburst":
        # A starburst is a signature element on this class of cover: a many-pointed star
        # in the accent colour with dark text. Drawn as alternating radii around a circle
        # so it reads as a seal rather than a blob.
        import math
        cx, cy = x0 + pw / 2, y0 + ph / 2
        r_out = max(pw, ph) / 2 + 26
        r_in = r_out * 0.74
        pts = 14
        poly = []
        for i in range(pts * 2):
            ang = math.pi * i / pts - math.pi / 2
            r = r_out if i % 2 == 0 else r_in
            poly.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
        d.polygon(poly, fill=S.accent)
        d.text((cx - bb[0], cy - bb[1] - th / 2), text, font=f, fill=S.accent_text, anchor="lt")
        return y0 + ph
    else:  # ribbon
        n = ph * 0.35
        d.polygon([(x0 - n, y0), (x0 + pw + n, y0), (x0 + pw, y0 + ph / 2), (x0 + pw + n, y0 + ph), (x0 - n, y0 + ph), (x0, y0 + ph / 2)], fill=S.accent)
    d.text((x0 + 50 - bb[0], y0 + 23 - bb[1]), text, font=f, fill=S.accent_text)
    return y0 + ph

def footer(c, y0, h, S, right, x0=0, x1=None):
    x1 = W if x1 is None else x1; d = ImageDraw.Draw(c); st = S.s.get("footer", "split")
    left = S.store.upper(); mx = 56
    # Step on the UNSCALED size and re-apply the scale each time. Stepping on f.size would pass an
    # already-scaled size back into ff() and multiply again, which with footer_scale > 1 runs the
    # loop down to a 0-pixel font and raises "invalid pixel size".
    size = 52
    f = S.ff(size)
    while (f.getlength(left) > (x1 - x0) / 2 - 2 * mx or f.getlength(right) > (x1 - x0) / 2 - 2 * mx) and size > 20:
        size -= 2
        f = S.ff(size)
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
    elif st == "corner-tag":
        # The seller signs the cover with a small credit block in one corner rather than
        # a full-width band. Drawn as a compact rounded tag so the clone reproduces the
        # TREATMENT without copying their logo or name.
        tw = min(int((x1 - x0) * 0.42), int(f.getlength(left) + 96))
        th = int(h * 0.66)
        tx0 = x1 - mx - tw if S.s.get("footer_tag_side", "right") == "right" else x0 + mx
        ty0 = y0 + (h - th) // 2
        d.rounded_rectangle([tx0, ty0, tx0 + tw, ty0 + th], th // 3, fill=S.footer_bg)
        d.text((tx0 + tw / 2, ty0 + th / 2), left, font=S.ff(min(40, th // 2)),
               fill=S.footer_text, anchor="mm")
    else:  # minimal
        d.rectangle([x0, y0, x1, y0 + h], fill=S.bg); d.rectangle([x0 + mx, y0 + 6, x1 - mx, y0 + 12], fill=S.accent)
        col = on(S.bg, S.ink)
        d.text((x0 + mx, cy + 6), left, font=f, fill=col, anchor="lm")
        d.text((x1 - mx, cy + 6), right, font=f, fill=col, anchor="rm")

# ------------------------------------------------------------------ photo
def _union(quads):
    xs = [p[0] for q in quads for p in q]; ys = [p[1] for q in quads for p in q]
    return [(min(xs), min(ys)), (max(xs), min(ys)), (max(xs), max(ys)), (min(xs), max(ys))]

def _pick_sheets(found, hand_side, n):
    """Choose which detected sheets to use when there are more sheets than pages.

    The sheet under the hand must be kept: hand_mask only counts skin that falls ON a sheet, so
    dropping it makes the mask read 0% and the fail-closed guard rejects the whole set. The hand
    side in the scene metadata is the reliable signal, hence 'left'/'bottom-left' -> leftmost sheet.
    """
    side = (hand_side or "").strip().lower()

    def cx(q):
        return sum(p[0] for p in q) / len(q)

    order = sorted(found, key=cx)
    if side in ("left", "bottom-left", "top-left", "bottom_left", "top_left"):
        return order[:n]
    if side in ("right", "bottom-right", "top-right", "bottom_right", "top_right"):
        return list(reversed(order))[:n]
    return order[:n]


def _print_photo(asset, scene, pgs, cfg, pw, ph, S=None):
    """Cover-crop the desk to the panel, then print the pages on it.

    Used by the default ("print") page mode. There are no sheets to detect and nothing to
    lay a page over: the desk is empty and the paper arrives with the print.
    """
    k = max(pw / scene.width, ph / scene.height)
    sw, sh = scene.width * k, scene.height * k
    crop = scene.resize((int(round(sw)), int(round(sh))), Image.LANCZOS)
    left = (crop.width - pw) // 2
    top = (crop.height - ph) // 2
    im = crop.crop((left, top, left + int(pw), top + int(ph)))
    if S is not None and pageprint.aracraft_desk(S.s, S.store):
        out, boxes = pageprint.natural_desk(im, pgs, cfg)
    else:
        out = pageprint.place(im, [p.convert("RGB") for p in pgs], cfg)
        boxes = pageprint.rects((int(pw), int(ph)), len(pgs), cfg)
    asset["_frame"] = []
    asset["_printed_boxes"] = boxes
    asset["_panel"] = (int(pw), int(ph))
    asset["_unused_q2"] = []
    asset["_hand_expected"] = False
    asset["_hand"] = MC.hand_status(None, asset, False, False) if hasattr(MC, "hand_status") else {}
    return out


_PAPERLESS_PACK = "desk-bare"
# Packs the owner has locked for a specific asset; they keep their own photo even though the rule is
# "a page lies on the bare desk". The SW cover was approved on desk-wood at cover_scale 1.872, and
# the studio kit desk (desk-empty) is the Oak & Wonder look every listing is judged against: trying
# to escape page-on-page by printing everything on an empty prop-less desk produced mockups the owner
# rejected as "wrong background" (Nov 30).
_APPROVED_PACKS = {"desk-wood", "desk-empty"}
_SLOT_FALLBACK = {"two-b": "two-a", "two-c": "two-d", "one-a": "hero"}
# The kit's own pack: a build that ships its own scenes/ folder still prints on THIS desk, so no
# photographed sheet or hand can sneak back in through a local scene file.
_SHARED_PACKS = Path(__file__).resolve().parents[2] / "shared" / "scenes" / "packs"
_GLOBAL_PACK = _SHARED_PACKS / _PAPERLESS_PACK


def _paperless_scene(scene_path: Path, pack_name: str = _PAPERLESS_PACK) -> Path | None:
    """The paperless desk for this slot, or None when there is no stand-in.

    Scenes live at shared/scenes/packs/<pack>/<slot>.{png,jpg}. A pack whose photos already
    contain printed sheets must never be printed on, so a caller that picked one gets the
    empty-desk slot instead of a page-on-page composite.
    """
    stem = Path(scene_path).stem
    scene_pack = Path(scene_path).parent.parent
    # Owner rule (2026-11-29): a printed page lies on the BARE desk. Every themed pack frames the
    # shot with supplies - desk-empty keeps notebooks at its edges - so a page near an edge lands on
    # one. The bare pack therefore comes first; only an owner-locked pack (the SW cover's desk-wood)
    # keeps its own photo.
    approved = scene_pack.name in _APPROVED_PACKS
    order = [scene_pack, Path(_SHARED_PACKS) / pack_name] if approved else [Path(_SHARED_PACKS) / pack_name, scene_pack]
    packs = []
    for p in order + [Path(_SHARED_PACKS) / _PAPERLESS_PACK, _GLOBAL_PACK]:
        if p not in packs:
            packs.append(p)
    # ONE clean desk per product. The themed slots (two-a/two-d) are framed with supplies, and a
    # page placed near an edge lands on a notebook or pad -- which reads as page-on-page. hero is
    # the only slot whose middle is clear, so every asset prints on it.
    for pack in packs:
        for name in ("hero", stem, _SLOT_FALLBACK.get(stem, stem)):
            for ext in ("png", "jpg"):
                cand = pack / f"{name}.{ext}"
                if cand.is_file():
                    return cand
    return None


def is_cover_asset(asset: dict) -> bool:
    """Cover art = the square listing cover and the portrait PDF page 1. Thumbs are not covers."""
    return bool(asset.get("_pdf_page") or asset.get("_cover_page") or asset.get("name") == "cover")


def photo(asset, base: Path, pw, ph, box=None, S=None, pad=0.05):
    """Desk photo pw x ph with the REAL pages laid on its blank sheets. box = where the
    sheets' union should land (x0,y0,x1,y1 in panel px); default = centred with pad."""
    pgs = [Image.open(base / p) for p in asset["pages"]]
    scene = Image.open(base / asset["scene"]).convert("RGB")
    cfg = pageprint.options(S.s if S is not None else None)
    cfg["mode"] = "print"      # print-on-paper is the only mode; the quad path below is retired
    if True:
        # Covers show the interior larger (owner's rule: at least 20% bigger than the base
        # placement). Applies to the listing cover and to the portrait PDF page 1, never to
        # the two-page thumbs. Flagged by render_set / the asset name, not by panel shape:
        # the portrait canvas has a landscape photo band, so ph > pw never fires there.
        if is_cover_asset(asset):
            cfg["scale"] = float(cfg.get("cover_scale", 1.56))
        else:
            # owner's rule for the preview thumbs: the two interiors sit 30% larger
            cfg["scale"] = float(cfg.get("thumb_scale", 1.0))
        # HARD RULE: never print a page onto a photo that already shows paper. Detection is
        # NOT trusted (neutral/two-d slipped past has_paper and its big blank pads sat under
        # our pages): only the paperless pack may be printed on. A spec that still points at
        # another pack is redirected to the same slot, or refused outright. There is no
        # fallback to the overlay path — that is how page-on-page happened twice.
        scene_file = base / asset["scene"]
        in_bank = scene_file.parent.parent.name == "packs"
        is_cover = is_cover_asset(asset)
        # A store may pin a different desk for the cover than for the thumbs (owner rule for
        # Simply Wonder: wood + small crayons on the cover, plain desk on the previews).
        desk = str((cfg.get("cover_desk") if is_cover else None) or cfg.get("desk") or _PAPERLESS_PACK)
        if desk not in _APPROVED_PACKS:
            # Owner rule (2026-11-29): print on the bare desk. A brand's "desk" setting may still
            # name a themed pack whose edges hold notebooks; only an owner-locked pack is honoured.
            desk = _PAPERLESS_PACK
        if scene_file.parent.name != desk:
            alt = _paperless_scene(scene_file, desk)
            if alt is not None:
                # keep the spec's scene string (callers report it), record what was really used
                asset["_paperless_scene"] = str(alt)
                asset["_scene_swapped_from"] = asset["scene"]
                scene = Image.open(alt).convert("RGB")
            elif in_bank or pageprint.has_paper(scene):
                # a bank scene is only trusted when it is in the paperless pack; a local scene
                # holding paper has nowhere safe to go
                raise RuntimeError(
                    "scene %s may already show paper and there is no paperless stand-in; "
                    "refusing to print a page on top of another page" % asset["scene"])
        elif pageprint.has_paper(scene):
            raise RuntimeError(
                "the paperless pack scene %s itself contains paper; fix the pack rather than "
                "printing on it" % asset["scene"])
        return _print_photo(asset, scene, pgs, cfg, pw, ph, S)
    unused = []          # blank sheets in the photo that no page is laid on (see _unused_q2 below)
    if asset.get("corners"):
        quads = [list(map(tuple, q)) for q in asset["corners"]]
    else:
        # Detect the scene's REAL sheets, then pair them with the pages we actually have.
        # Passing len(pgs) is wrong whenever the photo holds more sheets than the asset uses:
        # on a two-sheet scene with one page it finds only the RIGHT-hand sheet, so a bottom-LEFT
        # hand sits off that sheet, hand_mask measures 0% skin and aborts the entire set.
        # Detect with len(pgs) first, the way the coral path does; only look for a second sheet
        # when a single page came back and the scene may really hold two (find_sheets(1) is
        # SAFE on a one-sheet photo, whereas asking for 2 there fails outright).
        found = MC.find_sheets(scene, max(1, len(pgs)))
        if len(pgs) == 1:
            # find_sheets(2) RAISES on a genuine one-sheet photo, so this probe must be guarded:
            # an unguarded call turned every single-sheet scene into a hard build failure.
            try:
                alt = MC.find_sheets(scene, 2)
            except SystemExit:
                alt = []
            if len(alt) > 1:
                quads = _pick_sheets(alt, asset.get("hand_side"), 1)
                unused = [q for q in alt if q not in quads]
            else:
                quads = found
        else:
            quads = found[:max(1, len(pgs))]
    # same rule as the studio renderer: grow the page until it covers its sheet, so no blank
    # rim of paper is left beside the print (the seller layouts used to skip this and show a rim)
    quads = MC.fit_sheets(scene, MC.equal_sheets(MC.fit_sheets(scene, quads)))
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
    # Where the photo's other blank sheets land in the panel. One page on a two-sheet photo leaves
    # the second sheet's edge in frame as a white sliver; a caller that cares can cover it.
    asset["_unused_q2"] = [[(x0 + (p[0] - u[0][0]) * sx, y0 + (p[1] - u[0][1]) * sy) for p in q]
                           for q in unused]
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
    lines = _title_lines(asset, S); HB = S.hb(480 if len(lines) > 1 else 410)
    c = Image.new("RGB", (W, H), S.primary)
    ty = draw_title(c, (70, 34, W - 70, HB - 150), lines, S, S.title_on_primary)
    badge(c, W / 2, (ty + HB) / 2 + 4, S.case(asset["sub"]), S, W - 200, behind=S.primary)
    c.paste(photo(asset, base, W, H - FH - HB, S=S), (0, HB))
    ImageDraw.Draw(c).rectangle([0, HB - 3, W, HB + 3], fill=S.accent)
    footer(c, H - FH, FH, S, right); return c

def t_band_bottom(asset, base, S, H, right):
    lines = _title_lines(asset, S); HB = S.hb(470 if len(lines) > 1 else 400)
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
    """Full-bleed photo with the title on a rounded card above it.

    The card is filled with the store's main colour: an outline-only card left the
    cover 0% primary, so signature QA ("store main colour present") failed every
    tenant who picked this template. Filling the card is both the fix and the
    better read — the store's colour is what should own the top third.
    """
    lines = _title_lines(asset, S)
    CH = 450 if len(lines) > 1 else 380; M = 70
    c = Image.new("RGB", (W, H), S.bg)
    ph = H - FH
    c.paste(photo(asset, base, W, ph, box=(W * 0.08, CH + 2 * M - 10, W * 0.92, ph - 40), S=S), (0, 0))
    card = Image.new("RGBA", (W, H), (0, 0, 0, 0)); dc = ImageDraw.Draw(card)
    dc.rounded_rectangle([M + 8, M + 14, W - M + 8, M + CH + 14], 48, fill=(0, 0, 0, 70))
    card = card.filter(ImageFilter.GaussianBlur(14)); c.paste(card, (0, 0), card)
    d = ImageDraw.Draw(c)
    d.rounded_rectangle([M, M, W - M, M + CH], 48, fill=S.primary, outline=S.accent, width=8)
    ty = draw_title(c, (M + 60, M + 30, W - M - 60, M + CH - 140), lines, S, S.title_on_primary)
    badge(c, W / 2, (ty + M + CH) / 2 + 2, S.case(asset["sub"]), S, W - 2 * M - 160, size=64, behind=S.primary)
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

def t_split_right(asset, base, S, H, right):
    """Mirror of split-side: photo left, colour panel right, title left-aligned in it."""
    lines = [w for l in _title_lines(asset, S) for w in l.split(" ")]
    PW = int(W * (0.30 if len(asset["pages"]) > 1 else 0.40)); c = Image.new("RGB", (W, H), S.primary)
    c.paste(photo(asset, base, W - PW, H - FH, S=S, pad=0.045), (0, 0))
    ImageDraw.Draw(c).rectangle([W - PW - 3, 0, W - PW + 3, H - FH], fill=S.accent)
    top = int((H - FH) * 0.08)
    ty = draw_title(c, (W - PW + 50, top, W - 60, int((H - FH) * 0.66)), lines, S, S.title_on_primary,
                    align="left", start=420)
    y = ty + 70
    for r in _wrap_sub(asset["sub"], S, PW - 190, rows=3):
        y = badge(c, W - PW + 50, y + 40, r, S, PW - 110, size=50, anchor="left", behind=S.primary) + 14
    footer(c, H - FH, FH, S, right); return c

def t_diagonal_split(asset, base, S, H, right):
    """A photo panel with an angled colour wedge carrying the title.

    The wedge is drawn on a mask so the photo edge is the actual diagonal, not a
    rectangle with a triangle painted on top; the title stays inside the wedge's
    safe area (the widest part), never on the angled edge.
    """
    lines = _title_lines(asset, S)
    PW = int(W * 0.46); SK = int(H * 0.16)
    c = Image.new("RGB", (W, H), S.primary)
    c.paste(photo(asset, base, W - PW, H - FH, S=S, pad=0.05), (PW, 0))
    # the wedge: full height on the left, slanted on its right edge
    mask = Image.new("L", (PW + 40, H - FH), 0)
    ImageDraw.Draw(mask).polygon([(0, 0), (PW, 0), (PW - SK, H - FH), (0, H - FH)], fill=255)
    c.paste(S.primary, (0, 0), mask)
    # an accent hairline along the same slant
    ImageDraw.Draw(c).line([(PW, 0), (PW - SK, H - FH)], fill=S.accent, width=10)
    ty = draw_title(c, (60, int(H * 0.10), PW - SK - 40, int(H * 0.62)), lines, S, S.title_on_primary,
                    align="left", start=360)
    y = ty + 60
    for r in _wrap_sub(asset["sub"], S, PW - SK - 160, rows=3)[:3]:
        y = badge(c, 60, y + 34, r, S, PW - SK - 110, size=48, anchor="left", behind=S.primary) + 12
    footer(c, H - FH, FH, S, right); return c

def t_center_band(asset, base, S, H, right):
    """Full-bleed photo with a solid title band across the middle.

    The band is opaque and sits over the photo's quiet middle, so the title never
    competes with the page art above and below it.
    """
    lines = _title_lines(asset, S)
    c = Image.new("RGB", (W, H), S.primary)
    c.paste(photo(asset, base, W, H - FH, S=S, pad=0.03), (0, 0))
    BH = 430 if len(lines) > 1 else 350; by = int((H - FH - BH) / 2)
    d = ImageDraw.Draw(c)
    d.rectangle([0, by, W, by + BH], fill=S.primary)
    d.rectangle([0, by - 4, W, by], fill=S.accent); d.rectangle([0, by + BH, W, by + BH + 4], fill=S.accent)
    ty = draw_title(c, (70, by + 30, W - 70, by + BH - 120), lines, S, S.title_on_primary)
    badge(c, W / 2, (ty + by + BH) / 2 + 6, S.case(asset["sub"]), S, W - 220, size=60, behind=S.primary)
    footer(c, H - FH, FH, S, right); return c

def t_corner_tabs(asset, base, S, H, right):
    """Colour tabs in opposite corners frame a full-bleed photo.

    The tabs own the corners so the title has a guaranteed clean area; the photo
    keeps the middle and is never overprinted outside the tabs. The subtitle sits
    horizontally in the bottom-right tab, rotated only if it cannot fit — a rotated
    subtitle is unreadable at thumbnail size, so wrapping wins over rotating.
    """
    lines = _title_lines(asset, S)
    c = Image.new("RGB", (W, H), S.bg)
    c.paste(photo(asset, base, W, H - FH, S=S, pad=0.03), (0, 0))
    d = ImageDraw.Draw(c); TW = int(W * 0.58); TH = 200
    d.rectangle([0, 0, TW, TH], fill=S.primary)
    d.rectangle([0, TH, TW, TH + 5], fill=S.accent)
    draw_title(c, (44, 16, TW - 44, TH - 16), lines[:2], S, S.title_on_primary, align="left", start=150)
    # bottom-right tab: subtitle wrapped to the tab's width, right-aligned
    rows = _wrap_sub(S.case(asset["sub"]), S, TW - 90, rows=2)
    size = 44
    while size > 22 and max(S.bf(size).getlength(r) for r in rows) > TW - 90:
        size -= 4
    f = S.bf(size); lh = f.size * 1.18
    tabh = int(max(TH, len(rows) * lh + 56))
    d.rectangle([W - TW, H - FH - tabh, W, H - FH], fill=S.primary)
    d.rectangle([W - TW, H - FH - tabh - 5, W, H - FH - tabh], fill=S.accent)
    for i, r in enumerate(rows):
        d.text((W - 44, H - FH - tabh + 28 + i * lh + lh / 2), r, font=f,
               fill=S.title_on_primary, anchor="rm")
    footer(c, H - FH, FH, S, right); return c

def t_stacked_cards(asset, base, S, H, right):
    """Two real pages as overlapping cards on a colour field.

    Cards, not a desk photo: this is the template for a seller with no scene bank.
    Both pages are the real sheets, tilted a few degrees so the pair reads as a set.
    """
    lines = _title_lines(asset, S)
    c = Image.new("RGB", (W, H), S.primary); d = ImageDraw.Draw(c)
    TH = 400 if len(lines) > 1 else 320
    ty = draw_title(c, (80, 40, W - 80, TH - 110), lines, S, S.title_on_primary)
    badge(c, W / 2, ty + 66, S.case(asset["sub"]), S, W - 260, size=58, behind=S.primary)
    top = int(ty + 130); bh = H - FH - top - 30
    pgs = [Image.open(base / p).convert("RGB") for p in asset["pages"]][:2]
    n = len(pgs); h = bh * 0.86; w = h * pgs[0].width / pgs[0].height
    if w * (1 + 0.10 * (n - 1)) > W * 0.86: w = W * 0.86 / (1 + 0.10 * (n - 1)); h = w * pgs[0].height / pgs[0].width
    step = w * 0.24 if n > 1 else 0
    tot = w + step * (n - 1); x = (W - tot) / 2
    for i, p in enumerate(pgs):
        im = p.resize((int(w), int(h)), Image.LANCZOS)
        ang = -4 if i % 2 == 0 else 4
        im2 = im.convert("RGBA").rotate(ang, expand=True, resample=Image.BICUBIC)
        sh = Image.new("L", c.size, 0)
        ImageDraw.Draw(sh).rectangle([x + 14, top + 26, x + w + 14, top + h + 26], fill=120)
        sh = sh.filter(ImageFilter.GaussianBlur(22))
        sc = tuple(int(v * 0.58) for v in S.primary)
        c = Image.composite(Image.new("RGB", c.size, sc), c, sh)
        c.paste(im2, (int(x + step * i - (im2.width - w) / 2), int(top + (bh - im2.height) / 2)), im2)
    footer(c, H - FH, FH, S, right); return c

def t_badge_hero(asset, base, S, H, right):
    """One real page as the hero, on a colour field, capped by a title + badge strip.

    The single-page read: when a packet has one signature page worth showing, show
    that one large rather than two small ones.
    """
    lines = _title_lines(asset, S)
    c = Image.new("RGB", (W, H), S.primary); d = ImageDraw.Draw(c)
    TH = 380 if len(lines) > 1 else 300
    ty = draw_title(c, (80, 38, W - 80, TH - 96), lines, S, S.title_on_primary)
    y = badge(c, W / 2, ty + 62, S.case(asset["sub"]), S, W - 240, size=62, behind=S.primary)
    d.rectangle([0, y + 34, W, y + 40], fill=S.accent)
    top = int(y + 76); bh = H - FH - top - 24
    pgs = [Image.open(base / p).convert("RGB") for p in asset["pages"]][:1]
    p = pgs[0] if pgs else None
    if p is not None:
        h = bh * 0.94; w = h * p.width / p.height
        if w > W * 0.72: w = W * 0.72; h = w * p.height / p.width
        x, y0 = (W - w) / 2, top + (bh - h) / 2
        sh = Image.new("L", c.size, 0)
        ImageDraw.Draw(sh).rectangle([x + 16, y0 + 24, x + w + 16, y0 + h + 24], fill=125)
        sh = sh.filter(ImageFilter.GaussianBlur(26))
        sc = tuple(int(v * 0.55) for v in S.primary)
        c = Image.composite(Image.new("RGB", c.size, sc), c, sh)
        c.paste(p.resize((int(w), int(h)), Image.LANCZOS), (int(x), int(y0)))
    footer(c, H - FH, FH, S, right); return c

def t_from_store(asset, base, S, H, right):
    """Render the layout measured from a seller's thumbnails, with OUR colours and art.

    The recipe holds proportions only (header / strip / footer / content), never
    pixels, so this reproduces the ARRANGEMENT a store uses — where the title band
    sits, how tall it is, whether a thin accent strip follows it, how much room the
    previews get — while every colour and every page in the result is ours.

    The header is a PAINTED BAND, not the canvas colour. Filling the whole canvas
    with the primary and drawing the title on it produces one flat region from y=0 to
    the previews, which measures back as no header at all — the rendered cover did not
    hold the proportions it was built from.
    """
    rc = S.s.get("recipe") or {}
    fh_total = H - FH
    # header 0 is meaningful ONLY when it was measured: a recipe that explicitly says
    # header 0.0 describes a bandless cover. A signature with NO recipe at all is
    # missing data, not a bandless design, so it keeps the normal banded default.
    has_recipe = "header" in rc
    raw_h = float(rc.get("header") or 0.0)
    banded = (raw_h > 0.0) or not has_recipe
    hh = int((max(0.10, min(0.45, raw_h if has_recipe else 0.22)) if banded else 0.22) * fh_total)
    sh = int(max(0.0, min(0.15, float(rc.get("strip") or 0.0))) * fh_total)
    ch = max(120, fh_total - hh - sh)

    lines = _title_lines(asset, S)
    c = Image.new("RGB", (W, H), S.bg)
    d = ImageDraw.Draw(c)

    # 1. header: a painted band when the source has one, otherwise type on the page.
    # Bandless covers must still carry the brand: the title is drawn in the primary, so
    # the store's main colour is present on the canvas. Without this a bandless cover
    # rendered entirely in page + ink and the store colour vanished (QA caught it).
    bandless = S.ink
    if not banded and contrast(S.primary, S.bg) >= 1.6:
        bandless = S.primary
    if banded:
        d.rectangle([0, 0, W, hh], fill=S.primary)
    ty = draw_title(c, (70, 26, W - 70, hh - (110 if sh == 0 else 92)), lines, S,
                    S.title_on_primary if banded else bandless)
    if sh == 0:
        # no strip in the reference -> the subtitle belongs INSIDE the header area
        sub = S.case(asset["sub"])
        size = 52
        while size > 18 and S.bf(size).getlength(sub) > W - 220:
            size -= 2
        sub_y = min(ty + 52, hh - 34)
        d.text((W / 2, sub_y), sub, font=S.bf(size),
               fill=S.title_on_primary if banded else bandless, anchor="mm")
    else:
        sub_y = hh
    # A bandless cover is type-only, so the brand colour needs a real element or the
    # cover reads as colourless. BUT if the source store has its own thin strip, that
    # strip IS the brand element — painting an extra bar on top of it invented a 5%
    # black block on a store whose real bands measure 0.8%.
    if not banded and bandless == S.primary and not sh:
        bar_h = max(28, int(fh_total * 0.050))
        bar_y = sub_y + 34
        d.rectangle([0, bar_y, W, bar_y + bar_h], fill=S.primary)
        # push the previews down so the bar never overlaps them
        hh = min(fh_total, max(hh, bar_y + bar_h + int(fh_total * 0.02)))
        ch = max(120, fh_total - hh - sh)

    # 2. subtitle strip: only when the SOURCE store actually has one. Its colour comes
    # from the measured band, not from the accent: this store's strip is BLACK, and
    # painting it in the badge yellow put the store's most rigid element in its seal
    # colour. A synthetic accent strip is never invented.
    if sh:
        # `strip_bg` is a hex string; `S.accent` is already an (r,g,b) tuple. Passing the
        # tuple back through rgb() threw and fell back to BLACK, so a green-striped source
        # rendered a black strip and the bug hid behind a store whose strip really is black.
        sb = rc.get("colors", {}).get("strip_bg")
        strip_fill = rgb(sb) if sb else S.accent
        strip_text = "#FFFFFF" if sum(strip_fill) < 380 else "#1F1F1F"
        d.rectangle([0, hh, W, hh + sh], fill=strip_fill)
        sub = S.case(asset["sub"])
        size = 54
        while size > 20 and S.bf(size).getlength(sub) > W - 200:
            size -= 2
        d.text((W / 2, hh + sh / 2), sub, font=S.bf(size), fill=strip_text, anchor="mm")

    # 3. content: the real pages, laid out on the tile grid measured from the store
    tl = rc.get("tiles") or {}
    cols = max(1, min(4, int(tl.get("cols") or rc.get("pages") or 1)))
    want = max(1, cols * max(1, min(2, int(rc.get("pages") or 1))) if cols > 1 else int(rc.get("pages") or 1))
    pages = [Image.open(base / p).convert("RGB") for p in asset["pages"]][:want]
    n = len(pages)
    rows = max(1, (n + cols - 1) // cols)
    pad = int(ch * 0.05); gap = int(ch * 0.04)
    cell_h = (ch - 2 * pad - gap * (rows - 1)) / float(rows)
    cell_w = (W - 2 * pad - gap * (cols - 1)) / float(cols)
    asp = pages[0].width / float(pages[0].height)
    ph_ = cell_h; pw_ = ph_ * asp
    if pw_ > cell_w:
        pw_ = cell_w; ph_ = pw_ / asp
    for i, p in enumerate(pages):
        r_, c_ = divmod(i, cols)
        x = pad + c_ * (cell_w + gap) + (cell_w - pw_) / 2
        y = hh + sh + pad + r_ * (cell_h + gap) + (cell_h - ph_) / 2
        if tl.get("shadow", True):
            sh_l = Image.new("L", c.size, 0)
            ImageDraw.Draw(sh_l).rectangle([x + 12, y + 18, x + pw_ + 12, y + ph_ + 18], fill=110)
            sh_l = sh_l.filter(ImageFilter.GaussianBlur(18))
            sc = tuple(int(v * 0.58) for v in S.primary)
            c = Image.composite(Image.new("RGB", c.size, sc), c, sh_l)
        c.paste(p.resize((int(pw_), int(ph_)), Image.LANCZOS), (int(x), int(y)))

    # 4. badge: a starburst/pill is often THE signature element of a cover, and this
    # template never drew one — every clone came out with the store's colours and bands
    # but none of its visual hook. Position comes from the measured badge corner, then
    # CLAMPED into the content area: placed by a naive header fraction it straddled the
    # black strip and the band bisected its bottom points.
    bpos = S.s.get("badge_pos") or "top-right"
    if S.s.get("badge", "pill") != "none" and bpos != "none":
        btx = asset.get("badge") or "20 PAGES"
        maxw = int(W * 0.34)
        r_pad = int(maxw / 2 + 40)                     # badge's outer radius + margin
        cx = W - r_pad if "right" in bpos else r_pad
        lo, hi = hh + sh + r_pad, fh_total - r_pad
        if hi < lo:                                    # tiny content area: sit under the header
            lo = hi = hh + sh + int(ch * 0.30)
        by = lo if "top" in bpos else hi
        badge(c, cx, by, str(btx), S, maxw, size=64)

    footer(c, H - FH, FH, S, right); return c

def _wrap_sub(sub, S, maxw, rows=3):
    """Split a subtitle into up to `rows` lines that fit `maxw` in the body font."""
    words = S.case(sub).split(); out, cur = [], ""
    for w_ in words:
        t = (cur + " " + w_).strip()
        if S.bf(50).getlength(t) > maxw and cur: out.append(cur); cur = w_
        else: cur = t
    out.append(cur)
    return out[:rows]

def _clean_page(rel, base, pw, ph, S, pad=0.045):
    """One real page laid on its own paper with a soft shadow — no desk photo, no hand.

    Used by interior-3up's secondary panes. The build's desk photos are shot with a child's hand
    in frame, so reusing the scene for a second pane showed a second hand on the same card.
    """
    pg = Image.open(Path(base) / rel).convert("RGB")
    c = Image.new("RGB", (pw, ph), S.bg if S is not None else (255, 255, 255))
    avail_w, avail_h = pw * (1 - 2 * pad), ph * (1 - 2 * pad)
    asp = pg.width / pg.height
    h = min(avail_h, avail_w / asp); w = h * asp
    x, y = (pw - w) / 2, (ph - h) / 2
    sh = Image.new("L", c.size, 0)
    ImageDraw.Draw(sh).rectangle([x + 8, y + 12, x + w + 8, y + h + 12], fill=110)
    sh = sh.filter(ImageFilter.GaussianBlur(14))
    bg = S.bg if S is not None else (255, 255, 255)
    sc = tuple(int(v * 0.55) for v in (rgb(bg) if isinstance(bg, str) else bg))
    c = Image.composite(Image.new("RGB", c.size, sc), c, sh)
    c.paste(pg.resize((max(1, int(w)), max(1, int(h))), Image.LANCZOS), (int(x), int(y)))
    return c


def _hand_zone(side, sw, sh):
    """Scene-pixel rectangle the hand and sleeve can occupy, from the scene's hand_side.

    hand_mask only measures skin that lies ON a sheet; the arm and sleeve run off the sheet to
    the photo edge, so the desk crop has to stay clear of the whole corner the hand comes from.
    The rectangles are deliberately generous: a crop that shows a stray sleeve is the exact
    "second hand" defect the side panes exist to avoid.
    """
    s = (side or "").strip().lower().replace("_", "-")
    x0, y0, x1, y1 = 0, 0, sw, sh
    if "right" in s: x0 = sw * 0.45
    if "left" in s: x1 = sw * 0.55
    if "bottom" in s: y0 = sh * 0.40
    if "top" in s: y1 = sh * 0.60
    if s in ("right", "left"):            # no vertical hint: the hand reaches in from below
        y0 = sh * 0.30
    if not s:                             # unknown side: keep the crop in the top half
        y0 = sh * 0.45
    return (x0, y0, x1, y1)


def _desk_crop(asset, base, pw, ph):
    """A pw x ph piece of this asset's desk photo with no paper and no hand in it, or None.

    interior-3up's side column sits on the same desk as the hero pane (wood, crayons, leaves),
    but the bank photos are shot with blank sheets and a child's hand in frame. The sheet corners
    are known (bank metadata or find_sheets) and so is the hand side, so the largest window of the
    pane's aspect that avoids both is cut out and scaled to the pane. Returns None when the photo
    has no usable clear desk, and the caller falls back to the plain background.
    """
    import numpy as np
    sc = asset.get("scene") or ""
    if not sc:
        return None
    try:
        scene = Image.open(Path(base) / sc).convert("RGB")
    except Exception:
        return None
    W0, H0 = scene.size
    quads = asset.get("corners")
    if not quads:
        try:
            quads = MC.find_sheets(scene, 2)
        except SystemExit:
            try:
                quads = MC.find_sheets(scene, 1)
            except SystemExit:
                return None
    k = 8                                     # search on a 1/8 grid: fast, and precise enough
    gw, gh = max(1, W0 // k), max(1, H0 // k)
    m = Image.new("L", (gw, gh), 0)
    dr = ImageDraw.Draw(m)
    for q in quads:
        dr.polygon([(x / k, y / k) for x, y in q], fill=255)
    m = m.filter(ImageFilter.MaxFilter(7))    # ~24px of clearance around each sheet (and its shadow)
    if MC.scene_hand(base, asset) is not False:
        hx0, hy0, hx1, hy1 = _hand_zone(asset.get("hand_side"), W0, H0)
        dr = ImageDraw.Draw(m)
        dr.rectangle([hx0 / k, hy0 / k, hx1 / k, hy1 / k], fill=255)
    bad = (np.asarray(m) > 0).astype(np.int64)
    ii = np.pad(bad.cumsum(0).cumsum(1), ((1, 0), (1, 0)))
    asp = pw / max(1.0, ph)
    best = None
    for hh in range(gh, max(4, int(gh * 0.12)) - 1, -2):
        ww = int(round(hh * asp))
        if ww < 2 or ww > gw:
            continue
        # every window of this size at once: forbidden-pixel count from the integral image
        s = ii[hh:, ww:] - ii[:-hh, ww:] - ii[hh:, :-ww] + ii[:-hh, :-ww]
        ok = np.argwhere(s <= 0.004 * hh * ww)
        if len(ok):
            # among equal-size windows prefer the one nearest the photo's edge corner: that is
            # where the props (pumpkins, crayons, leaves) are, rather than bare wood between sheets
            ys, xs = ok[:, 0], ok[:, 1]
            cx, cy = xs + ww / 2, ys + hh / 2
            edge = np.minimum(cx, gw - cx) + np.minimum(cy, gh - cy)
            i = int(np.argmin(edge))
            best = (int(xs[i]) * k, int(ys[i]) * k, ww * k, hh * k)
            break
    if not best:
        return None
    x, y, w, h = best
    crop = scene.crop((x, y, x + w, y + h)).resize((int(pw), int(ph)), Image.LANCZOS)
    if pw / max(1, w) > 1.6:                  # heavily upscaled: soften so it reads as depth, not blur
        crop = crop.filter(ImageFilter.GaussianBlur(1.2))
    return crop


def _kill_paper(im):
    """Replace a blank sheet in a wood crop so it does not read as a second page."""
    import numpy as np
    arr = np.asarray(im.convert("RGB")).astype(np.int16)
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
    paper = (r > 170) & (g > 170) & (b > 165) & ((np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)) < 42)
    if paper.mean() < 0.01 or paper.mean() > 0.85:
        return im
    # grow the mask so the sheet edge and its soft shadow go too
    from PIL import ImageFilter
    mk = Image.fromarray((paper.astype(np.uint8) * 255), "L").filter(ImageFilter.MaxFilter(9))
    paper = np.asarray(mk) > 0
    wood = arr[~paper]
    if len(wood) < 20:
        return im
    fill = np.median(wood, axis=0).astype(np.uint8)
    out = arr.copy()
    out[paper] = fill
    return Image.fromarray(out.astype(np.uint8))


def _wood_card(scene_path, base, pw, ph, which):
    """One card's wood classroom background. Three cards take three different windows."""
    wood = (176, 122, 72)
    pw, ph = int(pw), int(ph)
    try:
        scene = Image.open(Path(base) / scene_path).convert("RGB")
    except Exception:
        return Image.new("RGB", (pw, ph), wood)
    W, H = scene.size
    anchors = [(0.0, 0.0), (0.54, 0.0), (0.22, 0.02)]
    ax, ay = anchors[which % 3]
    asp = pw / max(1, ph)
    ww = max(8, int(W * 0.46))
    hh = max(8, int(ww / asp))
    # stay in the top of the photo: the hand and sleeve live in the bottom third
    hh = min(hh, max(8, int(H * 0.48)))
    ww = max(8, int(hh * asp))
    x = int(min(max(ax * (W - ww), 0), max(0, W - ww)))
    y = int(min(max(ay * H * 0.2, 0), max(0, H - hh)))
    crop = scene.crop((x, y, min(W, x + ww), min(H, y + hh))).resize((pw, ph), Image.LANCZOS)
    return _kill_paper(crop)


def _key_magenta(im):
    """Drop the flat backdrop. The name is historical; the colour is whatever the corner is."""
    import numpy as np
    arr = np.asarray(im.convert("RGB")).astype(np.int16)
    bg = arr[2, 2]
    dist = np.abs(arr - bg).sum(axis=2)
    alpha = np.clip((dist - 70) * 4, 0, 255).astype(np.uint8)
    alpha = np.asarray(Image.fromarray(alpha, "L").filter(ImageFilter.MinFilter(3)))
    out = np.dstack([arr.astype(np.uint8), alpha])
    rgba = Image.fromarray(out, "RGBA")
    bbox = rgba.getbbox()
    return rgba.crop(bbox) if bbox else rgba


def _prop_sprites():
    """Crayons, pens, and tape, keyed off the generated magenta sheet. Cached."""
    if getattr(_prop_sprites, "_cache", None) is not None:
        return _prop_sprites._cache
    src = ROOT / "shared" / "scenes" / "props" / "classroom-items-green.png"
    if not src.is_file():
        _prop_sprites._cache = []
        return []
    im = Image.open(src).convert("RGB")
    w, h = im.size
    cuts = [(0.0, 0.36), (0.34, 0.68), (0.64, 1.0)]
    sprites = []
    for a, b in cuts:
        part = _key_magenta(im.crop((int(w * a), 0, int(w * b), h)))
        if part.getbbox() and part.size[0] > 8:
            sprites.append(part)
    _prop_sprites._cache = sprites
    return sprites


DESK_CLEAN = ROOT / "shared" / "scenes" / "props" / "desk-clean.jpg"
# Photographed 3-sheet desk flat-lay: one big sheet left, two stacked right, classroom props
# (crayons, pencils, tape) along the TOP edge. Real pages are warped onto its sheets by
# MC.composite, so the props stay photographed on top of the paper instead of pasted back.
DESK_3SHEET = ROOT / "shared" / "scenes" / "props" / "desk-3sheet-wide.jpg"
# WOOD + CLASSROOM PROPS ONLY, no paper of its own. The template owns geometry (SLOTS_3UP) and
# composites the real pages at those exact slots; a photo that carried its own blank sheets dragged
# the layout to wherever it felt like placing them (left page 40% vs the reference's 46%, gutter
# 2.6% vs 15%), so it could never match the approved shot.
# BARE wood only — no props, no paper. The props are alpha-cut sprites composited on top, so a
# backdrop that also carries props duplicates every one of them: the photo's pens sat under the
# pages while the sprites sat on them, and the scene read as two overlapping desk setups.
DESK_PROPS = ROOT / "shared" / "scenes" / "props" / "desk-wood.jpg"
# Alpha-cut classroom props, pasted AFTER the pages so they lie ON TOP of the paper. They cannot
# come from the backdrop photo: whatever the photo has is under the pages by definition.
_PROP_DIR = ROOT / "shared" / "scenes" / "props"
PROP_CRAYONS = _PROP_DIR / "prop-crayons.png"
PROP_PENCILS = _PROP_DIR / "prop-pencils.png"
PROP_PEN = _PROP_DIR / "prop-pen.png"
PROP_TAPE = _PROP_DIR / "prop-tape.png"
# The sheet boxes measured on the approved screenshot, as fractions of the square. A page is
# fitted INSIDE its box at its own aspect ratio and centred (never stretched to the box), which
# is what the approved shot actually shows: the right boxes are taller than a letter page.
SLOTS_3UP = (
    (0.095, 0.324, 0.557, 0.901),
    (0.711, 0.309, 0.927, 0.590),
    (0.711, 0.631, 0.927, 0.915),
)
BAND_TOP, BAND_BOT = 0.278, 0.945
# White separators measured off the approved screenshot. Fractions of the band, not the canvas:
# a vertical rule between the columns and a horizontal rule between the two right sheets. They
# are the "interior separator" that makes the three pages read as three sheets, not one photo.
SEP_V_X, SEP_H_Y = 0.647, 0.611
# Thickness measured on the 800 px reference: the vertical rule is 9 px of x (513..521) and the
# horizontal rule 8 px of y (484..491). At 1600 that is 18 / 16 px. They are not pure white —
# they sample (251,244,238) and (249,255,255) — so a #FFF rule on warm wood reads as a painted
# line. Draw them in the reference's own cream and they read as light catching the paper edges.
SEP_W, SEP_H = 0.0112, 0.0100
SEP_RGB = (252, 248, 240)
SHEET_INSET = 0.965  # each sheet shrunk toward its centre so real wood shows in the gutters


def _slot_boxes(top, bot, W, n=3):
    """The screenshot's sheet boxes mapped into the live band under the strip and above the footer.

    Degrades by page count so a short asset never leaves a hollow slot: two pages stack both
    sheets in the right column, one page spans the whole band.
    """
    if n >= 3:
        raw = list(SLOTS_3UP)
    elif n == 2:
        raw = [SLOTS_3UP[0], (SLOTS_3UP[1][0], SLOTS_3UP[1][1], SLOTS_3UP[2][2], SLOTS_3UP[2][3])]
    else:
        raw = [(SLOTS_3UP[0][0], SLOTS_3UP[1][1], SLOTS_3UP[2][2], SLOTS_3UP[2][3])]
    span, ch = BAND_BOT - BAND_TOP, bot - top
    return [(int(x0 * W), int(top + (y0 - BAND_TOP) / span * ch),
             int(x1 * W), int(top + (y1 - BAND_TOP) / span * ch)) for x0, y0, x1, y1 in raw]


def _lay_page_box(c, rel, base, box, img=None):
    """Lay one real page inside box at its own aspect ratio, centred. Returns the page rect.

    Aspect is preserved: the old code stretched each page to the slot, so a 0.77 letter page
    came out squashed flat whenever the slot was wider than the paper.
    """
    pg = img if img is not None else Image.open(Path(base) / rel).convert("RGB")
    x0, y0, x1, y1 = box
    bw, bh = max(1, x1 - x0), max(1, y1 - y0)
    asp = pg.width / max(1, pg.height)
    h = bh if bw / asp >= bh else bw / asp
    w = h * asp
    w, h = max(1, int(w)), max(1, int(h))
    x, y = x0 + (bw - w) // 2, y0 + (bh - h) // 2
    sh = Image.new("L", c.size, 0)
    ImageDraw.Draw(sh).rectangle([x + 5, y + 9, x + w + 5, y + h + 9], fill=150)
    sh = sh.filter(ImageFilter.GaussianBlur(max(6, int(w * 0.035))))
    dark = Image.blend(c, Image.new("RGB", c.size, (40, 24, 12)), 0.45)
    c.paste(Image.composite(dark, c, sh), (0, 0))
    c.paste(pg.resize((w, h), Image.LANCZOS), (x, y))
    return (x, y, x + w, y + h)



def _lay_page(c, rel, base, box, pad=0.11):
    """Lay one real page flat inside box. Returns the page rectangle so props can overlap it."""
    pg = Image.open(Path(base) / rel).convert("RGB")
    bx0, by0, bx1, by1 = box
    bw, bh = bx1 - bx0, by1 - by0
    asp = pg.width / pg.height
    h = min(bh * (1 - 2 * pad), bw * (1 - 2 * pad) / asp)
    w = h * asp
    x, y = bx0 + (bw - w) / 2, by0 + (bh - h) / 2
    sh = Image.new("L", c.size, 0)
    ImageDraw.Draw(sh).rectangle([x + 6, y + 10, x + w + 6, y + h + 10], fill=150)
    sh = sh.filter(ImageFilter.GaussianBlur(12))
    dark = Image.blend(c, Image.new("RGB", c.size, (0, 0, 0)), 0.55)
    c.paste(Image.composite(dark, c, sh))
    c.paste(pg.resize((max(1, int(w)), max(1, int(h))), Image.LANCZOS), (int(x), int(y)))
    return (int(x), int(y), int(w), int(h))


def _topup_pages(base, pages, want=3):
    """Add distinct real activity pages from the same build until `pages` holds `want` of them.

    A build spec carries one page per asset, but interior-3up is a three-page grid, so without
    this the approved grid silently degraded to a single full-bleed page. Only real activity
    pages are used (p-01..p-activity_pages): answer keys sit after that and would show up as
    near-duplicates of a page already in the grid. Picks are SPREAD across the packet rather
    than the first few, so a grid never shows three near-identical early pages. Never invents a
    page - if the build is short, the layout's own 3->2->1 degrade takes over.
    """
    have = [str(p) for p in (pages or [])]
    if len(have) >= want:
        return have
    seen = {os.path.basename(p) for p in have}
    try:
        cj = json.loads((Path(base) / "content.json").read_text(encoding="utf-8"))
        n_real = int(cj.get("activity_pages") or 0)
    except Exception:
        n_real = 0
    if not n_real:
        return have
    avail = ["hi/p-%02d.png" % i for i in range(1, n_real + 1)
             if os.path.basename("hi/p-%02d.png" % i) not in seen
             and (Path(base) / ("hi/p-%02d.png" % i)).exists()]
    # spread: sample evenly across what is left so the panels look like different activities
    need = want - len(have)
    if avail and need > 0:
        step = max(1, len(avail) // (need + 1))
        picks = [avail[min(len(avail) - 1, step * (k + 1))] for k in range(need)]
        for p in picks:
            if p not in have:
                have.append(p)
    return have[:want]


def _desk3up_panel(pages, base, pw, ph, top):
    """Rectify the photographed desk onto the REFERENCE slots, then lay the real pages on it.

    Geometry is owned by SLOTS_3UP, not by the photo. Letting the generated photo decide where its
    sheets fall made the left page 40% wide with a 2.6% gutter where the reference has 46% and a
    15% gutter — different every generation, so it could never match. Here one homography maps the
    photo's sheet-union onto the reference's sheet-union, which pins the page boxes to the measured
    slots and leaves the wood and props stretched with them.
    """
    scene = Image.open(DESK_PROPS if DESK_PROPS.is_file() else DESK_3SHEET).convert("RGB")
    pgs = [Image.open(Path(base) / r).convert("RGB") for r in pages]
    # The photo is wood + props only; it never contributes geometry.
    sw, sh = scene.size
    k = max(pw / sw, ph / sh)
    nw, nh = max(1, int(sw * k)), max(1, int(sh * k))
    panel = scene.resize((nw, nh), Image.LANCZOS).crop(
        ((nw - pw) // 2, (nh - ph) // 2, (nw - pw) // 2 + pw, (nh - ph) // 2 + ph))
    # Exact reference slots: measured on the approved shot, never the photo's own sheet positions.
    q2 = []
    for (sx0, sy0, sx1, sy1) in SLOTS_3UP[:len(pgs)]:
        bx0, bx1 = sx0 * W, sx1 * W
        by0 = sy0 * W - top
        by1 = sy1 * W - top
        q2.append([(bx0, by0), (bx1, by0), (bx1, by1), (bx0, by1)])
    # NOTE: do not run MC.composite here. It derives the page's light map from PAPER pixels of the
    # scene, and this backdrop has no paper at all — so `ref` came out wood-brown and every page
    # rendered as a faint brown outline of itself. Lay the pages directly instead: true aspect,
    # centred, with a real contact shadow, then paste the props OVER them.
    out = panel
    for (pg, q) in zip(pgs, q2):
        x0 = min(p[0] for p in q); x1 = max(p[0] for p in q)
        y0 = min(p[1] for p in q); y1 = max(p[1] for p in q)
        _lay_page_box(out, None, None, (int(x0), int(y0), int(x1), int(y1)), img=pg)
    # Props ON TOP of the paper. They were part of the backdrop photo, so the pages painted straight
    # over them and they read as "under the pages". These are alpha-cut sprites pasted after the
    # pages, overlapping the top edges exactly like the reference shot.
    _props_on_top(out, q2, top)
    return out, q2


def _props_on_top(c, q2, top):
    """Paste classroom props ON the pages, but only clipping their outer edges.

    The first attempt put the props across the middle of the big page and covered 30% of it,
    reaching 66% down — the product sample became unreadable and the props became the hero. The
    reference covers roughly 5-10% of the left page and only clips its edges, so the page stays the
    subject. Each prop is therefore placed so it overhangs the paper by a small, bounded amount, and
    PROP_MAX_COVER is asserted rather than hoped for.
    """
    from PIL import ImageFilter
    if not q2:
        return
    L = q2[0]
    lx0 = min(p[0] for p in L); lx1 = max(p[0] for p in L)
    ly0 = min(p[1] for p in L); ly1 = max(p[1] for p in L)
    # (sprite, anchor x, anchor y, width fraction, rotate deg) — anchored so each prop SITS ON the
    # page edge: most of the body is on bare wood, a small part overlaps the paper.
    plan = []
    # Anchored ABOVE the page top edge so the prop body sits entirely on bare wood and only its
    # tip grazes the paper. Hanging them over the sheet covered the worksheet title and the
    # instruction line, which is the one thing a sample page must keep readable.
    if PROP_CRAYONS.is_file():
        plan.append((PROP_CRAYONS, lx0 + 0.020 * W, ly0 - 0.150 * W, 0.150, 14))
    if PROP_PENCILS.is_file():
        plan.append((PROP_PENCILS, lx1 - 0.105 * W, ly0 - 0.115 * W, 0.110, -20))
    if len(q2) >= 2:
        R = q2[1]
        rx1 = max(p[0] for p in R); ry0 = min(p[1] for p in R)
        rx0 = min(p[0] for p in R)
        if PROP_TAPE.is_file():
            plan.append((PROP_TAPE, rx1 - 0.055 * W, ry0 - 0.095 * W, 0.068, 0))
        if PROP_PEN.is_file():
            plan.append((PROP_PEN, rx0 - 0.020 * W, ry0 - 0.090 * W, 0.044, 24))
    for path, x, y, wfrac, deg in plan:
        sp = Image.open(path).convert("RGBA").rotate(deg, expand=True, resample=Image.BICUBIC)
        w = max(20, int(wfrac * W))
        h = max(14, int(sp.size[1] * w / sp.size[0]))
        sp = sp.resize((w, h), Image.LANCZOS)
        xy = (int(x), int(y))
        sh = Image.new("L", c.size, 0)
        sh.paste(sp.split()[3], (xy[0] + int(w * 0.02), xy[1] + int(h * 0.030)))
        sh = sh.filter(ImageFilter.GaussianBlur(max(3, w // 20))).point(lambda v: int(v * 0.42))
        c.paste(Image.composite(Image.new("RGB", c.size, (38, 22, 10)), c, sh), (0, 0))
        c.paste(sp, xy, sp)


def _separators(c, q2, top, bot, H):
    """The white rules the approved reference has between the sheets.

    q2 are quads in PANEL coordinates (the desk panel is pasted at y=top), so every y must be
    shifted by `top` before drawing — the horizontal rule used to land 410 px too high, under the
    subtitle strip, and the right pair read as one tall sheet instead of two.
    """
    if len(q2) < 3:
        return
    d = ImageDraw.Draw(c)
    w = max(6, int(W * SEP_W))
    # The rule sits where the REFERENCE measured it (x=0.647), not at a midpoint between whatever
    # the photo produced — the computed midpoint drifted (0.543, then 0.634) and never matched.
    vx = int(W * SEP_V_X)
    # Only the VERTICAL rule. The horizontal rule across the big image was removed on request —
    # there it cut straight through the large left page for no reason.
    d.rectangle([vx - w // 2, top, vx + w // 2, bot], fill=SEP_RGB)


def t_interior_3up(asset, base, S, H, right):
    """The approved screenshot: one big real page left, two stacked right, on a real desk photo.

    The pages are warped onto the photographed sheets of `desk-3sheet.jpg`, so the classroom
    props along its top edge (crayons, pencils, masking tape) stay photographed on top of the
    paper instead of being re-pasted from a mask. White separators between the sheets, straight
    edges, no frame — matching the reference.
    """
    lines = _title_lines(asset, S)
    d = ImageDraw.Draw
    title_h = S.hb(int(H * 0.198))
    SH = max(48, int(H * 0.071))
    HB = title_h + SH
    fh = max(48, int(H * 0.052 * float(S.s.get("footer_h_scale") or 1)))
    line = max(3, int(H * 0.006))
    top = HB + line
    bot = H - fh

    c = Image.new("RGB", (W, H), S.bg)
    pages = [p for p in (asset.get("pages") or [])][:3]
    asset["_hand"] = "off"
    asset["_hand_expected"] = False
    q2 = []
    # The photographed desk only makes sense with three pages: fewer pages would leave its unused
    # blank sheets showing as empty white paper. Degrade to bare wood + true-aspect pages instead.
    if len(pages) >= 3 and DESK_3SHEET.is_file():
        panel, q2 = _desk3up_panel(pages, base, W, bot - top, top)
        c.paste(panel, (0, top))
    elif DESK_CLEAN.is_file():
        # no photographed desk: bare wood, pages laid at true aspect. Never letterboxed.
        raw = Image.open(DESK_CLEAN).convert("RGB")
        sw, sh = raw.size
        scale = max(W / sw, (bot - top) / sh)
        nw, nh = max(1, int(sw * scale)), max(1, int(sh * scale))
        resized = raw.resize((nw, nh), Image.LANCZOS)
        c.paste(resized.crop(((nw - W) // 2, (nh - (bot - top)) // 2,
                              (nw - W) // 2 + W, (nh - (bot - top)) // 2 + (bot - top))), (0, top))
        for i, box in enumerate(_slot_boxes(top, bot, W, len(pages))):
            if i < len(pages):
                _lay_page_box(c, pages[i], base, box)

    d(c).rectangle([0, 0, W, title_h], fill=S.primary)
    draw_title(c, (int(W * 0.06), int(title_h * 0.08), int(W * 0.94), int(title_h * 0.92)),
               lines, S, S.title_on_primary)
    if S.s.get("badge", "pill") != "none":
        d(c).rectangle([0, title_h, W, HB], fill=S.accent)
        sub = S.case(asset["sub"])
        sz = int(SH * 0.46)
        f = S.bf(sz)
        while sz > 14 and f.getlength(sub) > W * 0.90:
            sz -= 2
            f = S.bf(sz)
        d(c).text((W / 2, title_h + SH / 2), sub, font=f, fill=S.accent_text, anchor="mm")
    d(c).rectangle([0, HB, W, top], fill=(255, 255, 255))
    if q2:
        _separators(c, q2, top, bot, H)
    else:
        # keep real ghost data from composite() when the desk ran; a clean layout has none
        MC.composite.ghosts = [0.0] * len(pages)

    footer(c, H - fh, fh, S, right)
    return c


RENDER = {"band-top": t_band_top, "band-bottom": t_band_bottom, "split-side": t_split_side,
          "full-photo-overlay": t_full_photo_overlay, "frame-border": t_frame_border, "minimal-clean": t_minimal_clean,
          "split-right": t_split_right, "diagonal-split": t_diagonal_split, "center-band": t_center_band,
          "corner-tabs": t_corner_tabs, "stacked-cards": t_stacked_cards, "badge-hero": t_badge_hero,
          "from-store": t_from_store, "interior-3up": t_interior_3up}

def render(asset, base, S: Style, grade_label, pages, H=W, pdf_page=False):
    right = f"{grade_label} • {pages} PAGES"
    random.seed(1)
    # Apply the operator's band heights for this render only. FH is a module global that every
    # template and footer() read directly, so it must be set before the template runs and restored
    # afterwards — a stale value would silently resize the next canvas (thumbs are 1600, the cover
    # page is 2070). band_h() must stay factored by H where the template already factored it.
    global FH
    saved_fh = FH
    ac = dict(asset)
    ac["_pdf_page"] = bool(pdf_page)      # the portrait PDF page 1, not a listing asset
    try:
        FH = S.fhb(H)
        c = RENDER[S.template](ac, base, S, H, right)
    finally:
        FH = saved_fh
    for k in ("_hand", "_hand_expected", "_frame", "_printed_boxes", "_panel",
              "_scene_swapped_from", "_paperless_scene"):   # photo() records these on the copy
        if k in ac: asset[k] = ac[k]
    # Footer at the top: every template composes its footer into the band at the BOTTOM of the
    # canvas (y = H-FH). Moving it is therefore one canvas operation: lift the content, drop the
    # band above it, and redraw the footer there — no template needs to know. The cover-page
    # render is H=2070 pre-resize, so the shift is measured on the real canvas, not on W.
    if S.footer_pos == "top":
        c = _footer_to_top(c, H, right, S, S.fhb(H))
    if S.s.get("frame", True):
        ImageDraw.Draw(c).rectangle([0, 0, W - 1, H - 1], outline=S.ink, width=6)
    return c


def _footer_to_top(c, H, right, S, fh):
    """Move the rendered footer band from the bottom edge to the top edge.

    A pure translation: the band is cut from the bottom, the content slides down by
    exactly fh, and the band is pasted in the space that opens at the top. Content
    height is H-fh and it is pasted at y=fh, so it covers the canvas exactly — no
    pixel is lost, cropped or resized. (The templates all reserve the footer band at
    y=H-fh and draw nothing else there, which is what makes this safe.)

    fh is passed in rather than read from the module global: at this point render() has already
    restored FH, and using the restored value here would move the band by the wrong amount.
    """
    try:
        band = c.crop((0, H - fh, W, H))
        out = c.crop((0, 0, W, H - fh))
        full = Image.new("RGB", (W, H), S.bg)
        full.paste(band, (0, 0))
        full.paste(out, (0, fh))
        return full
    except Exception:
        return c

def render_set(spec: dict, base: Path, out: Path, sig: dict, store: str, only=None, extra_dirs=()):
    """Writes cover.png, thumb-1..4.png (1600), *-820 previews, cover-page.png (1632x2112), _qa.json."""
    S = Style(sig, store, extra_dirs); out.mkdir(parents=True, exist_ok=True); qa = {}
    for a in spec["assets"]:
        if only and a["name"] not in only: continue
        im = render(a, base, S, spec["grade_label"], spec["pages"])
        im.save(out / f"{a['name']}.png", optimize=True); im.resize((820, 820), Image.LANCZOS).save(out / f"{a['name']}-820.png")
        qa[a["name"]] = {"title": a["title"].replace("|", " "), "strip": a["sub"], "style": "signature", "template": S.template,
                         "hand": a.get("_hand", "off"), "hand_expected": a.get("_hand_expected", False), "frame": a.get("_frame", []), "panels": [{"scene": a.get("scene", ""), "scene_used": a.get("_paperless_scene") or a.get("scene", ""),
                                    "pages": a["pages"],
                                    "printed": a.get("_printed_boxes") or [],
                                    "panel": list(a.get("_panel") or []),
                                    "ghost": getattr(MC.composite, "ghosts", [])}]}
        if a["name"] == "cover":
            cp = MC.cover_page_asset(spec, a, base)          # never the same interior page as the cover
            cp = dict(cp)
            # The grid tops the cover up to three pages, but PDF page 1 must be ONE page: reusing
            # the grid made the cover page repeat pages the listing cover already shows, which mqa
            # correctly flags as "cover-page shows the cover's own page".
            if pageprint.aracraft_desk(S.s, S.store):
                cp["pages"] = list(a["pages"])
            elif S.template == "interior-3up":
                # PDF page 1 is the listing cover, so it keeps the same three cards.
                cp["pages"] = list(a.get("pages") or [])[:3]
            elif spec.get("cover_page_pages"):
                cp["pages"] = list(spec["cover_page_pages"])[:1]
            else:
                # Page 1 must be the page the listing cover LEADS with (the grid's hero slot), since
                # that is what a buyer reads as "the cover". The grid may show three pages; the PDF
                # page shows the one the cover leads on.
                cp["pages"] = [a["pages"][0]]
            im2 = render(cp, base, S, spec["grade_label"], spec["pages"], H=2070, pdf_page=True)
            im2.resize((1632, 2112), Image.LANCZOS).save(out / "cover-page.png", optimize=True)
            qa["cover-page"] = {"title": cp["title"].replace("|", " "), "strip": cp["sub"], "style": "signature",
                                "template": S.template, "pages": cp["pages"], "cover_pages": a["pages"], "hand": cp.get("_hand", "off"), "hand_expected": cp.get("_hand_expected", False), "frame": cp.get("_frame", [])}
    # record the palette the set was RENDERED with: QA has to grade the artifact, not the shell env
    col = S.s["colors"]
    rec = {"store": (store or "My Store").upper(), "copyright": (store or "My Store"),
           "style": "signature", "template": S.template, "header": col.get("primary"), "pill": col.get("accent"),
           "cream": col.get("background"), "ink": col.get("ink"), "footer_bg": col.get("footer_bg"),
           "footer": S.s.get("footer", "split"), "footer_pos": S.footer_pos}
    qa["brand"] = rec
    (out / "_qa.json").write_text(json.dumps(qa, indent=1), encoding="utf-8")
    (out / "_coral.json").write_text(json.dumps({"style": "signature", "template": S.template, "brand": rec,
                                                 "assets": [k for k in qa if k != "brand"]}, indent=1), encoding="utf-8")
    return S
