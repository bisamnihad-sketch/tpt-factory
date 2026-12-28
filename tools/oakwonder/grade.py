"""Grade fit: the planner says why each activity sits at this grade, a reviewer reads it cold.

Judgement stays with the agent - there is no rule table of numbers here. What this adds is
accountability: every activity must carry its standard and a one-line reason it suits the grade,
and a second pass reads the packet the way a teacher would and says keep / adjust / relabel.

  tools/ow grade build/<slug>              review with the packet's text model, write qa/grade.json
  tools/ow grade build/<slug> --dry-run    print the prompt only
  tools/ow grade build/<slug> --file f.json  record verdicts written by hand (same schema)

qa.py fails a packet when an activity carries no justification, when the review is stale, when the
reviewer asks for an adjustment, or when the reviewer says the grade label itself is wrong.
"""
from __future__ import annotations
import json, re, sys
from pathlib import Path
from . import gradeband as GB

# What "on grade" looks like, as a brief for the reviewer - deliberately prose, not limits.
ANCHORS = {
    "prek": "PreK: one idea per page, 3-5 objects to count, numbers to 5, big shapes and thick tracing "
            "lines, short directions that still name every step of the page's task, no reading required beyond a name. "
            "The child mostly answers by circling, tracing, coloring, matching or drawing a line (ordering three "
            "pictures 1, 2, 3 and copying a traced word are on grade too); tracing numerals, "
            "letters or a short word over a dotted model is on grade. When an order asks for PreK writing, "
            "dotted-model tracing (trace_words, trace_and_copy_words, trace_sentences) and picture-bank "
            "labeling (label_picture) are on-grade PreK writing-readiness tasks. Writing numerals, letters or "
            "words with no dotted model, adding, subtracting and comparison symbols belong to Kindergarten. "
            "PreK focus: letter recognition (trace and find capital and lowercase letters), numerals 1-10 to trace and "
            "recognise, shapes, colors and fine-motor tracing.",
    "k": "Kindergarten: numbers to 10, one-to-one counting with dots or ten frames, CVC words and letter "
         "sounds, short directions that name every step of the page's task, tracing of letters, words or a short sentence. "
         "Writing numerals 0-10, picture addition and subtraction within 10, number bonds to 10 and "
         "color-by-number with numerals 1-5 are on grade. A word search of up to 8 short theme words "
         "(6 letters or fewer) in a grid of at most 8x8, with a picture word bank, is a standard K page. "
         "K focus: letter sounds, CVC words, sight words, and counting, tracing and writing numbers to 20.",
    "1": "First grade: numbers to 20 with teen numbers and simple addition or subtraction within 10, "
         "digraphs and blends, CVCe words, two short sentences, directions that ask the child to read and write. "
         "1st focus: blends and digraphs, long vowels (CVCe), addition and subtraction within 20, place value (tens and ones).",
    "2": "Second grade: numbers to 100 with place value, addition and subtraction within 100 including regrouping, "
         "reading comprehension, grammar (capitals, punctuation, nouns and verbs), time and money, vowel teams "
         "and two-syllable words, short paragraphs, directions that ask for a written response. "
         "For 2.MD.C.7, clock_time must include time to the nearest five minutes, not just hours/half hours. "
         "Do not claim 2.NBT.A.4 for compare_quantities: it compares small picture groups, not three-digit "
         "numbers. Do not claim 2.NBT.A.1 three-digit hundreds for tens_ones: tens_ones renders two-digit "
         "tens-and-ones blocks only. Choose a different supported standard/mechanic rather than inflating picture counts. "
         "For vocabulary standards, use words in meaningful sentences; a word_search alone does not "
         "demonstrate vocabulary use. Digraph work must include grade-appropriate two-syllable words.",
}

PROMPT = """You are a US primary teacher reviewing one printable packet before it is listed.

Packet: {title}
Stated grade: {grade}
Theme: {theme}

What on-grade work looks like for this band:
{anchors}

Here are the pages, as the planner wrote them (skill, the standard it claims, the planner's reason it
suits this grade, the direction a child reads, and the parameters that decide difficulty):
{activities}

Each direction states the fixed task its page type draws; judge the page's difficulty, and do not ask for a
direction to drop one of that task's steps or to swap its response.

For each page answer the question a teacher would ask: would a {grade} child be able to do this
independently, and is it worth their time - or is it too easy, too hard, or aimed at another grade?

Return ONLY this JSON, no prose and no code fences:
{{"label_ok": true|false,
  "label_note": "one sentence: does the stated grade match the packet as a whole, and if not, which grade fits",
  "activities": [{{"i": 1, "title": "...", "verdict": "keep"|"adjust"|"relabel", "why": "one sentence with the evidence"}}]}}

Use "adjust" when the page's difficulty is wrong for this grade, "relabel" when the page is fine but
belongs to a different grade band than the packet claims, and "keep" when it fits."""


