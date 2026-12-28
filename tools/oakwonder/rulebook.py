"""The blueprint rulebook: every rule a blueprint is planned and checked by, in one place.

  python3 -m oakwonder.rulebook            # print the catalogue and the contradictions audit

Before Dec 2026 these rules were spread over blueprints.py (allowed types per grade, puzzle and tracing caps,
title subjects, aliases, fallback titles) with the numbers repeated inline in validate, repair, balance_puzzles,
capacity_for and the planner prompt. They now live here; blueprints.py imports them back under the old names, so
every caller (server, niche board, msplan, the layout sweep, tests) keeps working unchanged.

Sources this module reads rather than copies (one table each):
  gradeband.BANNED / BANDS   page types a grade gate refuses, number ranges per band
  packet.TYPES               which renderers exist (a listed type without a renderer is never offered)
  mqa.*_TYPES / *_WORDS_RX   subject classes the packet-title rule uses
  variety.MAX_PER_MECHANIC   at most this many pages of one type
  msplan.family_for          which multi-section (themed) page family a type plans as, per band

Phase 1 of the pipeline redesign is behaviour-preserving: the values below are exactly the ones the code used.
audit() lists the places where two tables disagree; those are reported, not silently fixed.
"""
from __future__ import annotations

import math
import re

from . import gradeband as GB, mqa as MQA, packet as PK, variety as VY

# ---------------------------------------------------------------- packet-level limits
MAX_PER_TYPE = VY.MAX_PER_MECHANIC   # pages of one page type per packet (the variety gate's number)
MAX_PICTURE_PAGES = 2                # one picture on at most this many pages
MAX_SHARED_TYPES = 3                 # page types two of an order's blueprints may share
TRACING_CAP = 3                      # tracing pages per packet unless the term asks for tracing / handwriting
PUZZLE_SHARE_DIV = 4                 # puzzles: at most pages / 4 (rounded up, at least 1) ...
PUZZLE_TERM_SHARE_DIV = 2            # ... or pages // 2 when the search term asks for puzzles
DISTINCT_SHARE = 0.6                 # distinct page types: 60% of the pages (capped by what the grade allows)
WRITING_MIN_SHARE = 0.5              # a writing search term needs at least half its pages to be writing pages
WRITING_PAGE_FACTOR = 2              # = 1 / WRITING_MIN_SHARE: writing capacity x 2 = biggest writing packet
PAGES_MIN, PAGES_MAX = 4, 30         # activity pages a blueprint may plan
BLUEPRINTS_PER_ORDER = 3             # plans offered per order (A, B, C)

# title_fits: page types whose titles may use reading words / number words without being literacy / math pages
# (Phase 2a: word_problem pages are read, so reading words fit them; secret_code decodes a number-to-letter chart, so
# number words fit it.)
LIT_CHECK_EXEMPT = ("color_by_code", "category_sort", "match_same", "find_and_color", "read_bar_graph", "word_problem")
MATH_CHECK_EXEMPT = ("word_search", "secret_code")

BANDS = ("prek", "k", "1", "2")
GRADE_LABEL = {"prek": "PreK", "k": "K", "1": "1st", "2": "2nd"}

# Page types a blueprint may use per grade band. PreK is limited to answers a 4-year-old gives by
# circling, tracing, coloring or matching (grade.PREK_NOT_ON_GRADE); the rest follow ANCHORS.
# Types that do not exist in packet.TYPES yet are filtered out at run time, so new renderers become
# available to blueprints the moment they are registered.
SCIENCE_TYPES = ("living_nonliving", "weather_seasons", "five_senses", "animal_habitats", "plant_parts", "sink_float", "plant_life_cycle")

