"""Oak & Wonder v10 marketing set (DEFAULT for the studio): cover + 4 thumbnails in the approved Canva "v10" look.

  tools/ow marketing_v10 build/<slug>/marketing-coral.json [out_dir] [--size 1600]
  tools/ow thumbs build/<slug>                  # same renderer through the thumbs CLI (v10 is the default style)

The Canva template "TpT Cover Template v10" (see shared/scenes/cover-v10/README.md) is the DESIGN MASTER. Builds run on
the VPS without Canva, so this module reproduces it pixel-for-pixel from the same numbers (2000x2000 design units):
  band #FF4316 (0-587) + 8px white line, 180px white Chewy title (2 lines), lime #E6FF2E pill (1000x130, r65) with
  100px black Chewy text, big honey-wood hand panel (1194x1311) + 10px white dividers + two honey desk panels with a
  flat page each (3 stepped #140a04 shadows), 97px footer (white left "OAK & WONDER STUDIO", charcoal right
  "<GRADE> * <N> PAGES", 60px Barlow Condensed Bold), 14px #282828 frame.
The four thumbnails use the same chrome and panels, one per purpose:
  thumb-1 WHAT'S INCLUDED  two pages side by side on honey desks
  thumb-2 LOOK INSIDE      the hand panel colouring one page + a second page on the desk
  thumb-3 ANSWER KEYS      an activity page and its key (or two practice pages) on honey desks
  thumb-4 SKILLS INSIDE    a page on the desk + the (mirrored) hand panel colouring the sample page
cover-page.png (PDF page 1, 1632x2112) is the same look in portrait.
Output files / JSON match marketing_coral, so mqa, swap_page1 and autobuild need no changes.
Assets: shared/scenes/cover-v10/ (hand photo + two honey desks), tools/oakwonder/fonts (Chewy, Barlow Condensed).
Deterministic: same build -> same pixels. Only numpy + Pillow.
"""
from __future__ import annotations
import argparse, json, os, sys, tempfile
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
try:
    from . import hand_panel as HP
except ImportError:
    sys.path.insert(0, str(HERE)); import hand_panel as HP

D = 2000                                  # design units (the Canva page is 2000x2000)
BAND = (255, 67, 22); LIME = (230, 255, 46); CHAR = (40, 40, 40); WHITE = (255, 255, 255); SHADOW = (20, 10, 4)
FRAME = 14; FOOT = 97; LINE = 8
TITLE_PX = 180; PILL_PX = 100; FOOT_PX = 60
STUDIO = "OAK & WONDER STUDIO"
OUT_SIZE = 1600                           # what the pipeline (mqa) expects for the five marketing assets
COVER_PAGE_SIZE = (1632, 2112)


class FitError(Exception):
    pass


# ------------------------------------------------------------------ assets
def _find(rel):
    for base in (HERE.parents[1], Path(os.environ.get("OAK_ROOT") or "."), Path("/opt/tpt/TPT")):
        p = base / rel
        if p.is_file(): return p
    raise FileNotFoundError("v10 asset missing: %s (expected in shared/scenes/cover-v10 or tools/oakwonder/fonts)" % rel)

def _font_path(name):
    for d in (HERE / "fonts", HERE.parents[1] / "tools" / "oakwonder" / "fonts", Path("/opt/tpt/TPT/tools/oakwonder/fonts")):
        if (d / name).is_file(): return str(d / name)
    raise FileNotFoundError("font %s not found in tools/oakwonder/fonts" % name)

_FC = {}
def font(name, size):
    k = (name, round(size, 1))
    if k not in _FC: _FC[k] = ImageFont.truetype(_font_path(name), float(size))
    return _FC[k]
CHEWY = "Chewy-Regular.ttf"; BARLOW = "BarlowCondensed-Bold.ttf"

_IC = {}
def _img(rel):
    if rel not in _IC: _IC[rel] = Image.open(_find(rel)).convert("RGB")
    return _IC[rel]
def desk(which): return _img("shared/scenes/cover-v10/desk_%s_honey%s.jpg" % (("top", "_matched") if which == "top" else ("bottom", "")))
def hand_photo(): return str(_find("shared/scenes/cover-v10/photo_honey_clean_src.png"))


