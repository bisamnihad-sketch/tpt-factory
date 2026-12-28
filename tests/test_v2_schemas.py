"""Milestone 1 tests for the iTPT v2 schema registry + validator (tools/oakwonder/v2)."""
from __future__ import annotations

import copy
import json
import statistics
import time

import pytest

import _support  # noqa: F401  (import paths + isolated env)

from oakwonder.v2 import registry as R
from oakwonder.v2 import schemas as S
from oakwonder.v2 import validator as V


def act(t, params, instr=None, grade="k"):
    mode = R.mode_for(R.canonical_type(t) or t, params) if (R.canonical_type(t)) else None
    if instr is None and mode:
        instr = R.direction_for(mode, grade, params)
    return {"type": t, "instr": instr or "", "params": params}


def errors(activity, grade, **kw):
    return [e for e in V.validate_activity(activity, grade, 0, **kw) if e["severity"] == "error"]


def codes(activity, grade, **kw):
    return {e["code"] for e in errors(activity, grade, **kw)}


# ---- registry -----------------------------------------------------------------------------------------------
def test_twenty_templates_and_modes():
    assert len(R.TEMPLATES) == 20
    assert len(R.MODES) >= 55
    for m, rec in R.MODES.items():
        assert rec["template"] in R.TEMPLATES
        for key in ("template", "mode", "grades", "fields", "picture_policy", "direction", "answer_rule", "key_rule"):
            assert key in rec, (m, key)
        assert rec["grades"], m
        assert set(rec["direction"]) == set(R.BANDS)


def test_every_template_has_modes():
    for t in R.TEMPLATES:
        assert R.modes_for_template(t), t


def test_band_types_match_rulebook():
    from oakwonder import rulebook as RB
    for b in R.BANDS:
        assert sorted(R.BAND_TYPES[b]) == sorted(RB.BAND_TYPES[b]), b


def curriculum_mechanics():
    from pathlib import Path
    here = Path(__file__).resolve().parents[1]
    for p in (here / "tools" / "config" / "curriculum.json", Path("/opt/tpt/TPT/tools/config/curriculum.json")):
        if p.exists():
            break
    d = json.loads(p.read_text())
    return sorted({m for s in d["skills"].values() for m in s["mechanics"]})


def test_curriculum_mechanics_covered():
    mech = curriculum_mechanics()
    assert len(mech) == 62
    for m in mech:
        assert m in R.TYPE_MODES, m
    for s in R.SCIENCE_TYPES:
        assert s in R.TYPE_MODES
    for p in R.PUZZLE_MODES:
        assert p in R.TYPE_MODES
    assert "custom_svg" in R.TYPE_MODES


ALL_TYPES = sorted(set(t for b in R.BANDS for t in R.BAND_TYPES[b]) | {"custom_svg"})


@pytest.mark.parametrize("t", ALL_TYPES)
@pytest.mark.parametrize("g", R.BANDS)
def test_map_coverage_and_off_grade_rejection(t, g):
    allowed = t == "custom_svg" or t in R.BAND_TYPES[g]
    if allowed:
        template, mode = R.map_blueprint_type(t, g)
        assert template == R.TYPE_TEMPLATE[t]
        assert R.MODES[mode]["activity_type"] == t
    else:
        with pytest.raises(R.MappingError) as ex:
            R.map_blueprint_type(t, g)
        assert ex.value.code == "off_grade"


def test_unsupported_type_rejected_never_swapped():
    with pytest.raises(R.MappingError) as ex:
        R.map_blueprint_type("quantum_sudoku_deluxe", "k")
    assert ex.value.code == "unsupported_type"
    with pytest.raises(R.MappingError) as ex:
        R.map_blueprint_type("count_and_write", "3rd")
    assert ex.value.code == "unknown_grade"


