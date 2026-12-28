import copy
import unittest
from unittest.mock import patch

import _support  # noqa: F401
from oakwonder import msplan, multisection as MS
from oakwonder import msblocks as B


def _content(activity):
    return {"grade": "K", "slug": "overlay-test", "title": "Letter Recognition Tracing Kindergarten",
            "term": "letter recognition tracing kindergarten", "activities": [activity]}


def _sections(spec):
    return [s for r in spec["rows"] for s in r["sections"]]


LABEL = {"type": "label_picture", "title": "Ball Pictures: Label Each One", "params": {"items": [
    {"art": "ball", "word": "ball"}, {"art": "glove", "word": "glove"},
    {"art": "cvc_hatpic", "word": "hat"}, {"art": "hoop", "word": "hoop"},
    {"art": "net", "word": "net"}, {"art": "cone", "word": "cone"}]}}

MATCH = {"type": "read_and_match", "title": "Teddy Bear Sentences: Read and Draw Lines to the Pictures", "params": {"pairs": [
    {"sentence": "Eli has a bear.", "art": "teddy_bear"}, {"sentence": "Zoe has a bag.", "art": "bag"},
    {"sentence": "Ana has a box.", "art": "box"}, {"sentence": "Mr. Kim has a tag.", "art": "gift_tag"}]}}


class LabelPicsOverlay(unittest.TestCase):
    def test_unmapped_and_multiword_art_keys_give_valid_label_section(self):
        activity = copy.deepcopy(LABEL)
        secs = [{"type": "label_pics", "pics": ["ball", "cat"], "title": "Label the pictures."}]
        with patch.object(msplan, "_pic_ok", return_value=True):
            self.assertTrue(msplan.apply_drafted_lead(activity, secs))
        bad = []
        B.v_label_pics(secs[0], "label", bad)
        self.assertEqual(bad, [])
        self.assertGreaterEqual(len(secs[0]["pics"]), 2)
        for p in secs[0]["pics"]:
            self.assertIn(p, [it["art"] for it in LABEL["params"]["items"]])

    def test_pictures_without_any_one_word_label_are_never_injected(self):
        activity = {"type": "label_picture", "params": {"items": [
            {"art": "ball", "word": "ball"}, {"art": "teddy_bear", "word": "teddy bear"},
            {"art": "gift_tag", "word": "two words"}]}}
        preset = {"type": "label_pics", "pics": ["ball", "cat"], "title": "Label the pictures."}
        secs = [copy.deepcopy(preset)]
        with patch.object(msplan, "_pic_ok", return_value=True):
            self.assertFalse(msplan.apply_drafted_lead(activity, secs))
        self.assertEqual(secs[0], preset)

    def test_planned_label_page_validates(self):
        activity = copy.deepcopy(LABEL)
        with patch.object(msplan, "_pic_ok", return_value=True), \
                patch.object(msplan, "_exists", return_value=True):
            spec = msplan.plan(activity, _content(activity), 0)
        self.assertIsNotNone(spec)
        self.assertEqual(MS.validate(spec), [])
        lead = [s for s in _sections(spec) if s["type"] == "label_pics"][0]
        bad = []
        B.v_label_pics(lead, "label", bad)
        self.assertEqual(bad, [])


