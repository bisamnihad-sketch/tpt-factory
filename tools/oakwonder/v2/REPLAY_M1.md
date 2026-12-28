# iTPT v2 — Milestone 1 replay (offline, read-only)

Registry: 20 templates, 78 canonical modes, 70 activity types.

## Chosen blueprints

- Chosen blueprints replayed: **193**
- Chosen activities: **2437** (62 distinct types)
- Mapped to a (template, mode): **2375**
- Unsupported / unmapped: **0**
- Off-grade: **62**
- Blueprints fully mapped: **166 / 193**
- Templates used: {"add_sub_bonds": 307, "tracing": 283, "sorting_matching": 215, "counting": 212, "comparing": 183, "sequences": 155, "place_value_measure": 130, "puzzles": 118, "writing": 111, "labeling_cloze": 111, "sound_awareness": 106, "graphs": 84, "word_patterns_search": 78, "read_match": 60, "patterns": 55, "shapes_position": 51, "reading": 46, "word_problems": 42, "science": 28}
- By grade: {"prek": {"mapped": 727, "off_grade": 2}, "2": {"mapped": 472, "off_grade": 4}, "k": {"mapped": 706, "off_grade": 56}, "1": {"mapped": 470}}
- All offered blueprints (A/B/C) activities: {"mapped": 7107, "off_grade": 195}

## Delivered content.json products

- Products replayed: **187** ({"1st": 32, "PreK": 51, "K": 63, "Kindergarten": 6, "2nd": 35})
- Activities: **2335**
- Packets clean (no errors at all): **65**
- Packets clean ignoring legacy direction wording: **120**
- Packets clean ignoring direction wording and legacy off-grade pages: **162**
- Packets using legacy aliases / shapes (normalizable): **113**
- Activities with any error: **245**; excluding direction wording: **121**
- Validation latency per packet (ms): {"median": 0.478, "p95": 1.02, "max": 6.105}

### Error counts by code

- `direction_mismatch`: 204 (packets affected: 71; types: {"compare_quantities": 72, "find_and_color": 36, "sequence_123": 14, "label_picture": 10, "order_by_size": 8, "trace_and_copy_words": 6, "picture_graph": 6, "list_writing": 5})
- `off_grade`: 90 (packets affected: 44; types: {"sequence_123": 15, "dot_to_dot": 12, "list_writing": 11, "pattern_ab": 10, "match_same": 5, "bigger_smaller": 5, "sentence_starter": 4, "beginning_sound": 4})
- `answerability`: 10 (packets affected: 7; types: {"match_same": 6, "missing_numbers": 3, "number_line_jumps": 1})
- `wrong_answer`: 8 (packets affected: 6; types: {"pattern_ab": 7, "word_problem": 1})
- `grade_bound`: 8 (packets affected: 5; types: {"missing_numbers": 7, "dot_to_dot": 1})
- `picture_multiword_name`: 7 (packets affected: 7; types: {"label_picture": 7})
- `unmapped_clipart`: 2 (packets affected: 1; types: {"word_search": 2})
- `picture_no_name`: 1 (packets affected: 1; types: {"label_picture": 1})

### Legacy aliases / shapes (not errors)

- `legacy_shape`: 774
- `legacy_alias`: 130
- `picture_name_from_answer`: 121

### Warnings

- `label_differs_from_picture_name`: 13
- `answerability`: 11
- `grade_bound_legacy`: 9
- `sentence_picture_mismatch`: 3

### Unmapped clipart keys: {"\ud83d\udeaa": 1, "\ud83c\udfa9": 1}

### Examples

- off_grade | ten_frames
  - thanksgiving-prek-2 (PreK) type: ten_frames is not on grade for prek (allowed: k, 1)
  - balloons-over-broadway-2nd (2nd) type: ten_frames is not on grade for 2 (allowed: k, 1)
  - new-year-2nd (2nd) type: ten_frames is not on grade for 2 (allowed: k, 1)
- off_grade | count_and_write
  - thanksgiving-prek-2 (PreK) type: count_and_write is not on grade for prek (allowed: k, 1)
  - thanksgiving-activities-preschool (PreK) type: count_and_write is not on grade for prek (allowed: k, 1)
  - thanksgiving-activities-prek-v2 (PreK) type: count_and_write is not on grade for prek (allowed: k, 1)
