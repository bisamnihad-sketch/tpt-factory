"""Packet layout + answer keys (port of the studio's thanksgiving-prek/build.py).

Input: a content JSON (see shared/templates/content.example.json). Output: packet.html,
meta.json and <slug>-packet.pdf, US Letter, black & white, Andika.

Page order: 1 cover | 2 What's Included | 3 Thank You & Terms | activities | Answer Keys
divider | one key page per activity. Every key page is the SAME activity function rendered
with key=True plus a red answer overlay and an ANSWER KEY tag, so a key can never drift from
its page and there are no summary answer lists. Coloring keys are flat-filled in color.

Usage:  tools/ow packet build/<slug>/content.json --out build/<slug>
"""
from __future__ import annotations
import argparse, json, random, sys
from collections import deque
from pathlib import Path
from .common import STUDIO, ANSWER, PAGE_W as W, PAGE_H as H, esc, data_uri, font_css, html_to_pdf
from . import lineart

F = "font-family='Andika'"
def T(x, y, s, size=22, anchor="middle", bold=False, fill="#000", extra=""):
    return f"<text x='{x}' y='{y}' {F} font-size='{size}' text-anchor='{anchor}' fill='{fill}' {'font-weight=\"bold\"' if bold else ''} {extra}>{esc(s)}</text>"
def TR(x, y, s, size, anchor="middle", col="#666"):          # dashed trace-able text
    return f"<text x='{x}' y='{y}' {F} font-size='{size}' text-anchor='{anchor}' fill='none' stroke='{col}' stroke-width='2.2' stroke-dasharray='6 4'>{esc(s)}</text>"
def ln(x, y, w, sw=2): return f"<line x1='{x}' y1='{y}' x2='{x+w}' y2='{y}' stroke='#000' stroke-width='{sw}'/>"
def box(x, y, w, h, r=14, sw=2.5, dash=False, fill="none"):
    return f"<rect x='{x}' y='{y}' width='{w}' height='{h}' rx='{r}' fill='{fill}' stroke='#000' stroke-width='{sw}' {'stroke-dasharray=\"9 6\"' if dash else ''}/>"
def dot(x, y, r=8): return f"<circle cx='{x}' cy='{y}' r='{r}' fill='#000'/>"
def A(x, y, t, size=60, anchor="middle"): return f"<text x='{x}' y='{y}' font-family='Caveat' font-weight='bold' font-size='{size}' fill='{ANSWER}' text-anchor='{anchor}'>{esc(t)}</text>"
def AT(x, y, t, size): return f"<text x='{x}' y='{y}' {F} font-size='{size}' text-anchor='middle' fill='{ANSWER}'>{esc(t)}</text>"
def AO(cx, cy, rx, ry=None): return f"<ellipse cx='{cx}' cy='{cy}' rx='{rx}' ry='{ry or rx}' fill='none' stroke='{ANSWER}' stroke-width='5'/>"
def AW(x1, y1, x2, y2, h=44):
    """Word-search answer: a translucent loop around the word, letters stay readable (never strike-lines)."""
    import math
    L = math.hypot(x2 - x1, y2 - y1); ang = math.degrees(math.atan2(y2 - y1, x2 - x1)); cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    return (f"<rect x='{-L/2 - h/2:.1f}' y='{-h/2:.1f}' width='{L + h:.1f}' height='{h:.1f}' rx='{h/2:.1f}' transform='translate({cx:.1f},{cy:.1f}) rotate({ang:.1f})' "
            f"fill='{ANSWER}' fill-opacity='0.16' stroke='{ANSWER}' stroke-width='4'/>")
def AL(x1, y1, x2, y2, sw=5): return f"<line x1='{x1}' y1='{y1}' x2='{x2}' y2='{y2}' stroke='{ANSWER}' stroke-width='{sw}' stroke-linecap='round'/>"
KEYTAG = ("<rect x='333' y='14' width='150' height='28' rx='14' fill='#000'/><text x='408' y='34' font-family='Andika' "
          "font-weight='bold' font-size='16' fill='#fff' text-anchor='middle' letter-spacing='1.5'>ANSWER KEY</text>")

