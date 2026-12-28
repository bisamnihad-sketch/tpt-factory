"""Step 2 uniqueness (Dec 2026): per-store slices of picture pools, word banks and story voice, plus a cross-store
delivered-page registry that blueprint and multi-section planning avoid before rendering."""
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from oakwonder import common as CM  # noqa: E402
from oakwonder import corpus as CO  # noqa: E402
from oakwonder import msplan as MSP  # noqa: E402
from oakwonder import mstheme as TH  # noqa: E402
from oakwonder import multisection as MS  # noqa: E402
from oakwonder import planner as PL  # noqa: E402

STORES = ("store-X", "store-Y", "store-Z")
NICHES = (("winter math kindergarten", "K"), ("spring literacy kindergarten", "K"))


def _plan_sig(bps):
    return [[(a["type"], a.get("art"), a.get("title")) for a in b["activities"]] for b in bps]


def _pages(store, term, grade):
    """Plan A of this store's blueprint: real activity types, pictures and titles."""
    with CM.use_store(store):
        bp = PL.skeletons(term, grade, 12)[0]
    return [{"type": a["type"], "title": a.get("title") or "", "art": a.get("art") or "", "skill": a.get("skill") or "",
             "params": {}} for a in bp["activities"]]


def _render(store, term, grade, slug):
    acts = _pages(store, term, grade)
    content = {"slug": slug, "term": term, "title": term, "grade": grade, "grades": [grade], "activities": acts}
    out = []
    with CM.use_store(store):
        for i, a in enumerate(acts):
            sp = MSP.plan(dict(a), content, i)
            assert sp is not None, (store, a)
            assert MS.validate(sp) == [], (store, a, MS.validate(sp))
            out.append(sp)
    return acts, content, out


def _sections(sp):
    return json.dumps([s for r in sp["rows"] for s in r["sections"]], sort_keys=True)


def _overlap(a, b):
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a | b else 0.0


# 1. per-store slices
def test_three_stores_get_distinct_picture_slices_and_word_orders():
    report = {}
    for theme in ("winter", "spring", "fall", "everyday"):
        pool = list(TH.PICTURES.get(theme) or TH.PICTURES["everyday"])
        slices = {}
        for st in STORES:
            with CM.use_store(st):
                primary, rest = CM.store_slice(pool, salt=f"pictures|{theme}")
                again, _ = CM.store_slice(pool, salt=f"pictures|{theme}")
            assert primary == again
            assert sorted(primary + rest) == sorted(set(pool))
            slices[st] = tuple(primary)
        distinct = len(set(slices.values()))
        report[theme] = distinct
        assert distinct == 3, (theme, slices)
    words = list(MSP.SIGHT_K)
    orders = {}
    for st in STORES:
        with CM.use_store(st):
            orders[st] = tuple(CM.store_prefer(words, salt="sight")[:14])
    assert len(set(orders.values())) == 3
    voices = {}
    for st in STORES:
        with CM.use_store(st):
            v = CM.store_voice()
            voices[st] = (v["angle"], tuple(v["names"]), tuple(v["settings"]))
    assert len(set(voices.values())) == 3
    print("picture slice distinct stores per theme:", report)


def test_store_random_samples_from_primary_slice_and_falls_back():
    import random
    pop = [f"word{c}" for c in "abcdefghijklmnop"]
    with CM.use_store("store-X"):
        primary, rest = CM.store_slice(pop, "words")
        r = CM.StoreRandom(random.Random(1))
        got = r.sample(pop, 4)
        assert set(got) <= set(primary)
        big = r.sample(pop, len(primary) + 2)          # needs more than the slice: falls back to the full pool
        assert len(big) == len(primary) + 2 and set(big) & set(rest)
        assert sorted(r.sample(range(1, 10), 3)) != []   # numbers untouched


