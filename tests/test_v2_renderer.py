"""Milestone 2 tests: deterministic iTPT v2 renderer + DOM/answer-key checks + Chromium layout checks.

Covers all 78 canonical modes across BOTH classic single-layout templates and multi-section-branded,
plus a full multi-page packet render with What's Included, mixed activities, and answer keys.
"""
from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(_ROOT / "tools"))

from oakwonder.v2 import MODES, direction_for, errors_only, validate_activity, validate_packet
from oakwonder.v2 import checks as C
from oakwonder.v2 import renderer as REN


# ---- Realistic valid fixtures for all 78 canonical modes ---------------------------------------------------
FIXTURES: dict[str, tuple[str, dict]] = {
    "count_and_circle": ("prek", {"items": [
        {"art": "corn", "count": 3, "choices": [2, 3, 4]},
        {"art": "leaf", "count": 4, "choices": [3, 4, 5]},
        {"art": "star", "count": 2, "choices": [1, 2, 3]},
    ]}),
    "count_and_write": ("k", {"items": [
        {"art": "corn", "count": 6, "answer": 6},
        {"art": "leaf", "count": 4, "answer": 4},
        {"art": "star", "count": 7, "answer": 7},
    ]}),
    "ten_frames": ("k", {"items": [
        {"art": "corn", "count": 7},
        {"art": "leaf", "count": 4},
        {"art": "star", "count": 9},
    ]}),
    "trace_numbers": ("prek", {"numbers": [1, 2, 3, 4, 5]}),
    "trace_shapes": ("prek", {"shapes": ["circle", "square", "triangle", "star"]}),
    "dot_to_dot": ("prek", {"art": "kite", "max_num": 5}),
    "trace_words": ("k", {"words": [{"word": "cat", "art": "cat"}, {"word": "dog", "art": "dog"}, "sun"]}),
    "trace_and_copy_words": ("k", {"words": [{"word": "sun", "art": "sun"}, {"word": "cat", "art": "cat"}, {"word": "hat", "art": "hat"}]}),
    "trace_sentences": ("k", {"sentences": [{"sentence": "I see a cat.", "art": "cat"}, {"sentence": "The dog can run.", "art": "dog"}]}),
    "trace_sentences_copy": ("k", {"copy": True, "sentences": ["I see a dog.", "The cat naps."]}),
    "compare_quantities": ("k", {"items": [
        {"left_count": 5, "right_count": 3, "left_art": "corn", "right_art": "corn"},
        {"left_count": 2, "right_count": 6, "left_art": "leaf", "right_art": "leaf"},
        {"left_count": 4, "right_count": 4, "left_art": "star", "right_art": "star"},
    ]}),
    "bigger_smaller_bigger": ("prek", {"ask": "bigger", "items": [
        {"art": "bell", "bigger_side": "left"},
        {"art": "leaf", "bigger_side": "right"},
        {"art": "house", "bigger_side": "left"},
    ]}),
    "bigger_smaller_smaller": ("prek", {"ask": "smaller", "items": [
        {"art": "bell", "bigger_side": "left"},
        {"art": "leaf", "bigger_side": "right"},
        {"art": "house", "bigger_side": "left"},
    ]}),
    "bigger_smaller_mixed": ("prek", {"items": [
        {"art": "bell", "ask": "bigger", "bigger_side": "left"},
        {"art": "leaf", "ask": "smaller", "bigger_side": "right"},
        {"art": "house", "ask": "bigger", "bigger_side": "right"},
    ]}),
    "order_by_size": ("prek", {"items": [
        {"art": "leaf", "order": [1, 0, 2]},
        {"art": "bell", "order": [2, 0, 1]},
    ]}),
    "pattern_ab": ("prek", {"rows": [
        {"seq": ["corn", "leaf", "corn", "leaf"], "choices": ["corn", "leaf"], "answer": "corn"},
        {"seq": ["star", "bell", "star", "bell"], "choices": ["star", "bell"], "answer": "star"},
    ]}),
    "category_sort": ("k", {"categories": ["Food", "Toys"], "items": [
        {"art": "corn", "category": "Food"},
        {"art": "ball", "category": "Toys"},
        {"art": "cake", "category": "Food"},
        {"art": "teddy_bear", "category": "Toys"},
    ]}),
    "match_same": ("prek", {"art": ["house", "bell", "leaf", "star"], "order": [2, 0, 3, 1]}),
    "find_and_color": ("prek", {
        "target_art": "star", "others": ["leaf", "corn", "bell"], "count": 3,
        "grid": ["star", "leaf", "star", "corn", "bell", "star", "leaf", "corn"],
    }),
    "addition_pictures": ("k", {"items": [
        {"art": "leaf", "a": 2, "b": 3, "answer": 5},
        {"art": "star", "a": 3, "b": 4, "answer": 7},
        {"art": "corn", "a": 1, "b": 4, "answer": 5},
    ]}),
    "subtraction_crossout": ("k", {"items": [
        {"art": "leaf", "total": 5, "take_away": 2, "answer": 3},
        {"art": "star", "total": 6, "take_away": 3, "answer": 3},
        {"art": "corn", "total": 7, "take_away": 2, "answer": 5},
    ]}),
    "number_bonds": ("k", {"items": [
        {"whole": 5, "part1": 2, "part2": None, "missing": "part2"},
        {"whole": 8, "part1": None, "part2": 3, "missing": "part1"},
        {"whole": None, "part1": 4, "part2": 3, "missing": "whole"},
    ]}),
    "number_line_jumps": ("1", {"max_num": 20, "items": [
        {"a": 7, "b": 3, "op": "+", "answer": 10},
        {"a": 12, "b": 4, "op": "-", "answer": 8},
        {"a": 9, "b": 5, "op": "+", "answer": 14},
    ]}),
    "missing_numbers": ("k", {"rows": [
        [1, 2, None, 4, 5],
        [6, None, 8, 9, None],
        [10, 11, 12, None, 14],
    ]}),
    "sequence_123": ("prek", {"rows": [
        [["seed", 1], ["sprout", 2], ["flower", 3]],
    ]}),
    "tens_ones": ("1", {"items": [
        {"tens": 1, "ones": 4, "number": 14},
        {"tens": 2, "ones": 3, "number": 23},
        {"tens": 3, "ones": 1, "number": 31},
    ]}),
    "clock_time_read": ("1", {"mode": "read", "items": [
        {"hour": 3, "minute": 30, "answer": "3:30"},
        {"hour": 7, "minute": 0, "answer": "7:00"},
        {"hour": 10, "minute": 30, "answer": "10:30"},
    ]}),
    "clock_time_draw": ("1", {"mode": "draw", "items": [
        {"hour": 4, "minute": 0},
        {"hour": 8, "minute": 30},
        {"hour": 11, "minute": 0},
    ]}),
    "count_money": ("2", {"items": [
        {"coins": ["q", "d", "p"], "total": 36},
        {"coins": ["d", "d", "n"], "total": 25},
        {"coins": ["q", "n", "p", "p"], "total": 32},
    ]}),
    "measure_length": ("1", {"unit": "cubes", "items": [
        {"art": "fish", "length": 4},
        {"art": "leaf", "length": 3},
        {"art": "corn", "length": 5},
    ]}),
    "arrays": ("2", {"items": [
        {"rows": 3, "cols": 2, "repeated": "2 + 2 + 2", "total": 6},
        {"rows": 2, "cols": 4, "repeated": "4 + 4", "total": 8},
    ]}),
    "picture_graph": ("k", {"categories": [
        {"art": "corn", "count": 4},
        {"art": "leaf", "count": 2},
        {"art": "star", "count": 5},
    ], "most": "star"}),
    "read_bar_graph": ("2", {
        "categories": [
            {"label": "red", "value": 7},
            {"label": "green", "value": 4},
            {"label": "blue", "value": 6},
        ],
        "questions": [
            {"q": "Which color got the most votes?", "answer": "red"},
            {"q": "Which color got the fewest votes?", "answer": "green"},
        ],
    }),
    "word_problem": ("1", {"items": [
        {"story": "Sam has 4 apples. He gets 3 more. How many apples now?", "answer": 7},
        {"story": "Mia has 9 stickers. She gives away 4. How many are left?", "answer": 5},
    ]}),
    "shape_hunt": ("k", {"rows": [
        {"target": "circle", "shapes": ["circle", "square", "circle", "triangle", "circle"]},
        {"target": "square", "shapes": ["triangle", "square", "circle", "square", "star"]},
    ]}),
    "position_words": ("k", {"items": [
        {"art": "cat", "ref_art": "box", "position": "above",
         "choices": [{"position": "above"}, {"position": "below"}]},
        {"art": "dog", "ref_art": "box", "position": "beside",
         "choices": [{"position": "beside"}, {"position": "below"}]},
    ]}),
    "beginning_sound": ("k", {"rows": [
        {"letter": "b", "items": [
            {"art": "bell", "word": "bell", "answer": "yes"},
            {"art": "sun", "word": "sun", "answer": "no"},
            {"art": "ball", "word": "ball", "answer": "yes"},
        ]},
        {"letter": "c", "items": [
            {"art": "cat", "word": "cat", "answer": "yes"},
            {"art": "cup", "word": "cup", "answer": "yes"},
            {"art": "fish", "word": "fish", "answer": "no"},
        ]},
    ]}),
    "letter_sound_write_first": ("k", {"items": [
        {"art": "cat", "word": "cat", "answer": "c"},
        {"art": "sun", "word": "sun", "answer": "s"},
        {"art": "bell", "word": "bell", "answer": "b"},
        {"art": "fish", "word": "fish", "answer": "f"},
    ]}),
    "letter_sound_write_last": ("1", {"items": [
        {"art": "cat", "word": "cat", "answer": "t", "pos": "last"},
        {"art": "sun", "word": "sun", "answer": "n", "pos": "last"},
        {"art": "cup", "word": "cup", "answer": "p", "pos": "last"},
        {"art": "dog", "word": "dog", "answer": "g", "pos": "last"},
    ]}),
    "letter_sound_write_missing": ("1", {"items": [
        {"art": "cake", "word": "cake", "answer": "a_e", "pos": "vowel", "choices": ["a_e", "a"]},
        {"art": "cat", "word": "cat", "answer": "a", "pos": "vowel", "choices": ["a", "o"]},
        {"art": "sun", "word": "sun", "answer": "u", "pos": "vowel", "choices": ["u", "i"]},
    ]}),
    "syllable_clap": ("k", {"items": [
        {"art": "cookie", "word": "cookie", "syllables": 2},
        {"art": "cat", "word": "cat", "syllables": 1},
        {"art": "butterfly", "word": "butterfly", "syllables": 3},
        {"art": "sun", "word": "sun", "syllables": 1},
    ]}),
    "rhyme": ("k", {"rows": [
        {"word": "cat", "art": "cat", "answer": "hat", "choices": [
            {"word": "hat", "art": "hat", "rhyme": True},
            {"word": "sun", "art": "sun", "rhyme": False},
        ]},
        {"word": "dog", "art": "dog", "answer": "frog", "choices": [
            {"word": "frog", "art": "frog", "rhyme": True},
            {"word": "cup", "art": "cup", "rhyme": False},
        ]},
    ]}),
    "digraph_sort": ("1", {"digraphs": ["sh", "ch"], "words": ["ship", "chip", "shop", "chin", "shell", "chat"]}),
    "blends_cvce_blend": ("1", {"mode": "blend", "bank": ["fr", "sp", "st"], "items": [
        {"word": "frog", "answer": "fr"},
        {"word": "spot", "answer": "sp"},
        {"word": "star", "answer": "st"},
    ]}),
    "blends_cvce_silent_e": ("2", {"mode": "cvce", "items": [
        {"word": "cake", "answer": "e"},
        {"word": "kite", "answer": "e"},
        {"word": "bone", "answer": "e"},
    ]}),
    "compound_words": ("2", {"items": [
        {"a": "sun", "b": "flower", "word": "sunflower"},
        {"a": "rain", "b": "bow", "word": "rainbow"},
        {"a": "cup", "b": "cake", "word": "cupcake"},
    ]}),
    "vowel_teams": ("2", {"items": [
        {"word": "rain", "misspell": "rane"},
        {"word": "boat", "misspell": "bote"},
        {"word": "seed", "misspell": "sede"},
        {"word": "coat", "misspell": "cote"},
    ]}),
    "word_search": ("k", {
        "words": ["CAT", "DOG", "SUN"],
        "grid": [
            ["C", "A", "T", "X", "M"],
            ["D", "O", "G", "Y", "N"],
            ["S", "U", "N", "P", "Q"],
            ["A", "B", "C", "D", "E"],
            ["F", "G", "H", "I", "J"],
        ],
    }),
    "label_picture": ("k", {
        "word_bank": ["corn", "leaf", "star", "bell"],
        "items": [
            {"art": "corn", "answer": "corn"},
            {"art": "leaf", "answer": "leaf"},
            {"art": "star", "answer": "star"},
            {"art": "bell", "answer": "bell"},
        ],
    }),
    "fill_in_the_blank": ("k", {
        "bank": ["cat", "dog", "sun"],
        "items": [
            {"sentence": "The ___ naps on the mat.", "answer": "cat"},
            {"sentence": "The ___ runs fast.", "answer": "dog"},
            {"sentence": "The ___ is bright.", "answer": "sun"},
        ],
    }),
    "read_and_match": ("k", {"items": [
        {"sentence": "The teddy bear is soft.", "art": "teddy_bear"},
        {"sentence": "The cat naps.", "art": "cat"},
        {"sentence": "The sun is bright.", "art": "sun"},
    ]}),
    "picture_sentence": ("k", {
        "items": [
            {"art": "cat", "word": "cat", "sample": "The cat naps."},
            {"art": "dog", "word": "dog", "sample": "The dog runs."},
            {"art": "sun", "word": "sun", "sample": "The sun is warm."},
        ],
        "words": ["cat", "dog", "sun"],
    }),
    "reading_comprehension": ("k", {
        "passage": ["The cat naps on a red mat.", "The dog runs to the big tree."],
        "questions": [
            {"q": "Who naps on the mat?", "choices": ["the cat", "the dog"], "answer": "the cat"},
            {"q": "The dog runs to the tree.", "yes": True},
        ],
    }),
    "story_retell": ("k", {
        "passage": "First the cat naps. Next the dog runs. Last they eat lunch.",
        "events": ["The dog runs.", "They eat lunch.", "The cat naps."],
        "order": [2, 3, 1],
    }),
    "sentence_starter": ("1", {
        "starter": "I like to",
        "words": ["run", "jump", "read", "play"],
        "sample_sentences": ["I like to run in the park.", "I like to read books."],
    }),
    "list_writing": ("1", {"lines": 4, "sample_list": ["apples", "pears", "grapes", "plums"]}),
    "opinion_writing": ("1", {
        "prompt": "Cats or dogs?",
        "choices": ["cats", "dogs"],
        "sample": {"choice_index": 0, "opinion": "I like cats best.", "reason1": "Cats are soft and quiet."},
    }),
    "how_to_writing": ("1", {
        "topic": "How to brush your teeth",
        "steps": [
            {"label": "First", "sample": "First, get a toothbrush."},
            {"label": "Next", "sample": "Next, add toothpaste."},
            {"label": "Last", "sample": "Last, brush and rinse."},
        ],
    }),
    "friendly_letter": ("1", {
        "recipient": "Sam",
        "sample": {
            "date": "May 1",
            "greeting": "Dear Sam,",
            "body": ["How are you doing today?", "I hope we can play soon."],
            "closing": "Your friend,",
            "signature": "Mia",
        },
    }),
    "fix_sentence": ("1", {"items": [
        {"wrong": "the cat naps", "right": "The cat naps."},
        {"wrong": "my dog can run", "right": "My dog can run."},
        {"wrong": "we see a big sun", "right": "We see a big sun."},
        {"wrong": "sam has a red hat", "right": "Sam has a red hat."},
    ]}),
    "maze_numbered": ("prek", {
        "rows": 4, "cols": 4, "seed": 1, "start_art": "cat", "end_art": "dog",
        "path": {"from": 1, "step": 1},
    }),
    "maze_path": ("k", {"rows": 4, "cols": 4, "seed": 2, "start_art": "cat", "end_art": "dog"}),
    "color_by_code": ("k", {
        "art": "cat",
        "code": {"1": ["red", "#e74c3c"], "2": ["blue", "#3498db"]},
        "regions": [[0.2, 0.2, "1"], [0.5, 0.5, "2"]],
    }),
    "sudoku": ("k", {"size": 4}),
    "crossword": ("k", {"words": ["cat", "hat", "sun"]}),
    "word_scramble": ("k", {"words": ["cat", "sun", "dog", "hat"]}),
    "secret_code": ("k", {"messages": ["HI", "CAT"]}),
    "hidden_picture": ("prek", {"targets": ["star"], "count": 3}),
    "spot_the_difference": ("prek", {"count": 3}),
    "logic_grid": ("k", {"clues": ["Sam has the cat.", "Mia does not have the fish."]}),
    "living_nonliving": ("k", {"items": [{"art": "dog"}, {"art": "rock"}]}),
    "weather_seasons": ("k", {"items": []}),
    "five_senses": ("k", {"items": []}),
    "animal_habitats": ("k", {"items": []}),
    "plant_parts": ("k", {"items": []}),
    "sink_float": ("k", {"items": []}),
    "plant_life_cycle": ("k", {"items": []}),
    "custom_svg": ("k", {
        "base_svg": "<rect x='120' y='120' width='200' height='120' fill='none' stroke='#000' stroke-width='3'/>",
        "answer_svg": "<text x='220' y='190' font-size='32' fill='#d62828' text-anchor='middle'>1</text>",
    }),
}