def test_aliases_resolve_to_same_task():
    assert R.map_blueprint_type("number_tracing", "PreK") == ("tracing", "trace_numbers")
    assert R.map_blueprint_type("cryptogram", "2nd")[1] == "secret_code"
    with pytest.raises(R.MappingError):
        R.map_blueprint_type("counting", "2nd")  # alias of count_and_circle, off grade for 2nd


def test_grade_aliases():
    assert R.norm_grade("Kindergarten") == "k"
    assert R.norm_grade(["PreK"]) == "prek"
    assert R.norm_grade("2nd") == "2"


def test_variant_modes():
    assert R.mode_for("bigger_smaller", {"ask": "smaller"}) == "bigger_smaller_smaller"
    assert R.mode_for("bigger_smaller", {"items": [{"ask": "bigger"}, {"ask": "smaller"}]}) == "bigger_smaller_mixed"
    assert R.mode_for("clock_time", {"mode": "draw"}) == "clock_time_draw"
    assert R.mode_for("trace_sentences", {"copy": True}) == "trace_sentences_copy"
    assert R.mode_for("maze", {}) == "maze_path"
    assert R.mode_for("maze", {"path": {"from": 1}}) == "maze_numbered"
    assert R.direction_for("trace_sentences_copy", "k") == "Trace each sentence, then copy it on the line below."


def test_directions_align_with_task_contract():
    from oakwonder import task_contract as TC
    for t, c in TC.CONTRACTS.items():
        mode = R.TYPE_MODES[t][0]
        got = R.MODES[mode]["direction"]["k"]
        if t == "find_and_color":
            assert got.startswith("Color every")
            continue
        assert got == c["instr"], (t, got, c["instr"])


# ---- schemas ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("mode", sorted(R.MODES))
def test_schema_builds_for_every_mode(mode):
    g = R.MODES[mode]["grades"][0]
    sch = S.build_schema(mode, g, ["corn", "leaf"], ["cat", "dog"])
    assert sch["properties"]["type"]["const"] == R.MODES[mode]["activity_type"]
    assert sch["x-v2"]["mode"] == mode
    json.dumps(sch)


def test_schema_enums_and_store_slices():
    sch = S.build_schema("pattern_ab", "prek", ["corn", "leaf"], None)
    row = sch["properties"]["params"]["properties"]["rows"]["items"]
    assert row["properties"]["answer"]["enum"] == ["corn", "leaf"]
    pool = [f"pic{i}" for i in range(20)]
    a1, w1 = S.store_allowed_lists(pool, ["a", "b", "c", "d", "e", "f"], store="store-a")
    a2, _ = S.store_allowed_lists(pool, None, store="store-b")
    assert 0 < len(a1) < len(pool)
    assert a1 == S.store_allowed_lists(pool, None, store="store-a")[0]
    assert set(a1) <= set(pool) and set(a2) <= set(pool)
    with pytest.raises(ValueError):
        S.build_schema("count_and_write", "prek")


def test_label_schema_only_one_word_pictures():
    names = S.picture_names()
    if not names:
        pytest.skip("mstheme.NAMES unavailable")
    sch = S.build_schema("label_picture", "k", ["candy_cane", "corn", "leaf"], None)
    enum = sch["properties"]["params"]["properties"]["items"]["items"]["properties"]["art"]["enum"]
    assert "candy_cane" not in enum and "corn" in enum


def test_packet_schema():
    sch = S.packet_schema([("count_and_circle", "prek"), ("trace_numbers", "prek")])
    assert len(sch["properties"]["activities"]["prefixItems"]) == 2