# ------------------------------------------------------------------ text (Canva places a text box: baseline = top + ascent)
def text_w(t, f, sp=0.0): return sum(f.getlength(c) for c in t) + sp * (len(t) - 1)

def fit(name, t, maxw, size, floor, sp_em=0.0):
    s = float(size)
    while s >= floor:
        f = font(name, s)
        if text_w(t, f, sp_em * s) <= maxw: return f
        s -= 1
    raise FitError("text does not fit: %r in %dpx" % (t, maxw))

def draw_text(d, t, f, fill, left, top, boxw, align="center", sp_em=0.0, faux=0.0, dy=0.0):
    sp = sp_em * f.size
    w = text_w(t, f, sp)
    x = left + (boxw - w) / 2 if align == "center" else (left if align == "start" else left + boxw - w)
    base = top + f.getmetrics()[0] + dy
    for c in t:
        d.text((x, base), c, font=f, fill=fill, anchor="ls", stroke_width=faux, stroke_fill=fill)
        x += f.getlength(c) + sp


# ------------------------------------------------------------------ pieces
def desk_panel(which, w, h, scale=None, x0=0.0, y0=0.0, flip=False, fill_w=None):
    """A w x h piece of a honey desk photo. scale=None -> the whole photo fitted to the panel height (cover style)."""
    src = desk(which); sw, sh = src.size
    if scale is None:
        s = h / sh; im = src.resize((round(sw * s), h), Image.LANCZOS)
        out = Image.new("RGB", (w, h)); out.paste(im, (round((w - im.width) / 2), 0)); return out
    cw, ch = w / scale, h / scale
    x0 = min(max(0, x0), sw - cw); y0 = min(max(0, y0), sh - ch)
    im = src.crop((round(x0), round(y0), round(x0 + cw), round(y0 + ch))).resize((w, h), Image.LANCZOS)
    return im.transpose(Image.FLIP_LEFT_RIGHT) if flip else im

def add_page(panel, page_path, x, y, w, h):
    """One flat page with the template's three stepped shadows (#140a04 at .16/.24/.38). (x,y,w,h) = the page rect."""
    k = w / 386.0
    ov = Image.new("RGBA", panel.size, (0, 0, 0, 0)); d = ImageDraw.Draw(ov)
    for dx, dy, dw, dh, op, r in ((6, 10, 10, 12, .16, 30), (3, 6, 4, 6, .24, 14), (1, 2, 1, 3, .38, 0)):
        box = [x + dx * k, y + dy * k, x + (dx + 0) * k + w + dw * k - 1, y + dy * k + h + dh * k - 1]
        d.rounded_rectangle(box, radius=r * k, fill=SHADOW + (round(255 * op),))
    base = panel.convert("RGBA"); base.alpha_composite(ov)
    pg = Image.open(page_path).convert("RGB").resize((round(w), round(h)), Image.LANCZOS)
    base.paste(pg, (round(x), round(y)))
    panel.paste(base.convert("RGB"))
    return [round(x), round(y), round(w), round(h)]

_HC = {}
def hand_panel_img(page_path, w, h, flip=False):
    """(panel image at w x h, sheet bbox in panel coords) - the hand photo with the worksheet mapped onto its sheet."""
    key = (str(page_path), w, h, flip)
    if key in _HC: return _HC[key]
    photo = hand_photo(); tmp = tempfile.mkdtemp(prefix="hp_")
    if flip:
        fp = os.path.join(tmp, "flip.png"); Image.open(photo).convert("RGB").transpose(Image.FLIP_LEFT_RIGHT).save(fp); photo = fp
    outp = os.path.join(tmp, "panel.png")
    info = HP.build(str(page_path), outp, photo, None, 20)
    im = Image.open(outp).convert("RGB"); sx = w / im.width; sy = h / im.height
    cs = np.array(info["corners"]); x0 = 20
    bw = (cs[:, 0].max() - cs[:, 0].min()) * sx; bh = (cs[:, 1].max() - cs[:, 1].min()) * sy
    bx = max(0, round((cs[:, 0].min() - x0) * sx)); by = max(0, round(cs[:, 1].min() * sy))
    bb = [bx, by, min(round(bw), w - bx), min(round(bh), h - by)]
    im = im.resize((w, h), Image.LANCZOS)
    if (w, h) == (1194, 1311):          # the Canva template draws this panel with a 1px down/right offset (image box 1312 tall at top -0.5)
        a = np.pad(np.asarray(im), ((1, 0), (1, 0), (0, 0)), mode="edge")[:h, :w]; im = Image.fromarray(a)
    _HC[key] = (im, bb)
    return _HC[key]


