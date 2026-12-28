"""Step 1 reliability: fast multi-niche pre-flight matrix.

Exercises generator (code planner) -> contract sanitize -> multi-section plan -> MS.validate -> listing title
contract -> cross-store repeat gate, across math, literacy, mixed, seasonal niches and PreK-2nd, plus the
unsupported-subject guard and the marketing title self-heal.

  .venv/bin/python -m pytest -q tests/test_preflight_matrix.py
"""
import json
import os
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from oakwonder import blueprints as BPL  # noqa: E402
from oakwonder import corpus as CO  # noqa: E402
from oakwonder import listing as LST  # noqa: E402
from oakwonder import listing_copy as LC  # noqa: E402
from oakwonder import mqa as MQA  # noqa: E402
from oakwonder import multisection as MS  # noqa: E402
from oakwonder import planner as PL  # noqa: E402
from oakwonder import preflight as PF  # noqa: E402

MATRIX = [
    ("math", "counting prek", "PreK"),
    ("math", "kindergarten math", "K"),
    ("math", "addition 1st grade", "1st"),
    ("math", "2nd grade math word problems", "2nd"),
    ("literacy", "letter recognition preschool", "PreK"),
    ("literacy", "spring literacy kindergarten", "K"),
    ("literacy", "reading comprehension 1st grade", "1st"),
    ("literacy", "2nd grade reading passages", "2nd"),
    ("mixed", "early finishers kindergarten", "K"),
    ("mixed", "morning work 1st grade", "1st"),
    ("mixed", "early finishers 1st grade", "1st"),
    ("seasonal", "winter math kindergarten", "K"),
    ("seasonal", "fall literacy 1st grade", "1st"),
    ("seasonal", "spring morning work kindergarten", "K"),
    ("seasonal", "winter early finishers kindergarten", "K"),
]


def _listing_title(content):
    acts = content["activities"]
    grades = LST._map_grades(content.get("grades") or [content["grade"]], content["slug"], content.get("title") or "")
    return LC.seo_title(content, grades, acts, content["slug"])


def _dangling(title):
    head = title.partition("|")[0]
    return " & " in f" {head} " and (" & Activities" in head or head.strip().endswith("&"))


@pytest.mark.parametrize("family,term,grade", MATRIX, ids=[f"{f}-{t}" for f, t, _ in MATRIX])
def test_niche_passes_generator_to_qa_contract(family, term, grade):
    t0 = time.time()
    for bp in PL.skeletons(term, grade, 12):
        content = BPL._content(bp, term, grade, 12)
        rep = PF.sanitize_and_validate(content)
        assert rep["ok"], (term, bp["key"], rep["problems"])
        specs = rep["specs"]
        assert len(specs) == len(content["activities"]), (term, bp["key"], "a page was not planned")
        for i, sp in specs.items():
            assert MS.validate(sp) == [], (term, bp["key"], i, MS.validate(sp))
        # listing title contract: what the generator writes passes mqa.title_rule after the contract
        raw = _listing_title(content)
        lt = PF.listing_title_for(content, raw)
        assert MQA.title_rule(content, [lt]) == [], (term, bp["key"], raw, lt)
        assert lt == rep["listing_title"] or MQA.title_rule(content, [rep["listing_title"]]) == []
        assert not _dangling(lt), lt
        assert len(lt) <= PF.LISTING_TITLE_MAX
        # titles carry no raw picture keys and approved titles fit the page header
        for a in content["activities"]:
            assert "_" not in a["title"], a["title"]
            assert len(a["title"]) <= PF.ACTIVITY_TITLE_MAX
    assert time.time() - t0 < 10


def test_matrix_runs_fast():
    t0 = time.time()
    for _, term, grade in MATRIX:
        for bp in PL.skeletons(term, grade, 12):
            PF.sanitize_and_validate(BPL._content(bp, term, grade, 12))
    assert time.time() - t0 < 25


def test_generated_listing_title_mismatch_is_caught_and_fixed():
    acts = ([{"type": "syllable_clap", "kind": "literacy", "title": "Clap the Ball Words"}] * 8
            + [{"type": "picture_sentence", "kind": "writing", "title": "Write a Picture Sentence"}] * 4)
    content = {"slug": "spring-literacy-k", "title": "Spring Sounds", "term": "spring literacy kindergarten",
               "grade": "K", "grades": ["K"], "activities": acts}
    bad = "Spring Writing & Literacy Activities | Kindergarten No Prep"
    before = PF.preflight_check(content, listing_title=bad, plan_pages=False)
    assert not before["ok"] and any("writing pages" in p for p in before["problems"])
    fixed = PF.listing_title_for(content, bad)
    assert "Writing" not in fixed and "Literacy" in fixed
    assert MQA.title_rule(content, [fixed]) == []