# ---- valid fixtures per mode --------------------------------------------------------------------------------
VALID = {
    "count_and_circle": ("prek", {"items": [{"art": "corn", "count": 3, "choices": [2, 3, 4]}]}),
    "count_and_write": ("k", {"items": [{"art": "corn", "count": 6, "answer": 6}]}),
    "ten_frames": ("k", {"items": [{"art": "corn", "count": 7}]}),
    "trace_numbers": ("prek", {"numbers": [1, 2, 3, 4, 5]}),
    "trace_shapes": ("prek", {"shapes": ["circle", "square", "triangle"]}),
    "dot_to_dot": ("prek", {"art": "star", "max_num": 5}),
    "trace_words": ("k", {"words": [{"word": "cat", "art": "cat"}, "dog"]}),
    "trace_and_copy_words": ("k", {"words": [{"word": "sun", "art": "sun"}]}),
    "trace_sentences": ("k", {"sentences": [{"sentence": "I see a cat.", "art": "cat"}]}),
    "trace_sentences_copy": ("k", {"copy": True, "sentences": ["I see a dog."]}),
    "compare_quantities": ("k", {"items": [{"left_count": 5, "right_count": 3, "left_art": "corn", "right_art": "corn"}]}),
    "bigger_smaller_bigger": ("prek", {"ask": "bigger", "items": [{"art": "bell", "bigger_side": "left"}]}),
    "bigger_smaller_smaller": ("prek", {"ask": "smaller", "items": [{"art": "bell", "bigger_side": "left"}]}),
    "bigger_smaller_mixed": ("prek", {"items": [{"art": "bell", "ask": "bigger", "bigger_side": "left"},
                                              {"art": "bell", "ask": "smaller", "bigger_side": "left"}]}),
    "order_by_size": ("prek", {"items": [{"art": "leaf", "order": [1, 0, 2]}]}),
    "pattern_ab": ("prek", {"rows": [{"seq": ["corn", "leaf", "corn", "leaf"], "choices": ["corn", "leaf"], "answer": "corn"}]}),
    "category_sort": ("k", {"categories": ["Food", "Toys"], "items": [{"art": "corn", "category": "Food"},
                                                                   {"art": "ball", "category": "Toys"}]}),
    "match_same": ("prek", {"art": ["house", "bell", "leaf"], "order": [2, 0, 1]}),
    "find_and_color": ("prek", {"target_art": "star", "others": ["leaf", "corn"], "count": 2,
                               "grid": ["star", "leaf", "star", "corn"]}),
    "addition_pictures": ("k", {"items": [{"art": "leaf", "a": 2, "b": 3, "answer": 5}]}),
    "subtraction_crossout": ("k", {"items": [{"art": "leaf", "total": 5, "take_away": 2, "answer": 3}]}),
    "number_bonds": ("k", {"items": [{"whole": 5, "part1": 2, "part2": None, "missing": "part2"}]}),
    "number_line_jumps": ("1", {"max_num": 20, "items": [{"a": 7, "b": 3, "op": "+", "answer": 10}]}),
    "missing_numbers": ("k", {"rows": [[1, 2, None, 4, 5]]}),
    "sequence_123": ("prek", {"rows": [[["seed", 1], ["sprout", 2], ["flower", 3]]]}),
    "tens_ones": ("1", {"items": [{"tens": 1, "ones": 4, "number": 14}]}),
    "clock_time_read": ("1", {"mode": "read", "items": [{"hour": 3, "minute": 30, "answer": "3:30"}]}),
    "clock_time_draw": ("1", {"mode": "draw", "items": [{"hour": 4, "minute": 0}]}),
    "count_money": ("2", {"items": [{"coins": ["q", "d", "p"], "total": 36}]}),
    "measure_length": ("1", {"unit": "cubes", "items": [{"art": "fish", "length": 4}]}),
    "arrays": ("2", {"items": [{"rows": 3, "cols": 2, "repeated": "2 + 2 + 2", "total": 6}]}),
    "picture_graph": ("k", {"categories": [{"art": "corn", "count": 4}, {"art": "leaf", "count": 2}], "most": "corn"}),
    "read_bar_graph": ("2", {"categories": [{"label": "red", "value": 7}, {"label": "green", "value": 4}],
                            "questions": [{"q": "Which color got the most votes?", "answer": "red"}]}),
    "word_problem": ("1", {"items": [{"story": "Sam has 4 apples. He gets 3 more. How many apples now?", "answer": 7}]}),
    "shape_hunt": ("k", {"rows": [{"target": "circle", "shapes": ["circle", "square", "circle"]}]}),
    "position_words": ("k", {"items": [{"art": "cat", "ref_art": "box", "position": "above",
                                      "choices": [{"position": "above"}, {"position": "below"}]}]}),
    "beginning_sound": ("k", {"rows": [{"letter": "b", "items": [{"art": "bell", "word": "bell", "answer": "yes"},
                                                             {"art": "sun", "word": "sun", "answer": "no"}]}]}),
    "letter_sound_write_first": ("k", {"items": [{"art": "cat", "word": "cat", "answer": "c"}]}),
    "letter_sound_write_last": ("1", {"items": [{"art": "cat", "word": "cat", "answer": "t", "pos": "last"}]}),
    "letter_sound_write_missing": ("1", {"items": [{"art": "cake", "word": "cake", "answer": "a_e", "pos": "vowel",
                                                  "choices": ["a_e", "a"]}]}),
    "syllable_clap": ("k", {"items": [{"art": "cookie", "word": "cookie", "syllables": 2}]}),
    "rhyme": ("k", {"rows": [{"word": "cat", "art": "cat", "answer": "hat", "choices": [
        {"word": "hat", "art": "hat", "rhyme": True}, {"word": "sun", "art": "sun", "rhyme": False}]}]}),
    "digraph_sort": ("1", {"digraphs": ["sh", "ch"], "words": ["ship", "chip"]}),
    "blends_cvce_blend": ("1", {"mode": "blend", "bank": ["fr", "sp"], "items": [{"word": "frog", "answer": "fr"}]}),
    "blends_cvce_silent_e": ("2", {"mode": "cvce", "items": [{"word": "cake", "answer": "e"}]}),
    "compound_words": ("2", {"items": [{"a": "sun", "b": "flower", "word": "sunflower"}]}),
    "vowel_teams": ("2", {"items": [{"word": "rain", "misspell": "rane"}]}),
    "word_search": ("k", {"words": ["CAT", "DOG"], "grid": [["C", "A", "T", "X"], ["D", "O", "G", "Y"], ["A", "B", "C", "D"],
                                                        ["E", "F", "G", "H"]]}),
    "label_picture": ("k", {"word_bank": ["corn", "leaf"], "items": [{"art": "corn", "answer": "corn"},
                                                                  {"art": "leaf", "answer": "leaf"}]}),
    "fill_in_the_blank": ("k", {"bank": ["cat", "dog"], "items": [{"sentence": "The ___ naps.", "answer": "cat"}]}),
    "read_and_match": ("k", {"items": [{"sentence": "The teddy bear is big.", "art": "teddy_bear"},
                                     {"sentence": "The cat naps.", "art": "cat"}]}),
    "picture_sentence": ("k", {"items": [{"art": "cat", "word": "cat", "sample": "The cat naps."}], "words": ["cat"]}),
    "reading_comprehension": ("k", {"passage": ["The cat naps.", "The dog runs."], "questions": [
        {"q": "Who naps?", "choices": ["the cat", "the dog"], "answer": "the cat"},
        {"q": "The dog runs.", "yes": True}]}),
    "story_retell": ("k", {"passage": "First the cat naps. Next the dog runs. Last they eat.",
                          "events": ["The dog runs.", "They eat.", "The cat naps."], "order": [2, 3, 1]}),
    "sentence_starter": ("1", {"starter": "I like to", "words": ["run", "jump"], "sample_sentences": ["I like to run."]}),
    "list_writing": ("1", {"lines": 4, "sample_list": ["apples", "pears"]}),
    "opinion_writing": ("1", {"prompt": "Cats or dogs?", "choices": ["cats", "dogs"], "sample": {"choice_index": 0}}),
    "how_to_writing": ("1", {"topic": "How to brush teeth", "steps": [{"label": "First", "sample": "First, get a brush."}]}),
    "friendly_letter": ("1", {"recipient": "Sam", "sample": {"date": "May 1", "greeting": "Dear Sam,", "body": ["Hi!"],
                                                           "closing": "Your friend,", "signature": "Mia"}}),
    "fix_sentence": ("1", {"items": [{"wrong": "the cat naps", "right": "The cat naps."}]}),
    "maze_numbered": ("prek", {"rows": 3, "cols": 3, "seed": 1, "start_art": "cat", "end_art": "dog",
                              "path": {"from": 1, "step": 1}}),
    "maze_path": ("k", {"rows": 4, "cols": 4, "seed": 2, "start_art": "cat", "end_art": "dog"}),
    "color_by_code": ("k", {"art": "cat", "code": {"1": ["red", "#f00"], "2": ["blue", "#00f"]},
                           "regions": [[0.1, 0.2, "1"], [0.3, 0.4, "2"]]}),
    "sudoku": ("k", {"size": 4}),
    "crossword": ("k", {"words": ["cat"]}),
    "word_scramble": ("k", {"words": ["cat"]}),
    "secret_code": ("k", {"messages": ["HI"]}),
    "hidden_picture": ("prek", {"targets": ["cat"], "count": 1}),
    "spot_the_difference": ("prek", {"count": 3}),
    "logic_grid": ("k", {"clues": ["Sam has the cat."]}),
    "living_nonliving": ("k", {"items": [{"art": "dog"}, {"art": "rock"}]}),
    "weather_seasons": ("k", {"items": []}),
    "five_senses": ("k", {"items": []}),
    "animal_habitats": ("k", {"items": []}),
    "plant_parts": ("k", {"items": []}),
    "sink_float": ("k", {"items": []}),
    "plant_life_cycle": ("k", {"items": []}),
    "custom_svg": ("k", {"base_svg": "<rect/>", "answer_svg": "<text>1</text>"}),
}


