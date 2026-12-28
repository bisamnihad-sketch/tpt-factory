"""iTPT v2 engine - template / mode registry (Milestone 1).

One record per canonical MODE. A mode is one fixed student task: a blueprint activity type plus, where the v1
task contract changes the task with the params, the variant (bigger vs smaller, clock read vs draw, ...).

Each record says:
  template        one of the 20 core templates that will own the deterministic renderer (Milestone 2)
  mode            canonical mode id
  activity_type   the blueprint / content.json activity type it renders
  grades          grade bands that may use it = rulebook.BAND_TYPES[band] membership (curriculum mechanics +
                  science + early-finisher puzzles), intersected with gradeband bans
  fields          strict typed field spec of the activity params (see schemas.py for the JSON Schema built from it)
  picture_policy  which picture keys the page draws and whether they must be nameable (mstheme.NAMES, one word)
  direction       canonical fixed student direction per grade band (aligned with tools/oakwonder/task_contract.py)
  response        what the child does (PreK may only circle / trace / color / match / connect / count)
  answer_rule     how the answer is determined (checked by validator.py)
  key_rule        what the answer key shows

Pure data + lookups. Importing this module has no side effects and never writes anything.
"""
from __future__ import annotations

import re

BANDS = ("prek", "k", "1", "2")
GRADE_ALIASES = {
    "prek": "prek", "pre-k": "prek", "pre k": "prek", "preschool": "prek", "pk": "prek",
    "k": "k", "kindergarten": "k", "kinder": "k",
    "1": "1", "1st": "1", "first": "1", "first grade": "1", "grade 1": "1",
    "2": "2", "2nd": "2", "second": "2", "second grade": "2", "grade 2": "2",
}


def norm_grade(grade) -> str | None:
    if isinstance(grade, (list, tuple)):
        grade = grade[0] if grade else None
    g = str(grade or "").strip().lower()
    return GRADE_ALIASES.get(g)


# rulebook.BAND_TYPES (copied, so the registry never imports the v1 planner stack). tests check they still agree.
SCIENCE_TYPES = ("living_nonliving", "weather_seasons", "five_senses", "animal_habitats", "plant_parts",
                 "sink_float", "plant_life_cycle")
BAND_TYPES = {
    "prek": ["count_and_circle", "trace_numbers", "pattern_ab", "color_by_code", "match_same",
              "category_sort", "trace_words", "trace_shapes", "bigger_smaller", "dot_to_dot",
              "find_and_color", "order_by_size", "sequence_123", "trace_and_copy_words", "trace_sentences",
              "label_picture", "maze", "rhyme", "sudoku", "hidden_picture", "spot_the_difference"],
    "k": ["count_and_circle", "count_and_write", "trace_numbers", "ten_frames", "addition_pictures",
          "subtraction_crossout", "number_bonds", "missing_numbers", "compare_quantities", "color_by_code",
          "category_sort", "trace_words", "trace_and_copy_words", "trace_sentences", "letter_sound_write",
          "syllable_clap", "label_picture", "picture_sentence", "read_and_match", "reading_comprehension",
          "story_retell", "fill_in_the_blank", "word_search", "picture_graph", "shape_hunt", "beginning_sound",
          "position_words", "maze", "rhyme", "sudoku", "crossword", "word_scramble", "secret_code",
          "hidden_picture", "spot_the_difference", "logic_grid"],
    "1": ["count_and_write", "ten_frames", "addition_pictures", "subtraction_crossout", "number_line_jumps",
          "number_bonds", "missing_numbers", "compare_quantities", "color_by_code", "category_sort",
          "sequence_123", "trace_sentences", "trace_and_copy_words", "letter_sound_write", "syllable_clap",
          "label_picture", "sentence_starter", "list_writing", "picture_sentence", "how_to_writing",
          "opinion_writing", "fix_sentence", "friendly_letter", "reading_comprehension", "read_and_match",
          "fill_in_the_blank", "word_search", "picture_graph", "clock_time", "tens_ones", "measure_length",
          "digraph_sort", "shape_hunt", "maze", "word_problem", "blends_cvce", "sudoku", "crossword",
          "word_scramble", "secret_code", "hidden_picture", "spot_the_difference", "logic_grid"],
    "2": ["addition_pictures", "subtraction_crossout", "number_line_jumps", "number_bonds", "missing_numbers",
          "compare_quantities", "sequence_123", "sentence_starter", "list_writing", "picture_sentence",
          "how_to_writing", "opinion_writing", "fix_sentence", "friendly_letter", "reading_comprehension",
          "fill_in_the_blank", "word_search", "label_picture", "clock_time", "measure_length", "digraph_sort",
          "count_money", "arrays", "read_bar_graph", "compound_words", "maze", "word_problem", "blends_cvce",
          "vowel_teams", "sudoku", "crossword", "word_scramble", "secret_code", "hidden_picture",
          "spot_the_difference", "logic_grid"],
}
for _b in BAND_TYPES:
    BAND_TYPES[_b] = BAND_TYPES[_b] + [t for t in SCIENCE_TYPES if t not in BAND_TYPES[_b]]

PUZZLE_MODES = ("sudoku", "crossword", "word_scramble", "secret_code", "hidden_picture", "spot_the_difference",
                "logic_grid")

# Names the planner / older drafts use for a type that exists under another name (rulebook.ALIASES + puzzle canon).
# Resolving an alias keeps the SAME activity; it is never a swap to a different task.
ALIASES = {
    "number_tracing": "trace_numbers", "trace_number": "trace_numbers", "tracing_numbers": "trace_numbers",
    "visual_match": "match_same", "matching": "match_same", "match_pictures": "match_same",
    "number_sequence": "sequence_123", "sequencing": "sequence_123", "sequence": "sequence_123",
    "letter_sort": "category_sort", "sorting": "category_sort", "sort": "category_sort",
    "color_by_letter": "color_by_code", "color_by_number": "color_by_code", "mystery_picture": "color_by_code",
    "counting_patterns": "pattern_ab", "patterns": "pattern_ab", "ab_patterns": "pattern_ab",
    "letter_tracing": "trace_words", "trace_letters": "trace_words", "word_tracing": "trace_words",
    "count_circle": "count_and_circle", "counting": "count_and_circle",
    "shape_tracing": "trace_shapes", "trace_shape": "trace_shapes", "connect_the_dots": "dot_to_dot",
    "big_small": "bigger_smaller", "size_order": "order_by_size", "i_spy": "find_and_color",
    "picture_sentences": "picture_sentence", "how_to": "how_to_writing",
    "procedural_writing": "how_to_writing", "opinion": "opinion_writing",
    "edit_sentences": "fix_sentence", "sentence_editing": "fix_sentence",
    "letter_writing": "friendly_letter", "maze_puzzle": "maze", "word_find": "word_search",
    "picture_sudoku": "sudoku", "number_sudoku": "sudoku", "crossword_puzzle": "crossword",
    "unscramble": "word_scramble", "cryptogram": "secret_code", "code_breaker": "secret_code",
    "hidden_pictures": "hidden_picture", "hidden_objects": "hidden_picture", "find_hidden": "hidden_picture",
    "spot_difference": "spot_the_difference", "find_differences": "spot_the_difference", "logic_puzzle": "logic_grid",
}

