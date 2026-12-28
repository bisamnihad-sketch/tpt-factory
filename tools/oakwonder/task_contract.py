"""One task contract per activity type: what the child does on the page the renderer draws.

Order 1b76611e (cvc words phonics preschool, PreK) passed AUTOBUILD and was rejected at step 10 because the
drafted directions named a different task than the approved blueprint and the page itself: sequence_123 said
"Show what comes first." over three empty 1-2-3 boxes, find_and_color dropped "circle how many", label_picture
said "Match pictures to words." and trace_and_copy_words dropped the copy step. The PreK grade anchor asked for
"one-step directions in three or four words" and nothing checked the direction against the renderer.

This module is the single source for that task:
  CONTRACTS[type]        the classic renderer's student task: blueprint description, canonical direction,
                         the response steps a direction must name and the steps it may not name
  describe(type)         the blueprint description (rulebook.describe reads it)
  problems(activity)     why a drafted direction does not state the drawn task
  heal(content)          replaces a direction that does not state the drawn task with the canonical one
  content_problems(C)    the gate preflight, packet.build and qa run
  page_problems(svg, a)  the drawn page prints that direction in full
  MS_LEAD / ms_problems  the lead task of the multi-section renderer for the same type
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

# ---- response verbs -------------------------------------------------------------------------------------------
WRITE = r"\b(writ\w*|fill\w*|record\w*|complet\w*|print|spell\w*|label\w*|copy|rewrite|finish\w*|list)\b"
CIRCLE = r"\b(circl\w*|ring|loop\w*)\b"
TRACE = r"\btrac\w*\b"
COLOR = r"\bcolou?r\w*\b"
LINE = r"\b(match\w*|connect\w*|join\w*|draw\w* (a )?lines?|lines?)\b"
COUNT = r"\b(count\w*|how many|number|total|numeral)\b"
READ = r"\b(read\w*|story|passage)\b"
COPY = r"\b(cop(y|ies|ied|ying)|writ\w* (it|them|each|the)|on your own|again|below|under(neath)?)\b"
ORDER = r"\b(1\s*[, -]?\s*2\s*[, -]?\s*(and\s+)?3|order\w*|sequenc\w*|number (the|each|them)|first,? next)\b"
NUMBERING = r"\b(writ\w*|number (the|each|them|it)|put (a )?number|1\s*[, -]?\s*2|use 1)\b"

NO_CIRCLE = ("circle", r"(?<!the )(?<!a )(?<!each )(?<!empty )(?<!in )(?<!blank )(?<!open )\bcircl(e|ing)\b(?!s)")
NO_MATCH = ("match", r"\bmatch(es|ing)?\b")
NO_TRACE = ("trace", r"\btrac(e|ing)\b")
NO_COLOR = ("color", r"\bcolou?r(ing)?\b")
NO_WRITE = ("write", r"\bwrit(e|ing)\b")


def C(desc, instr, need, forbid=()):
    return {"desc": desc, "instr": instr, "need": tuple(need), "forbid": tuple(forbid)}


CONTRACTS: dict[str, dict] = {
    # ---- math
    "count_and_circle": C("count a group of pictures and circle the right number (math only)",
                          "Count the pictures. Circle how many.",
                          [("circle the number", CIRCLE), ("count", COUNT)], [NO_WRITE, NO_TRACE]),
    "count_and_write": C("count a group of pictures and write the number",
                         "Count the pictures. Write how many.",
                         [("write the number", WRITE), ("count", COUNT)], [NO_CIRCLE, NO_TRACE]),
    "trace_numbers": C("trace dotted numerals with dot counts beside them (math only)",
                       "Trace each dotted number.",
                       [("trace the numbers", TRACE)], [NO_CIRCLE]),
    "ten_frames": C("count dots or pictures in a ten frame and write the number",
                    "Count the ten frame. Write the number.",
                    [("write the number", WRITE), ("count", COUNT)], [NO_CIRCLE]),
    "addition_pictures": C("add two picture groups and write the sum",
                           "Add the two groups. Write how many in all.",
                           [("write the sum", WRITE), ("add", r"\b(add\w*|sum|total|in all|altogether|together|plus|both)\b")],
                           [NO_CIRCLE]),
    "subtraction_crossout": C("cross out pictures to subtract and write what is left",
                              "Cross out the pictures taken away. Write how many are left.",
                              [("cross out", r"\b(cross\w*|x out|mark out|strike)\b"), ("write what is left", WRITE)],
                              [NO_CIRCLE]),
    "number_line_jumps": C("add or subtract with hops on a number line and write the answer",
                           "Hop on the number line. Write the answer.",
                           [("use the number line", r"\b(hop\w*|jump\w*|number line|count (on|back|forward|backward))\b"),
                            ("write the answer", WRITE)], [NO_CIRCLE]),
    "number_bonds": C("fill the missing part or whole of a number bond",
                      "Write the missing number in each number bond.",
                      [("write the missing number", WRITE)], [NO_CIRCLE]),
    "compare_quantities": C("compare two picture groups and write <, > or = between them",
                            "Compare the groups. Write <, > or = in the circle.",
                            [("write the symbol", r"\b(writ\w*|fill\w*|draw|use|put|place)\b"),
                             ("<, > or =", r"[=<>]|\b(symbol|sign)s?\b")],
                            [("circle a group", r"\bcircle (the|which|one|each|a)\b")]),
    "missing_numbers": C("write the missing numbers in a number row",
                         "Write the missing numbers.",
                         [("write the missing numbers", WRITE)], [NO_CIRCLE, NO_TRACE]),
    "picture_graph": C("count each picture, color one box per picture in the graph and circle which has the most",
                       "Color one box for each picture. Circle the one with the most.",
                       [("color the graph", COLOR), ("circle the most", CIRCLE), ("most", r"\b(most|more|greatest|tallest|highest)\b")]),
    "clock_time": C("look at each clock and write the time to the hour, half hour or nearest five minutes",
                    "Read each clock. Write the time.",
                    [("write the time", WRITE), ("time", r"\b(time|clock|o'?clock)\b")], [NO_CIRCLE]),
    "tens_ones": C("count the base-ten blocks and write the tens, the ones and the number",
                   "Write the tens, the ones and the number.",
                   [("write", WRITE), ("tens", r"\btens?\b"), ("ones", r"\bones?\b")], [NO_CIRCLE]),
    "measure_length": C("measure each picture with the cubes under it and write how long it is",
                        "Count the cubes. Write how long each picture is.",
                        [("write the length", WRITE), ("measure", r"\b(measur\w*|long|length|cubes?|units?|count\w*)\b")], [NO_CIRCLE]),
    "count_money": C("count the coins and write the total in cents",
                     "Count the coins. Write the total in cents.",
                     [("write the total", WRITE), ("coins", r"\b(coins?|money|cents?|¢|total)\b")], [NO_CIRCLE]),
    "arrays": C("write the rows, the columns, the repeated addition and the total of each array",
                "Write the rows, columns, repeated addition and total.",
                [("write", WRITE), ("rows", r"\brows?\b"), ("columns", r"\bcolumns?\b")], [NO_CIRCLE]),
    "read_bar_graph": C("read the bar graph and write the answer to each question",
                        "Read the bar graph. Write each answer.",
                        [("write the answers", WRITE + r"|\banswer (the|each)\b")], [NO_CIRCLE]),
    "word_problem": C("read each story problem, solve it and write the answer",
                      "Read each story problem. Solve it and write the answer.",
                      [("write the answer", WRITE), ("solve", r"\b(solv\w*|work\w*|read\w*|problem|story|answer)\b")], [NO_CIRCLE]),
    "shape_hunt": C("circle every shape that matches the one in the box",
                    "Circle every shape that matches the one in the box.",
                    [("circle the shapes", CIRCLE)], [NO_WRITE, NO_TRACE]),
    "maze": C("follow the numbers through the maze from start to finish",
              "Follow the numbers from start to finish.",
              [("follow the path", r"\b(follow\w*|path|way|draw\w*|trace|go|help|lead|guide|find|through|maze|start|finish|walk\w*|move|travel|count\w*|route|corridor|get)\b")],
              [NO_CIRCLE, NO_WRITE]),
    "dot_to_dot": C("connect the dots in number order to make a picture",
                    "Connect the dots in number order.",
                    [("connect the dots", r"\b(connect\w*|join\w*|dot|follow\w*|draw\w*)\b")], [NO_CIRCLE, NO_WRITE]),
    "color_by_code": C("color a picture using a number code key (1 = brown...)",
                       "Use the code to color the picture.",
                       [("color", r"(^|[.,;:]\s*|\b(and|then|to|please)\s+)colou?r\b|\bcolou?r (the|that|those|these|each|every|it|in|all|by|with|this|your|a|any)\b|\bcolou?ring\b")],
                       [NO_CIRCLE, NO_WRITE]),
    # ---- readiness
    "match_same": C("draw a line between matching pictures",
                    "Draw a line to the same picture.",
                    [("match with a line", LINE)], [NO_CIRCLE, NO_WRITE, NO_TRACE]),
    "pattern_ab": C("look at the repeating pattern and circle what comes next",
                    "Circle the picture that comes next.",
                    [("circle what comes next", CIRCLE), ("next", r"\b(next|follow\w*|comes after|finish\w*|complet\w*|continu\w*)\b")],
                    [NO_WRITE, NO_TRACE]),
    "category_sort": C("circle the group each picture belongs to",
                       "Circle the group for each picture.",
                       [("circle the group", CIRCLE)], [NO_WRITE, NO_TRACE]),
    "bigger_smaller": C("circle the bigger or the smaller picture in each pair",
                        "Circle the bigger picture in each pair.",
                        [("circle the picture", CIRCLE), ("size", r"\b(bigger|smaller|larger|biggest|smallest|big|small|size)\b")],
                        [NO_WRITE, NO_TRACE]),
    "find_and_color": C("find and color every matching picture in a mixed grid, then circle how many there are",
                        "Color every matching picture. Circle how many.",
                        [("color", COLOR), ("circle how many", CIRCLE), ("how many", r"\b(how many|total|number|count\w*|numeral)\b")],
                        [NO_WRITE, NO_TRACE]),
    "order_by_size": C("draw a line from each picture to its size box: small, middle or big",
                       "Draw a line from each picture to its size.",
                       [("draw a line", LINE), ("size", r"\b(size|sizes|small\w*|big\w*|large\w*|middle)\b")],
                       [NO_CIRCLE, NO_WRITE, NO_TRACE]),
    "sequence_123": C("put three pictures in 1-2-3 story order by writing 1, 2, 3",
                      "Write 1, 2, 3 to put the pictures in order.",
                      [("write the numbers", NUMBERING), ("order all three", ORDER)],
                      [NO_CIRCLE, NO_TRACE, NO_COLOR, ("write a sentence", r"\bsentences?\b")]),
    "position_words": C("read the position word and circle the picture that shows it",
                        "Read the word. Circle the picture that shows it.",
                        [("circle the picture", CIRCLE)], [NO_WRITE, NO_TRACE]),
    "trace_shapes": C("trace each big dotted shape",
                      "Trace each dotted shape.",
                      [("trace the shapes", TRACE)], [NO_CIRCLE]),
    # ---- literacy and writing
    "trace_words": C("trace dotted letters or short words beside a picture (literacy)",
                     "Trace each dotted word.",
                     [("trace the words", TRACE)], [NO_CIRCLE, ("copy", r"\bcop(y|ying)\b")]),
    "trace_and_copy_words": C("trace a word, then copy it on a writing line",
                              "Trace each word, then copy it on the line below.",
                              [("trace", TRACE), ("copy", COPY)], [NO_CIRCLE]),
    "trace_sentences": C("trace a short sentence",
                         "Trace each dotted sentence.",
                         [("trace the sentences", TRACE)], [NO_CIRCLE, ("copy", r"\bcop(y|ying)\b")]),
    "label_picture": C("use the word bank to write the word under each picture",
                       "Use the word bank. Write each picture's name.",
                       [("write the label", WRITE)], [NO_CIRCLE, NO_TRACE, ("match", r"^\s*match\b|\bdraw (a )?lines?\b")]),
    "rhyme": C("hear a word and circle the picture that rhymes with it",
               "Circle the picture that rhymes.",
               [("circle the rhyme", CIRCLE), ("rhyme", r"\brhym\w*\b")], [NO_WRITE, NO_TRACE]),
    "beginning_sound": C("circle every picture that starts with the letter in the box",
                         "Circle every picture that starts with the letter.",
                         [("circle the pictures", CIRCLE)], [NO_WRITE, NO_TRACE]),
    "letter_sound_write": C("look at a picture and write the letter its name starts with",
                            "Write the first letter of each picture's name.",
                            [("write the letter", WRITE), ("letter", r"\b(letter|sound|first|beginning|start\w*|end\w*|last|missing)\b")],
                            [NO_CIRCLE, NO_TRACE]),
    "syllable_clap": C("clap a picture word and write how many syllables",
                       "Clap each word. Write how many syllables.",
                       [("write how many", WRITE), ("syllables", r"\b(syllables?|claps?|beats?|parts?)\b")], [NO_CIRCLE]),
    "read_and_match": C("read a short sentence and match it to its picture",
                        "Read each sentence. Draw a line to its picture.",
                        [("match with a line", LINE)], [NO_CIRCLE, NO_WRITE]),
    "story_retell": C("read three or four short sentences and put the events in story order with 1, 2, 3",
                      "Read the story. Number the events in order.",
                      [("number the events", NUMBERING + r"|\b(put|place) (the )?(events|sentences)\b"), ("story order", ORDER)],
                      [NO_CIRCLE, NO_TRACE]),
    "reading_comprehension": C("read a short passage and circle the answer to each question",
                               "Read the story. Circle each answer.",
                               [("answer the questions", CIRCLE + r"|\b(answer\w*|choos\w*|pick\w*|select\w*)\b")], [NO_WRITE, NO_TRACE]),
    "fill_in_the_blank": C("complete a sentence with a word from a bank",
                           "Use the word bank. Write the missing word.",
                           [("write the missing word", WRITE)], [NO_CIRCLE, NO_TRACE]),
    "sentence_starter": C("finish a sentence starter in writing",
                          "Use the word bank. Finish the sentence.",
                          [("write", WRITE)], [NO_CIRCLE]),
    "list_writing": C("write a short list",
                      "Use the word bank. Write your list.",
                      [("write the list", WRITE)], [NO_CIRCLE]),
    "picture_sentence": C("look at each picture and write a complete sentence about it",
                          "Write a sentence about each picture.",
                          [("write a sentence", WRITE), ("sentence", r"\bsentences?\b")], [NO_CIRCLE, NO_TRACE]),
    "how_to_writing": C("write step-by-step how-to instructions using First, Next, Then, Last",
                        "Write the steps in order: First, Next, Then, Last.",
                        [("write the steps", WRITE + r"|\btell\b|\bexplain\b")], [NO_CIRCLE]),
    "opinion_writing": C("choose between two options and write an opinion with reasons and a closing",
                         "Circle your choice. Write your opinion and reasons.",
                         [("choose", r"\b(circl\w*|choos\w*|pick\w*|select\w*)\b"), ("write", WRITE)]),
    "fix_sentence": C("find and fix capitalization and punctuation mistakes, then rewrite each sentence",
                      "Fix the mistakes. Rewrite each sentence correctly.",
                      [("rewrite", WRITE + r"|\bfix\w*|\bcorrect\w*|\bedit\w*")], [NO_CIRCLE]),
    "friendly_letter": C("write a five-part friendly letter (date, greeting, body, closing, signature)",
                         "Write a friendly letter with all five parts.",
                         [("write the letter", WRITE)], [NO_CIRCLE]),
    "word_search": C("find words in a letter grid",
                     "Find and circle each word in the grid.",
                     [("find the words", r"\b(find\w*|circl\w*|search\w*|look\w*|hunt\w*|spot\w*)\b")], [NO_WRITE, NO_TRACE]),
    "digraph_sort": C("read each word in the bank and write it under its digraph",
                      "Write each word under its digraph.",
                      [("write the words", WRITE + r"|\bsort\w*")], [NO_CIRCLE]),
    "compound_words": C("put two words together to make a compound word and write it",
                        "Put the two words together. Write the compound word.",
                        [("write the word", WRITE + r"|\bmake\b|\bbuild\b")], [NO_CIRCLE]),
    "blends_cvce": C("write the missing blend or silent e to finish each word",
                     "Write the blend that finishes each word.",
                     [("write the missing letters", WRITE)], [NO_CIRCLE, NO_TRACE]),
    "vowel_teams": C("circle the correct spelling of a vowel-team word, then write it",
                     "Circle the correct spelling, then write the word.",
                     [("circle the spelling", r"\b(circl\w*|pick\w*|choos\w*|select\w*)\b"), ("write the word", r"\b(writ\w*|copy|spell)\b")]),
}

# Pages drawn only by the multi-section renderer (puzzles and science): the lead section is their task.
MS_ONLY_DESC = {
    "sudoku": "fill a grid so each picture or number appears once in every row, column and box",
    "crossword": "write the word for each picture across and down in a crossword grid",
    "word_scramble": "unscramble the letters to write the word for each picture",
    "secret_code": "use a number-to-letter code chart to decode short sentences",
    "hidden_picture": "find and circle hidden pictures in a scene",
    "spot_the_difference": "find the differences between two pictures",
    "logic_grid": "use the clues to mark a who-has-what logic grid",
    "living_nonliving": "sort pictures into living and nonliving things",
    "weather_seasons": "match the weather to the clothes we wear",
    "five_senses": "match each picture to the sense we use",
    "animal_habitats": "match each animal to its habitat",
    "plant_parts": "label the parts of a plant",
    "sink_float": "sort objects into sink or float",
    "plant_life_cycle": "number the stages of the plant life cycle in order",
}

# Multi-section renderer: the section that must lead the page for each type, and what that section asks.
# msplan.task_lead puts this section first; msplan.SKILL_SECTIONS refuses a page that leads with anything else.
MS_LEAD: dict[str, tuple[tuple[str, ...], str]] = {
    "count_and_circle": (("count_circle",), "count the pictures and circle the number"),
    "count_and_write": (("count_write",), "count the objects and write how many"),
    "trace_numbers": (("trace_big",), "count and trace the numbers"),
    "ten_frames": (("ten_frame",), "count the dots on the ten frame and write the number"),
    "addition_pictures": (("add_pictures",), "count both groups and add them"),
    "subtraction_crossout": (("take_away",), "take away and find how many are left"),
    "number_line_jumps": (("missing_number",), "count on or back and fill in the number line"),
    "number_bonds": (("number_bond",), "fill in the missing number in each number bond"),
    "compare_quantities": (("circle_more", "compare_numbers"), "circle the group that has more or fewer"),
    "missing_numbers": (("missing_number",), "fill in the missing numbers"),
    "number_order": (("missing_number",), "fill in the missing numbers in order"),
    "picture_graph": (("pic_graph",), "look at the picture graph and answer questions about it"),
    "clock_time": (("clock_read", "clock_draw"), "tell and write the time to the nearest five minutes"),
    "tens_ones": (("place_value",), "count the tens and ones"),
    "measure_length": (("measure",), "count the cubes to measure how long each picture is"),
    "count_money": (("coins",), "count the coins and write the total"),
    "arrays": (("array",), "count the rows of an array and how many are in each"),
    "read_bar_graph": (("bar_graph",), "read the bar graph and answer questions about it"),
    "word_problem": (("story_problem",), "read, show and solve story problems"),
    "shape_hunt": (("shape_find",), "find and color every matching shape"),
    "maze": (("maze",), "draw a line through the maze from start to finish"),
    "dot_to_dot": (("dot_path",), "connect the dots in order"),
    "color_by_code": (("color_code", "custom_art"), "color a picture using a number code key"),
    "match_same": (("match_pairs",), "match the same pictures"),
    "pattern_ab": (("pattern",), "circle what comes next in each pattern"),
    "category_sort": (("sort_cols",), "draw a line from each picture to its group"),
    "bigger_smaller": (("size_order",), "circle the biggest or smallest picture"),
    "find_and_color": (("pic_find",), "find and color every picture that is the same as the first one"),
    "order_by_size": (("size_order",), "number the pictures 1, 2, 3 from smallest to biggest"),
    "sequence_123": (("order_steps",), "number the pictures 1, 2, 3 in story order"),
    "position_words": (("position",), "circle the word that tells where the picture is"),
    "trace_shapes": (("shape_trace",), "trace each shape"),
    "trace_words": (("trace_big", "trace_write", "label_pics"), "trace the dotted words"),
    "trace_and_copy_words": (("trace_write", "trace_big"), "trace each word, then copy it"),
    "trace_sentences": (("trace_big",), "trace each short sentence"),
    "label_picture": (("label_pics",), "label each picture"),
    "rhyme": (("pick_pic", "pick_word"), "circle the one that rhymes"),
    "beginning_sound": (("beginning_sound",), "circle the beginning sound of each picture"),
    "letter_sound_write": (("beginning_sound",), "write the first letter of each picture's name"),
    "syllable_clap": (("clap",), "clap each word and show its syllables"),
    "read_and_match": (("match_pairs", "sentence_pick"), "read each sentence and draw a line to its picture"),
    "story_retell": (("read_passage", "story_order"), "read the story and put the events in order with 1, 2, 3"),
    "reading_comprehension": (("read_passage",), "read the story and answer questions about it"),
    "fill_in_the_blank": (("fill_sentence",), "use the word bank to finish each sentence"),
    "sentence_starter": (("write_lines",), "finish each sentence starter"),
    "picture_sentence": (("picture_sentence",), "write a sentence about the picture"),
    "fix_sentence": (("sentence_build",), "fix the order of each sentence and write it"),
    "list_writing": (("write_lines",), "write a short list"),
    "how_to_writing": (("write_lines",), "write how to do something step by step"),
    "opinion_writing": (("write_lines",), "write an opinion and the reason for it"),
    "friendly_letter": (("write_lines",), "write a letter to a friend"),
    "word_search": (("word_grid",), "find and circle each word in the grid"),
    "digraph_sort": (("sort_cols",), "sort the words by their digraph"),
    "compound_words": (("word_add",), "put two words together to make a compound word"),
    "blends_cvce": (("word_blank",), "write the missing blend or long vowel"),
    "vowel_teams": (("word_blank",), "write the vowel team that finishes each word"),
    "sudoku": (("sudoku",), MS_ONLY_DESC["sudoku"]),
    "crossword": (("crossword",), MS_ONLY_DESC["crossword"]),
    "word_scramble": (("word_scramble",), MS_ONLY_DESC["word_scramble"]),
    "secret_code": (("cryptogram",), MS_ONLY_DESC["secret_code"]),
    "hidden_picture": (("hidden_pics",), MS_ONLY_DESC["hidden_picture"]),
    "spot_the_difference": (("spot_diff",), MS_ONLY_DESC["spot_the_difference"]),
    "logic_grid": (("logic_grid",), MS_ONLY_DESC["logic_grid"]),
    "living_nonliving": (("sort_cols",), MS_ONLY_DESC["living_nonliving"]),
    "weather_seasons": (("match_pairs",), MS_ONLY_DESC["weather_seasons"]),
    "five_senses": (("match_pairs",), MS_ONLY_DESC["five_senses"]),
    "animal_habitats": (("match_pairs",), MS_ONLY_DESC["animal_habitats"]),
    "plant_parts": (("label_pics",), MS_ONLY_DESC["plant_parts"]),
    "sink_float": (("sort_cols",), MS_ONLY_DESC["sink_float"]),
    "plant_life_cycle": (("order_steps",), MS_ONLY_DESC["plant_life_cycle"]),
}

# Titles that promise a different student task than the page draws.
TITLE_CONFLICTS: dict[str, tuple[str, str]] = {
    "sequence_123": (r"\b(what|which)( picture| one| thing)? (comes|happens|is|goes) first\b|\bcircle\b|\bwhat comes first\b",
                     "ordering all three pictures 1, 2, 3"),
    "story_retell": (r"\bcircle\b", "numbering the events in order"),
    "label_picture": (r"\bcircle\b|\bmatch\b", "writing each picture's name"),
    "count_and_write": (r"\bcircle\b", "writing how many"),
    "count_and_circle": (r"\bwrite\b", "circling how many"),
    "ten_frames": (r"\bcircle\b", "writing the number"),
    "addition_pictures": (r"\bcircle\b", "writing the sum"),
    "subtraction_crossout": (r"\bcircle\b", "crossing out and writing what is left"),
    "missing_numbers": (r"\bcircle\b", "writing the missing numbers"),
    "number_bonds": (r"\bcircle\b", "writing the missing number"),
    "compare_quantities": (r"\bcircle\b", "writing <, > or ="),
    "letter_sound_write": (r"\bcircle\b", "writing the letter"),
    "syllable_clap": (r"\bcircle\b", "writing how many syllables"),
    "fill_in_the_blank": (r"\bcircle\b", "writing the missing word"),
    "reading_comprehension": (r"\bwrite\b", "circling each answer"),
    "trace_words": (r"\bcop(y|ying)\b|\bcircle\b", "tracing the words"),
    "trace_numbers": (r"\bcircle\b", "tracing the numbers"),
    "pattern_ab": (r"\bdraw\b|\bwrite\b", "circling what comes next"),
    "match_same": (r"\bcircle\b", "drawing lines between matching pictures"),
    "order_by_size": (r"\bcircle\b|\bwrite\b|\bnumber\b", "drawing a line to each picture's size"),
    "find_and_color": (r"\bwrite\b", "coloring and circling how many"),
    "rhyme": (r"\bwrite\b", "circling the rhyming picture"),
    "beginning_sound": (r"\bwrite\b", "circling the pictures"),
    "category_sort": (r"\bwrite\b", "circling each picture's group"),
    "bigger_smaller": (r"\bwrite\b", "circling the bigger or smaller picture"),
    "read_and_match": (r"\bcircle\b|\bwrite\b", "drawing a line to the matching picture"),
    "word_search": (r"\bwrite\b", "finding words in the grid"),
    "blends_cvce": (r"\bcircle\b", "writing the missing letters"),
    "digraph_sort": (r"\bcircle\b", "writing each word under its digraph"),
    "compound_words": (r"\bcircle\b", "writing the compound word"),
    "picture_sentence": (r"\bcircle\b", "writing a sentence"),
    "word_problem": (r"\bcircle\b", "writing the answer"),
    "clock_time": (r"\bcircle\b", "writing the time"),
    "tens_ones": (r"\bcircle\b", "writing the tens and ones"),
    "measure_length": (r"\bcircle\b", "writing how long"),
    "count_money": (r"\bcircle\b", "writing the total"),
    "arrays": (r"\bcircle\b", "writing the rows and columns"),
    "read_bar_graph": (r"\bcircle\b", "writing each answer"),
    "position_words": (r"\bwrite\b", "circling the picture"),
    "shape_hunt": (r"\bwrite\b|\btrace\b", "circling the matching shapes"),
}

MS_TITLE_CONFLICTS: dict[str, tuple[str, str]] = {
    "sequence_123": TITLE_CONFLICTS["sequence_123"],
    "label_picture": (r"\bcircle\b", "labeling each picture"),
    "count_and_write": TITLE_CONFLICTS["count_and_write"],
    "count_and_circle": TITLE_CONFLICTS["count_and_circle"],
    "category_sort": (r"\bcircle\b", "drawing a line from each picture to its group"),
    "letter_sound_write": (r"\bcircle\b", "writing the first letter"),
    "beginning_sound": (r"\bwrite\b", "circling the beginning sound"),
    "trace_words": (r"\bcop(y|ying)\b", "tracing the words"),
    "find_and_color": (r"\bhow many\b|\btotal\b|\bcount\w*\b", "finding and coloring the matching pictures"),
    "picture_graph": (r"\bcolor\b|\bcolour\b", "reading the picture graph"),
    "shape_hunt": (r"\bcircle\b", "finding and coloring the matching shapes"),
    "fix_sentence": (r"\bcapital\w*\b|\bpunctuation\b", "fixing the order of each sentence"),
    "compare_quantities": (r"\bwrite\b|[<>]", "circling the group that has more or fewer"),
    "order_by_size": (r"\blines?\b", "numbering the pictures from smallest to biggest"),
    "vowel_teams": (r"\bcircle\b", "writing the vowel team"),
}

INSTR_MAX = 120
_EXTRA_STEP_FREE = {"sequence_123", "story_retell", "count_and_write", "addition_pictures", "subtraction_crossout",
                    "tens_ones", "ten_frames", "missing_numbers", "number_bonds", "label_picture", "fill_in_the_blank",
                    "trace_words", "trace_sentences", "trace_and_copy_words", "word_search", "reading_comprehension"}


def _params(a: dict) -> dict:
    p = (a or {}).get("params")
    if isinstance(p, list):
        return {"items": p}
    return p if isinstance(p, dict) else {}


def _items(p: dict, key: str = "items") -> list[dict]:
    v = p.get(key)
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


_STORE_STYLE: dict[str, tuple[float, bool | None]] = {}


def _store_multisection() -> bool | None:
    """iTPT plans blueprints inside the control center: use the seller's own activity template."""
    import os
    import time
    try:
        from . import activity_templates as AT
        from .common import _STORE_ID
    except ImportError:
        return None
    uid = str(_STORE_ID.get() or "")
    if not re.fullmatch(r"[0-9a-f]{32}", uid) or os.environ.get("OAK_ACTIVITY_TEMPLATES") or os.environ.get("OAK_ACTIVITY_TEMPLATE"):
        return None
    hit = _STORE_STYLE.get(uid)
    if hit and time.time() - hit[0] < 30:
        return hit[1]
    val = None
    try:
        import sqlite3
        db = Path(os.environ.get("TPT_DB") or "/opt/tpt/data/app.db")
        if db.is_file():
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=2.0)
            try:
                row = con.execute("SELECT activity_template FROM users WHERE id = ?", (uid,)).fetchone()
            finally:
                con.close()
            if row is not None:
                tid = str(row[0] or "") or AT.DEFAULT_TEMPLATE_ID
                val = AT.is_multisection_template(AT.get_template(tid)) if AT.is_valid_template(tid) else False
    except Exception:  # noqa: BLE001
        val = None
    _STORE_STYLE[uid] = (time.time(), val)
    return val