def test_valid_fixture_for_every_mode():
    assert set(VALID) == set(R.MODES), (set(R.MODES) - set(VALID), set(VALID) - set(R.MODES))


@pytest.mark.parametrize("mode", sorted(VALID))
def test_valid_fixture_passes(mode):
    grade, params = VALID[mode]
    t = R.MODES[mode]["activity_type"]
    a = act(t, copy.deepcopy(params), grade=grade)
    assert R.mode_for(t, params) == mode
    errs = errors(a, grade)
    assert errs == [], errs


# ---- invalid fixtures: exact field-level errors -------------------------------------------------------------
def one(activity, grade, **kw):
    errs = errors(activity, grade, **kw)
    assert errs, "expected an error"
    return errs


def test_missing_required_field():
    errs = one(act("count_and_write", {"art": "corn"}), "k")
    assert any(e["code"] == "missing" and e["field"] == "params.items" for e in errs)


def test_wrong_type():
    errs = one(act("addition_pictures", {"items": [{"a": "two", "b": 3}]}), "k")
    assert any(e["code"] == "type" and e["field"] == "params.items[0].a" for e in errs)


def test_off_grade_activity():
    errs = one(act("addition_pictures", {"items": [{"a": 1, "b": 1}]}), "PreK")
    assert errs[0]["code"] == "off_grade" and errs[0]["field"] == "type"


