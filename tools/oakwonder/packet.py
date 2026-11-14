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
import argparse, json, random, re, sys
from collections import deque
from pathlib import Path
from .common import STUDIO, ANSWER, PAGE_W as W, PAGE_H as H, esc, data_uri, font_css, html_to_pdf
from . import lineart

F = "font-family='Andika'"
def T(x, y, s, size=22, anchor="middle", bold=False, fill="#000", extra=""):
    return f"<text x='{x}' y='{y}' {F} font-size='{size}' text-anchor='{anchor}' fill='{fill}' {'font-weight=\"bold\"' if bold else ''} {extra}>{esc(s)}</text>"
def _wrap_title(title: str, max_w: int = 690, start_size: int = 44, min_size: int = 26):
    """Wrap a cover title into lines that fit `max_w` px, shrinking the font if needed.

    Andika bold averages ~0.58 em per character, which is close enough to choose line
    breaks. Counting *words* instead (the obvious approach) still overflows: a 42-char
    term balances into a 28-char line, and at 44px that is ~715px of glyphs against a
    690px budget. Measure, then shrink, then wrap.
    """
    text = " ".join((title or "").upper().split())
    if not text:
        return [""], start_size
    for size in range(start_size, min_size - 1, -2):
        per_char = size * 0.58
        budget = max(1, int(max_w / per_char))
        if len(text) <= budget:
            return [text], size
        lines, cur = [], ""
        for word in text.split():
            trial = word if not cur else cur + " " + word
            if len(trial) <= budget or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = word
        if cur:
            lines.append(cur)
        if max(len(l) for l in lines) <= budget:
            return lines, size
    return [text], min_size


def _placeholder_cover(C: dict) -> str:
    """Page 1 before marketing exists: a readable, self-contained draft cover.

    It is judged by vision in step 5b and then replaced by the step 7.6 swap_page1 splice,
    so it must look like a clean cover rather than carry long banner text that runs off
    the page - that used to fail the whole build on a page that never ships.
    """
    lines, size = _wrap_title(C["title"])
    block_h = len(lines) * int(size * 1.25)
    y = 430 - block_h // 2
    out = "".join(T(408, y + i * int(size * 1.25) + size, line, size, bold=True)
                  for i, line in enumerate(lines))
    y_grade = y + block_h + 34
    out += T(408, y_grade, C.get("grade", ""), 28)
    out += T(408, y_grade + 38, "draft cover - replaced by marketing artwork", 14, fill="#777")
    return out


def TR(x, y, s, size, anchor="middle", col="#222"):
    # Teaching Print Dotted: the dots are the letter, one row per stroke. Do not stroke it.
    return (f"<text x='{x}' y='{y}' font-family='TeachingPrintDotted' font-size='{size}' "
            f"text-anchor='{anchor}' fill='{col}'>{esc(s)}</text>")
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

_MID = lambda x1, y, x2: f"<line x1='{x1}' y1='{y}' x2='{x2}' y2='{y}' stroke='#999' stroke-width='1.2' stroke-dasharray='6 4'/>"   # dashed midline of a primary writing line

def act_trace_and_copy_words(art, p):
    words = p["words"][:4]                   # [{word, art?}] - trace the word, then copy it on your own
    def fn(k):
        b = o = ""
        for i, w in enumerate(words):
            y = 182 + i * 200; b += box(60, y, 696, 184)
            if w.get("art"): b += art.img(76, y + 20, 140, 140, w["art"])
            b += ln(236, y + 82, 490, 1.5) + TR(350, y + 76, w["word"], 56) + _MID(236, y + 50, 726)   # trace line
            b += ln(236, y + 154, 490, 1.5) + _MID(236, y + 122, 726)                                  # copy line
            o += AT(350, y + 76, w["word"], 56) + A(350, y + 148, w["word"], 54)
        return b, o
    return fn

def act_trace_sentences(art, p):
    items = (p.get("sentences") or p.get("items") or [])[:4]   # [{sentence, art?}]
    copy = bool(p.get("copy", False))            # True: trace AND copy on two lines (1st grade); False: one big trace row (K)
    def fn(k):
        b = o = ""
        for i, it in enumerate(items):
            y = 182 + i * 200; b += box(60, y, 696, 184)
            if it.get("art"): b += art.img(76, y + (40 if copy else 30), 120 if copy else 130, 120 if copy else 130, it["art"])
            if copy:
                b += TR(430, y + 76, it["sentence"], 36) + ln(230, y + 82, 500, 1.5) + _MID(230, y + 50, 730)
                b += ln(230, y + 154, 500, 1.5) + _MID(230, y + 122, 730)
                o += AT(430, y + 76, it["sentence"], 36)
            else:
                b += TR(460, y + 118, it["sentence"], 36) + ln(230, y + 124, 500, 1.5) + _MID(230, y + 92, 730)
                o += AT(460, y + 118, it["sentence"], 36)
        return b, o
    return fn

