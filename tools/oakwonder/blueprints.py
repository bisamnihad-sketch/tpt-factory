"""Three skill-distinct blueprints for a queued search term, built from what competitors sell.

  tools/ow blueprints "<term>" --grade K --pages 12 [--refresh]   # print the three plans

A queued order used to go straight to the build agent, which decided the subject mix, page types
and titles inside a 30-60 minute run that nobody saw until the end. Same term + same grade gave
nearly the same packet every time. This module plans BEFORE the build, in about a minute:

1. competitors.scan(term, grade): what the top TpT products for this term deliver, which skills
   are crowded, which on-grade skills nobody sells, and how many are crafts / games / digital.
2. One text-model call writes three blueprints with DIFFERENT skill focuses (e.g. math, literacy,
   and a gap the market leaves open), using only page types allowed for the grade, avoiding the
   titles and type+picture pairs the studio's own catalogue already ships.
3. Every blueprint is checked with the same rules a build is (grade bands, variety, catalogue
   repeats). A blueprint that breaks a rule gets one repair round with the errors; anything still
   broken is reported on the blueprint, not hidden.

The chosen blueprint is stored on the order and handed to the build agent as its activity plan.
"""
from __future__ import annotations

import datetime
import json
import math
import re
import sys
from pathlib import Path

from . import competitors as CP, corpus as CO, grade as GR, gradeband as GB, mqa as MQA, packet as PK, variety as VY

# Page types a blueprint may use per grade band. PreK is limited to answers a 4-year-old gives by
# circling, tracing, coloring or matching (grade.PREK_NOT_ON_GRADE); the rest follow ANCHORS.
# Types that do not exist in packet.TYPES yet are filtered out at run time, so new renderers become
# available to blueprints the moment they are registered.
BAND_TYPES = {
    "prek": ["count_and_circle", "trace_numbers", "pattern_ab", "color_by_code", "match_same",
             "category_sort", "trace_words", "trace_shapes", "bigger_smaller", "dot_to_dot",
             "find_and_color", "order_by_size", "sequence_123",
             # writing types a PreK packet may use (dotted-model tracing / bank labeling only;
             # no independent writing). grade.PREK_NOT_ON_GRADE must agree with this list.
             "trace_and_copy_words", "trace_sentences", "label_picture",
             # a counting maze: the corridor prints the sequence, so it carries a real standard
             "maze", "rhyme"],
    "k": ["count_and_circle", "count_and_write", "trace_numbers", "ten_frames", "addition_pictures",
          "subtraction_crossout", "number_bonds", "missing_numbers", "compare_quantities", "pattern_ab",
          "color_by_code", "match_same", "category_sort", "sequence_123", "trace_words",
          "trace_and_copy_words", "trace_sentences", "letter_sound_write", "syllable_clap", "label_picture",
          "picture_sentence",
          "read_and_match", "word_search", "picture_graph", "shape_hunt", "beginning_sound",
          "position_words", "dot_to_dot", "order_by_size", "bigger_smaller", "maze", "rhyme"],
    "1": ["count_and_write", "ten_frames", "addition_pictures", "subtraction_crossout", "number_line_jumps",
          "number_bonds", "missing_numbers", "compare_quantities", "color_by_code", "category_sort",
          "sequence_123", "trace_sentences", "trace_and_copy_words", "letter_sound_write", "syllable_clap",
          "label_picture", "sentence_starter", "list_writing", "picture_sentence", "how_to_writing",
          "opinion_writing", "fix_sentence", "friendly_letter", "reading_comprehension", "read_and_match",
          "fill_in_the_blank", "word_search", "picture_graph", "clock_time", "tens_ones", "measure_length",
          "digraph_sort", "shape_hunt", "maze", "word_problem", "blends_cvce"],
    "2": ["addition_pictures", "subtraction_crossout", "number_line_jumps", "number_bonds", "missing_numbers",
          "compare_quantities", "sequence_123", "sentence_starter", "list_writing", "picture_sentence",
          "how_to_writing", "opinion_writing", "fix_sentence", "friendly_letter", "reading_comprehension",
          "fill_in_the_blank", "word_search", "label_picture", "clock_time", "tens_ones", "measure_length",
          "digraph_sort", "count_money", "arrays", "read_bar_graph", "compound_words", "maze",
          "word_problem", "blends_cvce", "vowel_teams"],
}

