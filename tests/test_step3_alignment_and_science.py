"""Step 3 (Dec 2026): dedicated early-number layouts, skill-vs-blueprint alignment, and real PreK-2nd science."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from oakwonder import blueprints as BPL  # noqa: E402
from oakwonder import common as CM  # noqa: E402
from oakwonder import msplan as MP  # noqa: E402
from oakwonder import msscience as SCI  # noqa: E402
from oakwonder import multisection as MS  # noqa: E402
from oakwonder import planner as PL  # noqa: E402
from oakwonder import preflight as PF  # noqa: E402

COUNTING = {
    "trace_numbers": {"trace_big"},
    "count_and_circle": {"count_circle"},
    "count_and_write": {"count_write"},
    "ten_frames": {"ten_frame"},
    "compare_quantities": {"circle_more", "compare_numbers"},
    "missing_numbers": {"missing_number"},
    "number_order": {"missing_number"},
}


def _plan(t, grade, title=None, params=None):
    a = {"type": t, "title": title or t.replace("_", " ").title(), "params": params or {}}
    c = {"grade": grade, "title": "Spring", "term": "spring math", "slug": "step3", "activities": [a]}
    return a, c, MP.plan(a, c, 0, avoid_others=False)


@pytest.mark.parametrize("grade", ["PreK", "K", "1"])
def test_counting_types_have_distinct_skill_true_leads(grade):
    leads = {}
    for t, need in COUNTING.items():
        a, c, sp = _plan(t, grade)
        assert sp is not None, (grade, t)
        assert MS.validate(sp) == [], (grade, t, MS.validate(sp))
        lead = MP.section_types(sp)[0]
        assert lead in need, (grade, t, lead)
        assert MP.skill_alignment_problem(a, sp) == ""
        leads[t] = lead
    six = [leads[t] for t in ("trace_numbers", "count_and_circle", "count_and_write", "ten_frames",
                              "compare_quantities", "missing_numbers")]
    assert len(set(six)) == 6, leads


def test_grade_2_compare_and_missing_numbers_keep_their_skill():
    for t, need in (("compare_quantities", {"circle_more"}), ("missing_numbers", {"missing_number"})):
        a, c, sp = _plan(t, "2")
        assert sp is not None
        assert MS.validate(sp) == []
        assert MP.section_types(sp)[0] in need
        assert MP.section_types(sp)[0] != "place_value"


def test_count_and_write_uses_drafted_counts():
    params = {"items": [{"art": "flower", "count": 3}, {"art": "kite", "count": 5}, {"art": "bee", "count": 2}]}
    a, c, sp = _plan("count_and_write", "K", params=params)
    assert sp is not None and MS.validate(sp) == []
    lead = [s for r in sp["rows"] for s in r["sections"] if s.get("num") == 1][0]
    assert lead["type"] == "count_write"


def test_skill_alignment_gate_rejects_a_mismatched_fallback():
    a, c, good = _plan("ten_frames", "K")
    assert PF.preflight_check(c, specs={0: good})["ok"] is True
    _, _, fallback = _plan("count_and_write", "K")
    bad = dict(c, activities=[dict(a)])
    rep = PF.preflight_check(bad, specs={0: fallback})
    assert rep["ok"] is False
    assert any("skill mismatch" in p and "ten_frames" in p for p in rep["problems"]), rep["problems"]


@pytest.mark.parametrize("grade", ["PreK", "K", "1", "2"])
def test_science_pages_render_and_align(grade):
    for t in SCI.SCIENCE_TYPES:
        a = {"type": t, "title": SCI.SCIENCE_TITLE[t], "kind": "science", "params": {}}
        c = {"grade": grade, "title": "Spring Science", "term": "spring science", "slug": "sci", "activities": [a]}
        sp = MP.plan(a, c, 0, avoid_others=False)
        assert sp is not None, (grade, t)
        assert MS.validate(sp) == [], (grade, t, MS.validate(sp))
        assert MP.section_types(sp)[0] in SCI.SCIENCE_LEAD[t]
        assert MP.skill_alignment_problem(a, sp) == ""
        assert sp["family"] == "science"


@pytest.mark.parametrize("term,grade", [("spring science kindergarten", "K"), ("1st grade science", "1st")])
def test_science_orders_plan_distinct_store_blueprints_and_science_listings(term, grade):
    cap = BPL.capacity_for(term, [grade], 12)
    assert cap["ok"] is True and not cap.get("unsupported_subject"), cap
    sigs = []
    for store in ("store-X", "store-Y", "store-Z"):
        with CM.use_store(store):
            bps = PL.skeletons(term, grade, 12)
        assert len(bps) == 3
        for b in bps:
            assert BPL.validate(b, term, grade, 12) == [], BPL.validate(b, term, grade, 12)
            assert all(a["type"] in SCI.SCIENCE_TYPES for a in b["activities"])
        sigs.append(tuple(tuple((a["type"], a.get("title"), a.get("art")) for a in b["activities"]) for b in bps))
    assert len(set(sigs)) == 3
    bp = bps[0]
    acts = [dict(a, params={}) for a in bp["activities"]]
    content = {"slug": "sci", "term": term, "title": bp["name"], "grade": grade, "grades": [grade], "activities": acts}
    rep = PF.preflight_check(content)
    assert rep["ok"] is True, rep["problems"]
    assert "Science" in rep["listing_title"]
    assert "Phonics" not in rep["listing_title"] and "Writing" not in rep["listing_title"]
    assert "Science Science" not in rep["listing_title"]


def test_social_studies_is_still_refused():
    cap = BPL.capacity_for("social studies kindergarten", ["K"], 12)
    assert cap["ok"] is False and cap.get("unsupported_subject") == "social studies"
    assert "social studies" in cap["warning"]
    content = {"slug": "s", "title": "Pack", "term": "social studies kindergarten", "grade": "K", "grades": ["K"],
               "activities": [{"type": "count_and_write", "kind": "math", "title": "How Many?"}]}
    rep = PF.preflight_check(content, plan_pages=False)
    assert any(p.startswith("unsupported subject") for p in rep["problems"])