def _make_activity(mode: str) -> tuple[str, dict]:
    grade, params = FIXTURES[mode]
    rec = MODES[mode]
    d = direction_for(mode, grade)
    if "{target}" in d:
        t = params.get("target_art") or "star"
        d = d.replace("{target}", str(t))
    act = {
        "type": rec["activity_type"],
        "mode": mode,
        "title": mode.replace("_", " ").title(),
        "skill": rec["template"].replace("_", " ").title(),
        "instr": d,
        "params": copy.deepcopy(params),
    }
    return grade, act


def test_fixtures_cover_all_78_modes():
    assert len(MODES) == 78
    assert set(FIXTURES) == set(MODES)


@pytest.mark.parametrize("mode", sorted(MODES))
def test_fixture_validates_in_v2(mode):
    grade, act = _make_activity(mode)
    errs = errors_only(validate_activity(act, grade))
    assert errs == [], f"{mode}: {errs}"


# ---- Render & deterministic DOM/direction/key checks across all 78 modes -----------------------------------

@pytest.mark.parametrize("mode", sorted(MODES))
def test_render_classic_mode_dom_checks(mode, tmp_path):
    grade, act = _make_activity(mode)
    ra = REN.render_activity(act, grade=grade, template_id="classic-default", work_dir=tmp_path)
    issues = C.check_rendered_activity(ra, act)
    assert issues == [], f"classic {mode}: {issues}"