- off_grade | addition_pictures
  - thanksgiving-prek-2 (PreK) type: addition_pictures is not on grade for prek (allowed: k, 1, 2)
- off_grade | subtraction_crossout
  - thanksgiving-prek-2 (PreK) type: subtraction_crossout is not on grade for prek (allowed: k, 1, 2)
- wrong_answer | pattern_ab
  - thanksgiving-prek-2 (PreK) params.rows[0].answer: pattern continues with 'pumpkin', answer says 'acorn'
  - christmas-fine-motor-prek-sw (PreK) params.rows[1].answer: pattern continues with 'gift', answer says 'sleigh'
  - christmas-fine-motor-prek-sw (PreK) params.rows[3].answer: pattern continues with 'sleigh', answer says 'gift'
- off_grade | letter_sound_write
  - thanksgiving-prek-2 (PreK) type: letter_sound_write is not on grade for prek (allowed: k, 1)
- off_grade | syllable_clap
  - thanksgiving-prek-2 (PreK) type: syllable_clap is not on grade for prek (allowed: k, 1)
- off_grade | sentence_starter
  - thanksgiving-writing-activity-k-v2 (K) type: sentence_starter is not on grade for k (allowed: 1, 2)
  - thanksgiving-writing-activity-k (K) type: sentence_starter is not on grade for k (allowed: 1, 2)
  - november-writing-activities-k (K) type: sentence_starter is not on grade for k (allowed: 1, 2)
- off_grade | list_writing
  - thanksgiving-writing-activity-k-v2 (K) type: list_writing is not on grade for k (allowed: 1, 2)
  - thanksgiving-writing-activity-k (K) type: list_writing is not on grade for k (allowed: 1, 2)
  - balloons-over-broadway-activities-k (K) type: list_writing is not on grade for k (allowed: 1, 2)
- direction_mismatch | compare_quantities
  - december-math-activities-1st-grade-1st (1st) instr: does not ask the child to <, > or =
  - december-math-activities-kindergarten-k (K) instr: does not ask the child to write the symbol
  - december-math-activities-kindergarten-k (K) instr: asks the child to circle a group, which the page does not draw
- direction_mismatch | addition_pictures
  - december-math-activities-2nd-grade-2nd (2nd) instr: asks the child to circle, which the page does not draw
  - christmas-coloring-pages-1st (1st) instr: adds a step the page does not draw
- direction_mismatch | arrays
  - december-math-activities-2nd-grade-2nd (2nd) instr: does not ask the child to write
  - thanksgiving-graph-time-word-work-2nd (2nd) instr: does not ask the child to rows
  - thanksgiving-graph-time-word-work-2nd (2nd) instr: does not ask the child to columns
- direction_mismatch | trace_and_copy_words
  - december-writing-activities-1st-grade-1st (1st) instr: does not ask the child to trace
  - december-writing-activities-1st-grade-1st (1st) instr: is 135 characters (max 120)
  - december-writing-activities-1st-grade-1st (1st) instr: does not ask the child to trace
- direction_mismatch | trace_sentences
  - december-writing-activities-1st-grade-1st (1st) instr: is 150 characters (max 120)
  - thanksgiving-feast-writing-1st (1st) instr: is 141 characters (max 120)
  - winter-1st (1st) instr: asks the child to copy, which the page does not draw
- direction_mismatch | label_picture
  - december-writing-activities-1st-grade-1st (1st) instr: is 125 characters (max 120)
  - christmas-activities-prek-sw (PreK) instr: does not ask the child to write the label
  - christmas-activities-prek-sw (PreK) instr: asks the child to trace, which the page does not draw
- direction_mismatch | letter_sound_write
  - december-writing-activities-1st-grade-1st (1st) instr: is 167 characters (max 120)
- direction_mismatch | compound_words
  - december-writing-activities-2nd-grade-2nd (2nd) instr: is 125 characters (max 120)
  - thanksgiving-writing-practice-2nd (2nd) instr: is 169 characters (max 120)