class SentenceMatching(unittest.TestCase):
    def test_multiword_names_match_head_noun_or_full_phrase(self):
        for sentence, obj in [("Eli has a bear.", "teddy_bear"), ("Eli has a teddy bear.", "teddy_bear"),
                              ("Eli has two teddy bears.", "teddy_bear"),
                              ("Mr. Kim has a tag.", "gift_tag"), ("Mr. Kim has a gift tag.", "gift_tag"),
                              ("Mr. Kim has gift tags.", "gift_tag")]:
            with self.subTest(sentence=sentence, obj=obj):
                self.assertTrue(B._sentence_names(sentence, {"obj": obj}))

    def test_genuine_mismatches_are_rejected(self):
        self.assertFalse(B._sentence_names("Eli has a frog.", {"obj": "teddy_bear"}))
        self.assertFalse(B._sentence_names("Eli has a gift.", {"obj": "gift_tag"}))
        self.assertFalse(B._sentence_names("Eli sees a dog.", {"obj": "hot_dog"}))
        self.assertFalse(B._sentence_names("Zoe has a bag.", {"obj": "gift_tag"}))

    def test_drafted_pairs_validate_and_ambiguity_still_fails(self):
        right = [{"obj": "bag", "word": "bag"}, {"obj": "gift_tag", "word": "gift tag"},
                 {"obj": "teddy_bear", "word": "teddy bear"}, {"obj": "box", "word": "box"}]
        left = ["Eli has a bear.", "Zoe has a bag.", "Ana has a box.", "Mr. Kim has a tag."]
        pairs = [right.index({"obj": o, "word": w}) for o, w in
                 [("teddy_bear", "teddy bear"), ("bag", "bag"), ("box", "box"), ("gift_tag", "gift tag")]]
        bad = []
        B.v_match_pairs({"kind": "sentence", "left": left, "right": right, "pairs": pairs}, "m", bad)
        self.assertEqual(bad, [])
        bad = []
        B.v_match_pairs({"kind": "sentence", "left": ["Eli has a frog."] + left[1:], "right": right, "pairs": pairs}, "m", bad)
        self.assertTrue(any("do not match" in e for e in bad), bad)
        amb_right = [{"obj": "teddy_bear", "word": "teddy bear"}, {"obj": "polar_bear", "word": "bear"}, {"obj": "box", "word": "box"}]
        bad = []
        B.v_match_pairs({"kind": "sentence", "left": ["Eli has a bear.", "Ana has a box.", "Zoe has a teddy bear."],
                         "right": amb_right, "pairs": [1, 2, 0]}, "m", bad)
        self.assertTrue(any("also matches" in e for e in bad), bad)

    def test_planned_read_and_match_page_validates(self):
        activity = copy.deepcopy(MATCH)
        spec = msplan.plan(activity, _content(activity), 0)
        self.assertIsNotNone(spec)
        self.assertEqual(MS.validate(spec), [])


class OverlayGuardrail(unittest.TestCase):
    def test_invalid_label_overlay_falls_back_to_preset(self):
        activity = copy.deepcopy(LABEL)
        real = msplan.apply_drafted_lead

        def bad_overlay(act, secs):
            for i, s in enumerate(secs):
                if s.get("type") == "label_pics":
                    secs[i] = dict(s, pics=["teddy_bear", "gift_tag"], labels={"teddy_bear": "teddy bear", "gift_tag": ""})
                    return True
            return real(act, secs)

        with patch.object(msplan, "apply_drafted_lead", side_effect=bad_overlay):
            spec = msplan.plan(activity, _content(activity), 0)
        self.assertIsNotNone(spec)
        self.assertEqual(MS.validate(spec), [])

    def test_invalid_sentence_overlay_falls_back_to_preset(self):
        activity = copy.deepcopy(MATCH)
        activity["params"]["pairs"][0]["sentence"] = "Eli has a frog."
        spec = msplan.plan(activity, _content(activity), 0)
        self.assertIsNotNone(spec)
        self.assertEqual(MS.validate(spec), [])

    def test_guard_restores_preset_section_directly(self):
        preset = [{"type": "label_pics", "pics": ["cat", "dog"], "title": "Label."}]
        broken = [{"type": "label_pics", "pics": ["teddy_bear", "gift_tag"], "title": "Label."}]
        out = msplan.guard_drafted_overlays({"type": "label_picture"}, broken, preset, None, "k", None, "everyday")
        self.assertEqual(out[0]["pics"], ["cat", "dog"])


if __name__ == "__main__":
    unittest.main()