@pytest.mark.parametrize("mode", sorted(MODES))
def test_render_multisection_mode_dom_checks(mode, tmp_path):
    grade, act = _make_activity(mode)
    ra = REN.render_activity(act, grade=grade, template_id="multi-section-branded", work_dir=tmp_path)
    issues = C.check_rendered_activity(ra, act)
    assert issues == [], f"multi-section {mode}: {issues}"


# ---- Real Chromium / Playwright layout checks across all 78 modes (classic + multi-section) ----------------

def test_chromium_layout_all_78_modes_classic(tmp_path):
    frags: list[str] = []
    for mode in sorted(MODES):
        grade, act = _make_activity(mode)
        ra = REN.render_activity(act, grade=grade, template_id="classic-default", work_dir=tmp_path)
        frags.append(ra.student_html)
        if ra.key_html:
            frags.append(ra.key_html)
    rep = C.chromium_check_fragments(frags, include_ms_css=True)
    assert rep["pages_checked"] == len(frags)
    assert rep["ok"], f"Classic Chromium issues ({len(rep['issues'])}): {rep['issues'][:10]}"


def test_chromium_layout_all_78_modes_multisection(tmp_path):
    frags: list[str] = []
    for mode in sorted(MODES):
        grade, act = _make_activity(mode)
        ra = REN.render_activity(act, grade=grade, template_id="multi-section-branded", work_dir=tmp_path)
        frags.append(ra.student_html)
        if ra.key_html:
            frags.append(ra.key_html)
    rep = C.chromium_check_fragments(frags, include_ms_css=True)
    assert rep["pages_checked"] == len(frags)
    assert rep["ok"], f"Multi-section Chromium issues ({len(rep['issues'])}): {rep['issues'][:10]}"


