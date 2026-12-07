"""Oak & Wonder BOLD cover: a high-contrast, thumbnail-first cover built from the product's own data.

An alternative to the coral desk-photo style (marketing_coral stays the default and is untouched).

  tools/ow marketing_bold build/<slug>                    # both layouts -> build/<slug>/marketing-bold/
  tools/ow marketing_bold build/<slug> --layout pills     # one layout: pills | mosaic | both
  tools/ow marketing_bold build/<slug> --check            # print the derived spec, write nothing
  tools/ow marketing_bold build/<slug> --out /tmp/x --size 2000

Layout (both): brand-teal title band, wheat count strip, a wooden-desk area, white footer with the
studio wordmark.
  pills   desk with a fan of the product's real pages (left ~60%) + a column of benefit pills (right).
  mosaic  three desk panels with white gutters: one big fan of pages, two zoomed page panels.

Everything on the cover comes from content.json + meta.json + the packet's own page renders
(build/<slug>/hi/p-NN.png): page count, activity count, answer keys, activity types, grade, subject.
No review counts, no standards claims, no invented numbers. The wood desk is drawn procedurally (numpy),
the pencils are drawn in code, the logo is a code-drawn wordmark: no stock or copyrighted imagery.
Text auto-fits its box (font shrinks, then wraps) and the renderer raises if it still cannot fit.
Deterministic: same build -> same pixels.
"""
from __future__ import annotations
import argparse, json, math, os, re, sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageChops

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("OAK_ROOT") or HERE.parents[1]).resolve()
SIZE = 2000                       # design grid; --size scales the final PNG

# ---- brand: colours from tools/config/brand.json (the file that wins), fallbacks = the sampled values
def _hex(h, fb):
    try:
        h = h.lstrip("#"); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return fb

def _brand_colors():
    try:
        c = json.loads((ROOT / "tools" / "config" / "brand.json").read_text(encoding="utf-8")).get("colors", {})
    except Exception:
        c = {}
    g = lambda k, fb: _hex((c.get(k) or {}).get("hex", ""), fb)
    return {"teal": g("primary", (33, 137, 135)), "gold": g("secondary", (211, 145, 50)),
            "wheat": g("accent", (243, 209, 111)), "char": g("neutral_dark", (44, 44, 37)),
            "cream": g("neutral_light", (242, 231, 203))}

PAL = _brand_colors()
TEAL, GOLD, WHEAT, CHAR, CREAM = PAL["teal"], PAL["gold"], PAL["wheat"], PAL["char"], PAL["cream"]
DEEP = tuple(int(v * 0.72) for v in TEAL)             # panel colour: the brand teal, darker
WHITE = (255, 255, 255)
CORAL, GREEN, PURPLE, PINK = (226, 87, 59), (86, 156, 74), (122, 92, 178), (222, 96, 150)   # icon dots only

def _font(size, bold="extra"):
    name = "Poppins-ExtraBold.ttf" if bold == "extra" else "Poppins-Bold.ttf"
    for d in (ROOT / "brand-vault" / "fonts", HERE.parents[1] / "brand-vault" / "fonts", Path("/opt/tpt/TPT/brand-vault/fonts")):
        if (d / name).is_file():
            return ImageFont.truetype(str(d / name), int(size))
    raise FileNotFoundError("brand heading font %s not found under brand-vault/fonts" % name)

class FitError(Exception):
    pass

# ---------------------------------------------------------------- text fitting
def _w(font, s):
    b = font.getbbox(s); return b[2] - b[0]

def fit_lines(lines, max_w, max_h, start, minimum, bold="extra", gap=0.12):
    """Largest font <= start where every line fits max_w and the stack fits max_h."""
    s = start
    while s >= minimum:
        f = _font(s, bold)
        lh = int(s * (1 + gap))
        if max(_w(f, l) for l in lines) <= max_w and lh * len(lines) - int(s * gap) <= max_h:
            return f, s, lh
        s -= 4
    raise FitError("text does not fit: %r in %dx%d (min font %d)" % (lines, max_w, max_h, minimum))

