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

import copy
import datetime
import json
import os
import math
import re
import sys
from pathlib import Path

from . import competitors as CP, corpus as CO, grade as GR, gradeband as GB, mqa as MQA, packet as PK, variety as VY

# Every planning rule (page types per grade, caps, subjects, aliases, fallback titles) lives in rulebook.py. The
# names below stay importable from here for the server, the niche board, msplan, the layout sweep and the tests.
from . import rulebook as RB  # noqa: E402
from .rulebook import (  # noqa: E402,F401
    BAND_TYPES, PUZZLE_TYPES, _PUZZLE_CANON, _PUZZLE_TERM_RX, puzzle_key, is_puzzle, max_puzzles,
    _DESC, describe, _LIT, _MATH, _LIT_RX, _MATH_RX, _FAMILY,
    _ELA_EXCLUDED, _MATH_EXCLUDED, TRACING_TYPES, _TRACING_TERM_RX, _WRITING_TERM_RX, max_tracing,
    _subject_mode, allowed_types, want_distinct, ALIASES, _KIND_PREF, _TITLE)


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
- puzzles (maze, word_search, color_by_code, dot_to_dot, sudoku, crossword, word_scramble, secret_code,
  hidden_picture, spot_the_difference, logic_grid) are at most {puzzle_cap} pages of this packet, and two pages of
  the same puzzle type never sit next to each other; a packet is a skills packet, not a puzzle book, unless the
  search term asks for puzzles;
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
                   "why_this_level": "...", "art": "..."}}]}}, ...]}}"""

REPAIR = """Some blueprints break the packet rules. Fix ONLY the listed problems, keep everything else,
and return the full JSON for all three blueprints in the same shape.

Problems:
{problems}