PROMPT = """You plan printable no-prep packets for Teachers Pay Teachers. Plan THREE different packets
for the same search term so the seller can pick one.

Search term: {term}
Grade: {grade}
Activity pages per packet: {pages} (each gets its own full-page answer key)
Seller's notes: {notes}

WHAT COMPETITORS SELL FOR THIS TERM (live TpT search):
{market}

WHAT THIS STUDIO ALREADY SELLS FOR THIS GRADE (do not reuse these page titles):
{own_titles}
Type + picture pairs already used (avoid more than 2 of these per packet): {own_pairs}

ON-GRADE STANDARD FOR {grade}:
{anchor}

Page types you may use (exact names; nothing else exists):
{types}

Rules for every packet:
- exactly {pages} activities and at least {distinct} DIFFERENT page types: use each type once where you
  can, and only repeat a type when the list runs out (never more than 2 of one type);
- vary the pictures: no picture on more than 2 pages, and the three blueprints should not share the
  same picture set;
- every page is no-prep, black and white, answered with pencil or crayon: no cutting, gluing,
  games, centers or digital (that is how these packets beat the crafts and games above);
- limit tracing pages (trace_words, trace_and_copy_words, trace_sentences, trace_numbers, trace_shapes)
  to at most 3 pages per packet unless the search term explicitly asks for tracing or handwriting;
- every page title is new (not in the studio list above), names the theme, and describes what the
  page type really does (a dot_to_dot page joins numbers, so it is never "letters");
- each activity has: type, title, skill (short), kind ("math"|"literacy"|"writing"|"reading"|"readiness"),
  standard (a real CCSS code for the grade, or a PreK foundation like PK.CC.1), why_this_level
  (one sentence on why it fits {grade} and not the grade above or below), art (one theme picture,
  a single lowercase noun like "pumpkin").

The three packets must differ in FOCUS, not just titles. Cover these three angles:
- the skill area competitors sell most for this term, done better (no prep, more practice);
- a different subject area from that one (if it is math, this is literacy or writing, and so on);
- on-grade skills competitors do NOT sell (the gaps above).
Each blueprint shares at most 3 page types with each of the other two.
Only build a blueprint around a subject when the type list has at least 4 page types for it: if this
grade has few literacy types, make that one a readiness / fine-motor / visual-skills packet instead.

Then RANK the three by real chance to compete on this search: give each a "competitiveness" integer
from 1 to 10 (demand x how clearly it differs from the crowded products above x how well it covers
the gaps x teachability at this grade), scores distinct, and return the blueprints STRONGEST FIRST
so the best-scoring one is A. Each why_it_wins must cite the market evidence behind its score.
A title must describe what its page type does (see the list): never put "letters", "sounds",
"rhyming" or "position" on a page type that does not teach that. Do not name a picture the page
will not draw: shape_hunt, trace_shapes, trace_numbers, dot_to_dot and the number/graph types render
no room picture, so title them by the skill ("Trace the Shapes", "Find Every Triangle"), and only use
a picture noun where the type draws that picture.

Return ONLY this JSON, no prose, no code fences:
{{"blueprints": [{{"key": "A", "name": "short product name, no grade words", "focus": "one line",
  "why_it_wins": "one sentence comparing it with the competitors above",
  "competitiveness": 9,
  "theme_art": ["4-8 picture nouns used across the packet"],
  "activities": [{{"type": "...", "title": "...", "skill": "...", "kind": "...", "standard": "...",
                   "why_this_level": "...", "art": "...", "instruction": "exact child-facing task; match what the preset draws"}}]}}, ...]}}"""

REPAIR = """Some blueprints break the packet rules. Fix ONLY the listed problems, keep everything else,
and return the full JSON for all three blueprints in the same shape.

Problems:
{problems}

Your previous JSON:
{previous}"""


def band_of(grade: str) -> str:
    b = CO.norm_band([grade])
    return next(iter(b)) if b else "k"


_DESC = {
    "count_and_circle": "count a group of pictures and circle the right number (math only)",
    "count_and_write": "count a group of pictures and write the number",
    "trace_numbers": "trace dotted numerals with dot counts beside them (math only)",
    "color_by_code": "color a picture using a number code key (1 = brown...)",
    "match_same": "draw a line between matching pictures",
    "trace_words": "trace dotted letters or short words beside a picture (literacy)",
    "trace_and_copy_words": "trace a word, then copy it on a writing line",
    "trace_sentences": "trace a short sentence",
    "sequence_123": "put three pictures in 1-2-3 story order",
    "ten_frames": "count dots or pictures in a ten frame and write the number",
    "addition_pictures": "add two picture groups and write the sum",
    "subtraction_crossout": "cross out pictures to subtract and write what is left",
    "number_line_jumps": "add or subtract with hops on a number line",
    "number_bonds": "fill the missing part or whole of a number bond",
    "compare_quantities": "compare two picture groups (circle or write <, >, =)",
    "missing_numbers": "write the missing numbers in a number row",
    "letter_sound_write": "look at a picture and write the letter its name starts with",
    "syllable_clap": "clap a picture word and write how many syllables",
    "label_picture": "write the word under each picture",
    "read_and_match": "read a short sentence and match it to its picture",
    "reading_comprehension": "read a short passage and answer questions",
    "fill_in_the_blank": "complete a sentence with a word from a bank",
    "sentence_starter": "finish a sentence starter in writing",
    "list_writing": "write a short list",
    "picture_sentence": "look at each picture and write a complete sentence about it",
    "how_to_writing": "write step-by-step how-to instructions using First, Next, Then, Last",
    "opinion_writing": "choose between two options and write an opinion with reasons and a closing",
    "fix_sentence": "find and fix capitalization and punctuation mistakes, then rewrite each sentence",
    "friendly_letter": "write a five-part friendly letter (date, greeting, body, closing, signature)",
    "word_search": "find words in a letter grid",
}


