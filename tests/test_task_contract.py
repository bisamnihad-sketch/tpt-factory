"""Blueprint-to-page task parity (order 1b76611e, Dec 2026).

AUTOBUILD passed a PreK packet whose directions named a different task than the approved blueprint and the drawn
page. Every activity type now has one task contract that the blueprint, the drafter, the renderer and QA share.
"""
from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path
from unittest import mock

import pytest

import _support  # noqa: F401

from oakwonder import answerability as ANS
from oakwonder import autobuild as AB
from oakwonder import blueprints as BPL
from oakwonder import contentrepair as CR
from oakwonder import draft as DR
from oakwonder import grade as GR
from oakwonder import msplan as MP
from oakwonder import multisection as MS
from oakwonder import packet as PK
from oakwonder import pagecheck as PC
from oakwonder import planner as PL
from oakwonder import preflight as PF
from oakwonder import rulebook as RB
from oakwonder import task_contract as TC

ROOT = Path(__file__).resolve().parents[1]
PARAMS = json.loads((Path(__file__).parent / "fixtures" / "task_contract_params.json").read_text(encoding="utf-8"))
GRADES = {"prek": "PreK", "k": "K", "1": "1", "2": "2"}

FAILED_1B76611E = [
    ("sequence_123", "Show what comes first."),
    ("find_and_color", "Color the toy trains."),
    ("find_and_color", "Color all the hens."),
    ("label_picture", "Match pictures to words."),
    ("trace_and_copy_words", "Trace the dotted words."),
    ("order_by_size", "Match pigs to dots."),
    ("compare_quantities", "Circle the group that has more."),
]


class _AnyArt(PK.Art):
    def __init__(self):
        from PIL import Image
        d = Path(tempfile.mkdtemp(prefix="task-art-"))
        self._p = d / "x.png"
        Image.new("RGBA", (64, 64), (255, 255, 255, 0)).save(self._p)
        super().__init__(d)

    def path(self, name):
        return self._p


ART = _AnyArt()


def _act(t, instr=None, params=None):
    a = {"type": t, "title": RB._TITLE.get(t, "{A} Page").replace("{A}", "Cat"),
         "params": PARAMS.get(t, {}) if params is None else params}
    a["instr"] = TC.canonical(a) if instr is None else instr
    return a


def _page(a, key=False):
    fn = PK.TYPES[a["type"]](ART, PK.normalise_params(a["params"]))
    body, ov = fn(key)
    return PK.svg(PK.hdr(a["title"], a["instr"]) + body + (ov if key else ""), 4)


def _text(svg):
    return " ".join(t["s"] for t in ANS.svg_texts(svg))


def test_every_activity_type_has_a_contract():
    for t in RB.all_types():
        assert t in TC.CONTRACTS or t in TC.MS_ONLY_DESC, t
        assert t in TC.MS_LEAD, t
        for ms in (False, True):
            d = TC.describe(t, ms)
            assert d and "<target>" not in d and "multi-section page template" not in d, (t, d)
    for t in PK.TYPES:
        if t != "custom_svg":
            assert t in TC.CONTRACTS or t in TC.MS_ONLY_DESC, t


@pytest.mark.parametrize("t,bad", FAILED_1B76611E)
def test_the_rejected_directions_are_caught_and_healed(t, bad):
    a = _act(t, bad)
    assert TC.problems(a)
    C = {"activities": [a]}
    assert TC.content_problems(C)
    assert TC.heal(C)
    assert a["instr"] == TC.canonical(a)
    assert TC.content_problems(C) == []
    for key in (False, True):
        assert TC.page_problems(_page(a, key), a) == []


def test_rejected_pages_keep_their_full_task():
    assert "1, 2, 3" in TC.canonical(_act("sequence_123"))
    assert "how many" in TC.canonical(_act("find_and_color")).lower()
    assert "write" in TC.canonical(_act("label_picture")).lower()
    assert "copy" in TC.canonical(_act("trace_and_copy_words")).lower()
    seq = _page(_act("sequence_123"), key=True)
    assert {"1", "2", "3"} <= {x["s"] for x in ANS.svg_texts(seq)}
    assert "how many" in _text(_page(_act("find_and_color"))).lower()


@pytest.mark.parametrize("t", sorted(TC.CONTRACTS))
def test_classic_matrix_direction_matches_the_drawn_page(t):
    a = _act(t)
    assert TC.problems(a) == []
    assert len(a["instr"]) <= TC.INSTR_MAX
    assert PK._asked_count(a["instr"]) is None or t not in ("sentence_starter", "list_writing")
    wrong = _act(t, "Have fun today.")
    assert TC.problems(wrong), t
    C = {"activities": [wrong]}
    TC.heal(C)
    assert wrong["instr"] == a["instr"]
    if t == "color_by_code":
        svg = PK.svg(PK.hdr(a["title"], a["instr"]), 4)
    else:
        svg = _page(a)
        assert TC.page_problems(_page(a, True), a) == []
    assert TC.page_problems(svg, a) == []
    assert TC.pdf_problems(_text(svg), a) == []
    assert TC.page_problems(PK.svg(PK.hdr(a["title"], ""), 4), a)


