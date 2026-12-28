"""More multi-section blocks (Dec 2026): one template for EVERY activity type.

Each block is one function (spec section -> HTML, key=True draws the answers), one validator and its CSS. They register
into multisection.BLOCKS / VALIDATORS / EXTRA_CSS when this module is imported (multisection imports it at the end).

  choice   : pick_word (circle the right word), pick_pic (circle the right picture), odd_one, yes_no2, match_pairs
  sorting  : sort_cols (write or draw a line into groups), pic_find (color every ...), size_order
  phonics  : clap, word_add, word_blank, label_pics, letter_strip, word_grid (word search)
  writing  : write_lines, draw_write, trace_big
  visual   : maze, trace_path, pattern, order_steps, position, color_code, code_pics, dot_path
  shapes   : shape_find, shape_trace, shape_sides
  maths    : story_problem, pic_graph, bar_graph, graph_q, measure, coins, array
  custom   : custom_art (a custom_svg activity's own drawing, as one box)
Every validator re-derives the answer from mswords' curated tables (rhyme by sound, syllables, blends ...), never from
the planner, so a wrong page is refused before it is drawn.
"""
from __future__ import annotations

import math
import random
import re

from . import multisection as MS
from . import mswords as W
from .common import esc

img, ring, num_box = MS.img, MS.ring, MS.num_box
ACC, INK = MS.ACCENT, MS.INK


def _name(p: str) -> str:
    from .mstheme import NAMES
    return NAMES.get(p, p.replace("_", " "))


def _exists(n: str) -> bool:
    return any((d / f"{n}.png").is_file() for d in MS.CLIP_DIRS)


def _plural_word(w: str) -> str:
    if w.endswith(("s", "x", "ch", "sh")): return w + "es"
    if w.endswith("y") and w[-2:-1] not in "aeiou": return w[:-1] + "ies"
    if w.endswith("f"): return w[:-1] + "ves"
    return w + "s"


def _ans(text, key: bool) -> str:
    return f'<span class="ans">{esc(str(text))}</span>' if key else ""


def _tok(t, size=34) -> str:
    """A choice token: a picture name (has clipart) or plain text."""
    if isinstance(t, dict) and t.get("obj"):
        return img(t["obj"], area=t.get("size", size), cls="pic")
    return f'<span class="tx">{esc(str(t))}</span>'


# ================================================================ choice blocks
def blk_pick_word(sec, key):
    """rows: [prompt picture and/or word] -> 2-3 words to circle."""
    rows = []
    for it in sec["items"]:
        lead = ""
        if it.get("obj"):
            lead += img(it["obj"], area=sec.get("size", 40), cls="pic")
        if it.get("prompt"):
            lead += f'<span class="pw-p">{esc(it["prompt"])}</span>'
        ch = "".join('<span class="pw-c lx">%s%s</span>' % (esc(str(c)), ring(key and c == it["answer"])) for c in it["choices"])
        rows.append(f'<div class="pw-row"><div class="pw-lead">{lead}</div><span class="pw-arrow">&#10148;</span><div class="pw-ch">{ch}</div></div>')
    return '<div class="pw">%s</div>' % "".join(rows)


def blk_pick_pic(sec, key):
    rows = []
    sz = sec.get("size", 36)
    for it in sec["items"]:
        lead = img(it["obj"], area=sz + 4, cls="pic") if it.get("obj") else f'<span class="pw-p">{esc(it.get("prompt", ""))}</span>'
        if it.get("obj") and it.get("label"):
            lead = f'<div class="pp-lab">{lead}<span>{esc(it["label"])}</span></div>'
        ch = "".join('<span class="pp-c">%s%s</span>' % (img(c, area=sz, cls="pic"), ring(key and c == it["answer"])) for c in it["pics"])
        rows.append(f'<div class="pw-row"><div class="pw-lead pp-lead">{lead}</div><span class="pw-arrow">&#10148;</span><div class="pw-ch">{ch}</div></div>')
    return '<div class="pw">%s</div>' % "".join(rows)


def blk_odd_one(sec, key):
    rows = []
    sz = sec.get("size", 38)
    for it in sec["items"]:
        cells = ""
        for i, p in enumerate(it["pics"]):
            flip = " flip" if i in it.get("flip", []) else ""
            cells += '<span class="pp-c%s">%s%s</span>' % (flip, img(p, area=sz, cls="pic"), ring(key and i == it["answer"]))
        rows.append(f'<div class="oo-row">{cells}</div>')
    return '<div class="pw">%s</div>' % "".join(rows)


def blk_yes_no2(sec, key):
    rows = []
    for it in sec["items"]:
        if it.get("pos"):
            body = '<span class="yn-pair">%s<span class="yn-s">%s</span></span>' % (scene(it["obj"], it["pos"], 84, 70), esc(it["text"]))
        elif it.get("pics"):
            body = '<span class="yn-pair">%s<span class="yn-and">&amp;</span>%s</span>' % tuple(img(p, area=sec.get("size", 34), cls="pic") for p in it["pics"])
        elif it.get("obj"):
            body = '<span class="yn-pair">%s<span class="yn-s">%s</span></span>' % (img(it["obj"], area=sec.get("size", 34), cls="pic"), esc(it.get("text", "")))
        else:
            body = f'<span class="yn-s">{esc(it["text"])}</span>'
        yn = "".join('<span class="yn-o lx">%s%s</span>' % (w, ring(key and (w == "yes") == it["answer"])) for w in ("yes", "no"))
        rows.append(f'<div class="yn2-row">{body}<span class="yn-opts">{yn}</span></div>')
    return '<div class="yn2">%s</div>' % "".join(rows)


def blk_match_pairs(sec, key):
    L = [f'<div class="mp-cell">{_tok(x, sec.get("size", 34))}</div>' for x in sec["left"]]
    R = [f'<div class="mp-cell">{_tok(x, sec.get("size", 34))}</div>' for x in sec["right"]]
    return MS._match(L, R, [(i, j) for i, j in enumerate(sec["pairs"])], sec.get("row_h", 40), key, sec.get("left_w", 104), sec.get("right_w", 104))


# ================================================================ sorting blocks

def blk_sentence_pick(sec, key):
    """Read the sentence, circle the picture it names."""
    rows = []
    for it in sec["items"]:
        pics = "".join('<span class="sp-pic">%s</span>' % img(p, area=sec.get("size", 34), cls="pic" + (" key" if key and p == it["answer"] else ""))
                       for p in it["choices"])
        rows.append('<div class="sp-row"><span class="tx">%s</span><span class="sp-pics">%s</span></div>' % (esc(it["sentence"]), pics))
    return '<div class="sp">%s</div>' % "".join(rows)


def v_sentence_pick(s, tag, bad):
    for it in s.get("items") or []:
        if it.get("answer") not in (it.get("choices") or []):
            bad.append(f"{tag}: the answer picture is not among the choices")
        if len(set(it.get("choices") or [])) != len(it.get("choices") or []):
            bad.append(f"{tag}: a picture is offered twice")

def blk_sort_cols(sec, key):
    """Two (or three) groups. mode write: a word bank above, lines under each heading. mode line: pictures on the left,
    group boxes on the right, draw a line from each picture to its group."""
    heads, bank, members = sec["heads"], sec["bank"], sec["members"]     # members[i] = head index of bank[i]
    if sec.get("mode") == "line":
        sz = sec.get("size", 34)
        n, m = len(bank), len(heads)
        H = sec.get("h", 132)
        rh, gh = H / n, H / m
        left = "".join(f'<div class="sc-pic" style="height:{rh:.1f}px">{_tok(b, sz)}<b class="dot"></b></div>' for b in bank)
        right = "".join(f'<div class="sc-grp" style="height:{gh - 8:.1f}px"><b class="dot"></b><span>{esc(h)}</span></div>' for h in heads)
        lines = ""
        if key:
            for i, j in enumerate(members):
                lines += ('<line x1="0" y1="%.1f" x2="100" y2="%.1f" stroke="%s" stroke-width="3" stroke-linecap="round" vector-effect="non-scaling-stroke"/>'
                          % (rh * i + rh / 2, gh * j + gh / 2, ACC))
        svg = f'<svg class="m-lines" viewBox="0 0 100 {H:.0f}" preserveAspectRatio="none">{lines}</svg>'
        return (f'<div class="srt-line" style="height:{H}px"><div class="sc-l">{left}</div><div class="m-mid">{svg}</div>'
                f'<div class="sc-r" style="gap:8px">{right}</div></div>')
    toks = "".join(f'<span class="wb-w">{_tok(b, 26)}</span>' for b in bank)
    cols = ""
    for j, h in enumerate(heads):
        mine = [b for b, m in zip(bank, members) if m == j]
        nl = sec.get("lines", max(1, max(members.count(k) for k in range(len(heads)))))
        lines = "".join('<div class="ws-line">%s</div>' % (_ans(mine[i] if isinstance(mine[i], str) else _name(mine[i]["obj"]), True) if key and i < len(mine) else "")
                        for i in range(nl))
        cols += f'<div class="ws-col"><div class="ws-head sc-head">{esc(h)}</div>{lines}</div>'
    return (f'<div class="sc-w"><div class="sc-bank">{toks}</div>'
            f'<div class="ws-cols" style="grid-template-columns:repeat({len(heads)},1fr)">{cols}</div></div>')


def blk_pic_find(sec, key):
    cells = "".join('<span class="pf-c">%s%s</span>' % (img(p, area=sec.get("size", 32), cls="pic"), ring(key and i in sec["targets"]))
                    for i, p in enumerate(sec["pics"]))
    lead = ""
    if sec.get("obj"):
        lead = f'<div class="pf-t">{img(sec["obj"], area=40, cls="pic")}<span>{esc(sec.get("label", ""))}</span></div>'
    elif sec.get("label"):
        lead = f'<div class="pf-t pf-tx"><b>{esc(sec["label"])}</b></div>'
    cols = sec.get("cols", 4)
    return f'<div class="pf">{lead}<div class="pf-g" style="grid-template-columns:repeat({cols},1fr)">{cells}</div></div>'


def blk_size_order(sec, key):
    rows = []
    for it in sec["items"]:
        cells = ""
        for k, a in enumerate(it["sizes"]):
            rank = sorted(it["sizes"]).index(a) + 1
            if it.get("ask") in ("biggest", "smallest"):
                win = a == (max(it["sizes"]) if it["ask"] == "biggest" else min(it["sizes"]))
                cells += '<span class="so-c pp-c">%s%s</span>' % (img(it["obj"], area=a, cls="pic"), ring(key and win))
            else:
                cells += '<span class="so-c"><span class="so-p">%s</span>%s</span>' % (img(it["obj"], area=a, cls="pic"), num_box(rank, key, 34, 30, 19))
        pill = f'<span class="pill">{esc(it["ask"])}</span>' if it.get("ask") in ("biggest", "smallest") else ""
        rows.append(f'<div class="so-row">{pill}{cells}</div>')
    return '<div class="so">%s</div>' % "".join(rows)


# ================================================================ phonics blocks
def blk_clap(sec, key):
    cells = []
    for it in sec["items"]:
        n = _claps(it)
        if sec.get("mode") == "write":
            foot = num_box(n, key, 38, 32, 20)
        else:
            foot = '<span class="cl-dots">%s</span>' % "".join('<i class="cl-d%s"></i>' % (" on" if key and i < n else "") for i in range(sec.get("max", 3)))
        cells.append(f'<div class="cl-cell">{img(it["obj"], area=sec.get("size", 40), cls="pic")}{foot}</div>')
    return f'<div class="cl" style="grid-template-columns:repeat({min(len(cells), sec.get("cols", 4))},1fr)">{"".join(cells)}</div>'