def describe(t: str) -> str:
    """What a page type actually is: a fixed line for the older types, the renderer's docstring for the
    Nov 2026 ones (their first sentence says exactly what the child does)."""
    if t in _DESC:
        return _DESC[t]
    fn = PK.TYPES.get(t)
    doc = " ".join((getattr(fn, "__doc__", None) or "").split())
    doc = doc.split(" params")[0].split(". ")[0].strip(" .")
    return doc[:140] if doc else t.replace("_", " ")


# Subject of each page type, for the title check. A title that promises letters on a number-tracing
# page, or patterns on a counting page, describes a page the build cannot make.
_LIT = {"trace_words", "trace_and_copy_words", "trace_sentences", "letter_sound_write", "syllable_clap",
        "label_picture", "read_and_match", "reading_comprehension", "fill_in_the_blank", "sentence_starter",
        "list_writing", "picture_sentence", "how_to_writing", "opinion_writing", "fix_sentence",
        "friendly_letter", "word_search", "beginning_sound", "digraph_sort", "compound_words", "position_words"}
_MATH = {"count_and_circle", "count_and_write", "trace_numbers", "ten_frames", "addition_pictures",
         "subtraction_crossout", "number_line_jumps", "number_bonds", "missing_numbers", "compare_quantities",
         "picture_graph", "clock_time", "tens_ones", "measure_length", "count_money", "arrays", "read_bar_graph"}
_LIT_RX = re.compile(r"\b(letters?|sounds?|rhym\w*|words?|read\w*|alphabet|phonics|syllables?|spell\w*)\b", re.I)
_MATH_RX = re.compile(r"\b(count\w*|numbers?|numerals?|add\w*|subtract\w*|sums?|math)\b", re.I)
_FAMILY = {"pattern": {"pattern_ab"}, "sequenc": {"sequence_123"}, "position": {"position_words"},
           "rhym": set(), "graph": {"picture_graph", "read_bar_graph"}, "clock": {"clock_time"}, "time": {"clock_time"},
           "coin": {"count_money"}, "money": {"count_money"}, "shape": {"trace_shapes", "shape_hunt"},
           "dot to dot": {"dot_to_dot"}, "dot-to-dot": {"dot_to_dot"},
           "color": {"color_by_code", "find_and_color", "picture_graph"},
           "match": {"match_same", "read_and_match", "compare_quantities"},
           "find": {"find_and_color", "word_search", "shape_hunt", "beginning_sound", "missing_numbers"},
           "hunt": {"find_and_color", "word_search", "shape_hunt", "beginning_sound"},
           "trace": {"trace_numbers", "trace_words", "trace_and_copy_words", "trace_sentences", "trace_shapes"},
           "sort": {"category_sort", "digraph_sort"},
           "order": {"order_by_size", "sequence_123", "missing_numbers"},
           "size": {"order_by_size", "bigger_smaller", "measure_length"}}


def title_fits(a: dict) -> str:
    """'' when the planned title and skill describe what the page type does, else the reason."""
    t = a.get("type") or ""; txt = f"{a.get('title') or ''} {a.get('skill') or ''}"
    low = (a.get("title") or "").lower()          # page-family words are judged on the title only
    if t not in _LIT and _LIT_RX.search(txt) and t not in ("color_by_code", "category_sort", "match_same", "find_and_color", "read_bar_graph"):
        return f"'{a.get('title')}' promises {_LIT_RX.search(txt).group(0)} work but {t} is not a reading or letter page"
    if t in _LIT and _MATH_RX.search(txt) and t not in ("word_search",):
        return f"'{a.get('title')}' promises {_MATH_RX.search(txt).group(0)} work but {t} is a literacy page"
    for key, fam in _FAMILY.items():
        if re.search(r"\b" + re.escape(key), low) and t not in fam:
            return f"'{a.get('title')}' says '{key}' but {t} is " + describe(t)
    return ""


_ELA_EXCLUDED = set(MQA.MATH_TYPES) | {"dot_to_dot", "color_by_code"}
_MATH_EXCLUDED = set(MQA.WRITING_TYPES) | set(MQA.READING_TYPES) | set(MQA.SYLLABLE_TYPES)

TRACING_TYPES = frozenset({"trace_words", "trace_and_copy_words", "trace_sentences", "trace_numbers", "trace_shapes"})
_TRACING_TERM_RX = re.compile(r"\b(trac\w*|handwriting|fine[- ]?motor|penmanship|letter[- ]?formation)\b", re.I)
_WRITING_TERM_RX = re.compile(r"\bwrit\w*\b", re.I)


def max_tracing(band: str, pages: int, term: str = "") -> int | None:
    """Maximum tracing pages allowed in one blueprint (None = uncapped)."""
    t = str(term or "")
    if _TRACING_TERM_RX.search(t):
        return None
    if band == "prek" and _WRITING_TERM_RX.search(t):
        return None
    cap = 3
    if _WRITING_TERM_RX.search(t):
        non_trace_w = [x for x in allowed_types(band, t) if x in MQA.WRITING_TYPES and x not in TRACING_TYPES]
        min_needed = max(0, math.ceil(int(pages or 0) * 0.5) - len(non_trace_w) * VY.MAX_PER_MECHANIC)
        cap = max(cap, min_needed)
    return cap