class Art:
    """Finds cleaned line art (PNG with transparent outside) by name in the art folder."""
    def __init__(self, folder: Path): self.dir = Path(folder); self._cache = {}
    def path(self, name: str) -> Path:
        p = self.dir / (name if name.endswith(".png") else name + ".png")
        if not p.is_file(): raise FileNotFoundError(f"art '{name}' not found in {self.dir} (generate it with oakwonder.art)")
        return p
    def size(self, name):
        from PIL import Image
        if name not in self._cache: self._cache[name] = Image.open(self.path(name)).size
        return self._cache[name]
    def img(self, x, y, w, h, name, path: Path | None = None):
        p = path or self.path(name); from PIL import Image
        iw, ih = Image.open(p).size; s = min(w / iw, h / ih); dw, dh = iw * s, ih * s
        return f"<image x='{x+(w-dw)/2:.1f}' y='{y+(h-dh)/2:.1f}' width='{dw:.1f}' height='{dh:.1f}' href='{data_uri(p)}'/>"

def footer(n): return T(408, 1022, f"© {STUDIO}", 15) + T(756, 1022, str(n), 15, "end")
def hdr(title, instr):
    return (T(60, 62, "Name:", 20, "start") + ln(124, 64, 376, 1.5) + T(520, 62, "Date:", 20, "start") + ln(574, 64, 182, 1.5)
            + T(408, 116, title, 38, bold=True) + T(408, 156, instr, 24, bold=True))
def svg(inner, n): return f"<svg xmlns='http://www.w3.org/2000/svg' width='{W}' height='{H}' viewBox='0 0 {W} {H}'>{inner}{footer(n)}</svg>"

