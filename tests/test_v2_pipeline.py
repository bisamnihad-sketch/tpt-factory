"""Unit & integration tests for iTPT v2 Milestone 3 (filler, 3-step pipeline, server.py engine flag)."""
from __future__ import annotations

import copy
import json
import os
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
CC_DIR = ROOT / "control-center"
for _p in (str(TOOLS), str(CC_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from oakwonder.v2 import filler as FL  # noqa: E402
from oakwonder.v2 import pipeline as PL  # noqa: E402
from oakwonder.v2 import registry as R  # noqa: E402


SAMPLE_BLUEPRINT = {
    "key": "A",
    "name": "Garden Counting & Labels",
    "activities": [
        {
            "type": "count_and_circle",
            "art": "apple",
            "kind": "math",
            "standard": "K.CC.B.5",
            "why_this_level": "Counts within 10 with picture support.",
            "title": "Count the Garden Apples",
            "skill": "Count objects to 10",
        },
        {
            "type": "label_picture",
            "art": "bee",
            "kind": "literacy",
            "standard": "L.K.1",
            "why_this_level": "One-word picture labeling from a word bank.",
            "title": "Label Garden Pictures",
            "skill": "Label pictures using a word bank",
        },
        {
            "type": "addition_pictures",
            "art": "star",
            "kind": "math",
            "standard": "K.OA.A.1",
            "why_this_level": "Addition within 10.",
            "title": "Garden Addition to 10",
            "skill": "Add within 10",
        },
    ],
}

SAMPLE_ORDER = {
    "order_id": "v2test01",
    "term": "garden math kindergarten",
    "grades": ["K"],
    "activity_pages": 3,
    "store_id": "store-alpha",
    "engine": "v2",
}


def _valid_activities_for_slots(slots):
    p0 = slots[0].allowed_pictures[:4]
    p1 = slots[1].allowed_pictures[:4]
    p2 = slots[2].allowed_pictures[:4]
    return [
        {
            "index": 1,
            "title": "Count the Garden Objects",
            "skill": "Count to 10",
            "params": {
                "items": [
                    {"art": p0[0], "count": 3, "choices": [2, 3, 4]},
                    {"art": p0[1], "count": 5, "choices": [4, 5, 6]},
                    {"art": p0[2], "count": 7, "choices": [6, 7, 8]},
                    {"art": p0[3], "count": 4, "choices": [3, 4, 5]},
                ]
            },
        },
        {
            "index": 2,
            "title": "Label the Pictures",
            "skill": "Picture labeling",
            "params": {
                "items": [{"art": k} for k in p1],
                "word_bank": [FL.S.picture_names().get(k, k) for k in p1],
            },
        },
        {
            "index": 3,
            "title": "Add Within 10",
            "skill": "Addition within 10",
            "params": {
                "items": [
                    {"art": p2[0], "a": 2, "b": 3},
                    {"art": p2[1], "a": 4, "b": 1},
                    {"art": p2[2], "a": 3, "b": 5},
                    {"art": p2[3], "a": 2, "b": 4},
                ]
            },
        },
    ]


# ---- 1. Filler tests --------------------------------------------------------------------------
def test_filler_retry_fixes_bad_field_without_type_swap():
    _, slots, _ = FL.plan_slots(SAMPLE_ORDER, SAMPLE_BLUEPRINT, store_id="store-alpha", other_used_art=set())
    good = _valid_activities_for_slots(slots)
    bad_first = json.loads(json.dumps(good))
    # Break activity #1: answer 5 not in choices [1, 2, 3], plus disallowed picture key
    bad_first[0]["params"]["items"][0]["art"] = "nonexistent_unicorn_xyz"
    bad_first[0]["params"]["items"][1]["choices"] = [1, 2, 3]

    calls = []

    def fake_ask(prompt, model=None):
        calls.append(prompt)
        if len(calls) == 1:
            return json.dumps({"title": "Garden Math Fun", "subtitle": "Kindergarten", "activities": bad_first})
        # Retry prompt must ONLY include failing activity #1, not #2 or #3
        assert "validation_errors" in prompt
        assert "nonexistent_unicorn_xyz" in prompt
        return json.dumps({"activities": [good[0]]})

    content, art_plan, stats = FL.fill_and_validate(
        SAMPLE_ORDER,
        SAMPLE_BLUEPRINT,
        slug="garden-math-k",
        store_id="store-alpha",
        ask_fn=fake_ask,
        other_used_art=set(),
    )
    assert len(calls) == 2
    assert stats["attempts"] == 2
    assert stats["retried_indices"] == [[0]]
    assert stats["type_swaps"] == 0
    assert [a["type"] for a in content["activities"]] == ["count_and_circle", "label_picture", "addition_pictures"]
    # Canonical directions stamped verbatim
    for a in content["activities"]:
        assert a["instr"] == R.direction_for(a["mode"], "k")
    assert art_plan["engine"] == "v2"


def test_filler_exhausted_retries_raises_clean_error():
    _, slots, _ = FL.plan_slots(SAMPLE_ORDER, SAMPLE_BLUEPRINT, store_id="store-alpha", other_used_art=set())
    bad = _valid_activities_for_slots(slots)
    bad[2]["params"]["items"] = [{"art": slots[2].allowed_pictures[0], "a": 50, "b": 50}]  # exceeds K number cap

    calls = []

    def always_bad(prompt, model=None):
        calls.append(prompt)
        if len(calls) == 1:
            return json.dumps({"title": "Bad", "activities": bad})
        return json.dumps({"activities": [bad[2]]})

    with pytest.raises(FL.FillValidationError) as ei:
        FL.fill_and_validate(
            SAMPLE_ORDER,
            SAMPLE_BLUEPRINT,
            slug="garden-math-k",
            store_id="store-alpha",
            ask_fn=always_bad,
            max_retries=2,
            other_used_art=set(),
        )
    assert ei.value.attempts == 3
    assert len(calls) == 3
    assert any(e["index"] == 2 for e in ei.value.errors)


def test_filler_blueprint_mapping_fails_fast_no_swaps():
    bad_bp = {
        "key": "A",
        "name": "Bad PreK",
        "activities": [
            {"type": "word_search", "title": "Word Search", "skill": "Find words"},
        ],
    }
    prek_order = dict(SAMPLE_ORDER, grades=["PreK"])
    called = False

    def should_not_call(prompt, model=None):
        nonlocal called
        called = True
        return "{}"

    with pytest.raises(FL.BlueprintMappingError):
        FL.fill_and_validate(
            prek_order,
            bad_bp,
            slug="bad-prek",
            ask_fn=should_not_call,
            other_used_art=set(),
        )
    assert not called


def test_filler_store_uniqueness_and_collision_avoidance():
    _, slots_a, _ = FL.plan_slots(SAMPLE_ORDER, SAMPLE_BLUEPRINT, store_id="store-alpha", other_used_art=set())
    _, slots_b, _ = FL.plan_slots(SAMPLE_ORDER, SAMPLE_BLUEPRINT, store_id="store-beta", other_used_art=set())
    assert slots_a[0].allowed_pictures != slots_b[0].allowed_pictures

    blocked_pic = slots_a[0].allowed_pictures[0]
    _, slots_a2, _ = FL.plan_slots(
        SAMPLE_ORDER,
        SAMPLE_BLUEPRINT,
        store_id="store-alpha",
        other_used_art={("count_and_circle", blocked_pic)},
    )
    assert blocked_pic not in slots_a2[0].allowed_pictures


# ---- 2. Pipeline end-to-end orchestration test ------------------------------------------------
def test_pipeline_end_to_end_mocked_llm_and_marketing(tmp_path):
    proj = tmp_path / "project"
    orders_dir = proj / "orders"
    bp_dir = tmp_path / "data" / "blueprints"
    orders_dir.mkdir(parents=True)
    bp_dir.mkdir(parents=True)

    oid = "v2pipe01"
    order = dict(SAMPLE_ORDER, order_id=oid, chosen_blueprint="A")
    (orders_dir / f"{oid}.json").write_text(json.dumps(order), encoding="utf-8")
    (bp_dir / f"{oid}.json").write_text(json.dumps({"chosen": "A", "blueprints": [SAMPLE_BLUEPRINT]}), encoding="utf-8")

    _, slots, _ = FL.plan_slots(order, SAMPLE_BLUEPRINT, store_id="store-alpha", other_used_art=set())
    good = _valid_activities_for_slots(slots)

    def fake_ask(prompt, model=None):
        return json.dumps({"title": "Garden Math Activities", "subtitle": "Kindergarten", "activities": good})

    def fake_marketing(b: Path, content_v2: dict, meta: dict):
        mdir = b / "marketing"
        mdir.mkdir(parents=True, exist_ok=True)
        from PIL import Image
        for name in ("cover.png", "cover-page.png", "thumb-1.png", "thumb-2.png", "thumb-3.png", "thumb-4.png"):
            Image.new("RGB", (400, 400), (245, 240, 235)).save(mdir / name)
        (mdir / "_coral.json").write_text(json.dumps({"brand": {"store": "Test Studio", "copyright": "Test Studio"}}), encoding="utf-8")
        (mdir / "_qa.json").write_text(json.dumps({"ok": True}), encoding="utf-8")

    def fake_mqa(b: Path):
        return {
            "status": "pass",
            "assets": [{"asset": a, "auto_ok": True} for a in ("cover", "thumb-1", "thumb-2", "thumb-3", "thumb-4")],
            "title_rule": [],
        }

    res = PL.run_pipeline(
        oid,
        proj,
        ask_fn=fake_ask,
        marketing_fn=fake_marketing,
        mqa_fn=fake_mqa,
        other_used_art=set(),
    )
    assert res["ok"] is True, res
    done_path = orders_dir / f"{oid}.done.json"
    assert done_path.is_file()
    done = json.loads(done_path.read_text(encoding="utf-8"))
    assert done["qa_passed"] is True
    assert done["engine"] == "v2"

    pdir = Path(done["output_folder"])
    assert pdir.is_dir()
    slug = done["slug"]
    assert (pdir / f"{slug}-packet.pdf").is_file()
    assert (pdir / "listing.json").is_file()
    assert (pdir / "content_v2.json").is_file()
    assert (pdir / "qa" / "v2_checks.json").is_file()
    v2c = json.loads((pdir / "qa" / "v2_checks.json").read_text(encoding="utf-8"))
    assert v2c["ok"] is True
    assert v2c["dom_issues"] == []
    assert v2c["chromium_issues"] == []
    assert v2c["chromium_pages_checked"] == done["pages"]
    lst = json.loads((pdir / "listing.json").read_text(encoding="utf-8"))
    assert "garden" in lst["title"].lower() and "kindergarten" in lst["title"].lower()


def test_pipeline_writes_failed_json_on_validation_failure(tmp_path):
    proj = tmp_path / "project"
    orders_dir = proj / "orders"
    bp_dir = tmp_path / "data" / "blueprints"
    orders_dir.mkdir(parents=True)
    bp_dir.mkdir(parents=True)

    oid = "v2fail01"
    order = dict(SAMPLE_ORDER, order_id=oid, chosen_blueprint="A")
    (orders_dir / f"{oid}.json").write_text(json.dumps(order), encoding="utf-8")
    (bp_dir / f"{oid}.json").write_text(json.dumps({"chosen": "A", "blueprints": [SAMPLE_BLUEPRINT]}), encoding="utf-8")

    def bad_ask(prompt, model=None):
        return json.dumps({"title": "Bad", "activities": [{"index": 1, "params": {}}]})

    res = PL.run_pipeline(oid, proj, ask_fn=bad_ask, other_used_art=set())
    assert res["ok"] is False
    fail_path = orders_dir / f"{oid}.failed.json"
    assert fail_path.is_file()
    fail = json.loads(fail_path.read_text(encoding="utf-8"))
    assert fail["engine"] == "v2"
    assert "FillValidationError" in fail["reason"]


# ---- 3. server.py engine flag routing tests ---------------------------------------------------
def test_server_engine_flag_routing(tmp_path):
    import server as SRV  # noqa: E402

    # Default is v2 (unless rolled back)
    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.delenv("ITPT_DEFAULT_ENGINE", raising=False)
    monkeypatch.setenv("TPT_APP_DB", str(tmp_path / "no-settings.db"))
    try:
        assert SRV._order_engine({"id": "x1"}, {"id": "u1"}) == "v2"
        # Instant rollback: env override or explicit per-order v1
        monkeypatch.setenv("ITPT_DEFAULT_ENGINE", "v1")
        assert SRV._order_engine({"id": "x1"}, {"id": "u1"}) == "v1"
        assert SRV._order_engine({"id": "x1", "engine": "v2"}, {"id": "u1"}) == "v2"
        monkeypatch.delenv("ITPT_DEFAULT_ENGINE", raising=False)
        assert SRV._order_engine({"id": "x1", "engine": "v1"}, {"id": "u1"}) == "v1"
        assert SRV._order_engine({"id": "x1"}, {"id": "u1", "engine": "v1"}) == "v1"
    finally:
        monkeypatch.undo()
    assert SRV._order_engine({"id": "x1", "engine": "v1"}, {"id": "u1"}) == "v1"
    # Explicit order or user v2 opt-in
    assert SRV._order_engine({"id": "x1", "engine": "v2"}, {"id": "u1"}) == "v2"
    assert SRV._order_engine({"id": "x1"}, {"id": "u1", "engine": "v2"}) == "v2"

    proj = tmp_path / "tenant_proj"
    (proj / "orders" / "logs").mkdir(parents=True)
    (proj / "HERMES_PLAYBOOK.md").write_text("# playbook", encoding="utf-8")

    spawned: list[list[str]] = []

    class _FakeProc:
        pid = 424242
        returncode = None

    def fake_popen(args, **kwargs):
        spawned.append(list(args))
        return _FakeProc()

    fake_user = {"id": "u-test", "role": "owner", "activity_template": "classic-default"}

    with patch.object(SRV.WS, "project_root", return_value=str(proj)), \
         patch.object(SRV, "brand_file", return_value=str(tmp_path / "brand.json")), \
         patch.object(SRV.SBX, "popen_options", return_value={}), \
         patch.object(SRV.SU, "get", return_value=fake_user), \
         patch.object(SRV.BU, "settings", return_value={"timeout_min": 90}), \
         patch.object(SRV.subprocess, "Popen", side_effect=fake_popen):
        # Case A: explicit per-order engine=v1 stays on the v1 runner
        o_v1 = {"id": "ordv1", "term": "farm counting", "grades": ["K"], "pages": 12, "engine": "v1"}
        r1 = SRV.hermes_start(o_v1, fake_user)
        assert r1["ok"] is True
        assert r1["runner"] != "v2"
        assert "oakwonder.v2.pipeline" not in " ".join(spawned[-1])

        # Case B: engine="v2" routes to oakwonder.v2.pipeline
        o_v2 = {"id": "ordv2", "term": "farm counting", "grades": ["K"], "pages": 12, "engine": "v2"}
        r2 = SRV.hermes_start(o_v2, fake_user)
        assert r2["ok"] is True
        assert r2["runner"] == "v2"
        assert o_v2["build_runner"] == "v2"
        cmd = spawned[-1]
        assert "-m" in cmd and "oakwonder.v2.pipeline" in cmd
        assert "--order" in cmd and "ordv2" in cmd
        assert "--project" in cmd and str(proj) in cmd
        order_disk = json.loads((proj / "orders" / "ordv2.json").read_text(encoding="utf-8"))
        assert order_disk.get("engine") == "v2"


# ---- 4. listing-title syntax + cross-store activity-mix variation -----------------------------
def test_listing_title_normalization_fixes_dangling_and_abbreviated_grades():
    bad_09 = "Simple Sentences Reading And Writing Kindergarten Writing & Literacy |"
    bad_17 = "Opinion And Narrative Writing Prompts Second Grade Writing & Literacy | 2nd"
    assert PL.listing_title_problems(bad_09, "k")
    assert PL.listing_title_problems(bad_17, "2nd")
    for bad, grade, label in ((bad_09, "k", "Kindergarten"), (bad_17, "2nd", "2nd Grade"),
                              ("Counting Fun |", "PreK", "Preschool"), ("Place Value Practice | 1st", "1st", "1st Grade")):
        fixed = PL.normalize_listing_title(bad, grade)
        assert PL.listing_title_problems(fixed, grade) == [], (bad, fixed)
        assert label in fixed
        assert not fixed.rstrip().endswith("|")
        assert len(fixed) <= 80
    good = "Zoo Animals Counting Kindergarten Math Worksheets | Kindergarten No Prep"
    assert PL.normalize_listing_title(good, "K") == good


def test_listing_copy_fallback_never_leaves_dangling_separator():
    import glob
    from oakwonder import listing as LST, listing_copy as LC
    for d in ("m4-09", "m4-17"):
        bs = glob.glob(f"/tmp/v2_m4_matrix/{d}/build/*")
        if not bs:
            continue
        c = json.load(open(bs[0] + "/content.json"))
        m = json.load(open(bs[0] + "/meta.json"))
        slug = bs[0].split("/")[-1]
        grades = LST._map_grades(c.get("grades") or [c["grade"]], slug, c.get("title") or "")
        t = LC.seo_title(c, grades, LST.rendered_activities(c, m), slug)
        assert not t.rstrip().endswith("|"), t
        assert not t.rstrip().endswith(("| 2nd", "| 1st")), t
        fixed = PL.normalize_listing_title(t, c.get("grade"), c.get("term"))
        assert PL.listing_title_problems(fixed, c.get("grade")) == [], fixed


def _seq(bp):
    return tuple(a.get("type") for a in bp.get("activities") or [])


def test_cross_store_activity_sequences_differ_at_planning_and_build():
    from oakwonder.v2 import storemix as SMX
    from oakwonder.common import use_store
    from oakwonder import planner as PLANNER

    pairs = [("farm animals addition within 10 kindergarten", "K"), ("long vowels phonics first grade", "1st")]
    stores = ("f2c90af2892341f8819299838abe0547", "0d5b49253ac743388c6777f6c3d61dfe")
    for term, grade in pairs:
        planned = []
        for sid in stores:
            with use_store(sid):
                bps = PLANNER.skeletons(term, grade, 12)
                g = {"term": term, "grade": grade, "pages": 12, "blueprints": bps}
                SMX.differentiate_blueprints(g, store_id=sid)
            planned.append(g["blueprints"])
        a, b = _seq(planned[0][0]), _seq(planned[1][0])
        assert a != b, (term, a, b)
        assert set(a) != set(b), (term, "same type set", a, b)
        # deterministic for the same store
        with use_store(stores[0]):
            again = PLANNER.skeletons(term, grade, 12)
            SMX.differentiate_blueprints({"term": term, "grade": grade, "pages": 12, "blueprints": again}, store_id=stores[0])
        assert _seq(again[0]) == a

        # Build time: identical legacy blueprint (not store-varied), auto-chosen, two stores
        legacy = [dict(x) for x in planned[0]]
        base = {"key": "A", "activities": [dict(x) for x in planned[0][0]["activities"]]}
        base.pop("store_varied", None)
        built = []
        for sid in stores:
            bp2, varied = SMX.differentiate_build_blueprint(copy.deepcopy(base), copy.deepcopy(legacy),
                                                           {"term": term, "grades": [grade], "store_id": sid,
                                                            "bp_choice_source": "auto"}, sid)
            built.append(_seq(bp2))
        assert built[0] != built[1], (term, built)
        assert set(built[0]) != set(built[1]) or built[0] != built[1]

        # Seller-approved blueprint is never changed at build time
        kept, varied = SMX.differentiate_build_blueprint(copy.deepcopy(base), copy.deepcopy(legacy),
                                                        {"term": term, "grades": [grade], "store_id": stores[1],
                                                         "bp_choice_source": "seller"}, stores[1])
        assert not varied and _seq(kept) == _seq(base)


# ---- skill label vs pictures actually drawn (build 0bd712da p3: "Count teddy bears" over goats and hens) ----

def _farm_activity_1() -> dict:
    return {
        "type": "count_and_write",
        "mode": "count_and_write",
        "title": "Count Goats and Hens",
        "skill": "Count teddy bears and write the total",
        "kind": "math",
        "instr": "Count the pictures. Write how many.",
        "params": {"items": [
            {"art": "goat", "count": 2, "answer": 2},
            {"art": "hen", "count": 5, "answer": 5},
            {"art": "goat", "count": 3, "answer": 3},
            {"art": "hen", "count": 4, "answer": 4},
        ]},
    }


def test_stamp_replaces_blueprint_skill_naming_picture_not_on_page():
    from oakwonder.v2 import renderer as RND
    slot = FL.ActivitySlot(
        index=0, blueprint_type="count_and_write", template="counting", mode="count_and_write",
        activity_type="count_and_write", title="Count the Animals", skill="Count teddy bears and write the total",
        kind="math", standard="K.CC.B.5", why_this_level="", bp_art="teddy_bear", direction_template="",
    )
    raw = {"title": "Count Goats and Hens", "skill": "Count and write", "params": _farm_activity_1()["params"]}
    act = FL._stamp_activity(slot, raw, "k")
    assert "teddy" not in act["skill"].lower() and "bear" not in act["skill"].lower()
    assert act["skill"] == "Counting"
    assert act["title"] == "Count Goats and Hens"
    assert act["instr"] == "Count the pictures. Write how many."
    assert not RND.skill_picture_mismatches(act["skill"], act["params"], act["type"])


def test_stamp_keeps_skill_when_named_picture_is_on_page():
    slot = FL.ActivitySlot(
        index=0, blueprint_type="count_and_write", template="counting", mode="count_and_write",
        activity_type="count_and_write", title="Count the Goats", skill="Count goats and write the total",
        kind="math", standard="K.CC.B.5", why_this_level="", bp_art="goat", direction_template="",
    )
    act = FL._stamp_activity(slot, {"title": "Count Goats and Hens", "params": _farm_activity_1()["params"]}, "k")
    assert act["skill"] == "Count goats and write the total"
    # plural / kind-of names of drawn pictures are fine too
    bears = {"type": "count_and_circle", "mode": "count_and_circle", "skill": "Count the bears",
             "params": {"items": [{"art": "polar_bear", "count": 3, "choices": [2, 3, 4]}]}}
    from oakwonder.v2 import renderer as RND
    assert RND.skill_for_page(bears) == "Count the bears"


def test_renderer_never_prints_skill_naming_missing_picture():
    from oakwonder.v2 import renderer as RND
    act = _farm_activity_1()
    before = copy.deepcopy(act)
    for tpl in ("multi-section-branded", "classic-default"):
        ra = RND.render_activity(act, grade="k", template_id=tpl, folio=3, key_folio=3, validate=False)
        assert "teddy" not in ra.skill.lower()
        assert "teddy bear" not in ra.student_html.lower()
        if ra.key_html:
            assert "teddy bear" not in ra.key_html.lower()
    assert act == before  # rendering never mutates the stored content


def test_skill_picture_check_ignores_non_picture_senses():
    from oakwonder.v2 import renderer as RND
    cases = [
        ("Match numerals 1-5 to a color key", "color_by_code", {"art": "boot"}),
        ("ask and answer key details", "reading_comprehension", {"art": "turkey"}),
        ("Hand control: tracing a solid model", "trace_shapes", {"art": "snowman"}),
        ("Match three star sizes to their boxes", "order_by_size", {"items": [{"art": "star"}]}),
        ("circle every shape that matches the one in the box", "shape_hunt", {"art": "bee"}),
        ("Count mixed coins and write the total in cents", "count_money", {"items": [{"art": "toy"}]}),
        ("Trace large circles, squares and hearts", "trace_shapes", {"art": "gumdrop"}),
    ]
    for skill, atype, params in cases:
        assert RND.skill_picture_mismatches(skill, params, atype) == [], skill
    stale = [
        ("Cross out beds to subtract and count the remainder", "subtraction_crossout", {"items": [{"art": "duck"}]}),
        ("Count toy trains and circle the total", "count_and_circle", {"items": [{"art": "dog"}]}),
        ("Count the fish and trace the numbers", "trace_numbers", {"art": "hen"}),
    ]
    for skill, atype, params in stale:
        assert RND.skill_picture_mismatches(skill, params, atype), skill


def test_delivered_farm_build_content_skill_is_repaired_in_memory():
    from oakwonder.v2 import renderer as RND
    p = Path(__file__).resolve().parents[1] / "products" / "farm-animals-counting-kindergarten-k" / "content_v2.json"
    if not p.exists():
        pytest.skip("delivered #0bd712da content not on this machine")
    data = json.loads(p.read_text(encoding="utf-8"))
    a1 = data["activities"][0]
    fixed = RND.skill_for_page(a1)
    assert "teddy" not in fixed.lower()
    for a in data["activities"]:
        s = RND.skill_for_page(a)
        assert not RND.skill_picture_mismatches(s, a.get("params") or {}, a.get("type")), (a.get("title"), s)
