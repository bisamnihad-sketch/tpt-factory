"""Multi-section worksheet pages: ONE concept practiced 4-6 ways on ONE US Letter page.

  tools/ow multisection shared/multisection/count-compare-k-dec.json --out build/proto-count-compare
  tools/ow multisection shared/multisection/cvc-words-k-dec.json     --out build/proto-cvc-words

A page is a JSON spec: header (title, tagline, mascot + two bubbles) + rows of numbered section boxes on a
12-column grid + a Well-Done strip + footer. Every section is a BLOCK (BLOCKS registry): a function that turns its
own small data into HTML. A new mini-activity is one function, one validator branch and one registry line.

Layout system (v2, the same for every page)
  * one page margin (PAD), one gutter (GUT) between ALL boxes, one stroke (SW, charcoal) and one corner radius (RAD)
  * rows are 12-column grids: sections declare "span"; rows of 6+6 share the same centre edge on every page
  * boxes in a row are equal height (grid stretch); row heights come from "flex" weights, a strip from "h"
  * section chrome: big numbered badge + one/two-line instruction (Fredoka, key verb bold); the body is centred
  * validate(spec) refuses wrong maths / ambiguous words BEFORE drawing; layout_report() checks the real DOM
    (overflow, overlap, picture counts, min object size, equal heights, aligned edges, sparse boxes)

Blocks (every block draws its own answer key: same spec, key=True)
  counting : count_write, count_circle, circle_more, match_sets, ten_frame, compare_numbers, draw_n
  add/sub  : add_pictures, take_away, number_sentence, number_bond, missing_number
  place/time: place_value, clock_read (write | choose), clock_draw
  phonics  : missing_letter, match_words, circle_word, sound_boxes, word_sort, write_draw, beginning_sound (circle | write), match_letter
  sight/sentences: sight_word_find, trace_write, sentence_build, fill_sentence, picture_sentence
  reading  : read_passage (full width), story_choice, story_words, yes_no, story_order, story_cloze, story_draw (full width);
             every reading block is checked against the page's own passage (answers in the story, false sentences not)
Theme: spec["theme"] (see mstheme.py) makes validate() refuse off-theme pictures (no sun on a winter page).
Packets: tools/oakwonder/msplan.py plans one spec per activity page and packet.build embeds fragment() pages.
  chrome: badge (Well Done strip), number_bank
Art: shared clipart (b/w line art from the art pipeline). Fonts: Fredoka (display) + Andika (body, made for early readers).
"""
from __future__ import annotations
import argparse, base64, io, json, math, re, subprocess
from pathlib import Path
from .common import ROOT, TOOLS, esc, html_to_pdf

PAGE_W, PAGE_H = 816, 1056
PAD, GUT, SW, RAD = 40, 12, 2, 12            # PAD: the frame sits at 26px, outside the packet's 0.25in ink margin check            # margin, gutter, stroke px, corner radius px
INK, ACCENT, GREY = "#222222", "#d4202a", "#8a8a8a"
MIN_ICON = 27                                  # smallest counted object, CSS px (~42 px at 150 dpi)
CLIP_DIRS = [ROOT / "shared" / "clipart" / "clean", ROOT / "shared" / "blueprint-planner-art"]


def add_art_dir(d: Path) -> None:
    """A build's own art/clean folder is searched first (its pictures were generated for this product)."""
    d = Path(d)
    if d not in CLIP_DIRS:
        CLIP_DIRS.insert(0, d)
        _ICON_CACHE.clear()
FONT_ANDIKA = [TOOLS / "fonts" / "andika-400.woff2", TOOLS / "fonts" / "andika-700.woff2"]
FONT_DISPLAY = Path(__file__).resolve().parent / "fonts" / "Fredoka-VariableFont_wdth,wght.ttf"

# Picture -> the ONE word a Kindergartner says for it. A picture not listed here cannot be used as a CVC picture.
PICTURE_WORDS = {"cat": "cat", "dog": "dog", "pig": "pig", "sun": "sun", "fox": "fox", "hen": "hen",
                 "pan": "pan", "log": "log", "cvc_bed": "bed", "cvc_hatpic": "hat", "winter_hat": "hat", "winter_hat_red": "hat",
                 "santa_hat": "hat", "pilgrim_hat": "hat", "arctic_fox": "fox", "cooking_pot": "pot", "ham": "ham",
                 "kid": "kid", "bus": "bus", "pup": "pup", "lunch_bag": "bag", "valentine_cat": "cat", "hug": "hug", "map": "map",
                 "top_hat": "hat"}
# Pictures a PreK/K child names differently from the word the label maps give them: the shared "pup" clipart is a
# sitting puppy that a young child calls "dog", but it is labeled "pup" (for the -up rhyme family). On PreK/K pages such
# a picture is not used where the child has to name it or rhyme with it. Data, so a new case is one line here.
CHILD_SAYS = {"pup": "dog"}
CHILD_SAYS_BANDS = {"prek", "k"}


# Longest word a word-list puzzle (word search, crossword, scramble) may print, per band. K: "6 letters or fewer"
# (grade.K_WORD_SEARCH). PreK has no separate letter limit in the grade tables, so it is not capped here.
WORD_LETTER_CAP = {"k": 6}


def word_letter_cap(band, default: int) -> int:
    return min(default, WORD_LETTER_CAP.get(band, default))


def child_misnamed(obj, band) -> bool:
    """True when picture `obj` is named differently by a PreK/K child than the label maps say."""
    return bool(obj) and obj in CHILD_SAYS and band in CHILD_SAYS_BANDS


AMBIGUOUS_ART = {"cap": "hat/cap/beanie", "hat": "pilgrim hat", "mug": "mug/cup", "cup": "mug/cup", "nut": "nut/acorn",
                 "pin": "a rolling pin", "bun": "bun/roll/bread", "jam": "jam/jar", "web": "web/spider", "yam": "yam/sweet potato"}
VOWELS = set("aeiou")
REAL_WORDS = set("""bad bag bat bed bet bib big bin bit bud bug bus but cab can cap cat cob cop cot cub cup cut dad den did dig dog dot dug fan fat fax
fig fin fit fix fog fox fun gap get gum gut had ham hat hen hid him hip hit hog hop hot hub hug hum hut jam jet jig jog jug kid kit lap leg
let lid lip log lot map mat men met mix mop mud mug nap net nod not nut pan pat peg pen pet pig pin pit pop pot pup rag ram ran rat red
rib rip rob rot rub rug run sad sat set sip sit sob sub sum sun tap ten tip top tub tug van vet web wet wig win yes zip""".split())


def is_cvc(w: str) -> bool:
    return (len(w) == 3 and w.isalpha() and w.islower() and w[0] not in VOWELS and w[1] in VOWELS and w[2] not in VOWELS
            and w[2] not in "rwy" and w[0] != "q")


# ---------------------------------------------------------------- art
_ICON_CACHE: dict[tuple[str, int], tuple[str, float]] = {}


def icon(name: str, px: int = 240) -> tuple[str, float]:
    """(data URI of the picture trimmed to its ink, width/height)."""
    k = (name, px)
    if k in _ICON_CACHE:
        return _ICON_CACHE[k]
    from PIL import Image
    path = next((d / f"{name}.png" for d in CLIP_DIRS if (d / f"{name}.png").is_file()), None)
    if path is None:
        raise FileNotFoundError(f"clipart '{name}' not found in {[str(d) for d in CLIP_DIRS]}")
    im = Image.open(path).convert("RGBA")
    bg = Image.new("RGBA", im.size, (255, 255, 255, 0)); bg.alpha_composite(im); im = bg
    g = im.convert("L"); a = im.split()[3]
    mask = Image.composite(Image.eval(g, lambda v: 255 if v < 200 else 0), Image.new("L", im.size, 0), a)
    im = im.crop(mask.getbbox() or im.getbbox())
    im.thumbnail((px, px), Image.LANCZOS)
    buf = io.BytesIO(); im.save(buf, "PNG", optimize=True)
    out = ("data:image/png;base64," + base64.b64encode(buf.getvalue()).decode(), im.width / im.height)
    _ICON_CACHE[k] = out
    return out


def img(name: str, h: float | None = None, w: float | None = None, box: float | None = None, cls: str = "", area: float | None = None) -> str:
    """area=S sizes a picture by its AREA (S x S square equivalent, width capped at 1.3 S), so wide pictures (hat, pan) look as big as tall ones."""
    uri, ar = icon(name)
    if area is not None:
        w = min(area * math.sqrt(ar), area * 1.3); h = w / ar
        if h > area * 1.3: h = area * 1.3; w = h * ar
    elif box is not None:
        w, h = (box, box / ar) if ar >= 1 else (box * ar, box)
    elif h is not None:
        w = h * ar
    elif w is not None:
        h = w / ar
    return f'<img class="ic {cls}" src="{uri}" style="width:{w:.1f}px;height:{h:.1f}px" alt="">'


# ---------------------------------------------------------------- small pieces
def rows_of(n: int, cap: int) -> list[int]:
    """Balanced rows, never more than cap per row: 7/4 -> 4+3, 8/3 -> 3+3+2, 5/3 -> 3+2."""
    if n <= cap:
        return [n]
    r = math.ceil(n / cap)
    base, extra = divmod(n, r)
    return [base + (1 if i < extra else 0) for i in range(r)]


def group(obj: str, n: int, size: int, cap: int = 4, gap: int = 5, fixed_rows: int = 0) -> str:
    rows = rows_of(n, cap)
    body = "".join('<div class="grow" style="gap:%dpx">%s</div>' % (gap, img(obj, box=size) * r) for r in rows)
    fh = f"height:{fixed_rows * size + (fixed_rows - 1) * gap}px;" if fixed_rows else ""
    return f'<div class="group" style="gap:{gap}px;{fh}" data-n="{n}">{body}</div>'


def num_box(value, key: bool, w: int = 44, h: int = 38, fs: int = 24) -> str:
    inner = f'<span class="ans">{value}</span>' if key and value is not None else ""
    return f'<div class="nb" style="width:{w}px;height:{h}px;font-size:{fs}px">{inner}</div>'


def ring(on: bool) -> str:
    return '<i class="circ"></i>' if on else ""


def star_svg(sz: int = 15) -> str:
    pts = []
    for i in range(10):
        r = 10 if i % 2 == 0 else 4.4
        a = -math.pi / 2 + i * math.pi / 5
        pts.append(f"{12 + r * math.cos(a):.2f},{12 + r * math.sin(a):.2f}")
    return (f'<svg class="tstar" width="{sz}" height="{sz}" viewBox="0 0 24 24"><polygon points="{" ".join(pts)}" '
            f'fill="#fff" stroke="{INK}" stroke-width="2" stroke-linejoin="round"/></svg>')


def smiley_svg(sz: int = 30) -> str:
    return (f'<svg width="{sz}" height="{sz}" viewBox="0 0 40 40"><circle cx="20" cy="20" r="17" fill="#fff" stroke="{INK}" stroke-width="2.4"/>'
            f'<circle cx="14" cy="16" r="2.2" fill="{INK}"/><circle cx="26" cy="16" r="2.2" fill="{INK}"/>'
            f'<path d="M11 24 Q20 33 29 24" fill="none" stroke="{INK}" stroke-width="2.4" stroke-linecap="round"/></svg>')


def cloud_path(w: float, h: float, bumps: int = 16, inset: float = 9, n: float = 3.2) -> str:
    """Scalloped cloud: arcs bulging outward between points on a squarish ellipse."""
    cx, cy = w / 2, h / 2
    a, b = cx - inset, cy - inset
    pts = []
    for i in range(bumps):
        t = 2 * math.pi * i / bumps
        c, s = math.cos(t), math.sin(t)
        pts.append((cx + a * math.copysign(abs(c) ** (2 / n), c), cy + b * math.copysign(abs(s) ** (2 / n), s)))
    d = f"M{pts[0][0]:.1f},{pts[0][1]:.1f}"
    for i in range(1, bumps + 1):
        x, y = pts[i % bumps]; px, py = pts[i - 1]
        r = math.hypot(x - px, y - py) * 0.62
        d += f" A{r:.1f},{r:.1f} 0 0 1 {x:.1f},{y:.1f}"
    return d + " Z"


def bubble_path(w: float, h: float, tail: str = "left", r: float = 18, ty: float = 0.62) -> str:
    y = h * ty
    if tail == "left":
        return (f"M{r},1 H{w-r} A{r},{r} 0 0 1 {w-1},{r} V{h-r} A{r},{r} 0 0 1 {w-r},{h-1} H{r} "
                f"A{r},{r} 0 0 1 1,{h-r} V{y+9:.1f} L-13,{y+16:.1f} L1,{y-6:.1f} V{r} A{r},{r} 0 0 1 {r},1 Z")
    return (f"M{r},1 H{w-r} A{r},{r} 0 0 1 {w-1},{r} V{y-6:.1f} L{w+13},{y+16:.1f} L{w-1},{y+9:.1f} V{h-r} "
            f"A{r},{r} 0 0 1 {w-r},{h-1} H{r} A{r},{r} 0 0 1 1,{h-r} V{r} A{r},{r} 0 0 1 {r},1 Z")


# ================================================================ BLOCKS: maths
def blk_count_write(sec, key):
    cap, size = sec.get("cap", 3), sec.get("size", 32)
    fr = max(len(rows_of(c["n"], cap)) for c in sec["items"])
    cells = ['<div class="cw-cell">%s%s</div>' % (group(c["obj"], c["n"], size, cap, 6, fr), num_box(c["n"], key)) for c in sec["items"]]
    return '<div class="cw-grid" style="grid-template-columns:repeat(%d,1fr)">%s</div>' % (len(cells), "".join(cells))


def blk_circle_more(sec, key):
    cap, size = sec.get("cap", 4), sec.get("size", 28)
    fr = max(len(rows_of(n, cap)) for p in sec["pairs"] for n in (p["left"], p["right"]))
    # boxes are always at least two picture rows tall: with only small counts (every group fits one row) the boxes came
    # out half height and the layout check flagged the section as sparse (6 ten_frames pages in the 2026-12-17 sweep)
    br = max(fr, 2)
    bh = br * size + (br - 1) * 4 + 12
    out = []
    for p in sec["pairs"]:
        want_more = p["ask"] == "more"
        win = "left" if (p["left"] > p["right"]) == want_more else "right"
        def box(side, n):
            return '<div class="cm-box" style="height:%dpx">%s%s</div>' % (bh, group(p["obj"], n, size, cap, 4, fr), ring(key and win == side))
        out.append('<div class="cm-row">%s<div class="cm-pill">%s</div>%s</div>' % (box("left", p["left"]), p["ask"].upper(), box("right", p["right"])))
    return '<div class="cm">%s</div>' % "".join(out)