def _has_grade(meta: dict | None) -> bool:
    """True when a meta dict actually names a grade.

    packet.build's meta.json has no grade/grades key at all, so callers that passed it
    got the silent "k" default from _grade_key and ran Kindergarten rules over a PreK
    packet. Check for the field instead of trusting the fallback.
    """
    if not isinstance(meta, dict):
        return False
    return bool(str(meta.get("grade") or "").strip() or (meta.get("grades") or []))


def _grade_key(meta: dict) -> str:
    g = " ".join([str(meta.get("grade") or "")] + [str(x) for x in (meta.get("grades") or [])]).lower()
    if "pre" in g: return "prek"
    if "first" in g or "1st" in g or g.strip() in {"1"} or " 1" in g: return "1"
    if "second" in g or "2nd" in g or g.strip() in {"2"}: return "2"
    return "k"


def _condense(a: dict) -> dict:
    p = {"items": a.get("params")} if isinstance(a.get("params"), list) else (a.get("params") if isinstance(a.get("params"), dict) else {})
    keep = {}
    if a.get("type") == "color_by_code":
        # The legend (code) is a dict, which the generic path below dropped, and the regions list was
        # cut to its first 6 entries - often all "1". The reviewer then judged a 1-5 key as "only
        # numeral 1" and rejected the page; builds reordered regions just to get past it. Show the
        # legend and how many regions carry each numeral instead.
        code = p.get("code") or {}
        regs = p.get("regions") or []
        per = {}
        for r in regs:
            if isinstance(r, (list, tuple)) and len(r) >= 3:
                per[str(r[2])] = per.get(str(r[2]), 0) + 1
        keep["art"] = p.get("art")
        keep["legend"] = {str(k): (v[0] if isinstance(v, (list, tuple)) and v else v) for k, v in code.items()}
        keep["regions_per_code"] = per
        return keep
    for k, v in p.items():
        if "svg" in str(k).lower():                       # artwork is judged from the render, not the string
            keep[k] = "<artwork, see page>"; continue
        if isinstance(v, dict):
            # dict-valued params were dropped entirely, so the reviewer judged pages it could not see
            keep[k] = {kk: (vv[:80] + "..." if isinstance(vv, str) and len(vv) > 80 else vv)
                       for kk, vv in list(v.items())[:12] if "svg" not in str(kk).lower()}
            continue
        if isinstance(v, str) and len(v) > 120: v = v[:120] + "..."
        if isinstance(v, list) and v and not isinstance(v[0], (dict, list, tuple)):
            # A passage, word list or number row is the page's actual difficulty. "N items first..last"
            # hid the middle of every passage, and the reviewer rejected questions whose answer sat
            # in a line it was never shown. Show the whole list unless it is genuinely long.
            if len(v) <= 2 or len(" ".join(map(str, v))) <= 600:
                keep[k] = v
            else:
                keep[k] = list(v[:10]) + [f"... {len(v) - 10} more"]
        elif isinstance(v, (str, int, float)):
            keep[k] = v
        elif isinstance(v, list):
            # lists of dicts/tuples (words, sentences, items, questions, rows): the reviewer must
            # see the actual words, sentence lengths, counts and questions, so keep the first 6
            # entries, minus svg keys and long strings (artwork is judged from the render).
            keep[k] = [{kk: (vv[:80] + "..." if isinstance(vv, str) and len(vv) > 80 else vv)
                        for kk, vv in x.items() if "svg" not in str(kk).lower()}
                       if isinstance(x, dict) else x for x in v[:6]]
    if a.get("type") == "custom_svg":
        keep.setdefault("svg", "custom artwork (see page render)")
    return keep


