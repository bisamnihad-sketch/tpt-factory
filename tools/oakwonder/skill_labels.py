"""Complete, concise skill labels for badges, ribbons and skill tags.

A badge used to drop words from the end of a skill until it fit, which printed fragments such as
"Retell events in" and "Complete a counting" (build 0cd7fc57). Labels now come from here: the full
skill when it fits, otherwise a complete shorter phrase or the page type's own classroom label.
"""
from __future__ import annotations

import re

TYPE_LABELS = {
    "addition_pictures": "Addition", "animal_habitats": "Animal Habitats", "arrays": "Arrays",
    "beginning_sound": "Beginning Sounds", "bigger_smaller": "Comparing Sizes", "blends_cvce": "Blends & Magic E",
    "category_sort": "Sorting", "clock_time": "Telling Time", "color_by_code": "Color by Code",
    "compare_quantities": "Comparing Numbers", "compound_words": "Compound Words", "count_and_circle": "Counting",
    "count_and_write": "Counting", "count_money": "Counting Money", "crossword": "Crossword",
    "custom_svg": "Skill Practice", "digraph_sort": "Digraphs", "dot_to_dot": "Number Order",
    "fill_in_the_blank": "Sentence Completion", "find_and_color": "Visual Scanning", "five_senses": "Five Senses",
    "fix_sentence": "Sentence Editing", "friendly_letter": "Letter Writing", "hidden_picture": "Hidden Pictures",
    "how_to_writing": "How-To Writing", "label_picture": "Labeling Pictures", "letter_sound_write": "Letter Sounds",
    "list_writing": "List Writing", "living_nonliving": "Living Things", "logic_grid": "Logic Puzzles",
    "match_same": "Matching", "maze": "Number Mazes", "measure_length": "Measuring Length",
    "missing_numbers": "Number Order", "number_bonds": "Number Bonds", "number_line_jumps": "Number Lines",
    "opinion_writing": "Opinion Writing", "order_by_size": "Ordering by Size", "pattern_ab": "Patterns",
    "picture_graph": "Picture Graphs", "picture_sentence": "Sentence Writing", "plant_life_cycle": "Plant Life Cycle",
    "plant_parts": "Plant Parts", "position_words": "Position Words", "read_and_match": "Read and Match",
    "read_bar_graph": "Bar Graphs", "reading_comprehension": "Reading Comprehension", "rhyme": "Rhyming",
    "secret_code": "Secret Codes", "sentence_starter": "Sentence Writing", "sequence_123": "Sequencing",
    "shape_hunt": "Shapes", "sink_float": "Sink or Float", "spot_the_difference": "Spot the Difference",
    "story_retell": "Story Retelling", "subtraction_crossout": "Subtraction", "sudoku": "Sudoku",
    "syllable_clap": "Syllables", "ten_frames": "Ten Frames", "tens_ones": "Place Value",
    "trace_and_copy_words": "Handwriting", "trace_numbers": "Number Tracing", "trace_sentences": "Handwriting",
    "trace_shapes": "Shape Tracing", "trace_words": "Handwriting", "vowel_teams": "Vowel Teams",
    "weather_seasons": "Weather & Seasons", "word_problem": "Word Problems", "word_scramble": "Word Scrambles",
    "word_search": "Word Search",
}

# Short forms for tight tags (16 characters).
SHORT_LABELS = {
    "beginning_sound": "First Sounds", "bigger_smaller": "Sizes", "blends_cvce": "Blends",
    "compare_quantities": "Comparing", "compound_words": "Compounds", "fill_in_the_blank": "Vocabulary",
    "find_and_color": "Visual Skills", "fix_sentence": "Editing", "friendly_letter": "Letter Writing",
    "hidden_picture": "Hidden Objects", "how_to_writing": "How-To Writing", "label_picture": "Labeling",
    "measure_length": "Measuring", "opinion_writing": "Opinions", "order_by_size": "Size Order",
    "picture_sentence": "Sentences", "plant_life_cycle": "Life Cycles", "position_words": "Positions",
    "read_and_match": "Read & Match", "reading_comprehension": "Comprehension", "sentence_starter": "Sentences",
    "spot_the_difference": "Differences", "story_retell": "Retelling", "weather_seasons": "Weather",
    "word_scramble": "Scrambles", "animal_habitats": "Habitats", "living_nonliving": "Living Things",
    "number_line_jumps": "Number Lines",
}

# Keyword fallbacks when no page type is known.
KEYWORD_LABELS = [
    (r"retell|sequenc|first, next|story order", "Sequencing"),
    (r"comprehension|answer questions|key details|details in a story|main idea", "Comprehension"),
    (r"graph", "Graphs"), (r"subtract|take away", "Subtraction"), (r"\badd|sum\b", "Addition"),
    (r"number bond|part.part|part-whole", "Number Bonds"), (r"ten frame", "Ten Frames"),
    (r"place value|tens and ones", "Place Value"), (r"clock|tell time", "Telling Time"),
    (r"coin|money", "Money"), (r"maze|spatial path", "Mazes"), (r"pattern", "Patterns"),
    (r"shape", "Shapes"), (r"compar", "Comparing"), (r"measur|length", "Measuring"),
    (r"rhym", "Rhyming"), (r"syllab", "Syllables"), (r"digraph", "Digraphs"), (r"blend", "Blends"),
    (r"vowel", "Vowels"), (r"beginning sound|initial sound|letter sound|phonics", "Phonics"),
    (r"sight word", "Sight Words"), (r"vocab", "Vocabulary"), (r"spell", "Spelling"),
    (r"label", "Labeling"), (r"letter", "Letters"), (r"sort|categor", "Sorting"), (r"match", "Matching"),
    (r"numeral|number|count", "Numbers"), (r"sentence", "Sentences"), (r"opinion", "Opinions"),
    (r"trac|handwrit", "Handwriting"), (r"writ", "Writing"), (r"read|story|passage", "Reading"),
    (r"plant", "Plants"), (r"animal|habitat", "Animals"), (r"weather|season", "Weather"),
    (r"science|observ", "Science"),
]