def test_chromium_layout_all_classic_template_skins(tmp_path):
    grade, act = _make_activity("count_and_circle")
    frags: list[str] = []
    for tid in REN.CLASSIC_TEMPLATES:
        ra = REN.render_activity(act, grade=grade, template_id=tid, work_dir=tmp_path)
        assert C.check_rendered_activity(ra, act) == []
        frags.append(ra.student_html)
        if ra.key_html:
            frags.append(ra.key_html)
    rep = C.chromium_check_fragments(frags, include_ms_css=False)
    assert rep["pages_checked"] == len(frags)
    assert rep["ok"], rep["issues"]


# ---- Full multi-page v2 packet render (What's Included + mixed activities + answer keys) -------------------

def _sample_packet() -> dict:
    # Mix of keyed math, keyed literacy, no-key tracing, science, and puzzle — plus a long title to verify zero '...'
    modes = [
        ("count_and_write", "Counting Farm Harvest Pictures And Writing Numbers"),
        ("trace_words", "Tracing Everyday Sight Words"),
        ("reading_comprehension", "Reading Short Classroom Stories And Answering Questions"),
        ("living_nonliving", "Sorting Living And Nonliving Things"),
        ("sudoku", "Number Logic Sudoku Challenge"),
    ]
    acts = []
    for m, title in modes:
        _, a = _make_activity(m)
        a["title"] = title
        acts.append(a)
    return {
        "title": "Kindergarten Mixed Practice Packet",
        "slug": "kindergarten-mixed-practice-k",
        "grade": "k",
        "brand": "Simply Wonder Studio",
        "activities": acts,
    }


