"""One grade-limits table. Everything that judges or plans a grade band reads it from here.

Before this file the same facts lived in five places that disagreed:
  * grade.check_bands said a K page may count to 10 (K_MAX) while grade.check_limits said 20;
  * blueprints.BAND_TYPES offered K packets match_same, pattern_ab, sequence_123, dot_to_dot,
    order_by_size and bigger_smaller, all of which grade.K_NOT_ON_GRADE bans;
  * dot_to_dot drew a 10-corner star while the PreK reviewer wanted numbers to 5;
  * the grade-1 tens_ones renderer (two digits) was blamed for a 2nd-grade 3-digit standard.
Each disagreement ended a build at the grade gate four steps in (7f05d1b8, d1671e04, d3a14dba).

Readers: grade.check_limits / check_bands, the reviewer anchors, blueprints.allowed_types, the
draft prompt, heal (deterministic coercion). Change a number HERE and all of them follow.
"""
from __future__ import annotations

import re

# ---- numeric bands -------------------------------------------------------------------------
#   max_number : the largest number a NEW page of this band may use (the band the reviewer judges)
#   legacy_max : the largest number a REBUILT (already sold) packet may keep; a hard stop either way
#   choice_max : the largest answer choice offered on a page
#   dots       : most dots a dot-to-dot page may use (the numbers a child orders)
BANDS = {
    "prek": {"max_number": 5, "legacy_max": 10, "choice_max": 5, "dots": 5},
    "k": {"max_number": 10, "legacy_max": 20, "choice_max": 10, "dots": 10},
    "1": {"max_number": 20, "legacy_max": 100, "choice_max": 20, "dots": 20},
    "2": {"max_number": 100, "legacy_max": 1000, "choice_max": 100, "dots": 20},
}

# ---- page types a band may not use ---------------------------------------------------------
K_NOT_ON_GRADE = {
    "match_same": "matching identical pictures is PreK visual discrimination (PK.MD.2)",
    "pattern_ab": "continuing AB picture patterns is PreK pattern work (PK.MD.1)",
    "bigger_smaller": "picking the bigger of two pictures is PreK size readiness (PK.MD.1)",
    "sequence_123": "ordering three story pictures is PreK sequencing (PK.MD.3)",
    "dot_to_dot": "joining numbered dots is PreK number order (PK.CC.1)",
    "order_by_size": "ordering three sizes is PreK measurement readiness (K compares two objects)",
    "find_and_color": "finding and colouring pictures is PreK; K counts and records what it finds",
}

PREK_NOT_ON_GRADE = {
    "count_and_write": "writing the numeral with no dotted model",
    "missing_numbers": "writing missing numerals with no dotted model",
    "number_bonds": "number bonds (part-part-whole is K)",
    "number_line_jumps": "adding or subtracting on a number line",
    "compare_quantities": "writing <, > or = symbols",
    "addition_pictures": "addition (K)",
    "subtraction_crossout": "subtraction (K)",
    "letter_sound_write": "writing the letter for a sound with no dotted model",
    "syllable_clap": "writing syllable count numeral with no dotted model",
    "beginning_sound": "letter-sound work, which the PreK anchor leaves to Kindergarten "
                       "(PreK is no reading beyond a name)",
    "picture_sentence": "independent sentence writing with no dotted model",
    "how_to_writing": "multi-step paragraph writing (1st-2nd grade)",
    "opinion_writing": "opinion + reasons writing (1st-2nd grade)",
    "fix_sentence": "sentence editing for capitalization and punctuation (1st-2nd grade)",
    "friendly_letter": "five-part friendly letter writing (1st-2nd grade)",
}

# 2nd grade place value is three digits; tens_ones draws only two-digit tens rods and ones cubes, so the
# reviewer rejects it as below grade whatever standard it claims (d1671e04: no registered renderer can
# draw hundreds). Until a hundreds renderer exists a 2nd-grade packet must use another mechanic.
SECOND_NOT_ON_GRADE = {
    "tens_ones": "two-digit tens and ones is first-grade place value; 2nd grade needs three-digit hundreds blocks",
}

BANNED = {"prek": PREK_NOT_ON_GRADE, "k": K_NOT_ON_GRADE, "2": SECOND_NOT_ON_GRADE}


def banned_types(key: str) -> dict:
    return BANNED.get(key, {})


