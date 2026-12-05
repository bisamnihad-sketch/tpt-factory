"""The 17 Nov 2026 page types: each renders, its key only adds red answers, and bad plans are refused."""
import tempfile, unittest
from pathlib import Path

import _support  # noqa: F401

from oakwonder import activities_extra as AX, blueprints as BPL, content_check as CC, grade as GR, packet as PK
from oakwonder.common import ANSWER


def _art():
    from PIL import Image
    d = Path(tempfile.mkdtemp(prefix="nt-art-"))
    for n in ("pumpkin", "acorn", "leaf", "apple", "pie", "cat", "sun", "sock", "dog", "corn", "box", "tree", "feather"):
        Image.new("RGBA", (64, 40), (0, 0, 0, 255)).save(d / f"{n}.png")
    return PK.Art(d)


GOOD = {
    "trace_shapes": {"shapes": ["circle", "square", "triangle", "star"]},
    "bigger_smaller": {"items": [{"art": "pumpkin"}, {"art": "acorn", "ask": "smaller"}, {"art": "leaf"}]},
    "dot_to_dot": {"picture": "star", "max_num": 10},
    "find_and_color": {"target_art": "leaf", "others": ["acorn", "pumpkin"], "count": 5},
    "order_by_size": {"items": [{"art": "pumpkin"}, {"art": "pie"}]},
    "picture_graph": {"categories": [{"art": "acorn", "count": 5}, {"art": "leaf", "count": 7}, {"art": "pie", "count": 3}]},
    "shape_hunt": {"rows": [{"target": "triangle"}, {"target": "cube"}, {"target": "circle"}]},
    "beginning_sound": {"rows": [{"letter": "s", "items": [{"art": "sun", "word": "sun"}, {"art": "sock", "word": "sock"},
                                                           {"art": "cat", "word": "cat"}]}] * 3},
    "position_words": {"items": [{"art": "cat", "ref_art": "box", "position": p} for p in ("above", "below", "beside")]},
    "clock_time": {"items": [{"hour": 3, "minute": 0}, {"hour": 7, "minute": 30}, {"hour": 12}, {"hour": 9, "minute": 30}]},
    "tens_ones": {"items": [{"number": n} for n in (34, 52, 17, 89)]},
    "measure_length": {"items": [{"art": "corn", "length": 5}, {"art": "feather", "length": 3}, {"art": "tree", "length": 8}]},
    "digraph_sort": {"digraphs": ["sh", "ch", "th"], "words": ["ship", "chin", "bath", "fish", "chop", "thin"]},
    "count_money": {"items": [{"coins": ["q", "d", "n", "p"]}, {"coins": ["q", "q", "d"]}] * 2},
    "arrays": {"items": [{"rows": 2, "cols": 4}, {"rows": 3, "cols": 3, "art": "pumpkin"}, {"rows": 5, "cols": 5}]},
    "read_bar_graph": {"categories": [{"label": "apple", "value": 6}, {"label": "pumpkin", "value": 9},
                                      {"label": "cherry", "value": 4}]},
    "compound_words": {"items": [{"a": "pan", "b": "cake"}, {"a": "sun", "b": "flower", "art_a": "sun"},
                                 {"a": "pop", "b": "corn"}]},
    "picture_sentence": {"words": ["sun", "leaf", "pie"], "items": [
        {"art": "sun", "word": "sun", "sample": "The sun is bright."},
        {"art": "leaf", "word": "leaf", "sample": "A red leaf fell."},
        {"art": "pie", "word": "pie", "sample": "I like warm pie."},
    ]},
    "how_to_writing": {"topic": "Bake a Pie", "art": "pie", "words": ["mix", "bake", "cool"], "steps": [
        {"label": "First,", "sample": "Cut the apples."},
        {"label": "Next,", "sample": "Put them in crust."},
        {"label": "Then,", "sample": "Bake in the oven."},
        {"label": "Last,", "sample": "Let the pie cool."},
    ]},
    "opinion_writing": {"prompt": "Which is better: pie or cocoa?", "choices": ["Pie", "Cocoa"], "art": "pie",
                        "words": ["sweet", "warm", "best"],
                        "sample": {"choice_index": 0, "opinion": "I think pie is best.",
                                   "reason1": "It tastes sweet and warm.", "reason2": "We share it together.",
                                   "closing": "That is why I love pie."}},
    "fix_sentence": {"items": [
        {"wrong": "the leaf is red", "right": "The leaf is red.", "art": "leaf"},
        {"wrong": "can we eat pie", "right": "Can we eat pie?"},
        {"wrong": "my cat likes sun", "right": "My cat likes sun.", "art": "cat"},
        {"wrong": "look at the pumpkin", "right": "Look at the pumpkin."},
    ]},
    "friendly_letter": {"recipient": "Grandma", "prompt": "Write a thank-you letter to Grandma.", "art": "leaf",
                        "words": ["thank", "love", "winter"],
                        "sample": {"date": "December 12", "greeting": "Grandma",
                                   "body": ["Thank you for the warm scarf.", "I wear it in the snow.", "I hope to see you soon."],
                                   "closing": "With love", "signature": "Mia"}},
}