def capacity_for(term: str, grades, pages: int) -> dict:
    """Estimate maximum activity pages supported by current renderers for (term, grades)."""
    t = str(term or "").strip()
    glist = list(grades) if isinstance(grades, (list, tuple, set)) else [grades]
    bands = sorted(CO.norm_band(glist)) or ["k"]
    p_req = max(1, int(pages or 1))
    is_writing = bool(_WRITING_TERM_RX.search(t))
    w_needed = math.ceil(p_req * 0.5) if is_writing else 0

    best = None
    for b in bands:
        avail = allowed_types(b, t)
        total_cap = len(avail) * VY.MAX_PER_MECHANIC
        w_types = [x for x in avail if x in MQA.WRITING_TYPES] if is_writing else []
        w_cap = len(w_types) * VY.MAX_PER_MECHANIC if is_writing else None
        max_p = min(total_cap, w_cap * 2) if is_writing else total_cap
        cand = {
            "band": b,
            "available_types": len(avail),
            "total_capacity": total_cap,
            "is_writing": is_writing,
            "writing_types": len(w_types),
            "writing_capacity": w_cap,
            "writing_needed": w_needed,
            "max_pages": max_p,
        }
        if best is None or cand["max_pages"] < best["max_pages"]:
            best = cand

    max_pages = best["max_pages"]
    ok = p_req <= max_pages
    warning = ""
    if not ok:
        if is_writing and best["writing_capacity"] * 2 < p_req:
            warning = (
                f"\"{t}\" ({best['band'].upper()}) has {best['writing_types']} writing activity types "
                f"(max {best['writing_capacity']} writing pages at 2/type; a {p_req}-page writing packet needs "
                f"{w_needed}). Max feasible size is {max_pages} pages."
            )
        else:
            warning = (
                f"\"{t}\" ({best['band'].upper()}) has {best['available_types']} allowed activity types "
                f"(max {max_pages} pages at {VY.MAX_PER_MECHANIC}/type). Reduce to {max_pages} pages or fewer."
            )
    return {
        **best,
        "ok": ok,
        "pages": p_req,
        "suggested_pages": min(p_req, max_pages),
        "warning": warning,
    }


def _subject_mode(term: str) -> str:
    t = str(term or "")
    if not t:
        return ""
    wants_ela = bool(re.search(MQA.ELA_WORDS_RX, t, re.I))
    wants_math = bool(re.search(MQA.MATH_WORDS_RX, t, re.I))
    if wants_ela and not wants_math:
        return "ela"
    if wants_math and not wants_ela:
        return "math"
    return ""


def allowed_types(band: str, term: str = "") -> list[str]:
    have = set(PK.TYPES) - {"custom_svg"}
    # One table (gradeband): a blueprint must never offer a page type the grade gate bans, or the
    # build dies at the gate with a plan the owner already approved (7f05d1b8).
    base = [t for t in GB.filter_allowed(band, BAND_TYPES.get(band, BAND_TYPES["k"])) if t in have]
    mode = _subject_mode(term)
    if mode == "ela":
        filtered = [t for t in base if t not in _ELA_EXCLUDED]
        return filtered or base
    if mode == "math":
        filtered = [t for t in base if t not in _MATH_EXCLUDED]
        return filtered or base
    return base


def want_distinct(pages: int, band: str, term: str = "") -> int:
    """Distinct page types a blueprint must use: 60% of its pages, capped by what the grade allows.

    The variety gate's floor (6 of 10) let a 12-page plan use six types twice each, which reads as a
    six-activity packet. Asking for 60% makes repeats the exception."""
    import math
    return max(VY.min_distinct(pages), min(len(allowed_types(band, term)), math.ceil(pages * 0.6)))


def _own(band: str):
    titles, pairs = set(), set()
    for p in CO.packets():
        if p["band"] and band not in p["band"]:
            continue
        for pg in p["pages"]:
            if pg["title"]:
                titles.add(pg["title"].strip())
            if pg["art"] and pg["type"]:
                pairs.add(f"{pg['type']}+{pg['art']}")
    return sorted(titles), sorted(pairs)


def _content(bp: dict, term: str, grade: str, pages: int) -> dict:
    """A blueprint as the content.json shape the checks read (params are filled in by the build)."""
    acts = []
    for a in bp.get("activities") or []:
        acts.append({k: a.get(k) for k in ("type", "title", "skill", "kind", "standard", "why_this_level", "instruction")}
                    | {"params": {"items": [{"art": a.get("art") or ""}]}})
    slug = re.sub(r"[^a-z0-9]+", "-", f"bp {bp.get('key', '')} {term} {grade}".lower()).strip("-")
    return {"slug": slug, "term": term, "grade": grade, "grades": [grade], "title": bp.get("name") or term,
            "activity_pages": pages, "activities": acts}