Your previous JSON:
{previous}"""



def unsupported_subject(term: str, notes: str = "") -> str:
    """The subject a term asks for that no page type teaches (social studies), else "".
    Step 3: science is supported (PreK-2nd science page types). 'science of reading' is reading, not science.
    A term that also names math or ELA keeps that subject."""
    t = f"{term or ''} {notes or ''}".lower()
    t = re.sub(r"science of reading|reading science", " reading ", t)
    hit = re.search(r"\b(science|scientific|stem|biology|life cycles?|habitats?|animals? habitats?|"
                    r"social studies|community helpers|geography|civics)\b", t)
    if not hit:
        return ""
    if re.search(MQA.ELA_WORDS_RX + "|" + MQA.MATH_WORDS_RX, str(term or ""), re.I):
        return ""
    word = hit.group(1)
    if word in ("social studies", "community helpers", "geography", "civics"):
        return "social studies"
    return ""                                   # Step 3: science has its own page types


def science_subject(term: str, notes: str = "") -> bool:
    """True when the order asks for science (and not also math or ELA)."""
    t = f"{term or ''} {notes or ''}".lower()
    t = re.sub(r"science of reading|reading science", " reading ", t)
    if not re.search(r"\b(science|scientific|stem|biology|life cycles?|habitats?|five senses|senses|weather|plants?|sink or float|living (and|or) nonliving|nonliving)\b", t):
        return False
    if re.search(MQA.ELA_WORDS_RX + "|" + MQA.MATH_WORDS_RX, str(term or ""), re.I):
        return False
    return True


def clean_picture_titles(bp: dict) -> None:
    """No raw picture keys in titles: 'Tree_Pine Picture Graph' -> 'Tree Picture Graph', 'Add the Walruss' -> 'Add the Walruses'."""
    from . import mstheme as TH
    def fix(text: str) -> str:
        t = str(text or "")
        def rep(m):
            key = m.group(0).lower()
            name = TH.NAMES.get(key) or key.replace("_", " ")
            return name[:1].upper() + name[1:] if m.group(0)[:1].isupper() else name
        t = re.sub(r"\b[A-Za-z0-9]+(?:_[A-Za-z0-9]+)+\b", rep, t)
        t = re.sub(r"\b([Ww])alruss\b", lambda m: m.group(1) + "alruses", t)
        t = re.sub(r"\b([A-Za-z]*[^aeiou\sA-Z])ss\b", lambda m: m.group(1) + "ses" if m.group(1).lower().endswith(("rus", "bus")) else m.group(0), t)
        t = re.sub(r"\bCvc\s+(bed|hat|hatpic)s?\b", lambda m: m.group(1).replace("hatpic", "hat").capitalize() + ("s" if m.group(0).lower().endswith("s") and not m.group(0).lower().endswith("ss") else ""), t, flags=re.I)
        t = re.sub(r"\b([A-Za-z]+[^s\s])s\b", lambda m: m.group(1) + "es" if m.group(1).lower().endswith(("sh", "ch", "x", "ss")) else m.group(0), t)
        return t
    if bp.get("name"):
        bp["name"] = fix(bp["name"])
    for a in bp.get("activities") or []:
        if a.get("title"):
            a["title"] = fix(a["title"])

def band_of(grade: str) -> str:
    b = CO.norm_band([grade])
    return next(iter(b)) if b else "k"




def title_fits(a: dict) -> str:
    """'' when the planned title and skill describe what the page type does, else the reason."""
    t = a.get("type") or ""; txt = f"{a.get('title') or ''} {a.get('skill') or ''}"
    low = (a.get("title") or "").lower()          # page-family words are judged on the title only
    if t not in _LIT and _LIT_RX.search(txt) and t not in RB.LIT_CHECK_EXEMPT:
        return f"'{a.get('title')}' promises {_LIT_RX.search(txt).group(0)} work but {t} is not a reading or letter page"
    if t in _LIT and _MATH_RX.search(txt) and t not in RB.MATH_CHECK_EXEMPT:
        return f"'{a.get('title')}' promises {_MATH_RX.search(txt).group(0)} work but {t} is a literacy page"
    for key, fam in _FAMILY.items():
        if re.search(r"\b" + re.escape(key), low) and t not in fam:
            return f"'{a.get('title')}' says '{key}' but {t} is " + describe(t)
    from . import task_contract as TC
    return TC.title_conflict(a)




def _fits_mix(band, term, pages, types, claims):
    """Solve simultaneous subject quotas, distinctness, puzzle and tracing caps by type group."""
    from collections import Counter
    from functools import lru_cache
    mode = _primary_mode({}, term)
    groups = Counter()
    for t in types:
        a = _probe(t)
        if mode and _off_subject(a, mode):
            continue
        groups[tuple(bool(f(a)) for _, f, _ in claims), is_puzzle(t), t in TRACING_TYPES] += 1
    choices = sorted(groups.items(), key=lambda x: -sum(x[0][0]))
    # Reject impossible shares before exploring combinations (including mixed subjects).
    capacities = [sum(n * RB.MAX_PER_TYPE for (hits, _, _), n in choices if hits[j])
                  for j in range(len(claims))]
    minimum = tuple(math.ceil(pages * share) for _, _, share in claims)
    if any(req > cap for req,cap in zip(minimum,capacities)):
        return False
    distinct = want_distinct(pages, band, term)
    trace = max_tracing(band, pages, term)

    @lru_cache(None)
    def fits(i, left, unique, puzzles, traces, needs):
        if not left:
            return not unique and not any(needs)
        if i == len(choices) or unique > left or max(needs, default=0) > left:
            return False
        available = choices[i:]
        if sum(n for _, n in available)*RB.MAX_PER_TYPE < left:
            return False
        for j, req in enumerate(needs):
            if req and sum(n*RB.MAX_PER_TYPE for (hits, _, _), n in available if hits[j]) < req:
                return False
        (hits, puzzle, tracing), n = choices[i]
        cap = min(left, n*RB.MAX_PER_TYPE, puzzles if puzzle else left, traces if tracing else left)
        for take in range(cap, -1, -1):
            remaining = tuple(max(0, req-take*hit) for req, hit in zip(needs,hits))
            if fits(i+1, left-take, max(0,unique-min(n,take)), puzzles-take*puzzle,
                    traces-take*tracing, remaining):
                return True
        return False
    return fits(0, pages, distinct, max_puzzles(pages, term), pages if trace is None else trace, minimum)


def capacity_for(term: str, grades, pages: int) -> dict:
    """Estimate maximum activity pages supported by current renderers for (term, grades)."""
    t = str(term or "").strip()
    glist = list(grades) if isinstance(grades, (list, tuple, set)) else [grades]
    _uns = unsupported_subject(t)
    if _uns:
        return {"ok": False, "pages": p_req if (p_req := max(1, int(pages or 1))) else 1, "suggested_pages": None,
                "unsupported_subject": _uns,
                "warning": f"'{t}' asks for {_uns}, but this builder has no {_uns} page types (only math, literacy, writing and readiness). "
                            f"Change the order to a math or literacy topic for this grade."}
    bands = sorted(CO.norm_band(glist)) or ["k"]
    p_req = max(1, int(pages or 1))
    is_writing = bool(_WRITING_TERM_RX.search(t))
    w_needed = math.ceil(p_req * RB.WRITING_MIN_SHARE) if is_writing else 0

    claims = _claims([t])
    best = None
    common = set(range(RB.PAGES_MIN, min(RB.PAGES_MAX, p_req)+1))
    for b in bands:
        avail = allowed_types(b, t)
        total_cap = len(avail) * RB.MAX_PER_TYPE
        w_types = [x for x in avail if x in MQA.WRITING_TYPES] if is_writing else []
        w_cap = len(w_types) * RB.MAX_PER_TYPE if is_writing else None
        max_p = min(total_cap, w_cap * RB.WRITING_PAGE_FACTOR) if is_writing else total_cap
        # Keep the historical writing ceiling, but never search beyond the order limit otherwise.
        max_p = min(max_p, max(RB.PAGES_MAX, (w_cap or 0) * RB.WRITING_PAGE_FACTOR))
        # A size may fail even below the ceiling (rounding multiple subject shares).
        def feasible(size):
            return _fits_mix(b, t, size, avail, claims)
        max_p = next((size for size in range(max_p, RB.PAGES_MIN-1, -1)
                      if feasible(size)), 0)
        supported = RB.PAGES_MIN <= p_req <= min(max_p, RB.PAGES_MAX) and feasible(p_req)
        if not supported or len(bands)>1:
            common = {size for size in common if size <= max_p and feasible(size)}
        cand = {
            "supported": supported,
            "band": b,
            "available_types": len(avail),
            "total_capacity": total_cap,
            "is_writing": is_writing,
            "writing_types": len(w_types),
            "writing_capacity": w_cap,
            "writing_needed": w_needed,
            "max_pages": max_p,
        }
        if best is None or (supported, max_p) < (best["supported"], best["max_pages"]):
            best = cand

    max_pages = best["max_pages"]
    ok = best["supported"]
    warning = ""
    if not ok:
        if is_writing and best["writing_capacity"] * RB.WRITING_PAGE_FACTOR < p_req:
            warning = (
                f"\"{t}\" ({best['band'].upper()}) has {best['writing_types']} writing activity types "
                f"(max {best['writing_capacity']} writing pages at {RB.MAX_PER_TYPE}/type; a {p_req}-page writing packet needs "
                f"{w_needed}). Max feasible size is {max_pages} pages."
            )
        else:
            reason = ', '.join(lab for lab, _, _ in claims) or 'activity variety'
            warning = (f"{t} ({best['band'].upper()}): {p_req} pages cannot meet {reason} and grade limits. "
                       + (f"Maximum {min(max_pages, RB.PAGES_MAX)} pages; minimum {RB.PAGES_MIN}." if max_pages else
                          "No supported packet size. Change the grade or subject."))
    return {
        **best,
        "ok": ok,
        "pages": p_req,
        "suggested_pages": max(common, default=0),
        "warning": warning,
    }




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
    dots = GB.BANDS.get(band_of(grade), {}).get("dots")
    for a in bp.get("activities") or []:
        params = {"items": [{"art": a.get("art") or ""}]}
        if a.get("type") == "dot_to_dot" and a.get("art") and dots:
            params |= {"picture": a.get("art"), "max_num": dots}
        acts.append({k: a.get(k) for k in ("type", "title", "skill", "kind", "standard", "why_this_level")}
                    | {"params": params})
    slug = re.sub(r"[^a-z0-9]+", "-", f"bp {bp.get('key', '')} {term} {grade}".lower()).strip("-")
    return {"slug": slug, "term": term, "grade": grade, "grades": [grade], "title": bp.get("name") or term,
            "activity_pages": pages, "activities": acts}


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
    ptypes = [a.get("type") for a in acts]
    n_puz = sum(1 for t in ptypes if is_puzzle(t))
    pcap = max_puzzles(len(acts) or pages, term)
    if n_puz > pcap:
        errs.append(f"uses {n_puz} puzzle pages (max {pcap}, about a quarter of the packet)")
    for i in range(1, len(ptypes)):
        if is_puzzle(ptypes[i]) and is_puzzle(ptypes[i - 1]) and puzzle_key(ptypes[i]) == puzzle_key(ptypes[i - 1]):
            errs.append(f"activities {i} and {i + 1} are both {puzzle_key(ptypes[i])}: the same puzzle type back to back")
    tcap = max_tracing(band, pages, term)
    if tcap is not None:
        n_trace = sum(1 for a in acts if a.get("type") in TRACING_TYPES)
        if n_trace > tcap:
            errs.append(f"uses {n_trace} tracing pages (max {tcap} unless the term asks for tracing or handwriting)")
    arts = [a.get("art") for a in bp.get("activities") or [] if a.get("art")]
    over = sorted({x for x in arts if arts.count(x) > RB.MAX_PICTURE_PAGES})
    if over:
        errs.append(f"pictures on more than {RB.MAX_PICTURE_PAGES} pages: {', '.join(over)}")
    # a plan has no clock times yet (the build writes them), so the five-minute rule is the build's check, not the plan's
    errs += [e for e in GR.check_bands(c) if "only reads hours/half hours" not in e]
    from . import curriculum as CU
    errs += [f"curriculum {e}" for e in CU.grade_errors(dict(c, activities=[
        dict(x, **({"skill_code": y["skill_code"]} if y.get("skill_code") else {}))
        for x, y in zip(acts, bp.get("activities") or [])]))]
    errs += GR.check_limits(c)
    errs += MQA.title_rule(c, [term, bp.get("name") or ""])
    v = VY.audit(c, VY.peers(Path("/nonexistent") / c["slug"], c))
    errs += v.get("errors") or []
    errs += CO.check(c).get("errors") or []
    seen = set(); return [e for e in errs if not (e in seen or seen.add(e))]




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




def _retitle(a: dict, taken: set) -> None:
    art = (a.get("art") or "").strip() or "Feast"
    base = _TITLE.get(a.get("type"), "{A} Page").replace("{A}", art.title())
    for t in (base, f"{base} Practice", f"{base} Challenge", f"{base} Warm-Up", f"Fun {base}"):
        if CO.norm_title(t) not in taken:
            break
    a["title"] = t; a["skill"] = describe(a.get("type"))
    taken.add(CO.norm_title(t))


def balance_puzzles(acts: list[dict], ok: list[str], term: str = "") -> list[str]:
    """Keep a blueprint from turning into a puzzle book. Mechanical, no model call.

    1. More puzzle pages than max_puzzles: the extra puzzle pages (last first) become allowed non-puzzle types the
       packet does not use yet.
    2. Two neighbouring pages of the same puzzle type: swap the second with a later page so the order separates them;
       if no swap works, the second becomes an allowed non-puzzle type.
    Pages that change type lose their title; the retitle step gives them one that fits."""
    notes = []
    if not acts:
        return notes
    non_puzzle_ok = [x for x in ok if not is_puzzle(x)]

    def retype(i: int, why: str) -> bool:
        used = {a.get("type") for a in acts}
        cand = [x for x in non_puzzle_ok if x not in used] or \
               [x for x in non_puzzle_ok if sum(1 for a in acts if a.get("type") == x) < RB.MAX_PER_TYPE]
        if not cand:
            return False
        old = acts[i].get("type")
        acts[i]["type"] = cand[0]; acts[i]["title"] = ""
        notes.append(f"page {i + 1} '{old}' {why}, planned as {cand[0]}")
        return True

    cap = max_puzzles(len(acts), term)
    guard = 0
    while sum(1 for a in acts if is_puzzle(a.get("type"))) > cap and guard < len(acts):
        guard += 1
        idx = [i for i, a in enumerate(acts) if is_puzzle(a.get("type"))][-1]
        if not retype(idx, f"exceeded the puzzle cap ({cap} of {len(acts)} pages)"):
            break

    def clash(seq, i):
        return i + 1 < len(seq) and is_puzzle(seq[i].get("type")) \
            and is_puzzle(seq[i + 1].get("type")) and puzzle_key(seq[i].get("type")) == puzzle_key(seq[i + 1].get("type"))

    for i in range(len(acts) - 1):
        if not clash(acts, i):
            continue
        j = i + 1
        swapped = False
        for k in list(range(j + 1, len(acts))) + list(range(0, i)):
            trial = list(acts)
            trial[j], trial[k] = trial[k], trial[j]
            if not any(clash(trial, m) for m in range(len(trial) - 1)):
                acts[j], acts[k] = acts[k], acts[j]
                notes.append(f"page {j + 1} and page {k + 1} swapped: the same puzzle type was back to back")
                swapped = True
                break
        if not swapped:
            retype(j, "was the same puzzle type back to back")
    return notes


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
        over = [t for t, c in counts.items() if c > RB.MAX_PER_TYPE]
        if not over and len(counts) >= need:
            break
        t = over[0] if over else max(counts, key=counts.get)
        if counts[t] < RB.MAX_PER_TYPE:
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
                [x for x in _KIND_PREF.get(kind, ()) if x in ok and counts.get(x, 0) < RB.MAX_PER_TYPE]
                + [x for x in ok if counts.get(x, 0) < RB.MAX_PER_TYPE]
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
            cand = [x for x in ordered if counts.get(x, 0) == 0] or [x for x in ordered if counts.get(x, 0) < RB.MAX_PER_TYPE]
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
    # 1d. puzzle balance: at most about a quarter of the pages are puzzles; never the same puzzle back to back
    notes += balance_puzzles(acts, ok, term)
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
        if a.get("art") and arts.count(a["art"]) > RB.MAX_PICTURE_PAGES:
            spare = [x for x in pool if arts.count(x) < RB.MAX_PICTURE_PAGES]
            if spare:
                arts[i] = spare[0]
                notes.append(f"'{a['title']}' picture {a['art']} -> {spare[0]} (picture on too many pages)")
                a["art"] = spare[0]
    return notes


# ---------------------------------------------------------------- settle: repair until validate passes (phase 2a)
# repair() fixes what the planner gets wrong in general; settle() then reads the plan the way validate does and fixes
# each remaining problem class directly, so a plan offered to the seller passes the same checks the build runs.
# Mechanical, no model call. Anything it cannot fix stays in validate's problems, never hidden.

def kind_of(t: str) -> str:
    if t in getattr(RB, "SCIENCE_TYPES", ()):
        return "science"
    c = RB.packet_class(t)
    return {"writing": "writing", "reading": "reading", "syllable": "literacy", "math": "math"}.get(c) or (
        "literacy" if t in _LIT else "readiness")


def _fresh(a: dict, t: str, acts: list[dict]) -> None:
    """Retype one page: new type, its own kind, and a standard borrowed from a page of the same subject."""
    a["type"] = t; a["kind"] = kind_of(t); a["title"] = ""
    _retitle(a, set())                     # a title right away, so the claim checks read what the page will say
    same = [x.get("standard") for x in acts if x is not a and x.get("type") != t and kind_of(x.get("type") or "") == a["kind"]
            and x.get("standard")]
    if same:
        a["standard"] = same[0]


def _fam(lab: str) -> str:
    return "math" if lab == "math pages" else "ela" if lab in ("writing pages", "reading & comprehension pages",
                                                             "ELA / literacy pages") else lab


def _claims(texts: list[str]):
    """The packet-title rule's claims for these texts, with the share each needs (mqa.title_rule). texts[0] is the
    search term; a later text (the blueprint name) only adds claims of a subject the term already promises, or any when
    the term promises none: a name that promises another subject is the name's error, left for validate to report."""
    out = []
    term_fams = None
    for txt in [x for x in texts if x]:
        hits = [(lab, f) for rx, lab, f in MQA.CLAIMS if re.search(rx, txt, re.I)]
        fams = {("math" if lab == "math pages" else "ela" if lab in ("writing pages", "reading & comprehension pages",
                 "ELA / literacy pages") else lab) for lab, _ in hits}
        need = 0.5 if len(fams) <= 1 else 0.3
        if term_fams is None:
            term_fams = fams
        elif term_fams and not fams <= term_fams:
            continue
        out += [(lab, f, need) for lab, f in hits]
    return out