# gradeband.BANDS number limits
NUMBER_CAP = {"prek": 5, "k": 10, "1": 20, "2": 100}
LEGACY_NUMBER_CAP = {"prek": 10, "k": 20, "1": 100, "2": 1000}
CHOICE_CAP = {"prek": 5, "k": 10, "1": 20, "2": 100}
DOTS_CAP = {"prek": 5, "k": 10, "1": 20, "2": 20}

TEMPLATES = {
    "counting": "Counting & number writing",
    "tracing": "Tracing & fine motor",
    "comparing": "Comparing & ordering by size / quantity",
    "patterns": "Patterns",
    "sorting_matching": "Sorting, matching & visual search",
    "add_sub_bonds": "Addition, subtraction & number bonds",
    "sequences": "Number sequences & story order",
    "place_value_measure": "Place value, time, money, length & arrays",
    "graphs": "Graphs & data",
    "word_problems": "Word problems",
    "shapes_position": "Shapes & position words",
    "sound_awareness": "Phonological awareness & letter sounds",
    "word_patterns_search": "Word patterns, spelling patterns & word search",
    "labeling_cloze": "Labeling & cloze",
    "read_match": "Read and match / picture sentences",
    "reading": "Reading comprehension & retell",
    "writing": "Writing",
    "puzzles": "Puzzles & color by code",
    "science": "Early science",
    "custom_svg": "Guarded custom SVG fallback",
}

TYPE_TEMPLATE = {
    "count_and_circle": "counting", "count_and_write": "counting", "ten_frames": "counting",
    "trace_numbers": "tracing", "trace_shapes": "tracing", "dot_to_dot": "tracing", "trace_words": "tracing",
    "trace_and_copy_words": "tracing", "trace_sentences": "tracing",
    "compare_quantities": "comparing", "bigger_smaller": "comparing", "order_by_size": "comparing",
    "pattern_ab": "patterns",
    "category_sort": "sorting_matching", "match_same": "sorting_matching", "find_and_color": "sorting_matching",
    "addition_pictures": "add_sub_bonds", "subtraction_crossout": "add_sub_bonds", "number_bonds": "add_sub_bonds",
    "number_line_jumps": "add_sub_bonds",
    "missing_numbers": "sequences", "sequence_123": "sequences",
    "tens_ones": "place_value_measure", "clock_time": "place_value_measure", "count_money": "place_value_measure",
    "measure_length": "place_value_measure", "arrays": "place_value_measure",
    "picture_graph": "graphs", "read_bar_graph": "graphs",
    "word_problem": "word_problems",
    "shape_hunt": "shapes_position", "position_words": "shapes_position",
    "beginning_sound": "sound_awareness", "letter_sound_write": "sound_awareness", "syllable_clap": "sound_awareness",
    "rhyme": "sound_awareness",
    "digraph_sort": "word_patterns_search", "blends_cvce": "word_patterns_search",
    "compound_words": "word_patterns_search", "vowel_teams": "word_patterns_search", "word_search": "word_patterns_search",
    "label_picture": "labeling_cloze", "fill_in_the_blank": "labeling_cloze",
    "read_and_match": "read_match", "picture_sentence": "read_match",
    "reading_comprehension": "reading", "story_retell": "reading",
    "sentence_starter": "writing", "list_writing": "writing", "opinion_writing": "writing",
    "how_to_writing": "writing", "friendly_letter": "writing", "fix_sentence": "writing",
    "maze": "puzzles", "color_by_code": "puzzles", "sudoku": "puzzles", "crossword": "puzzles",
    "word_scramble": "puzzles", "secret_code": "puzzles", "hidden_picture": "puzzles", "spot_the_difference": "puzzles",
    "logic_grid": "puzzles",
    **{t: "science" for t in SCIENCE_TYPES},
    "custom_svg": "custom_svg",
}


# ---- field spec helpers ---------------------------------------------------------------------------------------
def F(t, req=False, **kw):
    d = {"type": t, "required": req}
    d.update(kw)
    return d


INT = "int"
NUM = "number"
STR = "str"
BOOL = "bool"
PIC = "picture"
WORD = "word"
ANY = "any"


def L(item, req=False, min_items=1, max_items=None):
    d = {"type": "list", "required": req, "items": item, "min_items": min_items}
    if max_items:
        d["max_items"] = max_items
    return d


def O(fields, req=False):
    return {"type": "object", "required": req, "fields": fields}


ART = F(PIC)
COUNT_ITEM = {"art": ART, "count": F(INT, True, min=0)}

# picture policies
P_NONE = {"uses_pictures": False, "fields": [], "one_word_name": False, "in_names": False}


def PP(*fields, one_word=False, in_names=False):
    return {"uses_pictures": True, "fields": list(fields), "one_word_name": one_word, "in_names": in_names or one_word}


def _grades(t):
    return tuple(b for b in BANDS if t in BAND_TYPES[b]) or BANDS


def M(mode, activity_type, fields, direction, response, answer_rule, key_rule, picture_policy=P_NONE,
      grades=None, aliases=None, variant=None):
    if isinstance(direction, str):
        direction = {b: direction for b in BANDS}
    else:
        base = direction.get("*", "")
        direction = {b: direction.get(b, base) for b in BANDS}
    return {
        "template": TYPE_TEMPLATE[activity_type],
        "mode": mode,
        "activity_type": activity_type,
        "variant": variant or {},
        "grades": tuple(grades) if grades else _grades(activity_type),
        "fields": fields,
        "aliases": aliases or {},
        "picture_policy": picture_policy,
        "direction": direction,
        "response": tuple(response),
        "answer_rule": answer_rule,
        "key_rule": key_rule,
    }


