"""Puzzle blocks for the SINGLE BIG PUZZLE layout of the activities engine.

A skill preset with "layout": "single" (msengine.SKILLS) plans ONE section that fills the whole content area of the same
template: same header (title cloud, owl, skill line), same Well Done strip and footer, same answer-key convention
(the key page shows the solved puzzle in the accent colour). The size of the puzzle is data, per grade band
(grid size, number of words, number of dots ...), and its pictures come from the theme like every other block.

This module holds the puzzle blocks that only exist as a big puzzle (sudoku, crossword, word scramble, secret code,
hidden pictures, spot the difference, logic grid); maze, color_code, word_grid and dot_path live in msblocks and are
simply given bigger parameters. Every block here has: a generator g_<block>(ctx, title, **params), a renderer blk_<block>,
a validator v_<block> (the answers are re-derived, never trusted) and CSS. They register themselves into the engine and
into multisection.PUZZLE_BLOCKS, which is what the single layout is allowed to hold.
"""
from __future__ import annotations

import itertools

from . import multisection as MS
from . import msblocks as B
from .common import esc

BIG_W, BIG_H = 696, 608          # the body of the one big box (measured by tests/test_ms_puzzles.py against Chromium)
INK, ACC = B.INK, B.ACC
img, ring, _ans = MS.img, MS.ring, B._ans
KID_NAMES = ["Mia", "Sam", "Ava", "Leo", "Zoe", "Ben", "Eli", "Ivy"]


def bv(x, band):
    from .msengine import bv as _bv
    return _bv(x, band)


def _words(ctx, lo, hi, k):
    """Pictures whose name is one clean lowercase word of lo..hi letters (never ambiguous art), one per distinct name."""
    ps = ctx.pics(lambda p: ctx.name(p).isalpha() and ctx.name(p).islower() and lo <= len(ctx.name(p)) <= hi
                  and p not in MS.AMBIGUOUS_ART and not MS.child_misnamed(p, ctx.band), k=k)
    seen, out = set(), []
    for p in ps:
        if ctx.name(p) not in seen:
            seen.add(ctx.name(p)); out.append(p)
    return out


# ================================================================ sudoku
def _sd_ok(g, n, br, bc, r, c, v):
    if any(g[r][j] == v for j in range(n)) or any(g[i][c] == v for i in range(n)):
        return False
    r0, c0 = r // br * br, c // bc * bc
    return all(g[i][j] != v for i in range(r0, r0 + br) for j in range(c0, c0 + bc))


def sudoku_count(g, n, br, bc, limit=2):
    """Number of solutions of a partly filled grid (counting stops at limit)."""
    best = None
    for r in range(n):
        for c in range(n):
            if g[r][c] == 0:
                cand = [v for v in range(1, n + 1) if _sd_ok(g, n, br, bc, r, c, v)]
                if not cand:
                    return 0
                if best is None or len(cand) < len(best[2]):
                    best = (r, c, cand)
    if best is None:
        return 1
    r, c, cand = best
    total = 0
    for v in cand:
        g[r][c] = v
        total += sudoku_count(g, n, br, bc, limit - total)
        g[r][c] = 0
        if total >= limit:
            break
    return total


def _sd_fill(rng, g, n, br, bc):
    for r in range(n):
        for c in range(n):
            if g[r][c] == 0:
                vs = list(range(1, n + 1)); rng.shuffle(vs)
                for v in vs:
                    if _sd_ok(g, n, br, bc, r, c, v):
                        g[r][c] = v
                        if _sd_fill(rng, g, n, br, bc):
                            return True
                        g[r][c] = 0
                return False
    return True


def make_sudoku(rng, n, br, bc, givens):
    full = [[0] * n for _ in range(n)]
    _sd_fill(rng, full, n, br, bc)
    g = [row[:] for row in full]
    cells = [(r, c) for r in range(n) for c in range(n)]; rng.shuffle(cells)
    left = n * n
    for r, c in cells:
        if left <= givens:
            break
        v = g[r][c]; g[r][c] = 0
        if sudoku_count([row[:] for row in g], n, br, bc) != 1:
            g[r][c] = v
        else:
            left -= 1
    return g, full


def g_sudoku(ctx, title, n=None, symbols=None, givens=None):
    rng = ctx.rng
    n = bv(n or {"prek": 3, "k": 4, "1": 4, "2": 6}, ctx.band)
    sym = bv(symbols or {"prek": "pics", "k": "pics", "1": "numbers", "2": "numbers"}, ctx.band)
    br, bc = {3: (1, 1), 4: (2, 2), 6: (2, 3)}[n]
    g, full = make_sudoku(rng, n, br, bc, bv(givens or {"prek": 4, "k": 8, "1": 6, "2": 15}, ctx.band))
    if sym == "pics":
        pics = [p for p in ctx.P.compact(n)]
        symbols = [{"obj": p} for p in pics]
    else:
        symbols = [{"text": str(i + 1)} for i in range(n)]
    cell = {3: 150, 4: 120, 6: 86}[n]
    return {"type": "sudoku", "title": title, "n": n, "br": br, "bc": bc, "grid": g, "solution": full, "symbols": symbols, "cell": cell}