def check_limits(content: dict, meta: dict | None = None) -> list[str]:
    """Deterministic, obvious numerical/structural grade violations, caught without the LLM.

    These run before (or alongside) the reviewer so a PreK packet that asks for sentence reading
    or a K page that counts past 20 never reaches the PDF: `tools/ow grade` prints them, the
    reviewer prompt carries them, and qa fails the build while any of them stand.
    """
    # meta.json written by packet.build carries no grade, so _grade_key(meta) silently
    # resolved to "k" and every PreK limit check was skipped - a PreK packet with
    # four-letter trace words and a 6 among the "count to 5" choices passed final QA.
    # Prefer whichever of meta/content actually names the grade.
    key = _grade_key(meta if _has_grade(meta) else content); out = []
    for i, a in enumerate(content.get("activities") or [], 1):
        t = a.get("type") or ""; title = a.get("title") or t; p = {"items": a.get("params")} if isinstance(a.get("params"), list) else (a.get("params") if isinstance(a.get("params"), dict) else {})
        if key == "prek":
            if t in ("story_retell", "reading_comprehension", "read_and_match", "fill_in_the_blank", "word_search"):
                out.append(f"PreK activity p{i} '{title}' requires sentence reading/writing ({t}); "
                           f"PreK allows letters, single words, and picture tasks only.")
            if t == "trace_sentences" and p.get("copy"):
                out.append(f"PreK activity p{i} '{title}' has trace_sentences copy=True (independent sentence copying); "
                           f"PreK trace_sentences must be dotted-model tracing only (copy=False).")
            # A copied skill/why string is a claim the content must actually satisfy. p7 of a
            # shipped PreK packet said "tracing three-letter theme words" and shipped 'corn'
            # and 'leaf', and every reviewer that skipped the detail passed it.
            claim = f"{a.get('skill') or ''} {a.get('why_this_level') or ''}".lower()
            if t == "trace_words" and "three-letter" in claim:
                bad = [w.get("word") for w in (p.get("words") or [])
                       if isinstance(w, dict) and len(str(w.get("word") or "")) != 3]
                if bad:
                    out.append(f"PreK activity p{i} '{title}' says it traces three-letter words but ships "
                               f"{bad}; use three-letter words or change the stated skill.")
            for lk in ("items", "numbers"):
                for n in (p.get(lk) or []):
                    c = (n.get("count") or n.get("whole") or n.get("total") or (int(n.get("a", 0)) + int(n.get("b", 0)))) if isinstance(n, dict) else n
                    if isinstance(c, (int, float)) and c > GB.BANDS["prek"]["legacy_max"]:
                        out.append(f"PreK activity p{i} '{title}' uses number/count {c} > {GB.BANDS['prek']['legacy_max']} "
                                   f"(PreK hard max; the band is numbers to {GB.BANDS['prek']['max_number']}).")
                    # The answer choices are what the child sees. Every PreK activity here states
                    # a numbers-to-5 band, so a choice of 6 on a five-object set teaches that 6
                    # is a plausible answer. The reviewer flagged this on three pages of a shipped
                    # packet while check_limits stayed silent (it only looked for >10).
                    if isinstance(n, dict):
                        for ch in (n.get("choices") or []):
                            if isinstance(ch, (int, float)) and ch > GB.BANDS["prek"]["choice_max"]:
                                out.append(f"PreK activity p{i} '{title}' offers choice {ch}, above "
                                           f"the packet's own numbers-to-{GB.BANDS['prek']['choice_max']} band.")
        elif key == "k":
            if t == "trace_sentences" and p.get("copy") is True:
                out.append(f"Kindergarten activity p{i} '{title}' has trace_sentences copy=True "
                           f"(independent sentence copying belongs to 1st grade; use trace-only at K).")
            for lk in ("items", "numbers"):
                for n in (p.get(lk) or []):
                    c = (n.get("count") or n.get("whole") or n.get("total") or (int(n.get("a", 0)) + int(n.get("b", 0)))) if isinstance(n, dict) else n
                    if isinstance(c, (int, float)) and c > GB.BANDS["k"]["legacy_max"]:
                        out.append(f"Kindergarten activity p{i} '{title}' uses number/count {c} > {GB.BANDS['k']['legacy_max']} "
                                   f"(K hard max; new K pages stay within {GB.BANDS['k']['max_number']}).")
    seen = set(); return [w for w in out if not (w in seen or seen.add(w))]