BAD = {
    "trace_shapes": ({"shapes": ["blob"]}, "not a shape"),
    "dot_to_dot": ({"picture": "dragon"}, "picture must be"),
    "find_and_color": ({"target_art": "leaf", "others": ["acorn"], "count": 20}, "count must be"),
    "picture_graph": ({"categories": [{"art": "a", "count": 4}, {"art": "b", "count": 4}, {"art": "c", "count": 2}]}, "no tie"),
    "beginning_sound": ({"rows": [{"letter": "z", "items": [{"art": "sun", "word": "sun"}] * 3}]}, "must start with"),
    "clock_time": ({"items": [{"hour": 3, "minute": 17}]}, "multiple of 5"),
    "tens_ones": ({"items": [{"number": 7}]}, "11..99"),
    "digraph_sort": ({"digraphs": ["sh", "ch"], "words": ["ship", "cat", "chin", "shop"]}, "exactly one of"),
    "count_money": ({"items": [{"coins": ["q"] * 5}]}, "100"),
    "arrays": ({"items": [{"rows": 7, "cols": 2}]}, "2..5"),
    "read_bar_graph": ({"categories": [{"label": "a", "value": 5}, {"label": "b", "value": 5}, {"label": "c", "value": 2}]}, "one most"),
    "picture_sentence": ({"items": [{"art": "sun", "sample": "Hi."}]}, "3-4 items"),
    "how_to_writing": ({"topic": "Bake", "steps": [{"sample": "Only one."}]}, "3-4 steps"),
    "opinion_writing": ({"prompt": "Best?", "choices": ["Only one"], "sample": {"opinion": "A", "reason1": "B"}}, "2 choices"),
    "fix_sentence": ({"items": [{"wrong": "same", "right": "same"}] * 4}, "must differ"),
    "friendly_letter": ({"recipient": "Mom", "sample": {"body": ["Only one line."]}}, "at least 2 lines"),
}