# 2. distinct blueprints and rendered pages
def test_three_stores_get_distinct_blueprints_and_pages():
    summary = {}
    for term, grade in NICHES:
        plans, pages = {}, {}
        for st in STORES:
            with CM.use_store(st):
                plans[st] = _plan_sig(PL.skeletons(term, grade, 12))
            _, _, specs = _render(st, term, grade, term.replace(" ", "-"))
            pages[st] = [_sections(s) for s in specs]
        for i, a in enumerate(STORES):
            for b in STORES[i + 1:]:
                assert plans[a] != plans[b], (term, a, b)
                same = sum(1 for x, y in zip(pages[a], pages[b]) if x == y)
                summary[(term, a, b)] = f"identical rendered pages {same}/{len(pages[a])}"
                assert same == 0, (term, a, b)
        # art overlap across stores
        arts = {st: [a[1] for bp in plans[st] for a in bp] for st in STORES}
        summary[(term, "art overlap X/Y")] = round(_overlap(arts["store-X"], arts["store-Y"]), 2)
        summary[(term, "art overlap X/Z")] = round(_overlap(arts["store-X"], arts["store-Z"]), 2)
    for k, v in summary.items():
        print(k, v)


def test_same_store_is_deterministic_when_registry_unchanged(monkeypatch, tmp_path):
    monkeypatch.setenv("TPT_CORPUS_ROOTS", str(tmp_path / "empty"))
    (tmp_path / "empty").mkdir()
    for term, grade in NICHES:
        with CM.use_store("store-Y"):
            p1 = _plan_sig(PL.skeletons(term, grade, 12))
        _, _, s1 = _render("store-Y", term, grade, "same")
        with CM.use_store("store-Y"):
            p2 = _plan_sig(PL.skeletons(term, grade, 12))
        _, _, s2 = _render("store-Y", term, grade, "same")
        assert p1 == p2
        assert [_sections(s) for s in s1] == [_sections(s) for s in s2]


# 3. delivered-page registry and proactive avoidance
def _deliver(root: Path, slug: str, acts, specs, store_id: str):
    d = root / "products" / slug
    (d / "pages").mkdir(parents=True, exist_ok=True)
    (d / "content.json").write_text(json.dumps({"slug": slug, "grade": "K", "grades": ["K"], "store_id": store_id,
                                               "activities": acts}))
    for i, sp in enumerate(specs):
        (d / "pages" / f"a{i + 1:02d}.json").write_text(json.dumps(sp))


def test_registry_records_other_stores_and_planning_avoids_them(monkeypatch, tmp_path):
    root_x, root_y = tmp_path / "rootX", tmp_path / "rootY"
    root_x.mkdir(); root_y.mkdir()
    monkeypatch.setenv("TPT_CORPUS_ROOTS", os.pathsep.join([str(root_x), str(root_y)]))
    term, grade = "winter math kindergarten", "K"
    slug = "winter-math-kindergarten-k"
    acts, _, xspecs = _render("store-X", term, grade, slug)
    _deliver(root_x, slug, acts, xspecs, "store-X")
    CO._REGISTRY_CACHE.clear()
    # Y and Z plan their blueprints AFTER store X delivered, as a later seller's order would
    yacts = _pages("store-Y", term, grade)
    zacts = _pages("store-Z", term, grade)
    CO._REGISTRY_CACHE.clear()
    reg = CO.delivered_registry()
    assert len(reg) == len(acts)
    for rec in reg:
        assert {"type", "ntitle", "lead_art", "section_types", "fingerprint"} <= set(rec)

    collisions = {}
    for st in ("store-Y", "store-Z"):
        acts_s = yacts if st == "store-Y" else zacts
        content = {"slug": slug, "term": term, "title": term, "grade": grade, "grades": [grade], "activities": acts_s}
        with CM.use_store(st):
            others = CO.other_store_pages(content)
            assert len(others) == len(acts)
            # what the plain store-seeded plan would do without avoidance
            raw = [MSP.plan(dict(a), content, i, avoid_others=False) for i, a in enumerate(acts_s)]
            avoided = [MSP.plan(dict(a), content, i) for i, a in enumerate(acts_s)]
            before = sum(1 for a, s in zip(acts_s, raw) if s and CO.registry_collision(a, s, others))
            after = sum(1 for a, s in zip(acts_s, avoided) if s and CO.registry_collision(a, s, others))
            # also compare the rendered content itself with store-X's delivered pages
            xt = [CO.delivered_signature(a, s) for a, s in zip(acts, xspecs)]
            same_before = sum(1 for a, s in zip(acts_s, raw) if s and CO.registry_collision(a, s, xt))
            same_after = sum(1 for a, s in zip(acts_s, avoided) if s and CO.registry_collision(a, s, xt))
            print(st, "pages identical to a store-X delivered page: before", same_before, "after", same_after, "of", len(acts_s))
        for s in avoided:
            assert MS.validate(s) == []
        collisions[st] = (before, after)
        assert after == 0, (st, before, after)
    print("cross-store collisions vs store-X delivered pages (before, after):", collisions)

    # the delivering store itself is exempt: its own pages are not 'other store' pages
    with CM.use_store("store-X"):
        assert CO.other_store_pages({"slug": slug, "grades": ["K"], "store_id": "store-X"}) == []
    # a rebuild of the same packet in the same store is exempt too
    with CM.use_store("store-X"):
        assert CO.other_store_pages({"slug": slug + "-v2", "rebuild_of": slug, "grades": ["K"], "store_id": "store-X"}) == []