- direction_mismatch | list_writing
  - december-writing-activities-2nd-grade-2nd (2nd) instr: is 131 characters (max 120)
  - december-writing-activities-2nd-grade-2nd (2nd) instr: is 160 characters (max 120)
  - christmas-graph-time-word-work-2nd (2nd) instr: is 160 characters (max 120)
- picture_no_name | label_picture
  - december-writing-activities-2nd-grade-2nd (2nd) params.items[0].art: 'cocoa' has no one-word name
- direction_mismatch | sequence_123
  - december-writing-activities-2nd-grade-2nd (2nd) instr: asks the child to write a sentence, which the page does not draw
  - december-writing-activities-2nd-grade-2nd (2nd) instr: is 148 characters (max 120)
  - december-writing-activities-2nd-grade-2nd (2nd) instr: asks the child to write a sentence, which the page does not draw
- direction_mismatch | word_search
  - december-writing-activities-2nd-grade-2nd (2nd) instr: asks the child to write, which the page does not draw
  - december-writing-activities-2nd-grade-2nd (2nd) instr: does not ask the child to find the words
  - december-writing-activities-2nd-grade-2nd (2nd) instr: asks the child to write, which the page does not draw
- direction_mismatch | syllable_clap
  - december-writing-activities-kindergarten-k (K) instr: does not ask the child to write how many
  - december-writing-activities-kindergarten-k (K) instr: asks the child to circle, which the page does not draw
- picture_multiword_name | label_picture
  - december-writing-activities-preschool-prek (PreK) params.items[5].art: 'candy_cane' is named 'candy cane', not one word
  - christmas-activities-prek-sw (PreK) params.items[4].art: 'candy_cane' is named 'candy cane', not one word
  - christmas-activities-prek (PreK) params.items[4].art: 'candy_cane' is named 'candy cane', not one word
- direction_mismatch | find_and_color
  - gingerbread-activities-preschool-prek-v2 (PreK) instr: does not ask the child to circle how many
  - gingerbread-activities-preschool-prek-v2 (PreK) instr: does not ask the child to how many
  - gingerbread-activities-preschool-prek (PreK) instr: does not ask the child to circle how many
- off_grade | beginning_sound
  - gingerbread-activities-preschool-prek (PreK) type: beginning_sound is not on grade for prek (allowed: k)
  - gingerbread-activities-preschool-prek (PreK) type: beginning_sound is not on grade for prek (allowed: k)
  - thanksgiving-letters-sounds-prek (PreK) type: beginning_sound is not on grade for prek (allowed: k)
- off_grade | dot_to_dot
  - gingerbread-house-math-kindergarten-k (K) type: dot_to_dot is not on grade for k (allowed: prek)
  - gratitude-activities-k (K) type: dot_to_dot is not on grade for k (allowed: prek)
  - gratitude-activities-thanksgiving-k (K) type: dot_to_dot is not on grade for k (allowed: prek)
- unmapped_clipart | word_search
  - gingerbread-house-writing-k (K) params.word_bank[0].picture: picture '🚪' is not a known clipart key
  - gingerbread-house-writing-k (K) params.word_bank[3].picture: picture '🎩' is not a known clipart key
- off_grade | sequence_123
  - gingerbread-house-writing-k (K) type: sequence_123 is not on grade for k (allowed: prek, 1, 2)
  - gingerbread-man-writing-k-v2 (K) type: sequence_123 is not on grade for k (allowed: prek, 1, 2)
  - gingerbread-man-writing-k (K) type: sequence_123 is not on grade for k (allowed: prek, 1, 2)
- off_grade | match_same
  - gratitude-activities-k (K) type: match_same is not on grade for k (allowed: prek)
  - gratitude-activities-thanksgiving-k (K) type: match_same is not on grade for k (allowed: prek)
  - math-winter-activities-k (K) type: match_same is not on grade for k (allowed: prek)
- off_grade | pattern_ab
  - gratitude-activities-k (K) type: pattern_ab is not on grade for k (allowed: prek)
  - thanksgiving-count-write-centers-k (K) type: pattern_ab is not on grade for k (allowed: prek)
  - thanksgiving-math-games-kindergarten (K) type: pattern_ab is not on grade for k (allowed: prek)
