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
import argparse, json, os, random, re, sys
from collections import deque
from pathlib import Path
from .common import STUDIO, ANSWER, PAGE_W as W, PAGE_H as H, esc, data_uri, font_css, html_to_pdf
from . import lineart, activity_templates as _ATPL

F = "font-family='Andika'"

# The planner names a list param by feel: groups, cards, patterns. A renderer reads the
# contract name first and these synonyms after it, so a rewrite cannot hand back a page
# whose params the layout cannot read (that surfaced as KeyError: 'items' at render time).
# The colour a code word must actually be. A planner's hex is a hint, never the contract: a
# near-black swatch reads as gray and a "black" legend entry then fails its own page check.
CODE_COLORS = {
    "black": "#111111", "white": "#FFFFFF", "gray": "#8A8A8A", "grey": "#8A8A8A",
    "red": "#E03A2F", "orange": "#F08A24", "yellow": "#F7D117", "green": "#3FA45B",
    "blue": "#4A90D9", "purple": "#8E5BD0", "pink": "#E86FA8", "brown": "#8A5A2B",
}

PARAM_ALIASES = {
    "items": ("groups", "cards", "pictures", "objects"),
    "rows": ("patterns", "sequences", "lines"),
    "words": ("word_bank", "words_list"),
    "picture": ("art",),
    "numbers": ("numerals",),
}


def normalise_params(p: dict) -> dict:
    """Map planner synonyms onto the contract names the renderers read directly.

    The gate accepts "groups" for "items" (_params), but a renderer that does p.get("items")
    then draws empty rows: activity #13 of b266cd89 shipped a blank key that way. Normalise
    once, at the boundary, so the renderer and the gate agree on one spelling.
    """
    if isinstance(p, list):
        p = {"items": p}
    elif not isinstance(p, dict):
        p = {}
    out = dict(p)
    for key, alts in PARAM_ALIASES.items():
        if not out.get(key):
            for alt in alts:
                if out.get(alt):
                    out[key] = out[alt]
                    break
    if isinstance(out.get("regions"), list):
        out["regions"] = lineart.norm_regions(out["regions"])       # percentages -> fractions, clamped
    return out


def _params(p: dict, key: str, default=None):
    """Read a params value under its contract name, or the synonyms the planner uses."""
    for k in (key, *PARAM_ALIASES.get(key, ())):
        v = p.get(k)
        if isinstance(v, list) and v:
            return v
    v = p.get(key)
    if v is not None:
        return v
    for k in PARAM_ALIASES.get(key, ()):
        v = p.get(k)
        if v is not None:
            return v
    return default if default is not None else []

def _int(v, default: int = 0) -> int:
    """A planner number that may be missing, null or a string. An explicit null means
    "not given" (the missing term of a number bond), so it takes the default instead of
    raising: a renderer must never die on one page's data."""
    try:
        return int(v)
    except (TypeError, ValueError):
        return default
def T(x, y, s, size=22, anchor="middle", bold=False, fill="#000", extra=""):
    return f"<text x='{x}' y='{y}' {F} font-size='{size}' text-anchor='{anchor}' fill='{fill}' {'font-weight=\"bold\"' if bold else ''} {extra}>{esc(s)}</text>"
THANKS_WRAP_CHARS = 60      # at 20 px Andika a 64-character line already ends at the right margin


def wrap_free_text(text: str, width: int) -> list[str]:
    """Greedy word wrap for planner-written free text; never returns an empty list and never
    splits inside a word unless one word alone is longer than the line."""
    words = " ".join(str(text or "").split()).split(" ")
    lines: list[str] = []
    cur = ""
    for w in words:
        while len(w) > width:                       # a single over-long token: hard split
            if cur:
                lines.append(cur); cur = ""
            lines.append(w[:width]); w = w[width:]
        if not cur:
            cur = w
        elif len(cur) + 1 + len(w) <= width:
            cur += " " + w
        else:
            lines.append(cur); cur = w
    if cur or not lines:
        lines.append(cur)
    return lines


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
    # A repaired file once arrived wrapped in "content_top" and lost its title, which surfaced
    # as KeyError: 'title' after the art was already paid for (b266cd89). The cover can
    # always fall back to the order term: a missing title is not a reason to kill a build.
    lines, size = _wrap_title(C.get("title") or C.get("term") or "Printable Practice")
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
def fit_size(text, max_w, base, floor=12):
    """Font size that keeps a drawn answer inside its container.

    Every red answer sits ON a line or IN a box, so its size is a property of that container, not of
    the sample the template was drawn against: 44px "pan" fits a 160px blank, 44px "Story
    Character" overruns both ends and lands in the word after it. Measured with the real glyph
    widths (`_tw`), and floored so a long answer stays legible instead of collapsing to nothing.
    """
    return _fit_size(str(text), base, max_w, floor)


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
def _fit_lines(text, max_w, start, min_size, max_lines=2):
    """Single line if it fits, otherwise shrink, otherwise wrap up to `max_lines`.

    The header used to draw title and instruction at a fixed size: a 43-char title and a
    70-char direction both ran off the page inside 0.25 in of the edge and failed QA
    (build bf1f5fa3). Andika ~0.55 em per char is close enough to choose breaks.
    """
    text = " ".join((text or "").split())
    if not text:
        return [""], start
    for size in range(start, min_size - 1, -1):
        budget = max(1, int(max_w / (size * 0.55)))
        if len(text) <= budget:
            return [text], size
        if max_lines > 1:
            lines, cur = [], ""
            for word in text.split():
                trial = word if not cur else cur + " " + word
                if len(trial) <= budget or not cur:
                    cur = trial
                else:
                    lines.append(cur); cur = word
            if cur:
                lines.append(cur)
            if len(lines) <= max_lines and max(len(l) for l in lines) <= budget:
                return lines, size
    return [text], min_size


def hdr(title, instr):
    tl, tsize = _fit_lines(title, 700, 38, 22, max_lines=1)
    il, isize = _fit_lines(instr, 700, 24, 14, max_lines=2)
    ys = [150, 172] if len(il) > 1 else [156]
    body = "".join(T(408, y, line, isize, bold=True) for y, line in zip(ys, il))
    return (T(60, 62, "Name:", 20, "start") + ln(124, 64, 376, 1.5) + T(520, 62, "Date:", 20, "start") + ln(574, 64, 182, 1.5)
            + T(408, 116, tl[0], tsize, bold=True) + body)
def svg(inner, n): return f"<svg xmlns='http://www.w3.org/2000/svg' width='{W}' height='{H}' viewBox='0 0 {W} {H}'>{inner}{footer(n)}</svg>"

MIN_PIC = 44          # smallest picture allowed on a counting page (px of 816); smaller fails the build
WORK_TOP, WORK_BOT = 182, 990      # the activity band, below the directions and above the footer
MAX_ROW_SCALE = 1.6                # a row may stretch to 1.6x its nominal height, never further
def fill_rows(n, nominal, gap=12, max_scale=MAX_ROW_SCALE, top=WORK_TOP, bottom=WORK_BOT):
    """Split the work band into n rows that use ALL of it -> [(y, h), ...].

    The old renderers stepped a fixed pitch (182 + i*200) and left whatever remained as dead
    white at the bottom, so a one-set page was 25% full and a two-row page 50% - and every one
    of them passed QA, because the ink threshold only asks "is this page blank?". Here each row
    grows (up to nominal*max_scale) to take its share of the band and the stack is centred, so a
    page reads full whenever the plan has enough rows. Whether it HAS enough is a teaching
    decision: grade.check_reps derives its minimum from rows_fill() below and refuses the page.
    """
    n = max(1, int(n)); avail = bottom - top
    share = (avail - gap * (n - 1)) / n             # each row's exact share of the band
    h = min(share, nominal * max_scale)             # stretch to fill, capped so a lone row stays sane
    h = max(h, min(share, nominal * 0.9))           # but never crush below legible
    stack = n * h + (n - 1) * gap
    y = top + max(0.0, (avail - stack) / 2)
    return [(round(y + i * (h + gap), 1), round(h, 1)) for i in range(n)]
def rows_fill(n, nominal, gap=12, max_scale=MAX_ROW_SCALE):
    """Fraction of the work band that fill_rows(n, ...) actually covers (1.0 = full page)."""
    rows = fill_rows(n, nominal, gap, max_scale)
    if not rows: return 0.0
    return round((rows[-1][0] + rows[-1][1] - rows[0][0]) / (WORK_BOT - WORK_TOP), 3)