def blk_word_add(sec, key):
    rows = []
    for it in sec["items"]:
        parts = '<span class="plus">+</span>'.join(f'<span class="wa-p lx">{esc(p)}</span>' for p in it["parts"])
        rows.append(f'<div class="sb-row">{parts}<span class="eq">=</span><span class="sb-line wa-line">{_ans(it["word"], key)}</span></div>')
    return '<div class="sb">%s</div>' % "".join(rows)


def blk_word_blank(sec, key):
    rows = []
    for it in sec["items"]:
        w, a, b = it["word"], it["blank"][0], it["blank"][1]
        pic = img(it["obj"], area=sec.get("size", 36), cls="pic") if it.get("obj") else ""
        letters = esc(w[:a]) + '<span class="wbk lx">%s</span>' % _ans(w[a:b], key) + esc(w[b:])
        rows.append(f'<div class="wbl-row">{pic}<span class="wbl-w">{letters}</span></div>')
    bank = ""
    if sec.get("bank"):
        bank = '<div class="fb wbl-bank">%s</div>' % "".join(f'<span class="fb-w">{esc(x)}</span>' for x in sec["bank"])
    return f'<div class="wbl">{bank}<div class="wbl-g">{"".join(rows)}</div></div>'


def blk_label_pics(sec, key):
    if sec.get("trace"):
        cells = "".join(f'<div class="lp-cell">{img(p, area=sec.get("size", 44), cls="pic")}<span class="lp-line lp-tr"><span class="tb-t" style="font-size:30px">{esc(_name(p))}</span></span></div>'
                        for p in sec["pics"])
    else:
        cells = "".join(f'<div class="lp-cell">{img(p, area=sec.get("size", 44), cls="pic")}<span class="lp-line">{_ans(_label_name(sec, p), key)}</span></div>'
                        for p in sec["pics"])
    bank = ""
    if sec.get("labels") and not sec.get("trace"):
        words = " · ".join(sorted(_label_name(sec, p) for p in sec["pics"]))
        bank = f'<div class="lp-bank"><b>Word Bank:</b> {esc(words)}</div>'
    cls = "lp lp-authored" if bank else "lp"
    return f'<div class="{cls}" style="grid-template-columns:repeat({sec.get("cols", 2)},1fr)">{bank}{cells}</div>'


def blk_letter_strip(sec, key):
    rows = []
    for it in sec["items"]:
        s, w = it["letters"], it["word"]
        i = s.index(w)
        cells = "".join(f'<span class="ls-c">{c}</span>' for c in s)
        mark = f'<i class="ls-ring" style="left:{i * 24 - 2}px;width:{len(w) * 24 + 4}px"></i>' if key else ""
        lead = img(it["obj"], area=30, cls="pic") if it.get("obj") else f'<b class="ls-w">{esc(w)}</b>'
        rows.append(f'<div class="ls-row"><span class="ls-lead">{lead}</span><span class="ls-s lx">{cells}{mark}</span></div>')
    return '<div class="ls">%s</div>' % "".join(rows)


def grid_find(grid: list[str], word: str) -> list[tuple[int, int, int, int]]:
    """Every place a word reads in the grid, in all 8 directions: (row, col, dr, dc)."""
    out = []
    R, C = len(grid), len(grid[0])
    for r in range(R):
        for c in range(C):
            for dr, dc in ((0, 1), (1, 0), (1, 1), (-1, 1), (0, -1), (-1, 0), (-1, -1), (1, -1)):
                ok = True
                for k, ch in enumerate(word):
                    rr, cc = r + dr * k, c + dc * k
                    if not (0 <= rr < R and 0 <= cc < C) or grid[rr][cc] != ch:
                        ok = False; break
                if ok: out.append((r, c, dr, dc))
    return out


def blk_word_grid(sec, key):
    g = sec["grid"]; R, C = len(g), len(g[0]); cs = sec.get("cell", 24)
    cells = "".join(f'<span class="wg-c" style="width:{cs}px;height:{cs}px">{ch.upper() if sec.get("upper") else ch}</span>' for row in g for ch in row)
    marks = ""
    if key:
        for w in sec["words"]:
            r, c, dr, dc = grid_find(g, w)[0]
            r2, c2 = r + dr * (len(w) - 1), c + dc * (len(w) - 1)
            x1, y1, x2, y2 = (c + .5) * cs, (r + .5) * cs, (c2 + .5) * cs, (r2 + .5) * cs
            marks += f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{ACC}" stroke-opacity=".45" stroke-width="{cs * .72:.0f}" stroke-linecap="round"/>'
    svg = f'<svg class="wg-svg" width="{C * cs}" height="{R * cs}">{marks}</svg>'
    words = "".join(f'<span class="wg-w">{img(o, area=26, cls="pic") if o else ""}<b>{esc(w)}</b></span>'
                    for w, o in zip(sec["words"], sec.get("pics") or [None] * len(sec["words"])))
    return (f'<div class="wg{" wg-big" if sec.get("big") else ""}"><div class="wg-box lx" style="width:{C * cs}px;height:{R * cs}px;grid-template-columns:repeat({C},{cs}px);font-size:{max(16, round(cs * .58))}px">{svg}{cells}</div>'
            f'<div class="wg-bank"><div class="wb-t">Find these words</div><div class="wg-ws">{words}</div></div></div>')


# ================================================================ writing blocks
def blk_write_lines(sec, key):
    lines = ""
    samples = sec.get("samples") or []
    for i in range(sec.get("lines", 2)):
        pre = f'<span class="wl-n">{i + 1}.</span>' if sec.get("numbered") else ""
        st = esc(sec["starters"][i]) + " " if sec.get("starters") and i < len(sec["starters"]) and sec["starters"][i] else ""
        lines += f'<div class="wl-line">{pre}<span class="wl-st">{st}</span><span class="wl-fill">{_ans(samples[i], key) if i < len(samples) else ""}</span></div>'
    pic = img(sec["obj"], area=sec.get("size", 50), cls="pic") if sec.get("obj") else ""
    prompt = f'<div class="wl-pr">{esc(sec["prompt"])}</div>' if sec.get("prompt") else ""
    return f'<div class="wl">{pic}<div class="wl-body">{prompt}{lines}</div></div>'


def blk_draw_write(sec, key):
    pic = img(sec["sample_obj"], area=50, cls="pic") if key and sec.get("sample_obj") else (_ans(sec.get("sample_text", ""), True) if key else "")
    line = ""
    if sec.get("line", True):
        line = f'<div class="wd-top"><span>{esc(sec.get("label", "Write:"))}</span><span class="wd-line">{_ans(sec.get("sample", ""), key)}</span></div>'
    return f'<div class="wd dw"><div class="wd-box">{pic}</div>{line}</div>'


def blk_trace_big(sec, key):
    if sec.get("rows_layout"):
        fs = sec.get("fs", 24)
        rows = []
        for it in sec["items"]:
            t = esc(str(it["text"]))
            wr = (f'<span class="tb-copy" style="font-size:{max(14, fs - 6)}px">{_ans(it["text"], key)}</span>'
                  if sec.get("write") else "")
            rows.append(f'<div class="tb-row"><span class="tb-t" style="font-size:{fs}px">{t}</span>{wr}</div>')
        cls = " tb-st" if sec.get("rows_layout") == "stack" else (" tb-cp" if sec.get("write") else "")
        return f'<div class="tb-rows{cls}">{"".join(rows)}</div>'
    cells = []
    for it in sec["items"]:
        t = esc(str(it["text"]))
        cnt = MS.group(it["obj"], it["n"], sec.get("osize", 22), 5, 3) if it.get("obj") else ""
        wr = f'<span class="tb-line">{_ans(it["text"], key)}</span>' if sec.get("write") else ""
        cells.append(f'<div class="tb-cell">{cnt}<span class="tb-t" style="font-size:{sec.get("fs", 40)}px">{t}</span>{wr}</div>')
    return f'<div class="tb" style="grid-template-columns:repeat({sec.get("cols", len(cells))},1fr)">{"".join(cells)}</div>'


# ================================================================ visual blocks
def maze_cells(cols: int, rows: int, seed: int) -> dict:
    """A perfect maze (one path between any two cells): {(c, r): set of open neighbours}."""
    rng = random.Random(seed)
    openings = {(c, r): set() for c in range(cols) for r in range(rows)}
    stack, seen = [(0, 0)], {(0, 0)}
    while stack:
        c, r = stack[-1]
        nb = [(c + dc, r + dr) for dc, dr in ((1, 0), (-1, 0), (0, 1), (0, -1)) if (c + dc, r + dr) in openings and (c + dc, r + dr) not in seen]
        if not nb:
            stack.pop(); continue
        n = rng.choice(nb); openings[(c, r)].add(n); openings[n].add((c, r)); seen.add(n); stack.append(n)
    return openings


def maze_path(op: dict, a, b) -> list:
    prev, q = {a: None}, [a]
    while q:
        x = q.pop(0)
        if x == b: break
        for n in op[x]:
            if n not in prev: prev[n] = x; q.append(n)
    out, x = [], b
    while x is not None: out.append(x); x = prev.get(x)
    return out[::-1]


def blk_maze(sec, key):
    cols, rows, cs = sec["cols"], sec["rows"], sec.get("cell", 20)
    op = maze_cells(cols, rows, sec["seed"])
    W_, H_ = cols * cs, rows * cs
    segs = []
    for (c, r), o in op.items():
        x, y = c * cs, r * cs
        if (c, r - 1) not in o and not (r == 0 and c == 0): segs.append((x, y, x + cs, y))
        if (c - 1, r) not in o and not (c == 0 and r == 0): segs.append((x, y, x, y + cs))
    segs += [(W_, 0, W_, H_ - cs), (0, H_, W_, H_)]
    walls = "".join(f'M{a} {b}L{c} {d}' for a, b, c, d in segs)
    path = ""
    if key:
        pts = maze_path(op, (0, 0), (cols - 1, rows - 1))
        d = f"M{-cs * .4:.1f} {cs / 2:.1f}" + "".join(f"L{(c + .5) * cs:.1f} {(r + .5) * cs:.1f}" for c, r in pts) + f"L{W_ + cs * .4:.1f} {H_ - cs / 2:.1f}"
        path = f'<path d="{d}" fill="none" stroke="{ACC}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>'
    svg = (f'<svg class="mz-svg" width="{W_ + 4}" height="{H_ + 4}" viewBox="-2 -2 {W_ + 4} {H_ + 4}" style="overflow:visible">'
           f'<path d="{walls}" stroke="{INK}" stroke-width="2.2" stroke-linecap="round" fill="none"/>{path}</svg>')
    s = sec.get("size", 38)
    return (f'<div class="mz"><div class="mz-end" style="align-self:flex-start">{img(sec["start"], area=s, cls="pic")}</div>{svg}'
            f'<div class="mz-end" style="align-self:flex-end">{img(sec["goal"], area=s, cls="pic")}</div></div>')


def _path_d(kind: str, w: float, h: float) -> str:
    y = h / 2
    if kind == "zigzag":
        n = 6; return f"M0 {y}" + "".join(f"L{w * (i + 1) / n:.1f} {(y - h * .32) if i % 2 == 0 else (y + h * .32):.1f}" for i in range(n - 1)) + f"L{w} {y}"
    if kind == "wave":
        return f"M0 {y}" + "".join(f"Q{w * (i + .5) / 4:.1f} {(y - h * .45) if i % 2 == 0 else (y + h * .45):.1f} {w * (i + 1) / 4:.1f} {y}" for i in range(4))
    if kind == "loop":
        return f"M0 {y}C{w * .2} {y - h * .5},{w * .35} {y + h * .5},{w * .5} {y}S{w * .8} {y - h * .5},{w} {y}"
    if kind == "steps":
        d = f"M0 {y + h * .3}"
        for i in range(4):
            x0 = w * i / 4; yy = y + h * .3 if i % 2 == 0 else y - h * .3
            d += f"L{x0 + w / 4:.1f} {yy:.1f}" + (f"L{x0 + w / 4:.1f} {y - h * .3 if i % 2 == 0 else y + h * .3:.1f}" if i < 3 else "")
        return d
    return f"M0 {y}L{w} {y}"