def production_problems(content: dict) -> list[str]:
    """Check commitments before approval and again before any art spend."""
    acts = content.get("activities") or []
    intended = [content.get("title") or "", content.get("term") or ""]
    errs = MQA.title_rule(content, intended)
    for i, a in enumerate(acts, 1):
        if a.get("type") not in PK.TYPES:
            errs.append(f"activity #{i} '{a.get('title')}': no production template for this type")
    return errs


def validate(bp: dict, term: str, grade: str, pages: int) -> list[str]:
    """Errors a build would hit with this plan. Params are not planned yet, so the checks that need
    them (counts, word lengths, rows per page) run later in content_check; these are the ones a plan
    decides: page count, types allowed for the grade, variety, catalogue repeats, justification."""
    c = _content(bp, term, grade, pages)
    band = band_of(grade)
    ok_types = set(allowed_types(band))
    errs = []
    acts = c["activities"]
    if len(acts) != pages:
        errs.append(f"has {len(acts)} activities, needs exactly {pages}")
    for i, a in enumerate(acts, 1):
        if a["type"] not in ok_types:
            errs.append(f"activity {i} '{a['title']}': type '{a['type']}' is not allowed for {grade}")
        miss = [k for k in ("skill", "standard", "why_this_level") if not str(a.get(k) or "").strip()]
        if miss:
            errs.append(f"activity {i} '{a['title']}': missing {', '.join(miss)}")
    for i, a in enumerate(bp.get("activities") or [], 1):
        why = title_fits(a)
        if why:
            errs.append(f"activity {i}: {why}; retitle it for what the page does")
    distinct = len({a["type"] for a in acts})
    need = want_distinct(pages, band, term)
    if distinct < need:
        errs.append(f"uses {distinct} different page types, needs at least {need}")
    tcap = max_tracing(band, pages, term)
    if tcap is not None:
        n_trace = sum(1 for a in acts if a.get("type") in TRACING_TYPES)
        if n_trace > tcap:
            errs.append(f"uses {n_trace} tracing pages (max {tcap} unless the term asks for tracing or handwriting)")
    arts = [a.get("art") for a in bp.get("activities") or [] if a.get("art")]
    over = sorted({x for x in arts if arts.count(x) > 2})
    if over:
        errs.append(f"pictures on more than 2 pages: {', '.join(over)}")
    errs += GR.check_bands(c)
    errs += GR.check_limits(c)
    errs += production_problems(c)
    v = VY.audit(c, VY.peers(Path("/nonexistent") / c["slug"], c))
    errs += v.get("errors") or []
    errs += CO.check(c).get("errors") or []
    seen = set(); return [e for e in errs if not (e in seen or seen.add(e))]


# names the planner invents for types that exist under another name
ALIASES = {"number_tracing": "trace_numbers", "trace_number": "trace_numbers", "tracing_numbers": "trace_numbers",
           "visual_match": "match_same", "matching": "match_same", "match_pictures": "match_same",
           "number_sequence": "sequence_123", "sequencing": "sequence_123", "sequence": "sequence_123",
           "letter_sort": "category_sort", "sorting": "category_sort", "sort": "category_sort",
           "color_by_letter": "color_by_code", "color_by_number": "color_by_code",
           "counting_patterns": "pattern_ab", "patterns": "pattern_ab", "ab_patterns": "pattern_ab",
           "letter_tracing": "trace_words", "trace_letters": "trace_words", "word_tracing": "trace_words",
           "count_circle": "count_and_circle", "counting": "count_and_circle",
           "shape_tracing": "trace_shapes", "trace_shape": "trace_shapes", "connect_the_dots": "dot_to_dot",
           "big_small": "bigger_smaller", "size_order": "order_by_size", "i_spy": "find_and_color",
           "picture_sentences": "picture_sentence", "how_to": "how_to_writing",
           "procedural_writing": "how_to_writing", "opinion": "opinion_writing",
           "edit_sentences": "fix_sentence", "sentence_editing": "fix_sentence",
           "letter_writing": "friendly_letter"}
_KIND_PREF = {"math": ("count_and_circle", "trace_numbers", "ten_frames", "bigger_smaller", "order_by_size",
                       "picture_graph", "shape_hunt", "tens_ones", "clock_time", "count_money", "arrays"),
              "writing": ("picture_sentence", "sentence_starter", "list_writing", "how_to_writing",
                          "opinion_writing", "fix_sentence", "friendly_letter", "label_picture", "letter_sound_write"),
              "literacy": ("trace_words", "beginning_sound", "letter_sound_write", "syllable_clap",
                           "digraph_sort", "compound_words", "read_and_match"),
              "readiness": ("trace_shapes", "dot_to_dot", "find_and_color", "match_same", "category_sort",
                            "sequence_123", "position_words")}


