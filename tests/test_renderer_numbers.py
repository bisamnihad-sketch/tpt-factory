"""A renderer must never die on one page's data: nulls in activity params are normal."""
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

from oakwonder import packet as PK, lineart  # noqa: E402


class _Art:
    def img(self, *a, **k):
        return ""


def test_number_bonds_computes_a_null_missing_term():
    """The missing term of a bond is written as null — it is the circle the child fills in."""
    fn = PK.act_number_bonds(_Art(), {"items": [
        {"whole": 5, "part1": 2, "part2": None, "missing": "part2"},
        {"whole": 6, "part1": None, "part2": 4, "missing": "part1"},
        {"whole": None, "part1": 3, "part2": 3, "missing": "whole"},
    ]})
    body, answer = fn(0)
    assert body.count("<circle") == 9
    assert ">3<" in answer        # 5 - 2
    assert ">6<" in answer        # 3 + 3


def test_arithmetic_activities_take_null_as_the_default():
    for fn_maker, params in (
        (PK.act_addition_pictures, {"items": [{"a": None, "b": None, "answer": None}]}),
        (PK.act_subtraction_crossout, {"items": [{"total": None, "take_away": None, "answer": None}]}),
        (PK.act_number_line_jumps, {"max_num": None, "items": [{"a": None, "b": None, "answer": None}]}),
        (PK.act_compare_quantities, {"items": [{"left_count": None, "right_count": None}]}),
    ):
        body, answer = fn_maker(_Art(), params)(0)
        assert body
        assert answer


def test_int_helper_treats_null_and_junk_as_missing():
    assert PK._int(None, 7) == 7
    assert PK._int("", 4) == 4
    assert PK._int("12") == 12
    assert PK._int(3.9) == 3


def test_pattern_ab_reads_the_planner_aliases():
    """The planner writes patterns/sequence/options; the renderer used rows/seq/choices."""
    fn = PK.act_pattern_ab(_Art(), {"patterns": [
        {"sequence": ["red", "green", "red", "green", "red"], "options": ["blue", "green"]}]})
    body, answer = fn(0)
    assert body.count("?") == 1
    assert answer          # the key circles the right option


def test_next_pattern_term_comes_from_the_sequence_period():
    assert PK._next_term(["red", "green", "red", "green", "red"]) == "green"
    assert PK._next_term(["red", "red", "blue", "red", "red"]) == "blue"
    assert PK._next_term(["red", "green", "blue", "red"]) == "green"
    assert PK._next_term([]) == ""


def test_finish_key_colors_every_remaining_region(tmp_path):
    """A coloring key seeded for 1 of 2 regions still has to come out fully colored."""
    src = tmp_path / "art.png"
    im = Image.new("RGBA", (200, 200), (255, 255, 255, 255))
    d = ImageDraw.Draw(im)
    d.line([(0, 0), (199, 199)], fill=(0, 0, 0, 255), width=3)
    d.rectangle((-2, -2, 100, 100), outline=(0, 0, 0, 255), width=3)
    im.save(src)
    dst = lineart.color_in(src, tmp_path / "colored.png", [(0.25, 0.25, "#E03A2F")])
    lineart.finish_key(src, dst)
    out = Image.open(dst).convert("RGB")
    for pt in [(25, 25), (150, 60), (60, 150)]:
        r, g, b = out.getpixel(pt)
        assert not (r > 235 and g > 235 and b > 235), f"{pt} left white"