- off_grade | order_by_size
  - gratitude-activities-k (K) type: order_by_size is not on grade for k (allowed: prek)
  - gratitude-activities-k (K) type: order_by_size is not on grade for k (allowed: prek)
  - winter-trace-and-write-fine-motor-k (K) type: order_by_size is not on grade for k (allowed: prek)
- off_grade | bigger_smaller
  - gratitude-activities-k (K) type: bigger_smaller is not on grade for k (allowed: prek)
  - gratitude-activities-k (K) type: bigger_smaller is not on grade for k (allowed: prek)
  - winter-activities-kindergarten-k (K) type: bigger_smaller is not on grade for k (allowed: prek)
- direction_mismatch | color_by_code
  - november-writing-activities-kindergarten (Kindergarten) instr: does not ask the child to color
  - christmas-math-1st (1st) instr: does not ask the child to color
  - gingerbread-1st (1st) instr: does not ask the child to color
- off_grade | number_line_jumps
  - thanksgiving-math-games-kindergarten (K) type: number_line_jumps is not on grade for k (allowed: 1, 2)
  - november-math-centers-k (Kindergarten) type: number_line_jumps is not on grade for k (allowed: 1, 2)
  - thanksgiving-math-k (K) type: number_line_jumps is not on grade for k (allowed: 1, 2)
- off_grade | trace_shapes
  - winter-activities-kindergarten-k (K) type: trace_shapes is not on grade for k (allowed: prek)
- direction_mismatch | count_and_circle
  - winter-coloring-pages-prek (PreK) instr: does not ask the child to circle the number
  - winter-coloring-pages-prek (PreK) instr: does not ask the child to circle the number
- answerability | missing_numbers
  - january-morning-work-kindergarten-k (K) params.rows[2]: row [8, 9, None, None, 10] is not an arithmetic sequence
  - thanksgiving-addition-practice-2nd (2nd) params.rows[3]: row [400, None, 600, None, 800, 1000] is not an arithmetic sequence
  - thanksgiving-addition-practice-2nd (2nd) params.rows[2]: row [400, None, 600, None, 800, 1000] is not an arithmetic sequence
- direction_mismatch | number_line_jumps
  - 100th-day-of-school-worksheets-and-activities-no-prep-2nd (2nd) instr: does not ask the child to write the answer
  - christmas-math-drill-2nd (2nd) instr: does not ask the child to write the answer
  - new-year-math-practice-pack-2nd-sw (2nd) instr: does not ask the child to write the answer
- off_grade | read_bar_graph
  - balloons-over-broadway-math-1st (1st) type: read_bar_graph is not on grade for 1 (allowed: 2)
- answerability | match_same
  - christmas-activities-prek-sw (PreK) params.art: matching pictures repeat, so a match is ambiguous
  - christmas-activities-prek-sw (PreK) params.art: matching pictures repeat, so a match is ambiguous
  - christmas-math-prek-counting (PreK) params.art: matching pictures repeat, so a match is ambiguous
- direction_mismatch | subtraction_crossout
  - christmas-coloring-pages-1st (1st) instr: adds a step the page does not draw
  - christmas-numbers-to-10-k (K) instr: does not ask the child to write what is left
  - winter-math-worksheets-k (K) instr: does not ask the child to write what is left
- direction_mismatch | picture_graph
  - christmas-coloring-pages-1st (1st) instr: is 129 characters (max 120)
  - christmas-math-worksheets-1st (1st) instr: is 122 characters (max 120)
  - christmas-shapes-sorting-thinking-1st (1st) instr: does not ask the child to color the graph
- direction_mismatch | tens_ones
  - christmas-coloring-pages-1st (1st) instr: adds a step the page does not draw
- direction_mismatch | measure_length
  - christmas-graph-time-word-work-2nd (2nd) instr: is 132 characters (max 120)
- direction_mismatch | fix_sentence
  - christmas-literacy-writing-2nd (2nd) instr: is 122 characters (max 120)
- direction_mismatch | shape_hunt
  - christmas-math-worksheets-1st (1st) instr: is 134 characters (max 120)