# Page types whose answer is independent writing (numerals, words, letters or symbols with no dotted
# model) or arithmetic. The PreK reviewer rejected every one of these on new builds (DeepSeek never
# kept one; the few that shipped were hand-reviewed), and each rejection cost a rewrite plus a
# 2-5 minute re-review. Catching them here costs nothing.
K_NOT_ON_GRADE = GB.K_NOT_ON_GRADE

K_POOL = ("count_and_circle, count_and_write, ten_frames, addition_pictures, subtraction_crossout, "
          "missing_numbers, picture_graph, compare_quantities, category_sort, shape_hunt, "
          "trace_numbers, color_by_code")

PREK_NOT_ON_GRADE = GB.PREK_NOT_ON_GRADE

# The on-grade page types per band, in one place: the planner's allowed list and this
# checker disagreeing is how a PreK plan got approved for two beginning_sound pages and
# died at the grade gate four steps into the build.
K_MAX = GB.BANDS["k"]["max_number"]       # one table: gradeband.BANDS
K_WORD_SEARCH = {"words": 8, "letters": 6, "size": 8}


def check_bands(content: dict, meta: dict | None = None) -> list[str]:
    """Grade-band rules the reviewer applied on every run, checked before it is called.

    Kept apart from check_limits because a few already-sold products break them (two PreK packets
    use count_and_write, one K packet counts to 12): content_check makes these errors for new
    packets and warnings for rebuilds, so a sold packet can still be repaired.
    """
    key = _grade_key(meta if _has_grade(meta) else content); out = []
    for i, a in enumerate(content.get("activities") or [], 1):
        t = a.get("type") or ""; title = a.get("title") or t; p = {"items": a.get("params")} if isinstance(a.get("params"), list) else (a.get("params") if isinstance(a.get("params"), dict) else {})
        if t == "maze":
            # The corridor prints one number per cell, so the grid size decides the counting range:
            # a 4x4 K maze runs to 16, past the 10 a K page may use. Ask the renderer for the exact
            # corridor length instead of guessing from rows*cols.
            from . import packet as PK
            seq = PK.maze_progression(p, 1)
            cap = GB.BANDS.get(key, {}).get("max_number")
            if seq is not None and cap:
                try:
                    _w, sol = PK.maze_solution(int(p.get("rows") or 6), int(p.get("cols") or 6),
                                               int(p.get("seed") or 5))
                except Exception:  # noqa: BLE001 - a broken grid is the gate's job elsewhere
                    sol = []
                step = int((p.get("path") or {}).get("step") or 1)
                last = int((p.get("path") or {}).get("from") or 1) + step * max(0, len(sol) - 1)
                if sol and last > cap:
                    out.append(f"{key.upper()} activity #{i} '{title}' is a {p.get('rows') or 6}x{p.get('cols') or 6} "
                               f"maze whose corridor prints up to {last}; this band counts to {cap}. Use a smaller "
                               f"grid (about {(cap // max(1, step)) + 1} cells) or a smaller step.")
        if key == "prek" and t == "dot_to_dot":
            pic = str(p.get("picture") or "star").lower()
            if pic not in GB.dot_pictures("prek") or int(p.get("max_num") or 10) > GB.BANDS["prek"]["dots"]:
                out.append(f"PreK activity p{i} '{title}' is a dot_to_dot of '{pic}' with {p.get('max_num') or 10} dots; "
                           f"PreK counts to {GB.BANDS['prek']['dots']}, so use one of "
                           f"{', '.join(GB.dot_pictures('prek'))} with max_num {GB.BANDS['prek']['dots']} or fewer.")
        if key == "prek" and t in PREK_NOT_ON_GRADE:
            out.append(f"PreK activity p{i} '{title}' is {t} ({PREK_NOT_ON_GRADE[t]}), which the reviewer "
                       f"treats as Kindergarten; PreK answers are circled, traced, colored or matched "
                       f"(count_and_circle, trace_numbers, pattern_ab, color_by_code, match_same, category_sort, trace_words).")
        elif key == "k":
            if t in K_NOT_ON_GRADE:
                out.append(f"Kindergarten activity #{i} '{title}' is {t} ({K_NOT_ON_GRADE[t]}) - PreK-only "
                           f"work in a K packet; replace this page's mechanic with a K one ({K_POOL}).")
            nums = []
            for lk in ("items", "numbers"):
                for n in (p.get(lk) or []):
                    c = n
                    if isinstance(n, dict):
                        c = n.get("count") or n.get("whole") or n.get("total")
                        if c is None and ("a" in n or "b" in n):
                            try: c = int(n.get("a", 0)) + int(n.get("b", 0))
                            except (TypeError, ValueError): c = None
                    if isinstance(c, (int, float)) and not isinstance(c, bool):
                        nums.append(c)
            if t == "number_line_jumps" and isinstance(p.get("max_num"), (int, float)):
                nums.append(p["max_num"])
            if nums and max(nums) > K_MAX:
                out.append(f"Kindergarten activity p{i} '{title}' uses {max(nums)}, above the K band of "
                           f"numbers to {K_MAX}.")
            if t == "word_search":
                words = [re.sub(r"[^A-Za-z]", "", str(w)) for w in (p.get("words") or [])]
                long_ = [w for w in words if len(w) > K_WORD_SEARCH["letters"]]
                size = int(p.get("size", 8) or 8)
                if len(words) > K_WORD_SEARCH["words"] or long_ or size > K_WORD_SEARCH["size"]:
                    out.append(f"Kindergarten word search p{i} '{title}' has {len(words)} words"
                               f"{', long words ' + str(long_) if long_ else ''}, grid {size}; K allows up to "
                               f"{K_WORD_SEARCH['words']} words of {K_WORD_SEARCH['letters']} letters or fewer "
                               f"in a grid of at most {K_WORD_SEARCH['size']}.")
        elif key == "2":
            if t in GB.SECOND_NOT_ON_GRADE:
                out.append(f"Second grade activity p{i} '{title}' is {t} ({GB.SECOND_NOT_ON_GRADE[t]}); replace this page's "
                           f"mechanic with an on-grade 2nd-grade one (which the reviewer treats as below grade otherwise).")
            standard = str(a.get("standard") or "").upper()
            if t == "clock_time" and standard.endswith(("2.MD.C.7", "2.MD.7")):
                minutes = [it.get("minute", 0) for it in (p.get("items") or []) if isinstance(it, dict)]
                if minutes and all(m in (0, 30) for m in minutes):
                    out.append(f"Second grade activity p{i} '{title}' claims 2.MD.C.7 but only reads hours/half hours; "
                               "include five-minute times such as :05, :20 or :45.")
            if t == "compare_quantities" and standard.endswith(("2.NBT.A.4", "2.NBT.4")):
                out.append(f"Second grade activity p{i} '{title}' claims three-digit comparison (2.NBT.A.4) "
                           "but compare_quantities renders small picture groups; choose an honest supported "
                           "skill/standard or a different mechanic, never hundreds of tiny pictures.")
    seen = set(); return [w for w in out if not (w in seen or seen.add(w))]