def blk_trace_path(sec, key):
    rows = []
    for it in sec["items"]:
        w, h = 150, 34
        stroke = ACC if key else "#9a9a9a"
        svg = (f'<svg width="{w}" height="{h + 8}" viewBox="0 -4 {w} {h + 8}" style="overflow:visible;flex:1"><path d="{_path_d(it["path"], w, h)}" fill="none" stroke="{stroke}" '
               f'stroke-width="3" stroke-dasharray="{"0" if key else "2 6"}" stroke-linecap="round" vector-effect="non-scaling-stroke"/></svg>')
        rows.append(f'<div class="tp-row">{img(it["start"], area=30, cls="pic")}{svg}{img(it["goal"], area=30, cls="pic")}</div>')
    return '<div class="tp">%s</div>' % "".join(rows)


PT_AVAIL = 330          # content width of a pattern box (half-width section), px
PT_SEQ_GAP, PT_ROW_GAP = 3, 6
PT_BLANK_W, PT_MIN_CELL = 40, 28
PT_CH_EXTRA = 6 + 1.5 + 4   # choice box: padding-left 6 + dashed border 1.5 + gap 4 between choices


def _tok_w(t, size) -> float:
    """Rendered width of a pattern token (same sizing rule as MS.img area=)."""
    if isinstance(t, dict) and t.get("obj"):
        size = t.get("size", size)
        ar = MS.icon(t["obj"])[1]
        w = min(size * math.sqrt(ar), size * 1.3); h = w / ar
        if h > size * 1.3: w = size * 1.3 * ar
        return w
    return 12.0 * len(str(t))


def _pattern_row_w(it, sz) -> float:
    cells = [max(PT_MIN_CELL, _tok_w(t, sz)) for t in it["seq"]] + [PT_BLANK_W]
    w = sum(cells) + PT_SEQ_GAP * (len(cells) - 1)
    if it.get("choices"):
        ch = [_tok_w(c, sz - 4) + 6 for c in it["choices"]]          # .pp-c padding 3px each side
        w += PT_ROW_GAP + PT_CH_EXTRA + sum(ch)
    return w


def _pattern_fit_size(sec, sz):
    """Shrink the pictures of a picture pattern until every row fits its box (wide art such as a cloud made PreK
    Groundhog Day rows too wide). Letter and number patterns keep their size."""
    if not any(isinstance(t, dict) for it in sec["items"] for t in list(it["seq"]) + list(it.get("choices") or [])):
        return sz
    for _ in range(12):
        if all(_pattern_row_w(it, sz) <= PT_AVAIL for it in sec["items"]) or sz <= 18:
            break
        sz = round(sz * 0.95, 2)
    return sz


def blk_pattern(sec, key):
    rows = []
    sz = _pattern_fit_size(sec, sec.get("size", 30))
    for it in sec["items"]:
        cells = "".join(f'<span class="pt-c">{_tok(t, sz)}</span>' for t in it["seq"])
        blank = f'<span class="pt-c pt-blank lx">{(_tok(it["answer"], sz) if isinstance(it["answer"], dict) else _ans(it["answer"], True)) if key else ""}</span>'
        ch = ""
        if it.get("choices"):
            ch = '<span class="pt-ch">%s</span>' % "".join(f'<span class="pp-c">{_tok(c, sz - 4)}{ring(key and c == it["answer"])}</span>' for c in it["choices"])
        rows.append(f'<div class="pt-row"><span class="pt-seq">{cells}{blank}</span>{ch}</div>')
    return '<div class="pt">%s</div>' % "".join(rows)


def blk_order_steps(sec, key):
    cells = []
    for it in sec["items"]:
        body = img(it["obj"], area=sec.get("size", 50), cls="pic") if it.get("obj") else f'<span class="os-t">{esc(it["text"])}</span>'
        cells.append(f'<div class="os-c{" os-tx" if not it.get("obj") else ""}">{body}{num_box(it["order"], key, 36, 32, 20)}</div>')
    return f'<div class="os{" os-col" if not sec["items"][0].get("obj") else ""}">{"".join(cells)}</div>'


POS_WORDS = ("on", "under", "beside", "above")


def scene(obj: str, pos: str, w: int = 100, h: int = 88) -> str:
    """A small table with the picture on / under / beside / above it ('above' floats well clear of the top)."""
    s = 26 if h >= 80 else 21
    tx, tw, ty = w * .08, w * .56, h * .6
    svg = (f'<svg width="{w}" height="{h}" class="scn-svg"><path d="M{tx} {ty}h{tw}M{tx + 6} {ty}v{h - ty - 2}M{tx + tw - 6} {ty}v{h - ty - 2}" '
           f'stroke="{INK}" stroke-width="3" stroke-linecap="round"/><path d="M2 {h - 1}H{w - 2}" stroke="#b0b0b0" stroke-width="1.5"/></svg>')
    xy = {"on": (tx + tw / 2 - s / 2, ty - s - 2), "under": (tx + tw / 2 - s / 2, h - s - 3), "beside": (tx + tw + 6, h - s - 3),
          "above": (tx + tw / 2 - s / 2, 0)}[pos]
    return f'<span class="scn" style="width:{w}px;height:{h}px">{svg}<span style="position:absolute;left:{xy[0]:.0f}px;top:{xy[1]:.0f}px">{img(obj, box=s)}</span></span>'


def blk_position(sec, key):
    cells = []
    for it in sec["items"]:
        ch = "".join(f'<span class="pw-c ps-c lx">{c}{ring(key and c == it["pos"])}</span>' for c in it["choices"])
        cells.append(f'<div class="po-cell">{scene(it["obj"], it["pos"])}<div class="po-ch">{ch}</div></div>')
    return f'<div class="po" style="grid-template-columns:repeat({len(cells)},1fr)">{"".join(cells)}</div>'


COLORS = {"red": "#e0463a", "blue": "#3d7fd9", "green": "#3fa34d", "yellow": "#f4c430", "brown": "#8b5a2b", "orange": "#f08a24", "purple": "#8e5bc8", "pink": "#f27fb2"}
MOSAICS = {
    "heart": ["0110110", "1111111", "1111111", "0111110", "0011100", "0001000"],
    "tree": ["0001000", "0011100", "0111110", "1111111", "0002000", "0002000"],
    "crown": ["1010101", "1111111", "1212121", "1111111", "0000000", "0000000"],
    "house": ["0001000", "0011100", "0111110", "0222220", "0223220", "0223220"],
    "star": ["0001000", "0011100", "1111111", "0111110", "0110110", "0100010"],
    "flower": ["0011100", "0111110", "0112110", "0111110", "0003000", "0033300"],
}


def _cc_cells(row):
    return list(row)             # a string of one-character codes, or a list of codes / sums like "3+1"


def _cc_val(text) -> str:
    return str(code_value(str(text)))


def blk_color_code(sec, key):
    g, legend = sec["grid"], sec["legend"]       # grid rows of codes (digits, or sums/differences like "3+1" that equal one)
    cs = sec.get("cell", 22)
    fs = max(12, min(30, int(cs * (.5 if max(len(str(t)) for r in g for t in _cc_cells(r)) == 1 else .3))))
    cells = ""
    for row in g:
        for t in _cc_cells(row):
            fill = COLORS[legend[_cc_val(t)]] if key else "#fff"
            cells += f'<span class="cc-cell" style="width:{cs}px;height:{cs}px;background:{fill};font-size:{fs}px">{esc(str(t))}</span>'
    leg = "".join(f'<span class="cc-lg"><b>{k}</b><i style="background:{COLORS[v]}"></i>{v}</span>' for k, v in sorted(legend.items()))
    if sec.get("legend_row"):
        return (f'<div class="ccm ccm-col"><div class="cc-grid lx" style="grid-template-columns:repeat({len(g[0])},{cs}px)">{cells}</div>'
                f'<div class="cc-leg cc-leg-row cc-leg-big">{leg}</div></div>')
    return (f'<div class="ccm"><div class="cc-grid lx" style="grid-template-columns:repeat({len(g[0])},{cs}px)">{cells}</div>'
            f'<div class="cc-leg">{leg}</div></div>')


def code_value(expr: str) -> int:
    if not re.fullmatch(r"\d+( ?[+\-] ?\d+)?", expr): raise ValueError(expr)
    return int(eval(expr))       # digits and one + or - only (checked above)


def blk_code_pics(sec, key):
    leg = "".join(f'<span class="cc-lg"><b>{k}</b><i style="background:{COLORS[v]}"></i>{v}</span>' for k, v in sorted(sec["legend"].items(), key=lambda kv: int(kv[0])))
    cells = ""
    for it in sec["items"]:
        col = sec["legend"][str(code_value(it["code"]))]
        cells += (f'<div class="cp-c">{img(it["obj"], area=sec.get("size", 34), cls="pic")}<span class="cp-code lx">{esc(it["code"])}</span>'
                  f'<span class="cp-ans">{_ans(col, key)}</span></div>')
    return f'<div class="cpx"><div class="cc-leg cc-leg-row">{leg}</div><div class="cp-g" style="grid-template-columns:repeat({sec.get("cols", 3)},1fr)">{cells}</div></div>'


DOT_SHAPES = {
    "star": [(.5, 0), (.62, .36), (1, .38), (.7, .6), (.81, 1), (.5, .77), (.19, 1), (.3, .6), (0, .38), (.38, .36)],
    "house": [(.15, 1), (.15, .45), (0, .45), (.5, 0), (1, .45), (.85, .45), (.85, 1)],
    "diamond": [(.5, 0), (1, .5), (.5, 1), (0, .5)],
    "tree": [(.5, 0), (.8, .35), (.65, .35), (.95, .7), (.58, .7), (.58, 1), (.42, 1), (.42, .7), (.05, .7), (.35, .35), (.2, .35)],
    "heart": [(.5, .25), (.68, .04), (.9, .06), (1, .3), (.88, .58), (.5, 1), (.12, .58), (0, .3), (.1, .06), (.32, .04)],
    "fish": [(0, .5), (.25, .15), (.6, .15), (.82, .42), (1, .15), (1, .85), (.82, .58), (.6, .85), (.25, .85)],
    "kite": [(.5, 0), (.85, .38), (.5, 1), (.15, .38)],
    "boat": [(0, .6), (1, .6), (.82, 1), (.18, 1)],
}


DOT_ASPECT = {"fish": 1.5, "boat": 1.5, "house": 1.0, "kite": .8, "diamond": .85, "tree": .85}


def dot_points(shape: str, n: int = 0) -> list:
    """The shape's corners; with n > corners, extra dots are spread along the edges in proportion to their length so the
    dots sit evenly (n = 0/1: just the corners)."""
    pts = DOT_SHAPES[shape]
    if n <= len(pts): return list(pts)
    asp = DOT_ASPECT.get(shape, 1.0)
    edges = list(zip(pts, pts[1:] + pts[:1]))
    lens = [math.hypot((x1 - x0) * asp, y1 - y0) for (x0, y0), (x1, y1) in edges]
    per = sum(lens) / n
    out = []
    for ((x0, y0), (x1, y1)), L in zip(edges, lens):
        m = max(1, round(L / per))
        out += [(x0 + (x1 - x0) * k / m, y0 + (y1 - y0) * k / m) for k in range(m)]
    return out