def test_mixed_math_claim_below_share_is_fixed():
    acts = ([{"type": "count_and_write", "kind": "math", "title": "How Many Dogs?"}] * 2
            + [{"type": "rhyme", "kind": "literacy", "title": "Rhyming Book Words"}] * 10)
    content = {"slug": "ef-k", "title": "Early Finishers", "term": "early finishers kindergarten",
               "grade": "K", "grades": ["K"], "activities": acts}
    bad = "Early Finishers Kindergarten Math & Literacy Activities | Kindergarten No Prep"
    assert MQA.title_rule(content, [bad])
    fixed = PF.listing_title_for(content, bad)
    assert MQA.title_rule(content, [fixed]) == []
    assert "Math" not in fixed and "& Literacy" not in fixed


def test_raw_picture_names_and_long_titles_are_cleaned():
    content = {"slug": "k", "title": "Tree_Pine Pack", "term": "winter math kindergarten", "grade": "K", "grades": ["K"],
               "activities": [{"type": "picture_graph", "kind": "math", "title": "Tree_Pine Picture Graph"},
                               {"type": "count_and_write", "kind": "math",
                                "title": "Count the Snowflakes and Write the Number You Counted on the Line Below"}]}
    before = PF.preflight_check(content, plan_pages=False)
    assert any("raw picture name" in p for p in before["problems"])
    assert any("characters" in p for p in before["problems"])
    rep = PF.sanitize_and_validate(content, plan_pages=False)
    assert not any("raw picture name" in p or "characters (max" in p for p in rep["problems"])
    assert "_" not in content["title"] and all("_" not in a["title"] for a in content["activities"])
    assert len(content["activities"][1]["title"]) <= PF.ACTIVITY_TITLE_MAX


def test_preview_section_names_are_dropped():
    content = {"slug": "k", "title": "Math", "term": "kindergarten math", "grade": "K", "grades": ["K"],
               "activities": [{"type": "count_and_write", "kind": "math", "title": "How Many?",
                               "sections": ["match_pairs", "count_write"]}]}
    assert any("preview names" in p for p in PF.preflight_check(content, plan_pages=False)["problems"])
    PF.sanitize_and_validate(content, plan_pages=False)
    assert "sections" not in content["activities"][0]


def test_single_subject_term_with_off_subject_pages_is_reported_not_hidden():
    acts = ([{"type": "trace_words", "kind": "writing", "title": "Trace Bird Words"}] * 10
            + [{"type": "trace_numbers", "kind": "math", "title": "Trace Numbers 1 to 4"}] * 2)
    content = {"slug": "lr", "title": "Letter Recognition Tracing", "term": "letter recognition tracing preschool",
               "grade": "PreK", "grades": ["PreK"], "activities": acts}
    rep = PF.sanitize_and_validate(content, plan_pages=False)
    assert not rep["ok"] and any(p.startswith("subject mix") for p in rep["problems"])
    assert content["term"] == "letter recognition tracing preschool"
    assert [a["type"] for a in content["activities"]].count("trace_numbers") == 2   # pages are never changed


@pytest.mark.parametrize("term,grade", [("winter break activities science 1st grade", "1st"),
                                        ("social studies kindergarten", "K")])
def test_unsupported_subject_guard(term, grade):
    assert BPL.capacity_for(term, [grade], 12)["ok"] is False
    content = {"slug": "s", "title": "Pack", "term": term, "grade": grade, "grades": [grade],
               "activities": [{"type": "count_and_write", "kind": "math", "title": "How Many?"}]}
    rep = PF.preflight_check(content, plan_pages=False)
    assert any(p.startswith("unsupported subject") for p in rep["problems"])
    assert BPL.capacity_for("science of reading kindergarten", ["K"], 12).get("unsupported_subject") is None


