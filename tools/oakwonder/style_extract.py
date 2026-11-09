"""Analyze a store's reference thumbnails (+ free-text preferences) into a signature look.

Colours: pixel clustering (MEDIANCUT) by region, with contrast checks.
Layout + font *category*: one cheap Gemini text/vision call (flash-lite, never image
generation). The result is mapped onto installed fonts and the closest layout template.
Nothing from the references (logos, text, artwork) is ever copied - only colours and
abstract treatment choices. Usage: python -m oakwonder.style_extract [--prefs "..."] ref1.png ...
"""
from __future__ import annotations
import colorsys, io, json, re, sys
from pathlib import Path
from PIL import Image

from . import layouts as L

MODELS = ("gemini-2.5-flash-lite", "gemini-3.5-flash-lite")
FONT_MAP = {  # category -> (title font candidates, body font)
    "condensed-sans": (["Anton", "Bebas Neue", "Oswald"], "Poppins"),
    "rounded": (["Fredoka", "Baloo2", "Nunito"], "Nunito"),
    "geometric-sans": (["Poppins", "Montserrat"], "Poppins"),
    "script": (["Pacifico"], "Poppins"),
    "slab": (["RobotoSlab"], "Montserrat"),
    "handwritten": (["PatrickHand", "AmaticSC"], "PatrickHand"),
    "playful-display": (["LilitaOne", "Chewy", "Baloo2"], "Nunito"),
}
POS_TO_TEMPLATE = {"top": "band-top", "bottom": "band-bottom", "left": "split-side", "right": "split-side",
                   "overlay": "full-photo-overlay", "frame": "frame-border", "none": "minimal-clean"}

def _hex(c): return "#%02X%02X%02X" % tuple(int(v) for v in c[:3])
def _sat(c):
    return (max(c[:3]) - min(c[:3])) / 255 * 1.6  # chroma
def _d(a, b): return sum(abs(a[i] - b[i]) for i in range(3))