def _dot_svg(shape, labels, key, w=130, h=112, dots=0, big=False):
    pts = dot_points(shape, dots)
    P = [(14 + x * (w - 28), 14 + y * (h - 28)) for x, y in pts] if big else [(12 + x * (w - 24), 10 + y * (h - 20)) for x, y in pts]
    line = ""
    if key:
        d = "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in P) + "Z"
        line = f'<path d="{d}" fill="none" stroke="{ACC}" stroke-width="{3.5 if big else 2.5}" stroke-linejoin="round"/>'
    cx, cy = sum(x for x, _ in P) / len(P), sum(y for _, y in P) / len(P)
    area2 = sum(P[i][0] * P[(i + 1) % len(P)][1] - P[(i + 1) % len(P)][0] * P[i][1] for i in range(len(P)))
    dots = ""
    r, fs, off = (4.6, 15, 15) if big else (3.6, 12, 11)
    for i, ((x, y), lab) in enumerate(zip(P, labels)):
        px, py = P[i - 1]; nx, ny = P[(i + 1) % len(P)]
        a1, a2 = math.hypot(x - px, y - py) or 1, math.hypot(nx - x, ny - y) or 1
        bx, by = (x - px) / a1 + (x - nx) / a2, (y - py) / a1 + (y - ny) / a2           # points away from the corner's inside angle
        cross = (x - px) * (ny - y) - (y - py) * (nx - x)
        if math.hypot(bx, by) < .25:                                                    # a dot on a straight edge: label on the outer side
            ex, ey = nx - px, ny - py; L = math.hypot(ex, ey) or 1; bx, by = -ey / L, ex / L
            if bx * (x - cx) + by * (y - cy) < 0: bx, by = -bx, -by
        elif cross * area2 < 0:                                                         # a reflex corner: the open side is the other way
            bx, by = -bx, -by
        L = math.hypot(bx, by) or 1
        lx, ly = x + bx / L * off, y + by / L * off + fs / 3
        dots += f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{INK}"/><text x="{lx:.1f}" y="{ly:.1f}" font-size="{fs}" font-weight="700" text-anchor="middle">{lab}</text>'
    return f'<svg class="lx" width="{w}" height="{h}" style="overflow:visible">{line}{dots}</svg>'


def blk_dot_path(sec, key):
    return '<div class="dp">%s</div>' % "".join(_dot_svg(it["shape"], it["labels"], key, it.get("w", 130), it.get("h", 112), it.get("dots", 0), bool(it.get("big"))) for it in sec["items"])


# ================================================================ shapes
SHAPES = {"circle": "M20 2a18 18 0 1 0 .01 0Z", "square": "M3 3h34v34H3Z", "triangle": "M20 3L37 36H3Z", "rectangle": "M1 9h38v22H1Z",
          "star": "M20 2l5 12 13 1-10 8 4 13-12-7-12 7 4-13L2 15l13-1Z", "heart": "M20 36C6 26 1 18 3 11c2-8 12-9 17-2 5-7 15-6 17 2 2 7-3 15-17 25Z",
          "oval": "M20 7c10 0 18 6 18 13s-8 13-18 13S2 27 2 20 10 7 20 7Z", "hexagon": "M11 4h18l9 16-9 16H11L2 20Z",
          "diamond": "M20 2l15 18-15 18L5 20Z", "pentagon": "M20 2l18 13-7 21H9L2 15Z"}
SIDES = {"triangle": 3, "square": 4, "rectangle": 4, "diamond": 4, "pentagon": 5, "hexagon": 6, "circle": 0, "oval": 0}


def shape_svg(name: str, px: int = 40, dashed: bool = False, fill: str = "none", stroke: str = INK) -> str:
    da = ' stroke-dasharray="3 4"' if dashed else ""
    return (f'<svg class="shp" width="{px}" height="{px}" viewBox="0 0 40 40"><path d="{SHAPES[name]}" fill="{fill}" stroke="{stroke}" '
            f'stroke-width="{2.4 if not dashed else 2.2}" stroke-linejoin="round" vector-effect="non-scaling-stroke"{da}/></svg>')


def blk_shape_find(sec, key):
    cells = "".join(f'<span class="pf-c sf-c">{shape_svg(s, sec.get("size", 34))}{ring(key and s == sec["target"])}</span>' for s in sec["shapes"])
    lead = f'<div class="pf-t">{shape_svg(sec["target"], 36)}<span>{esc(sec["target"])}</span></div>'
    return f'<div class="pf">{lead}<div class="pf-g" style="grid-template-columns:repeat({sec.get("cols", 5)},1fr)">{cells}</div></div>'


def blk_shape_trace(sec, key):
    cells = "".join(f'<div class="st-c">{shape_svg(s, sec.get("size", 50), dashed=True, stroke=ACC if key else "#8a8a8a")}<span class="st-n">{esc(s)}</span></div>'
                    for s in sec["shapes"])
    return f'<div class="st" style="grid-template-columns:repeat({len(sec["shapes"])},1fr)">{cells}</div>'


def blk_shape_sides(sec, key):
    rows = "".join(f'<div class="ss-row">{shape_svg(s, 40)}<span class="ss-l">sides</span>{num_box(SIDES[s], key, 38, 32, 20)}'
                   f'<span class="ss-l">corners</span>{num_box(SIDES[s], key, 38, 32, 20)}</div>' for s in sec["shapes"])
    return f'<div class="ss">{rows}</div>'


# ================================================================ maths
def blk_story_problem(sec, key):
    rows = []
    for it in sec["items"]:
        pic = img(it["obj"], area=sec.get("size", 34), cls="pic") if it.get("obj") else ""
        work = '<div class="sp-work"></div>' if sec.get("work", True) else ""
        rows.append(f'<div class="sp-it"><div class="sp-t">{pic}<span>{esc(it["text"])}</span></div>{work}'
                    f'<div class="sp-a">{num_box(it["answer"], key, 52, 34, 21)}<span class="sp-u">{esc(it.get("unit", ""))}</span></div></div>')
    return '<div class="sp">%s</div>' % "".join(rows)


def blk_pic_graph(sec, key):
    """A picture graph read left to right: one row per picture, one cell per counted picture."""
    data, mx = sec["data"], sec.get("max", 6)
    rows = ""
    for d in data:
        cells = "".join(f'<span class="pg-c">{img(d["obj"], box=28) if i < d["n"] else ""}</span>' for i in range(mx))
        rows += f'<div class="pg-row"><span class="pg-lab">{esc(_name(d["obj"]))}</span><span class="pg-cells">{cells}</span></div>'
    nums = "".join(f'<span class="pg-c pg-num">{i + 1}</span>' for i in range(mx))
    return f'<div class="pg lx">{rows}<div class="pg-row"><span class="pg-lab"></span><span class="pg-cells pg-axis">{nums}</span></div></div>'


def blk_bar_graph(sec, key):
    data, mx = sec["data"], sec.get("max", 10)
    W_, H_, x0 = 230, 112, 24
    bw = (W_ - x0) / len(data)
    grid = "".join(f'<path d="M{x0} {H_ - H_ * i / mx:.1f}H{W_}" stroke="#c8c8c8" stroke-width="1"/><text x="{x0 - 5}" y="{H_ - H_ * i / mx + 4:.1f}" font-size="10" text-anchor="end">{i}</text>'
                   for i in range(0, mx + 1, sec.get("step", 2)))
    bars = ""
    fill_ok = sec.get("mode", "read") == "read" or key
    for k, d in enumerate(data):
        h = H_ * d["n"] / mx
        if fill_ok:
            bars += f'<rect x="{x0 + k * bw + bw * .2:.1f}" y="{H_ - h:.1f}" width="{bw * .6:.1f}" height="{h:.1f}" fill="{"#d9d9d9" if sec.get("mode", "read") == "read" else ACC}" stroke="{INK}" stroke-width="1.5"/>'
    labs = "".join(f'<span style="width:{bw:.0f}px">{img(d["obj"], area=22)}</span>' for d in data)
    tally = ""
    if sec.get("mode") == "make":
        tally = '<div class="bg-tally">%s</div>' % "".join(f'<span>{img(d["obj"], area=18)}<b>{d["n"]}</b></span>' for d in data)
    return (f'<div class="bg">{tally}<div><svg class="lx" width="{W_}" height="{H_ + 4}" style="overflow:visible">{grid}{bars}'
            f'<path d="M{x0} 0V{H_}H{W_}" stroke="{INK}" stroke-width="2" fill="none"/></svg><div class="bg-labs" style="margin-left:{x0}px">{labs}</div></div></div>')


def graph_answer(q: dict, data: list[dict]):
    if q["ask"] == "how_many": return next(d["n"] for d in data if d["obj"] == q["obj"])
    if q["ask"] == "most": return max(data, key=lambda d: d["n"])["obj"]
    if q["ask"] == "fewest": return min(data, key=lambda d: d["n"])["obj"]
    if q["ask"] == "more_than": a, b = (next(d["n"] for d in data if d["obj"] == o) for o in q["objs"]); return a - b
    if q["ask"] == "total": return sum(d["n"] for d in data)
    raise ValueError(q["ask"])


def blk_graph_q(sec, key):
    rows = []
    for q in sec["items"]:
        a = graph_answer(q, sec["data"])
        if q["ask"] in ("most", "fewest"):
            ch = "".join(f'<span class="pp-c">{img(d["obj"], area=28)}{ring(key and d["obj"] == a)}</span>' for d in sec["data"])
            rows.append(f'<div class="gq-row"><span class="gq-t">Which has the <b>{q["ask"]}</b>?</span><span class="pw-ch">{ch}</span></div>')
        elif q["ask"] == "how_many":
            rows.append(f'<div class="gq-row"><span class="gq-t">How many {img(q["obj"], area=24)}?</span>{num_box(a, key, 44, 32, 20)}</div>')
        elif q["ask"] == "more_than":
            o1, o2 = q["objs"]
            rows.append(f'<div class="gq-row"><span class="gq-t">How many more {img(o1, area=22)} than {img(o2, area=22)}?</span>{num_box(a, key, 44, 32, 20)}</div>')
        else:
            rows.append(f'<div class="gq-row"><span class="gq-t">How many in all?</span>{num_box(a, key, 44, 32, 20)}</div>')
    return '<div class="gq">%s</div>' % "".join(rows)


THINGS = ("pencil", "crayon", "ribbon", "worm")