_MODES = [
    # ---------------- counting
    M("count_and_circle", "count_and_circle", {
        "items": L(O({"art": ART, "count": F(INT, True, min=0), "choices": L(F(INT, min=0), True, 2, 5)})),
        "groups": L(O({"art": ART, "count": F(INT, min=0), "choices": L(F(INT, min=0), False, 2, 5)})),
        "art": ART,
    }, "Count the pictures. Circle how many.", ["count", "circle"],
        "answer = count; choices must be non-empty, distinct and contain count",
        "circle the choice equal to count", PP("items[].art", "art")),
    M("count_and_write", "count_and_write", {
        "items": L(O({"art": ART, "count": F(INT, True, min=0), "answer": F(INT)}), True),
        "art": ART,
    }, "Count the pictures. Write how many.", ["count", "write"],
        "answer (when given) = count", "write count", PP("items[].art", "art")),
    M("ten_frames", "ten_frames", {
        "items": L(O({"art": ART, "count": F(INT, True, min=0), "answer": F(INT)}), True),
        "art": ART,
    }, "Count the ten frame. Write the number.", ["count", "write"],
        "answer (when given) = count; count fits the frames (<= 20)", "write count", PP("items[].art", "art")),
    # ---------------- tracing
    M("trace_numbers", "trace_numbers", {
        "numbers": L({"type": "int_or_obj"}),
        "items": L(O({"number": F(INT), "dots": F(INT)})),
        "counts": L(F(INT)),
        "dots": {"type": "any"},
        "art": ART,
    }, "Trace each dotted number.", ["trace"],
        "every number is a numeral within the grade range", "no key (the dotted model is printed)", PP("art")),
    M("trace_shapes", "trace_shapes", {
        "shapes": L(F(STR), True), "rows": F(INT), "per_row": F(INT), "art": ART,
    }, "Trace each dotted shape.", ["trace"], "every shape is a known shape name", "no key", PP("art")),
    M("dot_to_dot", "dot_to_dot", {
        "picture": F(PIC), "art": ART, "max_num": F(INT, False, min=2),
        "dots": L(O({"x": F(NUM), "y": F(NUM), "n": {"type": "int_or_str"}})),
        "word_bank": L(F(WORD)),
    }, "Connect the dots in number order.", ["connect"],
        "dots numbered 1..n without gaps, n within the band dot cap", "lines join 1..n in order", PP("picture", "art"),
        aliases={"picture": "art"}),
    M("trace_words", "trace_words", {
        "words": L({"type": "word_or_obj"}, True), "copy": F(BOOL), "art": ART,
    }, "Trace each dotted word.", ["trace"], "every word is non-empty letters", "no key", PP("words[].art", "art")),
    M("trace_and_copy_words", "trace_and_copy_words", {
        "words": L({"type": "word_or_obj"}, True), "copy": F(BOOL), "art": ART,
    }, "Trace each word, then copy it on the line below.", ["trace", "copy"],
        "every word is non-empty letters", "copied words match the models", PP("words[].art", "art")),
    M("trace_sentences", "trace_sentences", {
        "sentences": L({"type": "sentence_or_obj"}), "items": L({"type": "sentence_or_obj"}),
        "copy": F(BOOL), "writing_prompt": F(STR), "writing_lines": F(INT), "art": ART,
    }, "Trace each dotted sentence.", ["trace"], "every sentence is non-empty text", "no key", PP("sentences[].art", "art")),
    M("trace_sentences_copy", "trace_sentences", {
        "sentences": L({"type": "sentence_or_obj"}), "items": L({"type": "sentence_or_obj"}),
        "copy": F(BOOL), "writing_prompt": F(STR), "writing_lines": F(INT), "art": ART,
    }, "Trace each sentence, then copy it on the line below.", ["trace", "copy"],
        "every sentence is non-empty text", "copied sentences match the models", PP("sentences[].art", "art"),
        variant={"copy": True}),
    # ---------------- comparing
    M("compare_quantities", "compare_quantities", {
        "items": L(O({"left_art": F(PIC), "left_count": F(INT, True, min=0), "right_art": F(PIC),
                      "right_count": F(INT, True, min=0), "answer": F(STR)}), True),
        "ask": F(STR), "art": ART,
    }, {"*": "Compare the groups. Write <, > or = in the circle.",
        "prek": "Count each group. Circle the group that has more."},
      ["compare", "circle_or_write"],
      "symbol = '<' if left < right, '>' if left > right, '=' if equal; answer (when given) agrees",
      "write the symbol (PreK: circle the larger group)", PP("items[].left_art", "items[].right_art", "art")),
    M("bigger_smaller_bigger", "bigger_smaller", {
        "ask": F(STR), "items": L(O({"art": ART, "ask": F(STR), "bigger_side": F(STR, False, enum=["left", "right"])}), True),
    }, "Circle the bigger picture in each pair.", ["circle"],
      "answer side = bigger_side", "circle the bigger picture", PP("items[].art"), variant={"ask": "bigger"}),
    M("bigger_smaller_smaller", "bigger_smaller", {
        "ask": F(STR), "items": L(O({"art": ART, "ask": F(STR), "bigger_side": F(STR, False, enum=["left", "right"])}), True),
    }, "Circle the smaller picture in each pair.", ["circle"],
      "answer side = opposite of bigger_side", "circle the smaller picture", PP("items[].art"), variant={"ask": "smaller"}),
    M("bigger_smaller_mixed", "bigger_smaller", {
        "ask": F(STR), "items": L(O({"art": ART, "ask": F(STR, True, enum=["bigger", "smaller"]),
                                     "bigger_side": F(STR, False, enum=["left", "right"])}), True),
    }, "Read each word. Circle the bigger or smaller picture.", ["circle"],
      "each row names its own ask", "circle per row ask", PP("items[].art"), variant={"ask": "mixed"}),
    M("order_by_size", "order_by_size", {
        "items": L(O({"art": ART, "order": L(F(INT)), "sizes": L(F(STR))}), True),
        "size_words": L(F(STR)), "size_boxes": F(INT), "art": ART,
    }, "Draw a line from each picture to its size.", ["match"],
      "order is a permutation of the size positions", "line from each picture to its size box", PP("items[].art", "art")),
    # ---------------- patterns
    M("pattern_ab", "pattern_ab", {
        "rows": L(O({"seq": L(F(PIC), True, 3), "choices": L(F(PIC), True, 2),
                     "answer": F(PIC, True)}), True), "art": ART,
    }, "Circle the picture that comes next.", ["circle"],
      "answer = next element of the repeating unit; answer is one of choices; choices distinct",
      "circle the answer", PP("rows[].seq[]", "rows[].choices[]", "rows[].answer")),
    # ---------------- sorting / matching
    M("category_sort", "category_sort", {
        "categories": L(F(STR), True, 2, 4),
        "items": L(O({"art": ART, "label": F(STR), "word": F(STR), "category": F(STR, True)}), True, 2),
        "cue_art": {"type": "picture_or_list"}, "sample": {"type": "any"}, "art": ART,
    }, "Circle the group for each picture.", ["circle", "sort"],
      "every item category is one of categories; every category is used",
      "mark each item's category", PP("items[].art", "cue_art", "art")),
    M("match_same", "match_same", {
        "art": L(F(PIC), True, 2), "order": L(F(INT)),
    }, "Draw a line to the same picture.", ["match"],
      "pictures distinct; order (when given) is a permutation", "line each left picture to its identical right picture",
      PP("art[]")),
    M("find_and_color", "find_and_color", {
        "target_art": F(PIC), "find": F(PIC), "art": ART, "others": L(F(PIC)), "distractors": L(F(PIC)),
        "count": F(INT, False, min=1), "size": F(INT), "seed": F(INT), "grid": L(F(PIC)),
        "answer": F(INT), "choices": L(F(INT)), "answer_choices": L(F(INT)),
    }, "Color every {target}. Circle how many.", ["color", "circle", "count"],
      "target not among distractors; grid (when given) holds count targets; answer (when given) = count",
      "colored targets and the circled count", PP("target_art", "find", "others[]", "distractors[]", "grid[]")),
    # ---------------- add / sub / bonds
    M("addition_pictures", "addition_pictures", {
        "items": L(O({"art": ART, "art_b": F(PIC), "a": F(INT, True, min=0), "b": F(INT, True, min=0),
                      "answer": F(INT)}), True),
        "answers": L(F(INT)), "writing_prompt": F(STR), "sample_answer": F(STR), "art": ART,
    }, "Add the two groups. Write how many in all.", ["write"],
      "answer (when given) = a + b; answers[] (when given) lists the sums", "write a + b", PP("items[].art", "items[].art_b")),
    M("subtraction_crossout", "subtraction_crossout", {
        "items": L(O({"art": ART, "total": F(INT, True, min=0), "take_away": F(INT, True, min=0), "answer": F(INT),
                      "check": F(STR)}), True),
        "answers": L(F(INT)), "art": ART,
    }, "Cross out the pictures taken away. Write how many are left.", ["cross_out", "write"],
      "take_away <= total; answer (when given) = total - take_away", "crossed-out pictures and total - take_away",
      PP("items[].art")),
    M("number_bonds", "number_bonds", {
        "items": L(O({"whole": F(INT, True, min=0), "part1": F(INT, True, min=0), "part2": F(INT, True, min=0),
                      "missing": F(STR, False, enum=["whole", "part1", "part2"]), "answer": F(INT),
                      "equation": F(STR), "art": ART}), True),
        "answers": L(F(INT)), "art": ART,
    }, "Write the missing number in each number bond.", ["write"],
      "part1 + part2 = whole; answer (when given) = the missing value", "write the missing value", PP("items[].art")),
    M("number_line_jumps", "number_line_jumps", {
        "max_num": F(INT, False, min=1),
        "items": L(O({"a": F(INT, True), "b": F(INT, True, min=0), "op": F(STR, False, enum=["+", "-", "add", "subtract"]),
                      "answer": F(INT), "art": ART}), True),
        "answers": L(F(INT)), "art": ART,
    }, "Hop on the number line. Write the answer.", ["write"],
      "answer = a + b or a - b by op; result >= 0 and within max_num", "write the landing number", PP("items[].art")),
    # ---------------- sequences
    M("missing_numbers", "missing_numbers", {
        "rows": L({"type": "row_or_obj"}, True), "answers": L({"type": "any"}), "art": ART,
    }, "Write the missing numbers.", ["write"],
      "each row is an arithmetic sequence with at least one gap; answers (when given) fill the gaps",
      "write the missing numbers", PP("rows[].art", "art")),
    M("sequence_123", "sequence_123", {
        "rows": L({"type": "any"}, True), "scripts": L(F(STR)), "number_bank": L({"type": "any"}),
        "cue_art": F(PIC), "teacher_read": {"type": "any"}, "art": ART,
    }, "Write 1, 2, 3 to put the pictures in order.", ["write", "order"],
      "each row has three pictures whose order numbers are 1, 2, 3", "pictures numbered 1, 2, 3",
      PP("rows[][]", "cue_art")),
    # ---------------- place value / measure
    M("tens_ones", "tens_ones", {
        "items": L(O({"tens": F(INT, True, min=0), "ones": F(INT, True, min=0), "number": F(INT),
                      "add_tens": F(INT), "add_ones": F(INT), "addend": F(INT), "total_tens": F(INT),
                      "total_ones": F(INT), "answer": F(INT), "art": ART}), True),
        "answers": L(F(INT)), "art": ART,
    }, "Write the tens, the ones and the number.", ["write"],
      "number = 10*tens + ones; ones digits 0-9; addition variants add correctly", "write tens, ones and the number",
      PP("items[].art")),
    M("clock_time_read", "clock_time", {
        "items": L(O({"hour": F(INT, True, min=1, max=12), "minute": F(INT, True, min=0, max=59), "answer": F(STR)}), True),
        "mode": F(STR), "art": ART,
    }, "Read each clock. Write the time.", ["write"],
      "answer (when given) = H:MM of hour/minute; minutes on 0/30 (grade 1) or fives (grade 2)", "write the time",
      PP("art"), variant={"mode": "read"}),
    M("clock_time_draw", "clock_time", {
        "items": L(O({"hour": F(INT, True, min=1, max=12), "minute": F(INT, True, min=0, max=59), "answer": F(STR)}), True),
        "mode": F(STR), "art": ART,
    }, "Draw the hands on each clock to show the time.", ["draw"],
      "hour/minute valid; minutes on 0/30 (grade 1) or fives (grade 2)", "draw the hands at the given time",
      PP("art"), variant={"mode": "draw"}),
    M("count_money", "count_money", {
        "items": L(O({"coins": L(F(STR), True), "total": F(INT), "answer": F(INT), "art": ART}), True),
        "answers": L(F(INT)), "art": ART,
    }, "Count the coins. Write the total in cents.", ["write"],
      "total (when given) = sum of coin values", "write the total in cents", PP("items[].art")),
    M("measure_length", "measure_length", {
        "items": L(O({"art": ART, "length": F(INT, True, min=1), "answer": F(INT)}), True),
        "unit": F(STR), "answers": L(F(INT)), "art": ART,
    }, "Count the cubes. Write how long each picture is.", ["write"],
      "answer (when given) = length", "write the length", PP("items[].art")),
    M("arrays", "arrays", {
        "items": L(O({"rows": F(INT, True, min=1), "cols": F(INT, True, min=1), "repeated": F(STR),
                      "total": F(INT), "answer": F(INT), "art": ART}), True),
        "answers": L(F(INT)), "art": ART,
    }, "Write the rows, columns, repeated addition and total.", ["write"],
      "total = rows * cols; repeated addition (when given) adds cols, rows times", "write rows, columns, repeated addition, total",
      PP("items[].art")),
    # ---------------- graphs
    M("picture_graph", "picture_graph", {
        "categories": L(O({"art": ART, "label": F(STR, True), "count": F(INT, True, min=0)}), True, 2),
        "seed": F(INT), "most": F(STR), "least": F(STR), "question": F(STR), "questions": L({"type": "any"}),
        "answers": {"type": "any"}, "art": ART,
    }, "Color one box for each picture. Circle the one with the most.", ["color", "circle"],
      "most (when given) = unique category with the largest count; least = unique smallest", "colored boxes; most circled",
      PP("categories[].art")),
    M("read_bar_graph", "read_bar_graph", {
        "categories": L(O({"label": F(STR, True), "value": F(INT, True, min=0), "art": ART}), True, 2),
        "title": F(STR), "graph_title": F(STR), "questions": L({"type": "question"}), "answers": L({"type": "any"}),
        "unit": F(INT), "art": ART,
    }, "Read the bar graph. Write each answer.", ["read", "write"],
      "each question has an answer; most/fewest/how many/how many more/in all answers agree with the bars",
      "write each answer", PP("categories[].art")),
    # ---------------- word problems
    M("word_problem", "word_problem", {
        "items": L(O({"story": F(STR, True), "answer": {"type": "int_or_str", "required": True}, "art": ART,
                      "unit": F(STR)}), True),
    }, "Read each story problem. Solve it and write the answer.", ["read", "write"],
      "answer agrees with the numbers in the story (join / take away / missing part) when the story is decidable",
      "write the answer", PP("items[].art")),
    # ---------------- shapes / position
    M("shape_hunt", "shape_hunt", {
        "rows": L(O({"target": F(STR, True), "shapes": L(F(STR), True, 2), "seed": F(INT)}), True),
        "target": F(STR), "seed": F(INT), "art": ART,
    }, "Circle every shape that matches the one in the box.", ["circle"],
      "target appears at least once in its row", "circle every shape equal to target", PP("art")),
    M("position_words", "position_words", {
        "items": L(O({"art": ART, "ref_art": F(PIC), "position": F(STR, True), "word": F(STR),
                      "choices": L({"type": "any"})}), True),
        "read_aloud": F(BOOL), "teacher_read": F(BOOL), "answers": L({"type": "any"}), "art": ART,
    }, "Read the word. Circle the picture that shows it.", ["circle"],
      "position is a known position word; choices (when given) contain the position exactly once",
      "circle the picture showing the position", PP("items[].art", "items[].ref_art")),
    # ---------------- sound awareness
    M("beginning_sound", "beginning_sound", {
        "rows": L(O({"letter": F(STR), "sound": F(STR), "items": L({"type": "any"}, True, 2)}), True),
        "sound": F(STR), "answers": L({"type": "any"}), "art": ART,
    }, "Circle every picture that starts with the letter.", ["circle"],
      "each row has a letter and at least one picture whose word starts with it; yes/no flags agree with the word",
      "circle the matching pictures", PP("rows[].items[].art")),
    M("letter_sound_write_first", "letter_sound_write", {
        "items": L(O({"art": ART, "word": F(WORD), "answer": F(STR), "pos": F(STR), "choices": L(F(STR))}), True),
        "pos": F(STR), "letter_bank": L(F(STR)), "model": {"type": "any"}, "word_frame": F(BOOL), "art": ART,
    }, "Write the first letter of each picture's name.", ["write"],
      "answer (when given) = first letter of word", "write the first letter", PP("items[].art")),
    M("letter_sound_write_last", "letter_sound_write", {
        "items": L(O({"art": ART, "word": F(WORD), "answer": F(STR), "pos": F(STR), "choices": L(F(STR))}), True),
        "pos": F(STR), "letter_bank": L(F(STR)), "model": {"type": "any"}, "word_frame": F(BOOL), "art": ART,
    }, "Write the last letter of each picture's name.", ["write"],
      "answer (when given) = last letter of word", "write the last letter", PP("items[].art"),
      variant={"pos": "last"}),
    M("letter_sound_write_missing", "letter_sound_write", {
        "items": L(O({"art": ART, "word": F(WORD), "answer": F(STR), "pos": F(STR), "choices": L(F(STR))}), True),
        "pos": F(STR), "letter_bank": L(F(STR)), "model": {"type": "any"}, "word_frame": F(BOOL), "art": ART,
    }, "Write the missing letter in each word.", ["write"],
      "answer letters occur in the word; choices (when given) contain the answer", "write the missing letters",
      PP("items[].art"), variant={"pos": "mixed"}),
    M("syllable_clap", "syllable_clap", {
        "items": L(O({"art": ART, "word": F(WORD, True), "syllables": F(INT, True, min=1, max=6)}), True),
        "number_bank": L(F(INT)), "example": {"type": "any"}, "answers": L(F(INT)), "art": ART,
    }, "Clap each word. Write how many syllables.", ["write"],
      "syllables is 1-6; answers (when given) list the counts", "write the syllable count", PP("items[].art")),
    M("rhyme", "rhyme", {
        "rows": L(O({"word": F(WORD), "art": ART, "choices": L({"type": "any"}, True, 2), "answer": F(WORD)}), True),
    }, "Circle the picture that rhymes.", ["circle"],
      "exactly one choice rhymes (rhyme flag) and answer (when given) names it",
      "circle the rhyming choice", PP("rows[].art", "rows[].choices[].art")),
    # ---------------- word patterns
    M("digraph_sort", "digraph_sort", {
        "digraphs": L(F(STR), True, 2, 4), "words": L({"type": "word_or_obj"}, True, 2), "art": ART,
    }, "Write each word under its digraph.", ["write", "sort"],
      "each word contains exactly one of the digraphs", "words written under their digraph", PP("art")),
    M("blends_cvce_blend", "blends_cvce", {
        "mode": F(STR), "items": L(O({"word": F(WORD, True), "answer": F(STR, True), "art": ART, "choices": L(F(STR))}), True),
        "bank": L(F(STR)), "art": ART,
    }, "Write the blend that finishes each word.", ["write"],
      "answer is part of the word; bank/choices (when given) contain it", "write the blend", PP("items[].art"),
      variant={"mode": "blend"}),
    M("blends_cvce_silent_e", "blends_cvce", {
        "mode": F(STR), "items": L(O({"word": F(WORD, True), "answer": F(STR, True), "art": ART, "choices": L(F(STR))}), True),
        "bank": L(F(STR)), "art": ART,
    }, "Write the silent e to finish each word.", ["write"],
      "word ends in silent e; answer is e or the vowel pattern", "write the silent e", PP("items[].art"),
      variant={"mode": "cvce"}),
    M("compound_words", "compound_words", {
        "items": L(O({"a": F(WORD, True), "b": F(WORD, True), "word": F(WORD), "answer": F(WORD), "meaning": F(STR),
                      "art_a": F(PIC), "art_b": F(PIC), "art": ART}), True),
    }, "Put the two words together. Write the compound word.", ["write"],
      "word/answer (when given) = a + b", "write a + b", PP("items[].art_a", "items[].art_b", "items[].art")),
    M("vowel_teams", "vowel_teams", {
        "items": L(O({"word": F(WORD, True), "misspell": F(WORD), "choices": L(F(STR)), "art": ART}), True),
    }, "Circle the correct spelling, then write the word.", ["circle", "write"],
      "misspell differs from word; choices (when given) contain word exactly once", "circle the correct spelling",
      PP("items[].art")),
    M("word_search", "word_search", {
        "words": L({"type": "word_or_obj"}), "word_bank": L({"type": "any"}), "bank": L({"type": "any"}),
        "size": F(INT, False, min=4, max=15), "grid": {"type": "grid_or_int"}, "seed": F(INT),
        "answers": L({"type": "any"}), "art": ART,
    }, "Find and circle each word in the grid.", ["find", "circle"],
      "every word appears in the grid (when a grid is given); words non-empty", "circle each word in the grid",
      PP("word_bank[].art", "art")),
    # ---------------- labeling / cloze
    M("label_picture", "label_picture", {
        "items": L(O({"art": F(PIC, True), "answer": F(WORD), "word": F(WORD), "label": F(WORD)}), True),
        "word_bank": L({"type": "any"}), "bank": L({"type": "any"}), "words": L({"type": "any"}),
        "picture_word_bank": L({"type": "any"}), "answers": L({"type": "any"}), "art": ART,
    }, "Use the word bank. Write each picture's name.", ["write"],
      "each picture has a one-word name (mstheme.NAMES); answer (when given) equals that name; bank contains every answer",
      "write each picture's name", PP("items[].art", one_word=True)),
    M("fill_in_the_blank", "fill_in_the_blank", {
        "items": L(O({"sentence": F(STR), "before": F(STR), "after": F(STR), "answer": F(WORD, True),
                      "choices": L(F(STR)), "art": ART}), True),
        "bank": L({"type": "any"}), "word_bank": L({"type": "any"}), "mode": F(STR), "art": ART,
    }, "Use the word bank. Write the missing word.", ["write"],
      "answer non-empty and in the bank/choices when a bank is given", "write the missing word", PP("items[].art")),
    # ---------------- read and match
    M("read_and_match", "read_and_match", {
        "items": L(O({"sentence": F(STR), "text": F(STR), "art": F(PIC), "picture": F(PIC)})),
        "pairs": L(O({"text": F(STR), "sentence": F(STR), "foil": F(STR), "art": F(PIC)})),
        "sentences": L({"type": "any"}), "order": L(F(INT)), "answers": L({"type": "any"}), "art": ART,
    }, "Read each sentence. Draw a line to its picture.", ["read", "match"],
      "each sentence names its picture (full name or head noun, multi-word names allowed) and no other picture on the page",
      "line from each sentence to its picture", PP("items[].art", "pairs[].art")),
    M("picture_sentence", "picture_sentence", {
        "items": L(O({"art": ART, "word": F(WORD), "sample": F(STR)}), True), "words": L({"type": "any"}), "art": ART,
    }, "Write a sentence about each picture.", ["write"],
      "each item has a picture; sample (when given) is a complete sentence", "sample sentences", PP("items[].art")),
    # ---------------- reading
    M("reading_comprehension", "reading_comprehension", {
        "passage": {"type": "passage"}, "title": F(STR),
        "questions": L({"type": "question"}, True), "art": ART,
    }, "Read the story. Circle each answer.", ["read", "circle"],
      "passage non-empty; every choice/yes-no question has non-empty choices and an answer among them",
      "circle each correct choice", PP("art")),
    M("story_retell", "story_retell", {
        "passage": {"type": "passage"}, "events": L({"type": "any"}, True, 3), "order": L({"type": "any"}),
        "questions": L({"type": "question"}), "art": ART,
    }, "Read the story. Number the events in order.", ["read", "order"],
      "events non-empty; order (when given) is a permutation of 1..n; questions answerable",
      "events numbered in story order", PP("art")),
    # ---------------- writing
    M("sentence_starter", "sentence_starter", {
        "starter": F(STR), "problem": F(STR), "words": L({"type": "any"}), "sample_sentences": L(F(STR)),
        "lines": F(INT), "draw_box": F(BOOL), "strategy_steps": L(F(STR)), "sample_answer": F(STR),
        "response_lines": F(INT), "art": ART,
    }, "Use the word bank. Finish the sentence.", ["write"],
      "a starter is given; sample sentences (when given) are non-empty", "sample sentences", PP("words[].art", "art")),
    M("list_writing", "list_writing", {
        "lines": F(INT, False, min=1), "sample_list": L(F(STR)), "heading": F(STR), "bank": L({"type": "any"}),
        "words": L({"type": "any"}), "title_line": F(BOOL), "numbered": F(BOOL), "art": ART,
    }, "Use the word bank. Write your list.", ["write"],
      "sample list (when given) is non-empty", "sample list", PP("art")),
    M("opinion_writing", "opinion_writing", {
        "prompt": F(STR, True), "choices": L(F(STR), True, 2, 3), "words": L({"type": "any"}),
        "sample": {"type": "any"}, "art": ART,
    }, "Circle your choice. Write your opinion and reasons.", ["circle", "write"],
      "two distinct choices; sample choice_index (when given) points at a choice", "sample opinion", PP("art")),
    M("how_to_writing", "how_to_writing", {
        "topic": F(STR, True), "words": L({"type": "any"}), "steps": L({"type": "any"}), "art": ART,
    }, "Write the steps in order: First, Next, Then, Last.", ["write"],
      "topic non-empty; steps (when given) follow First, Next, Then, Last", "sample steps", PP("art")),
    M("friendly_letter", "friendly_letter", {
        "recipient": F(STR, True), "prompt": F(STR), "words": L({"type": "any"}), "sample": {"type": "any"}, "art": ART,
    }, "Write a friendly letter with all five parts.", ["write"],
      "sample (when given) has date, greeting, body, closing, signature", "sample letter", PP("art")),
    M("fix_sentence", "fix_sentence", {
        "items": L(O({"wrong": F(STR), "right": F(STR), "sentence": F(STR), "answer": F(STR), "art": ART}), True),
    }, "Fix the mistakes. Rewrite each sentence correctly.", ["write"],
      "right differs from wrong; right starts with a capital and ends with . ? or !", "write the corrected sentence",
      PP("items[].art")),
    # ---------------- puzzles
    M("maze_numbered", "maze", {
        "rows": F(INT, False, min=1), "cols": F(INT, False, min=1), "seed": F(INT),
        "start_art": F(PIC), "end_art": F(PIC), "path": {"type": "any"},
    }, "Follow the numbers from start to finish.", ["connect"],
      "path sequence is consecutive", "draw the path in number order", PP("start_art", "end_art"),
      variant={"path": True}),
    M("maze_path", "maze", {
        "rows": F(INT, False, min=1), "cols": F(INT, False, min=1), "seed": F(INT),
        "start_art": F(PIC), "end_art": F(PIC), "path": {"type": "any"},
    }, "Draw a path from start to finish.", ["connect"],
      "maze has a route from start to finish", "draw the route", PP("start_art", "end_art"),
      variant={"path": False}),
    M("color_by_code", "color_by_code", {
        "art": ART, "code": {"type": "object", "required": True}, "regions": L({"type": "any"}),
        "swatches": {"type": "any"}, "items": L({"type": "any"}), "answers": L({"type": "any"}),
        "show_color_swatches": F(BOOL),
    }, "Use the code to color the picture.", ["color"],
      "every region key exists in the code; code maps keys to colors", "regions colored by the code", PP("art")),
    M("sudoku", "sudoku", {"grid": {"type": "any"}, "symbols": L({"type": "any"}), "size": F(INT), "art": ART,
                          "solution": {"type": "any"}},
      "Fill the grid so each picture appears once in every row, column and box.", ["write"],
      "solution satisfies sudoku constraints", "completed grid", PP("symbols[]")),
    M("crossword", "crossword", {"words": L({"type": "any"}), "items": L({"type": "any"}), "art": ART},
      "Write the word for each picture across and down.", ["write"],
      "each clue picture has a one-word name; crossings agree", "completed crossword", PP("words[].art", one_word=True)),
    M("word_scramble", "word_scramble", {"words": L({"type": "any"}), "items": L({"type": "any"}), "art": ART},
      "Unscramble the letters. Write each word.", ["write"],
      "scrambled letters are a permutation of the word", "write each unscrambled word", PP("items[].art")),
    M("secret_code", "secret_code", {"messages": L({"type": "any"}), "items": L({"type": "any"}), "code": {"type": "any"},
                                  "art": ART},
      "Use the code chart to decode each message.", ["write"],
      "decoded message matches the answer", "decoded messages", PP("art")),
    M("hidden_picture", "hidden_picture", {"targets": L({"type": "any"}), "scene": F(PIC), "art": ART, "count": F(INT)},
      "Find and circle the hidden pictures.", ["circle"],
      "each target is hidden in the scene", "circle the hidden pictures", PP("targets[]", "scene")),
    M("spot_the_difference", "spot_the_difference", {"differences": {"type": "any"}, "count": F(INT), "scene": F(PIC),
                                                  "art": ART},
      "Find and circle the differences.", ["circle"],
      "difference count matches the drawn differences", "circle each difference", PP("scene")),
    M("logic_grid", "logic_grid", {"clues": L(F(STR)), "rows": L({"type": "any"}), "cols": L({"type": "any"}),
                                "solution": {"type": "any"}, "art": ART},
      "Use the clues to solve the puzzle.", ["write"],
      "clues determine exactly one solution", "completed grid", PP("art")),
    # ---------------- science
    M("living_nonliving", "living_nonliving", {"items": L({"type": "any"}, False, 0), "categories": L(F(STR)), "art": ART},
      "Sort the pictures into living and nonliving.", ["sort"],
      "each picture is living or nonliving", "pictures in their group", PP("items[].art")),
    M("weather_seasons", "weather_seasons", {"items": L({"type": "any"}, False, 0), "pairs": L({"type": "any"}), "art": ART},
      "Draw a line from each weather to the clothes we wear.", ["match"],
      "each weather matches its clothes", "matched pairs", PP("items[].art")),
    M("five_senses", "five_senses", {"items": L({"type": "any"}, False, 0), "pairs": L({"type": "any"}), "art": ART},
      "Draw a line from each picture to the sense we use.", ["match"],
      "each picture matches its sense", "matched pairs", PP("items[].art")),
    M("animal_habitats", "animal_habitats", {"items": L({"type": "any"}, False, 0), "pairs": L({"type": "any"}), "art": ART},
      "Draw a line from each animal to its home.", ["match"],
      "each animal matches its habitat", "matched pairs", PP("items[].art")),
    M("plant_parts", "plant_parts", {"items": L({"type": "any"}, False, 0), "parts": L({"type": "any"}), "art": ART},
      "Write the name of each plant part.", ["write"],
      "each label is a plant part", "labeled parts", PP("art")),
    M("sink_float", "sink_float", {"items": L({"type": "any"}, False, 0), "categories": L(F(STR)), "art": ART},
      "Sort the pictures into sink or float.", ["sort"],
      "each object sinks or floats", "objects in their group", PP("items[].art")),
    M("plant_life_cycle", "plant_life_cycle", {"items": L({"type": "any"}, False, 0), "stages": L({"type": "any"}), "art": ART},
      "Write 1, 2, 3, 4 to put the plant life cycle in order.", ["order"],
      "stages in life-cycle order", "stages numbered in order", PP("stages[]")),
    # ---------------- guarded fallback
    M("custom_svg", "custom_svg", {
        "base_svg": F(STR, True), "answer_svg": F(STR, True), "numbers": L({"type": "any"}),
    }, "", ["guarded"],
      "base_svg and answer_svg are non-empty SVG fragments; answer_svg holds answers only",
      "answer_svg overlay", P_NONE, grades=BANDS),
]