@pytest.mark.parametrize("t,params,want", [
    ("bigger_smaller", {"ask": "smaller", "items": [{"art": "cat"}]}, "smaller"),
    ("clock_time", {"mode": "draw"}, "hands"),
    ("blends_cvce", {"mode": "cvce"}, "silent e"),
    ("trace_sentences", {"copy": True}, "copy"),
    ("letter_sound_write", {"pos": "last"}, "last"),
    ("find_and_color", {"target_art": "hen"}, "hen"),
    ("measure_length", {"unit": "clips"}, "clips"),
])
def test_mode_specific_contracts(t, params, want):
    a = _act(t, params=params)
    assert want in a["instr"]
    assert TC.problems(a) == []


def test_mode_mismatch_is_caught():
    a = _act("bigger_smaller", "Circle the bigger picture.", {"ask": "smaller", "items": [{"art": "cat"}]})
    assert TC.problems(a)
    a = _act("clock_time", "Write the time.", {"mode": "draw"})
    assert TC.problems(a)


@pytest.mark.parametrize("ms", [False, True])
def test_blueprint_descriptions_pass_the_title_check(ms):
    with mock.patch.object(TC, "multisection", return_value=ms):
        for t in RB.all_types():
            a = {"type": t, "art": "drum"}
            BPL._retitle(a, set())
            assert a["skill"] == TC.describe(t, ms)
            assert BPL.title_fits(a) == "", (t, BPL.title_fits(a))
        bad = {"type": "sequence_123", "title": "Turtle Story: Which Picture Comes First?", "skill": "order"}
        assert "different task" in BPL.title_fits(bad)


def test_brief_and_prompts_carry_the_canonical_task():
    bp = {"key": "A", "name": "X", "activities": [{"type": "sequence_123", "title": "Cat Order", "skill": "s"}]}
    with mock.patch.object(TC, "multisection", return_value=False):
        brief = BPL.as_brief(bp, {})
    assert "task: " in brief and TC.CONTRACTS["sequence_123"]["instr"] in brief
    prompt = DR._prompt({"term": "cvc words phonics preschool", "grades": ["PreK"], "activity_pages": 12}, brief, None)
    assert TC.CONTRACTS["sequence_123"]["instr"] in prompt
    assert "three or four words" not in prompt
    assert "exactly the task" in PL.CREATIVE
    assert "fixed task" in GR.PROMPT


def test_draft_and_repair_writers_heal_directions():
    a = dict(_act("sequence_123", "Show what comes first."), skill="order", kind="readiness")
    b = {"type": "label_picture", "title": "Label", "skill": "label", "params": PARAMS["label_picture"]}
    content, _ = DR._assemble({"grades": ["PreK"], "term": "cvc"}, "o1", "cvc-prek", {"content": {"activities": [a, b]}})
    assert TC.content_problems(content) == []
    assert content["activities"][1]["instr"] == TC.canonical(content["activities"][1])
    d = Path(tempfile.mkdtemp())
    C = {"title": "T", "activities": [_act("trace_and_copy_words", "Trace the dotted words.")]}
    CR._write(d / "c.json", C)
    assert TC.content_problems(json.loads((d / "c.json").read_text())) == []


def test_preflight_heals_and_gates():
    C = {"slug": "t", "title": "Cat Fun", "grade": "PreK", "grades": ["PreK"], "page_style": "legacy",
         "activities": [_act("sequence_123", "Show what comes first.")]}
    with mock.patch.object(PK, "page_style", return_value="legacy"):
        rep = PF.preflight_check(C, plan_pages=False)
        assert any(p.startswith("direction parity:") for p in rep["problems"])
        rep = PF.sanitize_and_validate(C, plan_pages=False)
        assert not any(p.startswith("direction parity:") for p in rep["problems"])
        assert any("sequence_123" in f for f in rep["fixes"])