def fix_types(bp: dict, band: str, term: str = "") -> list[str]:
    """Make every page type real and allowed for the grade. Returns a note per change.

    The planner is told the allowed list but still invents names ("number_tracing", "letter_sort")
    when the list is short, and one repair round does not always stop it. Known aliases map back to
    the real type; anything else becomes an allowed type the blueprint does not use yet, preferring
    the page's own subject. The build agent writes final titles and params, so a retyped page is
    re-planned there, and the note says so."""
    ok = allowed_types(band, term); notes = []
    acts = bp.get("activities") or []
    used = [a.get("type") for a in acts]
    mode = _subject_mode(term)
    base_ok = set(allowed_types(band))
    for i, a in enumerate(acts, 1):
        t = a.get("type") or ""
        if t in ok:
            continue
        alias = ALIASES.get(t)
        new = alias if alias in ok else None
        if not new:
            pref_kind = (
                "literacy" if mode == "ela" and (a.get("kind") or "") == "math"
                else ("math" if mode == "math" else (a.get("kind") or ""))
            )
            pref = [x for x in _KIND_PREF.get(pref_kind, ()) if x in ok]
            free = [x for x in pref + ok if x not in used]
            new = (free or pref or ok)[0]
        old_title = a.get("title")
        if t not in base_ok or (mode == "ela" and t in _ELA_EXCLUDED) or (mode == "math" and t in _MATH_EXCLUDED):
            a["title"] = ""
        a["type"] = new; used[i - 1] = new
        notes.append(f"page {i} '{old_title}': '{t}' is not a page type for this grade, planned as {new}")
    return notes


# A title per page type, used when the planner's title does not describe the page ({A} = picture).
_TITLE = {"count_and_circle": "Count the {A}s", "count_and_write": "How Many {A}s?", "trace_numbers": "{A} Number Trace",
          "color_by_code": "Color the {A} by Number", "match_same": "{A} Picture Match", "category_sort": "{A} Sort",
          "trace_words": "Trace the {A} Words", "trace_and_copy_words": "Trace and Copy {A} Words",
          "trace_sentences": "{A} Sentence Trace", "sequence_123": "{A} First, Next, Last", "pattern_ab": "{A} Patterns",
          "ten_frames": "{A} Ten Frames", "addition_pictures": "Add the {A}s", "subtraction_crossout": "{A} Take Away",
          "number_line_jumps": "{A} Number Line Hops", "number_bonds": "{A} Number Bonds",
          "compare_quantities": "More or Fewer {A}s?", "missing_numbers": "{A} Missing Numbers",
          "letter_sound_write": "{A} First Letters", "syllable_clap": "Clap the {A} Words", "label_picture": "Label the {A}",
          "read_and_match": "Read and Match {A}", "reading_comprehension": "Read About the {A}",
          "fill_in_the_blank": "{A} Fill the Blank", "sentence_starter": "My {A} Sentences", "list_writing": "{A} List",
          "word_search": "{A} Word Search", "trace_shapes": "Trace the {A} Shapes", "bigger_smaller": "Bigger or Smaller {A}?",
          "dot_to_dot": "{A} Dot to Dot", "find_and_color": "Find the {A}s", "order_by_size": "Small to Big {A}s",
          "picture_graph": "{A} Picture Graph", "shape_hunt": "{A} Shape Hunt", "beginning_sound": "{A} First Sounds",
          "position_words": "Where Is the {A}?", "clock_time": "{A} Time", "tens_ones": "{A} Tens and Ones",
          "measure_length": "How Long Is the {A}?", "digraph_sort": "{A} Digraph Sort", "count_money": "{A} Coin Count",
          "arrays": "{A} Arrays", "read_bar_graph": "{A} Bar Graph", "compound_words": "{A} Compound Words",
          "picture_sentence": "Write About {A}", "how_to_writing": "How to Make a {A}",
          "opinion_writing": "My {A} Opinion", "fix_sentence": "Fix the {A} Sentences",
          "friendly_letter": "A Letter About {A}"}


def _retitle(a: dict, taken: set) -> None:
    art = (a.get("art") or "").strip() or "Feast"
    base = _TITLE.get(a.get("type"), "{A} Page").replace("{A}", art.title())
    for t in (base, f"{base} Practice", f"{base} Challenge", f"{base} Warm-Up", f"Fun {base}"):
        if CO.norm_title(t) not in taken:
            break
    a["title"] = t; a["skill"] = describe(a.get("type"))
    taken.add(CO.norm_title(t))