MODES: dict[str, dict] = {m["mode"]: m for m in _MODES}
TYPE_MODES: dict[str, list[str]] = {}
for _m in _MODES:
    TYPE_MODES.setdefault(_m["activity_type"], []).append(_m["mode"])


def modes_for_template(template: str) -> list[str]:
    return [m for m, r in MODES.items() if r["template"] == template]


class MappingError(ValueError):
    def __init__(self, code: str, message: str, activity_type=None, grade=None):
        super().__init__(message)
        self.code = code
        self.activity_type = activity_type
        self.grade = grade


def canonical_type(activity_type) -> str | None:
    t = str(activity_type or "").strip().lower().replace("-", "_").replace(" ", "_")
    if t in TYPE_MODES:
        return t
    return ALIASES.get(t)


def mode_for(activity_type: str, params: dict | None = None) -> str:
    """The canonical mode of an activity type given its params (variant resolution only, never a type change)."""
    p = params if isinstance(params, dict) else {}
    t = activity_type
    if t == "bigger_smaller":
        ask0 = str(p.get("ask") or "").lower()
        items = [it for it in (p.get("items") or []) if isinstance(it, dict)]
        asks = {str(it.get("ask") or ask0 or "bigger").lower() for it in items} or {ask0 or "bigger"}
        if asks == {"smaller"}:
            return "bigger_smaller_smaller"
        if asks <= {"bigger"}:
            return "bigger_smaller_bigger"
        return "bigger_smaller_mixed"
    if t == "clock_time":
        return "clock_time_draw" if str(p.get("mode") or "read").lower() == "draw" else "clock_time_read"
    if t == "blends_cvce":
        return "blends_cvce_blend" if str(p.get("mode") or "blend").strip().lower() == "blend" else "blends_cvce_silent_e"
    if t == "trace_sentences":
        return "trace_sentences_copy" if bool(p.get("copy", False)) else "trace_sentences"
    if t == "letter_sound_write":
        items = [it for it in (p.get("items") or []) if isinstance(it, dict)]
        pos = {str(it.get("pos") or p.get("pos") or "first").lower() for it in items} or {str(p.get("pos") or "first").lower()}
        if pos == {"last"}:
            return "letter_sound_write_last"
        if len(pos) > 1 or pos & {"middle", "vowel", "missing"}:
            return "letter_sound_write_missing"
        return "letter_sound_write_first"
    if t == "maze":
        return "maze_numbered" if isinstance(p.get("path"), dict) else "maze_path"
    return TYPE_MODES[t][0]