- grade_bound | missing_numbers
  - christmas-number-bonds-time-syllables-1st (1st) params.rows[0]: 115 above 1 limit
  - christmas-number-bonds-time-syllables-1st (1st) params.rows[3]: 108 above 1 limit
  - christmas-number-bonds-time-syllables-1st (1st) params.rows[3]: 110 above 1 limit
- grade_bound | dot_to_dot
  - christmas-prek-count-color (PreK) params.max_num: 10 dots is above the prek dot cap 5
- answerability | number_line_jumps
  - christmas-read-solve-stories-2nd (2nd) params.items[2]: 21 is beyond the number line max 20
- direction_mismatch | order_by_size
  - counting-number-sense-preschool-prek (PreK) instr: does not ask the child to size
  - counting-number-sense-preschool-prek (PreK) instr: does not ask the child to size
  - number-bonds-preschool-prek (PreK) instr: does not ask the child to size
- wrong_answer | word_problem
  - new-year-math-practice-2nd-sw (2nd) params.items[2].answer: story gives 10, answer says 4
- direction_mismatch | friendly_letter
  - new-years-2027-2nd (2nd) instr: is 123 characters (max 120)
- direction_mismatch | picture_sentence
  - new-years-2027-2nd (2nd) instr: is 127 characters (max 120)
- direction_mismatch | maze
  - new-years-2027-k (K) instr: is 128 characters (max 120)
- direction_mismatch | category_sort
  - thankful-turkey-writing-k (K) instr: does not ask the child to circle the group
  - thankful-turkey-writing-k (K) instr: asks the child to write, which the page does not draw
  - turkey-math-activities (K) instr: does not ask the child to circle the group
- direction_mismatch | fill_in_the_blank
  - thanksgiving-activities-2nd (2nd) instr: does not ask the child to write the missing word
  - thanksgiving-writing-practice-2nd (2nd) instr: does not ask the child to write the missing word
- direction_mismatch | number_bonds
  - thanksgiving-math-2nd (2nd) instr: does not ask the child to write the missing number
- off_grade | tens_ones
  - thanksgiving-math-2nd (2nd) type: tens_ones is not on grade for 2 (allowed: 1)
  - winter-2nd (2nd) type: tens_ones is not on grade for 2 (allowed: 1)
  - winter-2nd (2nd) type: tens_ones is not on grade for 2 (allowed: 1)
- off_grade | read_and_match
  - thanksgiving-writing-practice-2nd (2nd) type: read_and_match is not on grade for 2 (allowed: k, 1)
  - thanksgiving-writing-practice-2nd (2nd) type: read_and_match is not on grade for 2 (allowed: k, 1)
- direction_mismatch | sentence_starter
  - winter-1st (1st) instr: does not ask the child to write

## Corpus definition

- Chosen blueprints: every blueprint file with a chosen plan in control-center/data/blueprints (36) and the user workspaces (157), read from a snapshot taken 2026-12-28 ~16:09 (UTC+0). That is 193 now; the earlier audit counted 192.
- Delivered products: content.json of every non-archived product folder in /opt/tpt/TPT/products (44) and workspace products (138), plus the project/build content.json of 5 delivered product folders whose products folder has no content.json = 187. The earlier audit counted 183.
- Nothing in the corpus or in v1 was modified.

## Notes for Milestone 2

- Legacy direction wording is the largest category: older packets paraphrase the task (e.g. compare_quantities says "Circle the group that has more" on the classic page that asks for <, > or =). v2 writes the canonical direction itself, so this only matters when replaying old content.
- Off-grade pages are mostly older (November) K packets/blueprints that used PreK readiness types (sequence_123, match_same, dot_to_dot, pattern_ab, bigger_smaller, order_by_size) before the grade gate banned them, plus 2nd-grade tens_ones.
- Legacy aliases and shapes (groups/items, crossout/take_away, part, answer for syllables, text for sentence, number-only tens_ones, null bond blanks) need a normalizer before rendering.
- label_picture: many drafted pictures have no mstheme.NAMES entry and rely on the drafted answer; 7 use multi-word names (candy cane, teddy bear).