BAND_TYPES = {
    "prek": ["count_and_circle", "trace_numbers", "pattern_ab", "color_by_code", "match_same",
             "category_sort", "trace_words", "trace_shapes", "bigger_smaller", "dot_to_dot",
             "find_and_color", "order_by_size", "sequence_123",
             # writing types a PreK packet may use (dotted-model tracing / bank labeling only;
             # no independent writing). grade.PREK_NOT_ON_GRADE must agree with this list.
             "trace_and_copy_words", "trace_sentences", "label_picture",
             # a counting maze: the corridor prints the sequence, so it carries a real standard
             "maze", "rhyme",
             # one-big-puzzle types (multi-section renderer). Picture sudoku, hidden pictures and spot the
             # difference need no reading; crossword, scramble, secret code and logic grid are K-2 only.
             "sudoku", "hidden_picture", "spot_the_difference"],
    "k": ["count_and_circle", "count_and_write", "trace_numbers", "ten_frames", "addition_pictures",
          "subtraction_crossout", "number_bonds", "missing_numbers", "compare_quantities",
          "color_by_code", "category_sort", "trace_words",
          "trace_and_copy_words", "trace_sentences", "letter_sound_write", "syllable_clap", "label_picture",
          "picture_sentence",
          "read_and_match", "reading_comprehension", "story_retell", "fill_in_the_blank",
          "word_search", "picture_graph", "shape_hunt", "beginning_sound",
          "position_words", "maze", "rhyme",
          "sudoku", "crossword", "word_scramble", "secret_code", "hidden_picture", "spot_the_difference",
          "logic_grid"],
    "1": ["count_and_write", "ten_frames", "addition_pictures", "subtraction_crossout", "number_line_jumps",
          "number_bonds", "missing_numbers", "compare_quantities", "color_by_code", "category_sort",
          "sequence_123", "trace_sentences", "trace_and_copy_words", "letter_sound_write", "syllable_clap",
          "label_picture", "sentence_starter", "list_writing", "picture_sentence", "how_to_writing",
          "opinion_writing", "fix_sentence", "friendly_letter", "reading_comprehension", "read_and_match",
          "fill_in_the_blank", "word_search", "picture_graph", "clock_time", "tens_ones", "measure_length",
          "digraph_sort", "shape_hunt", "maze", "word_problem", "blends_cvce",
          "sudoku", "crossword", "word_scramble", "secret_code", "hidden_picture", "spot_the_difference",
          "logic_grid"],
    "2": ["addition_pictures", "subtraction_crossout", "number_line_jumps", "number_bonds", "missing_numbers",
          "compare_quantities", "sequence_123", "sentence_starter", "list_writing", "picture_sentence",
          "how_to_writing", "opinion_writing", "fix_sentence", "friendly_letter", "reading_comprehension",
          "fill_in_the_blank", "word_search", "label_picture", "clock_time", "measure_length",
          "digraph_sort", "count_money", "arrays", "read_bar_graph", "compound_words", "maze",
          "word_problem", "blends_cvce", "vowel_teams",
          "sudoku", "crossword", "word_scramble", "secret_code", "hidden_picture", "spot_the_difference",
          "logic_grid"],
}

for _b in BAND_TYPES:
    BAND_TYPES[_b] = list(BAND_TYPES[_b]) + [t for t in SCIENCE_TYPES if t not in BAND_TYPES[_b]]

# Puzzle balance (Dec 2026): the one-big-puzzle types. A packet keeps at most about a quarter of its pages as
# puzzles, and never puts two puzzles of the same type on neighbouring pages. Names include the aliases the
# engine accepts, so a plan that says "cryptogram" is counted as a secret code.
PUZZLE_TYPES = frozenset({
    "maze", "maze_puzzle", "word_search", "word_find", "color_by_code", "mystery_picture", "color_by_number",
    "dot_to_dot", "connect_the_dots",
    "sudoku", "picture_sudoku", "number_sudoku", "crossword", "crossword_puzzle", "word_scramble", "unscramble",
    "secret_code", "cryptogram", "code_breaker", "hidden_picture", "hidden_pictures", "hidden_objects", "find_hidden",
    "spot_the_difference", "spot_difference", "find_differences", "logic_grid", "logic_puzzle"})