def test_unsupported_activity():
    errs = one({"type": "made_up_type", "instr": "x", "params": {}}, "k")
    assert errs[0]["code"] == "unsupported_type"


@pytest.mark.parametrize("t,params,field", [
    ("addition_pictures", {"items": [{"a": 2, "b": 3, "answer": 6}]}, "params.items[0].answer"),
    ("subtraction_crossout", {"items": [{"total": 5, "take_away": 2, "answer": 4}]}, "params.items[0].answer"),
    ("number_bonds", {"items": [{"whole": 5, "part1": 2, "part2": 2}]}, "params.items[0]"),
    ("count_money", {"items": [{"coins": ["q", "d"], "total": 30}]}, "params.items[0].total"),
    ("arrays", {"items": [{"rows": 3, "cols": 2, "total": 5}]}, "params.items[0].total"),
    ("clock_time", {"items": [{"hour": 3, "minute": 30, "answer": "4:30"}]}, "params.items[0].answer"),
    ("compound_words", {"items": [{"a": "sun", "b": "flower", "word": "sunshine"}]} , "params.items[0].word"),
    ("pattern_ab", {"rows": [{"seq": ["a", "b", "a", "b"], "choices": ["a", "b"], "answer": "b"}]}, "params.rows[0].answer"),
    ("letter_sound_write", {"items": [{"art": "cat", "word": "cat", "answer": "t"}]}, "params.items[0].answer"),
    ("word_problem", {"items": [{"story": "Sam has 4 apples. He gets 3 more. How many now?", "answer": 8}]},
     "params.items[0].answer"),
])
def test_wrong_answers(t, params, field):
    g = R.MODES[R.TYPE_MODES[t][0]]["grades"][-1]
    errs = one(act(t, params, grade=g), g)
    assert any(e["code"] == "wrong_answer" and e["field"] == field for e in errs), errs


