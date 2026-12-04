"""The three mechanics that were retired or unusable now carry a contract.

maze       - the corridor prints the counting sequence, so the page has a standard to cite
custom_svg - hand-written markup is validated before it can reach a page
color_by_code - the gate judges the page that will print, not the planner's seeds
"""
from __future__ import annotations

import json

import pytest
from PIL import Image, ImageDraw

import _support  # noqa: F401  (puts tools/ on sys.path)

from oakwonder import blueprints as BPL
from oakwonder import content_check as CC
from oakwonder import mqa as MQA
from oakwonder import packet as PK


# --------------------------------------------------------------- helpers

def _maze_solution(rows, cols, seed):
    """The renderer re-seeds until the corridor is long enough; mirror that here."""
    walls, sol = PK.maze_grid(rows, cols, seed)
    for k in range(1, 60):
        if len(sol) >= max(rows + cols - 1, rows * cols // 3):
            break
        walls, sol = PK.maze_grid(rows, cols, seed + k)
    return walls, sol


def _outline(folder, name="house", cells=4):
    folder.mkdir(parents=True, exist_ok=True)
    im = Image.new("RGB", (600, 600), "white")
    d = ImageDraw.Draw(im)
    d.rectangle((30, 30, 570, 570), outline="black", width=8)
    xs = [(70, 250), (320, 550)]
    ys = [(70, 280), (330, 550)] if cells > 2 else [(70, 280)]
    for y0, y1 in ys:
        for x0, x1 in xs:
            d.rectangle((x0, y0, x1, y1), outline="black", width=8)
    path = folder / f"{name}.png"
    im.save(path)
    return path


def _content(acts, grade="K"):
    return {"slug": "t", "title": "Test Packet", "term": "test", "grade": grade,
            "grades": [grade], "activity_pages": len(acts), "activities": acts,
            "thanks_line": "Thanks for stopping by."}


def _gate(tmp_path, acts, grade="K"):
    d = tmp_path / "build" / "t"
    d.mkdir(parents=True, exist_ok=True)
    (d / "content.json").write_text(json.dumps(_content(acts, grade)))
    return CC.check_content(d / "content.json")


# --------------------------------------------------------------- maze

def test_maze_corridor_prints_the_sequence_in_order(tmp_path):
    _outline(tmp_path / "art/clean", "house")
    act = {"type": "maze", "title": "Count to the House", "instr": "Follow the numbers in order.",
           "skill": "counting to 20", "kind": "math", "standard": "K.CC.A.1", "why_this_level": "counts by ones",
           "params": {"rows": 5, "cols": 5, "seed": 3, "start_art": "house", "end_art": "house",
                      "path": {"from": 1, "step": 1}}}
    fn = PK.act_maze(PK.Art(tmp_path / "art/clean"), act["params"])
    body, overlay = fn(False)
    _w, sol = _maze_solution(5, 5, 3)
    for i in range(1, len(sol) + 1):
        assert f">{i}</text>" in body, f"number {i} is not printed along the corridor"
    assert overlay, "the key must draw the route"


def test_maze_skip_counting_marks_off_sequence_numbers(tmp_path):
    _outline(tmp_path / "art/clean", "house")
    params = {"rows": 5, "cols": 5, "seed": 4, "start_art": "house", "end_art": "house",
              "path": {"from": 2, "step": 2}}
    body, _ = PK.act_maze(PK.Art(tmp_path / "art/clean"), params)(False)
    assert ">2</text>" in body and ">4</text>" in body
    assert "#9A9A9A" in body, "off-sequence decoys must be visibly different from the path"


def test_maze_progression_reads_the_contract():
    assert PK.maze_progression({"path": {"from": 1, "step": 1}}, 4) == [1, 2, 3, 4]
    assert PK.maze_progression({"path": {"from": 5, "step": 10}}, 3) == [5, 15, 25]
    assert PK.maze_progression({}, 3) is None
    assert PK.maze_progression({"path": {"step": 0}}, 3) is None


def test_bare_maze_fails_the_gate_and_a_counting_maze_passes(tmp_path):
    base = {"type": "maze", "title": "Find the House", "instr": "Draw a path.",
            "skill": "counting", "kind": "math", "standard": "K.CC.A.1", "why_this_level": "counts",
            "params": {"rows": 4, "cols": 4, "seed": 2, "start_art": "house", "end_art": "house"}}
    res = _gate(tmp_path, [dict(base)])
    assert any("maze needs params.path" in e for e in res["errors"])

    counted = dict(base, params=dict(base["params"], path={"from": 1, "step": 1}))
    res = _gate(tmp_path, [counted])
    assert not any("maze needs params.path" in e for e in res["errors"])


def test_maze_counting_range_is_capped_by_the_band():
    from oakwonder import grade as GR
    big = {"grade": "K", "activities": [{"type": "maze", "title": "Count", "params": {
        "rows": 6, "cols": 6, "seed": 4, "path": {"from": 1, "step": 1}}}]}
    assert any("this band counts to 10" in w for w in GR.check_bands(big)), GR.check_bands(big)
    small = {"grade": "K", "activities": [{"type": "maze", "title": "Count", "params": {
        "rows": 3, "cols": 3, "seed": 2, "path": {"from": 1, "step": 1}}}]}
    assert not any("counts to" in w for w in GR.check_bands(small)), GR.check_bands(small)


def test_maze_is_available_in_every_band():
    for band in ("prek", "k", "1", "2"):
        assert "maze" in BPL.BAND_TYPES[band], band
        assert "maze" in BPL.allowed_types(band), band
    assert "maze" in MQA.MATH_TYPES


# --------------------------------------------------------------- custom_svg

GOOD = "<rect x='80' y='200' width='200' height='100' fill='none' stroke='#000'/>"


def test_custom_svg_needs_both_pages():
    assert any("base_svg" in m for m in CC._svg_problems({}))
    assert any("answer_svg" in m for m in CC._svg_problems({"base_svg": GOOD}))


def test_custom_svg_answer_cannot_equal_the_question():
    msgs = CC._svg_problems({"base_svg": GOOD, "answer_svg": GOOD})
    assert any("identical" in m for m in msgs)


def test_custom_svg_refuses_markup_outside_the_content_box():
    msgs = CC._svg_problems({"base_svg": "<text x='1200' y='300'>A</text>", "answer_svg": GOOD})
    assert any("outside the content area" in m for m in msgs)


def test_custom_svg_refuses_script_and_remote_files():
    msgs = CC._svg_problems({"base_svg": "<script>x()</script>", "answer_svg": GOOD})
    assert any("script" in m for m in msgs)
    msgs = CC._svg_problems({"base_svg": "<image href='https://x/y.png' x='80' y='200'/>",
                             "answer_svg": GOOD})
    assert any("external file" in m for m in msgs)


def test_custom_svg_refuses_malformed_markup():
    msgs = CC._svg_problems({"base_svg": "<rect x='80' y='200'>", "answer_svg": GOOD})
    assert any("not well-formed" in m for m in msgs)


def test_custom_svg_accepts_a_valid_page():
    ans = GOOD + "<circle cx='180' cy='250' r='14' fill='#E03A2F'/>"
    assert CC._svg_problems({"base_svg": GOOD, "answer_svg": ans}) == []


def test_custom_svg_page_is_gated_end_to_end(tmp_path):
    act = {"type": "custom_svg", "title": "Draw the Shape", "instr": "Draw it.",
           "skill": "shapes", "kind": "math", "standard": "K.G.B.4", "why_this_level": "names shapes",
           "params": {"base_svg": GOOD, "answer_svg": GOOD}}
    res = _gate(tmp_path, [act])
    assert any("identical" in e for e in res["errors"])


# --------------------------------------------------------------- color_by_code

def test_two_legend_entries_with_the_same_swatch_are_refused(tmp_path):
    _outline(tmp_path / "build/t/art/clean", "house")
    act = {"type": "color_by_code", "title": "Colour the House", "instr": "Colour by number.",
           "skill": "number recognition", "kind": "math", "standard": "K.CC.B.4", "why_this_level": "matches",
           "params": {"art": "house", "code": {"1": ["red", "#E03A2F"], "2": ["red", "#E03A2F"]},
                      "regions": [[0.3, 0.3, "1"], [0.6, 0.3, "2"]]}}
    res = _gate(tmp_path, [act])
    assert any("print the same swatch" in e for e in res["errors"])


def test_a_colour_that_lands_on_no_region_is_refused(tmp_path):
    _outline(tmp_path / "build/t/art/clean", "house", cells=2)
    act = {"type": "color_by_code", "title": "Colour the House", "instr": "Colour by number.",
           "skill": "number recognition", "kind": "math", "standard": "K.CC.B.4", "why_this_level": "matches",
           "params": {"art": "house",
                      "code": {str(i): [c, h] for i, (c, h) in enumerate(
                          [("red", "#E03A2F"), ("blue", "#4A90D9"), ("green", "#3FA45B"),
                           ("yellow", "#F7D117"), ("purple", "#8E5BD0"), ("brown", "#8A5A2B")], 1)},
                      "regions": [[0.3, 0.3, "1"]]}}
    res = _gate(tmp_path, [act])
    assert any("land on no region" in e for e in res["errors"])


def test_colour_by_code_gate_accepts_a_page_the_renderer_can_draw(tmp_path):
    _outline(tmp_path / "build/t/art/clean", "house", cells=4)
    act = {"type": "color_by_code", "title": "Colour the House", "instr": "Colour by number.",
           "skill": "number recognition", "kind": "math", "standard": "K.CC.B.4", "why_this_level": "matches",
           "params": {"art": "house",
                      "code": {"1": ["red", "#E03A2F"], "2": ["blue", "#4A90D9"], "3": ["green", "#3FA45B"]},
                      "regions": [[0.3, 0.3, "1"], [0.6, 0.3, "2"], [0.3, 0.7, "3"]]}}
    res = _gate(tmp_path, [act])
    bad = [e for e in res["errors"] if "swatch" in e or "land on" in e or "laid out" in e]
    assert not bad, bad


# --------------------------------------------------------------- art references

def test_art_the_plan_does_not_have_is_refused_before_rendering(tmp_path):
    act = {"type": "count_and_write", "title": "Count", "instr": "Count. Write.",
           "skill": "counting", "kind": "math", "standard": "K.CC.B.4", "why_this_level": "counts",
           "params": {"items": [{"art": "narwhal_horn_zzz", "count": 3}]}}
    res = _gate(tmp_path, [act])
    assert any("narwhal_horn_zzz" in e and "art_plan.json" in e for e in res["errors"]), res["errors"]


def test_shared_clipart_satisfies_an_art_reference(tmp_path):
    act = {"type": "count_and_write", "title": "Count", "instr": "Count. Write.",
           "skill": "counting", "kind": "math", "standard": "K.CC.B.4", "why_this_level": "counts",
           "params": {"items": [{"art": "pumpkin", "count": 3}]}}
    res = _gate(tmp_path, [act])
    assert not any("art_plan.json" in e for e in res["errors"]), res["errors"]


def test_equal_groups_cannot_answer_circle_the_group_with_more(tmp_path):
    act = {"type": "compare_quantities", "title": "Which Has More?", "instr": "Circle the group with more.",
           "skill": "comparing", "kind": "math", "standard": "K.CC.C.6", "why_this_level": "compares",
           "params": {"items": [{"left_art": "pumpkin", "left_count": 6, "right_art": "pumpkin", "right_count": 6}]}}
    res = _gate(tmp_path, [act])
    assert any("equal groups" in e for e in res["errors"]), res["errors"]

    act["instr"] = "Write <, > or = to compare the groups."
    res = _gate(tmp_path, [act])
    assert not any("equal groups" in e for e in res["errors"]), res["errors"]


def test_colour_page_needs_two_regions_per_colour_not_two_codes(tmp_path):
    """Regression: counting distinct codes instead of printed numerals refused a 17-region page."""
    _outline(tmp_path / "build/t/art/clean", "house", cells=4)
    act = {"type": "color_by_code", "title": "Colour", "instr": "Colour by number.",
           "skill": "numerals", "kind": "math", "standard": "K.CC.B.4", "why_this_level": "matches",
           "params": {"art": "house",
                      "code": {"1": ["red", "#E03A2F"], "2": ["blue", "#4A90D9"]},
                      "regions": [[0.3, 0.3, "1"], [0.6, 0.3, "2"]]}}
    res = _gate(tmp_path, [act])
    assert not any("two regions per colour" in e for e in res["errors"]), res["errors"]