def test_cross_store_repeat_gate_is_part_of_preflight(monkeypatch, tmp_path):
    a = tmp_path / "rootA"
    b = tmp_path / "rootB"
    monkeypatch.setenv("TPT_CORPUS_ROOTS", os.pathsep.join([str(a), str(b)]))
    acts = [{"type": "count_and_write", "title": f"Peer Page {i}", "params": {"items": []}} for i in range(4)]
    specs = {i: {"title": f"Snow Count {i}", "rows": [{"sections": [{"type": "count_write",
              "items": [{"obj": "snowflake", "n": 3 + i}, {"obj": "mitten", "n": 5}]}]}]} for i in range(4)}
    for d, sub in ((a / "products" / "peer-k", None), (b / "build" / "mine-k", None)):
        d.mkdir(parents=True)
        (d / "content.json").write_text(json.dumps({"slug": d.name, "grade": "K", "grades": ["K"], "activities": acts}))
        (d / "pages").mkdir()
        for i, sp in specs.items():
            (d / "pages" / f"a{i + 1:02d}.json").write_text(json.dumps(sp))
    content = json.loads((b / "build" / "mine-k" / "content.json").read_text())
    reps = CO.rendered_repeats(content, b / "build" / "mine-k", specs)
    assert len(reps) == 4
    rep = PF.preflight_check(content, specs=specs, build_dir=b / "build" / "mine-k", plan_pages=False)
    assert sum(1 for w in rep["warnings"] if w.startswith("cross-store repeat")) == 4


def _marketing_build(tmp_path, listing_title, content):
    b = tmp_path / "build" / content["slug"]
    (b / "qa").mkdir(parents=True)
    (b / "content.json").write_text(json.dumps(content))
    (b / "listing.md").write_text(f"# {listing_title}\n\n**Title**\n{listing_title}\n\n**Description**\nx\n")
    (b / "marketing-coral.json").write_text(json.dumps({"assets": [
        {"name": "cover", "title": "SPRING LITERACY|ACTIVITIES", "sub": "NO PREP K PACKET"}]}))
    rule = MQA.title_rule(content, [content.get("title", ""), listing_title])
    (b / "qa" / "marketing.json").write_text(json.dumps({"title_rule": rule, "status": "fail", "assets": [
        {"asset": n, "auto_ok": False, "auto": [{"check": "title matches contents (hard rule)", "ok": False,
                                              "detail": " | ".join(rule)}]}
        for n in ("cover", "thumb-1", "thumb-2", "thumb-3", "thumb-4")]}))
    return b


def test_self_heal_fixes_bad_listing_title(tmp_path):
    acts = ([{"type": "syllable_clap", "kind": "literacy", "title": "Clap the Ball Words"}] * 8
            + [{"type": "picture_sentence", "kind": "writing", "title": "Write a Picture Sentence"}] * 4)
    content = {"slug": "spring-literacy-k", "title": "Spring Literacy Activities", "term": "spring literacy kindergarten",
               "grade": "K", "grades": ["K"], "activities": acts}
    bad = "Spring Writing & Literacy Activities | Kindergarten No Prep"
    b = _marketing_build(tmp_path, bad, content)
    assert MQA.title_rule(content, [bad])
    res = PF.heal_marketing_titles(b)
    assert res["healed"], res
    fixed = MQA.listing_title((b / "listing.md").read_text())
    assert fixed != bad and "Writing" not in fixed
    healed_content = json.loads((b / "content.json").read_text())
    assert MQA.title_rule(healed_content, [healed_content["title"], fixed]) == []
    assert PF.preflight_check(healed_content, listing_title=fixed, plan_pages=False)["ok"]


def test_self_heal_leaves_visual_failures_and_off_subject_pages_alone(tmp_path):
    acts = ([{"type": "trace_words", "kind": "writing", "title": "Trace Bird Words"}] * 10
            + [{"type": "trace_numbers", "kind": "math", "title": "Trace Numbers 1 to 4"}] * 2)
    content = {"slug": "lr", "title": "Letter Recognition Tracing", "term": "letter recognition tracing preschool",
               "grade": "PreK", "grades": ["PreK"], "activities": acts}
    b = _marketing_build(tmp_path, "Letter Recognition Tracing Preschool Literacy Activities", content)
    res = PF.heal_marketing_titles(b)
    assert not res["healed"] and res["remaining"]
    assert json.loads((b / "content.json").read_text()) == content
    m = json.loads((b / "qa" / "marketing.json").read_text())
    for a in m["assets"]:
        a["auto"].append({"check": "size", "ok": False, "detail": "bad"})
    (b / "qa" / "marketing.json").write_text(json.dumps(m))
    assert not PF.heal_marketing_titles(b)["healed"]


def test_autobuild_wires_contract_and_self_heal():
    src = (ROOT / "tools" / "oakwonder" / "autobuild.py").read_text()
    assert "PF.sanitize_build(" in src and "PF.heal_marketing_titles(b)" in src
    assert src.index("PF.sanitize_build(") < src.index("# 2. Step 4: Art generation")
    assert "PF.sanitize_build(b, label=\"draft preflight\")" in (ROOT / "tools" / "oakwonder" / "draft.py").read_text()
    assert "listing_title_for" in (ROOT / "tools" / "oakwonder" / "listing.py").read_text()