def test_count_and_circle_missing_choices():
    errs = one(act("count_and_circle", {"items": [{"art": "corn", "count": 3}]}), "prek")
    assert any(e["code"] == "missing_choices" for e in errs)


def test_count_and_circle_answer_not_in_choices():
    errs = one(act("count_and_circle", {"items": [{"art": "corn", "count": 3, "choices": [1, 2, 4]}]}), "prek")
    assert any(e["code"] == "answer_not_in_choices" for e in errs)


def test_choice_question_without_choices():
    p = {"passage": "The cat naps.", "questions": [{"q": "Who naps?", "choices": [], "answer": "the cat"}]}
    errs = one(act("reading_comprehension", p), "k")
    assert any(e["code"] == "missing_choices" for e in errs)


def test_yes_no_question_answer():
    p = {"passage": "The cat naps.", "questions": [{"q": "The dog runs.", "yes": "maybe"}]}
    errs = one(act("reading_comprehension", p), "k")
    assert any(e["field"] == "params.questions[0].yes" for e in errs)


def test_question_answer_not_in_choices():
    p = {"passage": "The cat naps.", "questions": [{"q": "Who naps?", "choices": ["the cat", "the dog"], "answer": "a hen"}]}
    errs = one(act("reading_comprehension", p), "k")
    assert any(e["code"] == "answer_not_in_choices" for e in errs)


def test_prek_number_bound():
    errs = one(act("dot_to_dot", {"art": "star", "max_num": 10}), "prek")
    assert any(e["code"] == "grade_bound" for e in errs)


def test_disallowed_picture_enum():
    a = act("pattern_ab", {"rows": [{"seq": ["corn", "leaf", "corn", "leaf"], "choices": ["corn", "leaf"], "answer": "corn"}]})
    assert errors(a, "prek", allowed_pictures=["corn", "leaf"]) == []
    errs = one(a, "prek", allowed_pictures=["corn"])
    assert any(e["code"] == "picture_not_allowed" for e in errs)


def test_disallowed_word_enum():
    a = act("trace_words", {"words": [{"word": "cat"}, {"word": "dog"}]})
    assert errors(a, "k", allowed_words=["cat", "dog"]) == []
    errs = one(a, "k", allowed_words=["cat"])
    assert any(e["code"] == "word_not_allowed" for e in errs)


def test_unmapped_clipart():
    a = act("count_and_write", {"items": [{"art": "not_a_real_clipart", "count": 3}]})
    errs = one(a, "k", known_pictures={"corn"})
    assert any(e["code"] == "unmapped_clipart" for e in errs)