DANGLING = {
    "a", "an", "the", "in", "of", "to", "for", "and", "or", "about", "into", "onto", "as", "their",
    "its", "every", "using", "than", "that", "which", "your", "my", "our", "&", "per", "via", "but",
}
_LETTER_A = re.compile(r"\b(?:short|long|letter|sound|vowel|uppercase|lowercase|capital)\s+a$", re.I)
_SPLIT = re.compile(r"\s*(?:[,;:(]|\s[-–—]\s|\s(?:and then|then|while|using|with|by|to|in order to|so that|and)\s)\s*", re.I)


def clean(text) -> str:
    s = " ".join(str(text or "").split()).strip(" -·•|:,;")
    if s.endswith(".") and not s.endswith(".."):
        s = s[:-1].rstrip()
    return s


def is_complete(label: str) -> bool:
    """False for an empty label, an ellipsis, or a phrase that stops on a joining word."""
    s = " ".join(str(label or "").split())
    if not s or s.endswith(("...", "…")) or s.endswith((",", ":", ";", "-", "(")):
        return False
    if s.endswith("/") and not re.search(r"/[^/\s]+/$", s):
        return False
    if _LETTER_A.search(s):
        return True
    last = s.split()[-1].lower().strip(".,;:!?")
    return last not in DANGLING


def type_label(atype: str = "", max_len: int | None = None) -> str:
    lbl = TYPE_LABELS.get(str(atype or ""), "")
    if lbl and max_len and len(lbl) > max_len:
        lbl = SHORT_LABELS.get(atype, lbl)
    return lbl if (not max_len or len(lbl) <= max_len) else ""


def keyword_label(text: str, max_len: int | None = None) -> str:
    for rx, lbl in KEYWORD_LABELS:
        if re.search(rx, text, re.I) and (not max_len or len(lbl) <= max_len):
            return lbl
    return ""


def concise(skill, max_len: int = 24, atype: str = "", fallback: str = "Practice") -> str:
    """A complete label of at most max_len characters. Never a mid-phrase fragment."""
    s = clean(skill)
    if not s:
        return type_label(atype, max_len) or fallback
    if len(s) <= max_len and is_complete(s):
        return s
    lbl = type_label(atype, max_len)
    if lbl:
        return lbl
    # the leading clause, when it stands on its own
    head = clean(_SPLIT.split(s, 1)[0])
    if head and head != s and len(head) <= max_len and len(head.split()) >= 2 and is_complete(head):
        return head
    return keyword_label(s, max_len) or fallback


def wrap(text: str, budget: int) -> list[str]:
    """Greedy word wrap; a word longer than the budget stays whole on its own line."""
    lines, cur = [], ""
    for w in str(text or "").split():
        trial = w if not cur else cur + " " + w
        if len(trial) <= budget or not cur:
            cur = trial
        else:
            lines.append(cur); cur = w
    if cur:
        lines.append(cur)
    return lines


def balanced(text: str, budget: int, n: int) -> list[str]:
    """Wrap into n lines of similar length."""
    words = str(text or "").split()
    if n == 2 and len(words) > 1:
        best = None
        for i in range(1, len(words)):
            a, b = " ".join(words[:i]), " ".join(words[i:])
            if len(a) <= budget and len(b) <= budget:
                score = max(len(a), len(b))
                if best is None or score < best[0]:
                    best = (score, [a, b])
        if best:
            return best[1]
    return wrap(text, budget)


def fit(text: str, width: float, start: int, floor: int, max_lines: int = 2, em: float = 0.58):
    """(size, lines) with the whole text inside width, or None when it cannot fit."""
    s = " ".join(str(text or "").split())
    for size in range(start, floor - 1, -1):
        budget = int(width / (size * em))
        if budget < 1:
            continue
        if len(s) <= budget:
            return size, [s]
        lines = wrap(s, budget)
        if len(lines) <= max_lines and all(len(x) <= budget for x in lines):
            return size, balanced(s, budget, len(lines))
    return None


def badge(skill, width: float, start: int = 19, floor: int = 12, max_lines: int = 2, em: float = 0.58,
          atype: str = "", fallback: str = "Practice", upper: bool = False):
    """Lay out a skill badge: (label, size, lines). The label is always a complete phrase."""
    s = clean(skill) or type_label(atype) or fallback
    cands = [s] if is_complete(s) else []
    tl = type_label(atype)
    if tl:
        cands.append(tl)
    head = clean(_SPLIT.split(s, 1)[0])
    if head and head != s and len(head.split()) >= 2 and is_complete(head):
        cands.append(head)
    kl = keyword_label(s)
    if kl:
        cands.append(kl)
    cands.append(fallback)
    for c in cands:
        shown = c.upper() if upper else c
        got = fit(shown, width, start, floor, max_lines, em)
        if got:
            return shown, got[0], got[1]
    shown = fallback.upper() if upper else fallback
    return shown, floor, [shown]