def _match(left_html, right_html, pairs, RH, key, left_w=64, right_w=150):
    """Generic two-column matching: left_html/right_html are lists of cell HTML; pairs = [(left_i, right_j)] for the key lines."""
    left = "".join('<div class="m-l" style="height:%dpx">%s<b class="dot"></b></div>' % (RH, h) for h in left_html)
    right = "".join('<div class="m-r" style="height:%dpx"><b class="dot"></b>%s</div>' % (RH, h) for h in right_html)
    lines = ""
    if key:
        for i, j in pairs:
            lines += '<line x1="0" y1="%.1f" x2="100" y2="%.1f" stroke="%s" stroke-width="3" stroke-linecap="round" vector-effect="non-scaling-stroke"/>' % (RH * i + RH / 2, RH * j + RH / 2, ACCENT)
    svg = '<svg class="m-lines" viewBox="0 0 100 %d" preserveAspectRatio="none">%s</svg>' % (RH * len(left_html), lines)
    return ('<div class="m"><div class="m-col" style="width:%dpx">%s</div><div class="m-mid">%s</div><div class="m-col" style="width:%dpx">%s</div></div>'
            % (left_w, left, svg, right_w, right))


def blk_match_sets(sec, key):
    nums, sets = sec["numbers"], sec["sets"]
    size = sec.get("size", 28)
    L = ['<span class="m-num">%d</span>' % n for n in nums]
    R = [group(s["obj"], s["n"], size, sec.get("cap", 5), 3) for s in sets]
    pairs = [(i, next(k for k, s in enumerate(sets) if s["n"] == n)) for i, n in enumerate(nums)]
    return _match(L, ['<div class="m-set">%s</div>' % r for r in R], pairs, sec.get("row_h", 62), key, 64, sec.get("right_w", 150))


def blk_ten_frame(sec, key):
    rows = []
    for t in sec["rows"]:
        n = t["n"]; cells = ""
        for i in range(10):
            on = i < n
            if t["mode"] == "fill":      # an empty ring in every cell to colour; the key colours the first n
                cells += '<div class="tf-cell"><i class="tf-dot ring%s"></i></div>' % (" key" if on and key else "")
            else:                        # a finished frame to read: grey counters in the first n cells
                cells += '<div class="tf-cell">%s</div>' % ('<i class="tf-dot"></i>' if on else "")
        frame = '<div class="tf">%s</div>' % cells
        if t["mode"] == "fill":
            left = '<div class="tf-lab"><span class="tf-n">%d</span></div>' % n
            right = '<div class="tf-end"><span class="tf-hint">color %d</span></div>' % n
        else:
            left = '<div class="tf-lab"><span class="tf-q">How many?</span></div>'
            right = '<div class="tf-end">%s</div>' % num_box(n, key, 44, 38, 24)
        rows.append('<div class="tf-row">%s%s%s</div>' % (left, frame, right))
    return '<div class="tfs">%s</div>' % "".join(rows)


def blk_compare_numbers(sec, key):
    out = []
    for a, b in sec["pairs"]:
        big = "l" if a > b else "r"
        nb = lambda side, v: '<div class="cn-n">%d%s</div>' % (v, ring(key and big == side))
        out.append('<div class="cn-pair">%s<span class="cn-or">or</span>%s</div>' % (nb("l", a), nb("r", b)))
    return '<div class="cn">%s</div>' % "".join(out)


def blk_draw_n(sec, key):
    cross = sec.get("cross", 0)
    body = '<div class="dn-sample">%s</div>' % _cross_group(sec["obj"], sec["n"], 28, 5, 6, 0, cross, True) if key else ""
    return ('<div class="dn"><div class="dn-area">%s</div><div class="dn-foot"><span>%s</span>%s</div></div>'
            % (body, esc(sec.get("ask", "Count them:")), num_box(sec["n"] - cross, key, 44, 36, 22)))


# ================================================================ BLOCKS: words
def _letters(word: str, blank: int | None, key: bool) -> str:
    out = ""
    for i, ch in enumerate(word):
        if i == blank:
            out += '<span class="lt blank">%s</span>' % (f'<span class="ans">{ch}</span>' if key else "")
        else:
            out += '<span class="lt">%s</span>' % ch
    return '<div class="lts">%s</div>' % out


def blk_missing_letter(sec, key):
    cells = ['<div class="ml-cell">%s%s</div>' % (img(c["obj"], area=sec.get("size", 50), cls="pic"), _letters(c["word"], c["blank"], key)) for c in sec["items"]]
    return '<div class="ml-grid">%s</div>' % "".join(cells)


def blk_match_words(sec, key):
    words, pics = sec["words"], sec["pictures"]
    L = ['<span class="m-word">%s</span>' % w for w in words]
    R = ['<div class="m-pic">%s</div>' % img(p, area=sec.get("size", 40), cls="pic") for p in pics]
    pairs = [(i, next(k for k, p in enumerate(pics) if PICTURE_WORDS[p] == w)) for i, w in enumerate(words)]
    return _match(L, R, pairs, sec.get("row_h", 46), key, 96, 70)


def blk_circle_word(sec, key):
    rows = []
    for it in sec["items"]:
        ch = "".join('<span class="cw-w">%s%s</span>' % (c, ring(key and c == it["answer"])) for c in it["choices"])
        rows.append('<div class="cwd-row">%s<div class="cwd-ch">%s</div></div>' % (img(it["obj"], area=sec.get("size", 44), cls="pic"), ch))
    return '<div class="cwd">%s</div>' % "".join(rows)


def blk_sound_boxes(sec, key):
    rows = []
    for w in sec["words"]:
        tiles = '<span class="plus">+</span>'.join('<span class="tile">%s</span>' % ch for ch in w)
        rows.append('<div class="sb-row">%s<span class="eq">=</span><span class="sb-line">%s</span></div>' % (tiles, f'<span class="ans">{w}</span>' if key else ""))
    return '<div class="sb">%s</div>' % "".join(rows)


def blk_word_sort(sec, key):
    bank = "".join('<span class="wb-w">%s</span>' % w for w in sec["bank"])
    cols = ""
    for fam in sec["families"]:
        mine = [w for w in sec["bank"] if w.endswith(fam)]
        lines = "".join('<div class="ws-line">%s</div>' % (f'<span class="ans">{mine[i]}</span>' if key and i < len(mine) else "") for i in range(sec.get("lines", 2)))
        cols += '<div class="ws-col"><div class="ws-head">-%s</div>%s</div>' % (fam, lines)
    return '<div class="ws"><div class="wb"><div class="wb-t">Word Bank</div><div class="wb-g">%s</div></div><div class="ws-cols">%s</div></div>' % (bank, cols)


def blk_write_draw(sec, key):
    word = f'<span class="ans">{sec["sample"]}</span>' if key else ""
    pic = img(sec["sample_obj"], area=54, cls="pic") if key else ""
    return ('<div class="wd"><div class="wd-top"><span>My word:</span><span class="wd-line">%s</span></div>'
            '<div class="wd-top"><span>Draw it:</span></div><div class="wd-box">%s</div></div>') % (word, pic)


# ================================================================ BLOCKS: more maths (v3)
def _cross_group(obj: str, n: int, size: int, cap: int, gap: int, fixed_rows: int, crossed: int, key: bool) -> str:
    """group() whose LAST crossed pictures get a red X on the key (subtraction)."""
    rows = rows_of(n, cap); k = 0; body = ""
    for r in rows:
        cells = ""
        for _ in range(r):
            x = key and k >= n - crossed
            cells += '<span class="xo">%s%s</span>' % (img(obj, box=size), '<i class="xx"></i>' if x else "")
            k += 1
        body += '<div class="grow" style="gap:%dpx">%s</div>' % (gap, cells)
    fh = f"height:{fixed_rows * size + (fixed_rows - 1) * gap}px;" if fixed_rows else ""
    return f'<div class="group" style="gap:{gap}px;{fh}" data-n="{n}">{body}</div>'


def blk_count_circle(sec, key):
    size, cap = sec.get("size", 26), sec.get("cap", 5)
    fr = max(len(rows_of(it["n"], cap)) for it in sec["items"])
    rows = []
    for it in sec["items"]:
        ch = "".join('<span class="cc-n">%d%s</span>' % (c, ring(key and c == it["n"])) for c in it["choices"])
        rows.append('<div class="cc-row"><div class="cc-g">%s</div><div class="cc-ch">%s</div></div>' % (group(it["obj"], it["n"], size, cap, 4, fr), ch))
    return '<div class="cc">%s</div>' % "".join(rows)


def blk_add_pictures(sec, key):
    size, cap = sec.get("size", 24), sec.get("cap", 3)
    fr = max(len(rows_of(v, cap)) for it in sec["items"] for v in (it["a"], it["b"]))
    rows = ['<div class="ap-row">%s<span class="op">+</span>%s<span class="op">=</span>%s</div>'
            % (group(it["obj"], it["a"], size, cap, 4, fr), group(it["obj"], it["b"], size, cap, 4, fr), num_box(it["a"] + it["b"], key, 46, 40, 24))
            for it in sec["items"]]
    return '<div class="ap">%s</div>' % "".join(rows)


def blk_take_away(sec, key):
    size, cap = sec.get("size", 24), sec.get("cap", 5)
    fr = max(len(rows_of(it["n"], cap)) for it in sec["items"])
    rows = ['<div class="ap-row"><div class="ta-g">%s</div><span class="pill">take away %d</span><span class="op">=</span>%s</div>'
            % (_cross_group(it["obj"], it["n"], size, cap, 4, fr, it["k"], key), it["k"], num_box(it["n"] - it["k"], key, 46, 40, 24))
            for it in sec["items"]]
    return '<div class="ap">%s</div>' % "".join(rows)


def _ns_value(a, op, b):
    return a + b if op == "+" else a - b


def blk_number_sentence(sec, key):
    cells = []
    for a, op, b in sec["items"]:
        sym = "+" if op == "+" else "&minus;"
        cells.append('<div class="ns-eq"><span>%d</span><span class="op">%s</span><span>%d</span><span class="op">=</span>%s</div>'
                     % (a, sym, b, num_box(_ns_value(a, op, b), key, 52, 40, 23)))
    cols = sec.get("cols", 2)
    return '<div class="ns" style="grid-template-columns:repeat(%d,1fr)">%s</div>' % (cols, "".join(cells))


def blk_number_bond(sec, key):
    out = []
    for it in sec["items"]:
        vals = {"whole": it["whole"], 0: it["parts"][0], 1: it["parts"][1]}
        def c(slot, cls):
            v = vals[slot]; blank = it["blank"] == slot or (slot != "whole" and str(it["blank"]) == str(slot))
            inner = (f'<span class="ans">{v}</span>' if key else "") if blank else str(v)
            return f'<div class="nbd {cls}">{inner}</div>'
        out.append('<div class="bond"><svg class="bond-l" viewBox="0 0 150 126"><line x1="75" y1="28" x2="30" y2="96" stroke="%s" stroke-width="2"/>'
                   '<line x1="75" y1="28" x2="120" y2="96" stroke="%s" stroke-width="2"/></svg>%s%s%s</div>'
                   % (INK, INK, c("whole", "w"), c(0, "p0"), c(1, "p1")))
    return '<div class="bonds">%s</div>' % "".join(out)


def blk_missing_number(sec, key):
    rows = []
    for r in sec["rows"]:
        cells = ""
        for i in range(r.get("n", 5)):
            v = r["start"] + i * r["step"]
            if i in r["blanks"]:
                cells += '<span class="mn-b blank">%s</span>' % (f'<span class="ans">{v}</span>' if key else "")
            else:
                cells += '<span class="mn-b">%d</span>' % v
        rows.append('<div class="mn-row">%s</div>' % cells)
    return '<div class="mn">%s</div>' % "".join(rows)