def test_pagecheck_blocks_a_mismatched_or_missing_direction():
    a = _act("sequence_123")
    meta = {"DIV": 5, "KEYMAP": {4: 6}, "TOC": [[4, a["title"], "", ""]], "task_parity": True}
    for n, key in ((4, False), (6, True)):
        chk = [c for c in PC.layout_text_checks(n, _page(a, key), meta, {4: a}) if c["check"] == PC.TASK_CHECK]
        assert chk and chk[0]["ok"]
    bad = _act("sequence_123", "Show what comes first.")
    chk = [c for c in PC.layout_text_checks(4, _page(bad), meta, {4: bad}) if c["check"] == PC.TASK_CHECK]
    assert chk and not chk[0]["ok"]
    chk = [c for c in PC.layout_text_checks(4, PK.svg("", 4), meta, {4: a}) if c["check"] == PC.TASK_CHECK]
    assert chk and not chk[0]["ok"]


def test_build_refuses_a_mismatched_direction_before_rendering():
    d = Path(tempfile.mkdtemp())
    a = dict(_act("sequence_123", "Show what comes first."), skill="order")
    C = {"slug": "t", "title": "T", "grade": "PreK", "activity_pages": 1, "activities": [a]}
    (d / "content.json").write_text(json.dumps(C))
    with mock.patch.object(PK, "page_style", return_value="legacy"), mock.patch.object(PK, "preflight", return_value=[]):
        with pytest.raises(PK.ContentError) as e:
            PK.build(d / "content.json", d / "out")
    assert any("direction parity" in p for p in e.value.problems)


def test_gates_are_wired():
    ab = (ROOT / "tools/oakwonder/autobuild.py").read_text()
    assert ab.index("TC.heal_file(cpath)") < ab.index('label="entry gate"')
    assert "TC.pdf_problems" in (ROOT / "tools/oakwonder/qa.py").read_text()


def test_every_activity_template_prints_the_full_direction():
    try:
        from oakwonder import activity_templates as AT
    except ImportError:
        pytest.skip("no activity templates in this toolkit")
    long_a = _act("sequence_123", "Look at the three pictures in each row and write 1, 2 and 3 in the boxes to show the order of the story.")
    assert TC.problems(long_a) == []
    for tpl in AT.list_templates():
        if tpl.get("id") == "classic-default" or AT.is_multisection_template(tpl):
            continue
        for a in [_act(t) for t in TC.CONTRACTS] + [long_a]:
            svg = AT.wrap_activity_svg("", 4, a["title"], a["instr"], skill="Practice", template=tpl, atype=a["type"])
            assert TC.page_problems(svg, a) == [], (tpl["id"], a["type"], a["instr"])


MS_MATRIX = [(b, t) for b in RB.BANDS for t in RB.allowed_types(b)]


@pytest.mark.parametrize("band,t", MS_MATRIX, ids=[f"{b}-{t}" for b, t in MS_MATRIX])
def test_multisection_matrix_leads_with_the_blueprint_task(band, t):
    a = {"type": t, "title": RB._TITLE.get(t, "{A} Page").replace("{A}", "Drum"), "params": {}}
    c = {"grade": GRADES.get(band, band), "title": "Spring", "term": "spring", "slug": "task", "activities": [a]}
    sp = MP.plan(a, c, 0, avoid_others=False)
    assert sp is not None
    assert MS.validate(sp) == []
    assert TC.ms_problems(a, sp) == []
    assert MP.skill_alignment_problem(a, sp) == ""
    assert sp["title"] == a["title"]


@pytest.mark.parametrize("grade", ["PreK", "K", "1"])
def test_multisection_trace_and_copy_has_a_copy_line(grade):
    a = {"type": "trace_and_copy_words", "title": "Trace and Copy Cat Words", "params": {"words": [{"word": "cat"}, {"word": "hat"}]}}
    c = {"grade": grade, "title": "Spring", "term": "spring", "slug": "task", "activities": [a]}
    sp = MP.plan(a, c, 0, avoid_others=False)
    lead = TC.ms_sections(sp)[0]
    assert lead["type"] == "trace_big" and lead["write"]
    assert "tb-copy" in MS.render_page(sp, True, 0)
    broken = json.loads(json.dumps(sp))
    TC.ms_sections(broken)[0]["write"] = False
    assert "skill mismatch" in MP.skill_alignment_problem(a, broken)


def test_multisection_mode_leads():
    for t, g, p, want in (("clock_time", "1", {"mode": "draw"}, "clock_draw"),
                          ("bigger_smaller", "PreK", {"ask": "smaller"}, "size_order"),
                          ("find_and_color", "PreK", {}, "pic_find"),
                          ("trace_sentences", "K", {"copy": True}, "trace_big")):
        a = {"type": t, "title": "Cat Fun", "params": p}
        c = {"grade": g, "title": "Spring", "term": "spring", "slug": "task", "activities": [a]}
        sp = MP.plan(a, c, 0, avoid_others=False)
        assert TC.ms_sections(sp)[0]["type"] == want
        assert MP.skill_alignment_problem(a, sp) == ""