def blk_sudoku(sec, key):
    n, br, bc, cs, sym = sec["n"], sec["br"], sec["bc"], sec["cell"], sec["symbols"]

    def show(v, size):
        s = sym[v - 1]
        return img(s["obj"], area=size, cls="pic") if "obj" in s else f'<b style="font-size:{size * .95:.0f}px">{esc(s["text"])}</b>'
    cells = ""
    for r in range(n):
        for c in range(n):
            v, sv = sec["grid"][r][c], sec["solution"][r][c]
            st = f'width:{cs}px;height:{cs}px;'
            if c % bc == bc - 1 and c < n - 1: st += f'border-right:4px solid {INK};'
            if r % br == br - 1 and r < n - 1: st += f'border-bottom:4px solid {INK};'
            if v:
                inner = show(v, cs * .56); cls = "psd-c psd-v"
            elif key:
                inner = f'<span class="ans">{show(sv, cs * .56)}</span>'; cls = "psd-c psd-a"
            else:
                inner = ""; cls = "psd-c"
            cells += f'<span class="{cls}" style="{st}">{inner}</span>'
    bank = "".join(f'<span class="psd-b">{show(i + 1, 36)}</span>' for i in range(n))
    return (f'<div class="psd"><div class="psd-g lx" style="grid-template-columns:repeat({n},{cs}px)">{cells}</div>'
            f'<div class="psd-bank"><i>Use</i>{bank}</div></div>')


def v_sudoku(s, tag, bad):
    n, br, bc, g, sol = s["n"], s["br"], s["bc"], s["grid"], s["solution"]
    if n % br or n % bc:
        bad.append(f"{tag}: boxes do not tile the grid")
    if len(s["symbols"]) != n: bad.append(f"{tag}: needs {n} symbols"); return
    names = [str(x.get("obj") or x.get("text")) for x in s["symbols"]]
    if len(set(names)) != n: bad.append(f"{tag}: two symbols are the same")
    for r in range(n):
        for c in range(n):
            if g[r][c] not in (0, sol[r][c]): bad.append(f"{tag}: a given disagrees with the solution")
    chk = [row[:] for row in sol]
    for r in range(n):
        for c in range(n):
            v = chk[r][c]; chk[r][c] = 0
            if not 1 <= v <= n or not _sd_ok(chk, n, br, bc, r, c, v): bad.append(f"{tag}: the solution repeats a symbol"); return
            chk[r][c] = v
    if sudoku_count([row[:] for row in g], n, br, bc) != 1: bad.append(f"{tag}: the puzzle must have exactly one solution")
    if sum(v == 0 for row in g for v in row) < n: bad.append(f"{tag}: too few empty boxes")


# ================================================================ crossword
def build_crossword(rng, words, maxc, maxr, want):
    """Greedy crossing placement. Returns [(word, r, c, 'across'|'down')] normalised to the top-left, or None."""
    words = sorted(words, key=len, reverse=True)
    grid: dict = {}
    placed = []

    def span(extra=()):
        pts = list(grid) + list(extra)
        rs = [p[0] for p in pts]; cs = [p[1] for p in pts]
        return max(cs) - min(cs) + 1, max(rs) - min(rs) + 1

    def fits(w, r, c, d):
        dr, dc = (0, 1) if d == "across" else (1, 0)
        if (r - dr, c - dc) in grid or (r + dr * len(w), c + dc * len(w)) in grid:
            return -1
        x = 0; new = []
        for i, ch in enumerate(w):
            p = (r + dr * i, c + dc * i); e = grid.get(p)
            if e:
                if e[0] != ch or d in e[1]: return -1
                x += 1
            else:
                if (p[0] + dc, p[1] + dr) in grid or (p[0] - dc, p[1] - dr) in grid: return -1
                new.append(p)
        if x == 0: return -1
        wd, ht = span(new)
        return x if wd <= maxc and ht <= maxr else -1

    def put(w, r, c, d):
        dr, dc = (0, 1) if d == "across" else (1, 0)
        for i, ch in enumerate(w):
            p = (r + dr * i, c + dc * i); e = grid.setdefault(p, (ch, set())); e[1].add(d)
        placed.append((w, r, c, d))

    w0 = words[0]; put(w0, 0, 0, "across")
    for w in words[1:]:
        cands = []
        for (r0, c0), (ch, ds) in list(grid.items()):
            for i, wc in enumerate(w):
                if wc != ch or len(ds) != 1: continue
                d = "down" if "across" in ds else "across"
                r, c = (r0 - i, c0) if d == "down" else (r0, c0 - i)
                x = fits(w, r, c, d)
                if x > 0:
                    wd, ht = span([(r + (k if d == "down" else 0), c + (k if d == "across" else 0)) for k in range(len(w))])
                    cands.append((wd * ht - 3 * x + rng.random(), r, c, d))
        if cands:
            _, r, c, d = min(cands); put(w, r, c, d)
    if len(placed) < want:
        return None
    r0 = min(p[1] for p in placed); c0 = min(p[2] for p in placed)
    return [(w, r - r0, c - c0, d) for w, r, c, d in placed]


def number_words(words):
    starts = sorted({(w["r"], w["c"]) for w in words})
    num = {p: i + 1 for i, p in enumerate(starts)}
    for w in words: w["num"] = num[(w["r"], w["c"])]
    return words