# Rendered word-list puzzles and where their words are in the rendered HTML (qa/ms/aNN.html). The planner's params in
# content.json are NOT what the multi-section renderer draws (it picks its own words), so the K word-length limit has to
# be read off the rendered page: a K word search with "balloon"/"gumball" passed check_bands on its planned words.
_WS_BANK = re.compile(r'<div class="wg-bank">(.*?)</section>', re.S)
_B_TEXT = re.compile(r"<b>([^<]*)</b>")


def rendered_word_lists(build: Path) -> dict[int, dict]:
    """{activity index (0-based): {"type": block, "words": [...]}} read from the rendered multi-section HTML of a build."""
    out: dict[int, dict] = {}
    ms = Path(build) / "qa" / "ms"
    if not ms.is_dir():
        return out
    for h in sorted(ms.glob("a[0-9][0-9].html")):
        try:
            html = h.read_text(encoding="utf-8")
        except OSError:
            continue
        body = html[html.find("</style>"):] if "</style>" in html else html
        i = int(h.stem[1:]) - 1
        m = re.search(r'data-type="(word_grid|crossword|word_scramble)"', body)
        if not m:
            continue
        kind = m.group(1); words: list[str] = []
        if kind == "word_grid":
            bank = _WS_BANK.search(body)
            if bank:
                words = [w.strip() for w in _B_TEXT.findall(bank.group(1)) if w.strip()]
        elif kind == "word_scramble":
            for row in re.findall(r'<span class="pws-bx">(.*?)</span></div>', body, re.S):
                words.append("?" * row.count('class="pws-b"'))
        elif kind == "crossword":
            words = _crossword_words(body)
        out[i] = {"type": kind, "words": words}
    return out


