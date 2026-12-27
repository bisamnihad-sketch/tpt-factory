"""Regression: blueprint page plans copied into content.json, and the author's own false Yes/No statement.

Order d17298d9 (early finishers kindergarten, K) failed layout because the draft copied each blueprint activity's
"sections" preview (a list of section type NAMES) into content.json, and the planner passed those names to
build_sections, which does dict(section): "dictionary update sequence element #0 has length 1; 2 is required".
Its reading pages were refused because the author's own false statement ("The duck hid under a boat.") was accepted
by the planner but rejected by the validator."""
import copy, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from oakwonder import msplan as MSP          # noqa: E402
from oakwonder import multisection as MS     # noqa: E402

NAMES = ["match_pairs", "missing_letter", "match_words", "circle_word", "sound_boxes"]


def _content(sections=None):
    a = {"type": "read_and_match", "title": "Fish Sentence-to-Picture Match", "instr": "Read and match.",
         "skill": "Match sentences to pictures", "kind": "literacy",
         "params": {"pairs": [{"art": "fish", "word": "fish"}, {"art": "cat", "word": "cat"}, {"art": "dog", "word": "dog"}]}}
    if sections is not None:
        a["sections"] = sections
    return {"title": "Quick-Finish Reading and Words for Kindergarten", "term": "early finishers kindergarten",
            "grade": "K", "grades": ["K"], "slug": "regression-preview-sections", "activities": [a]}, a


def test_section_override_ignores_preview_names():
    assert MSP.section_override(NAMES) is None
    assert MSP.section_override([]) is None
    assert MSP.section_override(None) is None
    own = [{"type": "take_away", "title": "x"}]
    assert MSP.section_override(own) == own
    assert MSP.section_override(["match_pairs", own[0]]) == own


def test_preview_section_names_plan_like_no_sections():
    C0, a0 = _content()
    C1, a1 = _content(list(NAMES))
    s0 = MSP.plan(a0, C0, 0)
    s1 = MSP.plan(a1, C1, 0)
    assert s0 and s1
    assert MS.validate(s1) == []
    assert MSP.summary(s0) == MSP.summary(s1)


def test_draft_drops_preview_section_names():
    from oakwonder import draft as DR
    payload = {"content": {"activities": [{"type": "label_picture", "sections": list(NAMES)},
                                         {"type": "custom_svg", "sections": [{"type": "take_away"}]}]}, "art": []}
    content, _ = DR._assemble({"activity_pages": 2, "grades": ["K"]}, "test", "test", payload)
    assert "sections" not in content["activities"][0]
    assert content["activities"][1]["sections"] == [{"type": "take_away"}]


def _reading(false_sentence, yes=False):
    return {"type": "story_retell", "title": "Duck Story Order: Read and Retell", "instr": "Number the actions.",
            "skill": "Retell events in order", "kind": "literacy",
            "params": {"art": "duck", "passage": "First, the duck sat on a log. Next, it swam to a rock. Last, it hid in the reeds.",
                       "events": ["It hid in the reeds.", "The duck sat on a log.", "It swam to a rock."],
                       "order": [3, 1, 2], "number_bank": [1, 2, 3],
                       "questions": [{"q": "What did the duck sit on?", "choices": ["rock", "log", "reeds"], "answer": "log"},
                                     {"q": "Where did the duck hide?", "choices": ["reeds", "log", "rock"], "answer": "reeds"},
                                     {"q": false_sentence, "yes": yes}]}}


def test_authors_own_false_statement_is_accepted():
    a = _reading("The duck hid under a boat.")
    C = {"title": "Quick-Finish Reading", "term": "early finishers kindergarten", "grade": "K", "grades": ["K"],
         "slug": "regression-own-false", "activities": [a]}
    spec = MSP.plan(a, C, 0)
    assert spec and MS.validate(spec) == []
    yn = next(s for r in spec["rows"] for s in r["sections"] if s["type"] == "yes_no")
    own = [it for it in yn["items"] if it.get("own_false")]
    assert own and own[0]["s"] == "The duck hid under a boat." and own[0]["answer"] == "no"


def test_unmarked_bad_false_statement_is_still_refused():
    a = _reading("The duck hid under a boat.")
    C = {"title": "Quick-Finish Reading", "term": "early finishers kindergarten", "grade": "K", "grades": ["K"],
         "slug": "regression-own-false", "activities": [a]}
    spec = copy.deepcopy(MSP.plan(a, C, 0))
    for r in spec["rows"]:
        for s in r["sections"]:
            if s["type"] == "yes_no":
                for it in s["items"]:
                    it.pop("own_false", None)
    assert any("same-kind one-word change" in m for m in MS.validate(spec))