def g_crossword(ctx, title, n=None, lens=None, maxc=None, maxr=None):
    rng = ctx.rng
    n = bv(n or {"k": 6, "1": 8, "2": 10}, ctx.band); lo, hi = bv(lens or {"k": (3, 5), "1": (3, 6), "2": (3, 8)}, ctx.band)
    hi = MS.word_letter_cap(ctx.band, hi)
    maxc = bv(maxc or {"k": 8, "1": 10, "2": 11}, ctx.band); maxr = bv(maxr or {"k": 9, "1": 11, "2": 13}, ctx.band)
    pool = _words(ctx, lo, hi, k=n + 4)
    if len(pool) < n: raise ValueError(f"crossword: only {len(pool)} usable words")
    best = None
    for _ in range(250):
        pick = rng.sample(pool, min(len(pool), n + 3))
        names = {ctx.name(p): p for p in pick}
        res = build_crossword(rng, list(names), maxc, maxr, n)
        if res and (best is None or len(res) > len(best)):
            best = res
            if len(res) >= n + 1: break
    if not best: raise ValueError("crossword: no crossing layout")
    words = number_words([{"obj": next(p for p in pool if ctx.name(p) == w), "word": w, "r": r, "c": c, "dir": d} for w, r, c, d in best])
    cols = max(w["c"] + (len(w["word"]) if w["dir"] == "across" else 1) for w in words)
    rows = max(w["r"] + (len(w["word"]) if w["dir"] == "down" else 1) for w in words)
    cell = max(30, min((BIG_W - 250) // cols, BIG_H // rows, 76))
    return {"type": "crossword", "title": title, "rows": rows, "cols": cols, "words": words, "cell": cell}


def _cw_letters(words):
    L = {}
    for w in words:
        dr, dc = (0, 1) if w["dir"] == "across" else (1, 0)
        for i, ch in enumerate(w["word"]):
            L.setdefault((w["r"] + dr * i, w["c"] + dc * i), set()).add(ch)
    return L


def blk_crossword(sec, key):
    rows, cols, cs, words = sec["rows"], sec["cols"], sec["cell"], sec["words"]
    L = _cw_letters(words); nums = {}
    for w in words: nums[(w["r"], w["c"])] = w["num"]
    cells = ""
    for r in range(rows):
        for c in range(cols):
            if (r, c) in L:
                ch = next(iter(L[(r, c)])).upper() if key else ""
                nm = f'<i>{nums[(r, c)]}</i>' if (r, c) in nums else ""
                cells += f'<span class="pcw-c" style="width:{cs}px;height:{cs}px">{nm}<b class="ans" style="font-size:{cs * .55:.0f}px">{ch}</b></span>'
            else:
                cells += f'<span class="pcw-e" style="width:{cs}px;height:{cs}px"></span>'
    def clues(d):
        ws = sorted((w for w in words if w["dir"] == d), key=lambda w: w["num"])
        return "".join(f'<div class="pcw-q"><b>{w["num"]}</b>{img(w["obj"], area=44, cls="pic")}</div>' for w in ws)
    return (f'<div class="pcw"><div class="pcw-g lx" style="grid-template-columns:repeat({cols},{cs}px);width:{cols * cs}px">{cells}</div>'
            f'<div class="pcw-clues"><div><h4>Across &rarr;</h4>{clues("across")}</div><div><h4>Down &darr;</h4>{clues("down")}</div></div></div>')


def v_crossword(s, tag, bad):
    from .mstheme import NAMES
    words = s["words"]; L = _cw_letters(words)
    for w in words:
        if w["obj"] in MS.AMBIGUOUS_ART or NAMES.get(w["obj"]) != w["word"]: bad.append(f"{tag}: picture '{w['obj']}' is not the word '{w['word']}'")
    if len({w["word"] for w in words}) != len(words): bad.append(f"{tag}: a word is used twice")
    if any(len(v) > 1 for v in L.values()): bad.append(f"{tag}: two words disagree on a letter")
    if any(r >= s["rows"] or c >= s["cols"] or r < 0 or c < 0 for r, c in L): bad.append(f"{tag}: a word leaves the grid")
    runs = set()
    for r in range(s["rows"]):
        run = ""
        for c in range(s["cols"] + 1):
            if (r, c) in L: run += next(iter(L[(r, c)]))
            else:
                if len(run) > 1: runs.add(("across", run))
                run = ""
    for c in range(s["cols"]):
        run = ""
        for r in range(s["rows"] + 1):
            if (r, c) in L: run += next(iter(L[(r, c)]))
            else:
                if len(run) > 1: runs.add(("down", run))
                run = ""
    if runs != {(w["dir"], w["word"]) for w in words}: bad.append(f"{tag}: the grid spells words that are not clues")
    starts = {}
    for w in words: starts.setdefault((w["r"], w["c"]), w["num"])
    if any(starts[(w["r"], w["c"])] != w["num"] for w in words) or sorted(set(starts.values())) != list(range(1, len(starts) + 1)):
        bad.append(f"{tag}: clue numbers are not 1..n in reading order")
    if len(words) < 4: bad.append(f"{tag}: too few words for a crossword")


# ================================================================ word scramble
def g_word_scramble(ctx, title, n=None, lens=None):
    rng = ctx.rng
    n = bv(n or {"k": 5, "1": 6, "2": 7}, ctx.band); lo, hi = bv(lens or {"k": (3, 4), "1": (4, 5), "2": (5, 7)}, ctx.band)
    hi = MS.word_letter_cap(ctx.band, hi)
    pool = _words(ctx, lo, hi, k=n)
    rng.shuffle(pool); items = []
    for p in pool:
        w = ctx.name(p)
        if len(set(w)) < 3: continue
        for _ in range(30):
            s = rng.sample(w, len(w))
            if "".join(s) != w: break
        else: continue
        items.append({"obj": p, "word": w, "scrambled": "".join(s)})
        if len(items) == n: break
    if len(items) < n: raise ValueError("word_scramble: too few words")
    return {"type": "word_scramble", "title": title, "items": items, "rowh": (BIG_H - 8) // n}


def blk_word_scramble(sec, key):
    rows = ""
    longest = max(len(it["word"]) for it in sec["items"])
    sz = max(30, min(54, int((BIG_W - 120) / (2 * longest + 2.5) - 6), sec["rowh"] - 26))
    for it in sec["items"]:
        tiles = "".join(f'<span class="pws-t">{esc(ch)}</span>' for ch in it["scrambled"])
        boxes = "".join(f'<span class="pws-b">{_ans(ch, key)}</span>' for ch in it["word"])
        rows += f'<div class="pws-r">{img(it["obj"], area=min(70, sec["rowh"] - 20), cls="pic")}<span class="pws-tl">{tiles}</span><span class="pws-ar">&rarr;</span><span class="pws-bx">{boxes}</span></div>'
    return f'<div class="pws lx" style="grid-template-rows:repeat({len(sec["items"])},1fr);--wsz:{sz}px">{rows}</div>'


def v_word_scramble(s, tag, bad):
    from .mstheme import NAMES
    for it in s["items"]:
        if NAMES.get(it["obj"]) != it["word"] or it["obj"] in MS.AMBIGUOUS_ART: bad.append(f"{tag}: picture '{it['obj']}' is not '{it['word']}'")
        if sorted(it["scrambled"]) != sorted(it["word"]) or it["scrambled"] == it["word"]: bad.append(f"{tag}: '{it['scrambled']}' is not a scramble of '{it['word']}'")
    if len({it["word"] for it in s["items"]}) != len(s["items"]): bad.append(f"{tag}: a word is used twice")


# ================================================================ secret code (cryptogram)
CODE_TPL = {"k": ["I see a {a}.", "I see a {b}.", "I see a {c}."],
            "1": ["I see a {a} and a {b}.", "I like the {c}.", "Look at the {d}!", "A {a} is fun."],
            "2": ["I see a {a} and a {b}.", "I like the {c}.", "Look at the {d}!", "A {a} is next to a {e}."]}


def g_cryptogram(ctx, title, n=None):
    rng = ctx.rng
    tpl = list(CODE_TPL["k" if ctx.band == "prek" else ctx.band])[:bv(n or {"k": 3, "1": 4, "2": 4}, ctx.band)]
    pool = _words(ctx, 3, 5 if ctx.band in ("k", "prek") else 6, k=6)
    if len(pool) < 5: raise ValueError("cryptogram: too few words")
    names = [ctx.name(p) for p in rng.sample(pool, 5)]
    msgs = [t.format(**dict(zip("abcde", names))) for t in tpl]
    from . import msthemetext as TT
    tc = TT.codes(ctx.theme, ctx.band)
    if len(tc) >= len(tpl):
        msgs = tc[:len(tpl)]                  # themed packet: theme messages ("I HAVE A DREAM.")
    letters = sorted({ch.upper() for m in msgs for ch in m if ch.isalpha()})
    code = {ch: i + 1 for i, ch in enumerate(letters)}
    cell = 32
    for cs in range(56, 31, -2):                       # the biggest cell at which every message fits the box
        lines = 0
        for m in msgs:
            w = sum(sum(cs + 6 if c.isalpha() else 14 for c in word) + 22 for word in m.split())
            lines += -(-w // (BIG_W - 8))
        if lines * (cs * 1.7 + 14) + 96 <= BIG_H:
            cell = cs; break
    return {"type": "cryptogram", "title": title, "code": code, "messages": msgs, "cell": cell}


def blk_cryptogram(sec, key):
    code, cs = sec["code"], sec["cell"]
    chart = "".join(f'<span class="cr-k"><b>{ch}</b><i>{n}</i></span>' for ch, n in sorted(code.items(), key=lambda kv: kv[1]))
    lines = ""
    for m in sec["messages"]:
        ws = ""
        for w in m.split():
            cells = ""
            for ch in w:
                if ch.isalpha():
                    cells += f'<span class="cr-c" style="width:{cs}px;height:{int(cs * 1.7)}px"><i>{code[ch.upper()]}</i><b style="font-size:{int(cs * .6)}px">{_ans(ch.upper(), key)}</b></span>'
                else:
                    cells += f'<span class="cr-p">{esc(ch)}</span>'
            ws += f'<span class="cr-w">{cells}</span>'
        lines += f'<div class="cr-m">{ws}</div>'
    return f'<div class="cr"><div class="cr-key lx"><span class="cr-t">Secret code</span>{chart}</div><div class="cr-msgs">{lines}</div></div>'


def v_cryptogram(s, tag, bad):
    code = s["code"]
    if len(set(code.values())) != len(code): bad.append(f"{tag}: two letters share a number")
    used = {ch.upper() for m in s["messages"] for ch in m if ch.isalpha()}
    if used != set(code): bad.append(f"{tag}: the code chart must list exactly the letters the messages use")
    for m in s["messages"]:
        if any(c.isalpha() and c.upper() not in code for c in m): bad.append(f"{tag}: a letter has no number")


# ================================================================ hidden pictures + spot the difference (scattered scenes)
def scatter(rng, sizes, w, h, gap=8, rot=0, tries=400):
    """Non-overlapping circles (diameter = size, a margin for the tilt) inside w x h -> [(x, y)] centres."""
    out = []
    for s in sizes:
        pad = s * (0.62 if rot else 0.55)
        for _ in range(tries):
            x, y = rng.uniform(pad, w - pad), rng.uniform(pad, h - pad)
            if all((x - a) ** 2 + (y - b) ** 2 >= ((s + t) / 2 * (1.18 if rot else 1.05) + gap) ** 2 for (a, b), t in zip(out, sizes)):
                out.append((x, y)); break
        else:
            raise ValueError("scene: no room for all pictures")
    return out


def g_hidden_pics(ctx, title, targets=None, per=None, clutter=None, size=None, rot=None):
    rng = ctx.rng
    nt = bv(targets or {"prek": 2, "k": 2, "1": 3, "2": 4}, ctx.band); per = bv(per or {"prek": 3, "k": 3, "1": 3, "2": 4}, ctx.band)
    nd = bv(clutter or {"prek": 12, "k": 16, "1": 24, "2": 34}, ctx.band)
    s0 = bv(size or {"prek": 76, "k": 68, "1": 56, "2": 48}, ctx.band); tilt = bv(rot or {"prek": 0, "k": 0, "1": 18, "2": 28}, ctx.band)
    pool = _words(ctx, 3, 12, k=nt + 6)
    if len(pool) < nt + 4: raise ValueError("hidden_pics: too few pictures")
    rng.shuffle(pool); tg, others = pool[:nt], pool[nt:]
    dis = rng.sample(others, min(len(others), 6))
    objs = [p for p in tg for _ in range(per)] + [dis[i % len(dis)] for i in range(nd)]
    sizes = [int(s0 * rng.choice((0.85, 1.0, 1.15))) for _ in objs]
    W_, H_ = BIG_W - 6, BIG_H - 82
    for _ in range(30):
        try: pos = scatter(rng, sizes, W_, H_, rot=tilt); break
        except ValueError: sizes = [int(s * .94) for s in sizes]
    else: raise ValueError("hidden_pics: scene too crowded")
    items = [{"obj": o, "x": round(x), "y": round(y), "s": s, "rot": rng.randint(-tilt, tilt) if tilt else 0} for o, (x, y), s in zip(objs, pos, sizes)]
    rng.shuffle(items)
    return {"type": "hidden_pics", "title": title, "w": W_, "h": H_, "items": items, "targets": [{"obj": p, "n": per} for p in tg]}


def _scene_items(items, key_ring=lambda it: False, tag_fn=None):
    out = ""
    for it in items:
        s = it["s"]; flip = " scaleX(-1)" if it.get("flip") else ""
        ringed = f'<i class="hp-r" style="width:{s + 14}px;height:{s + 14}px;left:{it["x"] - (s + 14) / 2:.0f}px;top:{it["y"] - (s + 14) / 2:.0f}px"></i>' if key_ring(it) else ""
        out += (f'<span class="hp-i" style="left:{it["x"] - s / 2:.0f}px;top:{it["y"] - s / 2:.0f}px;width:{s}px;height:{s}px;'
                f'transform:rotate({it.get("rot", 0)}deg){flip}">{img(it["obj"], box=s)}</span>{ringed}')
    return out


def blk_hidden_pics(sec, key):
    tg = {t["obj"] for t in sec["targets"]}
    scene = f'<div class="hp-s lx" style="width:{sec["w"]}px;height:{sec["h"]}px">{_scene_items(sec["items"], lambda it: key and it["obj"] in tg)}</div>'
    strip = "".join(f'<span class="hp-t">{img(t["obj"], box=40)}<b>find {t["n"]}</b>' + "".join('<u></u>' for _ in range(t["n"])) + '</span>' for t in sec["targets"])
    return f'<div class="hp">{scene}<div class="hp-strip">{strip}</div></div>'


def v_hidden_pics(s, tag, bad):
    tg = {t["obj"]: t["n"] for t in s["targets"]}
    for o, n in tg.items():
        got = sum(it["obj"] == o for it in s["items"])
        if got != n: bad.append(f"{tag}: '{o}' shown {got} times but the page says find {n}")
    from .mstheme import NAMES
    if len({NAMES.get(o, o) for o in tg}) != len(tg): bad.append(f"{tag}: two targets look the same")
    others = {it["obj"] for it in s["items"]} - set(tg)
    if {NAMES.get(o, o) for o in others} & {NAMES.get(o, o) for o in tg}: bad.append(f"{tag}: a decoy has the same name as a target")
    for a, b in itertools.combinations(s["items"], 2):
        if (a["x"] - b["x"]) ** 2 + (a["y"] - b["y"]) ** 2 < ((a["s"] + b["s"]) / 2) ** 2 * .85: bad.append(f"{tag}: two pictures overlap"); break
    for it in s["items"]:
        if not (it["s"] / 2 <= it["x"] <= s["w"] - it["s"] / 2 and it["s"] / 2 <= it["y"] <= s["h"] - it["s"] / 2): bad.append(f"{tag}: a picture leaves the scene"); break


def diffs_of(a, b):
    """Ids that differ between scene A and scene B: missing, swapped or added."""
    ia, ib = {it["id"]: it for it in a}, {it["id"]: it for it in b}
    return sorted([i for i in ia if i not in ib] + [i for i in ia if i in ib and ia[i]["obj"] != ib[i]["obj"]] + [i for i in ib if i not in ia])


def g_spot_diff(ctx, title, items=None, diffs=None, size=None):
    rng = ctx.rng
    n = bv(items or {"prek": 8, "k": 12, "1": 17, "2": 22}, ctx.band); nd = bv(diffs or {"prek": 2, "k": 3, "1": 5, "2": 6}, ctx.band)
    s0 = bv(size or {"prek": 66, "k": 58, "1": 50, "2": 44}, ctx.band)
    W_, H_ = (BIG_W - 22) // 2, BIG_H - 50
    pool = _words(ctx, 3, 12, k=n + nd)
    if len(pool) < 6: raise ValueError("spot_diff: too few pictures")
    base = [rng.choice(pool) for _ in range(n)]
    extra_pool = [p for p in pool if p not in base] or pool
    sizes = [int(s0 * rng.choice((0.9, 1.0, 1.1))) for _ in range(n + 2)]
    for _ in range(30):
        try: pos = scatter(rng, sizes, W_, H_, gap=6); break
        except ValueError: sizes = [int(s * .94) for s in sizes]
    else: raise ValueError("spot_diff: scene too crowded")
    A = [{"id": i, "obj": base[i], "x": round(pos[i][0]), "y": round(pos[i][1]), "s": sizes[i]} for i in range(n)]
    B_ = [dict(it) for it in A]
    kinds = ["missing", "swapped", "added"] * 3; rng.shuffle(kinds)
    order = rng.sample(range(n), min(n, nd)); marks = []
    extra_slots = [pos[n], pos[n + 1]]
    for k, kind in enumerate(kinds[:nd]):
        if kind == "added" and extra_slots:
            x, y = extra_slots.pop(); s = sizes[n + len(extra_slots)]
            B_.append({"id": 100 + k, "obj": rng.choice(extra_pool), "x": round(x), "y": round(y), "s": s}); marks.append({"x": round(x), "y": round(y), "s": s}); continue
        i = order.pop() if order else None
        if i is None: continue
        tgt = next(it for it in B_ if it["id"] == i)
        marks.append({"x": tgt["x"], "y": tgt["y"], "s": tgt["s"]})
        if kind == "swapped":
            tgt["obj"] = rng.choice([p for p in pool if p != tgt["obj"] and ctx.name(p) != ctx.name(tgt["obj"])])
        else:
            B_.remove(tgt)
    if len(diffs_of(A, B_)) != nd: raise ValueError("spot_diff: could not make the differences")
    return {"type": "spot_diff", "title": title, "w": W_, "h": H_, "a": A, "b": B_, "marks": marks, "n": nd}


def blk_spot_diff(sec, key):
    def panel(items, lab, mark):
        m = "".join(f'<i class="hp-r" style="width:{k["s"] + 16}px;height:{k["s"] + 16}px;left:{k["x"] - (k["s"] + 16) / 2:.0f}px;top:{k["y"] - (k["s"] + 16) / 2:.0f}px"></i>' for k in sec["marks"]) if mark else ""
        return f'<div class="sdf-p"><div class="sdf-s lx" style="width:{sec["w"]}px;height:{sec["h"]}px">{_scene_items(items)}{m}</div></div>'
    boxes = "".join('<u></u>' for _ in range(sec["n"]))
    return (f'<div class="sdf"><div class="sdf-row">{panel(sec["a"], "A", False)}{panel(sec["b"], "B", key)}</div>'
            f'<div class="sdf-chk"><b>Find {sec["n"]} differences.</b> Circle them in the second picture. {boxes}</div></div>')


def v_spot_diff(s, tag, bad):
    found = diffs_of(s["a"], s["b"])
    if len(found) != s["n"] or len(s["marks"]) != s["n"]: bad.append(f"{tag}: {len(found)} real differences but the page says {s['n']}")
    ids = [it["id"] for it in s["a"]]
    if len(set(ids)) != len(ids): bad.append(f"{tag}: duplicate picture ids")
    for pane in (s["a"], s["b"]):
        for x, y in itertools.combinations(pane, 2):
            if (x["x"] - y["x"]) ** 2 + (x["y"] - y["y"]) ** 2 < ((x["s"] + y["s"]) / 2) ** 2 * .85: bad.append(f"{tag}: two pictures overlap"); return
    from .mstheme import NAMES
    ia = {it["id"]: it for it in s["a"]}
    for it in s["b"]:
        if it["id"] in ia and ia[it["id"]]["obj"] != it["obj"] and NAMES.get(ia[it["id"]]["obj"]) == NAMES.get(it["obj"]): bad.append(f"{tag}: a swapped picture looks the same")


# ================================================================ logic grid
def logic_solutions(n, clues):
    """All assignments person -> thing (permutations) that satisfy every clue (person, thing, True/False)."""
    return [p for p in itertools.permutations(range(n)) if all((p[a] == b) == yes for a, b, yes in clues)]


def g_logic_grid(ctx, title, n=None):
    rng = ctx.rng
    n = bv(n or {"k": 3, "1": 3, "2": 4}, ctx.band)
    pics = [p for p in _words(ctx, 3, 8, k=n + 2)][:n]
    if len(pics) < n: raise ValueError("logic_grid: too few things")
    people = rng.sample(KID_NAMES, n)
    sol = list(range(n)); rng.shuffle(sol)
    true_pos = [(i, sol[i], True) for i in range(n)]
    true_neg = [(i, j, False) for i in range(n) for j in range(n) if sol[i] != j]
    for _ in range(300):
        clues = []
        pos_n = 1 if n == 3 and ctx.band != "k" else (2 if ctx.band == "k" else 1)
        clues += rng.sample(true_pos, pos_n)
        pool = [c for c in true_neg if c not in clues]; rng.shuffle(pool)
        for c in pool:
            clues.append(c)
            if len(logic_solutions(n, clues)) == 1: break
        else: continue
        if len(logic_solutions(n, clues)) == 1 and len(clues) <= n + 2:
            for c in list(clues):                       # drop clues that are not needed
                rest = [x for x in clues if x is not c]
                if len(logic_solutions(n, rest)) == 1 and len(rest) >= 2: clues = rest
            break
    else: raise ValueError("logic_grid: no unique puzzle")
    rng.shuffle(clues)
    text = [f'{people[a]} {"has" if yes else "does not have"} the {ctx.name(pics[b])}.' for a, b, yes in clues]
    return {"type": "logic_grid", "title": title, "people": people, "things": pics, "clues": text,
            "facts": [[a, b, yes] for a, b, yes in clues], "solution": sol, "cell": {3: 128, 4: 102}[n]}


CHECK = f'<svg width="46" height="46" viewBox="0 0 24 24"><path d="M4 12.5l5 5L20 6" fill="none" stroke="{ACC}" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/></svg>'


def blk_logic_grid(sec, key):
    n, cs = len(sec["people"]), sec["cell"]
    head = "".join(f'<span class="plg-h" style="width:{cs}px;height:{cs}px">{img(p, area=cs * .62, cls="pic")}</span>' for p in sec["things"])
    rows = ""
    for i, name in enumerate(sec["people"]):
        cells = "".join(f'<span class="plg-c" style="width:{cs}px;height:{cs}px">{CHECK if key and sec["solution"][i] == j else ""}</span>' for j in range(n))
        rows += f'<div class="plg-r"><span class="plg-n" style="height:{cs}px">{esc(name)}</span>{cells}</div>'
    clues = "".join(f'<li>{esc(t)}</li>' for t in sec["clues"])
    return (f'<div class="plg"><ol class="plg-cl">{clues}</ol><div class="plg-g lx"><div class="plg-r"><span class="plg-n"></span>{head}</div>{rows}</div></div>')


def v_logic_grid(s, tag, bad):
    n = len(s["people"])
    if len(s["things"]) != n or sorted(s["solution"]) != list(range(n)): bad.append(f"{tag}: not a one-to-one puzzle"); return
    facts = [tuple(f) for f in s["facts"]]
    sols = logic_solutions(n, facts)
    if sols != [tuple(s["solution"])]: bad.append(f"{tag}: the clues give {len(sols)} answers, must give exactly the solution")
    if len(s["clues"]) != len(facts): bad.append(f"{tag}: clue text and facts disagree"); return
    from .mstheme import NAMES
    for t, (a, b, yes) in zip(s["clues"], facts):
        want = f'{s["people"][a]} {"has" if yes else "does not have"} the {NAMES.get(s["things"][b], s["things"][b])}.'
        if t != want: bad.append(f"{tag}: clue '{t}' does not say its fact")
    if len({NAMES.get(p) for p in s["things"]}) != n: bad.append(f"{tag}: two things have the same name")


# ================================================================ CSS, registration
CSS = """
.psd{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:12px;height:100%}
.psd-g{display:grid;border:4px solid #222;border-radius:6px;background:#fff}
.psd-c{display:flex;align-items:center;justify-content:center;border:1.5px solid #9a9a9a;box-sizing:border-box}
.psd-a{background:#fdf0f0}
.psd-bank{display:flex;align-items:center;gap:14px;font-size:15px;font-weight:700}
.psd-bank i{font-style:normal}.psd-b{display:flex;align-items:center;justify-content:center;min-width:44px;height:44px;border:2px dashed #222;border-radius:10px;padding:0 6px}
.pcw{display:flex;align-items:center;justify-content:space-between;gap:16px;height:100%}
.pcw-g{display:grid;flex:none;border-collapse:collapse}
.pcw-c{position:relative;display:flex;align-items:center;justify-content:center;border:2px solid #222;background:#fff;box-sizing:border-box;margin:-1px 0 0 -1px}
.pcw-c i{position:absolute;left:3px;top:1px;font-size:12px;font-weight:700;font-style:normal}.pcw-e{display:block}
.pcw-clues{display:flex;gap:14px;flex:none;width:232px}.pcw-clues>div{flex:1}
.pcw-clues h4{margin:0 0 4px;font-size:15px}.pcw-q{display:flex;align-items:center;gap:6px;margin-bottom:6px}.pcw-q b{font-size:17px;min-width:18px}
.pws{display:grid;gap:4px;height:100%}
.pws-r{display:flex;align-items:center;gap:12px;border-bottom:1.5px dashed #bbb;padding:0 4px}
.pws-tl{display:flex;gap:6px}.pws-t{display:flex;align-items:center;justify-content:center;width:var(--wsz);height:var(--wsz);border:2.5px solid #222;border-radius:9px;font-weight:700;font-size:calc(var(--wsz) * .6);background:#fff}
.pws-ar{font-size:26px;font-weight:700}.pws-bx{display:flex;gap:5px;margin-left:auto}
.pws-b{display:flex;align-items:center;justify-content:center;width:var(--wsz);height:var(--wsz);border:2.5px solid #222;border-radius:6px;background:#fff;font-size:calc(var(--wsz) * .6);font-weight:700}
.cr{display:flex;flex-direction:column;justify-content:space-between;gap:10px;height:100%}
.cr-key{display:flex;flex-wrap:wrap;align-items:center;gap:6px;border:2px dashed #222;border-radius:12px;padding:6px 10px}
.cr-t{font-weight:700;font-size:17px;margin-right:8px}.cr-k{display:flex;flex-direction:column;align-items:center;min-width:36px;line-height:1.15}
.cr-k b{font-size:22px}.cr-k i{font-style:normal;font-size:18px;border-top:1.5px solid #222;padding:0 4px;font-weight:700}
.cr-msgs{display:flex;flex-direction:column;justify-content:space-around;gap:6px;flex:1}
.cr-m{display:flex;flex-wrap:wrap;gap:6px 22px}.cr-w{display:flex;align-items:flex-end}
.cr-c{display:flex;flex-direction:column;align-items:center;margin:0 2px}.cr-c i{font-style:normal;font-size:18px;font-weight:700;color:#444}
.cr-c b{display:flex;align-items:center;justify-content:center;width:100%;flex:1;border:2.5px solid #222;border-radius:6px;background:#fff;font-size:28px}.cr-p{font-size:30px;font-weight:700;align-self:flex-end}
.hp{display:flex;flex-direction:column;align-items:center;gap:8px;height:100%}
.hp-s,.sdf-s{position:relative;border:2.5px solid #222;border-radius:12px;background:#fff;flex:none}
.hp-i{position:absolute;display:flex;align-items:center;justify-content:center}
.hp-r{position:absolute;border:3.5px solid var(--acc);border-radius:50%;box-sizing:border-box}
.hp-strip{display:flex;justify-content:space-around;align-items:center;width:100%;gap:10px;border:2px dashed #222;border-radius:12px;padding:5px 8px}
.hp-t{display:flex;align-items:center;gap:6px;font-size:15px}.hp-t u{width:14px;height:14px;border:2px solid #222;border-radius:3px;display:inline-block}
.sdf{display:flex;flex-direction:column;align-items:center;gap:8px;height:100%}.sdf-row{display:flex;gap:14px}
.sdf-chk{display:flex;align-items:center;gap:6px;font-size:16px}.sdf-chk u{width:16px;height:16px;border:2px solid #222;border-radius:4px;display:inline-block}
.plg{display:flex;align-items:center;justify-content:space-between;gap:16px;height:100%}
.plg-cl{margin:0;padding-left:26px;flex:1;font-size:22px;font-weight:600;line-height:1.35}.plg-cl li{margin-bottom:12px}
.plg-g{flex:none}.plg-r{display:flex}.plg-n{display:flex;align-items:center;justify-content:center;width:80px;font-weight:700;font-size:21px}
.plg-h{display:flex;align-items:center;justify-content:center;border:2px solid #222;background:#fff;box-sizing:border-box;margin:-1px 0 0 -1px}
.plg-c{display:flex;align-items:center;justify-content:center;border:2px solid #222;box-sizing:border-box;margin:-1px 0 0 -1px;font-size:44px}
"""

BLOCKS = {"sudoku": blk_sudoku, "crossword": blk_crossword, "word_scramble": blk_word_scramble, "cryptogram": blk_cryptogram,
          "hidden_pics": blk_hidden_pics, "spot_diff": blk_spot_diff, "logic_grid": blk_logic_grid}
VALIDATORS = {"sudoku": v_sudoku, "crossword": v_crossword, "word_scramble": v_word_scramble, "cryptogram": v_cryptogram,
              "hidden_pics": v_hidden_pics, "spot_diff": v_spot_diff, "logic_grid": v_logic_grid}
GENERATORS = {"sudoku": g_sudoku, "crossword": g_crossword, "word_scramble": g_word_scramble, "cryptogram": g_cryptogram,
              "hidden_pics": g_hidden_pics, "spot_diff": g_spot_diff, "logic_grid": g_logic_grid}
# blocks that may fill the one big box: the new ones plus the older blocks that scale up (maze, color_code ...)
PUZZLE_BLOCKS = set(BLOCKS) | {"maze", "color_code", "word_grid", "dot_path"}


def register() -> None:
    MS.BLOCKS.update(BLOCKS)
    MS.VALIDATORS.update(VALIDATORS)
    MS.PUZZLE_BLOCKS.update(PUZZLE_BLOCKS)
    if CSS not in MS.EXTRA_CSS:
        MS.EXTRA_CSS.append(CSS)