def filter_allowed(key: str, types: list[str]) -> list[str]:
    """A blueprint may only propose what the grade gate will accept."""
    bad = banned_types(key)
    return [t for t in types if t not in bad]


def number_cap(key: str, rebuild: bool = False) -> int | None:
    b = BANDS.get(key)
    if not b:
        return None
    return b["legacy_max"] if rebuild else b["max_number"]


def prompt_lines(key: str) -> list[str]:
    """What the planner is told about this band's hard limits, rendered from the table."""
    b = BANDS.get(key)
    if not b:
        return []
    out = [f"- numbers on a page stay within {b['max_number']} (answer choices within {b['choice_max']});"]
    ban = banned_types(key)
    if ban:
        out.append("- NEVER use these page types for this grade: " + ", ".join(sorted(ban)) + ";")
    pics = dot_pictures(key)
    if pics:
        out.append(f"- a dot_to_dot page uses at most {b['dots']} dots, so its picture must be one of: "
                   + ", ".join(pics) + f" (set max_num to at least the picture's corner count, 5..{b['dots']});")
    return out


# ---- dot to dot ----------------------------------------------------------------------------
def _outlines() -> dict:
    from . import activities_extra as AE
    return AE._OUTLINES


def dot_pictures(key: str) -> list[str]:
    """Pictures a dot_to_dot page of this band can draw: corner count within the band's dots."""
    b = BANDS.get(key)
    if not b:
        return []
    try:
        o = _outlines()
    except Exception:  # noqa: BLE001
        return []
    return sorted(p for p, pts in o.items() if len(pts) <= b["dots"])


def fix_dot_to_dot(content: dict, key: str) -> list[str]:
    """A dot_to_dot page whose picture needs more dots than the band allows gets the nearest
    picture that fits (fewest-corner outline), with its title and numbers brought along."""
    b = BANDS.get(key)
    if not b:
        return []
    changed = []
    try:
        o = _outlines()
    except Exception:  # noqa: BLE001
        return []
    ok = dot_pictures(key)
    if not ok:
        return []
    for i, a in enumerate(content.get("activities") or [], 1):
        if a.get("type") != "dot_to_dot":
            continue
        p = a.setdefault("params", {})
        pic = str(p.get("picture") or "star").lower()
        need = len(o.get(pic, ()))
        if pic in ok and int(p.get("max_num") or b["dots"]) <= b["dots"]:
            continue
        new = max(ok, key=lambda x: len(o[x]))            # the richest picture the band can still count
        p["picture"] = new
        p["max_num"] = max(5, len(o[new]))
        old_t = str(a.get("title") or "")
        if pic in old_t.lower():
            a["title"] = re.sub(pic, new.title() if old_t[:1].isupper() or pic.title() in old_t else new, old_t, flags=re.I)
        changed.append(f"p{i} dot_to_dot: {pic} ({need} dots) -> {new} ({p['max_num']} dots) for the {key} band")
    return changed


# ---- standards each renderer can honestly claim -------------------------------------------
# tens_ones draws TWO-digit blocks (numbers 11..99). A 2nd-grade 3-digit place-value standard
# (2.NBT.A.1) made the reviewer demand hundreds blocks the renderer cannot draw (d1671e04).
RENDERER_STANDARD = {("tens_ones", "1"): "1.NBT.B.2"}
_BAD_STANDARD = {"tens_ones": re.compile(r"\b2\.NBT\.A\.1\b|\b2\.NBT\.1\b|\b2\.NBT\.A\.[23]\b", re.I)}


def fix_standards(content: dict, key: str) -> list[str]:
    changed = []
    for i, a in enumerate(content.get("activities") or [], 1):
        t = a.get("type")
        new = RENDERER_STANDARD.get((t, key))
        rx = _BAD_STANDARD.get(t)
        std = str(a.get("standard") or "")
        if new and rx and rx.search(std):
            a["standard"] = new
            why = str(a.get("why_this_level") or "")
            if "three-digit" in why.lower() or "hundreds" in why.lower() or "3-digit" in why.lower():
                a["why_this_level"] = "Reads two-digit numbers as tens and ones with base-ten blocks."
            changed.append(f"p{i} {t}: standard {std} -> {new} (the renderer draws two-digit tens and ones)")
    return changed


def coerce(content: dict, key: str) -> list[str]:
    """Deterministic fixes a grade gate would otherwise force a model rewrite for."""
    return fix_dot_to_dot(content, key) + fix_standards(content, key)
