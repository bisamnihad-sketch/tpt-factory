"""iTPT v2 deterministic renderer (Milestone 2).

Renders validated v2 activity / packet JSON directly to student pages, What's Included / TOC,
Answer Keys divider, and Answer Keys — without msplan overlay stitching.

Supports all 78 canonical modes across BOTH:
  - Classic single-layout templates (classic-default, dashed-grid, classic-sharp-box,
    playful-pill-rows, doodle-margin-frame, scalloped-ribbon, clean-classroom-rows)
  - Multi-section branded template (multi-section-branded)
"""
from __future__ import annotations

import copy
import hashlib
import random
import re
import textwrap
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .. import activity_templates as AT
from .. import multisection as MS
from .. import msblocks as MSB
from .. import mspuzzles as MSP
from .. import msscience as MSS
from .. import packet as PKT
from ..common import font_css
from ..mstheme import NAMES as PIC_NAMES
from . import registry as R
from . import validator as V

MSP.register()

CLASSIC_TEMPLATES = (
    "classic-default",
    "dashed-grid",
    "classic-sharp-box",
    "playful-pill-rows",
    "doodle-margin-frame",
    "scalloped-ribbon",
    "clean-classroom-rows",
)
MULTISECTION_TEMPLATE = "multi-section-branded"

SCIENCE_MODES = set(R.SCIENCE_TYPES)
PUZZLE_MODES = {
    "sudoku", "crossword", "word_scramble", "secret_code",
    "hidden_picture", "spot_the_difference", "logic_grid",
}
MS_ONLY_CLASSIC_MODES = SCIENCE_MODES | PUZZLE_MODES

# Ensure every clipart key in shared/clipart/clean can be looked up by packet.Art too.
class V2Art(PKT.Art):
    """Art loader that checks an optional build art_dir first, then shared clipart pools."""

    def __init__(self, art_dir: Path | str | None = None, extra_dirs: tuple[Path, ...] = ()):
        dirs: list[Path] = []
        if art_dir:
            dirs.append(Path(art_dir))
        dirs.extend(Path(d) for d in extra_dirs)
        dirs.extend(Path(d) for d in MS.CLIP_DIRS)
        super().__init__(dirs[0] if dirs else Path("."))
        self.dirs = dirs

    def path(self, name: str) -> Path:
        fn = name if str(name).endswith(".png") else f"{name}.png"
        for d in self.dirs:
            p = d / fn
            if p.is_file():
                return p
        raise FileNotFoundError(f"v2 art {name!r} not found in {[str(d) for d in self.dirs]}")


@dataclass
class RenderedActivity:
    mode: str
    activity_type: str
    grade: str
    template_id: str
    title: str
    skill: str
    direction: str
    key_rule: str
    has_key: bool
    student_html: str
    key_html: str | None
    page_kind: str  # "svg" or "ms"


@dataclass
class RenderedPacket:
    title: str
    slug: str
    grade: str
    template_id: str
    brand: str
    pages: list[dict[str, Any]] = field(default_factory=list)
    toc: list[tuple[int, str, str, str]] = field(default_factory=list)
    keymap: dict[int, int] = field(default_factory=dict)
    divider_page: int | None = None
    html: str = ""


def needs_key(mode: str) -> bool:
    """Strictly follow the mode's v2 key_rule: only 'no key*' modes omit an answer key."""
    return not str(R.MODES[mode]["key_rule"]).strip().lower().startswith("no key")


def _pic_display_name(key: str) -> str:
    return PIC_NAMES.get(key, str(key).replace("_", " "))


def canonical_direction(activity: dict, mode: str, grade: str) -> str:
    """Return the exact canonical v2 direction for (mode, grade), filling {target} when needed."""
    g = R.norm_grade(grade) or R.MODES[mode]["grades"][0]
    d = R.direction_for(mode, g)
    if "{target}" in d:
        p = activity.get("params") or {}
        t = p.get("target_art") or p.get("target") or "matching picture"
        tname = _pic_display_name(str(t))
        # Preserve an already-filled valid canonical instruction if present, else format cleanly
        instr = str(activity.get("instr") or "").strip()
        if instr and "circle how many" in instr.lower() and instr.lower().startswith("color every "):
            return instr
        return d.replace("{target}", tname)
    return d


def _deterministic_seed(mode: str, activity: dict) -> int:
    raw = f"{mode}:{activity.get('title', '')}:{sorted((activity.get('params') or {}).keys())}"
    return int(hashlib.sha256(raw.encode("utf-8")).hexdigest()[:8], 16)


def _brand_dict(brand: dict | str | None) -> dict:
    if isinstance(brand, dict):
        return dict(brand)
    name = str(brand).strip() if brand else "Oak & Wonder Studio"
    return {"store_name": name, "name": name}


def _esc(s: Any) -> str:
    return MS.esc(str(s))


def _inject_svg_attrs(svg_str: str, attrs: dict[str, str]) -> str:
    extra = " ".join(f'{k}="{_esc(v)}"' for k, v in attrs.items())
    return re.sub(r"<svg\b", f"<svg {extra}", svg_str, count=1)


# ---- Classic parameter normalization (v2 -> packet.py / activities_extra.py) --------------------------------


def normalize_sequence_params(params: dict) -> dict:
    """Keep every sequence_123 row and normalize dict cells to [art, order].

    Models sometimes return rows as objects ({"pictures": [...]}) instead of lists.
    Dropping those rows left an empty list and failed validation with
    "needs at least 1 item(s), has 0" / "no sequence rows".
    """
    if not isinstance(params, dict):
        return {}
    p = dict(params)
    rows = p.get("rows")
    if not rows:
        for alt in ("items", "sequences", "stories"):
            if p.get(alt):
                rows = p.get(alt)
                break
    if isinstance(rows, dict):
        rows = [rows]
    if not isinstance(rows, list):
        return p

    def _order(v):
        try:
            return int(v)
        except (TypeError, ValueError):
            return 1

    def _cell(it):
        if isinstance(it, dict):
            art = it.get("art") or it.get("picture") or it.get("pic") or it.get("image") or ""
            order = it.get("order", it.get("n", it.get("num", 1)))
            return [str(art), _order(order)]
        return it

    norm_rows = []
    for row in rows:
        cells = row
        if isinstance(row, dict):
            cells = row.get("pictures") or row.get("items") or row.get("cells") or row.get("row") or row.get("pics")
            if cells is None and any(k in row for k in ("art", "picture", "pic")):
                # A flat list of picture objects was stored as rows of dicts? handled below if cells is list
                cells = None
        if isinstance(cells, dict):
            cells = [cells]
        if not isinstance(cells, list):
            # Keep an unrecognized row rather than deleting the activity's content.
            if isinstance(row, list):
                cells = row
            else:
                continue
        norm_rows.append([_cell(it) for it in cells])
    if norm_rows:
        p["rows"] = norm_rows
    elif isinstance(p.get("rows"), list) and not p.get("rows"):
        p["rows"] = []
    return p


def _fill_item_parts(it: dict) -> tuple[str, str, str]:
    before = str(it.get("before") or "").strip()
    after = str(it.get("after") or "").strip()
    sentence = str(it.get("sentence") or it.get("text") or "").strip()
    if not before and not after and sentence:
        import re as _re
        m = _re.search(r"_{2,}", sentence)
        if m:
            before = sentence[:m.start()].strip()
            after = sentence[m.end():].strip()
        else:
            before = sentence
    return before, after, sentence


def classic_fill_would_overflow(params: dict) -> bool:
    """Classic fill_in_the_blank draws before + a 160px blank + after on one line."""
    items = params.get("items") or []
    for it in items[:4]:
        if not isinstance(it, dict):
            continue
        before, after, _ = _fill_item_parts(it)
        tx = 224 if it.get("art") else 84
        bw = len(before) * 14 if before else 0
        lx = tx + (bw + 16 if before else 0)
        after_x = lx + 174
        # Right content edge is about 746; leave a small margin.
        if after and after_x + len(after) * 14 > 742:
            return True
        if lx + 160 > 750:
            return True
    return False


def classic_reading_would_drop(params: dict) -> bool:
    """Classic reading draws at most 5 passage lines and 3 questions."""
    import textwrap as _tw
    qs = params.get("questions") or []
    if isinstance(qs, list) and len(qs) > 3:
        return True
    raw_pass = params.get("passage") or params.get("lines") or []
    if isinstance(raw_pass, str):
        raw_lines = [s.strip() for s in raw_pass.splitlines() if s.strip()]
    elif isinstance(raw_pass, list):
        raw_lines = [str(s).strip() for s in raw_pass if str(s).strip()]
    else:
        raw_lines = []
    max_chars = 31 if params.get("art") else 45
    wrapped = []
    for ln in raw_lines:
        wrapped.extend(_tw.wrap(ln, width=max_chars) or [ln])
    return len(wrapped) > 5