def multisection(content: dict | None = None) -> bool:
    try:
        if content is None:
            st = _store_multisection()
            if st is not None:
                return st
        from . import packet as PK
        return PK.page_style(content or {}) == "multisection"
    except Exception:  # noqa: BLE001
        return False


def describe(t: str, ms: bool | None = None) -> str:
    """What the child does on this page type, in the renderer that will draw it."""
    t = str(t or "")
    if t in MS_ONLY_DESC:
        return MS_ONLY_DESC[t]
    if ms is None:
        ms = multisection()
    if ms and t in MS_LEAD:
        return MS_LEAD[t][1]
    c = CONTRACTS.get(t)
    return c["desc"] if c else ""


def contract(a: dict) -> dict | None:
    """The classic contract for this activity, resolved for the mode its params choose."""
    t = str((a or {}).get("type") or "")
    c = CONTRACTS.get(t)
    if c is None:
        return None
    p = _params(a)
    if t == "bigger_smaller":
        ask0 = str(p.get("ask") or "bigger").lower()
        asks = {str(it.get("ask") or ask0).lower() for it in _items(p)} or {ask0}
        if asks == {"smaller"}:
            return C(c["desc"], "Circle the smaller picture in each pair.",
                     [("circle the picture", CIRCLE), ("smaller", r"\b(smaller|smallest|small|little)\b")],
                     c["forbid"] + (("bigger", r"\b(bigger|larger|biggest)\b"),))
        if asks == {"bigger"}:
            return C(c["desc"], "Circle the bigger picture in each pair.",
                     [("circle the picture", CIRCLE), ("bigger", r"\b(bigger|larger|biggest|big|large)\b")],
                     c["forbid"] + (("smaller", r"\b(smaller|smallest)\b"),))
        return C(c["desc"], "Read each word. Circle the bigger or smaller picture.",
                 [("circle the picture", CIRCLE), ("the word in each row", r"\b(word|asks?|each row|says|shown|bigger or smaller|smaller or bigger)\b")],
                 c["forbid"])
    if t == "clock_time" and str(p.get("mode") or "read").lower() == "draw":
        return C(c["desc"], "Draw the hands on each clock to show the time.",
                 [("draw the hands", r"\b(draw\w*|add|show|make)\b"), ("hands", r"\bhands?\b")], (NO_CIRCLE,))
    if t == "blends_cvce" and str(p.get("mode") or "blend").strip().lower() != "blend":
        return C(c["desc"], "Write the silent e to finish each word.",
                 [("write the letter", WRITE), ("silent e", r"\b(e|silent|magic|missing|last|end\w*|letter)\b")],
                 c["forbid"] + (("blend", r"\bblends?\b"),))
    if t == "trace_sentences" and bool(p.get("copy", False)):
        return C(c["desc"], "Trace each sentence, then copy it on the line below.",
                 [("trace", TRACE), ("copy", COPY)], (NO_CIRCLE,))
    if t == "letter_sound_write":
        pos = {str(it.get("pos") or p.get("pos") or "first") for it in _items(p)} or {str(p.get("pos") or "first")}
        if pos == {"last"}:
            return C(c["desc"], "Write the last letter of each picture's name.",
                     [("write the letter", WRITE), ("last letter", r"\b(last|end\w*|final|missing)\b")],
                     c["forbid"] + (("first letter", r"\b(first|beginning|start\w*)\b"),))
        if len(pos) > 1:
            return C(c["desc"], "Write the missing letter in each word.",
                     [("write the letter", WRITE), ("missing letter", r"\bmissing\b")], c["forbid"])
        return C(c["desc"], c["instr"], c["need"], c["forbid"] + (("last letter", r"\b(last|ending|final) (letter|sound)\b"),))
    if t == "find_and_color":
        name = str(p.get("target_art") or p.get("target") or "").replace("_", " ").replace("-", " ").strip().lower()
        if name and len(name) <= 16 and re.fullmatch(r"[a-z ]+", name):
            return C(c["desc"], f"Color every {name}. Circle how many.", c["need"], c["forbid"])
    if t == "maze" and not isinstance(p.get("path"), dict):
        return C(c["desc"], "Draw a path from start to finish.", c["need"], c["forbid"])
    if t == "measure_length":
        unit = str(p.get("unit") or "cubes").strip().lower()
        if unit and unit != "cubes" and re.fullmatch(r"[a-z ]{1,14}", unit):
            return C(c["desc"], f"Count the {unit}. Write how long each picture is.", c["need"], c["forbid"])
    return c