_PUZZLE_CANON = {"maze_puzzle": "maze", "word_find": "word_search", "mystery_picture": "color_by_code",
                 "color_by_number": "color_by_code", "connect_the_dots": "dot_to_dot", "picture_sudoku": "sudoku",
                 "number_sudoku": "sudoku", "crossword_puzzle": "crossword", "unscramble": "word_scramble",
                 "cryptogram": "secret_code", "code_breaker": "secret_code", "hidden_pictures": "hidden_picture",
                 "hidden_objects": "hidden_picture", "find_hidden": "hidden_picture", "spot_difference": "spot_the_difference",
                 "find_differences": "spot_the_difference", "logic_puzzle": "logic_grid"}
_PUZZLE_TERM_RX = re.compile(r"\b(puzzle|puzzles|sudoku|crossword|scramble|secret|code|hidden|spot the difference|"
                             r"logic|maze|mazes|word search|brain teaser)\w*", re.I)


def puzzle_key(t: str) -> str:
    t = str(t or "")
    return _PUZZLE_CANON.get(t, t)


def is_puzzle(t: str) -> bool:
    return str(t or "") in PUZZLE_TYPES


def max_puzzles(pages: int, term: str = "") -> int:
    """Puzzle pages a packet may hold: a quarter of its pages (rounded up), at least 1. A search term that asks
    for puzzles may use up to half its pages."""
    q = max(1, math.ceil(pages / PUZZLE_SHARE_DIV))
    if _PUZZLE_TERM_RX.search(str(term or "")):
        return max(q, pages // PUZZLE_TERM_SHARE_DIV)
    return q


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
    "story_retell": "read three or four short sentences and retell events in story order",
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
    "sudoku": "fill a grid so each picture or number appears once in every row, column and box",
    "crossword": "write the word for each picture across and down in a crossword grid",
    "word_scramble": "unscramble the letters to write the word for each picture",
    "secret_code": "use a number-to-letter code chart to decode short sentences",
    "hidden_picture": "find and circle hidden pictures in a scene",
    "spot_the_difference": "find the differences between two pictures",
    "logic_grid": "use the clues to mark a who-has-what logic grid",
}


def describe(t: str) -> str:
    """What a page type actually is: a fixed line for the older types, the renderer's docstring for the
    Nov 2026 ones (their first sentence says exactly what the child does)."""
    from . import task_contract as TC
    d = TC.describe(t)
    if d:
        return d
    if t in _DESC:
        return _DESC[t]
    fn = PK.TYPES.get(t)
    doc = " ".join((getattr(fn, "__doc__", None) or "").split())
    doc = doc.split(" params")[0].split(". ")[0].strip(" .")
    return doc[:140] if doc else t.replace("_", " ")


# Subject of each page type, for the title check. A title that promises letters on a number-tracing
# page, or patterns on a counting page, describes a page the build cannot make.
# Phase 2a: one source. The packet-title rule (mqa) decides what is literacy and what is math; the only additions are
# the one-big-puzzle types mqa counts as neither, whose TITLES still have a subject (PUZZLE_TITLE_SUBJECT).
PUZZLE_TITLE_SUBJECT = {"crossword": "literacy", "word_scramble": "literacy", "secret_code": "literacy", "sudoku": "math"}
_LIT = (set(MQA.WRITING_TYPES) | set(MQA.READING_TYPES) | set(MQA.SYLLABLE_TYPES)
        | {t for t, s in PUZZLE_TITLE_SUBJECT.items() if s == "literacy"})