def map_blueprint_type(activity_type, grade, params: dict | None = None) -> tuple[str, str]:
    """(template, mode) for a blueprint activity type at a grade.

    Raises MappingError with code 'unknown_grade', 'unsupported_type' or 'off_grade'. Never substitutes another
    activity type: an alias resolves to the same task under its canonical name, anything else is rejected.
    """
    g = norm_grade(grade)
    if g is None:
        raise MappingError("unknown_grade", f"unknown grade {grade!r}", activity_type, grade)
    t = canonical_type(activity_type)
    if t is None:
        raise MappingError("unsupported_type", f"unsupported activity type {activity_type!r}", activity_type, g)
    if t == "custom_svg":
        return "custom_svg", "custom_svg"
    if g not in MODES[TYPE_MODES[t][0]]["grades"]:
        raise MappingError("off_grade", f"{t} is not on grade for {g} (allowed: {', '.join(MODES[TYPE_MODES[t][0]]['grades'])})",
                           activity_type, g)
    mode = mode_for(t, params)
    return MODES[mode]["template"], mode


def direction_for(mode: str, grade, params: dict | None = None) -> str:
    rec = MODES[mode]
    g = norm_grade(grade) or "k"
    d = rec["direction"].get(g) or rec["direction"].get("k", "")
    p = params if isinstance(params, dict) else {}
    if "{target}" in d:
        name = str(p.get("target_art") or p.get("find") or p.get("target") or "").replace("_", " ").replace("-", " ").strip().lower()
        d = d.replace("{target}", name) if name and len(name) <= 16 and re.fullmatch(r"[a-z ]+", name) else "Color every matching picture. Circle how many."
    if mode == "measure_length":
        unit = str(p.get("unit") or "cubes").strip().lower()
        if unit and unit != "cubes" and re.fullmatch(r"[a-z ]{1,14}", unit):
            d = f"Count the {unit}. Write how long each picture is."
    return d


def summary() -> dict:
    return {"templates": len(TEMPLATES), "modes": len(MODES),
            "activity_types": len(TYPE_MODES),
            "modes_per_template": {t: len(modes_for_template(t)) for t in TEMPLATES}}