@pytest.mark.parametrize("template_id", ["classic-default", "dashed-grid", "multi-section-branded"])
def test_full_packet_render_and_chromium_gate(template_id, tmp_path):
    pkt = _sample_packet()
    assert errors_only(validate_packet(pkt)) == []
    rp = REN.render_packet(pkt, template_id=template_id, work_dir=tmp_path)
    # 1 TOC + 5 activities + 1 divider + 4 answer keys (trace_words has no key) = 11 pages
    assert len(rp.pages) == 11
    assert rp.divider_page == 7
    assert len(rp.keymap) == 4
    dom_issues = C.check_rendered_packet(rp, pkt)
    assert dom_issues == [], dom_issues
    rep = C.chromium_layout_check(rp.html)
    assert rep["pages_checked"] == 11
    assert rep["ok"], rep["issues"]


# ---- Negative checks for checks.py -------------------------------------------------------------------------

def test_checks_catch_missing_direction_and_truncated_toc():
    grade, act = _make_activity("count_and_circle")
    ra = REN.render_activity(act, grade=grade, template_id="classic-default")
    bad = copy.copy(ra)
    bad.student_html = ra.student_html.replace(ra.direction, "Do something else.")
    codes = {i.code for i in C.check_rendered_activity(bad, act)}
    assert "direction_missing" in codes

    toc_issues = C.check_toc_html("<svg><text>What's Included</text><text>Long title...</text></svg>")
    assert {i.code for i in toc_issues} == {"toc_truncated"}