def thing_svg(kind: str, w: float, h: float = 18) -> str:
    """A simple object drawn to an exact length (measuring pages): pencil, crayon, ribbon, worm."""
    k = INK
    if kind == "pencil":
        d = (f'<rect x="1" y="2" width="{w * .12:.1f}" height="{h - 4}" rx="3" fill="#eee" stroke="{k}" stroke-width="1.6"/>'
             f'<rect x="{w * .12:.1f}" y="2" width="{w * .70:.1f}" height="{h - 4}" fill="#fff" stroke="{k}" stroke-width="1.6"/>'
             f'<path d="M{w * .82:.1f} 2L{w - 1:.1f} {h / 2}L{w * .82:.1f} {h - 2}Z" fill="#fff" stroke="{k}" stroke-width="1.6" stroke-linejoin="round"/>')
    elif kind == "crayon":
        d = (f'<rect x="1" y="3" width="{w * .82:.1f}" height="{h - 6}" rx="2" fill="#fff" stroke="{k}" stroke-width="1.6"/>'
             f'<path d="M{w * .25:.1f} 3v{h - 6}M{w * .6:.1f} 3v{h - 6}" stroke="{k}" stroke-width="1.2"/>'
             f'<path d="M{w * .82:.1f} 4L{w - 1:.1f} {h / 2}L{w * .82:.1f} {h - 4}Z" fill="#fff" stroke="{k}" stroke-width="1.6" stroke-linejoin="round"/>')
    elif kind == "ribbon":
        d = f'<path d="M1 3H{w - 1:.1f}L{w - 7:.1f} {h / 2}L{w - 1:.1f} {h - 3}H1L7 {h / 2}Z" fill="#fff" stroke="{k}" stroke-width="1.6" stroke-linejoin="round"/>'
    else:
        segs = max(2, int(w // 18))
        d = (f'<path d="M4 {h / 2}' + "".join(f'Q{4 + (i + .5) * (w - 12) / segs:.1f} {(2 if i % 2 == 0 else h - 2)} {4 + (i + 1) * (w - 12) / segs:.1f} {h / 2}' for i in range(segs))
             + f'" fill="none" stroke="{k}" stroke-width="5" stroke-linecap="round"/><circle cx="{w - 6:.1f}" cy="{h / 2}" r="1.6" fill="#fff"/>')
    return f'<svg class="thing" width="{w:.1f}" height="{h}" style="display:block;overflow:visible">{d}</svg>'


def blk_measure(sec, key):
    rows = []
    u = sec.get("unit_px", 26)
    for it in sec["items"]:
        n = it["n"]
        pic = f'<span class="me-pic" style="width:{n * u}px">{thing_svg(it["thing"], n * u) if it.get("thing") else img(it["obj"], w=n * u - 4, cls="me-img")}</span>'
        if sec.get("ruler"):
            ticks = "".join(f'<span class="me-tk" style="width:{u}px">{i}</span>' for i in range(sec.get("ruler_n", 8) + 1))
            under = f'<span class="me-ruler">{ticks}</span>'
        else:
            under = '<span class="me-cubes">%s</span>' % "".join(f'<i style="width:{u}px;height:{u * .8:.0f}px"></i>' for _ in range(n))
        rows.append(f'<div class="me-row"><div class="me-m">{pic}{under}</div><span class="me-a">{num_box(n, key, 40, 32, 20)}<span class="sp-u">{esc(sec.get("unit", "cubes"))}</span></span></div>')
    return '<div class="me">%s</div>' % "".join(rows)


COIN = {1: ("penny", 28), 5: ("nickel", 31), 10: ("dime", 26), 25: ("quarter", 35)}


def coin_html(v: int) -> str:
    nm, d = COIN[v]
    return f'<span class="coin" style="width:{d}px;height:{d}px"><b>{v}&cent;</b></span>'


def blk_coins(sec, key):
    rows = []
    for it in sec["items"]:
        coins = "".join(coin_html(v) for v in it["coins"])
        if it.get("price") is not None:
            ok = sum(it["coins"]) >= it["price"]
            yn = "".join(f'<span class="yn-o lx">{w}{ring(key and (w == "yes") == ok)}</span>' for w in ("yes", "no"))
            rows.append(f'<div class="co-row">{img(it["obj"], area=30)}<span class="co-tag">{it["price"]}&cent;</span><span class="co-cs">{coins}</span><span class="yn-opts">{yn}</span></div>')
        else:
            rows.append(f'<div class="co-row"><span class="co-cs">{coins}</span><span class="co-eq">=</span>{num_box(sum(it["coins"]), key, 52, 34, 20)}<b>&cent;</b></div>')
    return '<div class="co">%s</div>' % "".join(rows)


def blk_array(sec, key):
    cells = []
    for it in sec["items"]:
        r, c = it["rows"], it["cols"]
        dots = "".join('<div class="ar-r">%s</div>' % "".join(img(it["obj"], box=sec.get("osize", 18)) if it.get("obj") else '<i class="ar-d"></i>' for _ in range(c)) for _ in range(r))
        if sec.get("mode") == "add":
            eq = ' <span class="op">+</span> '.join(num_box(c, key, 30, 28, 16) for _ in range(r)) + f' <span class="op">=</span> {num_box(r * c, key, 38, 28, 16)}'
        else:
            eq = (f'<span class="ar-l">rows</span>{num_box(r, key, 30, 28, 16)}<span class="ar-l">in each</span>{num_box(c, key, 30, 28, 16)}'
                  f'<span class="ar-l">in all</span>{num_box(r * c, key, 36, 28, 16)}')
        cells.append(f'<div class="ar-c"><div class="ar-g">{dots}</div><div class="ar-eq">{eq}</div></div>')
    return f'<div class="ar">{"".join(cells)}</div>'


def blk_custom_art(sec, key):
    vb = sec.get("viewbox", "0 0 816 1056")
    body = sec["svg"] + (sec.get("answer_svg", "") if key else "")
    return f'<div class="cu"><svg viewBox="{vb}" preserveAspectRatio="xMidYMid meet" class="cu-svg">{body}</svg></div>'


NEW_BLOCKS = {k[4:]: v for k, v in dict(globals()).items() if k.startswith("blk_")}


# ================================================================ validators (each: (section, tag, bad))
def _word(t) -> str:
    """The word a token stands for: a picture's name, a {"word"} or plain text."""
    if isinstance(t, dict):
        return (t.get("word") or _name(t["obj"])).lower()
    return str(t).lower()


def _lead(it: dict) -> str:
    return (it.get("word") or (_name(it["obj"]) if it.get("obj") else it.get("prompt", ""))).lower()


def _g(kind, t, cats=None):
    """Group key of a token (picture / word) under a grouping (mswords.GROUPINGS, or category with its pair)."""
    if kind == "category":
        obj = t["obj"] if isinstance(t, dict) else t
        return W.cat_of(obj, tuple(cats)) if cats else None
    return W.group(kind, _word(t))


def _same_group(kind, a, b, cats=None) -> bool:
    ga, gb = _g(kind, a, cats), _g(kind, b, cats)
    return ga is not None and ga == gb and _word(a) != _word(b)


def _in_group(kind, t, g) -> bool:
    if kind == "category":
        return (t["obj"] if isinstance(t, dict) else t) in W.CAT_SETS[g]
    return _g(kind, t) == g


def _fixed_place(items, idx, tag, bad):
    if len(items) > 2 and len(set(idx)) == 1: bad.append(f"{tag}: the answer is always in the same place")


def v_pick_word(s, tag, bad):
    """mode same: circle the word in the lead's group; label: circle the lead's group (claps, blend ...); spell: the right spelling."""
    kind, mode = s.get("kind"), s.get("mode", "same")
    for it in s["items"]:
        lead, ch = _lead(it), it["choices"]
        if it["answer"] not in ch: bad.append(f"{tag}: the answer '{it['answer']}' is not a choice"); continue
        if len(set(map(str, ch))) != len(ch): bad.append(f"{tag}: duplicate choices")
        if mode == "spell":
            good = [c for c in ch if c == lead]
            bad += [f"{tag}: wrong spelling '{c}' is a real word" for c in ch if c != lead and c in REAL_SPELLINGS]
        elif mode == "label":
            good = [c for c in ch if str(_g(kind, lead)) == str(c)]
        else:
            good = [c for c in ch if _same_group(kind, lead, c)]
        if good != [it["answer"]]: bad.append(f"{tag}: '{lead}' -> {ch}: right answers {good}, want exactly '{it['answer']}'")
    _fixed_place(s["items"], [it["choices"].index(it["answer"]) for it in s["items"] if it["answer"] in it["choices"]], tag, bad)


REAL_SPELLINGS = {"male", "tale", "feat", "tee", "reed", "beech", "meet", "rode", "boa", "cot", "bot", "rat", "not", "cap", "kit", "hop", "pin", "can"}


def v_pick_pic(s, tag, bad):
    kind = s["kind"]
    for it in s["items"]:
        if it["answer"] not in it["pics"]: bad.append(f"{tag}: answer is not a choice"); continue
        names = [_name(p).lower() for p in it["pics"]]
        if len(set(names)) != len(names): bad.append(f"{tag}: two choices show the same word")
        if kind == "same":
            good = [p for p in it["pics"] if p == it["obj"]]
        elif it.get("group") is not None:                   # "circle the food" / "circle the 2-clap picture"
            good = [p for p in it["pics"] if _in_group(kind, p, it["group"])]
        else:
            good = [p for p in it["pics"] if _same_group(kind, it.get("word") or {"obj": it["obj"]}, {"obj": p})]
        if good != [it["answer"]]: bad.append(f"{tag}: {it.get('obj') or it.get('group')} -> {it['pics']}: right answers {good}")
    _fixed_place(s["items"], [it["pics"].index(it["answer"]) for it in s["items"] if it["answer"] in it["pics"]], tag, bad)


def v_odd_one(s, tag, bad):
    kind = s.get("kind", "same")
    for it in s["items"]:
        p, a = it["pics"], it["answer"]
        others = [x for i, x in enumerate(p) if i != a]
        if kind == "flip":
            if len(set(p)) != 1 or it.get("flip") != [a]: bad.append(f"{tag}: a flip row shows one picture with only the answer flipped")
        elif kind == "same":
            if len(set(others)) != 1 or p[a] == others[0]: bad.append(f"{tag}: three alike and one different, please")
        else:
            cats = it.get("cats")
            g = [_g(kind, {"obj": x}, cats) for x in p]
            go = {g[i] for i in range(len(p)) if i != a}
            if None in go or len(go) != 1 or g[a] in go or (kind == "category" and g[a] is None): bad.append(f"{tag}: groups {g} do not single out item {a + 1}")
    _fixed_place(s["items"], [it["answer"] for it in s["items"]], tag, bad)


def v_yes_no2(s, tag, bad):
    kind = s["kind"]
    if kind == "science":
        ans = [it.get("answer") for it in s["items"]]
        if any(not isinstance(a, bool) for a in ans):
            bad.append(f"{tag}: science yes/no answers must be true or false")
        if len(ans) > 2 and len(set(ans)) == 1:
            bad.append(f"{tag}: every answer is the same")
        for it in s["items"]:
            if not str(it.get("text") or "").strip():
                bad.append(f"{tag}: a science yes/no item has no statement")
        return
    for it in s["items"]:
        if kind == "position":
            m = re.search(r"\b(on|under|beside|above)\b", it["text"])
            if not m or (m.group(1) == it["pos"]) != it["answer"]: bad.append(f"{tag}: '{it['text']}' does not match the picture")
        elif it.get("group") is not None:
            if _in_group(kind, it.get("obj") or it.get("word"), it["group"]) != it["answer"]: bad.append(f"{tag}: '{it.get('obj')}' in {it['group']} is not {it['answer']}")
        else:
            a, b = it.get("words") or [{"obj": p} for p in it["pics"]]
            if _g(kind, a) is None or _g(kind, b) is None: bad.append(f"{tag}: '{_word(a)}' or '{_word(b)}' is not in the {kind} table")
            elif _same_group(kind, a, b) != it["answer"]: bad.append(f"{tag}: '{_word(a)}/{_word(b)}' same {kind} = {_same_group(kind, a, b)} but answer {it['answer']}")
    ans = [it["answer"] for it in s["items"]]
    if len(ans) > 2 and len(set(ans)) == 1: bad.append(f"{tag}: every answer is the same")


# Multi-word picture names whose head noun is NOT the thing drawn ("hot dog" is not a dog).
_HEAD_NOUN_NOT_PICTURE = {"hot dog", "corn dog", "hot dogs"}


def _plural_forms(phrase: str) -> set[str]:
    phrase = " ".join(str(phrase).lower().split())
    if not phrase:
        return set()
    forms = {phrase, phrase + "s", phrase + "es"}
    head = phrase.split()[-1]
    if head.endswith("y") and len(head) > 1 and head[-2] not in "aeiou":
        forms.add(phrase[: len(phrase) - len(head)] + head[:-1] + "ies")
    if head.endswith("s") and not head.endswith("ss"):
        forms.add(phrase)          # already plural
    return forms


def _phrase_in(padded: str, phrase: str) -> bool:
    return any(f.strip() and f" {f} " in padded for f in _plural_forms(phrase))


def _sentence_names(a, b) -> bool:
    """A sentence matches a picture when it names that picture.

    Matches the full picture name as a whole-word phrase (including multi-word names such as "teddy bear" and plurals
    such as "teddy bears"), the drafted word stored on the picture, and, for a multi-word name, its head noun
    ("bear" for "teddy bear", "tag" for "gift tag", plus plurals). v_match_pairs still rejects a sentence that
    matches two different pictures on the same page."""
    padded = " " + " ".join(re.findall(r"[a-z']+", _word(a))) + " "
    names = {_word(b)}
    if isinstance(b, dict):
        if b.get("obj"):
            names.add(_name(b["obj"]).lower())
        if b.get("drafted_word"):
            names.add(str(b["drafted_word"]).lower())
    names = {" ".join(re.findall(r"[a-z']+", n)) for n in names if isinstance(n, str)}
    names.discard("")
    for n in names:
        if _phrase_in(padded, n):
            return True
    for n in names:
        parts = n.split()
        if len(parts) >= 2 and n not in _HEAD_NOUN_NOT_PICTURE and _phrase_in(padded, parts[-1]):
            return True
    return False


def v_match_pairs(s, tag, bad):
    kind, L, R, pairs = s["kind"], s["left"], s["right"], s["pairs"]
    if kind == "science":
        if sorted(pairs) != list(range(len(R))) or len(L) != len(R):
            bad.append(f"{tag}: pairs must be one-to-one"); return
        if pairs == list(range(len(R))):
            bad.append(f"{tag}: the pairs sit straight across (lines would not cross)")
        keys = s.get("science_keys") or {}
        lk, rk = keys.get("left") or [], keys.get("right") or []
        if len(lk) != len(L) or len(rk) != len(R):
            bad.append(f"{tag}: science match needs a key for every token"); return
        for i, j in enumerate(pairs):
            if lk[i] != rk[j]:
                bad.append(f"{tag}: '{_word(L[i])}' and '{_word(R[j])}' do not match (science)")
            for k, other in enumerate(R):
                if k != j and lk[i] == rk[k]:
                    bad.append(f"{tag}: '{_word(L[i])}' also matches another science picture")
        return
    if sorted(pairs) != list(range(len(R))) or len(L) != len(R): bad.append(f"{tag}: pairs must be one-to-one"); return
    if pairs == list(range(len(R))): bad.append(f"{tag}: the pairs sit straight across (lines would not cross)")
    fixed = {"sentence": _sentence_names,
             "same": lambda a, b: _word(a) == _word(b), "name": lambda a, b: _word(a) == _word(b),
             "compound": lambda a, b: (_word(a), _word(b)) in set(W.COMPOUNDS.values()),
             "cvce_pair": lambda a, b: W.CVCE_PAIRS.get(_word(a)) == _word(b)}
    ok = fixed.get(kind) or (lambda a, b: _same_group(kind, a, b))
    for i, j in enumerate(pairs):
        if not ok(L[i], R[j]): bad.append(f"{tag}: '{_word(L[i])}' and '{_word(R[j])}' do not match ({kind})")
        for k, other in enumerate(R):
            if k != j and ok(L[i], other): bad.append(f"{tag}: '{_word(L[i])}' also matches '{_word(other)}'")


def _science_obj(tok):
    return tok["obj"] if isinstance(tok, dict) and tok.get("obj") else str(tok)


def v_sort_cols(s, tag, bad):
    if s.get("kind") == "science":
        groups = s.get("science_groups") or []
        if len(groups) != len(s["heads"]):
            bad.append(f"{tag}: science sort needs one picture group per heading"); return
        for tok, m in zip(s["bank"], s["members"]):
            hits = [j for j, g in enumerate(groups) if _science_obj(tok) in g]
            if hits != [m]:
                bad.append(f"{tag}: '{_science_obj(tok)}' fits science groups {hits}, not just {m}")
        if any(s["members"].count(k) < 1 for k in range(len(groups))):
            bad.append(f"{tag}: a group is empty")
        seq = s["members"]
        if len(seq) > 3 and all(seq[i] <= seq[i + 1] for i in range(len(seq) - 1)):
            bad.append(f"{tag}: the bank is already sorted")
        return
    kind, groups = s["kind"], s["groups"]
    for tok, m in zip(s["bank"], s["members"]):
        hits = [j for j, g in enumerate(groups) if _in_group(kind, tok, g)]
        if hits != [m]: bad.append(f"{tag}: '{_word(tok)}' fits groups {hits}, not just {m}")
    if any(s["members"].count(k) < 1 for k in range(len(groups))): bad.append(f"{tag}: a group is empty")
    seq = s["members"]
    if len(seq) > 3 and all(seq[i] <= seq[i + 1] for i in range(len(seq) - 1)): bad.append(f"{tag}: the bank is already sorted")


def v_pic_find(s, tag, bad):
    kind = s["kind"]
    if kind == "science":
        grp = set(s.get("science_group") or [])
        t = [i for i, p in enumerate(s["pics"]) if p in grp]
        if sorted(s["targets"]) != t:
            bad.append(f"{tag}: targets {s['targets']} but the science group picks {t}")
        if not 2 <= len(t) <= len(s["pics"]) - 2:
            bad.append(f"{tag}: need 2+ pictures to color and 2+ to leave")
        return
    t = [i for i, p in enumerate(s["pics"]) if (p == s.get("obj") if kind == "same" else _in_group(kind, p, s["group"]))]
    if sorted(s["targets"]) != t: bad.append(f"{tag}: targets {s['targets']} but the rule picks {t}")
    if not 2 <= len(t) <= len(s["pics"]) - 2: bad.append(f"{tag}: need 2+ pictures to color and 2+ to leave")


def v_size_order(s, tag, bad):
    for it in s["items"]:
        z = it["sizes"]
        if len(set(z)) != len(z) or min(abs(a - b) for i, a in enumerate(z) for b in z[i + 1:]) < 9: bad.append(f"{tag}: sizes {z} are too close to tell apart")
        if it.get("ask") not in ("biggest", "smallest") and z == sorted(z): bad.append(f"{tag}: already in order")


def _claps(it) -> int | None:
    """Dictionary count first; otherwise the count the drafted activity gave this picture."""
    n = W.SYL.get(_name(it["obj"]).lower())
    if n is None and isinstance(it.get("syllables"), int) and 1 <= it["syllables"] <= 4:
        n = it["syllables"]
    return n


def v_clap(s, tag, bad):
    for it in s["items"]:
        n = _claps(it)
        if n is None: bad.append(f"{tag}: '{_name(it['obj'])}' has no syllable count"); continue
        if n > s.get("max", 3): bad.append(f"{tag}: '{_name(it['obj'])}' has {n} claps, more than the dots")
    ns = [_claps(it) for it in s["items"]]
    if len(set(ns)) < 2: bad.append(f"{tag}: every picture has the same number of claps")


def v_word_add(s, tag, bad):
    for it in s["items"]:
        if "".join(it["parts"]) != it["word"]: bad.append(f"{tag}: {it['parts']} does not make '{it['word']}'")
        if s["kind"] == "compound" and W.COMPOUNDS.get(it["word"]) != tuple(it["parts"]): bad.append(f"{tag}: '{it['word']}' is not a listed compound word")
        if s["kind"] == "blend" and W.BLEND_OF.get(it["word"]) != it["parts"][0]: bad.append(f"{tag}: '{it['word']}' does not start with blend {it['parts'][0]}")


def v_word_blank(s, tag, bad):
    kind = s["kind"]
    tab = {"blend": W.BLEND_OF, "team": W.TEAM_OF, "digraph": W.DIGRAPH_OF}.get(kind)
    for it in s["items"]:
        w, (a, b) = it["word"], it["blank"]
        piece = w[a:b]
        if tab is not None and tab.get(w) != piece: bad.append(f"{tag}: blank '{piece}' in '{w}' is not its {kind}")
        if kind == "cvce" and (w not in W.CVCE or b != len(w) - 2 or piece not in "aeiou"): bad.append(f"{tag}: '{w}' blank must be its long vowel")
        if s.get("bank") and piece not in s["bank"]: bad.append(f"{tag}: '{piece}' is not in the bank")
        if s.get("bank") and tab is not None:
            alts = [x for x in s["bank"] if x != piece and (w[:a] + x + w[b:]) in tab]
            if alts: bad.append(f"{tag}: '{w}' could also take {alts}")


def _label_name(sec, pic):
    return sec.get("labels", {}).get(pic, _name(pic))


def v_label_pics(s, tag, bad):
    from .mstheme import NAMES
    labels = s.get("labels", {})
    for p in s["pics"]:
        name = labels.get(p, NAMES.get(p, ""))
        if not re.fullmatch(r"[A-Za-z]+", name):
            bad.append(f"{tag}: '{p}' has no one-word name")
    if labels and len({w.lower() for w in labels.values()}) < len(s["pics"]):
        bad.append(f"{tag}: each picture needs a different label")


def v_letter_strip(s, tag, bad):
    for it in s["items"]:
        if it["letters"].count(it["word"]) != 1: bad.append(f"{tag}: '{it['word']}' must hide exactly once in '{it['letters']}'")
        if len(it["letters"]) > s.get("max_len", 11): bad.append(f"{tag}: strip too long")


def v_word_grid(s, tag, bad):
    g = s["grid"]
    if len({len(r) for r in g}) != 1: bad.append(f"{tag}: ragged grid")
    for w in s["words"]:
        n = len(grid_find(g, w)) // (2 if w == w[::-1] else 1)
        if n != 1: bad.append(f"{tag}: '{w}' is in the grid {n} times")
        if s.get("dirs") == "across_down":
            r, c, dr, dc = (grid_find(g, w) or [(0, 0, 0, 1)])[0]
            if (dr, dc) not in ((0, 1), (1, 0)): bad.append(f"{tag}: '{w}' must read across or down")


def v_write_lines(s, tag, bad):
    if not 1 <= s.get("lines", 2) <= 5: bad.append(f"{tag}: 1-5 lines")


def v_draw_write(s, tag, bad):
    pass


def v_trace_big(s, tag, bad):
    for it in s["items"]:
        if it.get("obj") and int(it["text"]) != it["n"]: bad.append(f"{tag}: {it['n']} pictures for the numeral {it['text']}")


def v_maze(s, tag, bad):
    op = maze_cells(s["cols"], s["rows"], s["seed"])
    p = maze_path(op, (0, 0), (s["cols"] - 1, s["rows"] - 1))
    if p[0] != (0, 0) or p[-1] != (s["cols"] - 1, s["rows"] - 1): bad.append(f"{tag}: maze has no way through")
    if len(p) < s["cols"] + s["rows"]: bad.append(f"{tag}: the path is too easy (straight through)")
    if s["start"] == s["goal"]: bad.append(f"{tag}: start and goal are the same picture")


def v_trace_path(s, tag, bad):
    for it in s["items"]:
        if it["start"] == it["goal"]: bad.append(f"{tag}: start and goal are the same picture")


def _pat_key(t):
    return t["obj"] if isinstance(t, dict) else t


def v_pattern(s, tag, bad):
    for it in s["items"]:
        unit = [_pat_key(t) for t in it["unit"]]
        seq = [_pat_key(t) for t in it["seq"]]
        if len(set(unit)) < 2: bad.append(f"{tag}: a pattern needs 2+ different things")
        exp = [unit[i % len(unit)] for i in range(len(seq) + 1)]
        if seq != exp[:-1] or _pat_key(it["answer"]) != exp[-1]: bad.append(f"{tag}: {seq} + {_pat_key(it['answer'])} does not repeat {unit}")
        if len(seq) < 2 * len(unit) - 1: bad.append(f"{tag}: show the unit at least twice")
        if it.get("choices"):
            ck = [_pat_key(c) for c in it["choices"]]
            if ck.count(exp[-1]) != 1 or len(set(ck)) != len(ck): bad.append(f"{tag}: choices must hold the answer once")


def v_order_steps(s, tag, bad):
    if s.get("kind") == "science":
        orders = [it["order"] for it in s["items"]]
        if sorted(orders) != list(range(1, len(orders) + 1)):
            bad.append(f"{tag}: orders must be 1..{len(orders)}")
        if orders == sorted(orders):
            bad.append(f"{tag}: the steps are already in order")
        seq = s.get("science_order") or []
        if any(it.get("obj") not in seq or seq.index(it["obj"]) + 1 != it["order"] for it in s["items"]):
            bad.append(f"{tag}: picture order does not match the science sequence")
        return
    orders = [it["order"] for it in s["items"]]
    if sorted(orders) != list(range(1, len(orders) + 1)): bad.append(f"{tag}: orders must be 1..{len(orders)}")
    if orders == sorted(orders): bad.append(f"{tag}: the steps are already in order")
    if s["items"][0].get("obj"):
        seqs = [v[0] for v in W.SEQUENCES.values() if all(it["obj"] in v[0] for it in s["items"])]
        if not seqs or any(seqs[0].index(it["obj"]) + 1 != it["order"] for it in s["items"]): bad.append(f"{tag}: picture order does not match the sequence")
    else:
        texts = [it["text"] for it in sorted(s["items"], key=lambda x: x["order"])]
        if not any(texts == st for stories in W.STEPS.values() for st in stories): bad.append(f"{tag}: steps are not a listed story")


def v_position(s, tag, bad):
    for it in s["items"]:
        if it["pos"] not in POS_WORDS or it["choices"].count(it["pos"]) != 1: bad.append(f"{tag}: bad position item")
    if len(s["items"]) > 1 and len({it["pos"] for it in s["items"]}) == 1: bad.append(f"{tag}: every picture is in the same place")


def v_color_code(s, tag, bad):
    try:
        codes = {_cc_val(t) for r in s["grid"] for t in _cc_cells(r)}
    except Exception:
        bad.append(f"{tag}: a cell is not a number or a sum"); return
    if len({len(r) for r in s["grid"]}) != 1: bad.append(f"{tag}: ragged grid")
    if codes - set(s["legend"]): bad.append(f"{tag}: codes {sorted(codes - set(s['legend']))} have no color")
    if any(v not in COLORS for v in s["legend"].values()): bad.append(f"{tag}: unknown color")
    if len(set(s["legend"].values())) != len(s["legend"]): bad.append(f"{tag}: two codes share a color")


def v_code_pics(s, tag, bad):
    for it in s["items"]:
        try:
            v = code_value(it["code"])
        except Exception:
            bad.append(f"{tag}: '{it['code']}' is not a code"); continue
        if str(v) not in s["legend"]: bad.append(f"{tag}: '{it['code']}' = {v} has no color")
    if len({str(code_value(it["code"])) for it in s["items"]}) < 2: bad.append(f"{tag}: every picture gets the same color")


def v_dot_path(s, tag, bad):
    for it in s["items"]:
        pts, labels = DOT_SHAPES.get(it["shape"]), it["labels"]
        if pts is not None: pts = dot_points(it["shape"], it.get("dots", 0))
        if pts is None or len(pts) != len(labels): bad.append(f"{tag}: {len(labels)} labels for {it['shape']}"); continue
        st = labels[1] - labels[0]
        if st <= 0 or any(b - a != st for a, b in zip(labels, labels[1:])): bad.append(f"{tag}: labels must count on by one step")


def v_shape_find(s, tag, bad):
    n = s["shapes"].count(s["target"])
    if not 2 <= n <= len(s["shapes"]) - 3: bad.append(f"{tag}: {n} targets")


def v_shape_trace(s, tag, bad):
    if len(set(s["shapes"])) != len(s["shapes"]): bad.append(f"{tag}: duplicate shapes")


def v_shape_sides(s, tag, bad):
    if any(sh not in SIDES or SIDES[sh] == 0 for sh in s["shapes"]): bad.append(f"{tag}: shape without sides")


def v_story_problem(s, tag, bad):
    for it in s["items"]:
        nums = [int(x) for x in re.findall(r"\d+", it["text"])]
        a, b, op = it["a"], it["b"], it["op"]
        exp = {"+": a + b, "-": a - b, "missing_add": b - a, "x": a * b}[op]
        if exp != it["answer"]: bad.append(f"{tag}: {a} {op} {b} is {exp}, not {it['answer']}")
        if sorted(nums) != sorted([a, b]): bad.append(f"{tag}: numbers in '{it['text']}' are not {a}, {b}")
        if not 0 <= it["answer"] <= s.get("max", 20): bad.append(f"{tag}: answer {it['answer']} outside 0-{s.get('max', 20)}")
        if not it["text"].rstrip().endswith("?"): bad.append(f"{tag}: '{it['text']}' must ask a question")


def v_pic_graph(s, tag, bad):
    if any(not 1 <= d["n"] <= s.get("max", 6) for d in s["data"]): bad.append(f"{tag}: counts outside 1-{s.get('max', 6)}")
    if len({d["n"] for d in s["data"]}) != len(s["data"]): bad.append(f"{tag}: two columns tie")
    if len({d["obj"] for d in s["data"]}) != len(s["data"]): bad.append(f"{tag}: repeated picture")


v_bar_graph = v_pic_graph


def v_graph_q(s, tag, bad):
    v_pic_graph(s, tag, bad)
    for q in s["items"]:
        try: graph_answer(q, s["data"])
        except Exception as e: bad.append(f"{tag}: bad question {q}: {e}")
        if q["ask"] == "more_than" and graph_answer(q, s["data"]) <= 0: bad.append(f"{tag}: 'how many more' must be positive")


def v_measure(s, tag, bad):
    ns = [it["n"] for it in s["items"]]
    if any(it.get("thing") and it["thing"] not in THINGS for it in s["items"]): bad.append(f"{tag}: unknown thing")
    if len(set(ns)) != len(ns): bad.append(f"{tag}: two objects are the same length")
    if any(not 2 <= n <= s.get("max", 8) for n in ns): bad.append(f"{tag}: lengths outside 2-{s.get('max', 8)}")


def v_coins(s, tag, bad):
    for it in s["items"]:
        if any(v not in COIN for v in it["coins"]): bad.append(f"{tag}: unknown coin")
        if list(it["coins"]) != sorted(it["coins"], reverse=True): bad.append(f"{tag}: coins should be shown largest first")
        if sum(it["coins"]) > s.get("max", 99): bad.append(f"{tag}: total over {s.get('max', 99)}")
    if any(it.get("price") is not None for it in s["items"]):
        oks = [sum(it["coins"]) >= it["price"] for it in s["items"]]
        if len(set(oks)) == 1 and len(oks) > 2: bad.append(f"{tag}: every answer is the same")


def v_array(s, tag, bad):
    for it in s["items"]:
        if not (2 <= it["rows"] <= 5 and 2 <= it["cols"] <= 6): bad.append(f"{tag}: array {it['rows']}x{it['cols']} out of range")


def v_custom_art(s, tag, bad):
    if "<" not in s.get("svg", ""): bad.append(f"{tag}: no drawing")


NEW_VALIDATORS = {k[2:]: v for k, v in dict(globals()).items() if k.startswith("v_") and callable(v)}

CSS = r"""
/* msblocks (one template for every activity type) */
.tx{font-weight:700;font-size:21px}
.pw{display:flex;flex-direction:column;justify-content:space-around;gap:8px;height:100%}
.pw-row{display:flex;align-items:center;gap:8px}
.pw-lead{display:flex;align-items:center;gap:6px;min-width:84px;justify-content:center}
.pp-lead{min-width:56px}
.pw-p{font-weight:700;font-size:22px;white-space:nowrap}
.pw-arrow{color:#9a9a9a;font-size:14px}
.pw-ch{display:flex;gap:10px;flex:1;justify-content:space-around;align-items:center}
.pw-c{position:relative;font-weight:700;font-size:21px;padding:2px 8px;white-space:nowrap}
.pp-c{position:relative;display:flex;align-items:center;justify-content:center;padding:3px}
.pp-c.flip .ic{transform:scaleX(-1)}
.pp-lab{display:flex;flex-direction:column;align-items:center;font-weight:700;font-size:13px;line-height:1}
.oo-row{display:flex;justify-content:space-around;align-items:center}
.yn2{display:flex;flex-direction:column;justify-content:space-around;gap:6px;height:100%}
.yn2-row{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:0 4px}
.yn-pair{display:flex;align-items:center;gap:8px;font-weight:700;font-size:20px}
.yn-and{font-size:15px;color:#666}
.yn-s{font-size:16px;font-weight:700;line-height:1.15}
.yn-opts{display:flex;gap:10px;flex:none}
.yn-o{position:relative;font-weight:700;font-size:15px;border:1.5px solid #9a9a9a;border-radius:99px;padding:2px 10px}
.mp-cell{display:flex;align-items:center;justify-content:center;min-width:60px}
.sp{display:flex;flex-direction:column;justify-content:space-evenly;height:100%;gap:4px}
.sp-row{display:flex;align-items:center;justify-content:space-between;gap:8px}
.sp-pics{display:flex;align-items:center;gap:8px}
.sp-pic{display:flex;align-items:center;justify-content:center}
.sp-pic img,.sp-pic svg{max-height:46px;max-width:52px;object-fit:contain}
.srt-line{display:flex;align-items:stretch}
.sc-l{display:flex;flex-direction:column;width:70px}
.sc-pic{display:flex;align-items:center;justify-content:flex-end;gap:6px}
.sc-pic .dot{margin-right:-5px}
.sc-r{display:flex;flex-direction:column;justify-content:center;width:118px}
.sc-grp{position:relative;display:flex;align-items:center;justify-content:center;border:var(--sw) solid var(--ink);border-radius:var(--r);font-family:'Fredoka';font-weight:700;font-size:17px}
.sc-grp .dot{position:absolute;left:-6px}
.sc-w{display:flex;flex-direction:column;gap:8px;height:100%;justify-content:center}
.sc-bank{display:flex;flex-wrap:wrap;justify-content:center;gap:4px 10px;border:var(--sw) dashed var(--ink);border-radius:var(--r);padding:4px 8px}
.sc-bank .wb-w{display:flex;align-items:center;font-weight:700;font-size:18px}
.sc-head{font-size:16px}
.sc-w .ws-line{height:22px;font-size:17px}
.sc-w .ws-col{gap:3px}
.sc-w{gap:5px}
.pf{display:flex;align-items:center;gap:10px;height:100%}
.pf-t{display:flex;flex-direction:column;align-items:center;gap:2px;width:62px;font-weight:700;font-size:13px;text-align:center;line-height:1.1}
.pf-tx b{font-size:17px}
.pf-g{flex:1;display:grid;gap:6px 6px;align-items:center;justify-items:center}
.pf-c{position:relative;display:flex;align-items:center;justify-content:center;padding:3px}
.so{display:flex;flex-direction:column;justify-content:space-around;gap:8px;height:100%}
.so-row{display:flex;align-items:flex-end;justify-content:space-around;gap:8px}
.so-c{display:flex;flex-direction:column;align-items:center;gap:4px;position:relative}
.so-p{display:flex;align-items:flex-end;height:80px}
.cl{display:grid;gap:8px;align-content:center;justify-items:center;height:100%}
.cl-cell{display:flex;flex-direction:column;align-items:center;gap:6px}
.cl-dots{display:flex;gap:5px}
.cl-d{display:block;width:17px;height:17px;border-radius:50%;border:2px solid var(--ink);background:#fff}
.cl-d.on{background:var(--acc);border-color:var(--acc)}
.wa-p{font-weight:700;font-size:21px;border:var(--sw) solid var(--ink);border-radius:var(--r);padding:2px 8px}
.wa-line{width:130px}
.wbl{display:flex;flex-direction:column;gap:8px;height:100%;justify-content:center}
.wbl-bank{justify-content:center}
.wbl-g{display:grid;grid-template-columns:1fr 1fr;gap:10px 10px}
.wbl-row{display:flex;align-items:center;gap:6px;justify-content:center}
.wbl-w{font-weight:700;font-size:22px;display:flex;align-items:center;gap:1px}
.wbk{display:inline-flex;align-items:flex-end;justify-content:center;min-width:44px;height:30px;border-bottom:var(--sw) solid var(--ink);margin:0 2px;font-size:22px}
.lp{display:grid;gap:10px 14px;align-content:center;height:100%}
.lp-authored{gap:6px 12px}
.lp-bank{grid-column:1/-1;text-align:center;font-size:14px}
.lp-cell{display:flex;align-items:center;gap:8px}
.lp-tr{justify-content:flex-start;padding-left:10px}
.lp-line{flex:1;height:30px;border-bottom:var(--sw) solid var(--ink);display:flex;align-items:flex-end;justify-content:center;font-size:20px}
.ls{display:flex;flex-direction:column;justify-content:space-around;gap:6px;height:100%}
.ls-row{display:flex;align-items:center;gap:8px}
.ls-lead{width:66px;display:flex;justify-content:center}
.ls-w{font-size:19px}
.ls-s{position:relative;display:flex}
.ls-c{width:24px;text-align:center;font-weight:700;font-size:20px;font-family:'Andika'}
.ls-ring{position:absolute;top:-3px;bottom:-3px;border:2.6px solid var(--acc);border-radius:99px}
.wg{display:flex;align-items:center;justify-content:space-around;gap:14px;height:100%}
.wg-box{position:relative;display:grid;border:var(--sw) solid var(--ink);border-radius:6px;flex:none}
.wg-svg{position:absolute;left:0;top:0}
.wg-c{position:relative;display:flex;align-items:center;justify-content:center;font-weight:700;font-size:inherit}
.wg-bank{display:flex;flex-direction:column;align-items:center;gap:6px;border:var(--sw) dashed var(--ink);border-radius:var(--r);padding:6px 10px}
.wg-ws{display:grid;grid-template-columns:1fr 1fr;gap:6px 14px}
.wg-w{display:flex;align-items:center;gap:6px;font-size:18px}.wg-big{flex-direction:column;justify-content:center;gap:12px}.wg-big .wg-bank{width:100%;box-sizing:border-box}.wg-big .wg-ws{grid-template-columns:repeat(4,1fr);width:100%}.wg-big .wg-w{font-size:20px}.wg-big .wb-t{font-size:17px}
.wl{display:flex;align-items:center;gap:12px;height:100%}
.wl-body{flex:1;display:flex;flex-direction:column;justify-content:space-around;gap:6px;height:100%}
.wl-pr{font-size:14px;font-weight:700;color:#444}
.wl-line{display:flex;align-items:flex-end;gap:6px;height:30px;border-bottom:var(--sw) solid var(--ink);font-size:16px}
.wl-n{font-weight:700}
.wl-st{font-weight:700;white-space:nowrap}
.wl-fill{flex:1;font-size:15px}
.dw{height:100%}
.tb{display:grid;gap:8px;align-items:center;justify-items:center;height:100%}
.tb-cell{display:flex;flex-direction:column;align-items:center;gap:4px}
.tb-t{font-weight:700;color:#c2c2c2;line-height:1;-webkit-text-stroke:1px #9a9a9a;letter-spacing:2px}
.tb-line{width:64px;height:30px;border-bottom:var(--sw) solid var(--ink);display:flex;align-items:flex-end;justify-content:center;font-size:24px}.tb-rows{display:flex;flex-direction:column;justify-content:center;align-items:stretch;gap:8px;height:100%;padding:0 10px}.tb-row{display:flex;align-items:flex-end;justify-content:center;gap:12px;min-width:0}.tb-cp .tb-row{justify-content:flex-start}.tb-row .tb-t{letter-spacing:1px;white-space:nowrap}.tb-st .tb-row{flex-direction:column;align-items:stretch;gap:2px}.tb-st .tb-copy{flex:none;height:20px;justify-content:flex-start}.tb-copy{flex:1;min-width:90px;height:26px;border-bottom:var(--sw) solid var(--ink);display:flex;align-items:flex-end;justify-content:center;white-space:nowrap}
.mz{display:flex;align-items:center;justify-content:center;gap:6px;height:100%}
.mz-end{display:flex}
.mz-svg{flex:none}
.tp{display:flex;flex-direction:column;justify-content:space-around;height:100%;gap:6px}
.tp-row{display:flex;align-items:center;gap:8px}
.pt{display:flex;flex-direction:column;justify-content:space-around;gap:6px;height:100%}
.pt-row{display:flex;align-items:center;justify-content:space-between;gap:6px}
.pt-seq{display:flex;align-items:center;gap:3px}
.pt-c{display:flex;align-items:center;justify-content:center;min-width:28px;height:38px}
.pt-c .tx{font-size:19px}
.pt-blank{border:var(--sw) dashed var(--ink);border-radius:8px;width:40px}
.pt-ch{display:flex;gap:4px;border-left:1.5px dashed #b0b0b0;padding-left:6px}
.os{display:flex;justify-content:space-around;align-items:center;height:100%;gap:6px}
.os-c{display:flex;flex-direction:column;align-items:center;gap:6px;border:1.5px solid #b0b0b0;border-radius:var(--r);padding:6px}
.os-col{flex-direction:column;align-items:stretch}
.os-tx{flex-direction:row;justify-content:space-between;padding:4px 8px}
.os-t{font-size:16px;font-weight:700}
.scn{position:relative;display:block}
.scn-svg{position:absolute;left:0;top:0}
.po{display:grid;gap:8px;justify-items:center;align-items:center;height:100%}
.po-cell{display:flex;flex-direction:column;align-items:center;gap:6px}
.po-ch{display:flex;flex-direction:column;gap:2px;align-items:center}
.ps-c{font-size:15px;padding:1px 8px}
.ccm{display:flex;align-items:center;justify-content:space-around;gap:12px;height:100%}
.ccm-col{flex-direction:column;justify-content:center}.cc-leg-big{gap:4px 22px}.cc-leg-big .cc-lg{font-size:19px}.cc-leg-big .cc-lg i{width:24px;height:24px}
.sec-one .ins{font-size:18px}
.cc-grid{display:grid;border:var(--sw) solid var(--ink)}
.cc-cell{display:flex;align-items:center;justify-content:center;font-size:12px;font-weight:700;border:.8px solid #8a8a8a}
.cc-leg{display:flex;flex-direction:column;gap:5px}
.cc-leg-row{flex-direction:row;flex-wrap:wrap;justify-content:center;gap:4px 12px}
.cc-lg{display:flex;align-items:center;gap:6px;font-size:15px;font-weight:700}
.cc-lg i{display:block;width:16px;height:16px;border-radius:4px;border:1.5px solid var(--ink)}
.cpx{display:flex;flex-direction:column;gap:6px;height:100%;justify-content:center}
.cp-g{display:grid;gap:4px 6px;justify-items:center}
.cp-c{display:flex;flex-direction:column;align-items:center;gap:1px}
.cp-code{font-weight:700;font-size:16px;border:1.5px solid var(--ink);border-radius:8px;padding:0 6px}
.cp-ans{height:14px;font-size:12px;line-height:14px;overflow:hidden}
.cp-ans .ans{font-size:11px;line-height:14px}
.dp{display:flex;justify-content:space-around;align-items:center;height:100%}
.shp{display:block;flex:none}
.sf-c{padding:2px}
.st{display:grid;gap:6px;justify-items:center;align-items:center;height:100%}
.st-c{display:flex;flex-direction:column;align-items:center;gap:4px}
.st-n{font-weight:700;font-size:15px;color:#9a9a9a;letter-spacing:1px}
.ss{display:flex;flex-direction:column;justify-content:space-around;gap:4px;height:100%}
.ss-row{display:flex;align-items:center;gap:7px;justify-content:center}
.ss-l{font-size:13px;font-weight:700}
.sp{display:flex;flex-direction:column;gap:6px;height:100%;justify-content:space-around}
.sp-it{display:flex;flex-direction:column;gap:4px;flex:1}
.sp-t{display:flex;align-items:center;gap:8px;font-size:15px;font-weight:700;line-height:1.2}
.sp-work{flex:1;min-height:20px;border:1.5px dashed #b0b0b0;border-radius:8px}
.sp-a{display:flex;align-items:center;gap:6px;justify-content:flex-end}
.sp-u{font-size:14px;font-weight:700}
.pg{display:flex;flex-direction:column;justify-content:center;gap:0;height:100%}
.pg-row{display:flex;align-items:center;gap:6px}
.pg-lab{width:74px;text-align:right;font-size:14px;font-weight:700}
.pg-cells{display:flex;border-left:2px solid var(--ink)}
.pg-c{display:flex;align-items:center;justify-content:center;width:36px;height:34px;border:1px dashed #c8c8c8;border-left:none}
.pg-axis .pg-c{border:none;height:16px;font-size:11px;font-weight:700}
.bg{display:flex;align-items:center;justify-content:center;gap:14px;height:100%}
.bg-labs{display:flex}
.bg-labs span{display:flex;justify-content:center}
.bg-tally{display:flex;flex-direction:column;gap:4px}
.bg-tally span{display:flex;align-items:center;gap:6px;font-size:16px}
.gq{display:flex;flex-direction:column;justify-content:space-around;gap:6px;height:100%}
.gq-row{display:flex;align-items:center;justify-content:space-between;gap:8px}
.gq-t{display:flex;align-items:center;gap:4px;font-size:15px;font-weight:700}
.me{display:flex;flex-direction:column;justify-content:space-around;gap:6px;height:100%}
.me-row{display:flex;align-items:center;justify-content:space-between;gap:8px}
.me-m{display:flex;flex-direction:column;gap:2px}
.me-pic{display:flex;justify-content:center}
.me-cubes{display:flex}
.me-cubes i{display:block;border:1.5px solid var(--ink);background:#eee}
.me-ruler{display:flex;border-top:2px solid var(--ink)}
.me-tk{font-size:10px;border-left:1.5px solid var(--ink);height:14px;padding-left:1px}
.me-a{display:flex;align-items:center;gap:4px}
.co{display:flex;flex-direction:column;justify-content:space-around;gap:6px;height:100%}
.co-row{display:flex;align-items:center;gap:8px;justify-content:space-between}
.co-cs{display:flex;gap:4px;align-items:center;flex-wrap:wrap}
.coin{display:flex;align-items:center;justify-content:center;border-radius:50%;border:2px solid var(--ink);background:#eee;flex:none}
.coin b{font-size:11px}
.co-tag{font-weight:700;font-size:16px;border:1.5px solid var(--ink);border-radius:6px;padding:0 6px}
.co-eq{font-weight:700;font-size:20px}
.ar{display:flex;justify-content:space-around;align-items:center;gap:10px;height:100%}
.ar-c{display:flex;flex-direction:column;align-items:center;gap:6px}
.ar-g{display:flex;flex-direction:column;gap:3px}
.ar-r{display:flex;gap:3px}
.ar-d{display:block;width:14px;height:14px;border-radius:50%;background:var(--ink)}
.ar-eq{display:flex;align-items:center;gap:4px;flex-wrap:wrap;justify-content:center}
.ar-l{font-size:11px;font-weight:700}
.cu{display:flex;justify-content:center;align-items:center;height:100%}
.cu-svg{width:100%;height:100%}
"""


def register() -> None:
    MS.BLOCKS.update(NEW_BLOCKS)
    MS.VALIDATORS.update(NEW_VALIDATORS)
    if CSS not in MS.EXTRA_CSS:
        MS.EXTRA_CSS.append(CSS)