def _prep_classic_params(mode: str, atype: str, params: dict) -> dict:
    p = PKT.normalise_params(copy.deepcopy(params))
    if atype in ("trace_words", "trace_and_copy_words"):
        words = []
        for w in p.get("words") or []:
            words.append({"word": w} if isinstance(w, str) else dict(w))
        p["words"] = words
    elif atype == "trace_sentences":
        sents = []
        for s in p.get("sentences") or []:
            sents.append({"sentence": s} if isinstance(s, str) else dict(s))
        p["sentences"] = sents
    elif atype == "letter_sound_write":
        # v2 uses mode letter_sound_write_first/last/missing; classic uses item["pos"]
        pos_default = {"letter_sound_write_first": "first", "letter_sound_write_last": "last",
                       "letter_sound_write_missing": "vowel"}.get(mode)
        for it in p.get("items") or []:
            if isinstance(it, dict) and pos_default and "pos" not in it:
                it["pos"] = pos_default
    elif atype == "blends_cvce":
        if "mode" not in p:
            p["mode"] = "cvce" if mode == "blends_cvce_silent_e" else "blend"
    elif atype == "clock_time":
        if "mode" not in p:
            p["mode"] = "draw" if mode == "clock_time_draw" else "read"
    elif atype == "dot_to_dot":
        from .. import activities_extra as _AE
        pic = str(p.get("picture") or p.get("art") or "kite").strip().lower()
        mx = int(p.get("max_num") or 10)
        if pic not in _AE._OUTLINES or len(_AE._OUTLINES[pic]) > mx:
            pic = "kite"
        p["picture"] = pic
    elif atype == "position_words":
        pmap = {"next to": "beside", "under": "below", "on": "above", "over": "above"}
        for it in p.get("items") or []:
            if isinstance(it, dict):
                it["position"] = pmap.get(str(it.get("position", "")).lower(), it.get("position"))
                for c in it.get("choices") or []:
                    if isinstance(c, dict) and "position" in c:
                        c["position"] = pmap.get(str(c["position"]).lower(), c["position"])
    elif atype == "read_bar_graph":
        qs = []
        for q in p.get("questions") or []:
            if isinstance(q, str):
                qs.append({"q": q, "answer": ""})
            elif isinstance(q, dict):
                qq = dict(q)
                if not qq.get("q"):
                    qq["q"] = qq.get("question") or qq.get("text") or qq.get("prompt") or ""
                qs.append(qq)
        if qs:
            p["questions"] = qs
    elif atype == "bigger_smaller":
        if mode == "bigger_smaller_bigger":
            p.setdefault("ask", "bigger")
        elif mode == "bigger_smaller_smaller":
            p.setdefault("ask", "smaller")
    return p


def _available_pic(name: str, fallback: str = "star") -> str:
    fn = f"{name}.png"
    for d in MS.CLIP_DIRS:
        if (Path(d) / fn).is_file():
            return name
    return fallback


# ---- Direct v2 -> multisection.BLOCKS mapper (zero msplan) --------------------------------------------------

def _coin_val(c: Any) -> int:
    if isinstance(c, int):
        return c
    m = {"q": 25, "quarter": 25, "d": 10, "dime": 10, "n": 5, "nickel": 5, "p": 1, "penny": 1}
    return m.get(str(c).strip().lower(), 1)


def _norm_pos(pos: str) -> str:
    m = {"over": "above", "on top": "on", "underneath": "under", "below": "under",
         "next to": "beside", "in front": "beside", "in front of": "beside", "inside": "on", "behind": "beside"}
    s = str(pos or "on").strip().lower()
    return m.get(s, s if s in ("on", "under", "above", "beside") else "on")


def _norm_shape(s: str) -> str:
    k = str(s or "circle").strip().lower()
    return k if k in ("circle", "square", "triangle", "rectangle", "star", "oval", "diamond", "heart", "hexagon", "pentagon", "trapezoid") else "circle"


def _sec(btype: str, title: str, num: int = 1, span: int = 12, single: bool = False, **kw) -> dict:
    d = {"type": btype, "title": _esc(title), "num": num, "span": span}
    if single:
        d["single"] = True
    d.update(kw)
    return d