_MATH = set(MQA.MATH_TYPES) | {t for t, s in PUZZLE_TITLE_SUBJECT.items() if s == "math"}
_LIT_RX = re.compile(r"\b(letters?|sounds?|rhym\w*|words?|read\w*|alphabet|phonics|syllables?|spell\w*)\b", re.I)
_MATH_RX = re.compile(r"\b(count\w*|numbers?|numerals?|add\w*|subtract\w*|sums?|math)\b", re.I)
_FAMILY = {"pattern": {"pattern_ab"}, "sequenc": {"sequence_123", "story_retell"}, "position": {"position_words"},
           "rhym": {"rhyme"}, "graph": {"picture_graph", "read_bar_graph"}, "clock": {"clock_time"}, "time": {"clock_time"},
           "coin": {"count_money"}, "money": {"count_money"}, "shape": {"trace_shapes", "shape_hunt"},
           "dot to dot": {"dot_to_dot"}, "dot-to-dot": {"dot_to_dot"},
           "color": {"color_by_code", "find_and_color", "picture_graph"},
           "match": {"match_same", "read_and_match", "compare_quantities",
                      "weather_seasons", "five_senses", "animal_habitats", "plant_parts", "sink_float"},
           "find": {"find_and_color", "word_search", "shape_hunt", "beginning_sound", "missing_numbers",
                     "weather_seasons", "living_nonliving", "plant_parts", "five_senses", "animal_habitats",
                     "sink_float", "plant_life_cycle"},
           "hunt": {"find_and_color", "word_search", "shape_hunt", "beginning_sound"},
           "trace": {"trace_numbers", "trace_words", "trace_and_copy_words", "trace_sentences", "trace_shapes",
                      "plant_parts", "plant_life_cycle"},
           "sort": {"category_sort", "digraph_sort", "sink_float", "living_nonliving", "weather_seasons",
                     "five_senses", "animal_habitats"},
           "order": {"order_by_size", "sequence_123", "story_retell", "missing_numbers", "plant_life_cycle"},
           "size": {"order_by_size", "bigger_smaller", "measure_length"}}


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
    cap = TRACING_CAP
    if _WRITING_TERM_RX.search(t):
        non_trace_w = [x for x in allowed_types(band, t) if x in MQA.WRITING_TYPES and x not in TRACING_TYPES]
        min_needed = max(0, math.ceil(int(pages or 0) * WRITING_MIN_SHARE) - len(non_trace_w) * MAX_PER_TYPE)
        cap = max(cap, min_needed)
    return cap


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
    have = set(PK.TYPES) - {"custom_svg", *PK.MS_ONLY_TYPES}
    # One table (gradeband): a blueprint must never offer a page type the grade gate bans, or the
    # build dies at the gate with a plan the owner already approved (7f05d1b8).
    base = [t for t in GB.filter_allowed(band, BAND_TYPES.get(band, BAND_TYPES["k"])) if t in have]
    # The curriculum gate (content_check) refuses a page type with no skill at this grade; never plan one.
    from . import curriculum as CU
    base = [t for t in base if CU.type_on_grade(t, band if band in BANDS else "k")]
    from .blueprints import unsupported_subject as _uns, science_subject as _sci
    if _sci(term):
        sci = [t for t in base if t in SCIENCE_TYPES]
        if sci:
            return sci
    elif term:
        base = [t for t in base if t not in SCIENCE_TYPES] or base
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
    return max(VY.min_distinct(pages), min(len(allowed_types(band, term)), math.ceil(pages * DISTINCT_SHARE)))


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