# ------------------------------------------------------------------ chrome shared by every asset
def chrome(W, H, title_lines, sub, right, band_h, line_y, top_t, pitch, pill_t, panel_top, panel_bot):
    """Canvas with band, white line, footer, pill and text. Returns (image, draw-later callback list)."""
    c = Image.new("RGB", (W, H), WHITE); d = ImageDraw.Draw(c)
    d.rectangle([0, 0, W, band_h - 1], fill=BAND)
    d.rectangle([0, line_y, W, line_y + LINE - 1], fill=WHITE)
    return c

def finish(c, title_lines, sub, right, top_t, pitch, pill_t):
    W, H = c.size; d = ImageDraw.Draw(c)
    fy = H - FOOT
    d.rectangle([0, fy, W // 2 - 1, H], fill=WHITE); d.rectangle([W // 2, fy, W, H], fill=CHAR)
    d.rectangle([0, fy - 3, W // 2 - 1, fy + 4], fill=CHAR)
    # pill (grows only when the line is long: 1000 wide at 100px for "NO PREP K PACKET")
    maxw = W - 2 * 75 - 160
    fp = fit(CHEWY, sub, maxw, PILL_PX * 0.96, 52)
    tw = text_w(sub, fp)
    pw = max(1000, min(W - 2 * 75, tw + 2 * 100)); px = (W - pw) / 2
    d.rounded_rectangle([px, pill_t, px + pw - 1, pill_t + 130 - 1], radius=65, fill=LIME)
    d.rectangle([0, 0, W - 1, H - 1], outline=CHAR, width=FRAME)
    # title (white, faux-bold like Canva's "bold" on Chewy)
    for i, ln in enumerate(title_lines):          # each line is fitted on its own, like the template (line 1 shrinks, line 2 stays 180)
        ft = fit(CHEWY, ln, W - 2 * 75, TITLE_PX, 90)
        draw_text(d, ln, ft, WHITE, 75, top_t + i * pitch, W - 150, "center", 0, faux=ft.size * 0.012)
    draw_text(d, sub, fp, (0, 0, 0), px, pill_t + 5, pw, "center", 0, faux=0)
    ff = fit(BARLOW, right, W / 2 - 150, FOOT_PX, 30, 0.02)
    draw_text(d, STUDIO, ff, CHAR, 75, fy + 5.5, W / 2 - 150, "start", 0.02, faux=0.8)
    draw_text(d, right, ff, WHITE, W / 2 + 75, fy + 5.5, W / 2 - 150, "end", 0.02, faux=0.8)
    return c


# ------------------------------------------------------------------ the five assets
def cover_img(a, base, spec):
    """The template, element for element."""
    W = H = D; pages = [str(base / p) for p in a["pages"]]
    hero = pages[0]; p2 = pages[1] if len(pages) > 1 else pages[0]; p3 = pages[2] if len(pages) > 2 else p2
    two = a["title"].split("|"); c = chrome(W, H, two, a["sub"], spec["_right"], 587, 587, 14, 173, 390, 592, 1903)
    hp, bb = hand_panel_img(hero, 1194, 1311)
    c.paste(hp, (0, 592))
    # the template places the whole photo at left -7.3 with width 810.6 (a 2% overscan); same here
    t = desk("top").resize((811, 650), Image.LANCZOS).crop((7, 0, 803, 650)); b = desk("bottom").resize((811, 650), Image.LANCZOS).crop((7, 0, 803, 650))
    r2 = add_page(t, p2, 205, 75, 386, 500); r3 = add_page(b, p3, 205, 75, 386, 500)
    c.paste(t, (1204, 592)); c.paste(b, (1204, 1253))
    d = ImageDraw.Draw(c)
    d.rectangle([1194, 592, 1203, 1902], fill=WHITE); d.rectangle([1204, 1242, 1999, 1252], fill=WHITE)
    c = finish(c, two, a["sub"], spec["_right"], 14, 173, 390)
    panels = [{"scene": "v10/hand", "pages": [a["pages"][0]], "printed": [bb], "panel": [1194, 1311]},
              {"scene": "v10/desk-top", "pages": [a["pages"][1 % len(a["pages"])]], "printed": [r2], "panel": [796, 650]},
              {"scene": "v10/desk-bottom", "pages": [a["pages"][2 % len(a["pages"])]], "printed": [r3], "panel": [796, 650]}]
    return c, panels, True

BAND_T = 470; AREA_T = BAND_T + LINE - 2      # thumbs: shorter band (one title line), panels start just under the white line

def _thumb_base(a, spec):
    W = H = D
    return chrome(W, H, [a["title"]], a["sub"], spec["_right"], BAND_T, BAND_T, 40, 0, 270, AREA_T, H - FOOT)

def _desk_page_panel(which, w, h, pg, ph_frac=0.71, flip=False, x0=130, dyc=0, w_frac=0.78):
    p = desk_panel(which, w, h, 0.89, x0, 0, flip).copy()
    pw_ = min(round(w * w_frac), round(h * ph_frac * 0.7727)); ph_ = round(pw_ / 0.7727)
    r = add_page(p, pg, (w - pw_) // 2 + dyc, (h - ph_) // 2, pw_, ph_)
    return p, r

def thumb_two_up(a, base, spec, swap=False, flip=False):
    pg = [str(base / p) for p in a["pages"]]; pg = pg + pg[:1] if len(pg) < 2 else pg
    c = _thumb_base(a, spec); h = D - FOOT - AREA_T; w = 995
    ds = ("bottom", "top") if swap else ("top", "bottom")
    lp, lr = _desk_page_panel(ds[0], w, h, pg[0], flip=flip); rp, rr = _desk_page_panel(ds[1], w, h, pg[1], flip=not flip)
    c.paste(lp, (0, AREA_T)); c.paste(rp, (w + 10, AREA_T))
    ImageDraw.Draw(c).rectangle([w, AREA_T, w + 9, D - FOOT - 1], fill=WHITE)
    c = finish(c, [a["title"]], a["sub"], spec["_right"], 40, 0, 270)
    return c, [{"scene": "v10/desk-" + ds[0], "pages": [a["pages"][0]], "printed": [lr], "panel": [w, h]},
               {"scene": "v10/desk-" + ds[1], "pages": [a["pages"][1 % len(a["pages"])]], "printed": [rr], "panel": [w, h]}], False

def thumb_hand_plus(a, base, spec, hand_left=True):
    pg = [str(base / p) for p in a["pages"]]; pg = pg + pg[:1] if len(pg) < 2 else pg
    c = _thumb_base(a, spec); h = D - FOOT - AREA_T; hw = round(h * 1194 / 1311); rw = D - hw - 10
    hp, bb = hand_panel_img(pg[0], hw, h, flip=not hand_left)
    dp, dr = _desk_page_panel("bottom" if hand_left else "top", rw, h, pg[1], ph_frac=0.78, x0=700 if hand_left else 900, flip=not hand_left, w_frac=0.86)
    if hand_left:
        c.paste(hp, (0, AREA_T)); c.paste(dp, (hw + 10, AREA_T)); gx = hw
    else:
        c.paste(dp, (0, AREA_T)); c.paste(hp, (rw + 10, AREA_T)); gx = rw
    ImageDraw.Draw(c).rectangle([gx, AREA_T, gx + 9, D - FOOT - 1], fill=WHITE)
    c = finish(c, [a["title"]], a["sub"], spec["_right"], 40, 0, 270)
    pan = [{"scene": "v10/hand", "pages": [a["pages"][0]], "printed": [bb], "panel": [hw, h]},
           {"scene": "v10/desk", "pages": [a["pages"][1 % len(a["pages"])]], "printed": [dr], "panel": [rw, h]}]
    return c, (pan if hand_left else pan[::-1]), True

def cover_page_img(a, base, spec):
    """PDF page 1, portrait: band + hand panel + footer."""
    W = D; H = round(D * COVER_PAGE_SIZE[1] / COVER_PAGE_SIZE[0]); pages = [str(base / p) for p in a["pages"]]
    two = a["title"].split("|"); c = chrome(W, H, two, a["sub"], spec["_right"], 587, 587, 14, 173, 390, 592, H - FOOT)
    h = H - FOOT - 592; hp, _ = hand_panel_img(pages[0], D, round(D * 1311 / 1194))
    top = (hp.height - h) // 2; c.paste(hp.crop((0, top, D, top + h)), (0, 592))
    c = finish(c, two, a["sub"], spec["_right"], 14, 173, 390)
    return c.resize(COVER_PAGE_SIZE, Image.LANCZOS)


# ------------------------------------------------------------------ cover's two extra pages
def _score(path, typ):
    im = Image.open(path).convert("L"); im.thumbnail((170, 220)); a = np.asarray(im, np.float32) / 255.0; h = a.shape[0]
    body = a[int(h * .14):int(h * .94), int(a.shape[1] * .04):int(a.shape[1] * .96)]
    s = max(0.0, 1.0 - abs(float((body < .78).mean()) - .15) / .15)
    mid = body[int(body.shape[0] * .25):int(body.shape[0] * .8)]
    s += .35 * min(1.0, float((mid < .5).mean()) / .10)
    if typ in {"color_by_code", "dot_to_dot", "addition_pictures", "count_and_write", "ten_frames", "picture_graph"}: s += .35
    if typ in {"reading_comprehension", "list_writing", "fill_in_the_blank", "trace_sentences", "sequence_123"}: s -= .5
    return s

def cover_pages(base, spec):
    """Hero (spec's cover page) + two striking pages no other asset shows, distinct activity types, never a key."""
    cov = next(a for a in spec["assets"] if a["name"] == "cover")
    want = (spec.get("cover_extra_pages") or [x for x in os.environ.get("OAK_V10_COVER_PAGES", "").split(",") if x.strip()])
    if len(want) >= 2: return [cov["pages"][0]] + ["hi/p-%02d.png" % int(p) for p in want[:2]]
    C = json.loads((base / "content.json").read_text(encoding="utf-8")); M = json.loads((base / "meta.json").read_text(encoding="utf-8"))
    toc = [int(r[0]) for r in M["TOC"]]; acts = C.get("activities") or []
    used = {p for a in spec["assets"] for p in a["pages"]}
    cand = [(p, a.get("type")) for p, a in zip(toc, acts) if "hi/p-%02d.png" % p not in used]
    if len(cand) < 2: cand = [(p, a.get("type")) for p, a in zip(toc, acts) if "hi/p-%02d.png" % p != cov["pages"][0]]
    rk = sorted(((_score(base / ("hi/p-%02d.png" % p), t), -i, p, t) for i, (p, t) in enumerate(cand)), reverse=True)
    out, types = [], set()
    for s, _, p, t in rk:
        if len(out) < 2 and t not in types: out.append(p); types.add(t)
    for s, _, p, t in rk:
        if len(out) < 2 and p not in out: out.append(p)
    while len(out) < 2: out.append(int(cov["pages"][0][-6:-4]))
    return [cov["pages"][0]] + ["hi/p-%02d.png" % p for p in out[:2]]


# ------------------------------------------------------------------ switch + cache key
def use_v10():
    """v10 is Oak & Wonder Studio's cover set. Other stores' brands keep their own look; OAK_COVER_STYLE=coral turns it off."""
    if os.environ.get("OAK_COVER_STYLE", "v10").strip().lower() != "v10": return False
    try:
        from . import brand_profile as BP
        name = (BP.active().get("store_name") or "Oak & Wonder Studio").strip()
    except Exception:
        name = "Oak & Wonder Studio"
    return name.lower() == "oak & wonder studio"

def assets_fingerprint():
    import hashlib
    h = hashlib.sha256()
    for rel in ("shared/scenes/cover-v10/photo_honey_clean_src.png", "shared/scenes/cover-v10/desk_top_honey_matched.jpg",
                "shared/scenes/cover-v10/desk_bottom_honey.jpg"):
        try: h.update(_find(rel).read_bytes())
        except FileNotFoundError: h.update(b"missing " + rel.encode())
    for n in (CHEWY, BARLOW):
        try: h.update(Path(_font_path(n)).read_bytes())
        except FileNotFoundError: h.update(b"missing " + n.encode())
    return h.hexdigest()


# ------------------------------------------------------------------ entry point
def render(spec_path, out=None, size=OUT_SIZE):
    """Render the set described by a spec file (thumbs.derive's). The one entry point builds call."""
    sp = Path(spec_path).resolve(); S = json.loads(sp.read_text(encoding="utf-8")); base = sp.parent
    out = Path(out) if out else base / S.get("out_dir", "marketing"); out.mkdir(parents=True, exist_ok=True)
    grade = str(S.get("grade_label") or "K").upper().replace("KINDERGARTEN", "K").replace("PRESCHOOL", "PREK")
    S["_right"] = "%s \u2022 %d PAGES" % (grade, int(S["pages"]))
    by = {a["name"]: a for a in S["assets"]}
    by["cover"]["pages"] = cover_pages(base, S)
    plan = {"cover": (cover_img, {}), "thumb-1": (thumb_two_up, {}),
            "thumb-2": (thumb_hand_plus, {"hand_left": True}),
            "thumb-3": (thumb_two_up, {"swap": True, "flip": True}),
            "thumb-4": (thumb_hand_plus, {"hand_left": False})}
    rec, qa = [], {}
    brand = {"store": "Oak & Wonder Studio", "copyright": "Oak & Wonder Studio", "style": "studio", "header": "#FF4316",
             "pill": "#E6FF2E", "cream": "#FFFFFF", "ink": "#282828"}
    for name in ("cover", "thumb-1", "thumb-2", "thumb-3", "thumb-4"):
        a = by[name]; fn, kw = plan[name]
        im, panels, hand = fn(a, base, S, **kw) if kw else fn(a, base, S)
        fin = im.resize((size, size), Image.LANCZOS) if size != D else im
        fin.save(out / ("%s.png" % name), optimize=True); fin.resize((820, 820), Image.LANCZOS).save(out / ("%s-820.png" % name), optimize=True)
        hb = round((587 if name == "cover" else BAND_T) * size / D)
        title = a["title"].replace("|", " ")
        rec.append({"asset": name, "title": title, "sub": a["sub"], "header_h": hb, "hand": "on" if hand else "off",
                    "hand_expected": bool(hand), "frame": [], "scene": "v10", "pages": a["pages"], "ghost": [], "panels": panels})
        qa[name] = {"title": title, "strip": a["sub"], "style": "coral", "header_h": hb, "hand": "on" if hand else "off",
                    "hand_expected": bool(hand), "frame": [], "panels": panels}
        print("ok", out / ("%s.png" % name))
    qa["brand"] = brand
    cp = dict(by["cover"]); cp["title"] = by["cover"]["title"]
    cpim = cover_page_img(cp, base, S); cpim.save(out / "cover-page.png", optimize=True)
    qa["cover-page"] = {"title": cp["title"].replace("|", " "), "strip": cp["sub"], "style": "coral", "pages": by["cover"]["pages"][:1],
                        "cover_pages": by["cover"]["pages"], "hand": "on", "hand_expected": True, "frame": []}
    print("ok", out / "cover-page.png", "(PDF page 1)")
    (out / "_coral.json").write_text(json.dumps({"style": "v10", "brand": brand, "assets": rec}, indent=1), encoding="utf-8")
    (out / "_qa.json").write_text(json.dumps(qa, indent=1), encoding="utf-8")
    return {"spec": S, "out": out, "rec": rec, "qa": qa, "style": "v10"}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="tools/ow marketing_v10")
    ap.add_argument("spec"); ap.add_argument("out", nargs="?"); ap.add_argument("--size", type=int, default=OUT_SIZE)
    a = ap.parse_args(argv); render(a.spec, a.out, a.size); return 0


if __name__ == "__main__":
    sys.exit(main())