def canonical(a: dict) -> str:
    c = contract(a)
    return c["instr"] if c else ""


def problems(a: dict) -> list[str]:
    """Why this activity's direction does not state the task its classic page draws ([] when it does)."""
    c = contract(a)
    if c is None:
        return []
    ins = " ".join(str(a.get("instr") or "").split())
    if not ins:
        return ["no direction is given"]
    low = ins.lower()
    out = [f"does not ask the child to {label}" for label, rx in c["need"] if not re.search(rx, low)]
    out += [f"asks the child to {label}, which the page does not draw" for label, rx in c["forbid"] if re.search(rx, low)]
    if str(a.get("type")) in _EXTRA_STEP_FREE and re.search(r"\bthen (colou?r|draw|write a sentence|write one sentence)\b", low):
        out.append("adds a step the page does not draw")
    if len(ins) > INSTR_MAX:
        out.append(f"is {len(ins)} characters (max {INSTR_MAX})")
    return out


def title_conflict(a: dict, ms: bool | None = None) -> str:
    t = str((a or {}).get("type") or "")
    if ms is None:
        ms = multisection()
    rule = (MS_TITLE_CONFLICTS if ms else TITLE_CONFLICTS).get(t)
    title = str((a or {}).get("title") or "")
    if rule and re.search(rule[0], title, re.I):
        return f"'{title}' promises a different task; {t} is {rule[1]}"
    return ""


