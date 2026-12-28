"""Phase 1 uniqueness + alignment (Dec 2026): per-store seeds, rendered cross-store repeat gate,
drafted content + dedicated label_picture / read_and_match layouts, clean titles, unsupported subjects."""
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from oakwonder import blueprints as BPL  # noqa: E402
from oakwonder import common as CM  # noqa: E402
from oakwonder import corpus as CO  # noqa: E402
from oakwonder import msengine as E  # noqa: E402
from oakwonder import msplan as MSP  # noqa: E402
from oakwonder import multisection as MS  # noqa: E402
from oakwonder import planner as PL  # noqa: E402


def _sig(bps):
    return [[(a["type"], a.get("art")) for a in b["activities"]] for b in bps]


# 1. store identity in the planner
def test_two_stores_get_different_plans_same_store_is_stable():
    with CM.use_store("store-aaaa"):
        a1 = _sig(PL.skeletons("winter math kindergarten", "K", 12))
        a2 = _sig(PL.skeletons("winter math kindergarten", "K", 12))
    with CM.use_store("store-bbbb"):
        b1 = _sig(PL.skeletons("winter math kindergarten", "K", 12))
    assert a1 == a2
    assert a1 != b1


def test_store_identity_from_workspace_path(monkeypatch, tmp_path):
    ws = tmp_path / "workspaces" / "abc123" / "project"
    ws.mkdir(parents=True)
    monkeypatch.delenv("OW_STORE_ID", raising=False)
    monkeypatch.setenv("OAK_ROOT", str(ws))
    assert CM.store_identity() == "abc123"
    monkeypatch.setenv("OW_STORE_ID", "explicit")
    assert CM.store_identity() == "explicit"


# 1b. store identity in the multi-section seed
def _sections(spec):
    return json.dumps([s for r in spec["rows"] for s in r["sections"]], sort_keys=True)


def test_multisection_seed_differs_by_store():
    a = {"type": "count_and_write", "title": "How Many Snowflakes?", "skill": "counting", "params": {}}
    c = {"slug": "winter-math-k", "term": "winter math", "grade": "K", "grades": ["K"], "activities": [a]}
    with CM.use_store("store-aaaa"):
        s1 = MSP.plan(dict(a), dict(c), 0)
        s1b = MSP.plan(dict(a), dict(c), 0)
    with CM.use_store("store-bbbb"):
        s2 = MSP.plan(dict(a), dict(c), 0)
    assert _sections(s1) == _sections(s1b)
    assert _sections(s1) != _sections(s2)


# 2. rendered cross-store repeat gate
def _write(d, slug, acts, specs=None):
    d.mkdir(parents=True, exist_ok=True)
    (d / "content.json").write_text(json.dumps({"slug": slug, "grade": "K", "grades": ["K"], "activities": acts}))
    if specs:
        (d / "pages").mkdir(exist_ok=True)
        for i, sp in specs.items():
            (d / "pages" / f"a{i + 1:02d}.json").write_text(json.dumps(sp))


def test_rendered_repeats_block_other_store_pages(monkeypatch, tmp_path):
    a = tmp_path / "rootA"
    b = tmp_path / "rootB"
    monkeypatch.setenv("TPT_CORPUS_ROOTS", os.pathsep.join([str(a), str(b)]))
    peer_acts = [{"type": "count_and_write", "title": f"Peer Page {i}", "params": {"items": []}} for i in range(4)]
    peer_specs = {i: {"title": f"Snow Count {i}", "rows": [{"sections": [{"type": "count_write",
                  "items": [{"obj": "snowflake", "n": 3 + i}, {"obj": "mitten", "n": 5}]}]}]} for i in range(4)}
    _write(a / "products" / "peer-k", "peer-k", peer_acts, peer_specs)
    mine = [{"type": "count_and_write", "title": f"Mine {i}", "params": {}} for i in range(4)]
    mine_specs = {i: {"title": f"Snow Count {i}", "rows": peer_specs[i]["rows"]} for i in range(3)}
    mine_specs[3] = {"title": "Different Page", "rows": [{"sections": [{"type": "count_write", "items": [{"obj": "igloo", "n": 9}]}]}]}
    _write(b / "build" / "mine-k", "mine-k", mine, mine_specs)
    content = json.loads((b / "build" / "mine-k" / "content.json").read_text())
    reps = CO.rendered_repeats(content, b / "build" / "mine-k", mine_specs)
    assert len(reps) == 3 and all(r["same_as"] == "peer-k" for r in reps)
    # a rebuild is exempt at the gate
    from oakwonder import packet as PK
    PK._rendered_repeat_gate(dict(content, rebuild_of="mine-k"), b / "build" / "mine-k", mine_specs)
    # classic pages cannot be re-planned, so a repeated title blocks the build
    with pytest.raises(PK.ContentError):
        PK._rendered_repeat_gate(content, b / "build" / "mine-k", {})
    # multi-section pages are repaired first; whatever is left must no longer repeat the other store
    specs = {i: json.loads(json.dumps(s)) for i, s in mine_specs.items()}
    try:
        PK._rendered_repeat_gate(content, b / "build" / "mine-k", specs)
    except PK.ContentError:
        pass
    else:
        left = CO.rendered_repeats(content, b / "build" / "mine-k", specs)
        assert not [r for r in left if r["why"] == "title"] and len(left) <= CO.MAX_TYPE_ART_REPEATS