def test_chromium_check_catches_real_overflow():
    bad_html = REN.wrap_document([
        '<div class="page ms-page" data-v2-mode="test" data-v2-role="activity">'
        '<div class="rows"><div class="row" style="flex:1 1 0">'
        '<section class="sec" style="height:80px;overflow:hidden"><div class="sec-b">'
        '<div style="height:400px;width:200px">overflow</div>'
        '</div></section></div></div></div>'
    ], include_ms_css=True)
    rep = C.chromium_layout_check(bad_html)
    assert rep["pages_checked"] == 1
    assert not rep["ok"]
    assert any(i["code"] == "section_overflow" for i in rep["issues"])


def test_whats_included_legend_matches_v2_page_numbering(tmp_path):
    pkt = _sample_packet()
    # With cover placeholder: Cover=1, What's Included=2, Activities=3–7, Divider=8, Keys=9–12
    rp_cov = REN.render_packet(pkt, template_id="classic-default", work_dir=tmp_path, include_cover_placeholder=True)
    toc_cov = next(pg["html"] for pg in rp_cov.pages if pg["role"] == "toc")
    vis_cov = C.extract_visible_text(toc_cov)
    assert "Cover" in vis_cov
    assert "What's Included (this page)" in vis_cov
    assert "Thank You" not in vis_cov
    assert "3–7" in vis_cov
    assert "4–7" not in vis_cov
    assert "Answer Keys divider" in vis_cov
    assert "9–12" in vis_cov

    # Without cover placeholder: What's Included=1, Activities=2–6, Divider=7, Keys=8–11
    rp_nocov = REN.render_packet(pkt, template_id="classic-default", work_dir=tmp_path, include_cover_placeholder=False)
    toc_nocov = next(pg["html"] for pg in rp_nocov.pages if pg["role"] == "toc")
    vis_nocov = C.extract_visible_text(toc_nocov)
    assert "Thank You" not in vis_nocov
    assert "2–6" in vis_nocov
    assert "8–11" in vis_nocov