def _puzzle_section(mode: str, params: dict, grade: str, direction: str, seed: int) -> list[dict]:
    rng = random.Random(seed)
    band = grade if grade in ("prek", "k", "1", "2") else "k"
    if mode == "sudoku":
        n = int(params.get("size") or (4 if band in ("prek", "k") else 4))
        n = 6 if n >= 6 else 4
        br, bc = (2, 3) if n == 6 else (2, 2)
        givens = max(4, n * n // 2)
        grid, sol = MSP.make_sudoku(rng, n, br, bc, givens)
        syms = [{"text": str(i + 1)} for i in range(n)]
        return [{"sections": [_sec("sudoku", direction, single=True, n=n, br=br, bc=bc,
                                   grid=grid, solution=sol, symbols=syms, text=True,
                                   cell=56 if n == 4 else 44)]}]

    if mode == "crossword":
        raw_words = [str(w).strip().lower() for w in (params.get("words") or []) if str(w).strip().isalpha()]
        pool = raw_words + [w for w in ("cat", "hat", "sun", "run", "dog", "log", "bug", "cup") if w not in raw_words]
        placed = None
        for _ in range(40):
            cand = list(pool)
            rng.shuffle(cand)
            placed = MSP.build_crossword(rng, cand, 9, 8, 3)
            if placed:
                break
        if not placed:
            placed = [("cat", 0, 0, "A"), ("cup", 0, 0, "D"), ("top", 0, 2, "D")]
        word_dicts = [{"word": w, "r": rr, "c": cc, "dir": dd} for w, rr, cc, dd in placed]
        numbered = MSP.number_words(word_dicts)
        # Attach simple picture clues when available, else word-length hint
        for it in numbered:
            w = it["word"]
            if _available_pic(w, "") == w:
                it["obj"] = w
            else:
                it["clue"] = f"{len(w)} letters ({w[0]}...)"
        cols = max(it["c"] + (len(it["word"]) if it["dir"] == "A" else 1) for it in numbered)
        rows = max(it["r"] + (len(it["word"]) if it["dir"] == "D" else 1) for it in numbered)
        return [{"sections": [_sec("crossword", direction, single=True, words=numbered,
                                   cols=cols, rows=rows, cell=36)]}]

    if mode == "word_scramble":
        raw_words = [str(w).strip().lower() for w in (params.get("words") or []) if str(w).strip()]
        if len(raw_words) < 3:
            for w in ("cat", "sun", "dog", "hat"):
                if w not in raw_words:
                    raw_words.append(w)
                if len(raw_words) >= 4:
                    break
        items = []
        for w in raw_words[:6]:
            chars = list(w)
            if len(chars) > 1:
                for _ in range(10):
                    rng.shuffle(chars)
                    if "".join(chars) != w:
                        break
                if "".join(chars) == w:
                    chars = chars[1:] + chars[:1]
            it = {"word": w, "scrambled": "".join(chars)}
            if _available_pic(w, "") == w:
                it["obj"] = w
            items.append(it)
        return [{"sections": [_sec("word_scramble", direction, single=True, items=items, rowh=74)]}]

    if mode == "secret_code":
        msgs = [str(m).strip().upper() for m in (params.get("messages") or ["HI"]) if str(m).strip()]
        letters = sorted({ch for m in msgs for ch in m if ch.isalpha()})
        if len(letters) < 4:
            for ch in "CATS":
                if ch not in letters:
                    letters.append(ch)
        code = {ch: i + 1 for i, ch in enumerate(letters)}
        return [{"sections": [_sec("cryptogram", direction, single=True, code=code,
                                   messages=msgs[:4], cell=34)]}]

    if mode == "hidden_picture":
        targets = [_available_pic(str(t)) for t in (params.get("targets") or ["star"])][:2]
        per = max(2, min(4, int(params.get("count") or 3)))
        clutter_pool = [p for p in ("leaf", "corn", "bell", "house", "fish", "cup", "hat", "sun") if p not in targets]
        objs = []
        for t in targets:
            objs.extend([(t, True)] * per)
        for i in range(6):
            objs.append((clutter_pool[i % len(clutter_pool)], False))
        w, h, sz = 540, 340, 56
        boxes = MSP.scatter(rng, [sz] * len(objs), w, h, gap=10, rot=12)
        items = [{"obj": o, "x": bx, "y": by, "s": sz, "rot": rng.randint(-12, 12), "target": is_t}
                 for (o, is_t), (bx, by) in zip(objs, boxes)]
        target_specs = [{"obj": t, "n": per} for t in targets]
        return [{"sections": [_sec("hidden_pics", direction, single=True, targets=target_specs,
                                   items=items, w=w, h=h)]}]

    if mode == "spot_the_difference":
        diffs = max(2, min(5, int(params.get("count") or 3)))
        pool = ["cat", "dog", "sun", "star", "leaf", "bell", "house", "corn"]
        w, h, sz = 250, 260, 50
        n_items = max(diffs + 2, 6)
        chosen = pool[:n_items]
        boxes = MSP.scatter(rng, [sz] * n_items, w, h, gap=8, rot=0)
        a_items = [{"obj": o, "x": bx, "y": by, "s": sz, "rot": 0} for o, (bx, by) in zip(chosen, boxes)]
        b_items = copy.deepcopy(a_items)
        alt_pool = ["fish", "hat", "cup", "ball", "cake"]
        marks = []
        for i in range(diffs):
            b_items[i]["obj"] = alt_pool[i % len(alt_pool)]
            marks.append({"x": b_items[i]["x"], "y": b_items[i]["y"], "s": sz})
        return [{"sections": [_sec("spot_diff", direction, single=True, a=a_items, b=b_items,
                                   marks=marks, n=diffs, w=w, h=h)]}]

    if mode == "logic_grid":
        people = list(params.get("people") or ["Sam", "Mia", "Leo"])[:3]
        things = list(params.get("things") or ["cat", "dog", "fish"])[:3]
        sol = list(range(min(len(people), len(things))))
        clues = list(params.get("clues") or [f"{people[0]} has the {things[0]}.", f"{people[1]} does not have the {things[2]}."])
        return [{"sections": [_sec("logic_grid", direction, single=True, people=people,
                                   things=things, solution=sol, clues=clues, cell=46)]}]

    raise ValueError(f"unhandled puzzle mode: {mode}")


def _science_sections(mode: str, activity: dict, grade: str, direction: str, seed: int) -> list[dict]:
    rng = random.Random(seed)
    band = grade if grade in ("prek", "k", "1", "2") else "k"
    secs = MSS.sections_for({"type": mode, "params": activity.get("params") or {}}, rng, band)
    # Guarantee the canonical v2 direction appears verbatim on the first section header.
    if secs:
        secs[0] = dict(secs[0])
        secs[0]["title"] = _esc(direction)
    rows = []
    for idx, s in enumerate(secs[:2], 1):
        sc = dict(s)
        sc["num"] = idx
        sc.setdefault("span", 12)
        rows.append({"sections": [sc]})
    return rows


def v2_activity_to_ms_rows(activity: dict, mode: str, grade: str, direction: str) -> list[dict]:
    """Deterministically translate a validated v2 activity into multisection rows (zero msplan)."""
    p = activity.get("params") or {}
    seed = _deterministic_seed(mode, activity)

    if mode in PUZZLE_MODES:
        return _puzzle_section(mode, p, grade, direction, seed)
    if mode in SCIENCE_MODES:
        return _science_sections(mode, activity, grade, direction, seed)

    # 1. Counting
    if mode == "count_and_circle":
        items = [{"obj": _available_pic(it["art"]), "n": int(it["count"]), "choices": [int(c) for c in it["choices"]]}
                 for it in p["items"][:4]]
        return [{"sections": [_sec("count_circle", direction, single=True, items=items, size=34, cap=5)]}]

    if mode == "count_and_write":
        items = [{"obj": _available_pic(it["art"]), "n": int(it["count"])} for it in p["items"][:4]]
        return [{"sections": [_sec("count_write", direction, single=True, items=items, size=34, cap=4)]}]

    if mode == "ten_frames":
        rows = [{"n": int(it["count"]), "mode": "read"} for it in p["items"][:4]]
        return [{"sections": [_sec("ten_frame", direction, single=True, rows=rows)]}]

    # 2. Tracing
    if mode == "trace_numbers":
        items = [{"text": str(n)} for n in p["numbers"][:8]]
        return [{"sections": [_sec("trace_big", direction, single=True, items=items, fs=46,
                                   cols=min(4, max(2, len(items))))]}]

    if mode == "trace_shapes":
        shapes = [_norm_shape(s) for s in p["shapes"][:4]]
        return [{"sections": [_sec("shape_trace", direction, single=True, shapes=shapes, size=66)]}]

    if mode == "dot_to_dot":
        raw_s = str(p.get("picture") or p.get("art") or "kite").strip().lower()
        shape = raw_s if raw_s in MSB.DOT_SHAPES else "kite"
        mx = int(p.get("max_num") or 10)
        labels = [str(i) for i in range(1, mx + 1)]
        return [{"sections": [_sec("dot_path", direction, single=True,
                                   items=[{"shape": shape, "labels": labels, "w": 360, "h": 300, "dots": mx, "big": True}])]}]

    if mode == "trace_words":
        items = [{"text": w["word"] if isinstance(w, dict) else str(w)} for w in p["words"][:6]]
        return [{"sections": [_sec("trace_big", direction, single=True, items=items, fs=36,
                                   rows_layout="rows", write=False)]}]

    if mode == "trace_and_copy_words":
        words = [w["word"] if isinstance(w, dict) else str(w) for w in p["words"][:6]]
        return [{"sections": [_sec("trace_write", direction, single=True, words=words)]}]

    if mode in ("trace_sentences", "trace_sentences_copy"):
        items = [{"text": s["sentence"] if isinstance(s, dict) else str(s)} for s in p["sentences"][:4]]
        copy_flag = (mode == "trace_sentences_copy") or bool(p.get("copy"))
        return [{"sections": [_sec("trace_big", direction, single=True, items=items, fs=24,
                                   rows_layout="stack" if copy_flag else "rows", write=copy_flag)]}]

    # 3. Comparing
    if mode == "compare_quantities":
        if grade == "prek":
            pairs = [{"obj": _available_pic(it.get("left_art") or "corn"),
                      "left": int(it["left_count"]), "right": int(it["right_count"]), "ask": "more"}
                     for it in p["items"][:3]]
            return [{"sections": [_sec("circle_more", direction, single=True, pairs=pairs, size=28, cap=4)]}]
        pairs = [(int(it["left_count"]), int(it["right_count"])) for it in p["items"][:6]]
        return [{"sections": [_sec("compare_numbers", direction, single=True, pairs=pairs)]}]

    if mode in ("bigger_smaller_bigger", "bigger_smaller_smaller", "bigger_smaller_mixed"):
        items = []
        for it in p["items"][:4]:
            ask_raw = it.get("ask") or p.get("ask") or ("smaller" if mode == "bigger_smaller_smaller" else "bigger")
            ask = "smallest" if ask_raw == "smaller" else "biggest"
            sizes = [66, 36] if it.get("bigger_side", "left") == "left" else [36, 66]
            items.append({"obj": _available_pic(it["art"]), "sizes": sizes, "ask": ask})
        return [{"sections": [_sec("size_order", direction, single=True, items=items)]}]

    if mode == "order_by_size":
        base_sizes = [32, 48, 64]
        items = []
        for it in p["items"][:3]:
            ord_idx = it.get("order") or [1, 0, 2]
            sizes = [base_sizes[i % 3] for i in ord_idx[:3]]
            items.append({"obj": _available_pic(it["art"]), "sizes": sizes})
        return [{"sections": [_sec("size_order", direction, single=True, items=items)]}]

    # 4. Patterns
    if mode == "pattern_ab":
        items = []
        for r in p["rows"][:4]:
            items.append({
                "seq": [{"obj": _available_pic(x)} for x in r["seq"]],
                "choices": [{"obj": _available_pic(c)} for c in r["choices"]],
                "answer": {"obj": _available_pic(r["answer"])},
            })
        return [{"sections": [_sec("pattern", direction, single=True, items=items, size=32)]}]

    # 5. Sorting & Matching
    if mode == "category_sort":
        heads = [str(c) for c in p["categories"][:3]]
        bank, members = [], []
        for it in p["items"][:6]:
            bank.append({"obj": _available_pic(it["art"])})
            cat = str(it["category"])
            members.append(heads.index(cat) if cat in heads else 0)
        return [{"sections": [_sec("sort_cols", direction, single=True, mode="line",
                                   heads=heads, bank=bank, members=members, size=38, h=220)]}]

    if mode == "match_same":
        arts = [_available_pic(a) for a in p["art"][:4]]
        order = p.get("order") or list(range(len(arts)))
        right_arts = [arts[i] for i in order[:len(arts)]]
        # pairs[i] = index in right_arts matching left[i]
        pairs = [right_arts.index(a) for a in arts]
        return [{"sections": [_sec("match_pairs", direction, single=True,
                                   left=[{"obj": a} for a in arts],
                                   right=[{"obj": a} for a in right_arts],
                                   pairs=pairs, size=42, row_h=56, left_w=120, right_w=120)]}]

    if mode == "find_and_color":
        target = _available_pic(p["target_art"])
        grid = [_available_pic(x) for x in p["grid"][:12]]
        targets = [i for i, x in enumerate(grid) if x == target]
        return [{"sections": [_sec("pic_find", direction, single=True, obj=target,
                                   label=_pic_display_name(target), pics=grid,
                                   targets=targets, cols=4, size=38)]}]

    # 6. Addition / Subtraction / Bonds / Number Line
    if mode == "addition_pictures":
        items = [{"obj": _available_pic(it["art"]), "a": int(it["a"]), "b": int(it["b"])} for it in p["items"][:4]]
        return [{"sections": [_sec("add_pictures", direction, single=True, items=items, size=26, cap=4)]}]

    if mode == "subtraction_crossout":
        items = [{"obj": _available_pic(it["art"]), "n": int(it["total"]), "k": int(it["take_away"])} for it in p["items"][:4]]
        return [{"sections": [_sec("take_away", direction, single=True, items=items, size=26, cap=5)]}]

    if mode == "number_bonds":
        items = []
        for it in p["items"][:4]:
            miss = it.get("missing") or ("part2" if it.get("part2") is None else "part1" if it.get("part1") is None else "whole")
            w = it.get("whole")
            p1 = it.get("part1")
            p2 = it.get("part2")
            if w is None:
                w = int(p1) + int(p2)
            elif p1 is None:
                p1 = int(w) - int(p2)
            elif p2 is None:
                p2 = int(w) - int(p1)
            blank = "whole" if miss == "whole" else (0 if miss == "part1" else 1)
            items.append({"whole": int(w), "parts": [int(p1), int(p2)], "blank": blank})
        return [{"sections": [_sec("number_bond", direction, single=True, items=items)]}]

    if mode == "number_line_jumps":
        items = [(int(it["a"]), str(it.get("op") or "+"), int(it["b"])) for it in p["items"][:6]]
        return [{"sections": [_sec("number_sentence", direction, single=True, items=items, cols=2)]}]

    # 7. Sequences
    if mode == "missing_numbers":
        rows = []
        for r in p["rows"][:4]:
            # Infer start, step, blanks
            known = [(i, v) for i, v in enumerate(r) if v is not None]
            if len(known) >= 2:
                step = (known[1][1] - known[0][1]) // max(1, (known[1][0] - known[0][0]))
            else:
                step = 1
            start = known[0][1] - known[0][0] * step if known else 1
            blanks = [i for i, v in enumerate(r) if v is None]
            rows.append({"start": int(start), "step": int(step), "n": len(r), "blanks": blanks})
        return [{"sections": [_sec("missing_number", direction, single=True, rows=rows)]}]

    if mode == "sequence_123":
        row0 = p["rows"][0]
        items = [{"obj": _available_pic(pair[0]), "order": int(pair[1])} for pair in row0[:4]]
        return [{"sections": [_sec("order_steps", direction, single=True, items=items, size=56)]}]

    # 8. Place Value / Time / Money / Length / Arrays
    if mode == "tens_ones":
        nums = [int(it.get("number") or (int(it["tens"]) * 10 + int(it["ones"]))) for it in p["items"][:4]]
        return [{"sections": [_sec("place_value", direction, single=True, numbers=nums)]}]

    if mode == "clock_time_read":
        items = [{"h": int(it["hour"]), "m": int(it["minute"])} for it in p["items"][:4]]
        return [{"sections": [_sec("clock_read", direction, single=True, items=items, mode="write", size=92)]}]

    if mode == "clock_time_draw":
        items = [{"h": int(it["hour"]), "m": int(it["minute"])} for it in p["items"][:4]]
        return [{"sections": [_sec("clock_draw", direction, single=True, items=items, size=92)]}]

    if mode == "count_money":
        items = [{"coins": [_coin_val(c) for c in it["coins"]]} for it in p["items"][:4]]
        return [{"sections": [_sec("coins", direction, single=True, items=items)]}]

    if mode == "measure_length":
        unit = str(p.get("unit") or "cubes")
        items = [{"obj": _available_pic(it["art"]), "n": max(2, min(8, int(it["length"])))} for it in p["items"][:4]]
        return [{"sections": [_sec("measure", direction, single=True, items=items, unit=unit,
                                   ruler=(unit != "cubes"), unit_px=20)]}]

    if mode == "arrays":
        items = [{"rows": int(it["rows"]), "cols": int(it["cols"])} for it in p["items"][:3]]
        return [{"sections": [_sec("array", direction, single=True, items=items, mode="count")]}]

    # 9. Graphs
    if mode == "picture_graph":
        data = [{"obj": _available_pic(c["art"]), "n": int(c["count"])} for c in p["categories"][:4]]
        mx = max(6, max(d["n"] for d in data))
        qs = [{"ask": "how_many", "obj": data[0]["obj"]}, {"ask": "most"}]
        return [
            {"sections": [_sec("pic_graph", direction, num=1, data=data, max=mx)]},
            {"sections": [_sec("graph_q", "Answer the questions about the graph.", num=2, data=data, items=qs)]},
        ]

    if mode == "read_bar_graph":
        bar_icons = ["star", "leaf", "corn", "bell", "house"]
        data = [{"label": str(c["label"]), "obj": _available_pic(str(c["label"]).lower(), bar_icons[i % len(bar_icons)]), "n": int(c["value"])}
                for i, c in enumerate(p["categories"][:5])]
        mx = max(8, max(d["n"] for d in data) + 1)
        qs = [{"q": str(q.get("q") or q.get("question") or q.get("text") or ""), "choices": [d["label"] for d in data], "answer": str(q.get("answer") or "")}
              for q in p["questions"][:3] if isinstance(q, dict)]
        return [
            {"sections": [_sec("bar_graph", direction, num=1, data=data, max=mx, mode="read", step=2)]},
            {"sections": [_sec("story_choice", "Circle the correct answer for each question.", num=2, items=qs)]},
        ]

    # 10. Word Problems
    if mode == "word_problem":
        items = []
        for it in p["items"][:3]:
            story = str(it["story"])
            ans = int(it["answer"])
            nums = [int(x) for x in re.findall(r"\b\d+\b", story)]
            a, b = (nums[0], nums[1]) if len(nums) >= 2 else (ans, 0)
            op = "-" if a - b == ans else "+"
            items.append({"text": story, "a": a, "b": b, "op": op, "answer": ans, "unit": ""})
        return [{"sections": [_sec("story_problem", direction, single=True, items=items, work=True)]}]

    # 11. Shapes & Position
    if mode == "shape_hunt":
        row0 = p["rows"][0]
        target = _norm_shape(row0["target"])
        shapes = [_norm_shape(s) for s in row0["shapes"][:10]]
        return [{"sections": [_sec("shape_find", direction, single=True, target=target,
                                   shapes=shapes, cols=min(5, max(3, len(shapes))), size=40)]}]

    if mode == "position_words":
        items = []
        for it in p["items"][:3]:
            pos = _norm_pos(it["position"])
            choices = [_norm_pos(c["position"] if isinstance(c, dict) else c) for c in it["choices"]]
            if pos not in choices:
                choices.insert(0, pos)
            items.append({"obj": _available_pic(it["art"]), "pos": pos, "choices": choices[:3]})
        return [{"sections": [_sec("position", direction, single=True, items=items)]}]

    # 12. Sound Awareness
    if mode == "beginning_sound":
        items = []
        for row in p["rows"][:2]:
            letter = str(row["letter"]).lower()
            for it in row["items"][:4]:
                items.append({
                    "s": f"Does '{it.get('word') or _pic_display_name(it['art'])}' start with /{letter}/?",
                    "answer": "yes" if str(it.get("answer", "")).lower() in ("yes", "true", "1") else "no",
                })
        return [{"sections": [_sec("yes_no", direction, single=True, items=items[:6])]}]

    if mode in ("letter_sound_write_first", "letter_sound_write_last", "letter_sound_write_missing"):
        items = []
        for it in p["items"][:6]:
            w = str(it["word"])
            ans = str(it["answer"])
            if mode == "letter_sound_write_first":
                a, b = 0, max(1, len(ans))
            elif mode == "letter_sound_write_last":
                a, b = max(0, len(w) - len(ans)), len(w)
            else:
                idx = w.lower().find(ans.replace("_", "").lower()[:1])
                a = idx if idx >= 0 else 1
                b = min(len(w), a + 1)
            items.append({"word": w, "blank": [a, b], "obj": _available_pic(it["art"])})
        return [{"sections": [_sec("word_blank", direction, single=True, items=items, bank=False, size=40)]}]

    if mode == "syllable_clap":
        items = [{"word": str(it["word"]), "obj": _available_pic(it["art"]), "n": int(it["syllables"])}
                 for it in p["items"][:6]]
        return [{"sections": [_sec("clap", direction, single=True, items=items, mode="write", cols=3, size=42)]}]

    if mode == "rhyme":
        items = []
        for r in p["rows"][:4]:
            choices = [c["word"] if isinstance(c, dict) else str(c) for c in r["choices"]]
            items.append({"obj": _available_pic(r["art"]), "prompt": str(r["word"]),
                          "choices": choices, "answer": str(r["answer"])})
        return [{"sections": [_sec("pick_word", direction, single=True, items=items, size=40)]}]

    # 13. Word Patterns & Search
    if mode == "digraph_sort":
        heads = [str(d) for d in p["digraphs"][:3]]
        words = [str(w) for w in p["words"][:8]]
        members = []
        for w in words:
            idx = next((i for i, h in enumerate(heads) if h.lower() in w.lower()), 0)
            members.append(idx)
        return [{"sections": [_sec("sort_cols", direction, single=True, mode="write",
                                   heads=heads, bank=words, members=members, lines=3)]}]

    if mode in ("blends_cvce_blend", "blends_cvce_silent_e"):
        items = []
        for it in p["items"][:6]:
            w = str(it["word"])
            ans = str(it["answer"])
            if mode == "blends_cvce_silent_e":
                a, b = max(0, len(w) - len(ans)), len(w)
            else:
                a, b = 0, min(len(w), len(ans))
            items.append({"word": w, "blank": [a, b]})
        bank = list(p.get("bank") or [])
        return [{"sections": [_sec("word_blank", direction, single=True, items=items, bank=bank or False)]}]

    if mode == "compound_words":
        items = [{"parts": [str(it["a"]), str(it["b"])], "word": str(it["word"])} for it in p["items"][:5]]
        return [{"sections": [_sec("word_add", direction, single=True, items=items)]}]

    if mode == "vowel_teams":
        items = [{"choices": [str(it["word"]), str(it["misspell"])], "answer": str(it["word"])}
                 for it in p["items"][:6]]
        return [{"sections": [_sec("pick_word", direction, single=True, items=items)]}]

    if mode == "word_search":
        grid = ["".join(r) if isinstance(r, list) else str(r) for r in p["grid"]]
        words = [str(w).upper() for w in p["words"]]
        return [{"sections": [_sec("word_grid", direction, single=True, grid=grid, words=words,
                                   upper=True, cell=32, big=True)]}]

    # 14. Labeling & Cloze
    if mode == "label_picture":
        pics = [_available_pic(it["art"]) for it in p["items"][:6]]
        labels = {_available_pic(it["art"]): str(it["answer"]) for it in p["items"][:6]}
        return [{"sections": [_sec("label_pics", direction, single=True, pics=pics, labels=labels,
                                   cols=min(3, max(2, len(pics))), size=48)]}]

    if mode == "fill_in_the_blank":
        bank = [str(w) for w in p["bank"]]
        items = []
        for it in p["items"][:5]:
            before, after, sentence = _fill_item_parts(it if isinstance(it, dict) else {"sentence": str(it)})
            if sentence and "___" in sentence.replace("____", "___"):
                text = sentence.replace("____", "___")
                while "____" in text:
                    text = text.replace("____", "___")
            else:
                text = (before + " ___ " + after).strip()
            text = text.replace("____", "___")
            items.append({"text": text, "answer": str(it.get("answer") or "") if isinstance(it, dict) else ""})
        return [{"sections": [_sec("fill_sentence", direction, single=True, bank=bank, items=items)]}]

    # 15. Read & Match
    if mode == "read_and_match":
        left = [str(it["sentence"]) for it in p["items"][:4]]
        right = [{"obj": _available_pic(it["art"])} for it in p["items"][:4]]
        pairs = list(range(len(left)))
        return [{"sections": [_sec("match_pairs", direction, single=True, left=left, right=right,
                                   pairs=pairs, size=40, row_h=54, left_w=260, right_w=110)]}]

    if mode == "picture_sentence":
        it0 = p["items"][0]
        return [{"sections": [_sec("picture_sentence", direction, single=True,
                                   obj=_available_pic(it0["art"]),
                                   sample=str(it0.get("sample") or f"I see a {it0.get('word', 'picture')}."),
                                   size=76)]}]

    # 16. Reading & Story Retell
    if mode == "reading_comprehension":
        passage = p["passage"]
        lines = passage if isinstance(passage, list) else [str(passage)]
        choice_qs, yn_qs = [], []
        for q in p["questions"]:
            qtext = str(q.get("q") or q.get("question") or q.get("text") or "")
            if q.get("choices"):
                choice_qs.append({"q": qtext, "choices": [str(c) for c in q["choices"]], "answer": str(q["answer"])})
            else:
                yn_qs.append({"s": qtext, "answer": "yes" if q.get("yes") else "no"})
        rows = [{"sections": [_sec("read_passage", direction, num=1, lines=lines, heading="")]}]
        if choice_qs:
            rows.append({"sections": [_sec("story_choice", "Circle the best answer.", num=2, items=choice_qs)]})
        if yn_qs:
            rows.append({"sections": [_sec("yes_no", "Circle Yes or No.", num=len(rows) + 1, items=yn_qs)]})
        return rows

    if mode == "story_retell":
        passage = p["passage"]
        lines = passage if isinstance(passage, list) else [str(passage)]
        events = [str(e) for e in p["events"]]
        order = [int(o) for o in p["order"]]
        return [
            {"sections": [_sec("read_passage", "Read the story.", num=1, lines=lines)]},
            {"sections": [_sec("story_order", direction, num=2, sentences=events, order=order)]},
        ]

    # 17. Writing
    if mode == "sentence_starter":
        starter = str(p.get("starter") or "")
        samples = [str(s) for s in (p.get("sample_sentences") or [f"{starter} read."])]
        return [{"sections": [_sec("write_lines", direction, single=True, lines=4,
                                   prompt=f"Word bank: {', '.join(p.get('words') or [])}",
                                   starters=[starter], samples=samples)]}]

    if mode == "list_writing":
        n = max(3, min(6, int(p.get("lines") or 4)))
        samples = [str(s) for s in (p.get("sample_list") or ["apples", "pears"])]
        return [{"sections": [_sec("write_lines", direction, single=True, lines=n,
                                   numbered=True, samples=samples)]}]

    if mode == "opinion_writing":
        prompt = str(p.get("prompt") or "Which do you like best?")
        choices = [str(c) for c in (p.get("choices") or ["Option A", "Option B"])]
        samp = p.get("sample") or {}
        ci = int(samp.get("choice_index", 0))
        pick = choices[ci] if 0 <= ci < len(choices) else choices[0]
        samples = [samp.get("opinion") or f"I like {pick} best.", samp.get("reason1") or "They are fun."]
        return [{"sections": [_sec("write_lines", direction, single=True, lines=4,
                                   prompt=f"{prompt} ({' / '.join(choices)})", samples=samples)]}]

    if mode == "how_to_writing":
        topic = str(p.get("topic") or "How to do it")
        steps = p.get("steps") or []
        starters = [f"{s.get('label', '')}:" for s in steps[:4]]
        samples = [str(s.get("sample") or "") for s in steps[:4]]
        return [{"sections": [_sec("write_lines", direction, single=True, lines=max(3, len(steps)),
                                   prompt=topic, starters=starters, samples=samples)]}]

    if mode == "friendly_letter":
        rec = str(p.get("recipient") or "Friend")
        samp = p.get("sample") or {}
        body = samp.get("body") or ["How are you?"]
        samples = [samp.get("greeting") or f"Dear {rec},", *(str(x) for x in body[:2]),
                   f"{samp.get('closing', 'Your friend,')} {samp.get('signature', 'Mia')}"]
        return [{"sections": [_sec("write_lines", direction, single=True, lines=5,
                                   prompt=f"Write a friendly letter to {rec}.", samples=samples)]}]

    if mode == "fix_sentence":
        items = p["items"][:5]
        starters = [f"Fix: {it['wrong']}" for it in items]
        samples = [str(it["right"]) for it in items]
        return [{"sections": [_sec("write_lines", direction, single=True, lines=len(items),
                                   starters=starters, samples=samples)]}]

    # 18. Mazes & Color by Code
    if mode in ("maze_numbered", "maze_path"):
        cols = max(3, min(8, int(p.get("cols") or 4)))
        rows_n = max(3, min(8, int(p.get("rows") or 4)))
        start = _available_pic(str(p.get("start_art") or "cat"))
        goal = _available_pic(str(p.get("end_art") or "dog"))
        return [{"sections": [_sec("maze", direction, single=True, cols=cols, rows=rows_n,
                                   seed=int(p.get("seed") or 1), start=start, goal=goal, cell=38, size=42)]}]

    if mode == "color_by_code":
        code = p.get("code") or {"1": ["red", "#e74c3c"], "2": ["blue", "#3498db"]}
        # Map arbitrary v2 color names onto MS.COLORS keys cleanly
        ms_palette = list(MSB.COLORS.keys())
        legend = {}
        keys_list = sorted(code.keys())
        for idx, k in enumerate(keys_list):
            cname = str(code[k][0]).strip().lower() if isinstance(code[k], (list, tuple)) else str(code[k]).lower()
            legend[str(k)] = cname if cname in MSB.COLORS else ms_palette[idx % len(ms_palette)]
        # Build a clean deterministic 6x6 mosaic using the code keys
        grid = [[keys_list[(rr + cc) % len(keys_list)] for cc in range(6)] for rr in range(6)]
        return [{"sections": [_sec("color_code", direction, single=True, grid=grid, legend=legend, cell=34)]}]

    # 20. Guarded Fallback
    if mode == "custom_svg":
        return [{"sections": [_sec("custom_art", direction, single=True,
                                   svg=str(p["base_svg"]), answer_svg=str(p.get("answer_svg") or ""),
                                   viewbox=str(p.get("viewbox") or "0 0 816 600"))]}]

    raise ValueError(f"v2 renderer has no multi-section mapping for mode {mode!r}")


# ---- Page assembly (Classic & Multi-Section) ----------------------------------------------------------------

def _render_ms_fragment(spec: dict, *, key: bool, folio: int, template_id: str,
                        brand: dict, mode: str, direction: str) -> str:
    rows_html = ""
    for r in spec["rows"]:
        fl = ("0 0 %spx" % r["h"]) if r.get("h") else ("%s 1 0" % r.get("flex", 1))
        rows_html += '<div class="row" style="flex:%s">%s</div>' % (
            fl, "".join(MS.render_section(s, key) for s in r["sections"])
        )
    keytag = '<div class="keytag">ANSWER KEY</div>' if key else ""
    fol = f'<div class="folio">{folio}</div>'
    store = _esc(brand.get("store_name") or brand.get("name") or "Oak & Wonder Studio")
    role = "key" if key else "activity"
    data_attrs = (
        f'data-v2-mode="{_esc(mode)}" data-v2-role="{role}" '
        f'data-v2-template="{_esc(template_id)}" data-v2-direction="{_esc(direction)}"'
    )
    if template_id == MULTISECTION_TEMPLATE:
        hdr_html = AT.ms_branded_header_html(spec, brand)
        ft_html = AT.ms_branded_footer_html()
        return (
            f'<div class="page ms-page ms-branded" {data_attrs}>'
            f'<div class="frame"></div>{keytag}{hdr_html}'
            f'<div class="rows">{rows_html}</div>{ft_html}'
            f'<div class="cp">&copy; {store} &middot; for classroom and home use</div>{fol}</div>'
        )
    # Classic-hosted multi-section page (used for the 14 science/puzzle modes on classic templates)
    skill = _esc(spec.get("skill") or "")
    title = _esc(spec.get("title") or "")
    badge = f'<span class="v2-skill-pill">{skill}</span>' if skill else ""
    hdr_html = (
        f'<div class="v2-chd">'
        f'<div class="v2-chd-top"><span class="v2-chd-name">Name: ________________________</span>{badge}</div>'
        f'<div class="v2-chd-title">{title}</div>'
        f'</div>'
    )
    return (
        f'<div class="page ms-page v2-classic-hosted" {data_attrs}>'
        f'<div class="frame"></div>{keytag}{hdr_html}'
        f'<div class="rows">{rows_html}</div>'
        f'<div class="ft"><i class="rule"></i><span class="mot"><span>{store}</span></span><i class="rule"></i></div>'
        f'<div class="cp">&copy; {store} &middot; for classroom and home use</div>{fol}</div>'
    )


# ---- skill label vs. pictures actually on the page ---------------------------------------------------------
# Build 0bd712da page 3: the blueprint skill "Count teddy bears and write the total" was kept verbatim while the
# filler drew goats and hens, and multi-section-branded prints the skill in the header ribbon. A skill label may
# only name a clipart object that the page really draws; otherwise it becomes the mode's picture-agnostic label.

_PIC_KEYS = frozenset(V.ART_KEYS) | frozenset(V.ART_LIST_KEYS) | {"choices", "pattern", "pictures", "icons"}

# Picture names that are also ordinary worksheet / shape / tool words. They only count as a named picture
# when they are not used in these non-picture senses.
_NON_PICTURE_SENSES = [
    re.compile(r"\b(?:colou?r|answer|answer-|symbol)\s+keys?\b", re.I),
    re.compile(r"\bkeys?\s+(?:details?|words?|ideas?|facts?|events?)\b", re.I),
    re.compile(r"\b(?:hand|pencil|fine[- ]motor)\s+control\b", re.I),
    re.compile(r"\b(?:steady|with\s+a|a)\s+pencil\b", re.I),
    re.compile(r"\b(?:in|into|inside)\s+(?:the|each|a|its)\s+box(?:es)?\b", re.I),
    re.compile(r"\b(?:one|each|every|a)\s+box\s+(?:for|per)\b", re.I),
    re.compile(r"\bcolou?r\s+(?:one|each|a)\s+box\b", re.I),
    re.compile(r"\b(?:their|its|size|small|middle|big|matching|answer|sorting|sort)\s+box(?:es)?\b", re.I),
    re.compile(r"\bbox(?:es)?\s+(?:that|for|label+ed|marked|showing)\b", re.I),
]
# Activity types whose own subject is a clipart-named object drawn by the renderer itself
# (count_money draws the coins next to each item's picture), so the word is never stale there.
_TYPE_OWN_OBJECTS = {"count_money": frozenset({"coin"})}
_SHAPE_WORDS = frozenset({"star", "heart", "circle", "square", "triangle", "diamond", "oval", "rectangle"})
_SHAPE_TYPES = frozenset({"trace_shapes", "shape_hunt"})
_IRREGULAR_PLURALS = {"mice": "mouse", "leaves": "leaf", "oxen": "ox", "feet": "foot", "geese": "goose",
                      "children": "child", "candies": "candy"}
_PIC_VOCAB_CACHE: dict[str, Any] = {}


def _sing_word(w: str) -> str:
    w = w.lower()
    if w in _IRREGULAR_PLURALS:
        return _IRREGULAR_PLURALS[w]
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and w.endswith("ves"):
        return w[:-3] + "f"
    if len(w) > 3 and w.endswith(("ses", "xes", "ches", "shes", "oes")):
        return w[:-2]
    if len(w) > 2 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def _sing_phrase(s: str) -> str:
    return " ".join(_sing_word(w) for w in re.findall(r"[a-z]+", str(s or "").lower()))


def _picture_vocab() -> tuple[re.Pattern | None, dict[str, str]]:
    """Regex of every clipart name (singular + plural, longest first) and form -> singular name."""
    if "rx" in _PIC_VOCAB_CACHE:
        return _PIC_VOCAB_CACHE["rx"], _PIC_VOCAB_CACHE["forms"]
    names: set[str] = set()
    for key, val in (PIC_NAMES or {}).items():
        for n in (val, str(key).replace("_", " ")):
            n = _sing_phrase(n)
            if n and not n.startswith("cvc ") and len(n) > 2:
                names.add(n)
        base = re.sub(r"^(cvc_|pic_)", "", str(key))
        base = re.sub(r"_?pic$", "", base)
        n = _sing_phrase(base.replace("_", " "))
        if n and len(n) > 2:
            names.add(n)
    forms: dict[str, str] = {}
    for n in names:
        forms.setdefault(n, n)
        words = n.split()
        last = words[-1]
        if last.endswith("y") and len(last) > 2 and last[-2] not in "aeiou":
            pl = last[:-1] + "ies"
        elif last.endswith(("s", "x", "ch", "sh", "o")):
            pl = last + "es"
        elif last.endswith("f"):
            pl = last[:-1] + "ves"
        elif last.endswith("fe"):
            pl = last[:-2] + "ves"
        else:
            pl = last + "s"
        forms.setdefault(" ".join(words[:-1] + [pl]), n)
        for irr_pl, irr_sg in _IRREGULAR_PLURALS.items():
            if last == irr_sg:
                forms.setdefault(" ".join(words[:-1] + [irr_pl]), n)
    rx = None
    if forms:
        rx = re.compile(r"\b(?:" + "|".join(re.escape(f) for f in sorted(forms, key=len, reverse=True)) + r")\b", re.I)
    _PIC_VOCAB_CACHE["rx"], _PIC_VOCAB_CACHE["forms"] = rx, forms
    return rx, forms


def pictures_drawn(params: Any, mode: str = "") -> list[str]:
    """Every clipart key the activity's params draw (picture fields, picture lists, pattern choices)."""
    out: list[str] = []
    known = set(PIC_NAMES or {})

    def walk(o: Any, key: str | None = None) -> None:
        if isinstance(o, dict):
            for k, v in o.items():
                walk(v, k)
        elif isinstance(o, list):
            for v in o:
                walk(v, key)
        elif isinstance(o, str) and key in _PIC_KEYS:
            s = o.strip()
            if not s:
                return
            if key in V.ART_KEYS or key in V.ART_LIST_KEYS or s in known:
                out.append(s)

    walk(params)
    return out


def _page_picture_names(params: Any) -> set[str]:
    names: set[str] = set()
    for key in pictures_drawn(params):
        cands = set(V.name_candidates(key))
        cands.add(PIC_NAMES.get(key, ""))
        for c in cands:
            p = _sing_phrase(c)
            if p:
                names.add(p)
    return names


def skill_picture_mismatches(skill: str, params: Any, activity_type: str = "") -> list[str]:
    """Clipart objects named in `skill` that the page's params do not draw."""
    rx, forms = _picture_vocab()
    text = " ".join(str(skill or "").split())
    if not rx or not text:
        return []
    for idiom in _NON_PICTURE_SENSES:
        text = idiom.sub(lambda m: " " * len(m.group(0)), text)
    page = _page_picture_names(params)
    bad: list[str] = []
    for m in rx.finditer(text):
        name = forms.get(m.group(0).lower()) or _sing_phrase(m.group(0))
        if activity_type in _SHAPE_TYPES and name in _SHAPE_WORDS:
            continue
        if name in _TYPE_OWN_OBJECTS.get(activity_type, ()):
            continue
        # present when a drawn picture is that object, or a kind of it ("polar bear" is a bear)
        # present when a drawn picture is that object, a kind of it ("polar bear" is a bear,
        # "candy cane" is candy)
        if any(p == name or p.endswith(" " + name) or p.startswith(name + " ") for p in page):
            continue
            continue
        bad.append(m.group(0))
    return bad


def picture_agnostic_skill(activity: dict[str, Any]) -> str:
    """The mode/type's own classroom skill label, which never names a picture."""
    from .. import skill_labels as SL
    atype = str(activity.get("type") or "")
    lbl = SL.type_label(atype)
    if lbl:
        return lbl
    mode = str(activity.get("mode") or "")
    rec = R.MODES.get(mode)
    if rec:
        return SL.type_label(rec["activity_type"]) or rec["template"].replace("_", " ").title()
    return "Practice"


def skill_for_page(activity: dict[str, Any], skill: str | None = None) -> str:
    """Return `skill` unchanged unless it names a clipart object missing from the page; then a safe label."""
    s = str(activity.get("skill") if skill is None else skill or "").strip()
    if not s:
        return s
    if skill_picture_mismatches(s, activity.get("params") or {}, str(activity.get("type") or "")):
        return picture_agnostic_skill(activity)
    return s


def render_activity(
    activity: dict,
    *,
    grade: str,
    template_id: str = "classic-default",
    folio: int = 4,
    key_folio: int = 5,
    brand: dict | str | None = None,
    art: V2Art | None = None,
    subtitle: str = "",
    work_dir: Path | None = None,
    validate: bool = True,
) -> RenderedActivity:
    """Deterministically render one validated v2 activity (student page + optional answer key)."""
    g = R.norm_grade(grade) or "k"
    if validate:
        errs = V.errors_only(V.validate_activity(activity, g))
        if errs:
            msg = "; ".join(f"{e['code']}: {e['message']}" for e in errs[:5])
            raise ValueError(f"v2 activity failed validation: {msg}")

    atype = activity["type"]
    mode = activity.get("mode") or R.mode_for(atype, activity.get("params") or {})
    rec = R.MODES[mode]
    direction = canonical_direction(activity, mode, g)
    has_key = needs_key(mode)
    title = str(activity.get("title") or mode.replace("_", " ").title())
    skill = str(activity.get("skill") or rec["template"].replace("_", " ").title())
    # Never print a skill ribbon/badge naming a picture that is not drawn on this page.
    skill = skill_for_page(activity, skill) or skill
    bdict = _brand_dict(brand)

    # Classic SVG cannot show every reading question / passage line, and cannot
    # wrap the text after a fill-in blank. Route those pages to the hosted
    # multi-section layout, which wraps and keeps every question.
    classic_needs_hosted = False
    if template_id != MULTISECTION_TEMPLATE and mode not in MS_ONLY_CLASSIC_MODES:
        raw_params = activity.get("params") or {}
        if mode == "reading_comprehension" and classic_reading_would_drop(raw_params):
            classic_needs_hosted = True
        elif mode == "fill_in_the_blank" and classic_fill_would_overflow(raw_params):
            classic_needs_hosted = True

    # 1. Multi-section branded template OR science/puzzle mode on classic template
    if template_id == MULTISECTION_TEMPLATE or mode in MS_ONLY_CLASSIC_MODES or classic_needs_hosted:
        rows = v2_activity_to_ms_rows(activity, mode, g, direction)
        spec = {
            "title": title,
            "skill": skill,
            "brand": bdict["store_name"],
            "header": {"subtitle": skill.upper() if skill else "PRACTICE WORKSHEET"},
            "rows": rows,
            "footer": {"icon": "star", "motto": "You did it!"},
        }
        student_html = _render_ms_fragment(
            spec, key=False, folio=folio, template_id=template_id,
            brand=bdict, mode=mode, direction=direction,
        )
        key_html = (
            _render_ms_fragment(
                spec, key=True, folio=key_folio, template_id=template_id,
                brand=bdict, mode=mode, direction=direction,
            )
            if has_key else None
        )
        return RenderedActivity(
            mode=mode, activity_type=atype, grade=g, template_id=template_id,
            title=title, skill=skill, direction=direction, key_rule=rec["key_rule"],
            has_key=has_key, student_html=student_html, key_html=key_html, page_kind="ms",
        )

    # 2. Classic single-layout SVG templates
    art_obj = art or V2Art()
    maker = PKT.TYPES[atype]
    params = _prep_classic_params(mode, atype, activity.get("params") or {})
    if atype in ("reading_comprehension", "story_retell"):
        params = dict(params)
        raw_pass = params.get("passage") or params.get("lines") or []
        raw_lines = [s.strip() for s in raw_pass.splitlines() if s.strip()] if isinstance(raw_pass, str) else [str(s).strip() for s in raw_pass if str(s).strip()]
        max_chars = 31 if params.get("art") else 45
        wrapped: list[str] = []
        for ln in raw_lines:
            wrapped.extend(textwrap.wrap(ln, width=max_chars) or [ln])
        # Keep every wrapped line. Classic pages that cannot show them are routed
        # to the hosted multi-section layout before this point.
        params["passage"] = wrapped
    elif atype == "sequence_123":
        params = normalize_sequence_params(params)
    if atype == "color_by_code":
        out_dir = Path(work_dir) if work_dir else Path(tempfile.mkdtemp(prefix="v2_cbc_"))
        out_dir.mkdir(parents=True, exist_ok=True)
        fn = maker(art_obj, params, out_dir)
    else:
        fn = maker(art_obj, params)

    s_body, _ = fn(False)
    active_tpl = AT.get_template(template_id) or AT.get_template("classic-default")
    use_tpl = active_tpl.get("id", "classic-default") != "classic-default"

    if use_tpl:
        student_svg = AT.wrap_activity_svg(
            s_body, folio, title, direction,
            skill=skill, atype=atype, subtitle=subtitle or title,
            template=active_tpl, brand=bdict,
        )
    else:
        student_svg = PKT.svg(PKT.hdr(title, direction) + s_body, folio)

    student_svg = _inject_svg_attrs(student_svg, {
        "data-v2-mode": mode, "data-v2-role": "activity",
        "data-v2-template": template_id, "data-v2-direction": direction,
    })

    key_svg = None
    if has_key:
        k_body, k_ov = fn(True)
        # Ensure copy-tracing modes that reuse classic renderers still show red key overlay
        overlay = PKT.KEYTAG + (k_ov or "")
        if use_tpl:
            key_svg = AT.wrap_activity_svg(
                k_body, key_folio, title, direction,
                skill=skill, atype=atype, subtitle=subtitle or title,
                template=active_tpl, brand=bdict, key_overlay=overlay,
            )
        else:
            key_svg = PKT.svg(PKT.hdr(title, direction) + k_body + overlay, key_folio)
        key_svg = _inject_svg_attrs(key_svg, {
            "data-v2-mode": mode, "data-v2-role": "key",
            "data-v2-template": template_id, "data-v2-direction": direction,
        })

    return RenderedActivity(
        mode=mode, activity_type=atype, grade=g, template_id=template_id,
        title=title, skill=skill, direction=direction, key_rule=rec["key_rule"],
        has_key=has_key, student_html=student_svg, key_html=key_svg, page_kind="svg",
    )


def v2_extra_css() -> str:
    return (
        ".v2-classic-hosted .v2-chd{padding:10px 6px 6px;border-bottom:2px solid #1d1d1b;margin-bottom:8px;}"
        ".v2-classic-hosted .v2-chd-top{display:flex;justify-content:space-between;align-items:center;gap:8px;font-size:13px;margin-bottom:4px;}"
        ".v2-classic-hosted .v2-chd-title{font-size:24px;font-weight:700;text-align:center;line-height:1.15;}"
        ".v2-classic-hosted .v2-skill-pill{display:inline-block;padding:2px 10px;border:1.5px solid #1d1d1b;border-radius:12px;font-size:11px;font-weight:700;white-space:normal;max-width:340px;line-height:1.2;}"
        ".ms-page .msb-mid{min-width:0;max-width:100%;}"
        ".ms-page .msb-title{font-size:24px;line-height:1.08;overflow-wrap:break-word;}"
        ".ms-page .msb-rib{white-space:normal;overflow:visible;max-width:100%;box-sizing:border-box;padding:3px 12px;font-size:11px;line-height:1.2;overflow-wrap:break-word;}"
        ".ms-page .me-row{padding:4px 0!important;gap:6px!important;}"
        ".ms-page .me-img{max-height:104px!important;}"
        ".ms-page .sc-ch{flex-wrap:wrap;max-width:100%;}"
        ".ms-page .sc-c{white-space:normal;max-width:100%;box-sizing:border-box;}"
        ".ms-page .sc,.ms-page .sc-row{max-width:100%;min-width:0;}"
    )


def wrap_document(
    page_fragments: list[str],
    *,
    title: str = "iTPT v2 Packet",
    include_ms_css: bool = True,
    include_extra_fonts: bool = True,
) -> str:
    """Wrap one or more rendered page fragments (<svg> and/or <div class='page ms-page'>) into standalone HTML."""
    css_parts = [
        font_css(),
        AT.extra_font_css() if include_extra_fonts else "",
        MS.page_css() if include_ms_css else "",
        AT.ms_branded_css() if include_ms_css else "",
        v2_extra_css(),
        "@page{size:8.5in 11in;margin:0}body{margin:0;background:#fff}"
        "body>svg{display:block;page-break-after:always;width:8.5in;height:11in}",
    ]
    return (
        f"<!doctype html><html><head><meta charset='utf-8'><title>{_esc(title)}</title>"
        f"<style>{''.join(css_parts)}</style></head><body>{''.join(page_fragments)}</body></html>"
    )



def _v2_toc_page(
    title: str,
    npg: int,
    toc: list[tuple[int, str, str, str]],
    keymap: dict[int, int],
    start_act_page: int,
    last_act_page: int,
    div_page: int | None,
    all_keyed: bool,
    *,
    include_cover_placeholder: bool = False,
) -> str:
    """Render What's Included page with v2's exact page-range legend (no v1 3-front-page wording)."""
    sub = f"{title} • {npg} pages"
    b = PKT.T(408, 92, "What's Included", 36, bold=True) + PKT.T(408, 126, sub, PKT._fit_size(sub, 19, 720, 11))
    L = PKT.toc_layout(toc)
    size, ssz, lead = L["size"], L["skill_size"], L["lead"]
    b += (
        PKT.T(70, 166, "Page", 17, "start", True)
        + PKT.T(124, 166, "Activity", 17, "start", True)
        + PKT.T(440, 166, "Skill", 17, "start", True)
        + PKT.T(746, 166, "Key", 17, "end", True)
    )
    b += "<line x1='70' y1='174' x2='746' y2='174' stroke='#000' stroke-width='1.5'/>"
    y = 176
    for (p_, a_, s_, _), (al, sl, h) in zip(toc, L["rows"]):
        key_cell = str(keymap[p_]) if p_ in keymap else "—"
        base = y + size + L["pad"] / 2
        b += PKT.T(70, f"{base:.1f}", str(p_), size, "start") + PKT.T(746, f"{base:.1f}", key_cell, size, "end")
        b += "".join(PKT.T(124, f"{base + i * lead:.1f}", ln, size, "start") for i, ln in enumerate(al))
        b += "".join(PKT.T(440, f"{base + i * lead:.1f}", ln, ssz, "start") for i, ln in enumerate(sl))
        y += h
        b += f"<line x1='70' y1='{y:.1f}' x2='746' y2='{y:.1f}' stroke='#bbb' stroke-width='1'/>"

    act_range = str(start_act_page) if start_act_page == last_act_page else f"{start_act_page}–{last_act_page}"
    summary: list[tuple[str, str]] = []
    if include_cover_placeholder:
        summary.append(("1", "Cover"))
        summary.append(("2", "What's Included (this page)"))
    else:
        summary.append(("1", "What's Included (this page)"))
    if toc:
        summary.append((act_range, "Activity pages"))
    if div_page is not None:
        key_label = (
            "Page-by-page answer keys (coloring keys shown in color)"
            if all_keyed
            else "Answer keys (tracing pages have none)"
        )
        key_range = str(npg) if div_page + 1 == npg else f"{div_page + 1}–{npg}"
        summary.append((str(div_page), "Answer Keys divider"))
        summary.append((key_range, key_label))

    if L["compact"]:
        y += 22
        half = (len(summary) + 1) // 2
        for i, (a_, b_) in enumerate(summary):
            x0 = 70 if i < half else 420
            yy = y + (i % half) * 19
            b += PKT.T(x0, f"{yy:.1f}", a_, 13, "start") + PKT.T(x0 + 58, f"{yy:.1f}", b_, PKT._fit_size(b_, 13, 270, 9), "start")
        y += half * 19 - 10
    else:
        y += 30
        for a_, b_ in summary:
            b += PKT.T(70, f"{y:.1f}", a_, 17, "start") + PKT.T(150, f"{y:.1f}", b_, 17, "start")
            y += 24
    y = round(y, 1)
    b += (
        PKT.box(70, y + 6, 676, 70, 14, sw=2)
        + PKT.T(408, y + 34, "Print and go! Pencil and crayons are all you need.", 17)
        + PKT.T(408, y + 60, "No cutting, no gluing. Great for centers, morning work and home practice.", 16)
    )
    return b


def render_packet(
    packet: dict,
    *,
    template_id: str = "classic-default",
    brand: dict | str | None = None,
    art: V2Art | None = None,
    work_dir: Path | None = None,
    validate: bool = True,
    include_cover_placeholder: bool = False,
) -> RenderedPacket:
    """Render a complete multi-page v2 packet (What's Included + Activities + Answer Key Divider + Answer Keys)."""
    g = R.norm_grade(packet.get("grade")) or "k"
    if validate:
        errs = V.errors_only(V.validate_packet(packet))
        if errs:
            msg = "; ".join(f"{e['code']}: {e['message']}" for e in errs[:5])
            raise ValueError(f"v2 packet failed validation: {msg}")

    title = str(packet.get("title") or "Practice Packet")
    slug = str(packet.get("slug") or "v2-packet")
    bdict = _brand_dict(brand or packet.get("brand"))
    art_obj = art or V2Art()
    acts = list(packet.get("activities") or [])

    # Page numbering: page 1 = What's Included (cover-free interior), or page 2 if cover placeholder included
    start_act_page = 3 if include_cover_placeholder else 2
    rendered_acts: list[RenderedActivity] = []
    toc: list[tuple[int, str, str, str]] = []
    for idx, a in enumerate(acts):
        pno = start_act_page + idx
        ra = render_activity(
            a, grade=g, template_id=template_id, folio=pno, key_folio=pno,
            brand=bdict, art=art_obj, subtitle=title, work_dir=work_dir, validate=False,
        )
        rendered_acts.append(ra)
        toc.append((pno, ra.title, ra.skill, str(a.get("kind") or "")))

    last_act_page = start_act_page + len(rendered_acts) - 1 if rendered_acts else start_act_page - 1
    keyed = [(ra, pno) for ra, (pno, *_) in zip(rendered_acts, toc) if ra.has_key]
    div_page = (last_act_page + 1) if keyed else None
    keymap: dict[int, int] = {}
    if div_page is not None:
        for i, (_ra, pno) in enumerate(keyed):
            keymap[pno] = div_page + 1 + i
        npg = div_page + len(keyed)
    else:
        npg = last_act_page

    # Re-render key pages with their exact final key folio
    key_pages: list[dict[str, Any]] = []
    if div_page is not None:
        for i, (ra, act_pno) in enumerate(keyed):
            kfolio = keymap[act_pno]
            a_src = acts[act_pno - start_act_page]
            ra_k = render_activity(
                a_src, grade=g, template_id=template_id, folio=act_pno, key_folio=kfolio,
                brand=bdict, art=art_obj, subtitle=title, work_dir=work_dir, validate=False,
            )
            key_pages.append({
                "page": kfolio, "kind": ra_k.page_kind, "role": "key", "mode": ra_k.mode,
                "activity_type": ra_k.activity_type, "title": ra_k.title, "direction": ra_k.direction,
                "has_key": True, "is_key": True, "html": ra_k.key_html,
            })

    # What's Included / TOC page
    toc_folio = 2 if include_cover_placeholder else 1
    toc_body = _v2_toc_page(
        title, npg, toc, keymap, start_act_page, last_act_page, div_page,
        len(keyed) == len(rendered_acts),
        include_cover_placeholder=include_cover_placeholder,
    )
    toc_svg = _inject_svg_attrs(PKT.svg(toc_body, toc_folio), {"data-v2-role": "toc", "data-v2-template": template_id})

    pages: list[dict[str, Any]] = []
    if include_cover_placeholder:
        cov_svg = _inject_svg_attrs(PKT.svg(PKT.T(408, 420, title, PKT._fit_size(title, 40, 680, 14), bold=True), 1), {"data-v2-role": "cover"})
        pages.append({"page": 1, "kind": "svg", "role": "cover", "mode": None, "activity_type": None,
                      "title": title, "direction": None, "has_key": False, "is_key": False, "html": cov_svg})

    pages.append({"page": toc_folio, "kind": "svg", "role": "toc", "mode": None, "activity_type": None,
                  "title": "What's Included", "direction": None, "has_key": False, "is_key": False, "html": toc_svg})

    for ra, (pno, *_) in zip(rendered_acts, toc):
        pages.append({
            "page": pno, "kind": ra.page_kind, "role": "activity", "mode": ra.mode,
            "activity_type": ra.activity_type, "title": ra.title, "direction": ra.direction,
            "has_key": ra.has_key, "is_key": False, "html": ra.student_html,
        })

    if div_page is not None:
        all_keyed = len(keyed) == len(rendered_acts)
        sub = (
            (f"Page-by-page keys for pages {start_act_page}–{last_act_page}", 24,
             "Each key is a copy of the activity page", "with the answers filled in.")
            if all_keyed else
            ("Keys for activities that are not tracing.", 22,
             "Tracing pages have no key.", "Other pages are filled in.")
        )
        d = (
            "<rect x='98' y='330' width='620' height='270' rx='28' fill='none' stroke='#000' stroke-width='4'/>"
            + PKT.T(408, 435, "Answer Keys", 64, bold=True)
            + PKT.T(408, 495, sub[0], sub[1])
            + PKT.T(408, 535, sub[2], 20)
            + PKT.T(408, 563, sub[3], 20)
        )
        div_svg = _inject_svg_attrs(PKT.svg(d, div_page), {"data-v2-role": "divider", "data-v2-template": template_id})
        pages.append({"page": div_page, "kind": "svg", "role": "divider", "mode": None, "activity_type": None,
                      "title": "Answer Keys", "direction": None, "has_key": False, "is_key": False, "html": div_svg})
        pages.extend(key_pages)

    has_ms = any(pg["kind"] == "ms" for pg in pages)
    html = wrap_document([pg["html"] for pg in pages], title=title, include_ms_css=has_ms)
    return RenderedPacket(
        title=title, slug=slug, grade=g, template_id=template_id, brand=bdict["store_name"],
        pages=pages, toc=toc, keymap=keymap, divider_page=div_page, html=html,
    )