def _classic_pages(content: dict) -> bool:
    return not multisection(content)


def heal(content: dict) -> list[str]:
    """Give every drafted classic activity a direction that states the task its page draws. In place."""
    if not isinstance(content, dict) or content.get("rebuild_of"):
        return []
    acts = content.get("activities")
    if not isinstance(acts, list):
        return []
    fixed = []
    for i, a in enumerate(acts, 1):
        if not isinstance(a, dict) or "instr" not in a:
            continue
        t = str(a.get("type") or "")
        # healed in both page styles: a multi-section page that falls back to the classic renderer prints it too
        if isinstance(a.get("skill"), str) and "<target>" in a["skill"]:
            p = _params(a)
            name = str(p.get("target_art") or p.get("target") or "matching picture").replace("_", " ")
            a["skill"] = a["skill"].replace("<target>", name)
            fixed.append(f"activity #{i} skill placeholder filled")
        if t not in CONTRACTS:
            continue
        why = problems(a)
        if why:
            new = canonical(a)
            fixed.append(f"activity #{i} {t} direction '{a.get('instr')}' -> '{new}' ({why[0]})")
            a["instr"] = new
    return fixed


def heal_file(path) -> list[str]:
    path = Path(path)
    try:
        content = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    fixed = heal(content)
    if fixed:
        tmp = path.with_name(path.name + ".task")
        tmp.write_text(json.dumps(content, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
    return fixed


def content_problems(content: dict, ms_pages=()) -> list[str]:
    """Gate: every drafted classic activity states the task its page draws."""
    if not isinstance(content, dict) or content.get("rebuild_of"):
        return []
    skip = set(ms_pages or ())
    out = []
    for i, a in enumerate(content.get("activities") or []):
        if i in skip or not isinstance(a, dict) or "instr" not in a:
            continue
        for why in problems(a):
            out.append(f'activity #{i + 1} "{a.get("title") or a.get("type")}" ({a.get("type")}): direction '
                       f'"{a.get("instr") or ""}" {why}; the page asks: "{canonical(a)}"')
    return out


def _flat(s) -> str:
    return re.sub(r"[^0-9a-z<>=]+", "", html.unescape(str(s or "")).lower())


def page_problems(svg: str, a: dict) -> list[str]:
    """The drawn classic page prints the activity's full, contract-true direction."""
    if contract(a) is None:
        return []
    out = [f"direction {w}" for w in problems(a)]
    from . import answerability as ANS
    flat = _flat(" ".join(t["s"] for t in ANS.svg_texts(svg)))
    ins = _flat(a.get("instr"))
    if ins and ins not in flat:
        out.append(f"the page does not print its direction '{a.get('instr')}' in full")
    return out


def pdf_problems(text: str, a: dict) -> list[str]:
    if contract(a) is None:
        return []
    out = [f"direction {w}" for w in problems(a)]
    ins = _flat(a.get("instr"))
    if ins and ins not in _flat(text):
        out.append(f"the PDF page does not print its direction '{a.get('instr')}' in full")
    return out


def ms_sections(spec: dict) -> list[dict]:
    return [s for r in (spec or {}).get("rows") or [] for s in r.get("sections") or [] if "num" in s]


def ms_problems(a: dict, spec: dict) -> list[str]:
    """The multi-section page leads with the type's own task and every section states its direction."""
    t = str((a or {}).get("type") or "")
    lead = MS_LEAD.get(t)
    if not lead or not spec:
        return []
    own = (a or {}).get("sections")
    if isinstance(own, list) and any(isinstance(x, dict) for x in own):
        return []                       # an explicit section override is the author's own page
    secs = ms_sections(spec)
    if not secs:
        return [f"{t}: the page has no sections"]
    out = []
    if secs[0].get("type") not in lead[0]:
        out.append(f"{t} promises {lead[1]} but the page leads with '{secs[0].get('type')}'")
    for s in secs:
        title = re.sub(r"<[^>]+>", "", str(s.get("title") or "")).strip()
        if not title:
            out.append(f"section {s.get('num')} ({s.get('type')}) has no direction")
        elif re.search(r"\{[A-Za-z_]+\}", title):
            out.append(f"section {s.get('num')} direction has an unfilled placeholder: {title}")
    if t == "clock_time" and str(_params(a).get("mode") or "").lower() == "draw" and secs[0].get("type") != "clock_draw":
        out.append("clock_time in draw mode does not lead with drawing the clock hands")
    if t == "trace_and_copy_words" and secs[0].get("type") == "trace_big" and not secs[0].get("write"):
        out.append("trace_and_copy_words leads with tracing only; the copy line is missing")
    if t == "letter_sound_write" and secs[0].get("type") == "beginning_sound" and secs[0].get("mode") != "write":
        out.append("letter_sound_write leads with a circling section instead of writing the letter")
    if t == "color_by_code" and secs[0].get("type") == "custom_art":
        out += [f"direction {w}" for w in problems(a)]
    return out


def prompt_block(types) -> str:
    """The canonical directions for the drafter and the repairer."""
    rows = [f"- {t}: {CONTRACTS[t]['instr']}" for t in dict.fromkeys(types) if t in CONTRACTS]
    if not rows:
        return ""
    return ("DIRECTIONS (instr) must state exactly the task the page draws, every step of it. Use the direction "
            "below for each type (you may name the theme picture in it). Never shorten it by dropping a step and "
            "never swap the response (circle, write, trace, copy, match, color):\n" + "\n".join(rows))


def brief_task(a: dict, ms: bool | None = None) -> str:
    """The task the approved blueprint promises, as the renderer draws it."""
    t = str((a or {}).get("type") or "")
    if ms is None:
        ms = multisection()
    d = describe(t, ms)
    if not d:
        return ""
    if ms or t not in CONTRACTS:
        return f"task: {d}"
    return f"task: {d} (direction: {CONTRACTS[t]['instr']})"