def _probe(t: str, art: str = "") -> dict:
    a = {"type": t, "art": art or "drum"}
    _retitle(a, set()); a["kind"] = kind_of(t)
    return a


def _primary_mode(bp: dict, term: str) -> str:
    primary = " ".join(x for x in [bp.get("name") or "", term or "", term or "", bp.get("name") or ""] if x)
    e = bool(re.search(MQA.ELA_WORDS_RX, primary, re.I)); m = bool(re.search(MQA.MATH_WORDS_RX, primary, re.I))
    return "ela" if e and not m else ("math" if m and not e else "")


def _off_subject(a: dict, mode: str) -> bool:
    if mode == "ela":
        return MQA._is_math(a)
    if mode == "math":
        return MQA._is_ela(a) and not MQA._is_math(a)
    return False


def settle(bp: dict, term: str, grade: str, pages: int, rounds: int = 6) -> list[str]:
    band = band_of(grade)
    acts = bp.setdefault("activities", [])
    notes: list[str] = []
    ok = allowed_types(band, term)
    pool = [x for x in bp.get("theme_art") or [] if x]
    taken_cat = {CO.norm_title(x) for x in _own(band)[0]}
    dots = GB.dot_pictures(band) if band == "prek" else []
    try:                                             # the theme's own picture set (clipart that already exists)
        from . import mstheme as TH
        theme_pics = list(TH.PICTURES.get(TH.detect(term, bp.get("name") or ""), []) or [])
    except Exception:  # noqa: BLE001
        theme_pics = []
    for _ in range(rounds):
        before = json.dumps(acts, sort_keys=True)
        mode = _primary_mode(bp, term)
        okm = [x for x in ok if not (mode == "ela" and _off_subject(_probe(x), "ela"))
               and not (mode == "math" and _off_subject(_probe(x), "math"))] or ok
        tcap = max_tracing(band, pages, term); pcap = max_puzzles(pages, term)

        def counts():
            c = {}
            for x in acts:
                c[x.get("type")] = c.get(x.get("type"), 0) + 1
            return c

        def candidates(pred=None, exclude=()):
            c = counts()
            n_tr = sum(1 for x in acts if x.get("type") in TRACING_TYPES)
            n_pz = sum(1 for x in acts if is_puzzle(x.get("type")))
            out = []
            for x in okm:
                if x in exclude or c.get(x, 0) >= RB.MAX_PER_TYPE:
                    continue
                if x in TRACING_TYPES and tcap is not None and n_tr >= tcap:
                    continue
                if is_puzzle(x) and n_pz >= pcap:
                    continue
                if pred and not pred(_probe(x)):
                    continue
                out.append(x)
            return sorted(out, key=lambda x: (c.get(x, 0), is_puzzle(x), x in TRACING_TYPES))   # unused types first

        # 1. exactly the planned page count
        while len(acts) > pages:
            c = counts(); idx = max(range(len(acts)), key=lambda i: (c.get(acts[i].get("type"), 0), i))
            notes.append(f"page {idx + 1} '{acts[idx].get('title')}' dropped: the plan had {len(acts)} pages for {pages}")
            acts.pop(idx)
        while len(acts) < pages:
            cand = candidates()
            if not cand:
                break
            a = {"type": cand[0], "art": (pool[len(acts) % len(pool)] if pool else ""),
                 "why_this_level": (acts[0].get("why_this_level") if acts else "") or f"on-grade practice for {grade}",
                 "standard": acts[0].get("standard") if acts else ""}
            _fresh(a, cand[0], acts); acts.append(a)
            notes.append(f"page {len(acts)} added as {cand[0]}: the plan had too few pages")
        # 2. single-subject packets: no off-subject pages
        if mode:
            for i, a in enumerate(acts):
                if not _off_subject(a, mode):
                    continue
                probe = _probe(a.get("type") or "", a.get("art") or "")
                if not _off_subject(probe, mode) and a.get("type") in okm:   # the title / kind was the problem
                    a["kind"] = kind_of(a["type"]); a["title"] = ""
                    notes.append(f"page {i + 1}: retitled to stay on the {mode} subject")
                    continue
                cand = candidates(lambda p: not _off_subject(p, mode))
                if cand:
                    notes.append(f"page {i + 1} '{a.get('title')}' ({a.get('type')}) is off-subject for a {mode} packet, planned as {cand[0]}")
                    _fresh(a, cand[0], acts)
        # 3. what the term and the name promise covers its share of the pages
        for lab, f, need in _claims([term, bp.get("name") or ""]):
            want = math.ceil(need * len(acts) - 1e-9)
            guard = 0
            while sum(1 for a in acts if f(a)) < want and guard < len(acts):
                guard += 1
                claims = _claims([term, bp.get("name") or ""])
                def spare(a):      # a page no claim needs
                    return not any(g(a) for _l, g, _n in claims)
                idxs = [i for i, a in enumerate(acts) if not f(a) and spare(a)] or \
                       [i for i, a in enumerate(acts) if not f(a)]
                cand = candidates(f)
                if not idxs or not cand:
                    break
                i = idxs[-1]
                notes.append(f"page {i + 1} '{acts[i].get('title')}' ({acts[i].get('type')}) planned as {cand[0]}: "
                             f"the packet promises {lab}")
                _fresh(acts[i], cand[0], acts)
        # 3b. tracing cap and distinct page types, without undoing a promise from step 3
        def keeps(a):
            need = [g for _l, g, _n in _claims([term, bp.get("name") or ""]) if g(a)]
            return lambda p: all(g(p) for g in need) and not (mode and _off_subject(p, mode))
        if tcap is not None:
            guard = 0
            while sum(1 for a in acts if a.get("type") in TRACING_TYPES) > tcap and guard < len(acts):
                guard += 1
                i = [k for k, a in enumerate(acts) if a.get("type") in TRACING_TYPES][-1]
                cand = [x for x in candidates(keeps(acts[i])) if x not in TRACING_TYPES] or \
                       [x for x in candidates() if x not in TRACING_TYPES]
                if not cand:
                    break
                notes.append(f"page {i + 1} '{acts[i].get('title')}' over the tracing cap, planned as {cand[0]}")
                _fresh(acts[i], cand[0], acts)
        need_d = want_distinct(pages, band, term)
        guard = 0
        while len(counts()) < need_d and guard < len(acts):
            guard += 1
            c = counts()
            twice = [k for k, a in enumerate(acts) if c.get(a.get("type"), 0) > 1]
            if not twice:
                break
            i = twice[-1]
            cand = [x for x in candidates(keeps(acts[i])) if c.get(x, 0) == 0] or [x for x in candidates() if c.get(x, 0) == 0]
            if not cand:
                break
            notes.append(f"page {i + 1} '{acts[i].get('title')}' repeats {acts[i].get('type')}, planned as {cand[0]} for variety")
            _fresh(acts[i], cand[0], acts)
        # 4. PreK dot-to-dot pictures the page can draw
        for i, a in enumerate(acts):
            if a.get("type") == "dot_to_dot" and dots and (a.get("art") or "") not in dots:
                a["art"] = dots[i % len(dots)]
                notes.append(f"page {i + 1} dot_to_dot picture -> {a['art']} (PreK dot pictures)")
        # 5. no picture on more than MAX_PICTURE_PAGES pages; at most MAX_TYPE_ART_REPEATS catalogue type+picture repeats
        c = _content(bp, term, grade, pages)
        shipped = {(r["type"], r["art"]) for r in CO.repeats(c) if r["why"] == "type+art"}
        n_ship = len(shipped)
        arts = [a.get("art") or "" for a in acts]
        spare_pool = pool + [x for x in arts if x and x not in pool] + [x for x in theme_pics if x not in pool and x not in arts]
        for i, a in enumerate(acts):
            over = a.get("art") and arts.count(a["art"]) > RB.MAX_PICTURE_PAGES
            rep = (a.get("type"), a.get("art")) in shipped and n_ship > CO.MAX_TYPE_ART_REPEATS
            if not (over or rep):
                continue
            alt = [x for x in spare_pool if arts.count(x) < RB.MAX_PICTURE_PAGES and (a.get("type"), x) not in shipped
                   and x != a.get("art") and not (a.get("type") == "dot_to_dot" and dots and x not in dots)]
            if alt:
                notes.append(f"page {i + 1} picture {a.get('art')} -> {alt[0]} "
                             + ("(picture on too many pages)" if over else "(type+picture already ships)"))
                if rep:
                    n_ship -= 1
                arts[i] = alt[0]; a["art"] = alt[0]
        # 6. titles that fit the page and are new (catalogue and this plan)
        mine = set()
        for i, a in enumerate(acts):
            nt = CO.norm_title(a.get("title") or "")
            if not a.get("title") or title_fits(a) or nt in taken_cat | mine:
                old = a.get("title")
                _retitle(a, taken_cat | mine)
                if title_fits(a):                         # the picture word clashes with the page family
                    keep = a.get("art"); a["art"] = ""
                    _retitle(a, taken_cat | mine); a["title"] = a["title"].replace("Feast ", "").strip()
                    a["art"] = keep
                if old and old != a["title"]:
                    notes.append(f"'{old}' did not fit {a['type']} or was already used, retitled '{a['title']}'")
            if not str(a.get("skill") or "").strip():
                a["skill"] = describe(a.get("type"))
            mine.add(CO.norm_title(a.get("title") or ""))
        # 7. the opening (first pages) is not the opening of a packet the catalogue already ships
        c = _content(bp, term, grade, pages)
        peer_open = [p["mechanics"][:VY.OPENING] for p in VY.peers(Path("/nonexistent") / c["slug"], c)]
        op = [a.get("type") for a in acts[:VY.OPENING]]
        if len(acts) > VY.OPENING and op in peer_open:
            for k in range(VY.OPENING, len(acts)):
                trial = [a.get("type") for a in acts]
                trial[VY.OPENING - 1], trial[k] = trial[k], trial[VY.OPENING - 1]
                clash = any(is_puzzle(trial[m]) and is_puzzle(trial[m + 1]) and puzzle_key(trial[m]) == puzzle_key(trial[m + 1])
                            for m in range(len(trial) - 1))
                if trial[:VY.OPENING] not in peer_open and not clash:
                    acts[VY.OPENING - 1], acts[k] = acts[k], acts[VY.OPENING - 1]
                    notes.append(f"page {VY.OPENING} and page {k + 1} swapped: the opening matched a packet already sold")
                    break
        if json.dumps(acts, sort_keys=True) == before:
            break
    from . import curriculum as CU
    notes += CU.fix_skill_codes({"grade": band, "activities": acts})
    return notes