# A title per page type, used when the planner's title does not describe the page ({A} = picture).
_TITLE = {"count_and_circle": "Count the {A}s", "count_and_write": "How Many {A}s?", "trace_numbers": "{A} Number Trace",
          "color_by_code": "Color the {A} by Number", "match_same": "{A} Picture Match", "category_sort": "{A} Sort",
          "trace_words": "Trace the {A} Words", "trace_and_copy_words": "Trace and Copy {A} Words",
          "trace_sentences": "{A} Sentence Trace", "sequence_123": "{A} First, Next, Last", "pattern_ab": "{A} Patterns",
          "ten_frames": "{A} Ten Frames", "addition_pictures": "Add the {A}s", "subtraction_crossout": "{A} Take Away",
          "number_line_jumps": "{A} Number Line Hops", "number_bonds": "{A} Number Bonds",
          "compare_quantities": "More or Fewer {A}s?", "missing_numbers": "{A} Missing Numbers",
          "letter_sound_write": "{A} First Letters", "syllable_clap": "Clap the {A} Words", "label_picture": "Label the {A}",
          "story_retell": "Retell the {A} Story", "read_and_match": "Read and Match {A}", "reading_comprehension": "Read About the {A}",
          "fill_in_the_blank": "{A} Fill the Blank", "sentence_starter": "My {A} Sentences", "list_writing": "{A} List",
          "word_search": "{A} Word Search", "trace_shapes": "Trace the {A} Shapes", "bigger_smaller": "Bigger or Smaller {A}?",
          "dot_to_dot": "{A} Dot to Dot", "find_and_color": "Find the {A}s", "order_by_size": "Small to Big {A}s",
          "picture_graph": "{A} Picture Graph", "shape_hunt": "{A} Shape Hunt", "beginning_sound": "{A} First Sounds",
          "position_words": "Where Is the {A}?", "clock_time": "{A} Time", "tens_ones": "{A} Tens and Ones",
          "measure_length": "How Long Is the {A}?", "digraph_sort": "{A} Digraph Sort", "count_money": "{A} Coin Count",
          "arrays": "{A} Arrays", "read_bar_graph": "{A} Bar Graph", "compound_words": "{A} Compound Words",
          "picture_sentence": "Write About {A}", "how_to_writing": "How to Make a {A}",
          "opinion_writing": "My {A} Opinion", "fix_sentence": "Fix the {A} Sentences",
          "friendly_letter": "A Letter About {A}",
          "rhyme": "Rhyming {A} Words", "blends_cvce": "{A} Blends and Magic e",
          "vowel_teams": "{A} Vowel Teams",
          "sudoku": "{A} Sudoku", "crossword": "{A} Crossword", "word_scramble": "{A} Word Scramble",
          "secret_code": "{A} Secret Code", "hidden_picture": "{A} Hidden Pictures",
          "spot_the_difference": "{A} Spot the Difference", "logic_grid": "{A} Logic Puzzle", "maze": "{A} Maze",
          "word_problem": "{A} Story Problems",
          "weather_seasons": "{A} Weather and Seasons", "sink_float": "{A} Sink or Float",
          "plant_life_cycle": "{A} Plant Life Cycle", "five_senses": "{A} Five Senses",
          "animal_habitats": "{A} Animal Habitats", "plant_parts": "{A} Plant Parts",
          "living_nonliving": "{A} Living or Nonliving"}


# ---------------------------------------------------------------- public names for the tables above
PUZZLE_CANON = _PUZZLE_CANON
PUZZLE_TERM_RX = _PUZZLE_TERM_RX
DESC = _DESC
LIT_TYPES = _LIT                     # title check: literacy pages
MATH_TITLE_TYPES = _MATH             # title check: math pages
LIT_RX, MATH_RX = _LIT_RX, _MATH_RX
TITLE_FAMILY_WORDS = _FAMILY         # a title word -> the page types it may sit on
ELA_EXCLUDED, MATH_EXCLUDED = _ELA_EXCLUDED, _MATH_EXCLUDED
TRACING_TERM_RX, WRITING_TERM_RX = _TRACING_TERM_RX, _WRITING_TERM_RX
KIND_PREF = _KIND_PREF
TITLE_TEMPLATES = _TITLE
subject_mode = _subject_mode


def all_types() -> list[str]:
    """Every page type the rulebook knows: the band lists plus every registered renderer (custom_svg excluded)."""
    out = []
    for b in BANDS:
        out += [t for t in BAND_TYPES.get(b, []) if t not in out]
    out += sorted(t for t in PK.TYPES if t not in out and t != "custom_svg")
    return out


def title_subject(t: str) -> str:
    """Subject the blueprint title check gives a page type: 'literacy', 'math' or '' (readiness / neither)."""
    return "literacy" if t in _LIT else ("math" if t in _MATH else "")


def packet_class(t: str) -> str:
    """Subject class the packet-title rule (mqa) gives a page type: writing, reading, syllable, math or ''."""
    for name, types in (("writing", MQA.WRITING_TYPES), ("reading", MQA.READING_TYPES),
                        ("syllable", MQA.SYLLABLE_TYPES), ("math", MQA.MATH_TYPES)):
        if t in types:
            return name
    return ""