def _pv_svg(n: int) -> str:
    t, o = divmod(n, 10); W_ROD, H_ROD, CELL = 11, 70, 7
    s = ""
    for i in range(t):
        x = 1 + i * (W_ROD + 4)
        s += f'<rect x="{x}" y="1" width="{W_ROD}" height="{H_ROD}" fill="#fff" stroke="{INK}" stroke-width="1.6"/>'
        s += "".join(f'<line x1="{x}" y1="{1 + k * 7}" x2="{x + W_ROD}" y2="{1 + k * 7}" stroke="{INK}" stroke-width="1"/>' for k in range(1, 10))
    x0 = 1 + t * (W_ROD + 4) + (6 if t else 0)
    for j in range(o):
        cx, cy = x0 + (j // 5) * (CELL + 4), 1 + H_ROD - (j % 5 + 1) * (CELL + 4) + 4
        s += f'<rect x="{cx}" y="{cy}" width="{CELL + 1}" height="{CELL + 1}" fill="#fff" stroke="{INK}" stroke-width="1.6"/>'
    w = x0 + (2 if o > 5 else 1 if o else 0) * (CELL + 4) + 2
    return f'<svg class="pv-pic" width="{w}" height="{H_ROD + 3}" viewBox="0 0 {w} {H_ROD + 3}">{s}</svg>'


def blk_place_value(sec, key):
    cells = []
    for n in sec["numbers"]:
        t, o = divmod(n, 10)
        cells.append('<div class="pv-cell">%s<div class="pv-row">%s<span>tens</span>%s<span>ones</span></div></div>'
                     % (_pv_svg(n), num_box(t, key, 38, 34, 21), num_box(o, key, 38, 34, 21)))
    return '<div class="pv">%s</div>' % "".join(cells)


def _clock(h: int | None, m: int | None, px: int = 70, color: str = INK) -> str:
    r = 33; s = f'<circle cx="36" cy="36" r="{r}" fill="#fff" stroke="{INK}" stroke-width="2.2"/>'
    for i in range(60):
        a = math.radians(i * 6); r1 = r - (4 if i % 5 == 0 else 2)
        if i % 5 == 0 or px >= 90:
            s += f'<line x1="{36 + r1 * math.sin(a):.2f}" y1="{36 - r1 * math.cos(a):.2f}" x2="{36 + (r - 0.8) * math.sin(a):.2f}" y2="{36 - (r - 0.8) * math.cos(a):.2f}" stroke="{INK}" stroke-width="{1.3 if i % 5 == 0 else 0.7}"/>'
    for k in range(1, 13):
        a = math.radians(k * 30); rr = r - 10
        s += f'<text x="{36 + rr * math.sin(a):.2f}" y="{36 - rr * math.cos(a) + 3.2:.2f}" font-family="Andika" font-weight="700" font-size="8.6" text-anchor="middle" fill="{INK}">{k}</text>'
    if h is not None:
        ha = math.radians(((h % 12) + m / 60) * 30); ma = math.radians(m * 6)
        s += f'<line x1="36" y1="36" x2="{36 + 14 * math.sin(ha):.2f}" y2="{36 - 14 * math.cos(ha):.2f}" stroke="{color}" stroke-width="3.2" stroke-linecap="round"/>'
        s += f'<line x1="36" y1="36" x2="{36 + 23 * math.sin(ma):.2f}" y2="{36 - 23 * math.cos(ma):.2f}" stroke="{color}" stroke-width="2.2" stroke-linecap="round"/>'
    s += f'<circle cx="36" cy="36" r="2.4" fill="{INK}"/>'
    return f'<svg class="clk" width="{px}" height="{px}" viewBox="0 0 72 72">{s}</svg>'


def _tstr(h: int, m: int) -> str:
    return f"{h}:{m:02d}"


def blk_clock_read(sec, key):
    px = sec.get("size", 84)
    if sec.get("mode") == "choose":
        rows = []
        for it in sec["items"]:
            ch = "".join('<span class="ck-c">%s%s</span>' % (c, ring(key and c == _tstr(it["h"], it["m"]))) for c in it["choices"])
            rows.append('<div class="ck-row">%s<div class="ck-ch">%s</div></div>' % (_clock(it["h"], it["m"], px), ch))
        return '<div class="ck-rows">%s</div>' % "".join(rows)
    cells = ['<div class="ck-cell">%s<span class="ck-line">%s</span></div>' % (_clock(it["h"], it["m"], px), f'<span class="ans">{_tstr(it["h"], it["m"])}</span>' if key else "")
             for it in sec["items"]]
    return '<div class="ck" style="grid-template-columns:repeat(%d,1fr)">%s</div>' % (len(cells), "".join(cells))


def blk_clock_draw(sec, key):
    px = sec.get("size", 84)
    cells = ['<div class="ck-cell">%s<span class="ck-lab">%s</span></div>' % (_clock(it["h"] if key else None, it["m"] if key else None, px, ACCENT), _tstr(it["h"], it["m"]))
             for it in sec["items"]]
    return '<div class="ck" style="grid-template-columns:repeat(%d,1fr)">%s</div>' % (len(cells), "".join(cells))


# ================================================================ BLOCKS: more words (v3)
SIGHT_WORDS = set("""a and away big blue can come down find for funny go help here I in is it jump little look make me my not one
play red run said see the three to two up we where yellow you all am are at ate be black brown but came did do eat four get good have
he into like must new no now on our out please pretty ran ride saw say she so soon that there they this too under want was well went
what white who will with yes after again an any as ask by could every fly from give going had has her him his how just know let
live may of old once open over put round some stop take thank them then think walk were when always around because been before best
both buy call cold does fast first five found gave goes green its made many off or pull read right sing sit sleep tell their these
those upon us use very wash which why wish work would write your""".split())


def _picture_name(obj) -> str:
    """Approved picture name, or the picture key itself when that key is a plain word ("pond")."""
    from .mstheme import NAMES
    nm = NAMES.get(obj)
    if nm:
        return nm
    plain = str(obj or "").lower()
    return plain if plain.isalpha() else plain.replace("_", " ")


def blk_beginning_sound(sec, key):
    from .mstheme import NAMES
    if sec.get("mode") == "write":
        cells = ['<div class="bs-cell">%s<span class="lt blank">%s</span></div>'
                 % (img(it["obj"], area=sec.get("size", 46), cls="pic"), f'<span class="ans">{_picture_name(it["obj"])[0]}</span>' if key else "")
                 for it in sec["items"]]
        return '<div class="ml-grid">%s</div>' % "".join(cells)
    rows = []
    for it in sec["items"]:
        ch = "".join('<span class="bs-l">%s%s</span>' % (c, ring(key and c == it["answer"])) for c in it["choices"])
        rows.append('<div class="cwd-row">%s<div class="cwd-ch">%s</div></div>' % (img(it["obj"], area=sec.get("size", 40), cls="pic"), ch))
    return '<div class="cwd">%s</div>' % "".join(rows)


def blk_match_letter(sec, key):
    from .mstheme import NAMES
    L = ['<span class="m-num">%s</span>' % c for c in sec["letters"]]
    R = ['<div class="m-pic">%s</div>' % img(p, area=sec.get("size", 40), cls="pic") for p in sec["pictures"]]
    pairs = [(i, next(k for k, p in enumerate(sec["pictures"]) if _picture_name(p)[0] == c)) for i, c in enumerate(sec["letters"])]
    return _match(L, R, pairs, sec.get("row_h", 46), key, 64, 70)


def blk_sight_word_find(sec, key):
    cells = "".join('<span class="sw-w">%s%s</span>' % (esc(w), ring(key and w == sec["target"])) for w in sec["words"])
    return ('<div class="sw"><div class="sw-t">Find<b>%s</b></div><div class="sw-g">%s</div></div>' % (esc(sec["target"]), cells))


def blk_trace_write(sec, key):
    rows = ['<div class="tw-row"><span class="tw-trace">%s</span><span class="tw-line">%s</span></div>'
            % (esc(w), f'<span class="ans">{esc(w)}</span>' if key else "") for w in sec["words"]]
    return '<div class="tw">%s</div>' % "".join(rows)


def blk_sentence_build(sec, key):
    rows = []
    for it in sec["items"]:
        tiles = "".join('<span class="sbt">%s</span>' % esc(t) for t in it["tiles"])
        rows.append('<div class="sbd"><div class="sbd-t">%s</div><div class="sbd-line">%s</div></div>'
                    % (tiles, f'<span class="ans">{esc(it["sentence"])}</span>' if key else ""))
    return '<div class="sbs">%s</div>' % "".join(rows)


# Fill-the-blank templates: (text with ___ and {N}, answer, every word that would ALSO make sense there).
FILL_TPL = [("I ___ a {N}.", "see", {"see", "saw", "like", "have", "want", "had", "made", "found", "get", "need", "love", "am"}),
            ("Look ___ the {N}.", "at", {"at", "for", "in", "on", "under", "up", "out", "by"}),
            ("The {N} ___ big.", "is", {"is", "was", "looks", "looked", "are", "were", "so", "too", "not", "very"}),
            ("We ___ play with the {N}.", "can", {"can", "will", "did", "could", "may", "must", "do", "would", "all", "want", "like", "love"}),
            ("This is ___ {N}.", "my", {"my", "a", "the", "your", "our", "his", "her", "their", "big", "little", "one", "an", "new", "that", "this", "red", "blue", "good", "funny", "old"}),
            ("Can you ___ the {N}?", "see", {"see", "find", "get", "help", "make", "have", "like", "take", "ride", "eat", "give", "pull", "read", "call", "buy", "wash", "use", "play", "say", "sing", "draw", "want", "hold", "keep", "carry"}),
            ("I like ___ {N}.", "the", {"the", "my", "a", "your", "our", "his", "her", "this", "that", "big", "little", "one", "an", "red", "blue", "new", "funny", "old", "to"}),
            ("Here ___ my {N}.", "is", {"is", "was", "comes", "came", "goes", "sits"})]


def a_an(text: str) -> str:
    """'a igloo' -> 'an igloo'."""
    import re as _re
    return _re.sub(r"\b([Aa]) (?=[aeiouAEIOU])", lambda m: m.group(1) + "n ", text)


def fill_text(it: dict) -> tuple[str, str, set]:
    if "text" in it:                                   # a theme fill-in sentence written out in full (msthemetext.FILLS)
        return it["text"], it["answer"], set()
    t, ans, alts = FILL_TPL[it["tpl"]]
    return a_an(t.replace("{N}", it["noun"])), ans, alts


def blk_fill_sentence(sec, key):
    bank = "".join('<span class="fb-w">%s</span>' % esc(w) for w in sec["bank"])
    rows = []
    for it in sec["items"]:
        text, ans, _ = fill_text(it)
        a, b = text.split("___")
        rows.append('<div class="fs-row">%s<span class="fs-blank">%s</span>%s</div>' % (esc(a), f'<span class="ans">{ans}</span>' if key else "", esc(b)))
    return '<div class="fs"><div class="fb">%s</div>%s</div>' % (bank, "".join(rows))


def blk_picture_sentence(sec, key):
    return ('<div class="ps">%s<div class="ps-lines"><div class="ps-line">%s</div><div class="ps-line"></div></div></div>'
            % (img(sec["obj"], area=sec.get("size", 62), cls="pic"), f'<span class="ans">{esc(sec["sample"])}</span>' if key else ""))


# ================================================================ BLOCKS: reading (one short passage, five ways to show you understood it)
ABBREV = ("Dr.", "Jr.", "Mr.", "Mrs.", "Ms.", "St.")


def sentences_of(text) -> list[str]:
    """A passage (string or list of lines) -> sentences. 'Dr. King' and 'Jr.' do not end a sentence."""
    import re as _re
    raw = " ".join(text) if isinstance(text, (list, tuple)) else str(text or "")
    raw = " ".join(raw.split())
    for i, a in enumerate(ABBREV):
        raw = raw.replace(a, f"\x00{i}\x00")
    out = [x.strip() for x in _re.split(r"(?<=[.!?])\s+", raw) if x.strip()]
    for i, a in enumerate(ABBREV):
        out = [x.replace(f"\x00{i}\x00", a) for x in out]
    return out


def _norm_text(t: str) -> str:
    import re as _re
    return _re.sub(r"[^a-z0-9 ]+", "", " ".join(str(t).lower().split()))


def in_story(phrase: str, passage: str) -> bool:
    """True when the phrase is in the passage as whole words (case and punctuation ignored)."""
    import re as _re
    p, s = _norm_text(phrase), _norm_text(passage)
    return bool(p) and _re.search(r"(?<![a-z0-9])" + _re.escape(p) + r"(?![a-z0-9])", s) is not None


def blk_read_passage(sec, key):
    long = sum(map(len, sec["lines"])) > 170          # a 1st/2nd-grade story sets smaller so it fits the box
    pic = ('<div class="rp-pic">%s</div>' % img(sec["obj"], area=sec.get("size", 84 if long else 96), cls="pic")) if sec.get("obj") else ""
    head = '<div class="rp-h">%s</div>' % esc(sec["heading"]) if sec.get("heading") else ""
    body = " ".join(esc(x) for x in sec["lines"])
    return '<div class="rp%s">%s<div class="rp-t">%s<p class="rp-p">%s</p></div></div>' % (" rp-long" if long else "", pic, head, body)


def blk_story_choice(sec, key):
    rows = []
    for it in sec["items"]:
        ch = "".join('<span class="sc-c">%s%s</span>' % (esc(c), ring(key and c == it["answer"])) for c in it["choices"])
        rows.append('<div class="sc-row"><div class="sc-q">%s</div><div class="sc-ch">%s</div></div>' % (esc(it["q"]), ch))
    return '<div class="sc">%s</div>' % "".join(rows)


def blk_story_words(sec, key):
    cells = "".join('<span class="sw-w">%s%s</span>' % (esc(w), ring(key and w in sec["answers"])) for w in sec["words"])
    return '<div class="sw"><div class="sw-g">%s</div></div>' % cells


def blk_yes_no(sec, key):
    rows = []
    for it in sec["items"]:
        yn = "".join('<span class="yn-c">%s%s</span>' % (w, ring(key and w.lower() == it["answer"])) for w in ("Yes", "No"))
        rows.append('<div class="yn-row"><span class="yn-s">%s</span><span class="yn-ch">%s</span></div>' % (esc(it["s"]), yn))
    return '<div class="yn">%s</div>' % "".join(rows)


def blk_story_order(sec, key):
    rows = ['<div class="so-row"><span class="so-n">%s</span><span class="so-s">%s</span></div>'
            % (f'<span class="ans">{n}</span>' if key else "", esc(t)) for t, n in zip(sec["sentences"], sec["order"])]
    return '<div class="so">%s</div>' % "".join(rows)


def blk_story_cloze(sec, key):
    bank = "".join('<span class="fb-w">%s</span>' % esc(w) for w in sec["bank"])
    rows = []
    for it in sec["items"]:
        a, b = it["text"].split("___")
        rows.append('<div class="cz-row">%s<span class="cz-end"><span class="fs-blank">%s</span>%s</span></div>'
                    % (esc(a), f'<span class="ans">{esc(it["answer"])}</span>' if key else "", esc(b)))
    return '<div class="fs"><div class="fb">%s</div>%s</div>' % (bank, "".join(rows))


def blk_story_draw(sec, key):
    lines = "".join('<div class="ps-line">%s</div>' % (f'<span class="ans">{esc(sec["sample"])}</span>' if key and i == 0 and sec.get("sample") else "")
                    for i in range(sec.get("lines", 2)))
    return '<div class="sd"><div class="wd-box sd-box"></div><div class="ps-lines">%s</div></div>' % lines


# ================================================================ chrome blocks
def blk_badge(sec, key):
    return ('<div class="strip">%s<span class="b1">%s</span><span class="b2">%s</span>%s</div>'
            % (img(sec["icon"], h=30), esc(sec["head"]), esc(sec["line"]), smiley_svg(30)))


def blk_number_bank(sec, key):
    return '<div class="nbank"><b class="nbk-t">Number Bank</b>%s</div>' % "".join('<span class="nbk">%d</span>' % i for i in range(1, 11))


BLOCKS = {"count_write": blk_count_write, "circle_more": blk_circle_more, "match_sets": blk_match_sets, "ten_frame": blk_ten_frame,
          "compare_numbers": blk_compare_numbers, "draw_n": blk_draw_n, "missing_letter": blk_missing_letter,
          "match_words": blk_match_words, "circle_word": blk_circle_word, "sound_boxes": blk_sound_boxes,
          "word_sort": blk_word_sort, "write_draw": blk_write_draw, "badge": blk_badge, "number_bank": blk_number_bank,
          "count_circle": blk_count_circle, "add_pictures": blk_add_pictures, "take_away": blk_take_away,
          "number_sentence": blk_number_sentence, "number_bond": blk_number_bond, "missing_number": blk_missing_number,
          "place_value": blk_place_value, "clock_read": blk_clock_read, "clock_draw": blk_clock_draw,
          "beginning_sound": blk_beginning_sound, "match_letter": blk_match_letter, "sight_word_find": blk_sight_word_find,
          "trace_write": blk_trace_write, "sentence_build": blk_sentence_build, "fill_sentence": blk_fill_sentence,
          "picture_sentence": blk_picture_sentence, "read_passage": blk_read_passage, "story_choice": blk_story_choice,
          "story_words": blk_story_words, "yes_no": blk_yes_no, "story_order": blk_story_order, "story_cloze": blk_story_cloze,
          "story_draw": blk_story_draw}
VALIDATORS: dict = {}        # block type -> fn(section, tag, bad): blocks registered by msblocks
EXTRA_CSS: list[str] = []
PUZZLE_BLOCKS: set = set()      # blocks that may fill the one big box of the "single" layout (registered by msblocks / mspuzzles)
READING = {"story_choice", "story_words", "yes_no", "story_order", "story_cloze"}
CHROME = {"badge", "number_bank"}


# ================================================================ validation
def _pic_word(obj: str, tag: str, bad: list[str]) -> str | None:
    if obj in AMBIGUOUS_ART:
        bad.append(f"{tag}: picture '{obj}' is ambiguous ({AMBIGUOUS_ART[obj]})"); return None
    if obj not in PICTURE_WORDS:
        bad.append(f"{tag}: picture '{obj}' has no approved word (add it to PICTURE_WORDS)"); return None
    return PICTURE_WORDS[obj]


def _real(w: str, tag: str, bad: list[str]) -> None:
    if not is_cvc(w): bad.append(f"{tag}: '{w}' is not a CVC word")
    elif w not in REAL_WORDS: bad.append(f"{tag}: '{w}' is not on the real-word list")


def validate(spec: dict) -> list[str]:
    from .mstheme import check as _theme_check
    bad: list[str] = list(_theme_check(spec)) + header_problems(spec.get("header") or {})
    from .mstheme import spec_pictures as _pics
    for a, b in twin_pictures([p for _, p in _pics(spec)]):
        bad.append(f"pictures '{a}' and '{b}' are the same drawing (byte-identical files) on one page")
    nsec = [s for r in spec["rows"] for s in r["sections"] if s["type"] not in CHROME]
    if spec.get("custom") and [s["type"] for s in nsec] == ["custom_art"]:
        pass                       # a custom_svg drawing with no named skill: one box, same template
    elif spec.get("layout") == "single":
        # one big puzzle: the same header and footer, ONE section that fills the content area
        if len(nsec) != 1 or nsec[0]["type"] not in PUZZLE_BLOCKS:
            bad.append(f"a single-puzzle page holds exactly one puzzle block ({sorted(PUZZLE_BLOCKS)}), not {[s['type'] for s in nsec]}")
    elif not 5 <= len(nsec) <= 6: bad.append(f"page has {len(nsec)} sections; plan 5-6 (one skill practiced 5-6 ways)")
    for r in spec["rows"]:
        if sum(s.get("span", 12) for s in r["sections"]) != 12: bad.append("a row's spans do not add up to 12")
    passages = [s for r in spec["rows"] for s in r["sections"] if s["type"] == "read_passage"]
    story = " ".join(" ".join(s.get("lines") or []) for s in passages)
    if any(s["type"] in READING for r in spec["rows"] for s in r["sections"]) and len(passages) != 1:
        bad.append("reading blocks need exactly one read_passage on the page")
    for r in spec["rows"]:
        for s in r["sections"]:
            t, tag = s["type"], f'section {s.get("num", "-")} ({s["type"]})'
            if t not in BLOCKS:
                bad.append(f"{tag}: unknown block"); continue
            if t == "count_write":
                ns = [c["n"] for c in s["items"]]; ob = [c["obj"] for c in s["items"]]
                if len(set(ob)) != len(ob): bad.append(f"{tag}: two cells use the same picture")
                if len(set(ns)) != len(ns): bad.append(f"{tag}: two cells have the same count")
                if any(not 1 <= n <= 3 * s.get("cap", 3) for n in ns): bad.append(f"{tag}: count over the 3-row cell capacity")
            elif t == "circle_more":
                if len({p["obj"] for p in s["pairs"]}) != len(s["pairs"]): bad.append(f"{tag}: two pairs use the same picture")
                for p in s["pairs"]:
                    if abs(p["left"] - p["right"]) < 2: bad.append(f"{tag}: {p['left']} vs {p['right']} too close (need a gap of 2+)")
                    if p["ask"] not in ("more", "fewer"): bad.append(f"{tag}: ask must be more|fewer")
                    if max(p["left"], p["right"]) > 8 or min(p["left"], p["right"]) < 1: bad.append(f"{tag}: counts outside 1-8")
                winners = {("left" if (p["left"] > p["right"]) == (p["ask"] == "more") else "right") for p in s["pairs"]}
                if len(s["pairs"]) > 1 and len(winners) == 1: bad.append(f"{tag}: the answer is always on the same side")
            elif t == "match_sets":
                nums = s["numbers"]; sets = [x["n"] for x in s["sets"]]
                if sorted(nums) != sorted(sets): bad.append(f"{tag}: numerals {nums} and set counts {sets} do not pair one-to-one")
                if len(set(nums)) != len(nums): bad.append(f"{tag}: duplicate numerals")
                if sets == nums: bad.append(f"{tag}: sets are in the same order as the numerals (lines would not cross)")
                if len({x["obj"] for x in s["sets"]}) != len(sets): bad.append(f"{tag}: two sets use the same picture")
            elif t == "ten_frame":
                for x in s["rows"]:
                    if not 1 <= x["n"] <= 10: bad.append(f"{tag}: n outside 1-10")
                    if x["mode"] not in ("fill", "read"): bad.append(f"{tag}: mode must be fill|read")
            elif t == "compare_numbers":
                for a, b in s["pairs"]:
                    if a == b: bad.append(f"{tag}: equal pair {a},{b} has no bigger number")
                    if not (1 <= a <= s.get("max", 10) and 1 <= b <= s.get("max", 10)): bad.append(f"{tag}: numbers outside 1-{s.get('max', 10)}")
                if sum(a > b for a, b in s["pairs"]) in (0, len(s["pairs"])): bad.append(f"{tag}: the bigger number is always on the same side")
            elif t == "draw_n":
                if not 1 <= s["n"] <= 10: bad.append(f"{tag}: n outside 1-10")
                if not 0 <= s.get("cross", 0) < s["n"]: bad.append(f"{tag}: cross out fewer than {s['n']}")
            elif t == "missing_letter":
                vs = set()
                for c in s["items"]:
                    w = _pic_word(c["obj"], tag, bad)
                    if w and w != c["word"]: bad.append(f"{tag}: picture '{c['obj']}' is '{w}', not '{c['word']}'")
                    _real(c["word"], tag, bad)
                    if c["blank"] != 1 or c["word"][1:2] not in VOWELS: bad.append(f"{tag}: '{c['word']}' must blank the vowel (index 1)")
                    vs.add(c["word"][1:2])
                if len({c["obj"] for c in s["items"]}) != len(s["items"]): bad.append(f"{tag}: duplicate pictures")
                if len(vs) < min(3, len(s["items"])): bad.append(f"{tag}: practise at least 3 different vowels")
            elif t == "match_words":
                ws = s["words"]
                for p in s["pictures"]: _pic_word(p, tag, bad)
                for w in ws: _real(w, tag, bad)
                if sorted(ws) != sorted(PICTURE_WORDS.get(p, "?") for p in s["pictures"]): bad.append(f"{tag}: words and pictures do not pair one-to-one")
                if [PICTURE_WORDS.get(p) for p in s["pictures"]] == ws: bad.append(f"{tag}: pictures are in the same order as the words")
                if len(set(ws)) != len(ws): bad.append(f"{tag}: duplicate words")
            elif t == "circle_word":
                idx = []
                for it in s["items"]:
                    w = _pic_word(it["obj"], tag, bad); ch = it["choices"]
                    if len(ch) != 3 or len(set(ch)) != 3: bad.append(f"{tag}: needs 3 different choices"); continue
                    for c in ch: _real(c, tag, bad)
                    if it["answer"] not in ch or (w and it["answer"] != w): bad.append(f"{tag}: answer for '{it['obj']}' must be '{w}' and be one of the choices")
                    for c in ch:
                        if c != it["answer"] and sum(a != b for a, b in zip(c, it["answer"])) != 1:
                            bad.append(f"{tag}: distractor '{c}' should differ from '{it['answer']}' by exactly one letter")
                    idx.append(ch.index(it["answer"]) if it["answer"] in ch else -1)
                if len(idx) > 1 and len(set(idx)) == 1: bad.append(f"{tag}: the answer is always in the same position")
            elif t == "sound_boxes":
                for w in s["words"]: _real(w, tag, bad)
                if len(set(s["words"])) != len(s["words"]): bad.append(f"{tag}: duplicate words")
            elif t == "word_sort":
                fams, bank = s["families"], s["bank"]
                for w in bank:
                    _real(w, tag, bad)
                    if sum(w.endswith(f) for f in fams) != 1: bad.append(f"{tag}: '{w}' fits {sum(w.endswith(f) for f in fams)} families")
                if len(set(bank)) != len(bank): bad.append(f"{tag}: duplicate words")
                per = {f: sum(w.endswith(f) for w in bank) for f in fams}
                if len(set(per.values())) != 1 or any(v > s.get("lines", 2) for v in per.values()): bad.append(f"{tag}: families must have equal word counts that fit the lines: {per}")
                seq = [next((f for f in fams if w.endswith(f)), "?") for w in bank]
                if sum(1 for i, f in enumerate(seq) if i == 0 or f != seq[i - 1]) <= len(fams): bad.append(f"{tag}: bank is already grouped by family")
            elif t == "write_draw":
                _real(s["sample"], tag, bad)
                if _pic_word(s["sample_obj"], tag, bad) != s["sample"]: bad.append(f"{tag}: sample picture does not match the sample word")

            elif t == "count_circle":
                idx = []
                for it in s["items"]:
                    ch = it["choices"]
                    if len(ch) != 3 or len(set(ch)) != 3: bad.append(f"{tag}: needs 3 different numbers to choose from")
                    if it["n"] not in ch: bad.append(f"{tag}: the count {it['n']} is not one of the choices"); continue
                    if not 1 <= it["n"] <= 2 * s.get("cap", 5): bad.append(f"{tag}: count {it['n']} does not fit 2 rows")
                    if any(not 0 <= c <= 20 for c in ch): bad.append(f"{tag}: choices outside 0-20")
                    idx.append(ch.index(it["n"]))
                if len({it["obj"] for it in s["items"]}) != len(s["items"]): bad.append(f"{tag}: two rows use the same picture")
                if len(idx) > 1 and len(set(idx)) == 1: bad.append(f"{tag}: the answer is always in the same position")
            elif t == "add_pictures":
                for it in s["items"]:
                    if min(it["a"], it["b"]) < 1 or max(it["a"], it["b"]) > 2 * s.get("cap", 3): bad.append(f"{tag}: {it['a']}+{it['b']} groups must be 1-{2 * s.get('cap', 3)}")
                    if it["a"] + it["b"] > s.get("max", 10): bad.append(f"{tag}: sum {it['a'] + it['b']} over {s.get('max', 10)}")
                if len({(it["a"], it["b"]) for it in s["items"]}) != len(s["items"]): bad.append(f"{tag}: duplicate sums")
            elif t == "take_away":
                for it in s["items"]:
                    if not 1 <= it["k"] < it["n"] <= 2 * s.get("cap", 5): bad.append(f"{tag}: {it['n']} take away {it['k']} must have 1 <= k < n <= {2 * s.get('cap', 5)}")
                if len({(it["n"], it["k"]) for it in s["items"]}) != len(s["items"]): bad.append(f"{tag}: duplicate problems")
            elif t == "number_sentence":
                seen = set()
                for a, op, b in s["items"]:
                    if op not in "+-": bad.append(f"{tag}: op must be + or -"); continue
                    v = _ns_value(a, op, b)
                    if v < 0 or a < 0 or b < 0: bad.append(f"{tag}: {a}{op}{b} goes below zero")
                    if v > s.get("max", 10) or max(a, b) > s.get("max", 10): bad.append(f"{tag}: {a}{op}{b} goes over {s.get('max', 10)}")
                    if (a, op, b) in seen: bad.append(f"{tag}: duplicate {a}{op}{b}")
                    seen.add((a, op, b))
            elif t == "number_bond":
                for it in s["items"]:
                    a, b = it["parts"]
                    if a + b != it["whole"]: bad.append(f"{tag}: {a}+{b} is not {it['whole']}")
                    if min(a, b) < 0 or it["whole"] > s.get("max", 10): bad.append(f"{tag}: bond {it['whole']} outside 0-{s.get('max', 10)}")
                    if str(it["blank"]) not in ("whole", "0", "1"): bad.append(f"{tag}: blank must be whole|0|1")
                if len({(it["whole"], tuple(it["parts"])) for it in s["items"]}) != len(s["items"]): bad.append(f"{tag}: duplicate bonds")
            elif t == "missing_number":
                for r_ in s["rows"]:
                    n_ = r_.get("n", 5); bl = r_["blanks"]
                    if r_["step"] not in (1, 2, 5, 10, 100): bad.append(f"{tag}: step {r_['step']} is not 1/2/5/10/100")
                    if not bl or len(bl) > 2 or any(not 0 <= i < n_ for i in bl) or len(set(bl)) != len(bl): bad.append(f"{tag}: 1-2 blanks inside the row")
                    if 0 in bl and 1 in bl: bad.append(f"{tag}: the first two numbers cannot both be blank (no pattern to read)")
                    if r_["start"] < 0 or r_["start"] + (n_ - 1) * r_["step"] > s.get("max", 120): bad.append(f"{tag}: numbers outside 0-{s.get('max', 120)}")
            elif t == "place_value":
                ns = s["numbers"]
                if any(not 11 <= n_ <= 99 for n_ in ns): bad.append(f"{tag}: numbers must be 11-99")
                if len(set(ns)) != len(ns): bad.append(f"{tag}: duplicate numbers")
                if len({n_ // 10 for n_ in ns}) != len(ns): bad.append(f"{tag}: give every number a different tens digit")
            elif t in ("clock_read", "clock_draw"):
                step = s.get("step", 30); times = [(it["h"], it["m"]) for it in s["items"]]
                for h_, m_ in times:
                    if not 1 <= h_ <= 12 or not 0 <= m_ < 60 or m_ % step: bad.append(f"{tag}: {h_}:{m_:02d} is not a {step}-minute time")
                if len(set(times)) != len(times): bad.append(f"{tag}: duplicate times")
                if s.get("mode") == "choose":
                    idx = []
                    for it in s["items"]:
                        ans = _tstr(it["h"], it["m"]); ch = it["choices"]
                        if ans not in ch or len(set(ch)) != 3 or len(ch) != 3: bad.append(f"{tag}: choices must be 3 different times including {ans}"); continue
                        idx.append(ch.index(ans))
                    if len(idx) > 1 and len(set(idx)) == 1: bad.append(f"{tag}: the answer is always in the same position")
            elif t == "beginning_sound":
                from .mstheme import NAMES, first_sound_ok
                idx = []; firsts = []
                for it in s["items"]:
                    nm = NAMES.get(it["obj"])
                    if not nm:
                        # A plain picture key ("pond", "rock") is its own name.
                        plain = str(it["obj"] or "").lower()
                        nm = plain if plain.isalpha() else ""
                    if not nm: bad.append(f"{tag}: picture '{it['obj']}' has no approved name"); continue
                    # Write-the-first-letter: a blend or digraph still has one first letter (frog -> f).
                    blend_ok = (s.get("mode") == "write" and len(nm) >= 3 and nm.isalpha()
                                and nm[0] not in "aeiou" and nm[0] not in "qxy")
                    if not first_sound_ok(nm) and not blend_ok: bad.append(f"{tag}: '{nm}' does not start with one clear letter sound"); continue
                    firsts.append(nm[0])
                    if s.get("mode") == "write": continue
                    ch = it["choices"]
                    if it["answer"] != nm[0]: bad.append(f"{tag}: '{nm}' starts with '{nm[0]}', not '{it['answer']}'")
                    if len(ch) != 3 or len(set(ch)) != 3 or nm[0] not in ch: bad.append(f"{tag}: needs 3 different letters including '{nm[0]}'"); continue
                    if {"c", "k"} <= set(ch): bad.append(f"{tag}: c and k sound the same; offer only one")
                    idx.append(ch.index(nm[0]))
                if len({it["obj"] for it in s["items"]}) != len(s["items"]): bad.append(f"{tag}: duplicate pictures")
                if s.get("mode") == "write" and len(set(firsts)) != len(firsts): bad.append(f"{tag}: two pictures start with the same letter")
                if len(idx) > 1 and len(set(idx)) == 1: bad.append(f"{tag}: the answer is always in the same position")
            elif t == "match_letter":
                from .mstheme import NAMES, first_sound_ok
                firsts = []
                for p in s["pictures"]:
                    nm = NAMES.get(p, "")
                    if not nm or not first_sound_ok(nm): bad.append(f"{tag}: picture '{p}' has no clear first letter sound")
                    firsts.append(nm[:1])
                if sorted(firsts) != sorted(s["letters"]) or len(set(firsts)) != len(firsts): bad.append(f"{tag}: letters and pictures do not pair one-to-one")
                if firsts == s["letters"]: bad.append(f"{tag}: pictures are in the same order as the letters")
            elif t == "sight_word_find":
                tg, ws = s["target"], s["words"]
                if tg not in SIGHT_WORDS: bad.append(f"{tag}: '{tg}' is not on the sight-word list")
                if not 2 <= ws.count(tg) <= 4: bad.append(f"{tag}: show the target 2-4 times (not {ws.count(tg)})")
                for w in ws:
                    if w not in SIGHT_WORDS: bad.append(f"{tag}: '{w}' is not on the sight-word list")
                if len(ws) != 9: bad.append(f"{tag}: needs 9 words (3x3)")
            elif t == "trace_write":
                for w in s["words"]:
                    if w not in SIGHT_WORDS: bad.append(f"{tag}: '{w}' is not on the sight-word list")
                if len(set(s["words"])) != len(s["words"]): bad.append(f"{tag}: duplicate words")
            elif t == "sentence_build":
                from .mstheme import NAMES
                nouns = {w for v in NAMES.values() for w in v.lower().split()}
                from . import msthemetext as _TT
                nouns |= _TT.vocab(spec.get("theme", ""))          # a themed page may build its theme's sentences ("I have a dream.")
                for it in s["items"]:
                    sent = it["sentence"]; words = sent.split()
                    if not sent[:1].isupper() or not sent.endswith((".", "?", "!")): bad.append(f"{tag}: '{sent}' needs a capital and an end mark")
                    if sorted(it["tiles"]) != sorted(words): bad.append(f"{tag}: tiles do not spell '{sent}'")
                    if it["tiles"] == words: bad.append(f"{tag}: tiles are already in order")
                    if not 3 <= len(words) <= 6: bad.append(f"{tag}: '{sent}' needs 3-6 words")
                    for w in words:
                        b_ = w.strip(".?!,")
                        if b_ not in SIGHT_WORDS and b_.lower() not in SIGHT_WORDS and b_.lower() not in nouns: bad.append(f"{tag}: '{b_}' is not a sight word or a picture word")
            elif t == "fill_sentence":
                answers = []
                for it in s["items"]:
                    if "text" in it:
                        if it["text"].count("___") != 1 or not it.get("answer"): bad.append(f"{tag}: a theme fill-in needs one ___ and an answer")
                        others = [w for w in s["bank"] if w != it.get("answer") and w in (it.get("alts") or [])]
                        if others: bad.append(f"{tag}: '{it['text']}' could also take {others}")
                        if sum(1 for o in s["items"] if o.get("text") == it["text"]) > 1: bad.append(f"{tag}: '{it['text']}' is used twice")
                        answers.append(it.get("answer")); continue
                    if not 0 <= it["tpl"] < len(FILL_TPL): bad.append(f"{tag}: unknown sentence"); continue
                    _, ans, alts = fill_text(it); answers.append(ans)
                    others = [w for w in s["bank"] if w != ans and w in alts]
                    if others: bad.append(f"{tag}: '{fill_text(it)[0]}' could also take {others}")
                if sorted(answers) != sorted(s["bank"]) or len(set(answers)) != len(answers): bad.append(f"{tag}: the word bank must hold each answer exactly once")
            elif t == "picture_sentence":
                from .mstheme import NAMES
                nm = NAMES.get(s["obj"])
                if not nm or nm.lower() not in s["sample"].lower(): bad.append(f"{tag}: the sample sentence must name the picture")
            elif t in READING or t == "read_passage":
                _validate_reading(s, t, tag, story, bad, spec.get("theme", ""))
            elif t in VALIDATORS:
                try:
                    VALIDATORS[t](s, tag, bad)
                except (KeyError, IndexError, TypeError, ValueError) as e:
                    bad.append(f"{tag}: malformed section ({type(e).__name__}: {e})")
    return bad


def _validate_reading(s: dict, t: str, tag: str, story: str, bad: list[str], theme: str = "") -> None:
    """Reading blocks are checked against the page's passage: what the child must find is in the story, what is false is not."""
    if t == "read_passage":
        ls = s.get("lines") or []
        if not 3 <= len(ls) <= 6: bad.append(f"{tag}: a passage has 3-6 sentences (not {len(ls)})")
        for x in ls:
            if not x[:1].isupper() or not x.rstrip().endswith((".", "!", "?")): bad.append(f"{tag}: '{x}' needs a capital and an end mark")
            if len(x.split()) > s.get("max_words", 14): bad.append(f"{tag}: '{x}' is longer than {s.get('max_words', 14)} words")
        if sum(len(x) for x in ls) > 420: bad.append(f"{tag}: passage is too long for one page ({sum(len(x) for x in ls)} characters, max 420)")
    elif t == "story_choice":
        idx = []
        if not 2 <= len(s["items"]) <= 3: bad.append(f"{tag}: ask 2-3 questions")
        for it in s["items"]:
            ch = it["choices"]
            if len(ch) != 3 or len(set(ch)) != 3 or it["answer"] not in ch: bad.append(f"{tag}: '{it['q']}' needs 3 different choices including the answer"); continue
            if not in_story(it["answer"], story): bad.append(f"{tag}: the answer '{it['answer']}' is not in the story")
            for c in ch:
                if c != it["answer"] and in_story(c, story): bad.append(f"{tag}: the wrong choice '{c}' is also in the story")
            idx.append(ch.index(it["answer"]))
        if len(idx) > 1 and len(set(idx)) == 1: bad.append(f"{tag}: the answer is always in the same position")
    elif t == "story_words":
        ws, ans = s["words"], set(s["answers"])
        if len(ws) != 6 or len(set(ws)) != 6: bad.append(f"{tag}: needs 6 different words")
        if not 2 <= len(ans) <= 4 or not ans <= set(ws): bad.append(f"{tag}: 2-4 of the words are in the story")
        for w in ws:
            if (w in ans) != in_story(w, story): bad.append(f"{tag}: '{w}' is {'not ' if w in ans else ''}in the story")
    elif t == "yes_no":
        its = s["items"]
        if not 3 <= len(its) <= 4: bad.append(f"{tag}: 3-4 sentences")
        if {it["answer"] for it in its} != {"yes", "no"}: bad.append(f"{tag}: mix yes and no answers")
        for it in its:
            if it["answer"] not in ("yes", "no"): bad.append(f"{tag}: answer must be yes|no"); continue
            if (it["answer"] == "yes") != in_story(it["s"], story): bad.append(f"{tag}: '{it['s']}' is marked {it['answer']} but is {'' if in_story(it['s'], story) else 'not '}in the story")
            elif it["answer"] == "no":
                from . import mspassages as _PS
                why = _PS.false_problem(it["s"], sentences_of(story), theme)
                if why and it.get("own_false") and _PS.story_false_ok(it["s"], sentences_of(story)):
                    why = None      # the activity author's own false statement, accepted by msplan._falses too
                if why: bad.append(f"{tag}: false sentence '{it['s']}' {why}")
    elif t == "story_order":
        sent, order = s["sentences"], s["order"]
        pos = [_norm_text(story).find(_norm_text(x)) for x in sent]
        if len(sent) != 3: bad.append(f"{tag}: order 3 sentences")
        if any(not in_story(x, story) for x in sent): bad.append(f"{tag}: every sentence must come from the story")
        elif sorted(order) != list(range(1, len(sent) + 1)) or [sorted(pos).index(p) + 1 for p in pos] != order:
            bad.append(f"{tag}: the numbers {order} are not the story order")
        if order == sorted(order): bad.append(f"{tag}: sentences are already in story order")
    elif t == "story_cloze":
        answers = [it["answer"] for it in s["items"]]
        for it in s["items"]:
            if it["text"].count("___") != 1: bad.append(f"{tag}: one blank per sentence"); continue
            if not in_story(it["text"].replace("___", it["answer"]), story): bad.append(f"{tag}: '{it['text']}' with '{it['answer']}' is not a sentence from the story")
        if sorted(answers) != sorted(s["bank"]) or len(set(answers)) != len(answers): bad.append(f"{tag}: the word bank must hold each answer exactly once")
        if s["bank"] == answers and len(answers) > 1: bad.append(f"{tag}: the bank is in the same order as the sentences")


# ================================================================ page assembly
def css() -> str:
    fonts = "".join("@font-face{font-family:'Andika';font-weight:%d;src:url('%s') format('woff2')}\n" % (wt, p.as_uri()) for p, wt in zip(FONT_ANDIKA, (400, 700)))
    fonts += "@font-face{font-family:'Fredoka';font-weight:300 700;src:url('%s') format('truetype')}\n" % FONT_DISPLAY.as_uri()
    root = f":root{{--pad:{PAD}px;--g:{GUT}px;--sw:{SW}px;--r:{RAD}px;--ink:{INK};--acc:{ACCENT};--grey:{GREY}}}\n"
    return fonts + root + CSS + "".join(EXTRA_CSS)


CSS = r"""
@page{size:8.5in 11in;margin:0}
*{box-sizing:border-box}
html,body{margin:0;padding:0;background:#fff}
body{font-family:'Andika',sans-serif;color:var(--ink);-webkit-print-color-adjust:exact;print-color-adjust:exact}
.page{position:relative;width:816px;height:1056px;overflow:hidden;padding:var(--pad);display:flex;flex-direction:column;background:#fff}
.frame{position:absolute;left:26px;top:26px;right:26px;bottom:26px;border:var(--sw) solid var(--ink);border-radius:calc(var(--r) + 6px);pointer-events:none}
/* header */
.nameline{display:flex;gap:22px;font-size:13px;align-items:flex-end;height:22px}
.nameline .f{display:flex;align-items:flex-end;gap:6px}.nameline .f i{display:block;border-bottom:var(--sw) solid var(--ink);height:12px;flex:1}
.nameline .f1{flex:3}.nameline .f2{flex:1.5}.nameline .f3{flex:1.7}
.hd{position:relative;height:146px;margin-top:6px;margin-bottom:var(--g)}
.hd>*{position:absolute}
.hd-pat{position:absolute;left:0;top:0;z-index:0}
.hd-deco{position:absolute;z-index:2;display:flex;align-items:center;justify-content:center}
.hd-deco img{max-width:100%;max-height:100%}
.hd-g{display:block}.hd-g svg{width:100%;height:100%}
.hd>.bub,.hd>.cloud,.hd>.tag,.hd>.hd-side,.hd>div:not(.hd-deco){z-index:1}
.bub{font-family:'Fredoka';font-weight:600;font-size:15px;line-height:1.15;text-align:center;display:flex;align-items:center;justify-content:center;padding:0 12px}
.bub svg,.cloud svg{position:absolute;left:0;top:0;overflow:visible}
.bub span{position:relative}
.cloud svg{width:100%;height:100%}
.cloud .t{position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;padding:0 24px}
.cloud h1{margin:0;font-family:'Fredoka';font-weight:700;font-size:36px;line-height:1.05}
.tag{left:0;right:0;top:122px;height:24px;display:flex;justify-content:center;align-items:center;gap:14px;font-family:'Fredoka';font-weight:600;font-size:17px}
.tag span{display:flex;align-items:center;gap:14px}
.keytag{position:absolute;left:50%;transform:translateX(-50%);top:12px;background:#fff;border:var(--sw) solid var(--acc);color:var(--acc);border-radius:var(--r);font-family:'Fredoka';font-weight:700;font-size:15px;padding:3px 12px;z-index:5}
/* grid of sections */
.rows{flex:1;display:flex;flex-direction:column;gap:var(--g);min-height:0}
.row{display:grid;grid-template-columns:repeat(12,1fr);gap:var(--g);min-height:0}
.sec{border:var(--sw) solid var(--ink);border-radius:var(--r);padding:12px 14px;display:flex;flex-direction:column;min-width:0;min-height:0;position:relative;background:#fff}
.sec-h{display:flex;gap:10px;align-items:center}
.num{flex:none;width:32px;height:32px;border-radius:50%;background:var(--ink);color:#fff;font-family:'Fredoka';font-weight:600;font-size:18px;display:flex;align-items:center;justify-content:center}
.ins{font-family:'Fredoka';font-weight:500;font-size:16px;line-height:1.2}.ins b{font-weight:700}
.sec-b{flex:1;display:flex;align-items:center;justify-content:center;min-height:0;margin-top:8px}
.sec-b>*{width:100%}
.ic{display:block;flex:none}
.group{display:flex;flex-direction:column;align-items:center;justify-content:center}
.grow{display:flex;justify-content:center;align-items:center}
.nb{border:var(--sw) solid var(--ink);border-radius:var(--r);display:flex;align-items:center;justify-content:center;font-weight:700;background:#fff}
.ans{color:var(--acc);font-weight:700}
.circ{position:absolute;left:-4px;top:-4px;right:-4px;bottom:-4px;border:2.6px solid var(--acc);border-radius:calc(var(--r) + 4px);pointer-events:none}
/* count & write */
.cw-grid{display:grid;height:100%;align-items:center}
.cw-cell{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:9px;padding:0 6px;border-left:1.5px dashed #b0b0b0}
.cw-cell:first-child{border-left:none}
/* circle more */
.cm{display:flex;flex-direction:column;justify-content:center;gap:10px}
.cm-row{display:flex;align-items:center;gap:8px}
.cm-box{position:relative;flex:1;border:var(--sw) solid var(--ink);border-radius:var(--r);display:flex;align-items:center;justify-content:center}
.cm-pill{flex:none;border:var(--sw) solid var(--ink);border-radius:99px;font-family:'Fredoka';font-weight:700;font-size:12px;padding:3px 8px;letter-spacing:.3px;background:#fff}
/* matching (numbers->sets, words->pictures) */
.m{display:flex;align-items:stretch;justify-content:center}
.m-col{display:flex;flex-direction:column}
.m-mid{flex:1;position:relative}
.m-lines{position:absolute;left:0;top:0;width:100%;height:100%;overflow:visible}
.m-l,.m-r{display:flex;align-items:center;position:relative}
.m-l{justify-content:flex-end;gap:6px}.m-r{justify-content:flex-start;gap:6px}
.dot{display:block;width:10px;height:10px;border-radius:50%;background:var(--ink);flex:none}
.m-l .dot{margin-right:-5px}.m-r .dot{margin-left:-5px}
.m-num{width:46px;height:40px;border:var(--sw) solid var(--ink);border-radius:var(--r);display:flex;align-items:center;justify-content:center;font-weight:700;font-size:24px}
.m-set{flex:1;height:calc(100% - 4px);border:var(--sw) solid var(--ink);border-radius:var(--r);display:flex;align-items:center;justify-content:center}
.m-word{min-width:80px;height:38px;border:var(--sw) solid var(--ink);border-radius:var(--r);display:flex;align-items:center;justify-content:center;font-weight:700;font-size:23px;padding:0 10px}
.m-pic{flex:1;display:flex;align-items:center;justify-content:center}
/* ten frames */
.tfs{display:flex;flex-direction:column;justify-content:center;gap:6px}
.tf-row{display:flex;align-items:center;gap:10px;justify-content:center}
.tf-lab{width:62px;display:flex;justify-content:center;align-items:center}
.tf-n{font-weight:700;font-size:32px}
.tf-q{font-size:12px;font-weight:700;text-align:center;line-height:1.15}
.tf{display:grid;grid-template-columns:repeat(5,27px);grid-template-rows:repeat(2,26px);border:var(--sw) solid var(--ink);border-radius:6px;background:#fff;overflow:hidden}
.tf-cell{border-right:1.5px solid var(--ink);border-bottom:1.5px solid var(--ink);display:flex;align-items:center;justify-content:center}
.tf-cell:nth-child(5n){border-right:none}.tf-cell:nth-child(n+6){border-bottom:none}
.tf-dot{display:block;width:18px;height:18px;border-radius:50%;background:#d2d2d2;border:1.6px solid var(--grey)}
.tf-dot.ring{background:#fff}
.tf-dot.ring.key{background:var(--acc);border-color:var(--acc)}
.tf-end{width:62px;display:flex;justify-content:center;align-items:center}
.tf-hint{font-size:12px;color:#555;text-align:center;line-height:1.15}
/* compare numbers */
.cn{display:grid;grid-template-columns:auto auto;gap:16px 22px;justify-content:center;align-content:center}
.cn-pair{display:flex;align-items:center;justify-content:center;gap:7px}
.cn-n{position:relative;width:56px;height:48px;border:var(--sw) solid var(--ink);border-radius:var(--r);display:flex;align-items:center;justify-content:center;font-weight:700;font-size:30px}
.cn-or{font-size:11.5px;color:#555}
/* draw n */
.dn{display:flex;flex-direction:column;height:100%;gap:8px}
.dn-area{flex:1;border:var(--sw) dashed var(--ink);border-radius:var(--r);display:flex;align-items:center;justify-content:center;min-height:60px}
.dn-foot{display:flex;align-items:center;justify-content:flex-end;gap:10px;font-size:13px}
/* words */
.ml-grid{display:grid;grid-template-columns:1fr 1fr;gap:16px 8px;align-content:center}
.ml-cell{display:flex;align-items:center;justify-content:center;gap:6px}
.ml-cell .ic{margin-right:2px}
.lts{display:flex;align-items:center;gap:7px}
.lt{font-weight:700;font-size:32px;line-height:1;min-width:20px;text-align:center}
.lt.blank{width:38px;height:40px;border:var(--sw) solid var(--ink);border-radius:var(--r);display:flex;align-items:center;justify-content:center;background:#fff}
.cwd{display:flex;flex-direction:column;justify-content:center;gap:10px}
.cwd-row{display:flex;align-items:center;gap:10px;justify-content:space-between;padding:0 4px}
.cwd-row .pic{margin-right:6px}
.cwd-ch{display:flex;gap:16px;flex:1;justify-content:space-around}
.cw-w{position:relative;font-weight:700;font-size:24px;padding:3px 8px}
.sb{display:flex;flex-direction:column;justify-content:center;gap:12px}
.sb-row{display:flex;align-items:center;justify-content:center;gap:8px}
.tile{width:40px;height:40px;border:var(--sw) solid var(--ink);border-radius:var(--r);display:flex;align-items:center;justify-content:center;font-weight:700;font-size:25px}
.plus,.eq{font-weight:700;font-size:20px;color:var(--ink)}
.sb-line{width:104px;height:38px;border-bottom:var(--sw) solid var(--ink);display:flex;align-items:flex-end;justify-content:center;font-size:26px;padding-bottom:2px}
.ws{display:flex;gap:12px;align-items:stretch;height:100%}
.wb{width:112px;border:var(--sw) dashed var(--ink);border-radius:var(--r);padding:6px 6px 8px;display:flex;flex-direction:column;align-items:center;gap:5px}
.wb-t{font-family:'Fredoka';font-weight:700;font-size:14px}
.wb-g{display:grid;grid-template-columns:1fr 1fr;gap:6px 8px;flex:1;align-content:center;font-weight:700;font-size:20px;text-align:center}
.ws-cols{flex:1;display:grid;grid-template-columns:repeat(3,1fr);gap:10px}
.ws-col{display:flex;flex-direction:column;gap:7px;justify-content:center}
.ws-head{font-family:'Fredoka';font-weight:700;font-size:20px;text-align:center;border:var(--sw) solid var(--ink);border-radius:var(--r);padding:1px 0;background:#fff}
.ws-line{height:34px;border-bottom:var(--sw) solid var(--ink);display:flex;align-items:flex-end;justify-content:center;font-size:21px;padding-bottom:1px}
.wd{display:flex;flex-direction:column;gap:6px;height:100%}
.wd-top{display:flex;align-items:flex-end;gap:10px;font-size:14px;font-weight:700}
.wd-line{flex:1;border-bottom:var(--sw) solid var(--ink);height:28px;display:flex;align-items:flex-end;justify-content:center;font-size:24px}
.wd-box{flex:1;border:var(--sw) dashed var(--ink);border-radius:var(--r);display:flex;align-items:center;justify-content:center;min-height:50px}
/* strip + footer */
.strip-sec{padding:0 18px;align-items:center;justify-content:center;flex-direction:row}
.strip{display:flex;align-items:center;justify-content:center;gap:14px;width:100%}
.strip .b1{font-family:'Fredoka';font-weight:700;font-size:25px}.strip .b2{font-family:'Fredoka';font-weight:500;font-size:18px}
.nbank{display:flex;align-items:center;justify-content:space-between;gap:6px}
.nbk-t{font-family:'Fredoka';font-weight:600;font-size:13px}
.nbk{width:34px;height:30px;border:var(--sw) solid var(--ink);border-radius:var(--r);display:flex;align-items:center;justify-content:center;font-weight:700;font-size:17px}
.ft{height:30px;display:flex;align-items:center;gap:12px;margin-top:var(--g)}
.ft .rule{flex:1;border-top:1.5px solid #b0b0b0}
.ft .mot{display:flex;align-items:center;gap:10px;font-family:'Fredoka';font-weight:500;font-size:15px}
.cp{text-align:center;font-size:8.5px;color:#666;height:12px;line-height:12px;margin-top:2px}
/* v3 blocks */
.folio{position:absolute;right:40px;bottom:28px;font-size:12px;color:#444}
.cc{display:flex;flex-direction:column;justify-content:center;gap:12px}
.cc-row{display:flex;align-items:center;gap:10px}
.cc-g{flex:1;display:flex;justify-content:center}
.cc-ch{display:flex;gap:8px}
.cc-n{position:relative;width:38px;height:36px;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:22px;border:var(--sw) solid var(--ink);border-radius:var(--r)}
.ap{display:flex;flex-direction:column;justify-content:center;gap:12px}
.ap-row{display:flex;align-items:center;justify-content:center;gap:9px}
.op{font-weight:700;font-size:24px;line-height:1}
.ta-g{display:flex;justify-content:center;min-width:90px}
.pill{flex:none;border:var(--sw) solid var(--ink);border-radius:99px;font-family:'Fredoka';font-weight:600;font-size:12px;padding:3px 8px;background:#fff;white-space:nowrap}
.xo{position:relative;display:block}
.xx{position:absolute;inset:-2px}
.xx::before,.xx::after{content:"";position:absolute;left:50%;top:-2px;bottom:-2px;width:3px;margin-left:-1.5px;background:var(--acc);border-radius:2px}
.xx::before{transform:rotate(45deg)}.xx::after{transform:rotate(-45deg)}
.ns{display:grid;gap:14px 14px;align-content:center;justify-items:center}
.ns-eq{display:flex;align-items:center;gap:6px;font-weight:700;font-size:24px}
.bonds{display:flex;justify-content:space-around;align-items:center}
.bond{position:relative;width:150px;height:126px}
.bond-l{position:absolute;inset:0;width:150px;height:126px}
.nbd{position:absolute;width:52px;height:52px;border-radius:50%;border:var(--sw) solid var(--ink);background:#fff;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:25px}
.nbd.w{left:49px;top:2px}.nbd.p0{left:4px;top:70px}.nbd.p1{left:94px;top:70px}
.mn{display:flex;flex-direction:column;gap:14px;justify-content:center}
.mn-row{display:flex;justify-content:center;gap:7px}
.mn-b{width:52px;height:42px;border:var(--sw) solid var(--ink);border-radius:var(--r);display:flex;align-items:center;justify-content:center;font-weight:700;font-size:21px;background:#fff}
.mn-b.blank{border-style:dashed}
.pv{display:flex;justify-content:space-around;align-items:center}
.pv-cell{display:flex;flex-direction:column;align-items:center;gap:8px}
.pv-pic{display:block}
.pv-row{display:flex;align-items:center;gap:5px;font-size:13px;font-weight:700}
.ck{display:grid;align-items:center;justify-items:center;gap:8px}
.ck-cell{display:flex;flex-direction:column;align-items:center;gap:6px}
.clk{display:block;flex:none}
.ck-line{width:66px;height:28px;border-bottom:var(--sw) solid var(--ink);display:flex;align-items:flex-end;justify-content:center;font-size:21px}
.ck-lab{font-weight:700;font-size:20px}
.ck-rows{display:flex;flex-direction:column;gap:8px;justify-content:center}
.ck-row{display:flex;align-items:center;gap:12px;justify-content:center}
.ck-ch{display:flex;gap:10px}
.ck-c{position:relative;font-weight:700;font-size:21px;padding:3px 7px}
.bs-cell{display:flex;align-items:center;justify-content:center;gap:12px}
.bs-l{position:relative;font-weight:700;font-size:28px;padding:0 10px;line-height:1.2}
.sw{display:flex;align-items:center;gap:12px}
.sw-t{font-size:13px;display:flex;flex-direction:column;align-items:center;gap:2px;width:58px}.sw-t b{font-size:22px;border-bottom:var(--sw) solid var(--ink)}
.sw-g{flex:1;display:grid;grid-template-columns:repeat(3,1fr);gap:8px 10px}
.sw-w{position:relative;text-align:center;font-weight:700;font-size:19px;border:1.5px solid #9a9a9a;border-radius:99px;padding:3px 0}
.tw{display:flex;flex-direction:column;justify-content:center;gap:10px}
.tw-row{display:flex;align-items:flex-end;gap:16px;justify-content:center}
.tw-trace{width:110px;text-align:center;font-weight:700;font-size:30px;color:#c2c2c2;letter-spacing:2px;line-height:1}
.tw-line{width:130px;height:30px;border-bottom:var(--sw) solid var(--ink);display:flex;align-items:flex-end;justify-content:center;font-size:24px}
.sbs{display:flex;flex-direction:column;justify-content:center;gap:12px}
.sbd{display:flex;flex-direction:column;gap:5px}
.sbd-t{display:flex;flex-wrap:wrap;gap:4px 5px;justify-content:center;padding:0 4px}
.sbt{border:var(--sw) solid var(--ink);border-radius:8px;padding:1px 6px;font-weight:700;font-size:15px;background:#fff}
.sbd-line{margin:0 6px;height:26px;border-bottom:var(--sw) solid var(--ink);display:flex;align-items:flex-end;justify-content:center;font-size:17px}
.fs{display:flex;flex-direction:column;gap:9px;justify-content:center}
.fb{display:flex;justify-content:center;gap:10px;border:var(--sw) dashed var(--ink);border-radius:var(--r);padding:4px 8px;align-self:center}
.fb-w{font-weight:700;font-size:18px;padding:0 6px}
.fs-row{font-size:18px;display:flex;align-items:flex-end;justify-content:center;white-space:pre}
.fs-blank{display:inline-flex;width:64px;height:24px;border-bottom:var(--sw) solid var(--ink);margin:0 4px;justify-content:center;align-items:flex-end}
.ps{display:flex;align-items:center;gap:14px;height:100%}
.ps-lines{flex:1;display:flex;flex-direction:column;gap:14px}
.ps-line{height:30px;border-bottom:var(--sw) solid var(--ink);display:flex;align-items:flex-end;font-size:17px;padding-left:4px}
/* reading */
.rp{display:flex;align-items:center;gap:16px;padding:0 6px}
.rp-pic{flex:0 0 auto;display:flex;align-items:center}
.rp-t{flex:1;display:flex;flex-direction:column;gap:4px}
.rp-h{font-family:'Fredoka';font-weight:700;font-size:18px;line-height:1.15}
.rp-p{margin:0;font-size:19px;line-height:1.5}
.rp-long .rp-p{font-size:16px;line-height:1.42}
.rp-t{gap:2px}
.sc{display:flex;flex-direction:column;justify-content:center;gap:8px}
.sc-q{font-size:15.5px;font-weight:700;line-height:1.25}
.sc-ch{display:flex;gap:8px;justify-content:center;margin-top:4px}
.sc-c{position:relative;border:1.5px solid #9a9a9a;border-radius:99px;padding:2px 10px;font-size:15px;white-space:nowrap}
.yn{display:flex;flex-direction:column;justify-content:center;gap:10px}
.yn-row{display:flex;align-items:center;gap:8px}
.yn-s{flex:1;font-size:14.5px;line-height:1.22}
.yn-ch{display:flex;gap:6px;flex:0 0 auto}
.yn-c{position:relative;font-weight:700;font-size:15px;border:1.5px solid #9a9a9a;border-radius:99px;padding:1px 9px}
.so{display:flex;flex-direction:column;justify-content:center;gap:7px}
.so-row{display:flex;align-items:center;gap:10px}
.so-n{flex:0 0 auto;width:34px;height:32px;border:var(--sw) solid var(--ink);border-radius:var(--r);display:flex;align-items:center;justify-content:center;font-size:20px;font-weight:700}
.so-s{flex:1;font-size:14.5px;line-height:1.22}
.fs:has(.cz-row){gap:5px}
.cz-end{white-space:nowrap}
.fs .fb:has(+.cz-row){padding:2px 8px}
.cz-row{font-size:14px;line-height:1.22;text-align:center}
.cz-row .fs-blank{width:84px;height:20px;vertical-align:bottom}
.sd{display:flex;align-items:stretch;gap:16px;height:100%}
.sd-box{flex:0 0 40%}
.sd .ps-lines{justify-content:center}
/* the key's sample sentence sits on the first writing line without growing it: an in-flow answer made the line taller,
   recentred the lines, and the key no longer matched its activity (d17298d9 p19: 3.5% of the print "missing") */
.sd .ps-line{position:relative}
.sd .ps-line>.ans{position:absolute;left:4px;bottom:0;white-space:nowrap}
"""


def render_section(s: dict, key: bool) -> str:
    body = BLOCKS[s["type"]](s, key)
    style = f'grid-column:span {s.get("span", 12)}'
    if s["type"] in CHROME:
        return f'<section class="sec strip-sec" style="{style}">{body}</section>'
    if s.get("single"):      # the one big puzzle: no number badge, the instruction heads the box
        return (f'<section class="sec sec-one" style="{style}" data-type="{s["type"]}" data-single="1"><div class="sec-h"><span class="ins">{s["title"]}</span></div>'
                f'<div class="sec-b">{body}</div></section>')
    return (f'<section class="sec" style="{style}" data-type="{s["type"]}"><div class="sec-h"><span class="num">{s["num"]}</span>'
            f'<span class="ins">{s["title"]}</span></div><div class="sec-b">{body}</div></section>')


def _wrap(text: str, chars: int) -> list[str]:
    lines, cur = [], ""
    for w in text.split():
        if cur and len(cur) + 1 + len(w) > chars:
            lines.append(cur); cur = w
        else:
            cur = (cur + " " + w).strip()
    return lines + ([cur] if cur else [])


def title_fit(title: str, width: float) -> tuple[int, list[str]]:
    """Largest Fredoka size (36 down to 20) at which the title wraps into 2 lines inside the cloud."""
    for fs in (36, 34, 32, 30, 28, 26, 24, 22, 20):
        chars = int(width / (fs * 0.56))
        lines = _wrap(title, chars)
        if len(lines) <= 2 and all(len(x) <= chars for x in lines):
            return fs, lines
    return 20, _wrap(title, int(width / (20 * 0.56)))[:3]


def render_header(h: dict) -> str:
    CW = PAGE_W - 2 * PAD
    mh = h.get("mascot_h", 132)
    owl_w = mh * icon(h["mascot"])[1]
    cw, ch = h.get("cloud_w", 256), h.get("cloud_h", 118)
    cx = (CW - cw) / 2
    tfs, tlines = title_fit(h["title"], cw - 44)
    bw, bh = 112, 82
    def bub(x, y, text, tail):
        return ('<div class="bub" style="left:%.0fpx;top:%dpx;width:%dpx;height:%dpx"><svg width="%d" height="%d"><path d="%s" fill="#fff" stroke="%s" stroke-width="%d" stroke-linejoin="round"/></svg><span>%s</span></div>'
                % (x, y, bw, bh, bw, bh, bubble_path(bw, bh, tail), INK, SW, text))
    side_w = 76
    return (
        '<div class="nameline"><div class="f f1">Name:<i></i></div><div class="f f2">Class:<i></i></div><div class="f f3">Date:<i></i></div></div>'
        '<div class="hd">'
        f'<div style="left:0;top:6px">{img(h["mascot"], h=mh, cls="owl-img")}</div>'
        + bub(owl_w + 8, 12, h["bubble_left"], "left") +
        f'<div class="cloud" style="left:{cx:.0f}px;top:2px;width:{cw}px;height:{ch}px"><svg viewBox="0 0 {cw} {ch}"><path d="{cloud_path(cw, ch)}" fill="#fff" stroke="{INK}" stroke-width="{SW}" stroke-linejoin="round"/></svg>'
        f'<div class="t"><h1 style="font-size:{tfs}px">{"<br>".join(esc(x) for x in tlines)}</h1></div></div>'
        + bub(CW - side_w - 6 - bw, 12, h["bubble_right"], "right") +
        f'<div class="hd-side" style="left:{CW - side_w}px;top:62px">{img(h["side_icon"], box=side_w)}</div>'
        + header_decor_html(h, CW, owl_w, cx, cw) +
        '<div class="tag">' + "".join(f"<span>{star_svg(15) if i else ''}{esc(w)}</span>" for i, w in enumerate(h["tagline"])) + '</div></div>')


def render_page(spec: dict, key: bool = False, folio: int | None = None) -> str:
    return (f'<!doctype html><html><head><meta charset="utf-8"><title>{esc(spec["title"])}</title><style>{css()}</style></head><body>'
            + fragment(spec, key, folio) + '</body></html>')


def page_css() -> str:
    """CSS for packet.html when multi-section pages sit between the SVG pages."""
    from . import activity_templates as AT
    extra = (AT.extra_font_css() + AT.ms_branded_css()) if AT.resolve_active_template().get("id") == "multi-section-branded" else ""
    return css() + "\n.ms-page{break-after:page;page-break-after:always}\n" + extra


def fragment(spec: dict, key: bool = False, folio: int | None = None) -> str:
    """One page as a <div class="page">: the unit packet.build places in packet.html."""
    rows = ""
    for r in spec["rows"]:
        fl = ("0 0 %spx" % r["h"]) if r.get("h") else ("%s 1 0" % r.get("flex", 1))
        rows += '<div class="row" style="flex:%s">%s</div>' % (fl, "".join(render_section(s, key) for s in r["sections"]))
    f = spec["footer"]
    foot = ('<div class="ft"><i class="rule"></i><span class="mot">%s<span>%s</span>%s</span><i class="rule"></i></div>'
            % (img(f["icon"], h=22), esc(f["motto"]), img(f["icon"], h=22)))
    keytag = '<div class="keytag">ANSWER KEY</div>' if key else ""
    fol = f'<div class="folio">{folio}</div>' if folio is not None else ""
    from . import activity_templates as AT
    if AT.resolve_active_template().get("id") == "multi-section-branded":
        return (f'<div class="page ms-page ms-branded"><div class="frame"></div>{keytag}{AT.ms_branded_header_html(spec)}<div class="rows">{rows}</div>{AT.ms_branded_footer_html()}'
                f'<div class="cp">&copy; {esc(spec.get("brand", "Oak & Wonder Studio"))} &middot; for classroom and home use</div>{fol}</div>')
    return (f'<div class="page ms-page"><div class="frame"{frame_style(spec["header"])}></div>{keytag}{render_header(spec["header"])}<div class="rows">{rows}</div>{foot}'
            f'<div class="cp">&copy; {esc(spec.get("brand", "Oak & Wonder Studio"))} &middot; for classroom and home use</div>{fol}</div>')


# ================================================================ checks + build
def layout_report(html_path: Path) -> dict:
    """Open the page in the same Chromium the PDF uses. Returns {"problems": [...], "info": {...}}."""
    from .common import _get_browser
    b = _get_browser(); ctx = b.new_context(viewport={"width": PAGE_W, "height": PAGE_H}); pg = ctx.new_page()
    try:
        pg.goto(html_path.resolve().as_uri(), wait_until="load"); pg.evaluate("() => document.fonts.ready")
        return pg.evaluate("""(MIN) => { const out=[], info={fill:[], minIcon:999};
          const secs=[...document.querySelectorAll('.sec:not(.strip-sec)')];
          document.querySelectorAll('.sec').forEach((s,i)=>{ const r=s.getBoundingClientRect();
            if (s.scrollHeight>s.clientHeight+1 || s.scrollWidth>s.clientWidth+1) out.push('box '+(i+1)+' overflows '+s.scrollHeight+'/'+s.clientHeight);
            s.querySelectorAll('img,.nb,.tf,.cn-n,.tile,.m-word,.m-num,.clk,.pv-pic,.bond,.mn-b,.cc-n,.sbt,.sw-w,.fb,.tw-line,.sbd-line,.fs-row,.lx').forEach(e=>{const q=e.getBoundingClientRect(); if(q.left<r.left+2||q.right>r.right-2||q.top<r.top+2||q.bottom>r.bottom-2) out.push('box '+(i+1)+': '+(e.className||e.tagName)+' touches/leaves the box edge');});
            s.querySelectorAll('.group').forEach(g=>{const imgs=[...g.querySelectorAll('img')]; if (imgs.length !== +g.dataset.n) out.push('box '+(i+1)+': group shows '+imgs.length+' pictures but data-n='+g.dataset.n);
              for(let a=0;a<imgs.length;a++)for(let c=a+1;c<imgs.length;c++){const A=imgs[a].getBoundingClientRect(),B=imgs[c].getBoundingClientRect(); if(A.left<B.right-0.5&&B.left<A.right-0.5&&A.top<B.bottom-0.5&&B.top<A.bottom-0.5) out.push('box '+(i+1)+': objects overlap');}
              imgs.forEach(m=>{const q=m.getBoundingClientRect(); const mx=Math.max(q.width,q.height); info.minIcon=Math.min(info.minIcon,mx); if(mx<MIN) out.push('box '+(i+1)+': object only '+mx.toFixed(0)+'px');});});
          });
          secs.forEach((s,i)=>{ const b=s.querySelector('.sec-b'); const br=b.getBoundingClientRect(); const kids=[...b.querySelectorAll('*')].map(e=>e.getBoundingClientRect()).filter(q=>q.width>0&&q.height>0);
            const u={l:Math.min(...kids.map(q=>q.left)),r:Math.max(...kids.map(q=>q.right)),t:Math.min(...kids.map(q=>q.top)),b:Math.max(...kids.map(q=>q.bottom))};
            const fh=(u.b-u.t)/br.height, fw=(u.r-u.l)/br.width; info.fill.push([i+1,+fh.toFixed(2),+fw.toFixed(2)]);
            if (s.dataset.single) { if (fh<0.72 || fh*fw<0.5) out.push('puzzle does not fill the page (content fills '+(fh*100).toFixed(0)+'% x '+(fw*100).toFixed(0)+'% of the box)'); }
            else if (fh<0.55 || fw<0.6) out.push('box '+(i+1)+' is sparse (content fills '+(fh*100).toFixed(0)+'% x '+(fw*100).toFixed(0)+'% of its body)'); });
          const rows=[...document.querySelectorAll('.row')]; const edges=[];
          rows.forEach((r,ri)=>{ const ss=[...r.children].map(e=>e.getBoundingClientRect()); const hs=ss.map(q=>Math.round(q.height)); if(Math.max(...hs)-Math.min(...hs)>1) out.push('row '+(ri+1)+' boxes differ in height '+hs);
            if (ss.length>1) edges.push(ss.slice(0,-1).map(q=>Math.round(q.right))); });
          for (let i=1;i<edges.length;i++) if (JSON.stringify(edges[i])!==JSON.stringify(edges[0]) && edges[i].length===edges[0].length) out.push('inner edges differ between rows: '+JSON.stringify(edges));
          info.edges=edges;
          const gaps=[]; for(let i=1;i<rows.length;i++){gaps.push(Math.round(rows[i].getBoundingClientRect().top-rows[i-1].getBoundingClientRect().bottom));}
          info.rowGaps=gaps; if (gaps.some(g=>Math.abs(g-gaps[0])>1)) out.push('uneven gutters between rows '+gaps);
          const hd=document.querySelector('.hd');
          if (hd) { const hr=hd.getBoundingClientRect(); const decos=[...hd.querySelectorAll('.hd-deco')];
            const others=[...hd.querySelectorAll('.bub,.cloud,.owl-img,.hd-side,.tag span')];
            decos.forEach((d,i)=>{ const q=d.getBoundingClientRect(); const nm=d.dataset.deco;
              if (q.left<hr.left-1||q.right>hr.right+1||q.top<hr.top-1||q.bottom>hr.bottom+1) out.push('header decoration '+nm+' leaves the header');
              others.forEach(o=>{ const r=o.getBoundingClientRect(); if (q.left<r.right-2&&r.left<q.right-2&&q.top<r.bottom-2&&r.top<q.bottom-2) out.push('header decoration '+nm+' overlaps '+(o.className||'the step strip')); }); });
            for (let i=0;i<decos.length;i++) for (let j=i+1;j<decos.length;j++){ const a=decos[i].getBoundingClientRect(), b=decos[j].getBoundingClientRect();
              if (a.left<b.right-2&&b.left<a.right-2&&a.top<b.bottom-2&&b.top<a.bottom-2) out.push('header decorations overlap each other'); }
            const nl=document.querySelector('.nameline'); if (nl && nl.getBoundingClientRect().bottom>hr.top+1) out.push('name line runs into the header');
            info.headerDecos=decos.length; }
          const rb=document.querySelector('.rows').getBoundingClientRect(), ft=document.querySelector('.ft').getBoundingClientRect(); if (rb.bottom>ft.top+1) out.push('rows run into the footer');
          const so=document.querySelector('.sec-one .sec-b'); if (so) { const q=so.getBoundingClientRect(); info.body=[Math.round(q.width), Math.round(q.height)]; }
          return {problems:out, info}; }""", MIN_ICON)
    finally:
        ctx.close()


def build(spec_path: Path, out: Path, dpi: int = 150) -> dict:
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    problems = validate(spec)
    if problems:
        raise SystemExit("PAGE SPEC REFUSED:\n  " + "\n  ".join(problems))
    out.mkdir(parents=True, exist_ok=True)
    res = {"problems": [], "info": {}, "files": {}}
    for key, stem in ((False, "page"), (True, "key")):
        h = out / f"{stem}.html"; h.write_text(render_page(spec, key), encoding="utf-8")
        rep = layout_report(h)
        res["problems"] += [f"{stem}: {m}" for m in rep["problems"]]; res["info"][stem] = rep["info"]
        pdf = html_to_pdf(h, out / f"{stem}.pdf")
        subprocess.run(["pdftoppm", "-r", str(dpi), "-png", "-singlefile", str(pdf), str(out / stem)], check=True)
        res["files"][stem] = str(out / f"{stem}.png")
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="render a multi-section worksheet page + answer key")
    ap.add_argument("spec"); ap.add_argument("--out", required=True); ap.add_argument("--dpi", type=int, default=150)
    a = ap.parse_args(argv)
    r = build(Path(a.spec), Path(a.out), a.dpi)
    print(json.dumps(r, indent=1))
    return 1 if r["problems"] else 0


# Dec 2026: the blocks for every other activity type (rhyme, mazes, word search, graphs ...) live in msblocks.py
from . import msblocks as _MSB   # noqa: E402
_MSB.register()
from . import mspuzzles as _MSP   # noqa: E402  (the single big-puzzle layout's blocks)
_MSP.register()


if __name__ == "__main__":
    raise SystemExit(main())



def header_problems(h: dict) -> list[str]:
    """Header decorations: known drawn glyphs, existing clipart, a known pattern, a light hex accent."""
    d = h.get("decor")
    if not d:
        return []
    from . import mstheme as TH
    bad = []
    for p in d.get("pics") or []:
        if p.startswith("svg:"):
            if p[4:] not in HEADER_GLYPHS: bad.append(f"header decoration: unknown drawn glyph '{p}'")
        elif not _has_pic(p):
            bad.append(f"header decoration: picture '{p}' not found")
        elif p in TH.MISLABELED and p not in TH.MISLABELED_OK:
            bad.append(f"header decoration: picture '{p}' shows a {TH.MISLABELED[p]}")
    side = h.get("side_icon")
    for p in d.get("pics") or []:
        if side and not p.startswith("svg:") and (same_picture(p, side) or TH.NAMES.get(p, p) == TH.NAMES.get(side, side)):
            bad.append(f"header decoration: '{p}' repeats the header's own picture '{side}'")
    if d.get("pattern") and d["pattern"] not in _PAT: bad.append(f"header decoration: unknown pattern '{d['pattern']}'")
    if d.get("accent") and not re.fullmatch(r"#[0-9a-fA-F]{6}", d["accent"]): bad.append("header decoration: accent is not a hex colour")
    if d.get("source") not in (None, "theme", "subject", "generic"): bad.append("header decoration: unknown source")
    return bad


def _accent(h: dict) -> str | None:
    return (h.get("decor") or {}).get("accent")


def frame_style(h: dict) -> str:
    a = _accent(h)
    return f' style="border-color:{a}"' if a else ""


def cloud_stroke(h: dict) -> str:
    return _accent(h) or INK


# ================================================================ header decorations (theme -> subject -> generic school set)
# Small pictures / drawn glyphs flanking the title cloud and in the free strip above the side picture, a light accent colour on
# the title cloud and page frame outlines, and an optional faint drawn pattern in the header band. Data: mstheme.HEADER_DECOR etc.
_GLYPH_STROKE = 'fill="none" stroke="#3a3a3a" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"'
HEADER_GLYPHS = {
    "numbers": ('<svg viewBox="0 0 40 40"><text x="20" y="19" font-family="Fredoka, sans-serif" font-weight="700" font-size="19" '
                'text-anchor="middle" fill="#3f8fd0">1</text><text x="9" y="37" font-family="Fredoka, sans-serif" font-weight="700" '
                'font-size="17" text-anchor="middle" fill="#e0673e">2</text><text x="31" y="37" font-family="Fredoka, sans-serif" '
                'font-weight="700" font-size="17" text-anchor="middle" fill="#4f9a5a">3</text></svg>'),
    "shape_triangle": ('<svg viewBox="0 0 40 40"><path d="M20 4L37 35H3Z" fill="#ffe08a" ' + _GLYPH_STROKE + '/>'
                       '<circle cx="9" cy="10" r="6" fill="#9fd0f5" ' + _GLYPH_STROKE + '/></svg>'),
    "magnifier": ('<svg viewBox="0 0 40 40"><circle cx="17" cy="17" r="11" fill="#e6f4fb" ' + _GLYPH_STROKE + '/>'
                  '<path d="M25 25L37 37" stroke="#8a5a2b" stroke-width="5" stroke-linecap="round"/></svg>'),
    "globe": ('<svg viewBox="0 0 40 40"><circle cx="20" cy="18" r="14" fill="#bfe0f5" ' + _GLYPH_STROKE + '/>'
              '<ellipse cx="20" cy="18" rx="6" ry="14" ' + _GLYPH_STROKE + '/><path d="M6 18H34M9 10H31M9 26H31" ' + _GLYPH_STROKE + '/>'
              '<path d="M20 32V37M12 38H28" stroke="#8a5a2b" stroke-width="3" stroke-linecap="round"/></svg>'),
    "crayon": ('<svg viewBox="0 0 40 40"><g transform="rotate(40 20 20)"><rect x="14" y="10" width="12" height="24" rx="2" fill="#f28b5c" stroke="#3a3a3a" stroke-width="2.4"/>'
               '<path d="M14 10L20 1L26 10Z" fill="#f7c9b0" stroke="#3a3a3a" stroke-width="2.4" stroke-linejoin="round"/>'
               '<rect x="14" y="18" width="12" height="5" fill="#fff" opacity=".7"/></g></svg>'),
    "puzzle": ('<svg viewBox="0 0 40 40"><path d="M5 5H16A4 4 0 1 1 24 5H35V16A4 4 0 1 0 35 24V35H24A4 4 0 1 1 16 35H5V24A4 4 0 1 0 5 16Z" '
               'fill="#c9b6f0" ' + _GLYPH_STROKE + '/></svg>'),
}
# faint patterns: (svg element, tile size, opacity). Very light so the page prints well and text stays readable.
_PAT = {
    "heart": ('<path d="M12 20C4 14 2 9 5 6c2-2 5-1 7 1 2-2 5-3 7-1 3 3 1 8-7 14Z"/>', 44, .20),
    "star": ('<path d="M12 2l3 7 7 .6-5.3 4.7 1.6 7L12 17.5 5.7 21.3l1.6-7L2 9.6 9 9Z"/>', 46, .18),
    "leaf": ('<path d="M4 20C4 9 12 3 21 3c0 10-6 17-17 17Z"/><path d="M4 20L15 9" fill="none" stroke-width="1.2"/>', 46, .18),
    "snowflake": ('<path d="M12 1V23M2.5 6.5L21.5 17.5M2.5 17.5L21.5 6.5" fill="none" stroke-width="1.6"/><path d="M9 4l3-3 3 3M9 20l3 3 3-3" fill="none" stroke-width="1.4"/>', 46, .22),
    "hundred": ('<text x="4" y="19" font-family="Fredoka, sans-serif" font-weight="700" font-size="17">100</text>', 56, .16),
    "grid": ('<path d="M0 .5H40M.5 0V40" fill="none" stroke-width="1"/>', 30, .22),
    "letters": ('<text x="3" y="16" font-family="Fredoka, sans-serif" font-weight="700" font-size="15">A</text><text x="24" y="34" font-family="Fredoka, sans-serif" font-weight="700" font-size="15">b</text>', 48, .16),
    "dots": ('<circle cx="6" cy="6" r="2.2"/><circle cx="22" cy="22" r="2.2"/>', 32, .22),
    "puzzle": ('<path d="M4 4H12A3 3 0 1 1 18 4H26V12A3 3 0 1 0 26 18V26H18A3 3 0 1 1 12 26H4V18A3 3 0 1 0 4 12Z" fill="none" stroke-width="1.4"/>', 48, .20),
    # February themes (2026-12-10)
    "book": ('<path d="M2 6C7 3 11 4 13 7C15 4 19 3 24 6V20C19 17 15 18 13 21C11 18 7 17 2 20Z" fill="none" stroke-width="1.4"/><path d="M13 7V21" fill="none" stroke-width="1.2"/>', 50, .18),
    "sun": ('<circle cx="12" cy="12" r="5"/><path d="M12 1V4M12 20V23M1 12H4M20 12H23M4 4L6 6M18 18L20 20M20 4L18 6M6 18L4 20" fill="none" stroke-width="1.6"/>', 50, .18),
    "lantern": ('<path d="M12 1V4M7 5H17M8 5C3 8 3 17 8 20H16C21 17 21 8 16 5M12 20V23M9 23H15" fill="none" stroke-width="1.5"/><path d="M12 5V20" fill="none" stroke-width="1"/>', 52, .18),
}


def _has_pic(name: str) -> bool:
    return any((d / f"{name}.png").is_file() for d in CLIP_DIRS)


_HASH: dict[str, str | None] = {}


def pic_hash(name: str) -> str | None:
    """md5 of the picture's file (first clipart dir that has it): two names with one drawing ("book"/"books") share it."""
    if name not in _HASH:
        import hashlib
        f = next((d / f"{name}.png" for d in CLIP_DIRS if (d / f"{name}.png").is_file()), None)
        _HASH[name] = hashlib.md5(f.read_bytes()).hexdigest() if f else None
    return _HASH[name]


def same_picture(a: str, b: str) -> bool:
    if a == b: return True
    ha, hb = pic_hash(a), pic_hash(b)
    return bool(ha) and ha == hb


def twin_pictures(names) -> list[tuple[str, str]]:
    """Pairs of DIFFERENT names on one page whose files are byte-identical."""
    seen: dict[str, str] = {}; out = []
    for n in dict.fromkeys(names):
        h = pic_hash(n)
        if not h: continue
        if h in seen and seen[h] != n: out.append((seen[h], n))
        else: seen.setdefault(h, n)
    return out


def _decor_item(name: str, size: float) -> str:
    if name.startswith("svg:"):
        return f'<span class="hd-g" style="width:{size}px;height:{size}px">{HEADER_GLYPHS[name[4:]]}</span>'
    return img(name, box=size)


def _pattern_svg(kind: str, color: str, w: int, h: int) -> str:
    body, tile, op = _PAT[kind]
    return (f'<svg class="hd-pat" width="{w}" height="{h}" aria-hidden="true"><defs><pattern id="hp-{kind}" width="{tile}" height="{tile}" '
            f'patternUnits="userSpaceOnUse" patternTransform="rotate(-12)"><g fill="{color}" stroke="{color}" opacity="{op}">{body}</g></pattern></defs>'
            f'<rect width="{w}" height="{h}" fill="url(#hp-{kind})"/></svg>')


def header_decor_html(h: dict, CW: int, owl_w: float, cx: float, cw: float) -> str:
    """The decorations of one header: pattern behind everything, pictures/glyphs in the two gaps beside the title cloud and in the
    strip above the side picture. Nothing is drawn when the header has no "decor" (the old neutral look)."""
    d = h.get("decor")
    if not d:
        return ""
    out = ""
    accent = d.get("accent") or INK
    if d.get("pattern") in _PAT:
        out += _pattern_svg(d["pattern"], accent, CW, 146)
    pics = [p for p in d.get("pics") or [] if p.startswith("svg:") and p[4:] in HEADER_GLYPHS or not p.startswith("svg:") and _has_pic(p)]
    if not pics:
        return out
    # the free spots: the gap between the title cloud and the right speech bubble and the strip above the side
    # picture on the right. Two decorations; the generic school set adds a third under the right speech bubble.
    slots = [(499, 33, 40, -8), (664, 4, 46, 10)]
    if len(pics) >= 3:
        slots.append((586, 96, 26, 10))
    for i, (x, y, size, rot) in enumerate(slots):
        p = pics[i % len(pics)]
        out += (f'<div class="hd-deco" data-deco="{esc(p)}" style="left:{x:.0f}px;top:{y}px;width:{size}px;height:{size}px;'
                f'transform:rotate({rot}deg)">{_decor_item(p, size)}</div>')
    return out
