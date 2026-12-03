"""Writing packets: the title rule enforces what "Writing" promises, and the built-in
writing layouts render cleanly (student page AND answer key, valid SVG, non-empty red key).

Owner, Nov 2026: a "November Writing Activities" order must be mostly writing pages. The
claim data lives in mqa.CLAIMS/_is_writing; the layouts live in packet.TYPES. Both are
imported from the real registry so a newly registered type cannot drift from the QA rule.
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
import xml.etree.ElementTree as ET

import _support

from oakwonder import mqa, packet
from oakwonder.common import ANSWER

WRITING_PARAMS = {
    "trace_and_copy_words": {"words": [
        {"word": "leaf", "art": "leaf"}, {"word": "pie", "art": "pie"},
        {"word": "acorn", "art": "acorn"}, {"word": "turkey", "art": "turkey"}]},
    "trace_sentences": {"sentences": [
        {"sentence": "I see a red leaf.", "art": "leaf"}, {"sentence": "I like the pie.", "art": "pie"},
        {"sentence": "The turkey is big.", "art": "turkey"}, {"sentence": "The acorn fell down.", "art": "acorn"}]},
    "trace_sentences_copy": {"copy": True, "sentences": [
        {"sentence": "I can see a leaf.", "art": "leaf"}, {"sentence": "I like the pie.", "art": "pie"},
        {"sentence": "The turkey is big.", "art": "turkey"}, {"sentence": "The acorn fell down.", "art": "acorn"}]},
    "label_picture": {"items": [
        {"art": "turkey", "word": "turkey"}, {"art": "pie", "word": "pie"}, {"art": "leaf", "word": "leaf"},
        {"art": "acorn", "word": "acorn"}, {"art": "red_thing", "word": "hat"}, {"art": "star", "word": "star"}]},
    "sentence_starter": {"starter": "In November, I see a ", "art": "turkey",
                         "words": [{"word": "pie", "art": "pie"}, {"word": "leaf", "art": "leaf"},
                                   {"word": "turkey", "art": "turkey"}, {"word": "acorn", "art": "acorn"},
                                   {"word": "corn"}, {"word": "hat"}],
                         "sample_sentences": ["In November, I see a pie.", "In November, I see a leaf.",
                                              "In November, I see a turkey."]},
    "list_writing": {"heading": "My November Words", "lines": 4,
                     "bank": [{"word": "leaf", "art": "leaf"}, {"word": "pie", "art": "pie"},
                              {"word": "acorn", "art": "acorn"}, {"word": "turkey", "art": "turkey"},
                              {"word": "hat"}, {"word": "star"}],
                     "sample_list": ["leaf", "pie", "acorn", "turkey"]},
    "letter_sound_write": {"items": [
        {"art": "leaf", "word": "leaf", "answer": "l", "pos": "first"},
        {"art": "pie", "word": "pie", "answer": "e", "pos": "last"},
        {"art": "turkey", "word": "turkey", "answer": "t"},
        {"art": "acorn", "answer": "a"}]},
    "syllable_clap": {"items": [
        {"art": "turkey", "word": "turkey", "syllables": 2},
        {"art": "leaf", "word": "leaf", "count": 1},
        {"art": "acorn", "word": "acorn", "claps": 2}]},
}
# the registry keys actually under test (trace_sentences has a copy variant too)
LAID_OUT = ("trace_and_copy_words", "trace_sentences", "label_picture", "sentence_starter", "list_writing",
            "letter_sound_write", "syllable_clap")


def art_folder() -> packet.Art:
    d = Path(tempfile.mkdtemp(prefix="writing-art-"))
    from PIL import Image
    for n in ("leaf", "pie", "turkey", "acorn", "red_thing", "star"):
        Image.new("RGBA", (48, 48), (255, 255, 255, 0)).save(d / f"{n}.png")
    return packet.Art(d)


def content_grid(n_writing: int, with_math: bool = False) -> dict:
    """12 activities: n_writing writing pages + ELA/readiness (or math) fillers."""
    proofs = [
        {"kind": "writing", "type": "sentence_starter"},
        {"kind": "writing", "type": "list_writing"},
        {"kind": "literacy", "type": "trace_and_copy_words"},       # type proves writing without the kind
        {"kind": "literacy", "type": "label_picture"},
        {"kind": "literacy", "type": "custom_svg", "title": "Trace the Word", "skill": "writing words"},
        {"kind": "literacy", "type": "custom_svg", "title": "Write a List", "skill": "list writing"},
    ]
    acts = [dict(type=proofs[i % 6]["type"], title=proofs[i % 6].get("title", "Activity"), skill=proofs[i % 6].get("skill", "skill"),
                 kind=proofs[i % 6]["kind"], params={"words": []}) for i in range(n_writing)]
    while len(acts) < 12:
        if with_math:
            acts.append({"type": "count_and_circle", "title": "Count the Pies", "skill": "counting 1-5",
                         "kind": "math", "params": {"items": []}})
        else:
            acts.append({"type": "match_same", "title": "Picture Match", "skill": "visual matching",
                         "kind": "readiness", "params": {"art": []}})
    return {"slug": "november-writing-activities-kindergarten",
            "title": f"November Writing Activities ({n_writing}/{12} writing)", "term": "november writing activities",
            "activities": acts}


class TitleRuleEnforcesWriting(unittest.TestCase):
    def test_fails_when_too_few_writing_pages(self):
        c = content_grid(4)
        rule = mqa.title_rule(c, [c["title"], c["term"]])
        self.assertTrue(rule, "4/12 writing pages must fail the 'November Writing Activities' claim")
        self.assertIn("writing pages", rule[0])

    def test_passes_at_half_or_more_without_math(self):
        for n in (6, 10):          # >= 6 of 12 passes when no off-subject math pages are mixed in
            c = content_grid(n, with_math=False)
            self.assertFalse(mqa.title_rule(c, [c["title"], c["term"]]), f"{n}/12 should pass")

    def test_rejects_math_pages_inside_ela_or_reading_packet(self):
        c = content_grid(8, with_math=True)    # 8/12 writing, but 4 math pages mixed into an ELA packet
        rule = mqa.title_rule(c, [c["title"], c["term"]])
        self.assertTrue(rule)
        self.assertTrue(any("contains math activity page(s)" in r for r in rule))

    def test_reading_and_comprehension_term_enforces_comprehension_and_blocks_math(self):
        acts = [
            {"type": "reading_comprehension", "title": "The Red Leaf", "skill": "reading comprehension", "kind": "comprehension"},
            {"type": "read_and_match", "title": "Read and Match", "skill": "sentence reading", "kind": "reading"},
            {"type": "fill_in_the_blank", "title": "Missing Word", "skill": "reading sentences", "kind": "reading"},
            {"type": "count_and_write", "title": "Count the Acorns", "skill": "counting to 10", "kind": "math"},
        ]
        c = {"slug": "k-reading-comp", "title": "Kindergarten Reading and Comprehension",
             "term": "kindergarten reading and comprehension", "activities": acts}
        rule = mqa.title_rule(c, [c["title"], c["term"]])
        self.assertTrue(any("contains math activity page(s)" in r for r in rule))

        # Replace the math page with another reading comprehension page -> passes 100%
        acts[-1] = {"type": "reading_comprehension", "title": "The Big Turkey", "skill": "reading comprehension", "kind": "comprehension"}
        self.assertFalse(mqa.title_rule(c, [c["title"], c["term"]]))

    def test_word_count_alone_in_title_cannot_rescue_a_math_packet(self):
        c = content_grid(4, with_math=True); c["title"] = "Kindergarten Worksheets"      # term still says "writing"
        self.assertTrue(mqa.title_rule(c, [c["title"], c["term"]]))


class WritingLayoutsRender(unittest.TestCase):
    ART = art_folder()

    def _check(self, t: str, params: dict, expect_marks: int | None = None):
        fn = packet.TYPES[t](self.ART, params)        # must be a registered type
        for k in (False, True):
            b, o = fn(k)
            svg = packet.svg(packet.hdr("Trace and Copy", "Trace the word, then copy it.") + b + (packet.KEYTAG if k else "") + o, 4)
            ET.fromstring(svg)                       # valid XML
            if k:
                self.assertIn(ANSWER, o, f"{t}: answer key needs red answers")
                self.assertGreaterEqual(o.count(ANSWER), expect_marks or 1)

    def test_registry_has_the_writing_types(self):
        for t in LAID_OUT:
            self.assertIn(t, packet.TYPES)

    def test_each_layout_renders_student_and_key(self):
        for t in LAID_OUT:
            self._check(t, WRITING_PARAMS[t], expect_marks=2)

    def test_letter_sound_write_prints_the_rest_of_the_word_first_pos(self):
        fn = packet.TYPES["letter_sound_write"](self.ART, {"items": [{"art": "leaf", "word": "leaf", "answer": "l"}]})
        b, o = fn(True)
        ET.fromstring(packet.svg(packet.hdr("Letter Sounds", "Write the first letter.") + b + packet.KEYTAG + o, 4))
        self.assertIn(">eaf<", b)                        # the word minus its first letter is printed
        self.assertIn(">l<", o)                          # the missing letter is the red answer
        self.assertEqual(o.count(ANSWER), 1)

    def test_letter_sound_write_last_pos_and_box_fallback(self):
        fn = packet.TYPES["letter_sound_write"](self.ART, {"items": [{"art": "pie", "word": "pie", "answer": "e", "pos": "last"},
                                                                     {"art": "leaf", "answer": "l"}]})
        b, o = fn(True)
        ET.fromstring(packet.svg(packet.hdr("Letter Sounds", "Write the last letter.") + b + o, 4))
        self.assertIn(">pi<", b)                         # word printed up to the last letter, blank line after
        self.assertEqual(o.count(ANSWER), 2)

    def test_syllable_clap_counts_from_any_count_key(self):
        fn = packet.TYPES["syllable_clap"](self.ART, WRITING_PARAMS["syllable_clap"])
        b, o = fn(True)
        ET.fromstring(packet.svg(packet.hdr("Clap the Syllables", "How many claps?") + b + packet.KEYTAG + o, 4))
        for n in ("1", "2"):                             # syllables / count / claps all reach the key
            self.assertIn(f">{n}<", o)
        self.assertEqual(o.count(ANSWER), 3)

    def test_new_types_are_classified_as_ela(self):
        self.assertTrue(mqa._is_writing({"type": "letter_sound_write"}))
        self.assertTrue(mqa._is_ela({"type": "letter_sound_write"}))
        self.assertTrue(mqa._is_ela({"type": "syllable_clap"}))
        self.assertFalse(mqa._is_math({"type": "syllable_clap"}))

    def test_trace_sentences_copy_variant(self):
        self._check("trace_sentences", WRITING_PARAMS["trace_sentences_copy"], expect_marks=2)

    def test_sentence_starter_fills_sample_answer(self):
        fn = packet.TYPES["sentence_starter"](self.ART, {"prompt": "I like ", "words": ["pie", "leaf", "turkey"],
                                                        "sample_answer": "I like pie."})
        base, o = fn(True)
        ET.fromstring(packet.svg(packet.hdr("Finish the Sentence", "Draw and write.") + base + o, 4))
        self.assertGreaterEqual(o.count(ANSWER), 2)   # starter + completed sample

    def test_list_writing_five_lines(self):
        fn = packet.TYPES["list_writing"](self.ART, {"bank": ["a", "b", "c", "d", "e"], "lines": 5})
        base, o = fn(True)
        ET.fromstring(packet.svg(packet.hdr("Make a List", "Write words.") + base + o, 4))
        self.assertEqual(o.count(ANSWER), 5)          # one sample per numbered line

    def test_reading_comprehension_and_match_and_fill_blank_render(self):
        self._check("reading_comprehension", {
            "art": "turkey",
            "passage": ["I see a big turkey.", "The turkey has a red hat.", "He likes to eat corn."],
            "questions": [
                {"q": "What is big?", "choices": ["turkey", "leaf", "pie"], "answer": "turkey"},
                {"q": "What color is the hat?", "choices": ["blue", "red", "green"], "answer": "red"},
            ],
        }, expect_marks=2)
        self._check("read_and_match", {
            "items": [
                {"sentence": "I see a leaf.", "art": "leaf"},
                {"sentence": "The pie is hot.", "art": "pie"},
                {"sentence": "A big turkey.", "art": "turkey"},
            ],
        }, expect_marks=3)
        self._check("fill_in_the_blank", {
            "items": [
                {"before": "I see a", "after": "on the tree.", "answer": "leaf", "art": "leaf"},
                {"before": "We eat", "after": "for dinner.", "answer": "pie", "art": "pie"},
            ],
        }, expect_marks=2)

    def test_new_writing_types_classify_and_render(self):
        for t in ("picture_sentence", "how_to_writing", "opinion_writing", "fix_sentence", "friendly_letter"):
            self.assertIn(t, mqa.WRITING_TYPES)
            self.assertTrue(mqa._is_writing({"type": t}))
            self.assertTrue(mqa._is_ela({"type": t}))
            self.assertFalse(mqa._is_math({"type": t}))
        self._check("picture_sentence", {"items": [
            {"art": "leaf", "word": "leaf", "sample": "A red leaf fell."},
            {"art": "pie", "word": "pie", "sample": "We eat warm pie."},
            {"art": "turkey", "word": "turkey", "sample": "The turkey ran fast."},
        ]}, expect_marks=3)
        self._check("how_to_writing", {"topic": "Carve a Pumpkin", "art": "pie", "steps": [
            {"sample": "Draw a face."}, {"sample": "Cut the top."}, {"sample": "Scoop the seeds."}
        ]}, expect_marks=3)
        self._check("opinion_writing", {"prompt": "Pie or cake?", "choices": ["Pie", "Cake"],
                                        "sample": {"choice_index": 0, "opinion": "Pie is best.", "reason1": "It is warm."}}, expect_marks=2)
        self._check("fix_sentence", {"items": [
            {"wrong": "the leaf is red", "right": "The leaf is red."},
            {"wrong": "i see a turkey", "right": "I see a turkey."},
            {"wrong": "we bake a pie", "right": "We bake a pie."},
            {"wrong": "look at the acorn", "right": "Look at the acorn."},
        ]}, expect_marks=4)
        self._check("friendly_letter", {"recipient": "Grandma", "sample": {
            "body": ["Thank you for the scarf.", "I love it very much."]
        }}, expect_marks=4)


if __name__ == "__main__":
    unittest.main()