def wrap_best(text, max_w, max_h, start, minimum, max_lines=2, bold="extra"):
    """Split text into <= max_lines lines (balanced); biggest font that fits; fewest lines preferred at equal size."""
    words = text.split()
    best = None
    for n in range(1, max_lines + 1):
        for cut in _splits(words, n):
            lines = [" ".join(words[a:b]) for a, b in cut]
            try:
                f, s, lh = fit_lines(lines, max_w, max_h, start, minimum, bold)
            except FitError:
                continue
            if n > 1 and any(re.fullmatch(r"[\d,+]+", l) for l in lines):
                continue                                   # never strand a bare number on its own line
            key = (s * (0.8 if n > 1 else 1.0), -n, -max(_w(f, l) for l in lines))
            if best is None or key > best[0]:
                best = (key, lines, f, s, lh)
    if not best:
        raise FitError("text does not fit: %r in %dx%d" % (text, max_w, max_h))
    return best[1], best[2], best[3], best[4]

def _splits(words, n):
    if n == 1:
        yield [(0, len(words))]; return
    L = len(words)
    if L < n: return
    def rec(start, k):
        if k == 1:
            yield [(start, L)]; return
        for e in range(start + 1, L - k + 2):
            for rest in rec(e, k - 1):
                yield [(start, e)] + rest
    yield from rec(0, n)