def repair(bp: dict, band: str, pages: int, term: str = "") -> list[str]:
    """Fix what a planner gets wrong, without another model call. Returns a note per change.

    A second model round was tried and made plans worse (it moved titles onto other page types and
    filled one plan with seven pattern pages). These rules are mechanical: too many of one type become
    unused allowed types of the same subject; a title that does not describe its page is rebuilt from
    the page type; a catalogue title repeat gets a new title."""
    ok = allowed_types(band, term); notes = []
    acts = bp.get("activities") or []
    taken = {CO.norm_title(x) for x in _own(band)[0]}
    mode = _subject_mode(term)
    # 1. at most 2 of a type, and enough distinct types
    need = want_distinct(pages, band, term)
    for _ in range(len(acts)):
        counts = {}
        for a in acts:
            counts[a["type"]] = counts.get(a["type"], 0) + 1
        over = [t for t, c in counts.items() if c > 2]
        if not over and len(counts) >= need:
            break
        t = over[0] if over else max(counts, key=counts.get)
        if counts[t] < 2:
            break
        a = [x for x in acts if x["type"] == t][-1]
        kind = a.get("kind") or ""
        if mode == "ela" and kind == "math":
            kind = "literacy"
        elif mode == "math" and kind != "math":
            kind = "math"
        free = [x for x in _KIND_PREF.get(kind, ()) if x in ok and x not in counts] + [x for x in ok if x not in counts]
        if not free and over:
            free = (
                [x for x in _KIND_PREF.get(kind, ()) if x in ok and counts.get(x, 0) < 2]
                + [x for x in ok if counts.get(x, 0) < 2]
            )
        if not free:
            break
        notes.append(f"'{a.get('title')}' was a {counts[t]}th {t} page, planned as {free[0]}")
        a["type"] = free[0]; a["title"] = ""
    # 1c. cap excessive tracing pages unless the search term asks for tracing/handwriting
    tcap = max_tracing(band, pages, term)
    if tcap is not None:
        while sum(1 for a in acts if a.get("type") in TRACING_TYPES) > tcap:
            counts = {}
            for a in acts:
                counts[a["type"]] = counts.get(a["type"], 0) + 1
            a = [x for x in acts if x.get("type") in TRACING_TYPES][-1]
            old_t = a["type"]
            kind = a.get("kind") or ""
            if mode == "ela" and kind == "math":
                kind = "writing" if old_t in MQA.WRITING_TYPES else "literacy"
            elif mode == "math" and kind != "math":
                kind = "math"
            non_trace = [x for x in ok if x not in TRACING_TYPES]
            pref_list = []
            if _WRITING_TERM_RX.search(term) and old_t in MQA.WRITING_TYPES:
                pref_list += [x for x in non_trace if x in MQA.WRITING_TYPES]
            pref_list += [x for x in _KIND_PREF.get(kind, ()) if x in non_trace]
            pref_list += non_trace
            seen_c = set()
            ordered = [x for x in pref_list if not (x in seen_c or seen_c.add(x))]
            cand = [x for x in ordered if counts.get(x, 0) == 0] or [x for x in ordered if counts.get(x, 0) < VY.MAX_PER_MECHANIC]
            if not cand:
                break
            notes.append(f"'{a.get('title')}' exceeded tracing cap ({old_t}), planned as {cand[0]}")
            a["type"] = cand[0]; a["title"] = ""
    # 1b. strip off-subject kinds/titles on single-subject orders before retitling
    if mode == "ela":
        for a in acts:
            if a.get("kind") == "math" or MQA._is_math(a):
                t = a.get("type") or ""
                a["kind"] = "writing" if t in MQA.WRITING_TYPES else ("literacy" if t in _LIT else "readiness")
                if MQA._is_math(a):
                    a["title"] = ""
                    a["skill"] = ""
    elif mode == "math":
        for a in acts:
            if MQA._is_ela(a) and not MQA._is_math(a):
                a["kind"] = "math"
                a["title"] = ""
                a["skill"] = ""
    # 2. titles that describe the page and are new to the catalogue
    mine = set()
    for a in acts:
        bad = not a.get("title") or title_fits(a) or CO.norm_title(a["title"]) in taken | mine
        if bad:
            old = a.get("title")
            _retitle(a, taken | mine)
            if old:
                notes.append(f"'{old}' did not fit {a['type']} or was already used, retitled '{a['title']}'")
        mine.add(CO.norm_title(a["title"]))
    # 3. no picture on more than two pages
    arts = [a.get("art") for a in acts]
    pool = [x for x in bp.get("theme_art") or [] if x]
    for i, a in enumerate(acts):
        if a.get("art") and arts.count(a["art"]) > 2:
            spare = [x for x in pool if arts.count(x) < 2]
            if spare:
                arts[i] = spare[0]
                notes.append(f"'{a['title']}' picture {a['art']} -> {spare[0]} (picture on too many pages)")
                a["art"] = spare[0]
    return notes


def _overlap(bps: list[dict]) -> list[str]:
    out = []
    for i in range(len(bps)):
        for j in range(i + 1, len(bps)):
            a = {x.get("type") for x in bps[i].get("activities") or []}
            b = {x.get("type") for x in bps[j].get("activities") or []}
            if len(a & b) > 3:
                out.append(f"blueprints {bps[i].get('key')} and {bps[j].get('key')} share {len(a & b)} page types "
                           f"({', '.join(sorted(a & b))}); at most 3")
    return out


def _ask(prompt: str, ask=None) -> dict:
    if ask is None:
        from .planning import ask
    raw = ""
    for _ in range(2):
        raw = ask(prompt) or ""
        if raw.strip():
            break
    if not raw.strip():
        raise RuntimeError("the planner returned nothing")
    return GR._json(raw)