def _crossword_words(body: str) -> list[str]:
    """Across/down runs (2+ letters) of the rendered crossword grid, read from its cells."""
    g = re.search(r'<div class="pcw-g[^"]*" style="grid-template-columns:repeat\((\d+),', body)
    if not g:
        return []
    cols = int(g.group(1))
    start = g.end()
    end = body.find('<div class="pcw-clues"', start)
    cells = re.findall(r'<span class="pcw-([ce])"', body[start:end if end > 0 else len(body)])
    rows = [cells[r:r + cols] for r in range(0, len(cells), cols)]
    words = []
    for line in rows + [list(c) for c in zip(*rows)]:
        run = 0
        for c in list(line) + ["e"]:
            if c == "c":
                run += 1
            else:
                if run >= 2:
                    words.append("?" * run)
                run = 0
    return words


def check_rendered_limits(build: Path, content: dict, meta: dict | None = None) -> list[str]:
    """Grade limits checked on the words the pages actually print (multi-section renders), not the planned params."""
    key = _grade_key(meta if _has_grade(meta) else content); out = []
    if key != "k":
        return out
    acts = content.get("activities") or []
    for i, r in sorted(rendered_word_lists(build).items()):
        title = (acts[i].get("title") if i < len(acts) else "") or r["type"]
        lim = K_WORD_SEARCH["letters"]
        long_ = [w for w in r["words"] if len(w) > lim]
        if long_:
            name = {"word_grid": "word search", "crossword": "crossword", "word_scramble": "word scramble"}[r["type"]]
            shown = ", ".join(w if set(w) != {"?"} else f"{len(w)}-letter word" for w in long_)
            out.append(f"Kindergarten {name} p{i + 4} '{title}' prints {shown} on the rendered page; K allows words of "
                       f"{lim} letters or fewer.")
    return out


def check_reps(content: dict, meta: dict | None = None) -> list[str]:
    """Pages that leave most of the sheet blank because too few items were planned.

    Difficulty is about the SIZE of a number (3-5 objects, numbers to 5); this is about how
    MANY practice sets sit on the page. The renderers now grow each row to fill the work band
    (packet.fill_rows), but a page planned with one count box or two pattern rows still cannot
    fill it - and nothing else notices: the ink check only asks "is this page blank?" and the
    reviewer only judges difficulty. That is how a PreK packet shipped Count the Pies with 1 of
    4 sets, using 23% of the band. This refuses any page whose rows cannot cover 90% of it.
    """
    from . import packet as PK           # imported here: content_check imports both
    key = _grade_key((meta if _has_grade(meta) else content) or {})
    out = []
    for i, a in enumerate(content.get("activities") or [], 1):
        t = a.get("type") or ""; title = a.get("title") or t; p = {"items": a.get("params")} if isinstance(a.get("params"), list) else (a.get("params") if isinstance(a.get("params"), dict) else {})
        if t not in REPS:
            continue
        nominal, per = REPS[t]
        n = None
        for k in ("items", "rows", "words", "numbers", "sentences", "art", "shapes"):
            v = p.get(k)
            if isinstance(v, list) and v:
                n = len(v); break
        if n is None:
            continue
        need = PK.min_rows(nominal) * per          # derived from the real layout, not guessed
        if t == "trace_numbers" and key == "prek":
            n = min(n, 5); need = min(need, 4)     # PreK traces 1-5: four fills two full rows
        if n < need:
            out.append(f"activity p{i} '{title}' plans {n} item(s) but a filled {t} page needs at least "
                       f"{need}: the rest of the sheet would print blank.")
    seen = set(); return [w for w in out if not (w in seen or seen.add(w))]