def sections_family(t: str, band: str) -> str | None:
    """The multi-section page family (themed sections) this type plans as for a band, or None (classic page)."""
    try:
        from . import msplan as MSP
        return MSP.family_for({"type": t}, band)
    except Exception:  # noqa: BLE001
        return None


def entry(t: str, sections: bool = True) -> dict:
    """Everything the rulebook says about one page type."""
    from . import activities_extra as AX
    banned = {b: GB.banned_types(b)[t] for b in BANDS if t in GB.banned_types(b)}
    e = {"type": t,
         "renderer": t in PK.TYPES,
         "ms_only": t in getattr(PK, "MS_ONLY_TYPES", ()),
         "listed_bands": [b for b in BANDS if t in BAND_TYPES.get(b, [])],
         "allowed_bands": [b for b in BANDS if t in allowed_types(b)],
         "banned": banned,
         "grade_of": AX.GRADE_OF.get(t),
         "puzzle": is_puzzle(t), "puzzle_key": puzzle_key(t) if is_puzzle(t) else None,
         "tracing": t in TRACING_TYPES,
         "title_subject": title_subject(t), "packet_class": packet_class(t),
         "description": describe(t), "title_template": _TITLE.get(t),
         "max_per_packet": MAX_PER_TYPE,
         "aliases": sorted([a for a, x in ALIASES.items() if x == t] + [a for a, x in _PUZZLE_CANON.items() if x == t])}
    if sections:
        e["sections"] = {b: sections_family(t, b) for b in e["allowed_bands"]}
    return e


def catalog(sections: bool = True) -> dict[str, dict]:
    return {t: entry(t, sections) for t in all_types()}


def limits() -> dict:
    return {k: v for k, v in globals().items()
            if k.isupper() and isinstance(v, (int, float)) and not isinstance(v, bool)}


def audit() -> list[tuple[str, str, str]]:
    """Places where two rule tables disagree, as (code, page type, detail). Reported, never auto-fixed."""
    from . import blueprints as BPL          # _retitle / title_fits are the planner's own steps
    out = []
    for b in BANDS:
        for t in BAND_TYPES.get(b, []):
            if t in GB.banned_types(b):
                out.append(("listed_but_gate_banned", t, f"BAND_TYPES[{b}] lists it, gradeband bans it: {GB.banned_types(b)[t]}"))
    from . import curriculum as CU
    for b in BANDS:
        for t in BAND_TYPES.get(b, []):
            if t in PK.TYPES and not CU.type_on_grade(t, b):
                out.append(("listed_but_curriculum_off_grade", t, f"BAND_TYPES[{b}] lists it, curriculum.json has no {b} skill for it"))
    for t in all_types():
        bs, cls = title_subject(t), packet_class(t)
        if t in PUZZLE_TITLE_SUBJECT and not cls:
            continue
        if (bs == "literacy") != (cls in ("writing", "reading", "syllable")) or (bs == "math") != (cls == "math"):
            out.append(("subject_mismatch", t, f"title check says {bs or 'neither'}, packet rule says {cls or 'neither'}"))
    seen = set()
    for b in BANDS:
        for t in allowed_types(b):
            if t in seen:
                continue
            a = {"type": t, "art": "drum"}
            BPL._retitle(a, set())
            why = BPL.title_fits(a)
            if why:
                seen.add(t)
                out.append(("repair_title_fails_validate", t, f"repair writes '{a['title']}' / '{a['skill'][:60]}', validate says: {why}"))
    for t in all_types():
        if any(t in allowed_types(b) for b in BANDS) and t not in _TITLE:
            out.append(("no_title_template", t, "repair falls back to the generic '<Picture> Page' title"))
    return out


