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
import re
import sys
from pathlib import Path

from . import competitors as CP, corpus as CO, grade as GR, packet as PK, variety as VY

# Page types a blueprint may use per grade band. PreK is limited to answers a 4-year-old gives by
# circling, tracing, coloring or matching (grade.PREK_NOT_ON_GRADE); the rest follow ANCHORS.
# Types that do not exist in packet.TYPES yet are filtered out at run time, so new renderers become
# available to blueprints the moment they are registered.
BAND_TYPES = {
    "prek": ["count_and_circle", "trace_numbers", "pattern_ab", "color_by_code", "match_same",
             "category_sort", "trace_words", "trace_shapes", "bigger_smaller", "dot_to_dot",
             "find_and_color", "order_by_size", "sequence_123"],
    "k": ["count_and_circle", "count_and_write", "trace_numbers", "ten_frames", "addition_pictures",
          "subtraction_crossout", "number_bonds", "missing_numbers", "compare_quantities", "pattern_ab",
          "color_by_code", "match_same", "category_sort", "sequence_123", "trace_words",
          "trace_and_copy_words", "trace_sentences", "letter_sound_write", "syllable_clap", "label_picture",
          "read_and_match", "word_search", "picture_graph", "shape_hunt", "beginning_sound",
          "position_words", "dot_to_dot", "order_by_size", "bigger_smaller"],
    "1": ["count_and_write", "ten_frames", "addition_pictures", "subtraction_crossout", "number_line_jumps",
          "number_bonds", "missing_numbers", "compare_quantities", "color_by_code", "category_sort",
          "sequence_123", "trace_sentences", "trace_and_copy_words", "letter_sound_write", "syllable_clap",
          "label_picture", "sentence_starter", "list_writing", "reading_comprehension", "read_and_match",
          "fill_in_the_blank", "word_search", "picture_graph", "clock_time", "tens_ones", "measure_length",
          "digraph_sort", "shape_hunt"],
    "2": ["addition_pictures", "subtraction_crossout", "number_line_jumps", "number_bonds", "missing_numbers",
          "compare_quantities", "sequence_123", "sentence_starter", "list_writing", "reading_comprehension",
          "fill_in_the_blank", "word_search", "label_picture", "clock_time", "tens_ones", "measure_length",
          "digraph_sort", "count_money", "arrays", "read_bar_graph", "compound_words"],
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
- every page title is new (not in the studio list above) and names the theme, not just the skill;
- each activity has: type, title, skill (short), kind ("math"|"literacy"|"writing"|"reading"|"readiness"),
  standard (a real CCSS code for the grade, or a PreK foundation like PK.CC.1), why_this_level
  (one sentence on why it fits {grade} and not the grade above or below), art (one theme picture,
  a single lowercase noun like "pumpkin").

The three packets must differ in FOCUS, not just titles:
- Blueprint A: the skill area competitors sell most for this term, done better (no prep, more practice).
- Blueprint B: a different subject area from A (if A is math, B is literacy or writing, and so on).
- Blueprint C: built around on-grade skills competitors do NOT sell (the gaps above).
Each blueprint shares at most 3 page types with each of the other two.

Return ONLY this JSON, no prose, no code fences:
{{"blueprints": [{{"key": "A", "name": "short product name, no grade words", "focus": "one line",
  "why_it_wins": "one sentence comparing it with the competitors above",
  "theme_art": ["4-8 picture nouns used across the packet"],
  "activities": [{{"type": "...", "title": "...", "skill": "...", "kind": "...", "standard": "...",
                   "why_this_level": "...", "art": "..."}}]}}, ...]}}"""

REPAIR = """Some blueprints break the packet rules. Fix ONLY the listed problems, keep everything else,
and return the full JSON for all three blueprints in the same shape.

Problems:
{problems}

Your previous JSON:
{previous}"""


def band_of(grade: str) -> str:
    b = CO.norm_band([grade])
    return next(iter(b)) if b else "k"


def allowed_types(band: str) -> list[str]:
    have = set(PK.TYPES) - {"custom_svg", "maze"}
    return [t for t in BAND_TYPES.get(band, BAND_TYPES["k"]) if t in have]


def want_distinct(pages: int, band: str) -> int:
    """Distinct page types a blueprint must use: 60% of its pages, capped by what the grade allows.

    The variety gate's floor (6 of 10) let a 12-page plan use six types twice each, which reads as a
    six-activity packet. Asking for 60% makes repeats the exception."""
    import math
    return max(VY.min_distinct(pages), min(len(allowed_types(band)), math.ceil(pages * 0.6)))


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
        acts.append({k: a.get(k) for k in ("type", "title", "skill", "kind", "standard", "why_this_level")}
                    | {"params": {"items": [{"art": a.get("art") or ""}]}})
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
    distinct = len({a["type"] for a in acts})
    need = want_distinct(pages, band)
    if distinct < need:
        errs.append(f"uses {distinct} different page types, needs at least {need}")
    arts = [a.get("art") for a in bp.get("activities") or [] if a.get("art")]
    over = sorted({x for x in arts if arts.count(x) > 2})
    if over:
        errs.append(f"pictures on more than 2 pages: {', '.join(over)}")
    errs += GR.check_bands(c)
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
           "big_small": "bigger_smaller", "size_order": "order_by_size", "i_spy": "find_and_color"}
_KIND_PREF = {"math": ("count_and_circle", "trace_numbers", "ten_frames", "bigger_smaller", "order_by_size",
                       "picture_graph", "shape_hunt", "tens_ones", "clock_time", "count_money", "arrays"),
              "literacy": ("trace_words", "beginning_sound", "letter_sound_write", "syllable_clap",
                           "digraph_sort", "compound_words", "read_and_match"),
              "readiness": ("trace_shapes", "dot_to_dot", "find_and_color", "match_same", "category_sort",
                            "sequence_123", "position_words")}


def fix_types(bp: dict, band: str) -> list[str]:
    """Make every page type real and allowed for the grade. Returns a note per change.

    The planner is told the allowed list but still invents names ("number_tracing", "letter_sort")
    when the list is short, and one repair round does not always stop it. Known aliases map back to
    the real type; anything else becomes an allowed type the blueprint does not use yet, preferring
    the page's own subject. The build agent writes final titles and params, so a retyped page is
    re-planned there, and the note says so."""
    ok = allowed_types(band); notes = []
    acts = bp.get("activities") or []
    used = [a.get("type") for a in acts]
    for i, a in enumerate(acts, 1):
        t = a.get("type") or ""
        if t in ok:
            continue
        new = ALIASES.get(t) if ALIASES.get(t) in ok else None
        if not new:
            pref = [x for x in _KIND_PREF.get(a.get("kind") or "", ()) if x in ok]
            free = [x for x in pref + ok if x not in used]
            new = (free or pref or ok)[0]
        a["type"] = new; used[i - 1] = new
        notes.append(f"page {i} '{a.get('title')}': '{t}' is not a page type for this grade, planned as {new}")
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
        from lib.generate import _cc_ask as ask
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
    types = allowed_types(band)
    prompt = PROMPT.format(term=term, grade=grade, pages=pages, notes=notes or "none", market=market_txt,
                           own_titles="; ".join(titles[:150]) or "none",
                           own_pairs=", ".join(pairs[:120]) or "none",
                           anchor=GR.ANCHORS.get(GR._grade_key({"grade": grade}), ""),
                           types=", ".join(types), distinct=want_distinct(pages, band))
    out = _ask(prompt, ask)
    bps = [b for b in (out.get("blueprints") or []) if isinstance(b, dict)][:3]
    probs = {b.get("key"): validate(b, term, grade, pages) for b in bps}
    shared = _overlap(bps)
    if len(bps) < 3 or any(probs.values()) or shared:
        lines = [f"- blueprint {k}: {e}" for k, es in probs.items() for e in es] + [f"- {e}" for e in shared]
        if len(bps) < 3:
            lines.append(f"- return THREE blueprints, you returned {len(bps)}")
        try:
            out2 = _ask(REPAIR.format(problems="\n".join(lines), previous=json.dumps({"blueprints": bps})), ask)
            bps2 = [b for b in (out2.get("blueprints") or []) if isinstance(b, dict)][:3]
            if bps2:
                bps = bps2
        except Exception:
            pass
    fixed = {}
    for b in bps:
        fixed[b.get("key")] = fix_types(b, band)
    probs = {b.get("key"): validate(b, term, grade, pages) for b in bps}
    shared = _overlap(bps)
    for i, b in enumerate(bps):
        b["retyped"] = fixed.get(b.get("key")) or []
        b["problems"] = probs.get(b.get("key")) if b.get("key") in probs else validate(b, term, grade, pages)
        b["key"] = "ABC"[i]
        b["ok"] = not b["problems"]
        b["types"] = sorted({a.get("type") for a in b.get("activities") or []})
    return {"term": term, "grade": grade, "pages": pages, "notes": notes,
            "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
            "market": {k: market.get(k) for k in ("query", "total", "fetched_at", "error") if k in market}
                      | {"summary": market.get("summary"),
                         "top": [{k: p.get(k) for k in ("title", "price", "reviews", "url", "skills", "formats")}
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