def test_blueprint_planning_deprioritizes_other_store_type_art(monkeypatch, tmp_path):
    root_x = tmp_path / "rootX"
    root_x.mkdir()
    monkeypatch.setenv("TPT_CORPUS_ROOTS", str(root_x))
    term, grade = "winter math kindergarten", "K"
    CO._REGISTRY_CACHE.clear()
    with CM.use_store("store-Y"):
        before = PL.skeletons(term, grade, 12)
    pairs = []
    acts = []
    for b in before:
        for a in b["activities"]:
            acts.append({"type": a["type"], "title": a.get("title") or "", "art": a.get("art") or ""})
    _deliver(root_x, "winter-math-x", acts, [None] * len(acts), "store-X")
    # delivered_signature reads specs; None specs are fine
    CO._REGISTRY_CACHE.clear()
    with CM.use_store("store-Y"):
        after = PL.skeletons(term, grade, 12)
        delivered = CO.other_store_type_art({"grades": [grade]})
        titles = CO.other_store_titles({"grades": [grade]})
    hits_before = sum(1 for b in before for a in b["activities"] if (a["type"], a.get("art")) in delivered)
    hits_after = sum(1 for b in after for a in b["activities"] if (a["type"], a.get("art")) in delivered)
    title_hits = sum(1 for b in after for a in b["activities"] if CO.norm_title(a.get("title")) in titles)
    print(f"blueprint (type, art) hits with store-X delivered: before={hits_before} after={hits_after}; title hits={title_hits}")
    assert hits_after < hits_before or hits_before == 0
    assert title_hits == 0


def test_salt_avoidance_moves_pages_off_other_store_signatures(monkeypatch, tmp_path):
    """Store X's page types and pictures handed to another store under that store's own titles (titles are settled
    earlier, by blueprint planning): msplan advances the salt before rendering when the first plan repeats the
    content of a page store X delivered."""
    root_x = tmp_path / "rootX"
    root_x.mkdir()
    monkeypatch.setenv("TPT_CORPUS_ROOTS", str(root_x))
    totals = {"before": 0, "after": 0, "near_before": 0, "near_after": 0, "pages": 0}
    for term, grade in NICHES:
        slug = term.replace(" ", "-") + "-k"
        acts, _, xspecs = _render("store-X", term, grade, slug)
        _deliver(root_x, slug, acts, xspecs, "store-X")
        CO._REGISTRY_CACHE.clear()
        for st in ("store-Y", "store-Z"):
            own = {i: a["title"] for i, a in enumerate(_pages(st, term, grade))}
            handed = [dict(a, title=own.get(i) or a["title"]) for i, a in enumerate(acts)]
            handed = [dict(a, title=a["title"] + " " + st[-1]) if CO.norm_title(a["title"]) in
                      {CO.norm_title(x.get("title")) for x in acts} else a for a in handed]
            content = {"slug": slug, "term": term, "title": term, "grade": grade, "grades": [grade], "activities": handed}
            acts_used = handed
            with CM.use_store(st):
                others = CO.other_store_pages(content)
                for i, a in enumerate(acts_used):
                    raw = MSP.plan(dict(a), content, i, avoid_others=False)
                    av = MSP.plan(dict(a), content, i)
                    if raw is None:
                        continue
                    assert av is not None and MS.validate(av) == []
                    totals["pages"] += 1
                    totals["before"] += bool(CO.registry_collision(a, raw, others))
                    totals["after"] += bool(CO.registry_collision(a, av, others))
                    totals["near_before"] += bool(CO.registry_near_collision(a, raw, others))
                    totals["near_after"] += bool(CO.registry_near_collision(a, av, others))
    print("salt avoidance on identical approved pages:", totals)
    assert totals["after"] == 0
    assert totals["after"] <= totals["before"]