# 3. drafted content + dedicated layouts
def _secs(spec):
    return [s for r in spec["rows"] for s in r["sections"] if s.get("type") != "badge"]


def test_label_picture_has_its_own_labeling_layout():
    assert E.skill_for({"type": "label_picture"}, "k") == "labels"
    items = [{"art": p, "word": p} for p in ("frog", "fish", "duck", "hen")]
    a = {"type": "label_picture", "title": "Frog Picture Labels", "skill": "Write picture names", "params": {"items": items}}
    c = {"slug": "early-finishers-k", "term": "early finishers", "grade": "K", "grades": ["K"], "activities": [a]}
    spec = MSP.plan(a, c, 2)
    secs = _secs(spec)
    assert spec["family"] == "labels"
    assert secs[0]["type"] == "label_pics"
    assert set(secs[0]["pics"]) <= {"frog", "fish", "duck", "hen"} and len(secs[0]["pics"]) >= 2
    assert not {"missing_letter", "sound_boxes", "word_sort"} & {s["type"] for s in secs}
    assert MS.validate(spec) == []


def test_read_and_match_matches_drafted_sentences_to_pictures():
    assert E.skill_for({"type": "read_and_match"}, "k") == "read_match"
    pairs = [{"sentence": "I see a fish.", "art": "fish"}, {"sentence": "I see a cat.", "art": "cat"},
             {"sentence": "I see a dog.", "art": "dog"}, {"sentence": "I see a hen.", "art": "hen"}]
    a = {"type": "read_and_match", "title": "Fish Sentence-to-Picture Match", "skill": "Read and match a sentence",
         "params": {"pairs": pairs}}
    c = {"slug": "early-finishers-k", "term": "early finishers", "grade": "K", "grades": ["K"], "activities": [a]}
    spec = MSP.plan(a, c, 1)
    secs = _secs(spec)
    assert spec["family"] == "read_match"
    assert secs[0]["type"] == "match_pairs" and secs[0]["kind"] == "sentence"
    assert set(secs[0]["left"]) == {p["sentence"] for p in pairs}
    kinds = [s["type"] for s in secs]
    assert kinds.count("match_pairs") + kinds.count("sentence_pick") >= 3
    assert not {"missing_letter", "sound_boxes", "word_sort"} & set(kinds)
    assert MS.validate(spec) == []


def test_drafted_numbers_reach_the_lead_section():
    a = {"type": "subtraction_crossout", "title": "Polar Bear Take-Away", "skill": "subtracting", "params": {"items": [
        {"art": "polar_bear", "total": 5, "take_away": 2}, {"art": "polar_bear", "total": 4, "take_away": 1},
        {"art": "polar_bear", "total": 6, "take_away": 3}]}}
    c = {"slug": "january-morning-work-k", "term": "january morning work", "grade": "K", "grades": ["K"], "activities": [a]}
    spec = MSP.plan(a, c, 0)
    lead = _secs(spec)[0]
    assert lead["type"] == "take_away"
    assert [(x["obj"], x["n"], x["k"]) for x in lead["items"]] == [("polar_bear", 5, 2), ("polar_bear", 4, 1), ("polar_bear", 6, 3)]


# 4. titles + unsupported subjects
def test_raw_picture_names_are_cleaned_from_titles():
    bp = {"name": "Tree_Pine Pack", "activities": [{"title": "Tree_Pine Picture Graph"}, {"title": "Penguin_Scarf Shape Hunt"},
                                                 {"title": "Add the Walruss"}, {"title": "Cvc_Bed Number Bonds"}]}
    BPL.clean_picture_titles(bp)
    titles = [a["title"] for a in bp["activities"]]
    assert not any("_" in t for t in titles) and "_" not in bp["name"]
    assert titles[2] == "Add the Walruses"
    assert titles[0].startswith("Tree ")


def test_science_term_is_refused_with_a_clear_warning():
    cap = BPL.capacity_for("winter break activities science 1st grade", ["1st"], 12)
    assert cap["ok"] is False and "science" in cap["warning"] and "no science page types" in cap["warning"]
    assert BPL.capacity_for("social studies kindergarten", ["K"], 12)["ok"] is False
    assert BPL.capacity_for("science of reading kindergarten", ["K"], 12).get("unsupported_subject") is None
    assert BPL.capacity_for("winter math kindergarten", ["K"], 12)["ok"] is True
    with pytest.raises(ValueError):
        BPL.generate("winter break activities science 1st grade", "1st", 12)

def test_listing_title_drops_writing_when_writing_is_under_half():
    from oakwonder import listing_copy as LC
    from oakwonder import mqa
    acts = (
        [{"type": "syllable_clap", "kind": "literacy", "title": "Clap the Ball Words"}] * 8
        + [{"type": "picture_sentence", "kind": "writing", "title": "Write a Picture Sentence"}] * 4
    )
    content = {"title": "Spring Sounds, Stories & Sentences for Kindergarten", "term": "spring literacy kindergarten", "theme": "spring", "activities": acts}
    assert LC.subject_word(acts) == "Literacy"
    title = LC.seo_title(content, ["Kindergarten"], acts, "spring-literacy-kindergarten-k")
    assert "Writing" not in title
    assert "Literacy" in title
    assert mqa.title_rule(content, [title]) == []
    half = (
        [{"type": "syllable_clap", "kind": "literacy", "title": "Clap"}] * 6
        + [{"type": "picture_sentence", "kind": "writing", "title": "Write"}] * 6
    )
    assert LC.subject_word(half) == "Writing & Literacy"