def generate(term: str, grade: str, pages: int = 12, notes: str = "", refresh: bool = False,
             ask=None, fetch=None) -> dict:
    """Three checked blueprints for one order. `ask` / `fetch` are injectable for tests."""
    pages = max(4, min(30, int(pages or 12)))
    band = band_of(grade)
    try:
        market = CP.scan(term, grade, refresh=refresh, fetch=fetch)
        market_txt = CP.brief(market)
    except Exception as e:                      # blocked or offline: plan without it, and say so
        market = {"error": str(e)}
        market_txt = f"(competitor scan unavailable: {e}; plan from the term alone)"
    titles, pairs = _own(band)
    types = allowed_types(band, term)
    prompt = PROMPT.format(term=term, grade=grade, pages=pages, notes=notes or "none", market=market_txt,
                           own_titles="; ".join(titles[:150]) or "none",
                           own_pairs=", ".join(pairs[:120]) or "none",
                           anchor=GR.ANCHORS.get(GR._grade_key({"grade": grade}), ""),
                           types="\n".join(f"- {t}: {describe(t)}" for t in types),
                           distinct=want_distinct(pages, band, term))
    out = _ask(prompt, ask)
    bps = [b for b in (out.get("blueprints") or []) if isinstance(b, dict)][:3]
    # strongest first so plan A is always the variant with the best chance to compete (owner rule)
    def _score(b):
        try:
            return float(b.get("competitiveness") or 0)
        except (TypeError, ValueError):
            return 0.0
    bps.sort(key=lambda b: -_score(b))
    if len(bps) < 3:
        # the only thing a model round is good for: missing blueprints
        try:
            out2 = _ask(REPAIR.format(problems=f"- return THREE blueprints, you returned {len(bps)}",
                                      previous=json.dumps({"blueprints": bps})), ask)
            bps2 = [b for b in (out2.get("blueprints") or []) if isinstance(b, dict)][:3]
            if len(bps2) > len(bps):
                bps = bps2
        except Exception:
            pass
    fixed = {}
    probs = {}
    for idx, b in enumerate(bps):
        tag = f"_idx_{idx}"
        b["_tmp_id"] = tag
        fixed[tag] = fix_types(b, band, term) + repair(b, band, pages, term)
        probs[tag] = validate(b, term, grade, pages)
    # an invalid plan cannot compete: passing plans rank first, then by competitive score,
    # so A is always the strongest plan that would actually build (owner rule)
    bps.sort(key=lambda b: (1 if probs.get(b.get("_tmp_id")) else 0, -_score(b)))
    shared = _overlap(bps)
    for i, b in enumerate(bps):
        tag = b.pop("_tmp_id", None)
        b["retyped"] = fixed.get(tag) or []
        b["problems"] = probs[tag] if tag in probs else validate(b, term, grade, pages)
        b["key"] = "ABC"[i]
        b["ok"] = not b["problems"]
        b["types"] = sorted({a.get("type") for a in b.get("activities") or []})
    return {"term": term, "grade": grade, "pages": pages, "notes": notes,
            "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
            "market": {k: market.get(k) for k in ("query", "total", "fetched_at", "error") if k in market}
                      | {"summary": market.get("summary"),
                         "top": [{k: p.get(k) for k in ("title", "price", "reviews", "url", "skills",
                                                      "formats", "subjects", "tag_names")}
                                 for p in (market.get("products") or [])[:8]]},
            "blueprints": bps, "overlap": shared}


def as_brief(bp: dict, gen: dict) -> str:
    """The chosen blueprint as the plan text the build agent receives."""
    lines = [f"APPROVED BLUEPRINT {bp.get('key')} - {bp.get('name')}",
             f"Focus: {bp.get('focus')}", f"Why it wins: {bp.get('why_it_wins')}",
             f"Theme pictures: {', '.join(bp.get('theme_art') or [])}", "Activities, in this order:"]
    for i, a in enumerate(bp.get("activities") or [], 1):
        lines.append(f"{i}. {a.get('type')} | \"{a.get('title')}\" | {a.get('skill')} | {a.get('kind')} | "
                     f"{a.get('standard')} | art: {a.get('art')} | {a.get('why_this_level')}")
    s = ((gen.get("market") or {}).get("summary") or {})
    if s:
        lines.append(f"Market: median ${s.get('median_price')}, ~{s.get('median_pages')} pages; crowded: "
                     f"{', '.join(s.get('crowded') or []) or '-'}; gaps: {', '.join(s.get('gaps') or []) or '-'}.")
    return "\n".join(lines)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="tools/ow blueprints")
    ap.add_argument("term"); ap.add_argument("--grade", default="K"); ap.add_argument("--pages", type=int, default=12)
    ap.add_argument("--notes", default=""); ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    g = generate(a.term, a.grade, a.pages, a.notes, a.refresh)
    if a.json:
        print(json.dumps(g, indent=1, ensure_ascii=False)); return 0
    for b in g["blueprints"]:
        print("=" * 70); print(as_brief(b, g))
        print("checks:", "OK" if b["ok"] else "; ".join(b["problems"]))
    if g["overlap"]:
        print("overlap:", g["overlap"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