def _overlap(bps: list[dict]) -> list[str]:
    out = []
    for i in range(len(bps)):
        for j in range(i + 1, len(bps)):
            a = {x.get("type") for x in bps[i].get("activities") or []}
            b = {x.get("type") for x in bps[j].get("activities") or []}
            if len(a & b) > RB.MAX_SHARED_TYPES:
                out.append(f"blueprints {bps[i].get('key')} and {bps[j].get('key')} share {len(a & b)} page types "
                           f"({', '.join(sorted(a & b))}); at most {RB.MAX_SHARED_TYPES}")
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
             ask=None, fetch=None, retry=False, store=None, store_id=None) -> dict:
    """Three checked blueprints for one order. `ask` / `fetch` are injectable for tests.
    `store_id` (the seller's user id) seeds the code planner so two stores get different plans for the same order."""
    from .common import use_store
    with use_store(store_id):
        g = _generate(term, grade, pages, notes, refresh, ask, fetch, retry, store)
        from . import task_contract as TC
        if isinstance(g, dict):
            g["task_style"] = "multisection" if TC.multisection() else "legacy"
        return g


def _generate(term: str, grade: str, pages: int = 12, notes: str = "", refresh: bool = False,
             ask=None, fetch=None, retry=False, store=None) -> dict:
    from . import themestore as _TS
    holiday = _TS.blocked(term, notes)
    if holiday:                                 # owner rule: no products for prohibited holidays (themestore.BLOCKLIST)
        raise ValueError(f"'{term}' is a prohibited holiday niche ({holiday}); no blueprint is made")
    pages = int(pages or 12)
    cap = capacity_for(term, [grade], pages)
    if not cap['ok']:
        raise ValueError(cap['warning'])
    band = band_of(grade)
    try:
        market = CP.scan(term, grade, refresh=refresh, fetch=fetch)
        market_txt = CP.brief(market)
    except Exception as e:                      # blocked or offline: plan without it, and say so
        market = {"error": str(e)}
        market_txt = f"(competitor scan unavailable: {e}; plan from the term alone)"
    titles, pairs = _own(band)
    types = allowed_types(band, term)
    def _score(b):
        try:
            return float(b.get("competitiveness") or 0)
        except (TypeError, ValueError):
            return 0.0
    planner = os.environ.get("OW_BLUEPRINT_PLANNER", "code").strip().lower() or "code"
    code_twins: dict = {}
    creative_error = ""
    if planner != "llm":
        # Phase 2b: code picks every page type, the order and the pictures from the rulebook; the model only writes
        # the words. OW_BLUEPRINT_PLANNER=llm switches back to the model-planned path below.
        from . import planner as PL
        bps = PL.skeletons(term, grade, pages, notes, retry=retry)
        code_twins = {b["key"]: copy.deepcopy(b) for b in bps}
        try:
            PL.merge_creative(bps, _ask(PL.creative_prompt(term, grade, notes, market_txt, titles, bps) + ("\nSecond attempt: emphasize direct target practice, distinct tasks and evidence from competing listings." if retry else ""), ask))
        except Exception as e:  # noqa: BLE001 - the code defaults stand
            creative_error = str(e)[:200]
    else:
        prompt = PROMPT.format(term=term, grade=grade, pages=pages, notes=notes or "none", market=market_txt,
                               own_titles="; ".join(titles[:150]) or "none",
                               own_pairs=", ".join(pairs[:120]) or "none",
                               anchor=GR.ANCHORS.get(GR._grade_key({"grade": grade}), ""),
                               types="\n".join(f"- {t}: {describe(t)}" for t in types),
                               distinct=want_distinct(pages, band, term), puzzle_cap=max_puzzles(pages, term))
        if retry:
            prompt += "\nSecond attempt: prioritize target skills, varied tasks and evidence from competitors."
        out = _ask(prompt, ask)
        bps = [b for b in (out.get("blueprints") or []) if isinstance(b, dict)][:RB.BLUEPRINTS_PER_ORDER]
        # strongest first so plan A is always the variant with the best chance to compete (owner rule)
        bps.sort(key=lambda b: -_score(b))
        if len(bps) < RB.BLUEPRINTS_PER_ORDER:
            # the only thing a model round is good for: missing blueprints
            try:
                out2 = _ask(REPAIR.format(problems=f"- return THREE blueprints, you returned {len(bps)}",
                                          previous=json.dumps({"blueprints": bps})), ask)
                bps2 = [b for b in (out2.get("blueprints") or []) if isinstance(b, dict)][:RB.BLUEPRINTS_PER_ORDER]
                if len(bps2) > len(bps):
                    bps = bps2
            except Exception:
                pass

    fixed = {}
    probs = {}
    for idx, b in enumerate(bps):
        tag = f"_idx_{idx}"
        b["_tmp_id"] = tag
        fixed[tag] = fix_types(b, band, term) + repair(b, band, pages, term) + settle(b, term, grade, pages)
        probs[tag] = validate(b, term, grade, pages)
        twin = code_twins.get(b.get("key"))
        if probs[tag] and twin is not None:
            # the model's words broke a check: the code plan's own words pass, keep the model's pitch only
            t_fixed = fix_types(twin, band, term) + repair(twin, band, pages, term) + settle(twin, term, grade, pages)
            t_probs = validate(twin, term, grade, pages)
            if not t_probs:
                for k in ("focus", "why_it_wins", "competitiveness"):
                    twin[k] = b.get(k, twin.get(k))
                twin["_tmp_id"] = tag; twin["creative"] = "code defaults (model words failed: " + probs[tag][0][:120] + ")"
                bps[idx] = b = twin
                fixed[tag] = t_fixed; probs[tag] = t_probs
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
    g = {"term": term, "grade": grade, "pages": pages, "notes": notes, "planner": planner,
            **({"creative_error": creative_error} if creative_error else {}),
            "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
            "market": {k: market.get(k) for k in ("query", "total", "fetched_at", "error") if k in market}
                      | {"summary": market.get("summary"),
                         "top": [{k: p.get(k) for k in ("title", "price", "reviews", "url", "skills",
                                                      "formats", "subjects", "tag_names")}
                                 for p in (market.get("products") or [])[:8]]},
            "blueprints": bps, "overlap": shared}
    try:
        # Cross-store uniqueness: re-order / vary each plan's activity mix deterministically by store id
        # BEFORE test render and before the seller sees or approves the plans.
        from .v2 import storemix as _SMX
        _SMX.differentiate_blueprints(g, store_id=None)
    except Exception as _smx_exc:  # noqa: BLE001 - variation must never break planning
        print("store activity-mix variation skipped:", repr(_smx_exc))
    test_render(g, store=store)
    for bp in g['blueprints'] + g.get('dropped', []):
        if (not bp.get('ok') or bp.get('problems') or
                (bp.get('render') or {}).get('state') in ('failed','error') or
                (g.get('render') or {}).get('state')=='error'):
            bp.pop('competitiveness', None)
            bp['ok'] = False
    for bp in g.get("blueprints") or []:
        clean_picture_titles(bp)
    for bp in g.get("dropped") or []:
        clean_picture_titles(bp)
    return classic_view(g)