# type -> (nominal row height, items per row) exactly as packet.py renders it. The fewest items
# that fill the page is DERIVED from that geometry (packet.min_rows), never hand-picked, and
# test_content_fill asserts these values against the live renderers.
REPS = {"trace_numbers": (148, 2), "count_and_circle": (186, 1), "count_and_write": (252, 2),
        "pattern_ab": (184, 1), "match_same": (186, 1), "trace_words": (122, 1),
        "trace_and_copy_words": (184, 1), "category_sort": (252, 2), "sequence_123": (252, 1),
        "ten_frames": (184, 1), "addition_pictures": (184, 1), "subtraction_crossout": (184, 1),
        "number_line_jumps": (184, 1), "compare_quantities": (184, 1), "missing_numbers": (184, 1),
        "number_bonds": (252, 2), "label_picture": (220, 2), "syllable_clap": (252, 2),
        "letter_sound_write": (252, 2), "trace_sentences": (184, 1), "read_and_match": (176, 1),
        "fill_in_the_blank": (160, 1),
        # Nov 2026 types (activities_extra.py); dot_to_dot, find_and_color, picture_graph, digraph_sort and
        # read_bar_graph are one full-page layout each, so they have no row count to check
        "trace_shapes": (252, 2), "bigger_smaller": (186, 1), "order_by_size": (252, 1), "shape_hunt": (186, 1),
        "beginning_sound": (186, 1), "position_words": (186, 1), "clock_time": (252, 2), "tens_ones": (252, 2),
        "measure_length": (186, 1), "count_money": (252, 2), "arrays": (200, 1), "compound_words": (150, 1),
        "picture_sentence": (186, 1), "fix_sentence": (150, 1)}


def build_prompt(content: dict, meta: dict) -> str:
    # The prompt must be told the grade the packet CLAIMS. meta.json carries grade=None,
    # so `meta.get("grade") or "Kindergarten"` silently reviewed a PreK packet against
    # Kindergarten anchors - the reviewer then answered "the stated grade does not match
    # the packet" and relabelled 11 of 12 pages. Read whichever dict names it.
    gm = meta if _has_grade(meta) else content
    key = _grade_key(gm)
    acts = []
    for i, a in enumerate(content.get("activities") or [], 1):
        acts.append({"i": i, "type": a.get("type"), "title": a.get("title"), "skill": a.get("skill"),
                     "standard": a.get("standard"), "why_this_level": a.get("why_this_level"),
                     "instr": a.get("instr"), "params": _condense(a)})
    prompt = PROMPT.format(title=content.get("title") or meta.get("slug"),
                           grade=(gm.get("grade") or "Kindergarten"),
                           theme=content.get("theme") or "", anchors=ANCHORS[key],
                           activities=json.dumps(acts, indent=1, ensure_ascii=False))
    warn = check_limits(content, meta)
    warn += check_bands(content, meta)
    warn += check_reps(content, meta)
    if warn:
        prompt += ("\n\nDeterministic checks already flag these grade violations - confirm each of them in your "
                   "verdicts (verdict \"adjust\" for the page it belongs to):\n" + "\n".join(f"- {w}" for w in warn))
    return prompt


def missing_fields(content: dict) -> list:
    """Activities that do not say what they teach, against which standard, and why they sit here."""
    out = []
    for i, a in enumerate(content.get("activities") or [], 1):
        lack = [k for k in ("skill", "standard", "why_this_level") if not str(a.get(k) or "").strip()]
        if lack: out.append({"i": i, "title": a.get("title") or a.get("type"), "missing": lack})
    return out


def _json(text: str) -> dict:
    """Parse the reviewer's JSON, tolerating fences, trailing commas and stray control characters."""
    import re
    t = (text or "").strip()
    if t.startswith("```"):
        t = t.split("```")[1]
        t = t.split("\n", 1)[1] if t.lstrip().startswith("json") else t
    i, j = t.find("{"), t.rfind("}")
    if i < 0 or j < 0:
        raise SystemExit("the reviewer did not return JSON - read its output and write the verdicts by hand with --file")
    body = t[i:j + 1]
    for attempt in (body, re.sub(r",\s*([}\]])", r"\1", body),
                    re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", re.sub(r",\s*([}\]])", r"\1", body))):
        try: return json.loads(attempt)
        except Exception: pass
    raise SystemExit("the reviewer returned malformed JSON - its output is in qa/grade.raw.txt, fix it and use --file")


def _inputs(build: Path):
    content = json.loads((build / "content.json").read_text())
    mp = build / "meta.json"
    meta = (json.loads(mp.read_text()) if mp.exists() else
            {"slug": content.get("slug"), "grade": content.get("grade"), "grades": content.get("grades")})
    return content, meta


def _prompt_sha(prompt: str) -> str:
    import hashlib
    return hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:16]