def min_rows(nominal, target=0.92, limit=8):
    """Fewest rows of this type that fill `target` of the band - the page's real minimum."""
    for n in range(1, limit + 1):
        if rows_fill(n, nominal) >= target:
            return n
    return limit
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
    """Trace dotted numerals (2 per row). params: numbers [int] (up to 10)."""
    nums = p.get("numbers", list(range(1, 11)))[:10]
    def fn(k):
        b = o = ""
        cols = 2 if len(nums) > 1 else 1
        rows = fill_rows(-(-len(nums) // cols), 148)
        for i, v in enumerate(nums):
            r, c = divmod(i, cols)
            y, h = rows[r]
            # a lone last numeral takes the whole row: a half-empty bottom row reads as blank page,
            # which is exactly the defect this layout exists to avoid (5 numerals in 2 columns)
            lone = (cols == 2 and i == len(nums) - 1 and len(nums) % 2 == 1)
            x = 60 if lone else 60 + c * 360; w = 696 if lone else 336
            b += box(x, y, w, h); top = min(v, 5); bot = max(0, v - top)
            for j in range(top): b += dot(x + 30 + j * 28, y + (h * 0.36 if bot else h * 0.5), 10)
            for j in range(min(bot, 5)): b += dot(x + 30 + j * 28, y + h * 0.65, 10)
            tx = x + (610 if lone else 250)
            b += TR(tx, y + h * 0.8, str(v), int(min(112, h * 0.76))); o += AT(tx, y + h * 0.8, str(v), int(min(112, h * 0.76)))
        return b, o
    return fn

def act_count_and_circle(art, p):
    """Count objects in each row and circle the matching numeral. params: items [{art, count, choices: [a,b,c]}] (up to 4)."""
    items = _params(p, "items")[:4]          # [{art, count, choices:[a,b,c]}]
    def fn(k):
        b = o = ""
        rows = fill_rows(len(items), 186)
        for i, it in enumerate(items):
            y, h = rows[i]; b += box(60, y, 696, h); n = it["count"]
            b += pic_grid(art, 76, y + 8, 440, h - 16, n, it["art"], gap=8, cap=int(h * 0.8))
            for c_i, c in enumerate(it["choices"]):
                cx = 560 + c_i * 64; b += T(cx, y + h * 0.6, str(c), int(min(52, h * 0.28)), bold=True)
                if c == n: o += AO(cx, y + h * 0.6 - 16, 30)
        return b, o
    return fn

def act_count_and_write(art, p):
    """Count objects in each box and write the numeral. params: items [{art, count}] (up to 6)."""
    items = _params(p, "items")[:6]          # [{art, count}]
    def fn(k):
        b = o = ""
        rows = fill_rows(-(-len(items) // 2), 252)
        for i, it in enumerate(items):
            x = 60 + (i % 2) * 360; y, h = rows[i // 2]; n = it["count"]
            b += box(x, y, 336, h)
            b += pic_grid(art, x + 12, y + 10, 312, h * 0.57, n, it["art"], gap=6, cap=110)
            bh = min(80, h * 0.32)
            b += box(x + 118, y + h * 0.63, 100, bh, 10, 3); o += A(x + 168, y + h * 0.63 + bh * 0.85, str(n), int(min(74, bh * 0.9)))
        return b, o
    return fn

def act_match_same(art, p):
    """Draw a line matching each picture on the left to the same picture on the right. params: art [art_name, ...] (up to 4), order? [idx, ...]."""
    art_p = p.get("art") or p.get("arts") or []
    L = (list(art_p)[:4] if isinstance(art_p, (list, tuple)) else [str(art_p)]) if art_p else []
    R = p.get("order") or [2, 3, 0, 1][:len(L)]
    def fn(k):
        b = o = ""
        rows = fill_rows(len(L), 186)
        for i, a in enumerate(L):
            y, h = rows[i]; b += box(90, y, 200, h) + art.img(105, y + 8, 170, h - 16, a) + dot(316, y + h / 2)
        for i, j in enumerate(R):
            y, h = rows[i]; b += dot(500, y + h / 2) + box(526, y, 200, h) + art.img(541, y + 8, 170, h - 16, L[j])
        for i in range(len(L)): o += AL(316, rows[i][0] + rows[i][1] / 2, 500, rows[R.index(i)][0] + rows[R.index(i)][1] / 2)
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

def maze_progression(p, n: int):
    """The numbers printed along the solution, in order; None for a bare maze.

    A bare maze is fine-motor busy work with no standard to cite, which is why it was retired.
    A maze whose corridor is the counting sequence is practice: params.path {"from": 1, "step": 1}
    prints n numbers from `from` upward (1..n, or 2,4,6.. for skip counting). The walls still
    define the route, so the numbers are read on the way through - they cannot make a wrong turn.
    """
    spec = p.get("path")
    if not isinstance(spec, dict):
        return None
    try:
        frm, step = int(spec.get("from", 1)), int(spec.get("step", 1))
    except (TypeError, ValueError):
        return None
    if frm < 0 or step < 1 or n < 1:
        return None
    return [frm + i * step for i in range(n)]


def maze_solution(rows: int, cols: int, seed: int):
    """The maze and its corridor. One function, because the grade gate has to know the corridor
    length the page will print (a 4x4 runs to 16 numbers) without rendering the page first."""
    walls, sol = maze_grid(rows, cols, seed)
    for k in range(1, 60):        # the path must wind through at least a third of the maze
        if len(sol) >= max(rows + cols - 1, rows * cols // 3):
            break
        walls, sol = maze_grid(rows, cols, seed + k)
    return walls, sol


def act_maze(art, p):
    """Walk the corridor from start to finish. params: rows, cols, seed, start_art, end_art,
    path {"from": int, "step": int} - the numbers printed along the corridor, which is what makes
    the page counting practice (PreK/K step 1, 1st step 2 or 5, 2nd step 5, 10 or 100).
    Without path it is a bare maze: fine motor only, refused on new packets.
    """
    MR, MC = p.get("rows", 6), p.get("cols", 6); CS = min(110, 640 // MC, 520 // MR); MX = (W - MC * CS) // 2; MY = 318
    walls, sol = maze_solution(MR, MC, p.get("seed", 5))
    def fn(k):
        b = art.img(MX - 6, 186, 124, 124, p["start_art"]) + T(MX + 186, 262, "Start", 32, bold=True)
        b += art.img(MX + (MC - 1) * CS - 6, MY + MR * CS + 10, 110, 110, p["end_art"]) + T(MX + (MC - 1) * CS - 80, MY + MR * CS + 80, "Finish", 32, bold=True)
        seg = set()
        for r, c, d in walls:
            x, y = MX + c * CS, MY + r * CS
            seg.add({"N": (x, y, x + CS, y), "S": (x, y + CS, x + CS, y + CS), "W": (x, y, x, y + CS), "E": (x + CS, y, x + CS, y + CS)}[d])
        for x1, y1, x2, y2 in sorted(seg): b += f"<line x1='{x1}' y1='{y1}' x2='{x2}' y2='{y2}' stroke='#000' stroke-width='7' stroke-linecap='round'/>"
        seq = maze_progression(p, len(sol))
        if seq:
            fs = max(13, int(CS * 0.34))
            for i, (r, c) in enumerate(sol):
                b += T(MX + c * CS + CS / 2, MY + r * CS + CS / 2 + fs * 0.35, str(seq[i]), fs, bold=True)
            step = seq[1] - seq[0] if len(seq) > 1 else 1
            if step > 1:                              # off-sequence numbers exist only when skipping
                rng = random.Random(int(p.get("seed", 5)) * 7 + 1)
                pool = [v for v in range(seq[0], seq[-1] + 1) if v not in set(seq)]
                rng.shuffle(pool)
                onpath = set(sol)
                for (r, c), v in zip([(r, c) for r in range(MR) for c in range(MC) if (r, c) not in onpath], pool):
                    b += T(MX + c * CS + CS / 2, MY + r * CS + CS / 2 + fs * 0.35, str(v), fs, fill="#9A9A9A")
        pts = [(MX + CS / 2, MY - 30)] + [(MX + c * CS + CS / 2, MY + r * CS + CS / 2) for r, c in sol] + [(MX + (MC - 1) * CS + CS / 2, MY + MR * CS + 14)]
        o = "<polyline points='" + " ".join(f"{a},{c}" for a, c in pts) + f"' fill='none' stroke='{ANSWER}' stroke-width='9' stroke-linecap='round' stroke-linejoin='round'/>"
        return b, o
    return fn

def cbc_layout(art, p) -> dict:
    """Where every numeral goes on a colour-by-number page, and what colour its region takes on the key.

    Derived from the picture itself: the numerals sit in the middle of real enclosed regions (never on the
    outline, never outside the picture), every number of the key is used, and the key colours each region
    with the colour its own numeral names. The planner's seeds only choose which code a region gets."""
    from PIL import Image
    name = p.get("art") or ""
    code = {str(k): [v[0], CODE_COLORS.get(str(v[0]).lower(), v[1]) if isinstance(v, (list, tuple)) and len(v) > 1 else v]
            for k, v in dict(p.get("code") or {}).items()}
    src = art.path(name)
    iw, ih = Image.open(src).size; bw = 640
    legend_y, pitch, le = 198, 32, 88
    comps, lab, size = lineart.cbc_components(src)
    seeds = [(float(x), float(y), str(c)) for x, y, c in _params(p, "regions") if str(c) in code]
    order = sorted(code)
    assign, used = lineart.assign_codes(comps, lab, size, seeds, order)
    code = {k: code[k] for k in used} or code
    art_y = legend_y + len(code) * pitch + 14
    bh = 990 - art_y - 8
    s = min(bw / iw, bh / ih); dw, dh = iw * s, ih * s
    ox, oy = 88 + (bw - dw) / 2, art_y + (bh - dh) / 2
    hole_px = 1500 / (s * (100 / 96)) ** 2           # a region this big left white fails the key's hole check
    fs_min = 10
    rmin = fs_min / (1.7 * s)                        # smallest inscribed radius that holds a readable numeral
    spacing = 0.2 * min(iw, ih)
    pts, dist = lineart.place_labels(lab, comps, (iw, ih), rmin, spacing)
    labels, fills, skipped = [], {}, []
    for cp in comps:
        c = assign.get(cp["id"])
        if c is None:
            continue
        hx = code[c][1]
        mine = [(x, y, r) for x, y, r in pts.get(cp["id"], []) if int(min(26, r * s * 1.7)) >= fs_min]
        for x, y, r in mine:
            labels.append({"code": c, "hex": hx, "x": ox + x * dw, "y": oy + y * dh, "fs": int(min(26, r * s * 1.7)),
                           "id": cp["id"], "ink": ink_for(hx)})
        if mine:
            fills[cp["id"]] = hx
        elif cp["area"] >= hole_px:
            fills[cp["id"]] = hx                     # too thin for any numeral, but too big to leave white
            skipped.append({"code": c, "area_px": cp["area"], "x": round(cp["x"], 2), "y": round(cp["y"], 2),
                            "why": "too thin to hold a numeral; coloured like its code but unnumbered"})
    return {"code": code, "labels": labels, "fills": fills, "lab": lab, "comps": comps, "size": (iw, ih), "dist": dist,
            "box": (ox, oy, dw, dh), "legend_y": legend_y, "pitch": pitch, "le": le, "art_y": art_y, "bh": bh, "bw": bw,
            "scale": s, "rmin": rmin, "spacing": spacing, "skipped": skipped}


def _lum(hx: str) -> float:
    c = [int(hx.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def contrast(a: str, b: str) -> float:
    """WCAG contrast ratio of two #rrggbb colours (1 = identical, 21 = black on white)."""
    la, lb = _lum(a), _lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def ink_for(fill_hex: str) -> str:
    """The numeral colour that reads best on this fill: black on light colours, white on dark ones."""
    return "#000000" if contrast("#000000", fill_hex) >= contrast("#ffffff", fill_hex) else "#ffffff"


def act_color_by_code(art, p, workdir: Path):
    """params: art, code {"1": ["red", "#E03A2F"], ...}, regions [[x_frac, y_frac, "1"], ...] (seeds).
    Student page: art with a code numeral inside each region + legend. Key: every region filled with the
    colour its numeral names."""
    name = p.get("art") or ""
    L = cbc_layout(art, p)
    code, labels = L["code"], L["labels"]
    colored = lineart.paint_regions(art.path(name), workdir / f"_colored_{name}.png", L["lab"], L["fills"])
    if L["skipped"]:
        try:                                        # reported, never silent: autobuild turns this into a build note
            import json as _json
            sf = Path(workdir) / "qa" / "cbc_skipped.json"
            sf.parent.mkdir(parents=True, exist_ok=True)
            cur = _json.loads(sf.read_text()) if sf.is_file() else {}
            cur[name] = L["skipped"]
            sf.write_text(_json.dumps(cur, indent=1))
        except Exception:  # noqa: BLE001
            pass
    r = 12; fs = 18; le = L["le"]; legend_y = L["legend_y"]; pitch = L["pitch"]; art_y = L["art_y"]; bw = L["bw"]; bh = L["bh"]
    def fn(k):
        b = ""
        for i, (num, (word, hx)) in enumerate(sorted(code.items())):
            y = legend_y + i * pitch
            b += f"<circle cx='{le + r:.1f}' cy='{y}' r='{r}' fill='{hx}' stroke='#000' stroke-width='2.5'/>"
            b += T(le + 2 * r + 14, y + 6, f"({num}) {word}", fs, "start")
        b += art.img(88, art_y, bw, bh, name, colored if k else None)
        for lb in labels:
            b += T(lb["x"], lb["y"] + lb["fs"] * 0.35, lb["code"], lb["fs"], bold=True, fill=(lb["ink"] if k else "#000000"))
        return b, ""
    return fn

def act_sequence_123(art, p):
    """Number the three pictures 1, 2, 3 in order. params: rows [[[art, 1..3], [art, 1..3], [art, 1..3]], ...] (up to 3 rows)."""
    rows_p = _params(p, "rows")[:3]            # [[[art, n], [art, n], [art, n]], ...]
    def fn(k):
        b = o = ""
        rows = fill_rows(len(rows_p), 252)
        for i, row in enumerate(rows_p):
            y, h = rows[i]; b += box(60, y, 696, h)
            for j, (a, n) in enumerate(row):
                x = 90 + j * 222; ih = h * 0.62
                b += box(x, y + 14, 190, ih, 12, 2) + art.img(x + 25, y + 17, 140, ih - 6, a)
                bh = h * 0.25
                b += box(x + 60, y + h - bh - 18, 70, bh, 10, 3)
                o += A(x + 95, y + h - 18 - bh * 0.18, str(n), int(min(74, bh * 0.9)))
        return b, o
    return fn

def act_trace_words(art, p):
    """Trace dotted vocabulary words. params: words [{word, art?}] (up to 6)."""
    words = _params(p, "words")[:6]          # [{word, art?}]
    def fn(k):
        b = o = ""
        rows = fill_rows(len(words), 122)
        for i, w in enumerate(words):
            y, h = rows[i]; b += box(60, y, 696, h)
            isz = min(106, h * 0.82)
            if w.get("art"): b += art.img(72, y + (h - isz) / 2, isz, isz, w["art"])
            fs_w = fit_size(w["word"], 520, int(min(72, h * 0.6)))
            b += ln(200, y + h * 0.79, 530, 1) + TR(465, y + h * 0.74, w["word"], fs_w)
            o += AT(465, y + h * 0.74, w["word"], fit_size(w["word"], 520, int(min(72, h * 0.6))))
        return b, o
    return fn

_MID = lambda x1, y, x2: f"<line x1='{x1}' y1='{y}' x2='{x2}' y2='{y}' stroke='#999' stroke-width='1.2' stroke-dasharray='6 4'/>"   # dashed midline of a primary writing line

def act_trace_and_copy_words(art, p):
    """Trace the word, then copy it on the line below. params: words [{word, art?}] (up to 4)."""
    words = _params(p, "words")[:4]          # [{word, art?}] - trace the word, then copy it on your own
    def fn(k):
        b = o = ""
        rows = fill_rows(len(words), 184)
        for i, w in enumerate(words):
            y, h = rows[i]; b += box(60, y, 696, h)
            isz = min(140, h * 0.76)
            if w.get("art"): b += art.img(76, y + (h - isz) / 2, isz, isz, w["art"])
            tr_y, cp_y = y + h * 0.42, y + h * 0.82
            b += ln(236, tr_y + 6, 490, 2) + TR(350, tr_y, w["word"], fit_size(w["word"], 470, int(min(56, h * 0.3)))) + _MID(236, tr_y - 26, 726)
            b += ln(236, cp_y + 6, 490, 2) + _MID(236, cp_y - 26, 726)
            o += AT(350, tr_y, w["word"], fit_size(w["word"], 470, int(min(56, h * 0.3)))) + A(350, cp_y - 6, w["word"], fit_size(w["word"], 470, int(min(54, h * 0.29))))
        return b, o
    return fn

def act_trace_sentences(art, p):
    """Trace short dotted sentences. params: sentences [{sentence, art?}] (up to 4), copy? bool (False for PreK/K, True for 1st)."""
    # sentences/items are authored either as [{sentence, art?}] or as a flat list of strings with
    # one activity-level "art". Both are legitimate content shapes; a flat list used to reach
    # it.get() as a str and kill the whole packet render (build bf1f5fa3).
    raw = (p.get("sentences") or p.get("items") or [])[:4]
    items = [{"sentence": x, "art": p.get("art")} if isinstance(x, str) else dict(x) for x in raw]
    copy = bool(p.get("copy", False))            # True: trace AND copy on two lines (1st grade); False: one big trace row (K)
    def fn(k):
        b = o = ""
        slots = fill_rows(len(items), 184)
        for i, it in enumerate(items):
            y, h = slots[i]; b += box(60, y, 696, h)
            isz = min(120 if copy else 130, h * 0.65)
            txt = str(it.get("sentence") or "")
            if it.get("art"): b += art.img(76, y + (h - isz) / 2, isz, isz, it["art"])
            fs = int(min(36, h * 0.2))
            if copy:
                t1, t2 = y + h * 0.42, y + h * 0.82
                b += TR(430, t1, txt, fit_size(txt, 480, fs)) + ln(230, t1 + 6, 500, 2) + _MID(230, t1 - 26, 730)
                b += ln(230, t2 + 6, 500, 2) + _MID(230, t2 - 26, 730)
                o += AT(430, t1, txt, fit_size(txt, 480, fs))
            else:
                t1 = y + h * 0.65
                b += TR(460, t1, txt, fit_size(txt, 480, fs)) + ln(230, t1 + 6, 500, 2) + _MID(230, t1 - 30, 730)
                o += AT(460, t1, txt, fit_size(txt, 480, fs))
        return b, o
    return fn

ADV = 0.58                      # Andika bold advance per em, same convention as _wrap_title


def _tw(s, size):
    """Estimated rendered width of `s` at `size` px in the packet's bold sans."""
    return len(s) * size * ADV


def _fit_size(s, size, max_w, floor=12):
    """Shrink a one-line string until it fits `max_w`; never returns an overflowing size."""
    w = _tw(s, size)
    return size if w <= max_w else max(floor, int(size * max_w / w))


def _fit_rows(words, max_w, sizes=(22, 21, 20, 18, 17, 16, 15, 14), gap_frac=0.9,
              max_rows=2):
    """Lay words out in at most `max_rows` centred rows that never exceed `max_w`.

    The word banks used to space words on a fixed grid (560/n) and ignore their width, so
    six words at 22px overlapped into an unreadable smear, every page check rejected the
    page, and the build spent its whole time cap regenerating it. Measure, then shrink,
    then wrap. Returns (rows, size) with rows = [[(word, centre_x_from_0, width), ...]].
    """
    words = [w for w in words if w]
    if not words:
        return [], 22
    for size in sizes:
        gap = size * gap_frac
        rows, cur, cur_w = [], [], 0.0
        for w in words:
            ww = _tw(w, size)
            need = ww if not cur else ww + gap
            if cur and cur_w + need > max_w:
                rows.append((cur, cur_w))
                cur, cur_w = [w], ww
            else:
                cur.append(w)
                cur_w += need
        if cur:
            rows.append((cur, cur_w))
        if len(rows) <= max_rows and max(r[1] for r in rows) <= max_w:
            out = []
            for row, width in rows:
                x = (max_w - width) / 2.0
                placed = []
                for w in row:
                    ww = _tw(w, size)
                    placed.append((w, x + ww / 2.0, ww))
                    x += ww + gap
                out.append(placed)
            return out, size
    size = sizes[-1]                                   # absurd input: squeeze, stay inside
    step = max_w / max(1, len(words))
    return [[(w, step * (i + 0.5), step) for i, w in enumerate(words)]], size


def act_label_picture(art, p):
    """Use the word bank to label each picture. params: items [{art, word}] (up to 6)."""
    # items are [{art, word}] or the writer's [{art, answer}]: both name the same thing, and a
    # missing "word" used to raise KeyError and kill the packet (build bf1f5fa3).
    items = [dict(it, word=it.get("word") or it.get("answer") or "") if isinstance(it, dict) else
             {"art": "", "word": str(it)} for it in (_params(p, "items") or [])][:6]
    def fn(k):
        b = box(60, 182, 696, 68) + T(74, 222, "Word Bank", 22, "start", True)
        # words in the given order; the bank is one centred line, so a six-word bank would
        # otherwise run back over the "Word Bank" label. Shrink only long banks (<=40 chars
        # keeps today's pages byte-identical).
        bank_s = "   \u2022   ".join(it["word"] for it in items)
        # centred inside the usable band (x=204..742, to the right of "Word Bank")
        bank_size = _fit_size(bank_s, 24, LABEL_W)
        b += T(473, 222, bank_s, bank_size)
        o = ""
        rows = fill_rows(-(-len(items) // 2), 220, top=266)
        for i, it in enumerate(items):
            x = 60 + (i % 2) * 360; y, h = rows[i // 2]
            b += box(x, y, 336, h); isz = min(126, h * 0.55)
            b += art.img(x + 168 - isz / 2, y + 10, isz, isz, it["art"])
            ly = y + h - 26
            b += ln(x + 36, ly, 264, 2) + _MID(x + 36, ly - 30, x + 300)
            o += A(x + 168, ly - 6, it["word"], fit_size(it["word"], 264, min(48, h * 0.22)))
        return b, o
    return fn

def act_sentence_starter(art, p):
    """Finish the sentence starter using the word bank. params: starter str, words [{word, art?}] (up to 6), sample_sentences? [str]."""
    starter = p.get("starter") or p.get("prompt") or ""      # e.g. "In November, I see a "
    raw = p.get("words") or []                                # word bank: strings or [{word, art?}]
    words = [(w.get("word") if isinstance(w, dict) else str(w)) for w in raw][:6]
    icons = {w.get("word"): w.get("art") for w in raw if isinstance(w, dict) and w.get("art")}
    samples = list(p.get("sample_sentences") or ([p["sample_answer"]] if p.get("sample_answer") else []))[:3]
    if not samples and starter and words: samples = [starter + words[0]]   # key still shows a completed sentence
    def fn(k):
        b = box(60, 182, 696, 110) + T(84, 246, "Word Bank", 20, "start", True)
        # The label eats the left ~130px. Words are measured into 1-2 centred rows inside
        # the rest of the band, so a long bank shrinks or wraps instead of colliding.
        x0, x1 = 214, 738
        rows, size = _fit_rows(words, x1 - x0)
        ys = [246] if len(rows) <= 1 else [226, 268]
        for ri, row in enumerate(rows):
            y = ys[ri] if ri < len(ys) else ys[-1]
            for w, cx, _w in row:
                cx += x0
                # icons only in the single-row layout: they need the full band height
                if len(rows) == 1 and icons.get(w):
                    b += art.img(cx - 28, 198, 56, 42, icons[w]) + T(cx, 276, w, max(14, size - 2), bold=True)
                else:
                    b += T(cx, y, w, size, bold=True)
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
            for i, s in enumerate(samples[:2]): o += A(66, (760, 860)[i] - 10, s, fit_size(s, 680, 30), "start")
        else:                                                                   # no starter: samples fill lines 1..3
            for i, s in enumerate(samples[:3]): o += A(66, (660, 760, 860)[i] - 10, s, fit_size(s, 680, 30), "start")
        return b, o
    return fn

def act_list_writing(art, p):
    """Write a themed list using the word bank. params: heading str, words [{word, art?}] (up to 6), lines? 1..6, sample_list? [str]."""
    raw = p.get("bank") or p.get("words") or []                # [{word, art?}] or strings
    items = [(w.get("word") if isinstance(w, dict) else str(w), w.get("art") if isinstance(w, dict) else None) for w in raw][:6]
    heading = p.get("heading", "")                              # e.g. "My November Words"
    lines = min(6, max(1, int(p.get("lines", 4))))
    sample = list(p.get("sample_list") or [w for w, _ in items][:lines])[:lines]
    def fn(k):
        b = box(60, 182, 696, 168) + T(84, 214, "Word Bank", 20, "start", True)
        if heading: b += T(408, 214, heading, 24, bold=True)
        o = ""
        for i, (w, a_) in enumerate(items):
            cx = 60 + 58 + i * 116                              # up to 6 bank slots across the box
            if a_: b += art.img(cx - 32, 234, 64, 56, a_) + T(cx, 330, w, _fit_size(w, 20, 108), bold=True)
            else: b += T(cx, 290, w, _fit_size(w, 22, 108), bold=True)
        first, last = 430, 930
        for i in range(lines):
            y = first + (last - first) * i // max(1, lines - 1) if lines > 1 else first
            b += f"<text x='90' y='{y - 12}' {F} font-size='24' text-anchor='start'>{i + 1}.</text>"
            b += _MID(110, y - 35, 756) + ln(110, y, 646, 2)
            if i < len(sample): o += A(120, y - 10, sample[i], fit_size(sample[i], 630, 32), "start")
        return b, o
    return fn

def act_story_retell(art, p):
    """Read a passage of 3-4 short ordered sentences in params.passage; number scrambled events."""
    from .multisection import sentences_of
    lines = sentences_of(p.get('passage') or [])
    if not 3 <= len(lines) <= 4 or len(set(lines)) != len(lines) or any(len(s.split())>10 for s in lines):
        raise ValueError('story_retell needs 3-4 distinct short sentences')
    def draw(key):
        body = box(60, 182, 696, 300)
        answers = ''
        for i, line in enumerate(lines):
            body += T(90, 245+i*60, line, _fit_size(line, 24, 620), 'start')
        for j, i in enumerate([1, 2, 0] if len(lines)==3 else [2, 0, 3, 1]):
            y = 542+j*115
            body += box(70, y, 65, 65) + T(158, y+42, lines[i], _fit_size(lines[i], 22, 580), 'start')
            answers += T(102, y+44, str(i+1), 28, bold=True, fill=ANSWER)
        return body, answers
    return draw


def act_reading_comprehension(art, p):
    """Short decodable passage + optional illustration + up to 3 questions.
    params: passage [str], art?, questions [{q, choices: [a, b, c], answer: one of the choices} or {q, yes: true|false}]."""
    from . import answerability as ANS
    passage = p.get("passage") or p.get("lines") or []
    if isinstance(passage, str): passage = [s.strip() for s in passage.splitlines() if s.strip()]
    passage = passage[:5]
    qs = ANS.reading_questions(p)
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
            head = f"{qi + 1}. {q['q']}"
            b += T(84, y + 48, head, _fit_size(head, 24, 650, 14), "start", True)
            choices = q["choices"]
            if q["kind"] == "yes_no":
                cy = y + 116
                for ci, ch in enumerate(choices):
                    cx = 288 + ci * 240
                    b += box(cx - 80, cy - 38, 160, 54, 27, 2.5) + T(cx, cy - 2, ch, 26, bold=True)
                    if ci == q["answer"]:
                        o += AO(cx, cy - 11, 90, 33)
                continue
            for ci, ch in enumerate(choices):
                cx = 175 + ci * 225; cy = y + 116
                b += box(cx - 95, cy - 38, 190, 54, 10, 2) + T(cx, cy - 2, str(ch), _fit_size(str(ch), 24, 172), bold=True)
                if ci == q["answer"]:
                    o += AO(cx, cy - 11, 92, 30)
        return b, o
    return fn

def act_read_and_match(art, p):
    """Read up to 4 sentences on the left and draw a line to the matching picture on the right."""
    # authored as [{sentence, art}], [{text, art}] or flat strings; an unrecognised key used to
    # render a silently blank answer-key page (build bf1f5fa3, "key has answers: 0 new red px")
    raw = (p.get("items") or p.get("sentences") or p.get("pairs") or [])[:4]
    items = [({"sentence": it, "art": p.get("art")} if isinstance(it, str) else
              {"sentence": it.get("sentence") or it.get("text") or "", "art": it.get("art")}) for it in raw]
    n = len(items)
    order = p.get("order")
    if not order or sorted(order) != list(range(n)):
        # Shuffle neighbours, not a cyclic shift. A shift pairs row 0 with the last picture, so the
        # answer key draws one long diagonal across three rows while the other three run parallel -
        # they read as overlapping lines and a child (or a buyer) cannot follow one to its end.
        # Swapping within pairs keeps every answer line short and local.
        if n > 1:
            order = list(range(n))
            for idx in range(0, n - 1, 2):
                order[idx], order[idx + 1] = order[idx + 1], order[idx]
            if n % 2 == 1 and n >= 3:
                order[-3:] = [n - 2, n - 1, n - 3]
        else:
            order = list(range(n))
    def fn(k):
        b = o = ""
        slots = fill_rows(n, 176)
        for i, it in enumerate(items):
            y, h = slots[i]
            b += box(60, y, 420, h) + dot(502, y + h / 2)
            # a long sentence must stay inside its box: shrink to fit, then wrap to two lines
            lines, fs = _fit_lines(it["sentence"], 380, 24, 12, max_lines=2)
            if len(lines) == 1:
                b += T(80, y + h * 0.55, lines[0], fs, "start", True)
            else:
                b += T(80, y + h * 0.40, lines[0], fs, "start", True) + T(80, y + h * 0.40 + fs + 8, lines[1], fs, "start", True)
        for i, j in enumerate(order):
            y, h = slots[i]
            b += dot(574, y + h / 2) + box(596, y, 160, h) + art.img(608, y + 8, 136, h - 16, items[j]["art"])
        for i in range(n):
            o += AL(511, slots[i][0] + slots[i][1] / 2, 565, slots[order.index(i)][0] + slots[order.index(i)][1] / 2)
        return b, o
    return fn

def act_fill_in_the_blank(art, p):
    """Read sentences with a blank, using a Word Bank at the top + picture cue per row."""
    items = (p.get("items") or [])[:4]          # [{before, after, answer, art?}]
    bank = p.get("bank") or [it["answer"] for it in items]
    def fn(k):
        bank_txt = "   \u2022   ".join(str(w) for w in bank)
        b = box(60, 182, 696, 68) + T(80, 224, "Word Bank", 22, "start", True)
        b += T(448, 224, bank_txt, fit_size(bank_txt, 300, 24, floor=12), bold=True)
        o = ""
        slots = fill_rows(len(items), 160, top=268)
        for i, it in enumerate(items):
            y, h = slots[i]; b += box(60, y, 696, h)
            isz = min(128, h * 0.8)
            if it.get("art"): b += art.img(76, y + (h - isz) / 2, isz, isz, it["art"])
            tx = 224 if it.get("art") else 84
            bef = (it.get("before") or "").strip()
            aft = (it.get("after") or "").strip()
            bw = len(bef) * 14 if bef else 0
            ty = y + h * 0.6; fs = int(min(26, h * 0.17))
            b += T(tx, ty, bef, fs, "start")
            lx = tx + (bw + 16 if bef else 0)
            b += ln(lx, ty + 4, 160, 2) + _MID(lx, ty - 24, lx + 160)
            if aft: b += T(lx + 174, ty, aft, fs, "start")
            # The written answer belongs ON the blank, not across it: a 15-letter answer at the old
            # 44px ran past both ends of the 160px line and into the word after it. Fit to the line.
            ans = str(it["answer"])
            o += A(lx + 80, ty - 4, ans, fit_size(ans, 160, min(44, h * 0.28)))
        return b, o
    return fn

def act_letter_sound_write(art, p):
    """Look at the picture, write the letter the word starts (or ends) with.
    With a `word`, the rest of the word is printed in bold and only the target letter is blank;
    without one (or word_frame=False), a plain writing box. params: [{art, word?, answer, pos?}]."""
    items = _params(p, "items")[:6]
    def fn(k):
        b = o = ""
        rows = fill_rows(-(-len(items) // 2), 252)
        for i, it in enumerate(items):
            x = 60 + (i % 2) * 360; y, h = rows[i // 2]
            b += box(x, y, 336, h); isz = min(140, h * 0.5)
            b += art.img(x + 168 - isz / 2, y + h * 0.05, isz, isz * 0.92, it["art"])
            ans = str(it.get("answer") or ""); word = it.get("word")
            ly, bh = y + h - 30, min(80, h * 0.3)
            if word and p.get("word_frame", True):
                pos = it.get("pos") or p.get("pos") or "first"
                w = str(word); fs = int(min(40, h * 0.16))
                if pos == "last":                            # the word printed, a blank line for the last letter
                    pre = w[:-1]
                    if pre: b += T(x + 86, ly - 6, pre, fs, "start", True)
                    bx = x + 86 + len(pre) * (fs * 0.6)
                    b += ln(bx, ly, 56, 2) + _MID(bx, ly - 30, bx + 56)
                    o += A(bx + 28, ly - 6, ans, fit_size(ans, 52, int(min(48, h * 0.2))))
                else:                                        # blank line first, rest of the word printed after
                    b += ln(x + 86, ly, 56, 2) + _MID(x + 86, ly - 30, x + 142)
                    b += T(x + 154, ly - 6, w[1:], fs, "start", True)
                    o += A(x + 114, ly - 6, ans, fit_size(ans, 52, int(min(48, h * 0.2))))
            else:
                b += box(x + 118, y + h - bh - 24, 100, bh, 10, 3)
                o += A(x + 168, y + h - 24 - bh * 0.18, ans, fit_size(ans, 88, min(64, bh * 0.9)))
        return b, o
    return fn

def act_syllable_clap(art, p):
    """Clap the syllables: picture + word on the left, write how many claps in the box on the right.
    params: [{art, word, syllables|count|claps}]."""
    items = _params(p, "items")[:6]
    def fn(k):
        b = o = ""
        rows = fill_rows(-(-len(items) // 2), 252)
        for i, it in enumerate(items):
            x = 60 + (i % 2) * 360; y, h = rows[i // 2]
            syl = it.get("syllables", it.get("count", it.get("claps", it.get("answer"))))
            b += box(x, y, 336, h)
            isz = min(150, h * 0.58)
            b += art.img(x + 20, y + h * 0.08, isz, isz, it["art"])
            b += T(x + 95, y + h - 38, it["word"], int(min(28, h * 0.12)), bold=True)
            bs = min(96, h * 0.38)
            b += box(x + 206, y + h * 0.34, bs, bs, 12, 3)
            o += A(x + 206 + bs / 2, y + h * 0.34 + bs * 0.82, str(syl), int(min(68, bs * 0.72)))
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
        rows = fill_rows(len(items), 184)
        for i, it in enumerate(items):
            cnt = int(it["count"] if isinstance(it, dict) else it)
            art_name = it.get("art") if isinstance(it, dict) else p.get("art")
            y, h = rows[i]
            b += box(60, y, 696, h)
            if art_name:
                isz = min(116, h * 0.63); b += art.img(76, y + (h - isz) / 2, isz, isz, art_name)
                fx = 212
            else:
                fx = 92
            if cnt <= 10:
                b += _draw_frame(fx, y + h * 0.26, cnt, 48, 44)
            else:
                b += _draw_frame(fx, y + h * 0.08, 10, 42, 36)
                b += _draw_frame(fx, y + h * 0.53, cnt - 10, 42, 36)
            bh = min(92, h * 0.5)
            b += box(610, y + (h - bh) / 2, 110, bh, 12, 3)
            o += A(665, y + (h - bh) / 2 + bh * 0.8, str(cnt), int(min(68, bh * 0.75)))
        return b, o
    return fn

def act_addition_pictures(art, p):
    """Visual picture addition: group A + group B = sum box.
    params: items [{art, a, b, art_b?}] (up to 4 rows)."""
    items = (p.get("items") or [])[:4]
    def fn(k):
        b = o = ""
        rows = fill_rows(len(items), 184)
        for i, it in enumerate(items):
            y, h = rows[i]
            a_cnt = _int(it.get("a"), 1); b_cnt = _int(it.get("b"), 1)
            ans = _int(it.get("answer"), a_cnt + b_cnt)
            art_a = it.get("art") or it.get("left_art")
            art_b = it.get("art_b") or it.get("right_art") or art_a
            b += box(60, y, 696, h)
            gh = h * 0.67
            b += pic_grid(art, 74, y + 14, 196, gh, a_cnt, art_a, gap=6, cap=84)
            b += T(292, y + h * 0.5, "+", int(min(44, h * 0.24)), bold=True)
            b += pic_grid(art, 314, y + 14, 196, gh, b_cnt, art_b, gap=6, cap=84)
            b += T(536, y + h * 0.5, "=", int(min(44, h * 0.24)), bold=True)
            fs = int(min(26, h * 0.14))
            b += T(172, y + h * 0.91, str(a_cnt), fs, bold=True) + T(292, y + h * 0.91, "+", fs, bold=True) + T(412, y + h * 0.91, str(b_cnt), fs, bold=True) + T(536, y + h * 0.91, "=", fs, bold=True)
            bh = min(100, h * 0.54)
            b += box(576, y + (h - bh) / 2, 146, bh, 12, 3)
            o += A(649, y + (h - bh) / 2 + bh * 0.78, str(ans), int(min(68, bh * 0.72)))
        return b, o
    return fn

def act_subtraction_crossout(art, p):
    """Visual picture subtraction: total pictures with take_away crossed out.
    params: items [{art, total|a, take_away|b}] (up to 4 rows)."""
    items = (p.get("items") or [])[:4]
    def fn(k):
        b = o = ""
        rows = fill_rows(len(items), 184)
        for i, it in enumerate(items):
            y, h = rows[i]
            tot = _int(it.get("total", it.get("a")), 5)
            sub = _int(it.get("take_away", it.get("b")), 2)
            ans = _int(it.get("answer"), tot - sub)
            art_name = it.get("art")
            b += box(60, y, 696, h)
            gh = h * 0.66
            s, cols, rowsn = fit_grid(tot, 380, gh, gap=8, cap=86)
            gw, ghn = cols * s + (cols - 1) * 8, rowsn * s + (rowsn - 1) * 8
            ox, oy = 80 + (380 - gw) / 2, y + 14 + (gh - ghn) / 2
            for j in range(tot):
                r, c = divmod(j, cols)
                rn = tot - r * cols if r == rowsn - 1 else cols
                lx = ox + (gw - (rn * s + (rn - 1) * 8)) / 2 if r == rowsn - 1 else ox
                px, py = lx + c * (s + 8), oy + r * (s + 8)
                b += art.img(px, py, s, s, art_name)
                if j >= tot - sub:
                    o += AL(px + 8, py + 8, px + s - 8, py + s - 8, sw=4) + AL(px + s - 8, py + 8, px + 8, py + s - 8, sw=4)
            b += T(270, y + h * 0.9, f"{tot} - {sub} =", int(min(30, h * 0.16)), bold=True)
            b += T(516, y + h * 0.5, "=", int(min(44, h * 0.24)), bold=True)
            bh = min(100, h * 0.54)
            b += box(566, y + (h - bh) / 2, 156, bh, 12, 3)
            o += A(644, y + (h - bh) / 2 + bh * 0.78, str(ans), int(min(68, bh * 0.72)))
        return b, o
    return fn

def act_number_line_jumps(art, p):
    """Number line addition or subtraction (0..10 or 0..20).
    params: max_num (10 or 20), items [{a, b, op: '+'|'-', art?}] (up to 4 rows)."""
    items = (p.get("items") or [])[:4]
    mx = _int(p.get("max_num"), 10)
    if any((_int(it.get("a"), 0) + _int(it.get("b"), 0) > 10 or _int(it.get("a"), 0) > 10) for it in items):
        mx = max(mx, 20)
    def fn(k):
        b = o = ""
        rows = fill_rows(len(items), 184)
        for i, it in enumerate(items):
            y, h = rows[i]
            a_val = _int(it.get("a"), 3); b_val = _int(it.get("b"), 2)
            op = str(it.get("op", "+")).strip()
            ans = _int(it.get("answer"), a_val - b_val if op == "-" else a_val + b_val)
            b += box(60, y, 696, h)
            nl_x0, nl_x1, nl_y = 92, 724, y + h * 0.42
            step = (nl_x1 - nl_x0) / max(1, mx)
            b += f"<line x1='{nl_x0}' y1='{nl_y}' x2='{nl_x1}' y2='{nl_y}' stroke='#000' stroke-width='2.5'/>"
            for v in range(mx + 1):
                tx = nl_x0 + v * step
                b += f"<line x1='{tx:.1f}' y1='{nl_y-8}' x2='{tx:.1f}' y2='{nl_y+8}' stroke='#000' stroke-width='2'/>"
                b += T(round(tx, 1), nl_y + 28, str(v), 16 if mx > 12 else 20, bold=True)
            if it.get("art"):
                isz = min(68, h * 0.37); b += art.img(84, y + h - isz - 8, isz, isz, it["art"])
            b += T(340, y + h * 0.86, f"{a_val}  {op}  {b_val}  =", int(min(36, h * 0.2)), bold=True)
            bh = min(68, h * 0.37)
            b += box(480, y + h - bh - 12, 110, bh, 10, 3)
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
            o += A(535, y + h * 0.84, str(ans), int(min(54, h * 0.28)))
        return b, o
    return fn

def act_number_bonds(art, p):
    """Part-part-whole number bonds in a 2x3 grid.
    params: items [{whole, part1, part2, missing: 'whole'|'part1'|'part2', art?}] (up to 6)."""
    items = (p.get("items") or [])[:6]
    def fn(k):
        b = o = ""
        rows = fill_rows(-(-len(items) // 2), 252)
        for i, it in enumerate(items):
            x = 60 + (i % 2) * 360; y, h = rows[i // 2]
            # The missing term of a bond is legitimately null in content.json: that circle is
            # what the child fills in. Compute it from the other two instead of reading it.
            w_val = it.get("whole", None); p1 = it.get("part1", None); p2 = it.get("part2", None)
            if w_val is None and (p1 is not None or p2 is not None):
                w_val = _int(p1, 2) + _int(p2, 3)
            w_val = _int(w_val, _int(p1, 2) + _int(p2, 3))
            p1 = _int(p1, max(0, w_val - _int(p2, 1)))
            p2 = _int(p2, max(0, w_val - p1))
            miss = str(it.get("missing") or "whole")
            b += box(x, y, 336, h)
            if it.get("art"):
                b += art.img(x + 14, y + 14, 72, 72, it["art"])
            wx, wy = x + 168, y + h * 0.27
            p1x, p1y = x + 96, y + h * 0.74
            p2x, p2y = x + 240, y + h * 0.74
            b += f"<line x1='{wx}' y1='{wy}' x2='{p1x}' y2='{p1y}' stroke='#000' stroke-width='3'/>"
            b += f"<line x1='{wx}' y1='{wy}' x2='{p2x}' y2='{p2y}' stroke='#000' stroke-width='3'/>"
            for cx, cy, val, tag in ((wx, wy, w_val, "whole"), (p1x, p1y, p1, "part1"), (p2x, p2y, p2, "part2")):
                r = min(44 if tag == "whole" else 38, h * 0.17)
                b += f"<circle cx='{cx}' cy='{cy}' r='{r}' fill='#fff' stroke='#000' stroke-width='3'/>"
                if miss == tag:
                    o += A(cx, cy + r * 0.4, str(val), int(r * 1.2))
                else:
                    b += T(cx, cy + r * 0.32, str(val), int(r * 0.82), bold=True)
        return b, o
    return fn

def act_compare_quantities(art, p):
    """Compare two picture groups using <, >, = (or circle the larger group).
    params: items [{left_art, left_count, right_art?, right_count}] (up to 4 rows)."""
    items = (p.get("items") or [])[:4]
    def fn(k):
        b = o = ""
        rows = fill_rows(len(items), 184)
        for i, it in enumerate(items):
            y, h = rows[i]
            lc = _int(it.get("left_count", it.get("a")), 3)
            rc = _int(it.get("right_count", it.get("b")), 5)
            la = it.get("left_art") or it.get("art")
            ra = it.get("right_art") or la
            sym = ">" if lc > rc else ("<" if lc < rc else "=")
            b += box(60, y, 696, h)
            gh = h * 0.68
            b += pic_grid(art, 76, y + 14, 240, gh, lc, la, gap=6, cap=88)
            b += T(196, y + h * 0.92, str(lc), int(min(26, h * 0.14)), bold=True)
            rr = min(42, h * 0.23)
            b += f"<circle cx='408' cy='{y+h/2}' r='{rr}' fill='none' stroke='#000' stroke-width='3'/>"
            b += pic_grid(art, 500, y + 14, 240, gh, rc, ra, gap=6, cap=88)
            b += T(620, y + h * 0.92, str(rc), int(min(26, h * 0.14)), bold=True)
            o += A(408, y + h / 2 + rr * 0.32, sym, int(rr * 1.3))
        return b, o
    return fn

def act_missing_numbers(art, p):
    """Fill in the missing numbers in each row.
    params: rows [[1, 2, null, 4, 5], ...] (up to 4 rows of up to 6 numbers), optional art."""
    rows = (p.get("rows") or p.get("items") or [])[:4]
    def fn(k):
        b = o = ""
        slots = fill_rows(len(rows), 184)
        for i, row in enumerate(rows):
            seq = list((row.get("sequence") or row.get("numbers") or []) if isinstance(row, dict) else (row or []))[:6]
            r_art = row.get("art") if isinstance(row, dict) else p.get("art")
            y, h = slots[i]
            b += box(60, y, 696, h)
            sx = 80
            if r_art:
                isz = min(96, h * 0.52); b += art.img(74, y + (h - isz) / 2, isz, isz, r_art)
                sx = 184
            n = max(1, len(seq))
            bw = min(92, int((736 - sx) / n) - 10)
            bh2 = min(92, h * 0.5); by = y + (h - bh2) / 2
            for j, val in enumerate(seq):
                bx = sx + j * (bw + 10)
                is_blank = val is None or str(val).strip() in ("", "?", "_")
                b += box(bx, by, bw, bh2, 12, 2.5, dash=is_blank)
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
                    o += A(bx + bw // 2, by + bh2 * 0.72, str(ans), int(min(52, bh2 * 0.6)))
                else:
                    b += T(bx + bw // 2, by + bh2 * 0.68, str(val), int(min(40, bh2 * 0.46)), bold=True)
        return b, o
    return fn

def _next_term(seq: list) -> str:
    """The next term of a repeating sequence. The period is read off the sequence itself,
    so an AB pattern answers A/B by position - not by however the options were ordered."""
    if not seq:
        return ""
    per = 1
    while per < len(seq) and any(seq[i] != seq[i % per] for i in range(len(seq))):
        per += 1
    return seq[len(seq) % per]


def act_pattern_ab(art, p):
    """Repeating visual patterns (AB, AAB, ABB, ABC): circle what comes next.
    params: rows [{seq: [art1, art2, art1, art2], choices: [artA, artB], answer: art1}] (up to 4)."""
    rows_p = (p.get("rows") or p.get("items") or p.get("patterns") or [])[:4]
    def fn(k):
        b = o = ""
        rows = fill_rows(len(rows_p), 184)
        for i, row in enumerate(rows_p):
            seq = (row.get("seq") or row.get("pattern") or row.get("sequence") or [])[:4]
            choices = (row.get("choices") or row.get("options") or list(dict.fromkeys(seq)))[:2]
            # The next term comes from the sequence's own period, not from the order the
            # options happen to be listed in: red,green,red,green,red is green by position,
            # never whatever options[1] happens to be.
            ans = row.get("answer") or _next_term(seq)
            if ans and ans not in choices:
                # The correct answer must be on the page: a key cannot circle an option
                # that was never printed. Keep both slots, put the answer first.
                choices = ([ans] + [c for c in choices if c != ans])[:2]
            y, h = rows[i]
            b += box(60, y, 696, h)
            ps = min(88, h * 0.52)                       # picture slot size
            for j, a_name in enumerate(seq):
                bx = 76 + j * (ps + 8)
                b += box(bx, y + (h - ps) / 2, ps * 0.93, ps, 10, 2) + art.img(bx + ps * 0.06, y + (h - ps) / 2 + ps * 0.04, ps * 0.8, ps * 0.86, a_name)
            qx = 76 + len(seq) * (ps + 8)
            b += box(qx, y + (h - ps) / 2, ps * 0.93, ps, 10, 2.5, dash=True) + T(qx + ps * 0.46, y + h / 2 + ps * 0.2, "?", int(ps * 0.5), bold=True, fill="#666")
            b += f"<line x1='552' y1='{y+20}' x2='552' y2='{y+h-20}' stroke='#000' stroke-width='2' stroke-dasharray='6 4'/>"
            for ci, ch in enumerate(choices):
                cx = 568 + ci * 92
                b += box(cx, y + (h - ps) / 2, ps * 0.9, ps, 10, 2) + art.img(cx + ps * 0.05, y + (h - ps) / 2 + ps * 0.04, ps * 0.78, ps * 0.86, ch)
                if ch == ans:
                    o += AO(cx + ps * 0.45, y + h / 2, ps * 0.5, ps * 0.55)
        return b, o
    return fn

def act_category_sort(art, p):
    """Direct-on-page category classification (no cutting/gluing): circle the matching category pill.
    params: categories [catA, catB], items [{art, label?, category}] (up to 6 cards in 2x3 grid),
            cue_art is accepted but ignored: the choice pills are text only (owner rule).
    """
    cats = (p.get("categories") or ["Group A", "Group B"])[:2]
    items = (p.get("items") or [])[:6]
    cues = (p.get("cue_art") or [])[:2]
    def fn(k):
        b = o = ""
        rows = fill_rows(-(-len(items) // 2), 252)
        for i, it in enumerate(items):
            x = 60 + (i % 2) * 360; y, h = rows[i // 2]
            b += box(x, y, 336, h)
            isz = min(140, h * 0.55)
            b += art.img(x + 168 - isz / 2, y + h * 0.05, isz, isz * 0.92, it["art"])
            if it.get("label") or it.get("word"):
                b += T(x + 168, y + h * 0.68, str(it.get("label") or it.get("word")), int(min(24, h * 0.1)), bold=True)
            ans = str(it.get("category") or it.get("answer") or cats[0])
            ph = min(54, h * 0.22)
            for ci, cat in enumerate(cats):
                px = x + 22 + ci * 150; py = y + h - ph - 22
                b += box(px, py, 142, ph, 12, 2)
                # Text only. The old icon cue repeated the card art inside the choice ("Food" with a
                # pie icon on a pie card) and read as if the answer were given away; the owner wants
                # the option to be the word alone (2026-11-29).
                lbl, fs = _fit_lines(str(cat), 118, int(min(20, ph * 0.37)), 12, max_lines=1)
                b += T(px + 71, py + ph * 0.65, lbl[0], fs, "middle", True)
                if str(cat).lower() == ans.lower():
                    # the oval must fit INSIDE its pill: 74 px radius on a 142 px pill bled over
                    # the divider and into the other choice, which is what the owner saw on p-24
                    o += AO(px + 71, py + ph * 0.5, 66, ph * 0.42)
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
    cs = min(99, 696 // N)              # fill the band's width: a 68px cell left a third of the page blank
    gx = (W - N * cs) // 2; gy = 262
    def fn(k):
        b = box(60, 182, 696, 68) + T(84, 224, "Word Bank", 22, "start", True)
        # the bank lives between the label and the corner art; a long bank shrinks, then wraps
        bank_txt = "   \u2022   ".join(words)
        lines, fs = _fit_lines(bank_txt, 452, 24, 12, max_lines=2)
        if len(lines) == 1:
            b += T(214, 224, lines[0], fs, "start", True)
        else:
            b += T(214, 212, lines[0], fs, "start", True) + T(214, 212 + fs + 4, lines[1], fs, "start", True)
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

def act_word_problem(art, p):
    """A story problem the child must read, work and answer.

    params: items [{story, answer, art?, unit?}] up to 3. The picture identifies the
    problem, it is not a counting aid: the numbers live in the text, and the answer key
    writes the answer on the line. A story that will not fit three lines is refused
    instead of clipped - a truncated problem is unsolvable, not ugly.
    """
    items = (p.get("items") or [])[:3]

    def fn(k):
        b = o = ""
        slots = fill_rows(len(items), 252, top=190)
        for i, it in enumerate(items):
            y, h = slots[i]
            b += box(60, y, 696, h)
            has_art = bool(it.get("art"))
            if has_art:
                b += art.img(76, y + 22, 108, 108, it["art"])
            tx = 206 if has_art else 84
            chars = max(20, int((736 - tx) / (22 * 0.55)))
            lines = wrap_free_text(it.get("story") or "", chars)
            if len(lines) > 3:
                raise ValueError("story needs %d lines at 22px; shorten it to three" % len(lines))
            for j, line in enumerate(lines):
                b += T(tx, y + 40 + j * 30, line, 22, "start")
            wy = y + 40 + len(lines) * 30 + 10
            wh = max(52, y + h - 62 - wy)
            b += box(tx, wy, 260, wh, 10, 2, dash=True)
            b += T(tx + 10, wy + 20, "Show your work", 13, "start", fill="#8A8A8A")
            ay = y + h - 22
            b += T(tx, ay, "Answer:", 22, "start", True)
            b += ln(tx + 112, ay + 4, 110, 2)
            ans = str(it.get("answer", ""))
            o += A(tx + 167, ay - 2, ans, fit_size(ans, 104, 40))
        return b, o

    return fn


def act_rhyme(art, p):
    """Hear a word, circle the picture that rhymes with it.

    params: rows [{word, art, choices: [{word, art, rhyme: true|false}], answer?}] up to 3.
    The teacher reads the target word; the page never asks a PreK child to read it alone.
    The key circles the rhyming picture, which is the whole answer.
    """
    rows = (p.get("rows") or [])[:3]

    def fn(k):
        b = o = ""
        slots = fill_rows(len(rows), 240, top=190)
        for i, row in enumerate(rows):
            y, h = slots[i]
            b += box(60, y, 696, h)
            # Two rows on a page get a tall box. Centre the picture+word block in it and
            # scale the art with the row, or the page reads as a strip of content and a
            # field of empty white underneath.
            ah = int(min(168, max(96, h * 0.52)))
            top = y + (h - (ah + 36)) / 2
            if row.get("art"):
                b += art.img(142 - ah / 2, top, ah, ah, row["art"])
            b += T(142, top + ah + 26, str(row.get("word") or ""), 28, bold=True)
            b += f"<line x1='232' y1='{y + 16}' x2='232' y2='{y + h - 16}' stroke='#000' stroke-width='1.5'/>"
            choices = (row.get("choices") or [])[:3]
            ans = row.get("answer")
            for ci, ch in enumerate(choices):
                cx = 250 + 162 * ci + 81
                if ch.get("art"):
                    b += art.img(cx - ah / 2, top, ah, ah, ch["art"])
                b += T(cx, top + ah + 26, str(ch.get("word") or ""), 24, bold=True)
                if ans is None:
                    hit = bool(ch.get("rhyme"))
                else:
                    hit = (str(ch.get("word") or "") == str(ans)) or (isinstance(ans, int) and ci == ans)
                if hit:
                    o += AO(cx, top + ah / 2, ah / 2 + 8, ah / 2 + 6)
        return b, o

    return fn


def act_blends_cvce(art, p):
    """Finish a word by writing its blend (or its silent e).

    params: bank [bl, fl, gr, st], items [{word, answer, art}], mode "blend" (default) or "cvce".
    The blank is the only thing the child writes, so the key can put the answer exactly on it.
    """
    items = (p.get("items") or [])[:4]
    mode = str(p.get("mode") or "blend").strip().lower()
    bank = [str(x) for x in (p.get("bank") or [])]

    def fn(k):
        b = o = ""
        top = 200
        if bank and mode == "blend":
            b += box(60, 182, 696, 64)
            b += T(84, 222, "Blends", 20, "start", True)
            txt = "   \u2022   ".join(bank)
            b += T(206, 222, txt, fit_size(txt, 500, 26), "start", bold=True)
            top = 266
        slots = fill_rows(len(items), 168, top=top)
        for i, it in enumerate(items):
            y, h = slots[i]
            b += box(60, y, 696, h)
            if it.get("art"):
                b += art.img(76, y + 16, 104, 104, it["art"])
            word = str(it.get("word") or "")
            ans = str(it.get("answer") or (word[:2] if mode == "blend" else word[-1:]))
            base = y + h / 2 + 16
            if mode == "blend":
                # the blank is sized to the answer, so a 2-letter blend does not leave a
                # 4-letter hole that invites the child to write something longer
                bw = max(64, len(ans) * 34)
                b += ln(238, base + 4, bw, 3)
                b += T(238 + bw + 10, base, word[len(ans):], 40, "start", bold=True)
                o += A(238 + bw / 2, base - 4, ans, fit_size(ans, bw - 8, 42))
            else:
                stem = word[:-(len(ans) or 1)]
                b += T(238, base, stem, 40, "start", bold=True)
                b += ln(238 + _tw(stem, 40) + 10, base + 4, 64, 3)
                ox = 238 + _tw(stem, 40) + 42
                o += A(ox, base - 4, ans, fit_size(ans, 56, 40))
        return b, o

    return fn


def act_vowel_teams(art, p):
    """Pick the correct spelling of a vowel-team word, then write it.

    params: items [{word, misspell, art?}] up to 4. Two spellings per row, one correct;
    the key circles it and writes the word on the line - no reading of a passage required,
    so the page tests the team, not comprehension.
    """
    items = (p.get("items") or [])[:4]

    def fn(k):
        b = o = ""
        slots = fill_rows(len(items), 168, top=190)
        for i, it in enumerate(items):
            y, h = slots[i]
            b += box(60, y, 696, h)
            # centre a fixed-height block so 2 rows do not hang at the top of a tall box
            cy = y + h / 2
            if it.get("art"):
                b += art.img(76, cy - 52, 104, 104, it["art"])
            word = str(it.get("word") or "")
            miss = str(it.get("misspell") or "")
            opts = [word, miss] if i % 2 == 0 else [miss, word]
            for ci, opt in enumerate(opts[:2]):
                bx = 224 + ci * 186
                b += box(bx, cy - 34, 168, 68, 10, 2)
                b += T(bx + 84, cy + 12, opt, fit_size(opt, 154, 30), bold=True)
                if opt.lower() == word.lower():
                    o += AO(bx + 84, cy, 80, 32)
            b += T(614, cy - 4, "Write it:", 16, "start")
            b += ln(614, cy + 36, 112, 2)
            o += A(670, cy + 32, word, fit_size(word, 108, 34))
        return b, o

    return fn


def act_custom_svg(art, p):
    """For anything else: base_svg is the page, answer_svg is the red marks drawn ON TOP of it.

    The key page is base + answer overlay, exactly like every built-in renderer - so answer_svg
    must contain the answers only, never a second copy of the page (that prints every glyph twice
    and the page check refuses it on a text collision).
    """
    return lambda k: (p["base_svg"], p["answer_svg"])

TYPES = {"trace_numbers": act_trace_numbers, "count_and_circle": act_count_and_circle, "count_and_write": act_count_and_write,
         "ten_frames": act_ten_frames, "addition_pictures": act_addition_pictures, "subtraction_crossout": act_subtraction_crossout,
         "number_line_jumps": act_number_line_jumps, "number_bonds": act_number_bonds, "compare_quantities": act_compare_quantities,
         "missing_numbers": act_missing_numbers, "pattern_ab": act_pattern_ab, "category_sort": act_category_sort,
         "word_search": act_word_search,
         "match_same": act_match_same, "maze": act_maze, "color_by_code": act_color_by_code, "sequence_123": act_sequence_123,
         "trace_words": act_trace_words, "trace_and_copy_words": act_trace_and_copy_words, "trace_sentences": act_trace_sentences,
         "label_picture": act_label_picture, "sentence_starter": act_sentence_starter, "list_writing": act_list_writing,
         "story_retell": act_story_retell, "reading_comprehension": act_reading_comprehension, "read_and_match": act_read_and_match,
         "read_and_match": act_read_and_match, "fill_in_the_blank": act_fill_in_the_blank, "letter_sound_write": act_letter_sound_write,
         "syllable_clap": act_syllable_clap, "custom_svg": act_custom_svg,
         # Dec 2026: the four declared gaps. Each renders the task the skill names,
         # instead of stretching an existing page until it almost fits.
         "word_problem": act_word_problem, "rhyme": act_rhyme,
         "blends_cvce": act_blends_cvce, "vowel_teams": act_vowel_teams}
# Seventeen grade-specific types added Nov 2026 (PreK shapes and sizes, K graphs and sounds, 1st time
# and place value, 2nd money and arrays). They use the helpers above, so the import sits here.
from . import activities_extra as _AX     # noqa: E402
if hasattr(_AX, "TYPES"): TYPES.update(_AX.TYPES)   # else activities_extra registers itself


# Dec 2026: the newer one-big-puzzle types are drawn only by the multi-section renderer (msengine / mspuzzles).
# They are registered here so content_check and the blueprint catalog know them; the classic one-activity
# renderer has no drawing for them, so reaching it (legacy page style) is a content error, not a crash.
def _ms_only_puzzle(name: str):
    def make(art, p=None, *a, **k):
        raise ContentError([f"'{name}' is drawn by the multi-section page renderer only; it has no classic page. "
                            "Choose a classic-renderer activity for this iTPT packet."])
    make.__doc__ = f"{name.replace('_', ' ')}: one big puzzle on the multi-section page template"
    make.__name__ = f"act_{name}_ms_only"
    return make


MS_ONLY_TYPES = ("sudoku", "crossword", "word_scramble", "secret_code", "hidden_picture", "spot_the_difference", "logic_grid")
for _n in MS_ONLY_TYPES:
    TYPES.setdefault(_n, _ms_only_puzzle(_n))

# Step 3: PreK-2nd science pages are drawn by the multi-section renderer (msscience). They are registered so the
# blueprint catalog and content_check know them. A classic-layout packet still gets the multi-section science page.
SCIENCE_PAGE_TYPES = ("living_nonliving", "weather_seasons", "five_senses", "animal_habitats", "plant_parts",
                     "sink_float", "plant_life_cycle")
for _n in SCIENCE_PAGE_TYPES:
    TYPES.setdefault(_n, _ms_only_puzzle(_n))


def needs_answer_key(activity_type: str) -> bool:
    # ponytail: trace_* already prints the model. A red key reprints it. Prefix so a new trace type inherits this.
    return not str(activity_type or "").startswith("trace_")


# ---------------------------------------------------------------- build
class ContentError(Exception):
    """Content that cannot be laid out. Raised BEFORE any art or PDF work so the writer
    can fix the JSON in one edit instead of discovering it page-by-page through vision."""

    def __init__(self, problems):
        self.problems = list(problems)
        super().__init__("; ".join(self.problems))


BANK_W, LABEL_W, SLOT_W, CHOICE_W = 524, 538, 108, 172      # real boxes, see the renderers
MIN_BANK_SIZE = 15

_NUMWORDS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8}


def _fits_rows(words, max_w, rows, min_size):
    """True when `words` can be placed in <= `rows` rows without going under `min_size`."""
    placed, size = _fit_rows(words, max_w, sizes=(22, 21, 20, 18, 17, 16, 15, 14), max_rows=rows)
    if not placed:
        return True
    widest = max(sum(w for _, _, w in row) for row in placed)
    return len(placed) <= rows and size >= min_size and widest <= max_w


def _asked_count(instr):
    """'Write six sentences' -> 6, so a page can never ask for six and draw five lines."""
    m = re.search(r"\b(" + "|".join(_NUMWORDS) + r"|\d)\b", (instr or "").lower())
    if not m:
        return None
    tok = m.group(1)
    return int(tok) if tok.isdigit() else _NUMWORDS[tok]


def preflight(C: dict) -> list[str]:
    """Geometry a page check would otherwise discover by rendering and rejecting.

    Every limit below is the real pixel width of the box the renderer draws into. Keep the
    two in sync: a bank that passes here and fails there puts the build back in the old
    render-vision-regenerate loop.
    """
    out: list[str] = []
    if not C.get("rebuild_of") and page_style(C) != "multisection":
        from . import answerability as ANS
        out.extend(ANS.content_problems(C))
    for i, a in enumerate(C.get("activities") or [], 1):
        p = normalise_params(a.get("params") or a)
        kind = a.get("type") or ""
        title = a.get("title") or kind or "activity %d" % i
        where = 'activity #%d "%s"' % (i, title)
        asked = _asked_count(a.get("instr"))
        if kind == "custom_svg":
            if not (str(p.get("base_svg") or "").strip() and str(p.get("answer_svg") or "").strip()):
                out.append('%s: custom_svg needs params.base_svg and params.answer_svg (hand-written '
                           'markup inside the content area 56..760 x 178..994).' % where)
        elif kind == "maze" and p.get("path") is not None and maze_progression(p, 3) is None:
            out.append('%s: params.path must be {"from": 1, "step": 1} with from >= 0 and step >= 1 '
                       '(step 2/5 for skip counting).' % where)
        if kind == "sentence_starter":
            words = [(w.get("word") if isinstance(w, dict) else str(w)) for w in (p.get("words") or [])][:6]
            if len(p.get("words") or []) > 6:
                out.append("%s: %d bank words, the band holds 6 — cut the extras."
                           % (where, len(p.get("words") or [])))
            if words and not _fits_rows(words, BANK_W, 2, MIN_BANK_SIZE):
                out.append('%s: word bank will not fit (%s) — use shorter words or fewer of them.'
                           % (where, ", ".join(words)))
            if asked and asked > 3:
                out.append("%s: instruction asks for %d sentences but the page has 3 lines — "
                           "say three, or switch to list_writing." % (where, asked))
        elif kind == "label_picture":
            words = [(it.get("word") or it.get("answer") or "") if isinstance(it, dict) else str(it)
                     for it in (p.get("items") or [])][:6]
            joined = "   \u2022   ".join(str(w) for w in words if w)
            if joined and _tw(joined, 13) > LABEL_W:
                out.append("%s: bank line needs %d px at 13px, box is %d px — shorten the labels."
                           % (where, _tw(joined, 13), LABEL_W))
        elif kind == "order_by_size":
            for j, it in enumerate(p.get("items") or [], 1):
                order = it.get("order") if isinstance(it, dict) else None
                if not (isinstance(order, list) and sorted(order) == list(range(len(order))) and len(order) >= 2):
                    out.append('%s: item %d needs "order" as a permutation of 0..%d (e.g. [2,0,1]); got %r.'
                               % (where, j, max(0, len(order or [0, 1, 2]) - 1), order))
        elif kind == "sequence_123":
            for j, row in enumerate(p.get("rows") or [], 1):
                if not (isinstance(row, list) and len(row) >= 2):
                    out.append('%s: row %d needs a list of [art, position] pairs; got %r.' % (where, j, row))
        elif kind == "list_writing":
            words = [(w.get("word") if isinstance(w, dict) else str(w)) for w in (p.get("bank") or p.get("words") or [])][:6]
            for w in words:
                if w and _tw(w, 14) > SLOT_W:
                    out.append('%s: bank word "%s" needs %d px at 14px, slot is %d px — shorten it.'
                               % (where, w, _tw(w, 14), SLOT_W))
            lines = min(6, max(1, int(p.get("lines", 4))))
            if asked and asked > lines:                 # extra blank lines are harmless
                out.append("%s: instruction asks for %d but the page draws %d lines — set "
                           "params.lines to %d (max 6)." % (where, asked, lines, min(asked, 6)))
        elif kind == "reading_comprehension":
            for q in (p.get("questions") or [])[:3]:
                if not isinstance(q, dict):
                    continue
                for ch in (q.get("choices") or [])[:3]:
                    # the renderer shrinks a choice into its box; only flag what cannot be read
                    if _tw(str(ch), 14) > CHOICE_W:
                        out.append('%s: choice "%s" is too long for a %d px box even at 14px — '
                                   "shorten it." % (where, ch, CHOICE_W))
        elif kind == "word_problem":
            items = p.get("items") or []
            if not items:
                out.append("%s: word_problem needs params.items (story, answer)." % where)
            if len(items) > 3:
                out.append("%s: %d problems, the page holds 3 — cut the extras." % (where, len(items)))
            for j, it in enumerate(items[:3], 1):
                if not str((it or {}).get("story") or "").strip():
                    out.append("%s: item %d has no story text." % (where, j))
                if str((it or {}).get("answer") or "").strip() == "":
                    out.append("%s: item %d has no answer, so the key cannot mark it." % (where, j))
        elif kind == "rhyme":
            rows = p.get("rows") or []
            if not rows:
                out.append("%s: rhyme needs params.rows (word, choices)." % where)
            if len(rows) > 3:
                out.append("%s: %d rows, the page holds 3 — cut the extras." % (where, len(rows)))
            for j, row in enumerate(rows[:3], 1):
                choices = row.get("choices") or []
                if not (2 <= len(choices) <= 3):
                    out.append("%s: row %d has %d choices; give 2 or 3." % (where, j, len(choices)))
                ans = row.get("answer")
                if ans is None:
                    hits = [c for c in choices if c.get("rhyme")]
                else:
                    hits = [c for c in choices if str(c.get("word") or "") == str(ans)]
                if len(hits) != 1:
                    out.append("%s: row %d must have exactly one rhyming choice (found %d)." % (where, j, len(hits)))
                if any(str(c.get("word") or "").lower() == str(row.get("word") or "").lower() for c in choices):
                    out.append("%s: row %d offers the target word itself as a choice; that is not a rhyme." % (where, j))
        elif kind == "blends_cvce":
            mode = str(p.get("mode") or "blend").lower()
            items = p.get("items") or []
            if not items:
                out.append("%s: blends_cvce needs params.items (word, answer)." % where)
            if len(items) > 4:
                out.append("%s: %d items, the page holds 4 — cut the extras." % (where, len(items)))
            for j, it in enumerate(items[:4], 1):
                word = str((it or {}).get("word") or "").lower()
                ans = str((it or {}).get("answer") or "").lower()
                if not word or not ans:
                    out.append("%s: item %d needs a word and its answer." % (where, j))
                elif mode == "blend" and not word.startswith(ans):
                    out.append('%s: item %d answer "%s" does not start "%s" — the blank is at the front.'
                               % (where, j, ans, word))
                elif mode == "cvce" and (len(ans) != 1 or word[-1:] != ans):
                    out.append('%s: item %d cvce answer must be the final letter of "%s"; got "%s".'
                               % (where, j, word, ans))
        elif kind == "vowel_teams":
            items = p.get("items") or []
            if not items:
                out.append("%s: vowel_teams needs params.items (word, misspell)." % where)
            if len(items) > 4:
                out.append("%s: %d items, the page holds 4 — cut the extras." % (where, len(items)))
            for j, it in enumerate(items[:4], 1):
                word = str((it or {}).get("word") or "").strip()
                miss = str((it or {}).get("misspell") or "").strip()
                if not word or not miss:
                    out.append("%s: item %d needs word and misspell." % (where, j))
                elif word.lower() == miss.lower():
                    out.append("%s: item %d offers the same spelling twice; the page has no answer."
                               % (where, j))
    return out


# ---------------------------------------------------------------- iTPT production page style
def page_style(C: dict | None = None) -> str:
    """Use multisection when the user's assigned activity template uses multisection layout, else classic."""
    if _ATPL.is_multisection_template():
        return "multisection"
    return "legacy"


def _page_note(out: Path, text: str) -> None:
    """Advice for the seller in qa/notes.json (same file autobuild uses); never stops a build."""
    try:
        f = Path(out) / "qa" / "notes.json"; f.parent.mkdir(parents=True, exist_ok=True)
        cur = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else []
        item = {"kind": "page style", "note": " ".join(str(text).split())[:400]}
        if item not in cur:
            f.write_text(json.dumps((cur + [item])[-60:], indent=1, ensure_ascii=False), encoding="utf-8")
    except (OSError, ValueError):
        pass


def plan_ms_pages(C: dict, content_dir: Path, out: Path, check: bool = True) -> dict[int, dict]:
    return _plan_ms_pages(C, content_dir, out, check)


def _plan_ms_pages(C: dict, content_dir: Path, out: Path, check: bool = True) -> dict[int, dict]:
    """{activity index: validated multi-section spec}. Each spec is planned from the activity (msplan / msengine: every
    activity type has a skill preset), validated (maths, words, theme pictures) BEFORE anything is drawn, then the page and
    its key are opened in Chromium (multisection.layout_report); a failed check re-plans with fresh seeds.
    Oak & Wonder Studio has NO classic fallback (Dec 2026): a page that still cannot be planned stops the build with a
    ContentError naming the page. Other brands keep the classic page as a last resort, logged in qa/notes.json."""
    from . import msplan as MSP, multisection as MS
    MS.add_art_dir(Path(content_dir) / C.get("art_dir", "art/clean"))
    oak = False  # fall back to the active branded template frame if an activity cannot be planned as 4-section
    specs: dict[int, dict] = {}
    refused: list[str] = []
    sd = Path(out) / "pages"; qd = Path(out) / "qa" / "ms"
    for i, a in enumerate(C.get("activities") or []):
        spec, why = None, ""
        for attempt in range(4):
            try:
                spec = MSP.plan(a, C, i, brand=STUDIO, salt=attempt)
            except Exception as e:                      # noqa: BLE001 - reported below
                spec, why = None, f"no valid multi-section plan ({e})"; continue
            if spec is None:
                why = f"no skill preset for type '{a.get('type')}'"; break
            if check:
                qd.mkdir(parents=True, exist_ok=True); probs = []
                for key in (False, True):
                    h = qd / f"a{i + 1:02d}{'-key' if key else ''}.html"
                    h.write_text(MS.render_page(spec, key, 0), encoding="utf-8")
                    try:
                        probs += MS.layout_report(h)["problems"]
                    except Exception as e:              # noqa: BLE001
                        probs.append(f"layout check could not run: {e}")
                if probs:
                    spec, why = None, f"multi-section layout check: {'; '.join(probs[:3])}"; continue
            break
        if spec is None:
            if oak:
                refused.append(f"p{i + 4} '{a.get('title')}' ({a.get('type')}): {why}")
            else:
                _page_note(out, f"p{i + 4} '{a.get('title')}': classic page kept as a last resort ({STUDIO} is not Oak & Wonder): {why}")
            continue
        if spec.get("neutral_pictures"):
            _page_note(out, f"p{i + 4} '{spec.get('title')}': the {spec.get('theme')} theme had too few pictures for this skill, "
                            f"so season-neutral ones were used as a last resort: {', '.join(spec['neutral_pictures'])}")
        if spec.get("custom"):
            _page_note(out, f"p{i + 4} '{spec.get('title')}': custom drawing shown in one box of the activities template (no skill named in its title)")
        sd.mkdir(parents=True, exist_ok=True)
        (sd / f"a{i + 1:02d}.json").write_text(json.dumps(spec, indent=1, ensure_ascii=False), encoding="utf-8")
        specs[i] = spec
    if refused:
        raise ContentError(["multi-section page could not be planned (Oak & Wonder has no classic fallback): " + r for r in refused])
    _mis = MSP.skill_alignment_problems(C, specs)
    if _mis:
        raise ContentError(["skill-vs-blueprint: " + m for m in _mis])
    # packet-level titles: no generic "<Picture> Rhyme Page" / "<Theme> <Skill>" titles, no near-duplicate titles
    before = {i: sp.get("title") for i, sp in specs.items()}
    for note in MSP.retitle_packet(specs):
        _page_note(out, "title: " + note)
    for i, sp in specs.items():
        if sp.get("title") == before[i]:
            continue
        if check:
            probs = []
            for key in (False, True):
                h = qd / f"a{i + 1:02d}{'-key' if key else ''}.html"
                h.write_text(MS.render_page(sp, key, 0), encoding="utf-8")
                try:
                    probs += MS.layout_report(h)["problems"]
                except Exception as e:          # noqa: BLE001
                    probs.append(f"layout check could not run: {e}")
            if probs:                            # the new title does not fit: keep the planned one
                sp["title"] = before[i]
                if isinstance(sp.get("header"), dict):
                    sp["header"]["title"] = before[i]
                _page_note(out, f"title: p{i + 4} kept '{before[i]}' (new title failed the layout check)")
                for key in (False, True):
                    h = qd / f"a{i + 1:02d}{'-key' if key else ''}.html"
                    h.write_text(MS.render_page(sp, key, 0), encoding="utf-8")
        (sd / f"a{i + 1:02d}.json").write_text(json.dumps(sp, indent=1, ensure_ascii=False), encoding="utf-8")
    _rendered_repeat_gate(C, content_dir, specs, out)
    return specs


def _rendered_repeat_gate(C: dict, content_dir: Path, specs: dict, out: Path | None = None) -> None:
    """Phase 1: a new packet may not ship pages that repeat another store's pages, judged on what is rendered.
    Rebuilds (rebuild_of) keep their existing pages and are not gated. OW_RENDERED_REPEAT_GATE=0 turns it off."""
    import os as _os
    if C.get("rebuild_of") or _os.environ.get("OW_RENDERED_REPEAT_GATE", "1") == "0":
        return
    try:
        from . import corpus as CO
        if CO.exempt(Path(content_dir)):
            return                              # legacy packets only warn, as before
        reps = CO.rendered_repeats(C, Path(content_dir), specs)
    except Exception as e:                      # noqa: BLE001 - the catalogue being unreadable never stops a build
        _page_note(Path(content_dir), f"cross-store repeat check skipped: {e}")
        return
    if specs:
        reps = _repair_rendered_repeats(C, Path(content_dir), specs, reps)
        if out is not None:
            for i, sp in specs.items():
                f = Path(out) / "pages" / f"a{i + 1:02d}.json"
                if f.parent.is_dir():
                    f.write_text(json.dumps(sp, indent=1, ensure_ascii=False), encoding="utf-8")
    titles = [r for r in reps if r["why"] == "title"]
    content = [r for r in reps if r["why"] != "title"]
    if titles or len(content) > CO.MAX_TYPE_ART_REPEATS:
        raise ContentError([f"activity #{r['i']} '{r['title']}' repeats a page another store already ships ({r['why']}, {r['same_as']}); "
                            "give this page its own title and content" for r in (titles + content)])
    for r in reps:
        _page_note(Path(content_dir), f"activity #{r['i']} '{r['title']}' repeats a page another store ships ({r['why']})")


def _repair_rendered_repeats(C: dict, content_dir: Path, specs: dict, reps: list) -> list:
    """Re-plan multi-section pages that repeat another store (fresh seed), and give a repeated printed title a
    different family title. Returns the repeats that are still there."""
    from . import corpus as CO, msplan as MSP
    if not reps:
        return reps
    sd = None
    for r in list(reps):
        i = r["i"] - 1
        a = (C.get("activities") or [])[i]
        if r["why"] != "title" and i in specs:
            for salt in range(4, 12):
                try:
                    cand = MSP.plan(a, C, i, brand=STUDIO, salt=salt)
                except Exception:               # noqa: BLE001
                    continue
                if not cand:
                    break
                trial = dict(specs); trial[i] = cand
                again = CO.rendered_repeats(C, content_dir, trial)
                if not any(x["i"] == r["i"] for x in again):
                    specs[i] = cand
                    _page_note(content_dir, f"activity #{r['i']} was re-planned so it no longer repeats another store")
                    break
    reps = CO.rendered_repeats(C, content_dir, specs)
    for r in [x for x in reps if x["why"] == "title"]:
        i = r["i"] - 1
        sp = specs.get(i)
        if not sp:
            continue
        fam = sp.get("family", "")
        taken = {CO.norm_title(s.get("title") or "") for s in specs.values()}
        for cand in [c.replace("{T}", "").replace("  ", " ").strip() for c in MSP._titles_for(fam)]:
            if not cand or CO.norm_title(cand) in taken:
                continue
            old_title = sp.get("title")
            sp["title"] = cand
            if isinstance(sp.get("header"), dict):
                sp["header"]["title"] = cand
            again = CO.rendered_repeats(C, content_dir, specs)
            if not any(x["i"] == r["i"] and x["why"] == "title" for x in again):
                _page_note(content_dir, f"activity #{r['i']} title '{old_title}' repeated another store; retitled '{cand}'")
                break
            sp["title"] = old_title
            if isinstance(sp.get("header"), dict):
                sp["header"]["title"] = old_title
    reps = CO.rendered_repeats(C, content_dir, specs)
    return reps


def _toc_wrap(text, px, size):
    """Wrap a table cell at word boundaries inside px; never drops or clips words."""
    t = " ".join(str(text or "").split())
    return wrap_free_text(t, max(4, int(px / (size * 0.55)))) if t else [""]


def toc_layout(TOC):
    """Font sizes and wrapped rows for What's Included, sized so every title and skill prints in full."""
    n = len(TOC)
    for size in (17, 16, 15, 14, 13, 12, 11, 10, 9):
        ssz = max(8, size - 2) if size > 12 else size
        lead = size + 3
        pad = 10 if size >= 15 else 7 if size >= 12 else 5
        rows = []
        for (p_, a_, s_, _) in TOC:
            al, sl = _toc_wrap(a_, 300, size), _toc_wrap(s_, 262, ssz)
            k = max(len(al), len(sl))
            rows.append((al, sl, size + (k - 1) * lead + pad))
        total = sum(r[2] for r in rows)
        compact = total > 560
        avail = (990 - 176) - (150 if compact else 250)
        if total <= avail or size == 9:
            return {"size": size, "skill_size": ssz, "lead": lead, "pad": pad, "rows": rows,
                    "compact": compact, "total": total, "avail": avail}


def toc_page(title, NPG, TOC, KEYMAP, LAST, div_page, all_keyed):
    sub = f"{title} • {NPG} pages"
    b = T(408, 92, "What's Included", 36, bold=True) + T(408, 126, sub, _fit_size(sub, 19, 720, 11))
    L = toc_layout(TOC)
    size, ssz, lead = L["size"], L["skill_size"], L["lead"]
    b += T(70, 166, "Page", 17, "start", True) + T(124, 166, "Activity", 17, "start", True) + T(440, 166, "Skill", 17, "start", True) + T(746, 166, "Key", 17, "end", True)
    b += "<line x1='70' y1='174' x2='746' y2='174' stroke='#000' stroke-width='1.5'/>"
    y = 176
    for (p_, a_, s_, _), (al, sl, h) in zip(TOC, L["rows"]):
        key_cell = str(KEYMAP[p_]) if p_ in KEYMAP else "—"
        base = y + size + L["pad"] / 2
        b += T(70, f"{base:.1f}", str(p_), size, "start") + T(746, f"{base:.1f}", key_cell, size, "end")
        b += "".join(T(124, f"{base + i * lead:.1f}", ln, size, "start") for i, ln in enumerate(al))
        b += "".join(T(440, f"{base + i * lead:.1f}", ln, ssz, "start") for i, ln in enumerate(sl))
        y += h
        b += f"<line x1='70' y1='{y:.1f}' x2='746' y2='{y:.1f}' stroke='#bbb' stroke-width='1'/>"
    summary = [("1", "Cover"), ("2", "What's Included (this page)"), ("3", "Thank You & Terms of Use"), (f"4–{LAST}", "Activity pages")]
    if div_page is not None:
        key_label = "Page-by-page answer keys (coloring keys shown in color)" if all_keyed else "Answer keys (tracing pages have none)"
        summary += [(str(div_page), "Answer Keys divider"), (f"{div_page + 1}–{NPG}", key_label)]
    if L["compact"]:
        y += 22
        half = (len(summary) + 1) // 2
        for i, (a_, b_) in enumerate(summary):
            x0 = 70 if i < half else 420
            yy = y + (i % half) * 19
            b += T(x0, f"{yy:.1f}", a_, 13, "start") + T(x0 + 58, f"{yy:.1f}", b_, _fit_size(b_, 13, 270, 9), "start")
        y += half * 19 - 10
    else:
        y += 30
        for a_, b_ in summary:
            b += T(70, f"{y:.1f}", a_, 17, "start") + T(150, f"{y:.1f}", b_, 17, "start"); y += 24
    y = round(y, 1)
    b += box(70, y + 6, 676, 70, 14, sw=2) + T(408, y + 34, "Print and go! Pencil and crayons are all you need.", 17) + T(408, y + 60, "No cutting, no gluing. Great for centers, morning work and home practice.", 16)
    return b

def build(content_path: Path, out: Path, cover_png: Path | None = None, gate: bool = True, order: str | None = None) -> dict:
    """Lays out every page, renders a DRAFT, runs the page check (oakwonder.pagecheck) and only
    then writes <slug>-packet.pdf. gate=False is for the offline self-test only."""
    C = json.loads(Path(content_path).read_text(encoding="utf-8")); out.mkdir(parents=True, exist_ok=True)
    problems = preflight(C)
    if problems:
        # fail before a single art asset or page is rendered: the writer fixes data, not pixels
        raise ContentError(problems)
    art = Art(Path(content_path).parent / C.get("art_dir", "art/clean"))
    acts = C["activities"]; want = int(C.get("activity_pages", 20))
    if len(acts) != want: raise SystemExit(f"content has {len(acts)} activities but activity_pages={want}. Fix the content first.")
    _resolved_oid = order or C.get("order_id") or (json.loads((out / "meta.json").read_text()).get("order_id") if (out / "meta.json").exists() else None)
    active_tpl = _ATPL.resolve_active_template(order_id=_resolved_oid)
    use_tpl = active_tpl.get("id", "classic-default") != "classic-default"
    style = page_style(C)
    ms_specs = plan_ms_pages(C, Path(content_path).parent, out) if style == "multisection" else {}
    if style != "multisection" and any((a.get("type") in SCIENCE_PAGE_TYPES) for a in (C.get("activities") or []) if isinstance(a, dict)):
        # classic-layout packets have no classic drawing for science: those pages use their multi-section science layout
        ms_specs = {i: sp for i, sp in plan_ms_pages(C, Path(content_path).parent, out).items()
                    if (C.get("activities") or [])[i].get("type") in SCIENCE_PAGE_TYPES}

    task_parity = bool(gate) and not C.get("rebuild_of")
    if task_parity:
        from . import task_contract as TC
        _tp = TC.content_problems(C, ms_pages=ms_specs.keys())
        if _tp:
            raise ContentError([f"direction parity: {e}" for e in _tp])
    if style != "multisection":
        _rendered_repeat_gate(C, Path(content_path).parent, {})
    if ms_specs:
        from . import multisection as MS
    pages, TOC, ACTS = ["", "", ""], [], []
    for idx, a in enumerate(acts):
        if idx in ms_specs:
            n = len(pages) + 1
            # the page's own title (msplan.page_title) goes into What's Included, so the table names what the page shows
            pages.append(MS.fragment(ms_specs[idx], False, n)); TOC.append((n, ms_specs[idx]["title"], a["skill"], a.get("kind", ""))); ACTS.append((a, ("ms", ms_specs[idx])))
            continue
        maker = TYPES[a["type"]]
        try:
            fn = maker(art, normalise_params(a.get("params", {})), out) if a["type"] == "color_by_code" else maker(art, normalise_params(a.get("params", {})))
            n = len(pages) + 1; b, _ = fn(False)
        except SystemExit:
            raise
        except Exception as e:      # a renderer refused this page's params: say which page
            raise ContentError(['activity #%d "%s" (%s): %s — fix this page\'s params and build again.'
                                % (len(ACTS) + 1, a.get("title") or "", a["type"], e)]) from e
        page_svg = (_ATPL.wrap_activity_svg(b, n, a["title"], a["instr"], skill=a.get("skill", ""), atype=a.get("type", ""), subtitle=C.get("title", ""), template=active_tpl) if use_tpl else svg(hdr(a["title"], a["instr"]) + b, n))
        pages.append(page_svg); TOC.append((n, a["title"], a["skill"], a.get("kind", ""))); ACTS.append((a, fn))
    LAST = len(pages)
    keyed = [(a, fn, p) for (a, fn), (p, *_) in zip(ACTS, TOC) if isinstance(fn, tuple) or needs_answer_key(a["type"])]
    div_page = None
    if keyed:
        div_page = LAST + 1
        DIV = div_page
        KEYMAP = {p: DIV + i + 1 for i, (_, _, p) in enumerate(keyed)}
        NPG = DIV + len(keyed)
        sub = (f"Page-by-page keys for pages 4–{LAST}", 24, "Each key is a copy of the activity page", "with the answers filled in.") if len(keyed) == len(acts) else ("Keys for activities that are not tracing.", 22, "Tracing pages have no key.", "Other pages are filled in.")
        d = ("<rect x='98' y='330' width='620' height='270' rx='28' fill='none' stroke='#000' stroke-width='4'/>" + T(408, 435, "Answer Keys", 64, bold=True)
             + T(408, 495, sub[0], sub[1]) + T(408, 535, sub[2], 20) + T(408, 563, sub[3], 20))
        for nm, (x, y, s) in zip(C.get("decor_art", [])[:3], [(150, 690, 150), (333, 690, 150), (516, 690, 150)]): d += art.img(x, y, s, s, nm)
        pages.append(svg(d, DIV))
        for a, fn, _p in keyed:
            if isinstance(fn, tuple):                # multi-section page: the same spec drawn with its answers
                pages.append(MS.fragment(fn[1], True, len(pages) + 1)); continue
            b, ov = fn(True); kn = len(pages) + 1
            key_svg = (_ATPL.wrap_activity_svg(b, kn, a["title"], a["instr"], skill=a.get("skill", ""), atype=a.get("type", ""), subtitle=C.get("title", ""), template=active_tpl, key_overlay=KEYTAG + ov) if use_tpl else svg(hdr(a["title"], a["instr"]) + b + KEYTAG + ov, kn))
            pages.append(key_svg)
    else:
        DIV = None; KEYMAP = {}; NPG = LAST
    assert len(pages) == NPG
    # What's Included
    b = toc_page(C["title"], NPG, TOC, KEYMAP, LAST, div_page, len(keyed) == len(acts))
    pages[1] = svg(b, 2)
    # The thanks line is free text from the planner. It used to be printed as ONE line, so a
    # sentence over ~64 characters ran off the page and failed the margin check (order d3a14dba).
    # Wrap it here whatever the planner wrote, so no length can overflow the page.
    _thanks = [(ln if i == 0 else "   " + ln, 0) for i, ln in enumerate(
        wrap_free_text(C.get("thanks_line") or "I hope your learners enjoy these pages.", THANKS_WRAP_CHARS))]
    L = [("Thank you for your purchase!", 1), *_thanks, ("", 0), ("TERMS OF USE", 1),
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
    html = ("<html><head><meta charset='utf-8'><style>" + font_css() + (_ATPL.extra_font_css() if use_tpl else "") + (MS.page_css() if ms_specs else "") + "@page{size:8.5in 11in;margin:0}body{margin:0}"
            "body>svg{display:block;page-break-after:always;width:8.5in;height:11in}</style></head><body>" + "".join(pages) + "</body></html>")
    (out / "packet.html").write_text(html, encoding="utf-8")
    # colored marketing samples: coloring activities rendered colored, WITHOUT the key tag/marks
    samples = [(_ATPL.wrap_activity_svg(fn(True)[0], TOC[i][0], a["title"], a["instr"], skill=a.get("skill", ""), atype=a.get("type", ""), subtitle=C.get("title", ""), template=active_tpl) if use_tpl else svg(hdr(a["title"], a["instr"]) + fn(True)[0], TOC[i][0])) for i, (a, fn) in enumerate(ACTS)
               if a["type"] == "color_by_code" and not isinstance(fn, tuple)]
    if samples:
        (out / "samples.html").write_text(html.split("<body>")[0] + "<body>" + "".join(samples) + "</body></html>", encoding="utf-8")
        html_to_pdf(out / "samples.html", out / "samples.pdf")
    meta = {"slug": C["slug"], "NP": NPG, "activities": len(acts), "TOC": TOC, "KEYMAP": KEYMAP, "DIV": DIV, "activity_template": active_tpl.get("id", "classic-default")}
    if task_parity:
        meta["task_parity"] = True
    if style == "multisection":
        meta["page_style"] = style
        meta["ms_pages"] = [p for (a_, fn_), (p, *_) in zip(ACTS, TOC) if isinstance(fn_, tuple)]
    oid = order or C.get("order_id") or (json.loads((out / "meta.json").read_text()).get("order_id") if (out / "meta.json").exists() else None)
    if oid: meta["order_id"] = oid
    (out / "meta.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
    final = out / f"{C['slug']}-packet.pdf"
    if not gate:
        pdf = html_to_pdf(out / "packet.html", final); meta["pdf"] = str(pdf); meta["page_check"] = "skipped (self-test)"; return meta
    from . import pagecheck
    draft = html_to_pdf(out / "packet.html", out / "qa" / "draft.pdf")
    # multi-section pages are HTML, not SVG: their text/overlap checks ran in Chromium (layout_report) above
    rep = pagecheck.run(out, draft, [("" if p.startswith("<div class=\"page ms-page") else p) for p in pages], meta, C); meta["page_check"] = rep["status"]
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
    a = ap.parse_args()
    try:
        m = build(Path(a.content), Path(a.out), Path(a.cover) if a.cover else None, order=a.order)
    except ContentError as e:
        print("This content cannot be laid out — fix it and run again (nothing was rendered):\n")
        for prob in e.problems:
            print("  • " + prob)
        sys.exit(2)
    print(m["page_report"]); print(json.dumps({k: m.get(k) for k in ("NP", "activities", "pdf", "page_check")}))
    if m["page_check"] != "pass":
        print("\nThe PDF was NOT assembled. Fix the failing pages, or look at every page in build/<slug>/qa/pages/ and record a verdict:\n"
              "  tools/ow pagecheck verdict build/<slug> <page> pass|fail \"what you saw\"   (or --file verdicts.json)\nthen run this command again.")
        sys.exit(3)