def test_m4_regressions_cover_title_ms_badge_reading_wrap_sequence_dict(tmp_path):
    # 1. Long cover title fits without svg_text_overflow
    pkt = _sample_packet()
    pkt["title"] = "Weather and Seasons Science Activities for Preschool and Kindergarten Learners"
    rp = REN.render_packet(pkt, template_id="dashed-grid", work_dir=tmp_path, include_cover_placeholder=True)
    rep = C.chromium_layout_check(rp.html)
    assert rep["ok"], rep["issues"]

    # 2. multi-section-branded long skill badge & 4-item measure_length fit without overflow
    _, a_arr = _make_activity("arrays")
    a_arr["skill"] = "Write each array's row count, column count, repeated-addition equation, and total."
    _, a_meas = _make_activity("measure_length")
    a_meas["params"]["items"] = [
        {"art": "frog", "length": 4, "answer": 4},
        {"art": "carrot", "length": 6, "answer": 6},
        {"art": "feather", "length": 5, "answer": 5},
        {"art": "toy_train", "length": 8, "answer": 8},
    ]
    pkt_ms = {
        "title": "Second Grade Math Review",
        "slug": "second-grade-math-review-2nd",
        "grade": "2nd",
        "brand": "Miss Little Learners",
        "activities": [a_arr, a_meas],
    }
    rp_ms = REN.render_packet(pkt_ms, template_id="multi-section-branded", work_dir=tmp_path, include_cover_placeholder=True)
    rep_ms = C.chromium_layout_check(rp_ms.html)
    assert rep_ms["ok"], rep_ms["issues"]

    # 3. Classic reading_comprehension single-string passage wraps inside SVG bounds
    _, a_rc = _make_activity("reading_comprehension")
    a_rc["params"]["passage"] = "I am in the school library. I pick a book. The book has a red hen. The hen can run fast."
    a_rc["params"]["art"] = "hen"
    ra_rc = REN.render_activity(a_rc, grade="k", template_id="classic-default", work_dir=tmp_path, validate=False)
    rep_rc = C.chromium_layout_check(REN.wrap_document([ra_rc.student_html], include_ms_css=False))
    assert rep_rc["ok"], rep_rc["issues"]

    # 4. sequence_123 dict row items normalize cleanly to [art, order]
    _, a_seq = _make_activity("sequence_123")
    a_seq["params"]["rows"] = [[{"art": "seed", "order": 1}, {"art": "sprout", "order": 2}, {"art": "apple", "order": 3}]]
    ra_seq = REN.render_activity(a_seq, grade="1st", template_id="classic-default", work_dir=tmp_path, validate=False)
    assert 'data-v2-mode="sequence_123"' in ra_seq.student_html