def _clusters(im, n=8):
    q = im.convert("RGB").quantize(colors=n, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()[: n * 3]; cnt = sorted(q.getcolors(), reverse=True)
    return [(c / (im.width * im.height), tuple(pal[i * 3:i * 3 + 3])) for c, i in cnt if i * 3 + 3 <= len(pal)]

def _flat_pixels(im):
    """Only pixels in flat (graphic) areas: photos/textures are ignored for brand colours."""
    from PIL import ImageChops, ImageFilter
    g = im.convert("L"); diff = ImageChops.difference(g, g.filter(ImageFilter.BoxBlur(2)))
    mask = diff.point(lambda v: 255 if v < 3 else 0).filter(ImageFilter.MinFilter(3))
    px = [p for p, m in zip(im.getdata(), mask.getdata()) if m]
    if len(px) < 200: px = list(im.getdata())
    out = Image.new("RGB", (len(px), 1)); out.putdata(px); return out

def palette(paths):
    """Role colours from all references: primary (dominant saturated), accent (2nd hue),
    background (dominant light), ink (dark), footer (bottom strip dominant)."""
    tot, bottom = {}, {}
    for p in paths:
        im = Image.open(p).convert("RGB"); im.thumbnail((240, 240))
        for share, c in _clusters(_flat_pixels(im), 16):
            k = tuple(v // 12 * 12 for v in c); tot.setdefault(k, [0, c]); tot[k][0] += share
        b = im.crop((0, int(im.height * 0.88), im.width, im.height))
        for share, c in _clusters(b, 4):
            k = tuple(v // 12 * 12 for v in c); bottom.setdefault(k, [0, c]); bottom[k][0] += share
    cols = sorted(tot.values(), key=lambda x: -x[0])
    vivid = [(s, c) for s, c in cols if _sat(c) > 0.25 and 40 < sum(c) / 3 < 235]
    sat = [c for s, c in sorted(vivid, key=lambda x: -(x[0] * _sat(x[1]) ** 2))]
    acc = [c for s, c in sorted(vivid, key=lambda x: -(x[0] ** 0.5 * _sat(x[1]) ** 2))]
    light = [c for s, c in cols if sum(c) / 3 > 215 and _sat(c) < 0.5]
    dark = sorted([c for s, c in cols if sum(c) / 3 < 70], key=lambda c: _sat(c))
    primary = sat[0] if sat else (46, 94, 140)
    accent = next((c for c in acc if _d(c, primary) > 120), None)
    if accent is None:  # derive a complementary-ish accent
        h, l, s = colorsys.rgb_to_hls(*(v / 255 for v in primary))
        accent = tuple(int(v * 255) for v in colorsys.hls_to_rgb((h + 0.12) % 1, 0.62, min(1, s + 0.2)))
    bg = light[0] if light else (255, 250, 242)
    ink = dark[0] if dark else (31, 31, 31)
    if L.contrast(bg, ink) < 7: ink = (31, 31, 31)
    fb = sorted(bottom.values(), key=lambda x: -x[0])
    footer_bg = next((c for s, c in fb if L.contrast(c, (255, 255, 255)) >= 4.5), ink)
    return {"primary": _hex(primary), "accent": _hex(accent), "accent_text": _hex(L.on(accent, ink, (255, 255, 255))),
            "title_text": _hex(L.on(primary, (255, 255, 255), ink)), "background": _hex(bg),
            "footer_bg": _hex(footer_bg), "footer_text": _hex(L.on(footer_bg, (255, 255, 255), ink)), "ink": _hex(ink)}

PROMPT = """You are a graphic-design analyst for Teachers Pay Teachers product thumbnails.
Look at the reference thumbnails (if any) and the seller's preferences, and describe the
ABSTRACT visual system only (never transcribe text, logos or characters). Reply with JSON only:
{"title_position": "top|bottom|left|right|overlay|frame|none",
 "background": "photo|flat|mixed",
 "font_category": "condensed-sans|rounded|geometric-sans|script|slab|handwritten|playful-display",
 "title_case": "upper|title|as-is",
 "badge": "pill|box|ribbon|starburst|none",
 "footer": "split|solid|minimal|corner-tag",
 "frame": true|false,
 "template": "band-top|band-bottom|split-side|full-photo-overlay|frame-border|minimal-clean",
 "colors_mentioned": ["#RRGGBB", ...],
 "regions": {
   "header": {"y0": 0.0, "y1": 0.0, "filled": false},
   "strip": {"y0": 0.0, "y1": 0.0},
   "footer": {"y0": 0.0, "y1": 0.0}
 },
 "badge_position": "top-right|top-left|bottom-right|bottom-left|none",
 "mood": "3-6 words"}
Seller preferences: """

REGION_PROMPT_NOTE = """
For "regions", give fractional VERTICAL extents (0..1 from the top of the thumbnail) of:
 - header: the TITLE block. Set "filled": true only if it sits on a solid colour band that
   spans the full width; false if the title sits directly on the page/artwork.
 - strip: a narrow full-width band of colour (often carrying a subtitle in reversed type).
   Use y0=y1=0 if there is no such band.
 - footer: a band or tag at the bottom holding the seller's name. Use y0=y1=0 if none.
Report nothing about artwork content, only these abstract bands.
"""

def gemini(paths, prefs, stats):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from lib import config as C, generate as G
    from google.genai import types
    brand = C.load_brand(); backend = G.resolve_backend(brand)
    client, _m, _b = G._build_client(brand, None, backend)
    parts = []
    for p in paths[:5]:
        im = Image.open(p).convert("RGB"); im.thumbnail((640, 640)); b = io.BytesIO(); im.save(b, "JPEG", quality=80)
        parts.append(types.Part.from_bytes(data=b.getvalue(), mime_type="image/jpeg"))
    parts.append(PROMPT + REGION_PROMPT_NOTE + "\nSeller preferences: " + (prefs or "(none)"))
    last = None
    for m in MODELS:
        try:
            stats["calls"] = stats.get("calls", 0) + 1; stats["model"] = m
            r = client.models.generate_content(model=m, contents=parts,
                    config=types.GenerateContentConfig(temperature=0.2, response_mime_type="application/json"))
            t = r.text or ""; t = t[t.find("{"): t.rfind("}") + 1]
            return json.loads(t)
        except Exception as e:  # try the next cheap model
            last = e
    stats["error"] = str(last)[:200]
    return {}

def _prefs_rules(prefs):
    p = (prefs or "").lower(); out = {}
    for kw, cat in (("round", "rounded"), ("bubbl", "rounded"), ("script", "script"), ("cursive", "script"),
                    ("hand", "handwritten"), ("slab", "slab"), ("bold", "condensed-sans"), ("modern", "geometric-sans"),
                    ("playful", "playful-display"), ("fun", "playful-display")):
        if kw in p: out["font_category"] = cat
    for kw, t in (("minimal", "minimal-clean"), ("clean", "minimal-clean"), ("border", "frame-border"),
                  ("frame", "frame-border"), ("side", "split-side"), ("full photo", "full-photo-overlay"),
                  ("bottom", "band-bottom")):
        if kw in p: out["template"] = t
    out["colors_mentioned"] = re.findall(r"#[0-9a-fA-F]{6}", prefs or "")
    return out

def analyze(paths, prefs="", use_gemini=True):
    from . import look as LK
    paths = [str(p) for p in paths]; stats = {"calls": 0}
    cols = palette(paths) if paths else dict(L.DEFAULT_SIG["colors"])
    lk = LK.extract(paths) if paths else {}
    g = {}
    if use_gemini and (paths or prefs):
        try: g = gemini(paths, prefs, stats)
        except Exception as e: stats["error"] = str(e)[:200]
    rules = _prefs_rules(prefs)
    # template: explicit preference > Gemini > pixel heuristics
    zone = lk.get("title_zone")
    heur = "frame-border" if lk.get("frame") and zone == "top" and False else {"top": "band-top", "bottom": "band-bottom"}.get(zone, "band-top")
    tpl = rules.get("template") or (g.get("template") if g.get("template") in L.TEMPLATES else None) \
        or POS_TO_TEMPLATE.get(g.get("title_position")) or heur
    if g.get("background") == "flat" and not rules.get("template") and g.get("template") not in L.TEMPLATES: tpl = "minimal-clean"
    cat = rules.get("font_category") or g.get("font_category")
    cat = cat if cat in FONT_MAP else "condensed-sans"
    have = L.available_fonts()
    title_font = next((f for f in FONT_MAP[cat][0] if f in have), "Anton")
    body_font = FONT_MAP[cat][1] if FONT_MAP[cat][1] in have else "Poppins"
    mentioned = [c.upper() for c in (rules.get("colors_mentioned") or [])]
    if mentioned:  # the seller's own colours win
        cols["primary"] = mentioned[0]
        if len(mentioned) > 1: cols["accent"] = mentioned[1]
        P, A = L.rgb(cols["primary"]), L.rgb(cols["accent"])
        cols["title_text"] = _hex(L.on(P, (255, 255, 255), L.rgb(cols["ink"])))
        cols["accent_text"] = _hex(L.on(A, L.rgb(cols["ink"]), (255, 255, 255)))
    sig = {"template": tpl, "colors": cols, "title_font": title_font, "body_font": body_font,
           "title_case": g.get("title_case") if g.get("title_case") in ("upper", "title", "as-is") else ("upper" if cat == "condensed-sans" else "title"),
           "title_weight": 700,
           "badge": g.get("badge") if g.get("badge") in ("pill", "box", "ribbon", "none") else "pill",
           "footer": g.get("footer") if g.get("footer") in ("split", "solid", "minimal") else "split",
           "frame": bool(g.get("frame", lk.get("frame", True))), "hand": True,  # always on: only an admin may switch the hand off explicitly (Nov 2026)
           "prefs": (prefs or "")[:400], "source": "analyzed", "notes": (g.get("mood") or "")[:120]}
    if cat in ("script", "handwritten") and sig["title_case"] == "upper": sig["title_case"] = "title"
    return {"signature": sig, "gemini": stats, "pixel_look": lk, "font_category": cat}

if __name__ == "__main__":
    a = sys.argv[1:]; prefs = ""
    if a[:1] == ["--prefs"]: prefs = a[1]; a = a[2:]
    print(json.dumps(analyze(a, prefs), indent=1))