def draw_lines(img, lines, font, lh, box, fill, shadow=None, align="center", anchor_v="middle"):
    d = ImageDraw.Draw(img)
    x0, y0, x1, y1 = box
    total = lh * len(lines) - (lh - font.size)
    y = y0 + ((y1 - y0 - total) // 2 if anchor_v == "middle" else 0)
    for l in lines:
        b = font.getbbox(l); tw = b[2] - b[0]
        x = x0 + ((x1 - x0 - tw) // 2 if align == "center" else 0) - b[0]
        if shadow:
            d.text((x + shadow[0], y + shadow[1]), l, font=font, fill=shadow[2])
        d.text((x, y - b[1] + int(font.size * 0.16)), l, font=font, fill=fill) if False else d.text((x, y), l, font=font, fill=fill)
        y += lh
    return total

# ---------------------------------------------------------------- derive
GRADE_WORDS = {"preschool", "prek", "pre-k", "kindergarten", "k", "1st", "2nd", "3rd", "grade", "grades", "first", "second"}
FILLER = {"no", "prep", "packet", "pack", "for", "the", "a", "an", "of", "set", "bundle", "printable", "printables", "worksheets"}
TYPE_LABELS = {
    "color_by_code": "COLOR BY CODE", "addition_pictures": "PICTURE ADDITION", "number_line_jumps": "NUMBER LINES",
    "number_bonds": "NUMBER BONDS", "missing_numbers": "MISSING NUMBERS", "ten_frames": "TEN FRAMES",
    "compare_quantities": "COMPARING NUMBERS", "tens_ones": "TENS & ONES", "picture_graph": "PICTURE GRAPHS",
    "reading_comprehension": "READING PASSAGES", "fill_in_the_blank": "FILL IN THE BLANK", "sequence_123": "STORY SEQUENCING",
    "word_search": "WORD SEARCH", "compound_words": "COMPOUND WORDS", "digraph_sort": "PHONICS SORTS",
    "list_writing": "WRITING PROMPTS", "trace_numbers": "NUMBER TRACING", "trace_words": "WORD TRACING",
    "trace_and_copy_words": "TRACE & COPY WORDS", "dot_to_dot": "DOT TO DOT", "trace_sentences": "SENTENCE TRACING",
    "shape_hunt": "SHAPE HUNT", "match_same": "MATCHING", "order_by_size": "ORDER BY SIZE", "category_sort": "CATEGORY SORTS",
    "read_and_match": "READ & MATCH", "label_picture": "LABEL THE PICTURE", "syllable_clap": "SYLLABLES",
    "beginning_sound": "BEGINNING SOUNDS", "custom_svg": None,
}
SUBJECT_LABELS = {"math": "MATH", "literacy": "LITERACY", "reading": "READING", "writing": "WRITING", "readiness": "READINESS"}

def grade_label(C):
    g = str((C.get("grade") or (C.get("grades") or ["K"])[0])).strip().lower().replace(".", "")
    if g in ("prek", "pre-k", "preschool"): return "PRE-K"
    if g in ("k", "kindergarten"): return "KINDERGARTEN"
    m = re.match(r"(\d)(st|nd|rd|th)?", g)
    return ("%s%s GRADE" % (m.group(1), {"1": "ST", "2": "ND", "3": "RD"}.get(m.group(1), "TH"))) if m else g.upper()

def clean_title(C):
    raw = C.get("title") or C.get("term") or C.get("theme") or C.get("slug") or "ACTIVITIES"
    raw = re.sub(r"\s+", " ", raw.replace("&", " and "))
    words = []
    for w in raw.split():
        bare = re.sub(r"[^\w-]", "", w).lower()
        if bare in GRADE_WORDS or bare in FILLER or re.fullmatch(r"\d(st|nd|rd|th)", bare):
            continue
        words.append(w.upper().replace("AND", "&") if bare == "and" else w.upper())
    if words and words[-1] in ("&",): words.pop()
    words = [w.rstrip(",") if i == len(words) - 1 else w for i, w in enumerate(words)]
    if len(words) > 6: words = words[:6]
    if not words: words = ["ACTIVITIES"]
    return " ".join(words)

def activity_types(acts):
    order, count = [], {}
    for a in acts:
        t = a.get("type")
        if t not in count: order.append(t); count[t] = 0
        count[t] += 1
    labelled = [t for t in order if TYPE_LABELS.get(t) or (t not in TYPE_LABELS and t)]
    return labelled, count

def subject_label(acts):
    n = max(1, len(acts)); kinds = {}
    for a in acts: kinds[a.get("kind")] = kinds.get(a.get("kind"), 0) + 1
    ranked = sorted(((c, k) for k, c in kinds.items() if k in SUBJECT_LABELS), reverse=True)
    if ranked and ranked[0][0] / n > 0.6: return SUBJECT_LABELS[ranked[0][1]]
    if len(ranked) >= 2 and (ranked[0][0] + ranked[1][0]) / n >= 0.7 and ranked[1][1] != "readiness" and ranked[0][1] != "readiness":
        return "%s & %s" % (SUBJECT_LABELS[ranked[0][1]], SUBJECT_LABELS[ranked[1][1]])
    return "SKILL PRACTICE"

def derive(build):
    b = Path(build)
    C = json.loads((b / "content.json").read_text(encoding="utf-8"))
    M = json.loads((b / "meta.json").read_text(encoding="utf-8"))
    acts = C.get("activities") or []
    if not acts: raise SystemExit("content.json has no activities")
    NP = int(M.get("NP") or 0)
    toc = [int(r[0]) for r in M["TOC"]]
    keymap = {int(k): int(v) for k, v in (M.get("KEYMAP") or {}).items()}
    n_act = int(M.get("activities") or len(acts))
    files = {p: b / "hi" / ("p-%02d.png" % p) for p in range(1, NP + 1)}
    missing = [p for p in toc if not files.get(p) or not files[p].is_file()]
    if missing: raise SystemExit("missing page renders for pages %s" % missing[:5])
    types, count = activity_types(acts)
    pages = pick_pages(toc, acts)
    grade = grade_label(C); subj = subject_label(acts)
    labels = [TYPE_LABELS.get(t) or t.replace("_", " ").upper() for t in types if TYPE_LABELS.get(t, 1)]
    pills = []
    pills.append(("%d PRINTABLE PAGES" % NP, "doc"))
    pills.append(("%d ACTIVITY PAGES" % n_act, "star"))
    if "color_by_code" in count: pills.append(("COLOR BY CODE FUN", "palette"))
    if labels[:2]:
        pills.append((" & ".join(labels[:2]) if len(labels) >= 2 else labels[0], "pencil"))
    pills.append(("%s %s" % (grade, subj) if subj != "SKILL PRACTICE" else "%s SKILL PRACTICE" % grade, "cap"))
    if keymap:
        pills.append(("ANSWER KEYS INCLUDED" if len(keymap) >= n_act else "%d ANSWER KEYS INCLUDED" % len(keymap), "key"))
    pills.append(("PRINT & GO, NO PREP", "spark"))
    seen = set(); uniq = []
    for t, i in pills:
        if t not in seen: seen.add(t); uniq.append((t, i))
    pills = uniq[:6]
    strip_pills = "%d PAGES FOR %s" % (NP, grade)
    strip_mosaic = " \u2022 ".join(x for x in ["%d PAGES" % NP, "%d ACTIVITIES" % n_act, "ANSWER KEYS" if keymap else None] if x)
    theme = ((C.get("theme") or C.get("term") or "").split("/")[0].split(",")[0].strip()).upper()
    return {"slug": C.get("slug") or b.name, "title": clean_title(C), "grade": grade, "subject": subj, "pages": NP,
            "activities": n_act, "answer_keys": len(keymap), "strip": {"pills": strip_pills, "mosaic": strip_mosaic},
            "foot": {"pills": "PRINT & GO \u2022 US LETTER PDF", "mosaic": "%s \u2022 %s" % (grade, subj)},
            "pills": pills, "show_pages": [str(files[p]) for p in pages], "show_page_numbers": pages}

def pick_pages(toc, acts):
    """Up to 5 distinct worksheet pages (never answer keys), most visual + most varied first."""
    first = {}
    for p, a in zip(toc, acts): first.setdefault(a.get("type"), p)
    out = []
    for t in ("color_by_code",):
        if t in first: out.append(first[t])
    for p, a in zip(toc, acts):
        if len(out) >= 5: break
        if first.get(a.get("type")) == p and p not in out: out.append(p)
    for p in toc:
        if len(out) >= 5: break
        if p not in out: out.append(p)
    return out[:5]

# ---------------------------------------------------------------- drawing pieces
def _noise(w, h, sx, sy, rng):
    small = rng.random((max(2, h // sy + 2), max(2, w // sx + 2))).astype(np.float32)
    im = Image.fromarray((small * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC)
    return np.asarray(im, dtype=np.float32) / 255.0

def wood(w, h, seed=1, plank=250):
    """Warm oak desk top, drawn from noise: planks, grain streaks, butt joints, vignette."""
    rng = np.random.default_rng(seed)
    yy = np.arange(h, dtype=np.float32)[:, None] * np.ones((1, w), np.float32)
    g = 0.5 * _noise(w, h, 420, 14, rng) + 0.3 * _noise(w, h, 160, 6, rng) + 0.2 * _noise(w, h, 60, 3, rng)
    warp = _noise(w, h, 700, 90, rng)
    rings = 0.5 + 0.5 * np.sin(yy * 0.055 + (g * 16) + warp * 9)
    tone = 0.45 * g + 0.30 * rings + 0.25 * _noise(w, h, 900, 200, rng)
    light, dark = np.array([214, 168, 116], np.float32), np.array([150, 100, 60], np.float32)
    img = dark[None, None, :] + (light - dark)[None, None, :] * tone[..., None]
    y = -int(rng.integers(0, plank // 2)); first = True
    while y < h:
        y1 = y + plank + int(rng.integers(-25, 25))
        shift = 0.88 + 0.22 * rng.random()
        a, bnd = max(0, y), min(h, y1)
        if bnd > a:
            img[a:bnd] *= shift
            x = int(rng.integers(w // 5, w))
            if bnd - a > 40 and rng.random() < 0.9:
                img[a:bnd, max(0, x - 2):x + 2] *= 0.55
        if 0 <= y < h:
            img[y:y + 4] *= 0.45
            img[y + 4:y + 7] *= 1.10
        y = y1
    xx = np.linspace(-1, 1, w, dtype=np.float32)[None, :]; vy = np.linspace(-1, 1, h, dtype=np.float32)[:, None]
    vig = 1 - 0.20 * np.clip(xx ** 2 + vy ** 2 - 0.35, 0, 1)
    img *= vig[..., None]
    img += (rng.random((h, w, 1)).astype(np.float32) - 0.5) * 7
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGB")

def _shadow(base, alpha, offset, blur, opacity):
    sh = Image.new("L", base.size, 0)
    sh.paste(alpha, offset)
    sh = sh.filter(ImageFilter.GaussianBlur(blur)).point(lambda v: int(v * opacity))
    base.paste(Image.new("RGB", base.size, (20, 12, 6)), (0, 0), sh)

def place_page(base, page_path, cx, cy, height, angle, crop_top=None):
    """Real page render on the desk: paper edge, soft + contact shadow, slight rotation."""
    pg = Image.open(page_path).convert("RGB")
    wpx = int(pg.width * height / pg.height)
    pg = pg.resize((wpx, int(height)), Image.LANCZOS)
    d = ImageDraw.Draw(pg); d.rectangle([0, 0, pg.width - 1, pg.height - 1], outline=(205, 200, 190), width=3)
    pg = ImageChops.multiply(pg, Image.linear_gradient("L").resize(pg.size).transpose(Image.FLIP_TOP_BOTTOM).point(lambda v: 255 - int(v * 0.07)).convert("RGB"))
    rgba = pg.convert("RGBA"); rgba.putalpha(255)
    rot = rgba.rotate(angle, resample=Image.BICUBIC, expand=True)
    pos = (int(cx - rot.width / 2), int(cy - rot.height / 2))
    a = rot.getchannel("A")
    _shadow(base, a, (pos[0] + 26, pos[1] + 40), 30, 0.50)
    _shadow(base, a, (pos[0] + 5, pos[1] + 9), 6, 0.45)
    base.paste(rot.convert("RGB"), pos, a)

def pencil(base, x, y, length, angle, body, tip=(238, 206, 160)):
    """A drawn pencil lying on the desk."""
    s = 3; W_, H_ = length * s, 54 * s
    im = Image.new("RGBA", (W_ + 20 * s, H_ + 12 * s), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    ox, oy = 10 * s, 6 * s
    d.rectangle([ox + 40 * s, oy, ox + W_ - 26 * s, oy + H_], fill=body)
    d.rectangle([ox + 40 * s, oy + H_ * 0.40, ox + W_ - 26 * s, oy + H_ * 0.55], fill=tuple(min(255, int(c * 1.15)) for c in body))
    d.rectangle([ox + W_ - 26 * s, oy, ox + W_ - 4 * s, oy + H_], fill=(188, 188, 196))        # ferrule
    d.rectangle([ox + W_ - 4 * s, oy + 2 * s, ox + W_, oy + H_ - 2 * s], fill=(232, 130, 150)) # eraser
    d.polygon([(ox, oy + H_ / 2), (ox + 40 * s, oy), (ox + 40 * s, oy + H_)], fill=tip)
    d.polygon([(ox, oy + H_ / 2), (ox + 12 * s, oy + H_ * 0.43), (ox + 12 * s, oy + H_ * 0.57)], fill=CHAR)
    im = im.resize((im.width // s, im.height // s), Image.LANCZOS).rotate(angle, resample=Image.BICUBIC, expand=True)
    pos = (int(x - im.width / 2), int(y - im.height / 2))
    a = im.getchannel("A")
    _shadow(base, a, (pos[0] + 12, pos[1] + 18), 12, 0.45)
    base.paste(im.convert("RGB"), pos, a)

def _rr(d, box, r, fill):
    d.rounded_rectangle(box, radius=r, fill=fill)

def icon(img, kind, cx, cy, r, color):
    """Round colour badge with a white glyph; drawn 4x then reduced."""
    s = 4; n = int(2 * r * s) + 8
    im = Image.new("RGBA", (n, n), (0, 0, 0, 0)); d = ImageDraw.Draw(im); c = n / 2; R = r * s
    d.ellipse([c - R, c - R, c + R, c + R], fill=color)
    u = R / 10.0; W_ = (255, 255, 255, 255)
    if kind == "doc":
        d.rounded_rectangle([c - 4.6 * u, c - 6 * u, c + 4.6 * u, c + 6 * u], radius=u, fill=W_)
        for i in range(3): d.rectangle([c - 2.8 * u, c - 3.4 * u + i * 2.6 * u, c + 2.8 * u, c - 2.3 * u + i * 2.6 * u], fill=color)
    elif kind == "star":
        pts = []
        for i in range(10):
            ang = -math.pi / 2 + i * math.pi / 5; rad = 6.6 * u if i % 2 == 0 else 2.7 * u
            pts.append((c + rad * math.cos(ang), c + rad * math.sin(ang) + 0.4 * u))
        d.polygon(pts, fill=W_)
    elif kind == "palette":
        d.ellipse([c - 6.4 * u, c - 6 * u, c + 6.4 * u, c + 5.6 * u], fill=W_)
        for (dx, dy) in ((-3, -1.8), (-0.4, -3.6), (2.8, -1.8), (3.0, 1.4)):
            d.ellipse([c + (dx - 1.1) * u, c + (dy - 1.1) * u, c + (dx + 1.1) * u, c + (dy + 1.1) * u], fill=color)
        d.ellipse([c - 1.2 * u, c + 0.8 * u, c + 2.0 * u, c + 4.6 * u], fill=color)
    elif kind == "pencil":
        d.polygon([(c - 5.5 * u, c + 5.5 * u), (c - 5.0 * u, c + 2.2 * u), (c + 3.0 * u, c - 5.8 * u), (c + 5.8 * u, c - 3.0 * u), (c - 2.2 * u, c + 5.0 * u)], fill=W_)
        d.polygon([(c - 5.5 * u, c + 5.5 * u), (c - 5.0 * u, c + 2.2 * u), (c - 2.2 * u, c + 5.0 * u)], fill=color)
    elif kind == "cap":
        d.polygon([(c, c - 5 * u), (c + 7 * u, c - 1.4 * u), (c, c + 2.2 * u), (c - 7 * u, c - 1.4 * u)], fill=W_)
        d.polygon([(c - 3.8 * u, c + 0.2 * u), (c, c + 2.2 * u + 0.4 * u), (c + 3.8 * u, c + 0.2 * u), (c + 3.8 * u, c + 4 * u), (c, c + 5.6 * u), (c - 3.8 * u, c + 4 * u)], fill=W_)
    elif kind == "key":
        d.ellipse([c - 6.4 * u, c - 3.6 * u, c - 0.4 * u, c + 2.4 * u], fill=W_)
        d.ellipse([c - 4.4 * u, c - 1.6 * u, c - 2.4 * u, c + 0.4 * u], fill=color)
        d.rectangle([c - 1 * u, c - 1.3 * u, c + 6.4 * u, c + 0.1 * u], fill=W_)
        d.rectangle([c + 3.6 * u, c - 1.3 * u, c + 4.8 * u, c + 2.6 * u], fill=W_)
        d.rectangle([c + 5.6 * u, c - 1.3 * u, c + 6.8 * u, c + 2.0 * u], fill=W_)
    else:   # spark
        for dx, dy, rr in ((0, 0, 6.2), (4.6, -4.4, 2.6), (-4.8, 4.6, 2.2)):
            p = [(c + dx * u, c + (dy - rr) * u), (c + (dx + rr * 0.32) * u, c + (dy - rr * 0.32) * u), (c + (dx + rr) * u, c + dy * u),
                 (c + (dx + rr * 0.32) * u, c + (dy + rr * 0.32) * u), (c + dx * u, c + (dy + rr) * u), (c + (dx - rr * 0.32) * u, c + (dy + rr * 0.32) * u),
                 (c + (dx - rr) * u, c + dy * u), (c + (dx - rr * 0.32) * u, c + (dy - rr * 0.32) * u)]
            d.polygon(p, fill=W_)
    im = im.resize((n // s, n // s), Image.LANCZOS)
    img.paste(im, (int(cx - im.width / 2), int(cy - im.height / 2)), im)

def wordmark(img, x1, cy, h):
    """Oak & Wonder Studio logo, code-drawn: acorn badge + two-line wordmark. Right edge at x1."""
    f1 = _font(h * 0.40, "extra"); f2 = _font(h * 0.25, "bold")
    t1, t2 = "OAK & WONDER", "S T U D I O"
    wtxt = max(_w(f1, t1), _w(f2, t2))
    badge = int(h * 0.92); gap = int(h * 0.18)
    x0 = x1 - wtxt - gap - badge
    s = 4; im = Image.new("RGBA", (badge * s, badge * s), (0, 0, 0, 0)); d = ImageDraw.Draw(im); n = badge * s
    d.ellipse([0, 0, n - 1, n - 1], fill=TEAL)
    d.ellipse([n * 0.30, n * 0.38, n * 0.70, n * 0.82], fill=GOLD)                       # acorn body
    d.pieslice([n * 0.26, n * 0.24, n * 0.74, n * 0.62], 180, 360, fill=WHEAT)           # cap
    d.rectangle([n * 0.26, n * 0.425, n * 0.74, n * 0.45], fill=WHEAT)
    d.rectangle([n * 0.485, n * 0.16, n * 0.515, n * 0.26], fill=WHEAT)                  # stem
    im = im.resize((badge, badge), Image.LANCZOS)
    img.paste(im, (int(x0), int(cy - badge / 2)), im)
    d = ImageDraw.Draw(img); tx = x0 + badge + gap
    d.text((tx, cy - h * 0.46), t1, font=f1, fill=TEAL)
    d.text((tx + 2, cy + h * 0.04), t2, font=f2, fill=GOLD)
    return x0

def _pills_panel(img, box, items):
    x0, y0, x1, y1 = box
    d = ImageDraw.Draw(img)
    d.rectangle(box, fill=DEEP)
    for i in range(0, (y1 - y0) // 56 + 2):               # faint stripe texture so the panel is not flat
        pass
    n = len(items); pad = 44; gap = 30
    ph = (y1 - y0 - 2 * pad - gap * (n - 1)) // n
    colors = [CORAL, GOLD, GREEN, TEAL, PURPLE, PINK]
    ph = min(ph, 200)
    total = ph * n + gap * (n - 1); top = y0 + (y1 - y0 - total) // 2
    for i, (text, ic) in enumerate(items):
        py = top + i * (ph + gap)
        pill = (x0 + pad, py, x1 - pad, py + ph)
        sh = Image.new("L", img.size, 0); ImageDraw.Draw(sh).rounded_rectangle((pill[0] + 4, pill[1] + 12, pill[2] + 4, pill[3] + 12), radius=ph // 2, fill=140)
        sh = sh.filter(ImageFilter.GaussianBlur(10)); img.paste(Image.new("RGB", img.size, (0, 0, 0)), (0, 0), sh)
        d = ImageDraw.Draw(img); d.rounded_rectangle(pill, radius=ph // 2, fill=WHITE)
        r = int(ph * 0.36); cx = pill[0] + ph // 2; cy = py + ph // 2
        icon(img, ic, cx, cy, r, colors[i % len(colors)])
        tx0 = cx + r + 26; tx1 = pill[2] - 34
        lines, f, s, lh = wrap_best(text, tx1 - tx0, int(ph * 0.74), 62, 30, max_lines=2)
        draw_lines(img, lines, f, lh, (tx0, py, tx1, py + ph), CHAR, align="left")

# ---------------------------------------------------------------- composition
BAND_H, STRIP_H, FOOT_H = 430, 132, 150
MID_Y0, MID_Y1 = BAND_H + STRIP_H, SIZE - FOOT_H

def _title_band(img, title):
    d = ImageDraw.Draw(img); d.rectangle([0, 0, SIZE, BAND_H], fill=TEAL)
    d.rectangle([0, BAND_H - 10, SIZE, BAND_H], fill=DEEP)
    lines, f, s, lh = wrap_best(title, SIZE - 150, BAND_H - 70, 230, 100, max_lines=3)
    draw_lines(img, lines, f, lh, (0, 14, SIZE, BAND_H - 10), WHITE, shadow=(0, 8, DEEP))

def _strip(img, text):
    d = ImageDraw.Draw(img); d.rectangle([0, BAND_H, SIZE, BAND_H + STRIP_H], fill=WHEAT)
    lines, f, s, lh = wrap_best(text, SIZE - 160, STRIP_H - 36, 92, 54, max_lines=1)
    draw_lines(img, lines, f, lh, (0, BAND_H, SIZE, BAND_H + STRIP_H), CHAR)

def _footer(img, left_text):
    d = ImageDraw.Draw(img); d.rectangle([0, MID_Y1, SIZE, SIZE], fill=WHITE); d.rectangle([0, MID_Y1, SIZE, MID_Y1 + 8], fill=TEAL)
    xl = wordmark(img, SIZE - 70, MID_Y1 + 8 + (FOOT_H - 8) // 2, 112)
    lines, f, s, lh = wrap_best(left_text, int(xl - 70 - 70), FOOT_H - 52, 64, 36, max_lines=1)
    draw_lines(img, lines, f, lh, (70, MID_Y1 + 8, int(xl - 40), SIZE), CHAR, align="left")

def _desk(w, h, seed, pages, spec_layout):
    """One wood panel with a fan of real pages. spec_layout: [(page_idx, cx_frac, cy_frac, height_frac, angle)]"""
    base = wood(w, h, seed)
    return base

def _fan(w, h, seed, pages, items, props):
    base = wood(w, h, seed)
    for (x, y, ln, ang, col) in props: pencil(base, x * w, y * h, ln, ang, col)
    for (pi, cx, cy, hh, ang) in items:
        place_page(base, pages[pi % len(pages)], cx * w, cy * h, hh * h, ang)
    return base

def render_pills(spec):
    img = Image.new("RGB", (SIZE, SIZE), WHITE)
    left_w = 1180
    pages = spec["show_pages"]
    desk = _fan(left_w, MID_Y1 - MID_Y0, 11, pages,
                [(1, 0.80, 0.47, 0.74, 5), (0, 0.34, 0.52, 0.80, -4)],
                [(0.22, 0.06, 520, 8, CORAL), (0.70, 0.95, 500, -6, GREEN), (0.93, 0.80, 380, 80, GOLD)])
    img.paste(desk, (0, MID_Y0))
    _pills_panel(img, (left_w, MID_Y0, SIZE, MID_Y1), spec["pills"])
    _title_band(img, spec["title"]); _strip(img, spec["strip"]["pills"]); _footer(img, spec["foot"]["pills"])
    return img

def render_mosaic(spec):
    img = Image.new("RGB", (SIZE, SIZE), WHITE); g = 16
    pages = spec["show_pages"]; H = MID_Y1 - MID_Y0
    lw = 1190; rw = SIZE - lw - g; rh = (H - g) // 2
    left = _fan(lw, H, 21, pages, [(1, 0.81, 0.47, 0.74, 5), (0, 0.34, 0.52, 0.84, -4)],
                [(0.25, 0.05, 520, 6, GOLD), (0.72, 0.96, 480, -5, CORAL), (0.04, 0.70, 380, 80, GREEN)])
    top = _fan(rw, rh, 22, pages, [(3 % len(pages), 0.52, 0.80, 1.40, -5)], [(0.10, 0.18, 330, 30, GREEN)])
    bot = _fan(rw, rh, 23, pages, [(4 % len(pages), 0.48, 0.80, 1.40, 4)], [(0.90, 0.88, 330, -20, PURPLE)])
    img.paste(left, (0, MID_Y0)); img.paste(top, (lw + g, MID_Y0)); img.paste(bot, (lw + g, MID_Y0 + rh + g))
    _title_band(img, spec["title"]); _strip(img, spec["strip"]["mosaic"]); _footer(img, spec["foot"]["mosaic"])
    return img

LAYOUTS = {"pills": render_pills, "mosaic": render_mosaic}

def render(build, layout="both", out=None, size=SIZE):
    spec = derive(build)
    out = Path(out) if out else Path(build) / "marketing-bold"
    out.mkdir(parents=True, exist_ok=True)
    made = []
    for name in (LAYOUTS if layout == "both" else [layout]):
        img = LAYOUTS[name](spec)
        if size != SIZE: img = img.resize((size, size), Image.LANCZOS)
        p = out / ("cover-bold-%s.png" % name); img.save(p, optimize=True); made.append(p)
        img.resize((820, 820), Image.LANCZOS).save(out / ("cover-bold-%s-820.png" % name))
    (out / "_bold.json").write_text(json.dumps(spec, indent=1, ensure_ascii=False), encoding="utf-8")
    return made

def main(argv=None):
    ap = argparse.ArgumentParser(prog="tools/ow marketing_bold")
    ap.add_argument("build"); ap.add_argument("--layout", default="both", choices=["both", *LAYOUTS])
    ap.add_argument("--out"); ap.add_argument("--size", type=int, default=SIZE); ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    if a.check:
        print(json.dumps(derive(a.build), indent=1, ensure_ascii=False)); return 0
    for p in render(a.build, a.layout, a.out, a.size): print("wrote", p)
    return 0

if __name__ == "__main__":
    sys.exit(main())