def act_label_picture(art, p):
    items = p["items"][:6]                   # [{art, word}] - label each picture with a bank word
    def fn(k):
        b = box(60, 182, 696, 68) + T(74, 222, "Word Bank", 22, "start", True)
        b += T(448, 222, "   \u2022   ".join(it["word"] for it in items), 24)   # words in the given order
        o = ""
        for i, it in enumerate(items):
            x = 60 + (i % 2) * 360; y = 266 + (i // 2) * 236
            b += box(x, y, 336, 220) + art.img(x + 98, y + 10, 136, 126, it["art"])
            b += ln(x + 36, y + 194, 264, 2) + _MID(x + 36, y + 164, x + 300)
            o += A(x + 168, y + 188, it["word"], 48)
        return b, o
    return fn

def act_sentence_starter(art, p):
    starter = p.get("starter") or p.get("prompt") or ""      # e.g. "In November, I see a "
    raw = p.get("words") or []                                # word bank: strings or [{word, art?}]
    words = [(w.get("word") if isinstance(w, dict) else str(w)) for w in raw][:6]
    icons = {w.get("word"): w.get("art") for w in raw if isinstance(w, dict) and w.get("art")}
    samples = list(p.get("sample_sentences") or ([p["sample_answer"]] if p.get("sample_answer") else []))[:3]
    if not samples and starter and words: samples = [starter + words[0]]   # key still shows a completed sentence
    def fn(k):
        b = box(60, 182, 696, 110) + T(84, 246, "Word Bank", 20, "start", True)
        step = 560 / max(1, len(words))
        for i, w in enumerate(words):
            cx = 242 + i * step
            if icons.get(w): b += art.img(cx - 28, 198, 56, 42, icons[w]) + T(cx, 276, w, 20, bold=True)
            else: b += T(cx, 246, w, 22, bold=True)
        b += box(60, 310, 696, 320)
        if p.get("draw_box", True): b += T(78, 344, "Draw your picture", 20, "start", fill="#999")
        if p.get("art"): b += art.img(288, 336, 240, 240, p["art"])
        o = ""
        for i, y in enumerate((660, 760, 860)):
            b += f"<line x1='60' y1='{y - 70}' x2='756' y2='{y - 70}' stroke='#999' stroke-width='1.2'/>"
            b += _MID(60, y - 35, 756) + ln(60, y, 696, 2)
            if i == 0: b += TR(66, y - 10, starter, 30, "start")                # starter traced on line 1
        if starter:                                                             # key: starter in red on line 1, samples on lines 2..3
            o += A(66, 650, starter, 30, "start")
            for i, s in enumerate(samples[:2]): o += A(66, (760, 860)[i] - 10, s, 30, "start")
        else:                                                                   # no starter: samples fill lines 1..3
            for i, s in enumerate(samples[:3]): o += A(66, (660, 760, 860)[i] - 10, s, 30, "start")
        return b, o
    return fn

def act_list_writing(art, p):
    raw = p.get("bank") or p.get("words") or []                # [{word, art?}] or strings
    items = [(w.get("word") if isinstance(w, dict) else str(w), w.get("art") if isinstance(w, dict) else None) for w in raw][:6]
    heading = p.get("heading", "")                              # e.g. "My November Words"
    lines = min(5, max(1, int(p.get("lines", 4))))
    sample = list(p.get("sample_list") or [w for w, _ in items][:lines])[:lines]
    def fn(k):
        b = box(60, 182, 696, 168) + T(84, 214, "Word Bank", 20, "start", True)
        if heading: b += T(408, 214, heading, 24, bold=True)
        o = ""
        for i, (w, a_) in enumerate(items):
            cx = 60 + 58 + i * 116                              # up to 6 bank slots across the box
            if a_: b += art.img(cx - 32, 234, 64, 56, a_) + T(cx, 330, w, 20, bold=True)
            else: b += T(cx, 290, w, 22, bold=True)
        first, last = 430, 930
        for i in range(lines):
            y = first + (last - first) * i // max(1, lines - 1) if lines > 1 else first
            b += f"<text x='90' y='{y - 12}' {F} font-size='24' text-anchor='start'>{i + 1}.</text>"
            b += _MID(110, y - 35, 756) + ln(110, y, 646, 2)
            if i < len(sample): o += A(120, y - 10, sample[i], 32, "start")
        return b, o
    return fn

def act_reading_comprehension(art, p):
    """Short decodable passage + optional illustration + up to 3 multiple-choice questions."""
    passage = p.get("passage") or p.get("lines") or []
    if isinstance(passage, str): passage = [s.strip() for s in passage.splitlines() if s.strip()]
    passage = passage[:5]
    qs = (p.get("questions") or [])[:3]         # [{q, choices:[a,b,c], answer:"b"}]
    has_art = bool(p.get("art"))
    def fn(k):
        b = box(60, 182, 696, 250)
        if has_art: b += art.img(76, 198, 190, 218, p["art"])
        tx = 286 if has_art else 90
        for i, line in enumerate(passage):
            b += T(tx, 232 + i * 44, line, 24, "start")
        o = ""
        for qi, q in enumerate(qs):
            y = 452 + qi * 172; b += box(60, y, 696, 156)
            b += T(84, y + 48, f"{qi + 1}. {q['q']}", 24, "start", True)
            choices = (q.get("choices") or [])[:3]
            ans = q.get("answer")
            for ci, ch in enumerate(choices):
                cx = 175 + ci * 225; cy = y + 116
                b += box(cx - 95, cy - 38, 190, 54, 10, 2) + T(cx, cy - 2, str(ch), 24, bold=True)
                if ch == ans or (isinstance(ans, int) and ci == ans):
                    o += AO(cx, cy - 11, 92, 30)
        return b, o
    return fn

def act_read_and_match(art, p):
    """Read up to 4 sentences on the left and draw a line to the matching picture on the right."""
    items = (p.get("items") or p.get("sentences") or [])[:4]   # [{sentence, art}]
    n = len(items)
    order = p.get("order")
    if not order or sorted(order) != list(range(n)):
        order = [(i + 1) % n for i in range(n)] if n > 1 else list(range(n))
    def fn(k):
        b = o = ""
        for i, it in enumerate(items):
            y = 182 + i * 200
            b += box(60, y, 420, 176) + T(80, y + 98, it["sentence"], 24, "start", True) + dot(502, y + 88)
        for i, j in enumerate(order):
            y = 182 + i * 200
            b += dot(574, y + 88) + box(596, y, 160, 176) + art.img(608, y + 16, 136, 144, items[j]["art"])
        for i in range(len(items)):
            o += AL(502, 270 + i * 200, 574, 270 + order.index(i) * 200)
        return b, o
    return fn

def act_fill_in_the_blank(art, p):
    """Read sentences with a blank, using a Word Bank at the top + picture cue per row."""
    items = (p.get("items") or [])[:4]          # [{before, after, answer, art?}]
    bank = p.get("bank") or [it["answer"] for it in items]
    def fn(k):
        b = box(60, 182, 696, 68) + T(80, 224, "Word Bank", 22, "start", True)
        b += T(448, 224, "   \u2022   ".join(str(w) for w in bank), 24, bold=True)
        o = ""
        for i, it in enumerate(items):
            y = 268 + i * 176; b += box(60, y, 696, 160)
            if it.get("art"): b += art.img(76, y + 16, 128, 128, it["art"])
            tx = 224 if it.get("art") else 84
            bef = (it.get("before") or "").strip()
            aft = (it.get("after") or "").strip()
            bw = len(bef) * 14 if bef else 0
            b += T(tx, y + 96, bef, 26, "start")
            lx = tx + (bw + 16 if bef else 0)
            b += ln(lx, y + 100, 160, 2.5) + _MID(lx, y + 72, lx + 160)
            if aft: b += T(lx + 174, y + 96, aft, 26, "start")
            o += A(lx + 80, y + 92, it["answer"], 44)
        return b, o
    return fn

def act_letter_sound_write(art, p):
    """Look at the picture, write the letter the word starts (or ends) with.
    With a `word`, the rest of the word is printed in bold and only the target letter is blank;
    without one (or word_frame=False), a plain writing box. params: [{art, word?, answer, pos?}]."""
    items = p["items"][:6]
    def fn(k):
        b = o = ""
        for i, it in enumerate(items):
            x = 60 + (i % 2) * 360; y = 182 + (i // 2) * 268
            b += box(x, y, 336, 252) + art.img(x + 98, y + 12, 140, 128, it["art"])
            ans = str(it.get("answer") or ""); word = it.get("word")
            if word and p.get("word_frame", True):
                pos = it.get("pos") or p.get("pos") or "first"
                w = str(word)
                if pos == "last":                            # the word printed, a blank line for the last letter
                    pre = w[:-1]
                    if pre: b += T(x + 86, y + 216, pre, 40, "start", True)
                    bx = x + 86 + len(pre) * 24
                    b += ln(bx, y + 220, 56, 2.5) + _MID(bx, y + 190, bx + 56)
                    o += A(bx + 28, y + 214, ans, 48)
                else:                                        # blank line first, rest of the word printed after
                    b += ln(x + 86, y + 220, 56, 2.5) + _MID(x + 86, y + 190, x + 142)
                    b += T(x + 154, y + 216, w[1:], 40, "start", True)
                    o += A(x + 114, y + 214, ans, 48)
            else:
                b += box(x + 118, y + 156, 100, 80, 10, 3); o += A(x + 168, y + 220, ans, 64)
        return b, o
    return fn

def act_syllable_clap(art, p):
    """Clap the syllables: picture + word on the left, write how many claps in the box on the right.
    params: [{art, word, syllables|count|claps}]."""
    items = p["items"][:6]
    def fn(k):
        b = o = ""
        for i, it in enumerate(items):
            x = 60 + (i % 2) * 360; y = 182 + (i // 2) * 268
            syl = it.get("syllables", it.get("count", it.get("claps")))
            b += box(x, y, 336, 252)
            b += art.img(x + 20, y + 20, 150, 150, it["art"])
            b += T(x + 95, y + 214, it["word"], 28, bold=True)
            b += box(x + 206, y + 86, 96, 96, 12, 3)
            o += A(x + 254, y + 160, str(syl), 68)
        return b, o
    return fn

def act_ten_frames(art, p):
    """Ten-frame counting & number sense (1 to 20).
    params: items [{count: int, art?: str}] (up to 4 rows)."""
    items = (p.get("items") or [{"count": n} for n in (p.get("numbers") or [3, 6, 8, 10])])[:4]
    def _draw_frame(x, y, filled, cw=42, ch=42):
        s = f"<rect x='{x}' y='{y}' width='{cw*5}' height='{ch*2}' fill='none' stroke='#000' stroke-width='2.5'/>"
        for c in range(1, 5):
            s += f"<line x1='{x+c*cw}' y1='{y}' x2='{x+c*cw}' y2='{y+ch*2}' stroke='#000' stroke-width='2'/>"
        s += f"<line x1='{x}' y1='{y+ch}' x2='{x+cw*5}' y2='{y+ch}' stroke='#000' stroke-width='2'/>"
        for idx in range(min(10, max(0, int(filled)))):
            r, c = divmod(idx, 5)
            s += dot(x + c * cw + cw // 2, y + r * ch + ch // 2, 12)
        return s
    def fn(k):
        b = o = ""
        for i, it in enumerate(items):
            cnt = int(it["count"] if isinstance(it, dict) else it)
            art_name = it.get("art") if isinstance(it, dict) else p.get("art")
            y = 182 + i * 200
            b += box(60, y, 696, 184)
            if art_name:
                b += art.img(76, y + 32, 116, 116, art_name)
                fx = 212
            else:
                fx = 92
            if cnt <= 10:
                b += _draw_frame(fx, y + 48, cnt, 48, 44)
            else:
                b += _draw_frame(fx, y + 14, 10, 42, 36)
                b += _draw_frame(fx, y + 98, cnt - 10, 42, 36)
            b += box(610, y + 46, 110, 92, 12, 3)
            o += A(665, y + 114, str(cnt), 68)
        return b, o
    return fn

def act_addition_pictures(art, p):
    """Visual picture addition: group A + group B = sum box.
    params: items [{art, a, b, art_b?}] (up to 4 rows)."""
    items = (p.get("items") or [])[:4]
    def fn(k):
        b = o = ""
        for i, it in enumerate(items):
            y = 182 + i * 200
            a_cnt = int(it.get("a", 1)); b_cnt = int(it.get("b", 1))
            ans = int(it.get("answer", a_cnt + b_cnt))
            art_a = it.get("art") or it.get("left_art")
            art_b = it.get("art_b") or it.get("right_art") or art_a
            b += box(60, y, 696, 184)
            b += pic_grid(art, 74, y + 14, 196, 124, a_cnt, art_a, gap=6, cap=84)
            b += T(292, y + 92, "+", 44, bold=True)
            b += pic_grid(art, 314, y + 14, 196, 124, b_cnt, art_b, gap=6, cap=84)
            b += T(536, y + 92, "=", 44, bold=True)
            b += T(172, y + 168, str(a_cnt), 26, bold=True) + T(292, y + 168, "+", 26, bold=True) + T(412, y + 168, str(b_cnt), 26, bold=True) + T(536, y + 168, "=", 26, bold=True)
            b += box(576, y + 42, 146, 100, 12, 3)
            o += A(649, y + 114, str(ans), 68)
        return b, o
    return fn

def act_subtraction_crossout(art, p):
    """Visual picture subtraction: total pictures with take_away crossed out.
    params: items [{art, total|a, take_away|b}] (up to 4 rows)."""
    items = (p.get("items") or [])[:4]
    def fn(k):
        b = o = ""
        for i, it in enumerate(items):
            y = 182 + i * 200
            tot = int(it.get("total", it.get("a", 5)))
            sub = int(it.get("take_away", it.get("b", 2)))
            ans = int(it.get("answer", tot - sub))
            art_name = it.get("art")
            b += box(60, y, 696, 184)
            s, cols, rows = fit_grid(tot, 380, 122, gap=8, cap=86)
            gw, gh = cols * s + (cols - 1) * 8, rows * s + (rows - 1) * 8
            ox, oy = 80 + (380 - gw) / 2, y + 14 + (122 - gh) / 2
            for j in range(tot):
                r, c = divmod(j, cols)
                rn = tot - r * cols if r == rows - 1 else cols
                lx = ox + (gw - (rn * s + (rn - 1) * 8)) / 2 if r == rows - 1 else ox
                px, py = lx + c * (s + 8), oy + r * (s + 8)
                b += art.img(px, py, s, s, art_name)
                if j >= tot - sub:
                    o += AL(px + 8, py + 8, px + s - 8, py + s - 8, sw=4) + AL(px + s - 8, py + 8, px + 8, py + s - 8, sw=4)
            b += T(270, y + 166, f"{tot} - {sub} =", 30, bold=True)
            b += T(516, y + 96, "=", 44, bold=True)
            b += box(566, y + 42, 156, 100, 12, 3)
            o += A(644, y + 114, str(ans), 68)
        return b, o
    return fn

def act_number_line_jumps(art, p):
    """Number line addition or subtraction (0..10 or 0..20).
    params: max_num (10 or 20), items [{a, b, op: '+'|'-', art?}] (up to 4 rows)."""
    items = (p.get("items") or [])[:4]
    mx = int(p.get("max_num", 10))
    if any((int(it.get("a", 0)) + int(it.get("b", 0)) > 10 or int(it.get("a", 0)) > 10) for it in items):
        mx = max(mx, 20)
    def fn(k):
        b = o = ""
        for i, it in enumerate(items):
            y = 182 + i * 200
            a_val = int(it.get("a", 3)); b_val = int(it.get("b", 2))
            op = str(it.get("op", "+")).strip()
            ans = int(it.get("answer", a_val - b_val if op == "-" else a_val + b_val))
            b += box(60, y, 696, 184)
            nl_x0, nl_x1, nl_y = 92, 724, y + 62
            step = (nl_x1 - nl_x0) / max(1, mx)
            b += f"<line x1='{nl_x0}' y1='{nl_y}' x2='{nl_x1}' y2='{nl_y}' stroke='#000' stroke-width='2.5'/>"
            for v in range(mx + 1):
                tx = nl_x0 + v * step
                b += f"<line x1='{tx:.1f}' y1='{nl_y-8}' x2='{tx:.1f}' y2='{nl_y+8}' stroke='#000' stroke-width='2'/>"
                b += T(round(tx, 1), nl_y + 28, str(v), 16 if mx > 12 else 20, bold=True)
            if it.get("art"):
                b += art.img(84, y + 102, 68, 68, it["art"])
            b += T(340, y + 148, f"{a_val}  {op}  {b_val}  =", 36, bold=True)
            b += box(480, y + 102, 110, 68, 10, 3)
            # Answer key: jump arcs + red answer
            sx = nl_x0 + a_val * step
            o += f"<circle cx='{sx:.1f}' cy='{nl_y}' r='6' fill='{ANSWER}'/>"
            cur = a_val
            d_step = -1 if op == "-" else 1
            for _ in range(abs(b_val)):
                nxt = max(0, min(mx, cur + d_step))
                x1, x2 = nl_x0 + cur * step, nl_x0 + nxt * step
                mid = (x1 + x2) / 2
                o += f"<path d='M {x1:.1f} {nl_y} Q {mid:.1f} {nl_y-28} {x2:.1f} {nl_y}' fill='none' stroke='{ANSWER}' stroke-width='3'/>"
                cur = nxt
            o += A(535, y + 154, str(ans), 54)
        return b, o
    return fn

def act_number_bonds(art, p):
    """Part-part-whole number bonds in a 2x3 grid.
    params: items [{whole, part1, part2, missing: 'whole'|'part1'|'part2', art?}] (up to 6)."""
    items = (p.get("items") or [])[:6]
    def fn(k):
        b = o = ""
        for i, it in enumerate(items):
            x = 60 + (i % 2) * 360; y = 182 + (i // 2) * 268
            w_val = int(it.get("whole", int(it.get("part1", 2)) + int(it.get("part2", 3))))
            p1 = int(it.get("part1", 2)); p2 = int(it.get("part2", w_val - p1))
            miss = str(it.get("missing") or "whole")
            b += box(x, y, 336, 252)
            if it.get("art"):
                b += art.img(x + 14, y + 14, 72, 72, it["art"])
            wx, wy = x + 168, y + 68
            p1x, p1y = x + 96, y + 186
            p2x, p2y = x + 240, y + 186
            b += f"<line x1='{wx}' y1='{wy}' x2='{p1x}' y2='{p1y}' stroke='#000' stroke-width='3'/>"
            b += f"<line x1='{wx}' y1='{wy}' x2='{p2x}' y2='{p2y}' stroke='#000' stroke-width='3'/>"
            for cx, cy, val, tag in ((wx, wy, w_val, "whole"), (p1x, p1y, p1, "part1"), (p2x, p2y, p2, "part2")):
                r = 44 if tag == "whole" else 38
                b += f"<circle cx='{cx}' cy='{cy}' r='{r}' fill='#fff' stroke='#000' stroke-width='3'/>"
                if miss == tag:
                    o += A(cx, cy + 18, str(val), 52)
                else:
                    b += T(cx, cy + 14, str(val), 36, bold=True)
        return b, o
    return fn

def act_compare_quantities(art, p):
    """Compare two picture groups using <, >, = (or circle the larger group).
    params: items [{left_art, left_count, right_art?, right_count}] (up to 4 rows)."""
    items = (p.get("items") or [])[:4]
    def fn(k):
        b = o = ""
        for i, it in enumerate(items):
            y = 182 + i * 200
            lc = int(it.get("left_count", it.get("a", 3)))
            rc = int(it.get("right_count", it.get("b", 5)))
            la = it.get("left_art") or it.get("art")
            ra = it.get("right_art") or la
            sym = ">" if lc > rc else ("<" if lc < rc else "=")
            b += box(60, y, 696, 184)
            b += pic_grid(art, 76, y + 14, 240, 126, lc, la, gap=6, cap=88)
            b += T(196, y + 168, str(lc), 26, bold=True)
            b += f"<circle cx='408' cy='{y+92}' r='42' fill='none' stroke='#000' stroke-width='3'/>"
            b += pic_grid(art, 500, y + 14, 240, 126, rc, ra, gap=6, cap=88)
            b += T(620, y + 168, str(rc), 26, bold=True)
            o += A(408, y + 110, sym, 58)
        return b, o
    return fn

def act_missing_numbers(art, p):
    """Fill in the missing numbers in each row.
    params: rows [[1, 2, null, 4, 5], ...] (up to 4 rows of up to 6 numbers), optional art."""
    rows = (p.get("rows") or p.get("items") or [])[:4]
    def fn(k):
        b = o = ""
        for i, row in enumerate(rows):
            seq = list((row.get("sequence") or row.get("numbers") or []) if isinstance(row, dict) else (row or []))[:6]
            r_art = row.get("art") if isinstance(row, dict) else p.get("art")
            y = 182 + i * 200
            b += box(60, y, 696, 184)
            sx = 80
            if r_art:
                b += art.img(74, y + 42, 96, 96, r_art)
                sx = 184
            n = max(1, len(seq))
            bw = min(92, int((736 - sx) / n) - 10)
            for j, val in enumerate(seq):
                bx = sx + j * (bw + 10)
                by = y + 46
                is_blank = val is None or str(val).strip() in ("", "?", "_")
                b += box(bx, by, bw, 92, 12, 2.5, dash=is_blank)
                if is_blank:
                    # infer missing arithmetic progression value if not explicitly supplied
                    ans = None
                    if isinstance(row, dict) and row.get("answers"):
                        ans = row["answers"].get(str(j))
                    if ans is None:
                        known = [(idx, int(v)) for idx, v in enumerate(seq) if v is not None and str(v).strip() not in ("", "?", "_")]
                        if len(known) >= 2:
                            step = (known[1][1] - known[0][1]) // max(1, known[1][0] - known[0][0])
                            ans = known[0][1] + (j - known[0][0]) * step
                        elif len(known) == 1:
                            ans = known[0][1] + (j - known[0][0])
                        else:
                            ans = j + 1
                    o += A(bx + bw // 2, by + 66, str(ans), 52)
                else:
                    b += T(bx + bw // 2, by + 62, str(val), 40, bold=True)
        return b, o
    return fn

def act_pattern_ab(art, p):
    """Repeating visual patterns (AB, AAB, ABB, ABC): circle what comes next.
    params: rows [{seq: [art1, art2, art1, art2], choices: [artA, artB], answer: art1}] (up to 4)."""
    rows = (p.get("rows") or p.get("items") or [])[:4]
    def fn(k):
        b = o = ""
        for i, row in enumerate(rows):
            seq = (row.get("seq") or row.get("pattern") or [])[:4]
            choices = (row.get("choices") or list(dict.fromkeys(seq)))[:2]
            ans = row.get("answer") or (seq[len(seq) % len(choices)] if choices else "")
            y = 182 + i * 200
            b += box(60, y, 696, 184)
            for j, a_name in enumerate(seq):
                bx = 76 + j * 92
                b += box(bx, y + 48, 82, 88, 10, 2) + art.img(bx + 7, y + 55, 68, 74, a_name)
            qx = 76 + len(seq) * 92
            b += box(qx, y + 48, 82, 88, 10, 2.5, dash=True) + T(qx + 41, y + 106, "?", 42, bold=True, fill="#666")
            b += f"<line x1='552' y1='{y+20}' x2='552' y2='{y+164}' stroke='#000' stroke-width='2' stroke-dasharray='6 4'/>"
            for ci, ch in enumerate(choices):
                cx = 568 + ci * 90
                b += box(cx, y + 48, 80, 88, 10, 2) + art.img(cx + 6, y + 55, 68, 74, ch)
                if ch == ans:
                    o += AO(cx + 40, y + 92, 44, 48)
        return b, o
    return fn

def act_category_sort(art, p):
    """Direct-on-page category classification (no cutting/gluing): circle the matching category pill.
    params: categories [catA, catB], items [{art, label?, category}] (up to 6 cards in 2x3 grid),
            cue_art [artA, artB] - optional picture cue drawn in each category pill so a
            non-reader can tell the groups apart without reading the words.
    """
    cats = (p.get("categories") or ["Group A", "Group B"])[:2]
    items = (p.get("items") or [])[:6]
    cues = (p.get("cue_art") or [])[:2]
    def fn(k):
        b = o = ""
        for i, it in enumerate(items):
            x = 60 + (i % 2) * 360; y = 182 + (i // 2) * 268
            b += box(x, y, 336, 252)
            b += art.img(x + 98, y + 12, 140, 120, it["art"])
            if it.get("label") or it.get("word"):
                b += T(x + 168, y + 160, str(it.get("label") or it.get("word")), 24, bold=True)
            ans = str(it.get("category") or it.get("answer") or cats[0])
            for ci, cat in enumerate(cats):
                px = x + 22 + ci * 150; py = y + 178
                b += box(px, py, 142, 54, 12, 2)
                cue = cues[ci] if ci < len(cues) else ""
                if cue:
                    # picture cue inside the pill, word beside it: a pre-reader can sort by icon
                    b += art.img(px + 6, py + 7, 40, 40, cue)
                    b += T(px + 86, py + 35, str(cat), 17, bold=True)
                else:
                    b += T(px + 71, py + 35, str(cat), 20, bold=True)
                if str(cat).lower() == ans.lower():
                    o += AO(px + 71, py + 27, 74, 30)
        return b, o
    return fn

def act_word_search(art, p):
    """Deterministic uppercase word-search grid + Word Bank + translucent loop answer key.
    params: words [str], size (default 8), seed (default 7), art?."""
    raw_words = [re.sub(r"[^A-Za-z]", "", str(w)).upper() for w in (p.get("words") or [])]
    words = [w for w in raw_words if 2 <= len(w) <= 8][:6]
    N = max(7, min(9, int(p.get("size", 8)), max([len(w) for w in words] + [7])))
    rng = random.Random(int(p.get("seed", 7)))
    grid: list[list[str | None]] = [[None] * N for _ in range(N)]
    placed = []
    for idx, w in enumerate(words):
        L = len(w)
        ok_pos = []
        for horiz in (True, False) if idx % 2 == 0 else (False, True):
            for r in range(N - (0 if horiz else L) + (0 if horiz else 0)):
                if not horiz and r + L > N: continue
                for c in range(N):
                    if horiz and c + L > N: continue
                    if all(grid[r + (0 if horiz else k)][c + (k if horiz else 0)] in (None, w[k]) for k in range(L)):
                        ok_pos.append((r, c, horiz))
        if ok_pos:
            r, c, horiz = ok_pos[0]
            for k in range(L):
                grid[r + (0 if horiz else k)][c + (k if horiz else 0)] = w[k]
            placed.append((w, r, c, r + (0 if horiz else L - 1), c + (L - 1 if horiz else 0)))
    alpha = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    for r in range(N):
        for c in range(N):
            if grid[r][c] is None:
                grid[r][c] = rng.choice(alpha)
    cs = min(68, 540 // N)
    gx = (W - N * cs) // 2; gy = 270
    def fn(k):
        b = box(60, 182, 696, 68) + T(84, 224, "Word Bank", 22, "start", True)
        b += T(440, 224, "   •   ".join(words), 24, bold=True)
        if p.get("art"):
            b += art.img(684, 186, 60, 60, p["art"])
        for r in range(N):
            for c in range(N):
                cx, cy = gx + c * cs, gy + r * cs
                b += box(cx, cy, cs, cs, 6, 2) + T(cx + cs / 2, cy + cs * 0.68, grid[r][c], int(cs * 0.52), bold=True)
        o = ""
        for _, r1, c1, r2, c2 in placed:
            x1, y1 = gx + c1 * cs + cs / 2, gy + r1 * cs + cs / 2
            x2, y2 = gx + c2 * cs + cs / 2, gy + r2 * cs + cs / 2
            o += AW(x1, y1, x2, y2, h=round(cs * 0.72))
        return b, o
    return fn

def act_custom_svg(art, p):
    """For anything else: Hermes writes base_svg + answer_svg (content area 60..756 x 182..990)."""
    return lambda k: (p["base_svg"], p["answer_svg"])

TYPES = {"trace_numbers": act_trace_numbers, "count_and_circle": act_count_and_circle, "count_and_write": act_count_and_write,
         "ten_frames": act_ten_frames, "addition_pictures": act_addition_pictures, "subtraction_crossout": act_subtraction_crossout,
         "number_line_jumps": act_number_line_jumps, "number_bonds": act_number_bonds, "compare_quantities": act_compare_quantities,
         "missing_numbers": act_missing_numbers, "pattern_ab": act_pattern_ab, "category_sort": act_category_sort,
         "word_search": act_word_search,
         "match_same": act_match_same, "maze": act_maze, "color_by_code": act_color_by_code, "sequence_123": act_sequence_123,
         "trace_words": act_trace_words, "trace_and_copy_words": act_trace_and_copy_words, "trace_sentences": act_trace_sentences,
         "label_picture": act_label_picture, "sentence_starter": act_sentence_starter, "list_writing": act_list_writing,
         "reading_comprehension": act_reading_comprehension, "read_and_match": act_read_and_match,
         "fill_in_the_blank": act_fill_in_the_blank, "letter_sound_write": act_letter_sound_write,
         "syllable_clap": act_syllable_clap, "custom_svg": act_custom_svg}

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
        pages[0] = svg(_placeholder_cover(C), 1)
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
        try:
            from . import activity_log as _AL
            _AL.record(Path(content_path))
        except Exception:
            pass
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