def test_label_picture_one_word_rule():
    names = S.picture_names()
    if not names or "candy_cane" not in names:
        pytest.skip("mstheme.NAMES unavailable")
    a = act("label_picture", {"items": [{"art": "candy_cane", "answer": "candy cane"}]})
    errs = one(a, "k")
    assert any(e["code"] == "picture_multiword_name" for e in errs)


def test_label_picture_bank_contains_answers():
    a = act("label_picture", {"word_bank": ["leaf"], "items": [{"art": "corn", "answer": "corn"}]})
    errs = one(a, "k")
    assert any(e["code"] == "answer_not_in_choices" for e in errs)


def test_multiword_sentence_picture_match():
    assert V.sentence_names_picture("Eli has a teddy bear.", "teddy_bear")
    assert V.sentence_names_picture("Mr. Kim has a gift tag.", "gift_tag") or "gift_tag" not in S.picture_names()
    assert V.sentence_names_picture("The bear naps.", "teddy_bear")
    assert not V.sentence_names_picture("The sun is hot.", "teddy_bear")
    ok = act("read_and_match", {"items": [{"sentence": "Eli has a teddy bear.", "art": "teddy_bear"}]})
    assert not [e for e in V.validate_activity(ok, "k") if e["code"] == "sentence_picture_mismatch"]


def test_direction_parity():
    good = act("sequence_123", {"rows": [[["seed", 1], ["sprout", 2], ["flower", 3]]]},
               instr="Write 1, 2, 3 to put the pictures in order.")
    assert errors(good, "prek") == []
    bad = dict(good, instr="Show what comes first.")
    errs = one(bad, "prek")
    assert any(e["code"] == "direction_mismatch" and e["field"] == "instr" for e in errs)
    missing = dict(good, instr="")
    assert "direction_mismatch" in codes(missing, "prek")


def test_find_and_color_direction_needs_count():
    p = {"target_art": "star", "others": ["leaf"], "count": 2}
    bad = act("find_and_color", p, instr="Find and color stars.")
    assert "direction_mismatch" in codes(bad, "prek")
    good = act("find_and_color", p, instr="Color every star. Circle how many.")
    assert errors(good, "prek") == []


def test_legacy_alias_reported_not_error():
    a = act("count_and_circle", {"groups": [{"art": "corn", "count": 3, "choices": [2, 3, 4]}]})
    res = V.validate_activity(a, "prek")
    assert not [r for r in res if r["severity"] == "error"]
    assert any(r["code"] == "legacy_alias" and r["severity"] == "legacy" for r in res)


def test_packet_validation_and_no_mutation():
    content = {"grade": "K", "activities": [
        act("count_and_write", {"items": [{"art": "corn", "count": 6}]}),
        act("addition_pictures", {"items": [{"a": 2, "b": 2, "answer": 5}]}),
    ]}
    before = copy.deepcopy(content)
    res = V.validate_packet(content)
    assert content == before
    bad = [r for r in res if r["severity"] == "error"]
    assert bad and all(r["activity_index"] == 1 for r in bad)
    assert set(bad[0]) == {"activity_index", "mode", "field", "code", "message", "severity"}


def test_performance_under_50ms_per_packet():
    acts = []
    modes = [m for m in sorted(VALID) if R.MODES[m]["activity_type"] in R.BAND_TYPES["1"] or m == "custom_svg"]
    for m in modes[:12]:
        g, p = VALID[m]
        acts.append(act(R.MODES[m]["activity_type"], copy.deepcopy(p), grade="1"))
    content = {"grade": "1st", "activities": acts}
    for _ in range(3):
        V.validate_packet(content)
    times = []
    for _ in range(30):
        t0 = time.perf_counter()
        V.validate_packet(content)
        times.append((time.perf_counter() - t0) * 1000)
    assert max(times) < 50, (max(times), statistics.median(times))
    print(f"v2 validation latency: median {statistics.median(times):.2f} ms, max {max(times):.2f} ms per 12-activity packet")