def review(build: Path, model: str | None = None, dry_run: bool = False) -> dict:
    from lib.generate import _cc_ask, _CC_MODEL
    content, meta = _inputs(build)
    prompt = build_prompt(content, meta)
    if dry_run: print(prompt); return {}
    raw = None
    for attempt in range(3):                                  # the text model occasionally returns empty
        try: raw = _cc_ask(prompt, model=model or _CC_MODEL)
        except Exception as e: raw = None; print(f"  reviewer attempt {attempt+1} failed: {e}")
        if raw and raw.strip(): break
        if attempt < 2:
            import time
            time.sleep(10 * (attempt + 1))
    if not raw or not raw.strip():
        raise SystemExit("the reviewer returned nothing after three tries - run it again, or write qa/grade.json with --file")
    (build / "qa").mkdir(exist_ok=True)
    (build / "qa/grade.raw.txt").write_text(raw, encoding="utf-8")
    v = _json(raw)
    rep = {"slug": meta.get("slug"), "grade": meta.get("grade") or content.get("grade"), "label_ok": bool(v.get("label_ok")),
           "label_note": v.get("label_note") or "", "model": model or _CC_MODEL,
           "content_sha": _sha(build / "content.json"), "prompt_sha": _prompt_sha(prompt),
           "activities": [{"i": int(x.get("i") or 0), "title": x.get("title") or "", "verdict": x.get("verdict") or "keep",
                           "why": x.get("why") or ""} for x in (v.get("activities") or [])]}
    if len(rep["activities"]) != len(content.get("activities") or []):
        raise SystemExit(f"reviewer returned {len(rep['activities'])} verdicts for "
                         f"{len(content.get('activities') or [])} activities - not recording a partial review")
    _write(build, rep)
    return rep


def _sha(p: Path) -> str:
    import hashlib
    return hashlib.sha256(p.read_bytes()).hexdigest()[:16]


def _write(build: Path, rep: dict) -> None:
    (build / "qa").mkdir(exist_ok=True)
    (build / "qa/grade.json").write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")


# Content written before this contract has no justification fields; it is graded as it always was.
CONTRACT_FROM = "2026-11-06T00:00:00"   # content written from this date on must justify its grade


def is_legacy(build: Path) -> bool:
    import datetime as _dt
    c = build / "content.json"
    if not c.exists(): return True
    made = _dt.datetime.fromtimestamp(c.stat().st_mtime)
    return made.isoformat() < CONTRACT_FROM


def load(build: Path):
    p = build / "qa/grade.json"
    if not p.exists(): return None
    rep = json.loads(p.read_text())
    if rep.get("content_sha") == _sha(build / "content.json"):
        rep["stale"] = False
    elif rep.get("prompt_sha"):
        # The review is of what the reviewer was SHOWN. An edit it never sees - a color-by-number
        # label nudged onto the toes, art coordinates, layout spacing - cannot change its verdict,
        # but used to cost a full 2-5 minute re-review on every autobuild retry. Re-review only when
        # the prompt itself changes.
        try:
            content, meta = _inputs(build)
            rep["stale"] = rep["prompt_sha"] != _prompt_sha(build_prompt(content, meta))
        except Exception:
            rep["stale"] = True
    else:
        rep["stale"] = True                 # recorded before prompt_sha existed: judge by content
    return rep


def offenders(rep: dict) -> list:
    """Pages the reviewer wants changed, or whose grade band does not match the packet's label."""
    return [a for a in (rep or {}).get("activities", []) if a.get("verdict") in ("adjust", "relabel")]


def summary(rep: dict) -> str:
    adj = offenders(rep)
    s = f"grade review: {'label ok' if rep.get('label_ok') else 'LABEL WRONG'} · {len(rep['activities'])} activities"
    if adj: s += " · needs work: " + ", ".join(f"p{a['i']} {a['verdict']}" for a in adj)
    return s


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(); ap.add_argument("build"); ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--file"); a = ap.parse_args()
    b = Path(a.build)
    if a.file:
        rep = json.loads(Path(a.file).read_text())
        rep["content_sha"] = _sha(b / "content.json")
        _write(b, rep)
    else:
        rep = review(b, dry_run=a.dry_run)
    if rep: print(summary(rep)); print(f"  {rep.get('label_note','')}")