class Render(unittest.TestCase):
    def test_every_new_type_is_registered(self):
        for t in AX.TYPES:
            self.assertIs(PK.TYPES[t], AX.TYPES[t])
        self.assertEqual(set(GOOD), set(AX.TYPES))

    def test_key_adds_red_answers_and_never_changes_the_page(self):
        art = _art()
        for t, params in GOOD.items():
            with self.subTest(type=t):
                fn = PK.TYPES[t](art, params)
                base0, _ = fn(False); base1, ov = fn(True)
                self.assertEqual(base0, base1, "the activity drawing must be identical on its key")
                self.assertIn(ANSWER, ov, "the key draws no answer")
                self.assertNotIn(ANSWER, base0, "the student page shows an answer")

    def test_bad_plans_are_refused_with_the_reason(self):
        art = _art()
        for t, (params, msg) in BAD.items():
            with self.subTest(type=t):
                with self.assertRaises(ValueError) as cm:
                    PK.TYPES[t](art, params)(True)
                self.assertIn(msg, str(cm.exception))

    def test_picture_graph_key_circles_the_unique_most_category(self):
        art = _art()
        cats = [{"art": "acorn", "count": 2}, {"art": "leaf", "count": 7}, {"art": "pie", "count": 3}]
        base, overlay = AX.act_picture_graph(art, {"categories": cats})(True)
        self.assertEqual(overlay.count("<ellipse"), 1)
        # The middle category's picture is centred at x=408.
        self.assertIn("cx='408", overlay)
        self.assertNotIn("<ellipse", base)

    def test_clock_supports_all_five_minute_values_for_grade_two(self):
        art = _art()
        for minute in range(0, 60, 5):
            with self.subTest(minute=minute):
                base, overlay = AX.act_clock_time(art, {"items": [{"hour": 3, "minute": minute}]})(True)
                self.assertIn(">3</text>", overlay)
                self.assertIn(f">{minute:02d}</text>", overlay)

    def test_answers_are_right(self):
        art = _art()
        _, ov = PK.TYPES["tens_ones"](art, {"items": [{"number": 47}]})(True)
        self.assertIn(">4<", ov); self.assertIn(">7<", ov); self.assertIn(">47<", ov)
        _, ov = PK.TYPES["count_money"](art, {"items": [{"coins": ["q", "d", "n", "p", "p"]}]})(True)
        self.assertIn(">42<", ov)
        _, ov = PK.TYPES["read_bar_graph"](art, GOOD["read_bar_graph"])(True)
        for a in (">6<", ">pumpkin<", ">cherry<", ">5<"):
            self.assertIn(a, ov)
        _, ov = PK.TYPES["beginning_sound"](art, GOOD["beginning_sound"])(True)
        self.assertEqual(ov.count("<ellipse"), 2 * 3)          # sun + sock in each of three rows


class Wiring(unittest.TestCase):
    def test_row_types_have_a_fill_minimum(self):
        for t in ("trace_shapes", "bigger_smaller", "clock_time", "count_money", "compound_words",
                  "picture_sentence", "fix_sentence"):
            self.assertIn(t, GR.REPS)
        sparse = {"slug": "t", "grade": "1st", "activities": [{"type": "clock_time", "title": "Time",
                                                               "params": {"items": [{"hour": 3}]}}]}
        self.assertTrue(GR.check_reps(sparse))

    def test_blueprint_bands_offer_the_new_types_by_grade(self):
        self.assertIn("trace_shapes", BPL.allowed_types("prek"))
        self.assertIn("beginning_sound", BPL.allowed_types("k"))
        self.assertIn("picture_sentence", BPL.allowed_types("k"))
        self.assertIn("clock_time", BPL.allowed_types("1"))
        self.assertIn("count_money", BPL.allowed_types("2"))
        self.assertNotIn("count_money", BPL.allowed_types("prek"))
        for wt in ("picture_sentence", "how_to_writing", "opinion_writing", "fix_sentence", "friendly_letter"):
            self.assertNotIn(wt, BPL.allowed_types("prek"))
            self.assertIn(wt, BPL.allowed_types("1"))
            self.assertIn(wt, BPL.allowed_types("2"))

    def test_content_check_reports_a_bad_plan_before_rendering(self):
        import json
        d = Path(tempfile.mkdtemp(prefix="nt-cc-"))
        acts = [{"type": "clock_time", "title": f"Time {i}", "skill": "time", "standard": "1.MD.3",
                 "why_this_level": "hour and half hour", "params": {"items": [{"hour": 3, "minute": 17}] * 4}}
                for i in range(1)]
        (d / "content.json").write_text(json.dumps({"slug": "x", "title": "X", "grade": "1st", "grades": ["1st"],
                                                    "activity_pages": 1, "activities": acts}))
        res = CC.check_content(d / "content.json")
        self.assertTrue(any("multiple of 5" in e for e in res["errors"]), res["errors"])


if __name__ == "__main__":
    unittest.main()