MIN_PIC = 44          # smallest picture allowed on a counting page (px of 816); smaller fails the build
def fit_grid(n, w, h, gap=8, cap=120):
    """Biggest square size for n pictures in a w x h area -> (size, cols, rows)."""
    best = (0, 1, n)
    for cols in range(1, n + 1):
        rows = -(-n // cols); s = min((w - (cols - 1) * gap) / cols, (h - (rows - 1) * gap) / rows, cap)
        if s > best[0]: best = (s, cols, rows)
    if best[0] < MIN_PIC: raise SystemExit(f"{n} pictures do not fit at the minimum size {MIN_PIC}px - use fewer pictures")
    return best
def pic_grid(art, x, y, w, h, n, name, gap=8, cap=120):
    s, cols, rows = fit_grid(n, w, h, gap, cap); out = ""
    gw, gh = cols * s + (cols - 1) * gap, rows * s + (rows - 1) * gap; ox, oy = x + (w - gw) / 2, y + (h - gh) / 2
    for j in range(n):
        r, c = divmod(j, cols); rn = n - r * cols if r == rows - 1 else cols            # centre a short last row
        lx = ox + (gw - (rn * s + (rn - 1) * gap)) / 2 if r == rows - 1 else ox
        out += art.img(lx + c * (s + gap), oy + r * (s + gap), s, s, name)
    return out

# ---------------------------------------------------------------- activity types
# Each returns fn(key: bool) -> (base_svg, answer_overlay_svg). Content area: y 182..990.
def act_trace_numbers(art, p):
    nums = p.get("numbers", list(range(1, 11)))
    def fn(k):
        b = o = ""
        for i, v in enumerate(nums[:10]):
            x = 60 + (i % 2) * 360; y = 182 + (i // 2) * 160
            b += box(x, y, 336, 148); top = min(v, 5); bot = max(0, v - top)
            for j in range(top): b += dot(x + 30 + j * 28, y + (52 if bot else 74), 10)
            for j in range(min(bot, 5)): b += dot(x + 30 + j * 28, y + 96, 10)
            b += TR(x + 250, y + 118, str(v), 112); o += AT(x + 250, y + 118, str(v), 112)
        return b, o
    return fn

def act_count_and_circle(art, p):
    items = p["items"][:4]                   # [{art, count, choices:[a,b,c]}]
    def fn(k):
        b = o = ""
        for i, it in enumerate(items):
            y = 182 + i * 200; b += box(60, y, 696, 186); n = it["count"]
            b += pic_grid(art, 76, y + 10, 440, 166, n, it["art"], gap=8, cap=130)
            for c_i, c in enumerate(it["choices"]):
                cx = 560 + c_i * 64; b += T(cx, y + 112, str(c), 44, bold=True)
                if c == n: o += AO(cx, y + 96, 30)
        return b, o
    return fn

def act_count_and_write(art, p):
    items = p["items"][:6]                   # [{art, count}]
    def fn(k):
        b = o = ""
        for i, it in enumerate(items):
            x = 60 + (i % 2) * 360; y = 182 + (i // 2) * 268; n = it["count"]
            b += box(x, y, 336, 252)
            b += pic_grid(art, x + 12, y + 10, 312, 144, n, it["art"], gap=6, cap=110)
            b += box(x + 118, y + 160, 100, 80, 10, 3); o += A(x + 168, y + 228, str(n), 74)
        return b, o
    return fn

def act_match_same(art, p):
    L = p["art"][:4]; R = p.get("order") or [2, 3, 0, 1][:len(L)]
    def fn(k):
        b = o = ""
        for i, a in enumerate(L):
            y = 182 + i * 200; b += box(90, y, 200, 186) + art.img(105, y + 8, 170, 170, a) + dot(316, y + 93)
        for i, j in enumerate(R):
            y = 182 + i * 200; b += dot(500, y + 93) + box(526, y, 200, 186) + art.img(541, y + 8, 170, 170, L[j])
        for i in range(len(L)): o += AL(316, 275 + i * 200, 500, 275 + R.index(i) * 200)
        return b, o
    return fn

def maze_grid(MR, MC, seed):
    """Perfect maze (one path between any two cells), closed outer wall except entrance (0,0 N)
    and exit (MR-1,MC-1 S). Returns (walls, solution). Raises if any rule is broken."""
    rng = random.Random(seed)
    vis = {(0, 0)}; walls = {(r, c, d) for r in range(MR) for c in range(MC) for d in "NESW"}
    opp = {"N": "S", "S": "N", "E": "W", "W": "E"}; dv = {"N": (-1, 0), "S": (1, 0), "E": (0, 1), "W": (0, -1)}; st = [(0, 0)]
    while st:
        r, c = st[-1]; nb = [(d, r + dv[d][0], c + dv[d][1]) for d in "NESW" if 0 <= r + dv[d][0] < MR and 0 <= c + dv[d][1] < MC and (r + dv[d][0], c + dv[d][1]) not in vis]
        if not nb: st.pop(); continue
        d, nr, nc = rng.choice(nb); walls.discard((r, c, d)); walls.discard((nr, nc, opp[d])); vis.add((nr, nc)); st.append((nr, nc))
    walls.discard((0, 0, "N")); walls.discard((MR - 1, MC - 1, "S"))
    prev = {(0, 0): None}; q = deque([(0, 0)])
    while q:
        r, c = q.popleft()
        for d in "NESW":
            nr, nc = r + dv[d][0], c + dv[d][1]
            if (r, c, d) not in walls and 0 <= nr < MR and 0 <= nc < MC and (nr, nc) not in prev: prev[(nr, nc)] = (r, c); q.append((nr, nc))
    # rules: every cell reachable (perfect = spanning tree), outer edge closed, solvable
    if len(prev) != MR * MC: raise SystemExit("maze: not every cell is reachable")
    inner_open = sum(1 for r in range(MR) for c in range(MC) for d in "ES" if (r, c, d) not in walls and (d == "E" and c < MC - 1 or d == "S" and r < MR - 1))
    if inner_open != MR * MC - 1: raise SystemExit(f"maze: {inner_open} openings, a perfect maze needs {MR * MC - 1}")
    gaps = [(r, c, d) for r in range(MR) for c in range(MC) for d in "NESW"
            if (r, c, d) not in walls and ((d == "N" and r == 0) or (d == "S" and r == MR - 1) or (d == "W" and c == 0) or (d == "E" and c == MC - 1))]
    if sorted(gaps) != sorted([(0, 0, "N"), (MR - 1, MC - 1, "S")]): raise SystemExit(f"maze: outer wall open at {gaps}")
    if (MR - 1, MC - 1) not in prev: raise SystemExit("maze: no path from start to finish")
    sol = [(MR - 1, MC - 1)]
    while prev[sol[-1]]: sol.append(prev[sol[-1]])
    return walls, sol[::-1]

def act_maze(art, p):
    MR, MC = p.get("rows", 6), p.get("cols", 6); CS = min(110, 640 // MC, 520 // MR); MX = (W - MC * CS) // 2; MY = 318
    seed = p.get("seed", 5); walls, sol = maze_grid(MR, MC, seed)
    for k in range(1, 60):                                   # the path must wind through at least a third of the maze
        if len(sol) >= max(MR + MC - 1, MR * MC // 3): break
        walls, sol = maze_grid(MR, MC, seed + k)
    def fn(k):
        b = art.img(MX - 6, 186, 124, 124, p["start_art"]) + T(MX + 186, 262, "Start", 32, bold=True)
        b += art.img(MX + (MC - 1) * CS - 6, MY + MR * CS + 10, 110, 110, p["end_art"]) + T(MX + (MC - 1) * CS - 80, MY + MR * CS + 80, "Finish", 32, bold=True)
        seg = set()
        for r, c, d in walls:
            x, y = MX + c * CS, MY + r * CS
            seg.add({"N": (x, y, x + CS, y), "S": (x, y + CS, x + CS, y + CS), "W": (x, y, x, y + CS), "E": (x + CS, y, x + CS, y + CS)}[d])
        for x1, y1, x2, y2 in sorted(seg): b += f"<line x1='{x1}' y1='{y1}' x2='{x2}' y2='{y2}' stroke='#000' stroke-width='7' stroke-linecap='round'/>"
        pts = [(MX + CS / 2, MY - 30)] + [(MX + c * CS + CS / 2, MY + r * CS + CS / 2) for r, c in sol] + [(MX + (MC - 1) * CS + CS / 2, MY + MR * CS + 14)]
        o = "<polyline points='" + " ".join(f"{a},{c}" for a, c in pts) + f"' fill='none' stroke='{ANSWER}' stroke-width='9' stroke-linecap='round' stroke-linejoin='round'/>"
        return b, o
    return fn

def act_color_by_code(art, p, workdir: Path):
    """params: art, code {"1": ["red", "#E03A2F"], ...}, regions [[x_frac, y_frac, "1"], ...]
    Student page: art with code numbers on each region + legend. Key: the same art colored in."""
    name = p["art"]; code = p["code"]; regs = p["regions"]
    colored = lineart.color_in(art.path(name), workdir / f"_colored_{name}.png", [(x, y, code[c][1]) for x, y, c in regs])
    from PIL import Image
    iw, ih = Image.open(art.path(name)).size; bw, bh = 640, 640; s = min(bw / iw, bh / ih); dw, dh = iw * s, ih * s
    ox, oy = 88 + (bw - dw) / 2, 300 + (bh - dh) / 2
    def fn(k):
        b = ""
        for i, (num, (word, hx)) in enumerate(sorted(code.items())):
            x = 90 + (i % 4) * 160; y = 190 + (i // 4) * 50
            b += f"<circle cx='{x}' cy='{y+12}' r='18' fill='{hx if k else 'white'}' stroke='#000' stroke-width='2.5'/>" + T(x, y + 20, num, 22, bold=True) + T(x + 28, y + 22, f"= {word}", 22, "start")
        b += art.img(88, 300, bw, bh, name, colored if k else None)
        for x, y, c in regs: b += T(ox + x * dw, oy + y * dh + 9, c, 26, bold=True, fill="#000" if not k else "#000")
        return b, ""
    return fn

def act_sequence_123(art, p):
    rows = p["rows"][:3]                     # [[[art, n], [art, n], [art, n]], ...]
    def fn(k):
        b = o = ""
        for i, row in enumerate(rows):
            y = 182 + i * 268; b += box(60, y, 696, 252)
            for j, (a, n) in enumerate(row):
                x = 90 + j * 222; b += box(x, y + 14, 190, 156, 12, 2) + art.img(x + 25, y + 17, 140, 150, a) + box(x + 60, y + 178, 70, 64, 10, 3)
                o += A(x + 95, y + 234, str(n), 74)
        return b, o
    return fn

def act_trace_words(art, p):
    words = p["words"][:6]                   # [{word, art?}]
    def fn(k):
        b = o = ""
        for i, w in enumerate(words):
            y = 182 + i * 134; b += box(60, y, 696, 122)
            if w.get("art"): b += art.img(72, y + 8, 106, 106, w["art"])
            b += ln(200, y + 96, 530, 1.5) + TR(465, y + 90, w["word"], 72); o += AT(465, y + 90, w["word"], 72)
        return b, o
    return fn

def act_custom_svg(art, p):
    """For anything else: Hermes writes base_svg + answer_svg (content area 60..756 x 182..990)."""
    return lambda k: (p["base_svg"], p["answer_svg"])

TYPES = {"trace_numbers": act_trace_numbers, "count_and_circle": act_count_and_circle, "count_and_write": act_count_and_write,
         "match_same": act_match_same, "maze": act_maze, "color_by_code": act_color_by_code, "sequence_123": act_sequence_123,
         "trace_words": act_trace_words, "custom_svg": act_custom_svg}

# ---------------------------------------------------------------- build
def build(content_path: Path, out: Path, cover_png: Path | None = None, gate: bool = True, order: str | None = None) -> dict:
    """Lays out every page, renders a DRAFT, runs the page check (oakwonder.pagecheck) and only
    then writes <slug>-packet.pdf. gate=False is for the offline self-test only."""
    C = json.loads(Path(content_path).read_text(encoding="utf-8")); out.mkdir(parents=True, exist_ok=True)
    art = Art(Path(content_path).parent / C.get("art_dir", "art/clean"))
    acts = C["activities"]; want = int(C.get("activity_pages", 20))
    if len(acts) != want: raise SystemExit(f"content has {len(acts)} activities but activity_pages={want}. Fix the content first.")
    pages, TOC, ACTS = ["", "", ""], [], []
    for a in acts:
        maker = TYPES[a["type"]]
        fn = maker(art, a.get("params", {}), out) if a["type"] == "color_by_code" else maker(art, a.get("params", {}))
        n = len(pages) + 1; b, _ = fn(False)
        pages.append(svg(hdr(a["title"], a["instr"]) + b, n)); TOC.append((n, a["title"], a["skill"], a.get("kind", ""))); ACTS.append((a, fn))
    LAST = len(pages); DIV = LAST + 1; NPG = DIV + len(acts); KEYMAP = {p: DIV + i + 1 for i, (p, *_) in enumerate(TOC)}
    d = ("<rect x='98' y='330' width='620' height='270' rx='28' fill='none' stroke='#000' stroke-width='4'/>" + T(408, 435, "Answer Keys", 64, bold=True)
         + T(408, 495, f"Page-by-page keys for pages 4–{LAST}", 24) + T(408, 535, "Each key is a copy of the activity page", 20) + T(408, 563, "with the answers filled in.", 20))
    for nm, (x, y, s) in zip(C.get("decor_art", [])[:3], [(150, 690, 150), (333, 690, 150), (516, 690, 150)]): d += art.img(x, y, s, s, nm)
    pages.append(svg(d, DIV))
    for a, fn in ACTS:
        b, ov = fn(True); pages.append(svg(hdr(a["title"], a["instr"]) + b + KEYTAG + ov, len(pages) + 1))
    assert len(pages) == NPG
    # What's Included
    b = T(408, 92, "What's Included", 36, bold=True) + T(408, 126, f"{C['title']} • {NPG} pages", 19)
    b += T(70, 166, "Page", 17, "start", True) + T(124, 166, "Activity", 17, "start", True) + T(430, 166, "Skill", 17, "start", True) + T(746, 166, "Key", 17, "end", True)
    y = 170; rh = 27 if len(TOC) <= 20 else 22
    for (p_, a_, s_, _) in TOC:
        y += rh; b += T(70, y, str(p_), 17, "start") + T(124, y, a_, 17, "start") + T(430, y, s_, 15, "start") + T(746, y, str(KEYMAP[p_]), 17, "end") + f"<line x1='70' y1='{y+9}' x2='746' y2='{y+9}' stroke='#bbb' stroke-width='1'/>"
    y += 30
    for a_, b_ in [("1", "Cover"), ("2", "What's Included (this page)"), ("3", "Thank You & Terms of Use"), (f"4–{LAST}", "Activity pages"),
                   (str(DIV), "Answer Keys divider"), (f"{DIV+1}–{NPG}", "Page-by-page answer keys (coloring keys shown in color)")]:
        b += T(70, y, a_, 17, "start") + T(150, y, b_, 17, "start"); y += 24
    b += box(70, y + 6, 676, 70, 14, sw=2) + T(408, y + 34, "Print and go! Pencil and crayons are all you need.", 17) + T(408, y + 60, "No cutting, no gluing. Great for centers, morning work and home practice.", 16)
    pages[1] = svg(b, 2)
    L = [("Thank you for your purchase!", 1), (C.get("thanks_line", "I hope your learners enjoy these pages."), 0), ("", 0), ("TERMS OF USE", 1),
         ("• This resource is for ONE teacher in ONE classroom,", 0), ("   or for one family at home.", 0), ("• You may print and copy pages for your own students.", 0),
         ("• You may NOT share, sell, or post this file online", 0), ("   (including shared drives and school websites).", 0),
         ("• Additional teachers need their own licenses.", 0), (f"• All content is copyright {STUDIO}. All rights reserved.", 0), ("", 0),
         ("CREDITS", 1), ("• Fonts: Andika by SIL International and Caveat by Impallari Type,", 0), ("   both under the SIL Open Font License 1.1.", 0), ("", 0),
         ("Questions? Please reach out through the Q&A tab in my TpT store.", 0)]
    b = T(408, 110, "Thank You & Terms of Use", 36, bold=True)
    for i, (l, bd) in enumerate(L): b += T(110 if l.startswith("   ") else 90, 180 + i * 36, l.strip(), 20, "start", bd)
    pages[2] = svg(b, 3)
    if cover_png and Path(cover_png).is_file():
        # the copyright and folio stay in the PDF text layer (the checks need them) but are painted
        # BEFORE the cover, so the artwork covers them: drawn on top they showed as white text on the
        # cover's dark footer bar
        pages[0] = (f"<svg xmlns='http://www.w3.org/2000/svg' width='{W}' height='{H}' viewBox='0 0 {W} {H}'>"
                    f"<text x='60' y='1046' font-family='Andika' font-size='13' fill='#fff'>© {STUDIO}</text>"
                    f"<text x='800' y='1046' font-family='Andika' font-size='13' fill='#fff' text-anchor='end'>1</text>"
                    f"<image width='{W}' height='{H}' href='{data_uri(Path(cover_png))}'/></svg>")
    else:
        pages[0] = svg(T(408, 420, C["title"].upper(), 48, bold=True) + T(408, 480, C.get("grade", ""), 30) + T(408, 540, "(cover is added after marketing)", 18, fill="#888"), 1)
    html = ("<html><head><meta charset='utf-8'><style>" + font_css() + "@page{size:8.5in 11in;margin:0}body{margin:0}"
            "svg{display:block;page-break-after:always;width:8.5in;height:11in}</style></head><body>" + "".join(pages) + "</body></html>")
    (out / "packet.html").write_text(html, encoding="utf-8")
    # colored marketing samples: coloring activities rendered colored, WITHOUT the key tag/marks
    samples = [svg(hdr(a["title"], a["instr"]) + fn(True)[0], TOC[i][0]) for i, (a, fn) in enumerate(ACTS) if a["type"] == "color_by_code"]
    if samples:
        (out / "samples.html").write_text(html.split("<body>")[0] + "<body>" + "".join(samples) + "</body></html>", encoding="utf-8")
        html_to_pdf(out / "samples.html", out / "samples.pdf")
    meta = {"slug": C["slug"], "NP": NPG, "activities": len(acts), "TOC": TOC, "KEYMAP": KEYMAP, "DIV": DIV}
    oid = order or C.get("order_id") or (json.loads((out / "meta.json").read_text()).get("order_id") if (out / "meta.json").exists() else None)
    if oid: meta["order_id"] = oid
    (out / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
    final = out / f"{C['slug']}-packet.pdf"
    if not gate:
        pdf = html_to_pdf(out / "packet.html", final); meta["pdf"] = str(pdf); meta["page_check"] = "skipped (self-test)"; return meta
    from . import pagecheck
    draft = html_to_pdf(out / "packet.html", out / "qa" / "draft.pdf")
    rep = pagecheck.run(out, draft, pages, meta, C); meta["page_check"] = rep["status"]
    if rep["status"] == "pass":
        import shutil; shutil.copyfile(draft, final); meta["pdf"] = str(final)
        rep["final_pdf"] = final.name; rep["final_sha"] = pagecheck.sha(final); pagecheck._write(out, rep)
    else:
        final.unlink(missing_ok=True); meta["pdf"] = None        # never leave an unchecked PDF behind
    meta["page_report"] = pagecheck.summary(rep); return meta

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("content"); ap.add_argument("--out", required=True); ap.add_argument("--cover"); ap.add_argument("--order")
    a = ap.parse_args(); m = build(Path(a.content), Path(a.out), Path(a.cover) if a.cover else None, order=a.order)
    print(m["page_report"]); print(json.dumps({k: m.get(k) for k in ("NP", "activities", "pdf", "page_check")}))
    if m["page_check"] != "pass":
        print("\nThe PDF was NOT assembled. Fix the failing pages, or look at every page in build/<slug>/qa/pages/ and record a verdict:\n"
              "  tools/ow pagecheck verdict build/<slug> <page> pass|fail \"what you saw\"   (or --file verdicts.json)\nthen run this command again.")
        sys.exit(3)