def main(argv=None) -> int:
    import json
    import sys
    args = list(argv if argv is not None else sys.argv[1:])
    if "--json" in args:
        print(json.dumps({"limits": limits(), "types": catalog(), "audit": audit()}, indent=1)); return 0
    print("limits:", limits())
    for t, e in catalog(sections=False).items():
        print(f"{t:24} bands={','.join(e['allowed_bands']) or '-':12} subject={e['title_subject'] or '-':8} "
              f"class={e['packet_class'] or '-':8} puzzle={int(e['puzzle'])} tracing={int(e['tracing'])} renderer={int(e['renderer'])}")
    print("audit:")
    for c, t, d in audit():
        print(f"  {c:28} {t:20} {d}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


# ---------------------------------------------------------------- default standards (phase 2b)
# The standard a page of this type practises at this band, used when no model writes one. Mined from the 57 stored
# blueprints and 596 built pages (most common code per type and band), off-grade picks replaced (puzzles -> the math
# practice standards, a 2nd-grade maze -> 2.NBT.A.2) and 1st-grade math filled from CCSS.
STANDARDS = {
    "prek": {"bigger_smaller": "PK.MD.1", "category_sort": "PK.L.5", "color_by_code": "PK.CC.3", "count_and_circle": "PK.CC.4",
             "dot_to_dot": "PK.CC.1", "find_and_color": "PK.CC.5", "hidden_picture": "PK.MD.2", "label_picture": "SL.PK.5",
             "match_same": "PK.MD.2", "maze": "PK.CC.1", "order_by_size": "PK.MD.1", "pattern_ab": "PK.MD.2",
             "rhyme": "RF.PK.2.a", "sequence_123": "PK.CC.3", "spot_the_difference": "PK.MD.2", "sudoku": "PK.MD.2",
             "trace_and_copy_words": "L.PK.1.a", "trace_numbers": "PK.CC.3", "trace_sentences": "L.PK.1.a",
             "trace_shapes": "PK.G.1", "trace_words": "L.PK.1.a"},
    "k": {"addition_pictures": "K.OA.A.1", "beginning_sound": "RF.K.3.a", "category_sort": "L.K.5a", "color_by_code": "K.CC.A.3",
          "compare_quantities": "K.CC.C.6", "count_and_circle": "K.CC.B.5", "count_and_write": "K.CC.A.3", "crossword": "RF.K.3.c",
          "hidden_picture": "MP6", "label_picture": "L.K.2d", "letter_sound_write": "RF.K.3a", "logic_grid": "K.MD.B.3",
          "maze": "K.CC.A.2", "missing_numbers": "K.CC.A.2", "number_bonds": "K.OA.A.3", "picture_graph": "K.MD.B.3",
          "picture_sentence": "W.K.2", "position_words": "K.G.A.1", "read_and_match": "RF.K.4",
          "story_retell": "RL.K.2", "reading_comprehension": "RL.K.1", "fill_in_the_blank": "L.K.4", "rhyme": "RF.K.2a",
          "secret_code": "RF.K.3", "shape_hunt": "K.G.A.2", "spot_the_difference": "MP6", "subtraction_crossout": "K.OA.A.1",
          "sudoku": "K.MD.B.3", "syllable_clap": "RF.K.2b", "ten_frames": "K.NBT.A.1", "trace_and_copy_words": "L.K.1a",
          "trace_numbers": "K.CC.A.3", "trace_sentences": "RF.K.1", "trace_words": "L.K.1a", "word_scramble": "RF.K.2.d",
          "word_search": "RF.K.3.c"},
    "1": {"addition_pictures": "1.OA.C.6", "blends_cvce": "RF.1.3c", "category_sort": "L.1.5a", "clock_time": "1.MD.B.3",
          "color_by_code": "1.OA.C.6", "compare_quantities": "1.NBT.B.3", "count_and_write": "1.NBT.A.1", "crossword": "RF.1.3g",
          "digraph_sort": "RF.1.3a", "fill_in_the_blank": "RF.1.4c", "fix_sentence": "L.1.2b", "friendly_letter": "L.1.1",
          "hidden_picture": "MP6", "how_to_writing": "W.1.2", "label_picture": "L.1.6", "letter_sound_write": "RF.1.2c",
          "list_writing": "L.1.5a", "logic_grid": "MP1", "maze": "1.NBT.A.1", "measure_length": "1.MD.A.2",
          "missing_numbers": "1.NBT.A.1", "number_bonds": "1.OA.C.6", "number_line_jumps": "1.OA.C.5",
          "opinion_writing": "W.1.1", "picture_graph": "1.MD.C.4", "picture_sentence": "L.1.1", "read_and_match": "RF.1.4",
          "reading_comprehension": "RL.1.1", "secret_code": "RF.1.3", "sentence_starter": "W.1.3", "sequence_123": "RL.1.2",
          "shape_hunt": "1.G.A.1", "spot_the_difference": "MP6", "subtraction_crossout": "1.OA.C.6", "sudoku": "MP1",
          "syllable_clap": "RF.1.2", "ten_frames": "1.OA.C.6", "tens_ones": "1.NBT.B.2", "trace_and_copy_words": "L.1.1a",
          "trace_sentences": "L.1.1a", "word_problem": "1.OA.A.1", "word_scramble": "RF.1.3b", "word_search": "RF.1.3g"},
    "2": {"addition_pictures": "2.OA.B.2", "arrays": "2.OA.C.4", "blends_cvce": "RF.2.3a", "clock_time": "2.MD.C.7",
          "compare_quantities": "2.OA.C.3", "compound_words": "L.2.4d", "count_money": "2.MD.C.8", "crossword": "L.2.2",
          "digraph_sort": "RF.2.3", "fill_in_the_blank": "L.2.4a", "fix_sentence": "L.2.2", "friendly_letter": "W.2.6",
          "hidden_picture": "MP6", "how_to_writing": "W.2.2", "label_picture": "L.2.1", "list_writing": "W.2.8",
          "logic_grid": "MP1", "maze": "2.NBT.A.2", "measure_length": "2.MD.A.1", "missing_numbers": "2.NBT.A.2",
          "number_bonds": "2.NBT.B.5", "number_line_jumps": "2.MD.B.6", "opinion_writing": "W.2.1", "picture_sentence": "L.2.1",
          "read_bar_graph": "2.MD.D.10", "reading_comprehension": "RI.2.1", "secret_code": "RF.2.3", "sentence_starter": "W.2.3",
          "sequence_123": "RL.2.2", "spot_the_difference": "MP6", "subtraction_crossout": "2.OA.B.2", "sudoku": "MP1",
          "vowel_teams": "RF.2.3b", "word_problem": "2.OA.A.1", "word_scramble": "L.2.2", "word_search": "RF.2.3"},
}


# Step 3: default standards for the PreK-2nd science page types
for _t, _std in {
    "living_nonliving": {"prek": "PK.SCI.LIFE", "k": "K-LS1-1", "1": "1-LS1-1", "2": "2-LS4-1"},
    "weather_seasons": {"prek": "PK.SCI.EARTH", "k": "K-ESS2-1", "1": "1-ESS1-2", "2": "2-ESS2-3"},
    "five_senses": {"prek": "PK.SCI.SENSES", "k": "K-LS1-1", "1": "1-LS1-1", "2": "2-LS4-1"},
    "animal_habitats": {"prek": "PK.SCI.LIFE", "k": "K-ESS3-1", "1": "1-LS1-1", "2": "2-LS4-1"},
    "plant_parts": {"prek": "PK.SCI.LIFE", "k": "K-LS1-1", "1": "1-LS1-1", "2": "2-LS2-1"},
    "sink_float": {"prek": "PK.SCI.PHYS", "k": "K-PS2-1", "1": "1-PS4-1", "2": "2-PS1-1"},
    "plant_life_cycle": {"prek": "PK.SCI.LIFE", "k": "K-LS1-1", "1": "1-LS1-2", "2": "2-LS2-1"},
}.items():
    for _b, _code in _std.items():
        STANDARDS.setdefault(_b, {}).setdefault(_t, _code)


def standard_for(t: str, band: str) -> str:
    """The default standard for a page type at a band ('' when the rulebook has none)."""
    return STANDARDS.get(band, {}).get(t, "")