def test_render(g: dict, store=None) -> None:
    """Phase 3: draw every page and key of each plan and run the build's checks before the seller sees it
    (testrender). Failing pages are swapped, failing plans dropped. OW_TEST_RENDER=0 turns it off; if the renderer
    itself cannot run, the plans are offered unrendered and g["render"] says why (the build still checks every page)."""
    from . import testrender as TR
    if not TR.enabled():
        g["render"] = {"state": "off"}
        return
    try:
        TR.run(g, store=store)
    except Exception as e:  # noqa: BLE001
        g["render"] = {"state": "error", "error": str(e)[:300]}
        TR.log("error", term=g.get("term"), grade=g.get("grade"), error=str(e)[:300])


def classic_view(g: dict) -> dict:
    """Keep planner validation data, not previews of a layout iTPT won't print."""
    out = dict(g)
    for key in ('blueprints', 'dropped'):
        if key in g:
            out[key] = [dict(b, activities=[{k: v for k, v in a.items() if k not in ('sections', 'thumb')}
                                           for a in b.get('activities') or []]) for b in g[key]]
            for b in out[key]:
                if any(a.get('type') in PK.MS_ONLY_TYPES for a in b['activities']):
                    b['ok'] = False
                    b['problems'] = [*(b.get('problems') or []), 'Replan: this cached plan includes an activity without a classic layout.']
    return out


def as_brief(bp: dict, gen: dict) -> str:
    """The chosen blueprint as the plan text the build agent receives."""
    lines = [f"APPROVED BLUEPRINT {bp.get('key')} - {bp.get('name')}",
             f"Focus: {bp.get('focus')}", f"Why it wins: {bp.get('why_it_wins')}",
             f"Theme pictures: {', '.join(bp.get('theme_art') or [])}", "Activities, in this order:"]
    from . import task_contract as TC
    ms = gen.get("task_style") == "multisection" if (gen or {}).get("task_style") else TC.multisection()
    for i, a in enumerate(bp.get("activities") or [], 1):
        task = TC.brief_task(a, ms)
        lines.append(f"{i}. {a.get('type')} | \"{a.get('title')}\" | {a.get('skill')} | {a.get('kind')} | "
                     f"{a.get('standard')} | art: {a.get('art')} | {a.get('why_this_level')}" + (f" | {task}" if task else ""))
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
