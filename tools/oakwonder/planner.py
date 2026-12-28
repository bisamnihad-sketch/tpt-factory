"""Deterministic page-mix planner: code picks every blueprint's page types, order and pictures (phase 2b).

  tools/ow blueprints "<term>" --grade K --pages 12        # uses this planner unless OW_BLUEPRINT_PLANNER=llm

Before this, one text-model call chose the page types and repair() / settle() fixed what it got wrong. Now the mix comes
from the rulebook every time: the grade's allowed types, the term's subject and promises (mqa claims), the tracing and
puzzle caps, at most MAX_PER_TYPE pages of a type, the distinct-type floor, no opening a sold packet already has, no
picture on more than MAX_PICTURE_PAGES pages and no more catalogue type+picture repeats than corpus allows. Three plans
per order differ in focus (the term's subject, a second subject, the gaps) and share at most MAX_SHARED_TYPES types
where the grade has enough types.

The text model only writes the creative parts for the fixed pages (name, focus, why_it_wins, competitiveness, titles,
skills, standards, why_this_level) through creative_prompt(); merge_creative() keeps the planned types and pictures
whatever it returns. Without a model answer every field has a code default (rulebook STANDARDS, fallback titles), so a
plan always exists and always passes validate.
"""
from __future__ import annotations

import json
import math
import re
import zlib
from pathlib import Path

from . import corpus as CO, mqa as MQA, rulebook as RB, variety as VY

FOCI = ("primary", "second", "gaps")


def _h(*parts) -> int:
    # the store identity is part of every seed: two stores asking for the same term/grade/pages get different mixes,
    # orders and pictures, while one store always gets the same plans (Phase 1 uniqueness)
    from .common import store_identity
    return zlib.crc32("|".join([store_identity()] + [str(p) for p in parts]).encode())


def _theme(term: str, notes: str = "") -> tuple[str, list[str]]:
    try:
        from . import mstheme as TH
        th = TH.detect(term, notes)
        return th, list(TH.PICTURES.get(th) or TH.PICTURES.get("everyday") or [])
    except Exception:  # noqa: BLE001
        return "everyday", []


def _subject_of(t: str) -> str:
    if t in getattr(RB, "SCIENCE_TYPES", ()):
        return "science"
    c = RB.packet_class(t)
    return "math" if c == "math" else ("ela" if c else "readiness")


def plan_mix(term: str, grade: str, pages: int, focus: str = "primary", avoid: list[set] | None = None,
             catalogue: list[dict] | None = None, retry=False) -> list[str]:
    """The page types of one plan, in page order. Deterministic for the same inputs."""
    from . import blueprints as BPL
    band = BPL.band_of(grade)
    ok = list(RB.allowed_types(band, term))
    mode = BPL._primary_mode({"name": ""}, term)
    if mode:
        ok = [t for t in ok if not BPL._off_subject(BPL._probe(t), mode)] or ok
    claims = BPL._claims([term])
    tcap = RB.max_tracing(band, pages, term); pcap = RB.max_puzzles(pages, term)
    need_d = RB.want_distinct(pages, band, term)
    avoid = avoid or []
    used_before = set().union(*avoid) if avoid else set()
    subj = {t: _subject_of(t) for t in ok}
    main = mode or ("ela" if any(lab != "math pages" for lab, _f, _n in claims) and claims else "")
    if focus == "primary":
        pref = main or "math"
    elif focus == "second":
        pref = main or "ela"
        if not main:
            pref = "ela"
    else:
        pref = "readiness" if not main else main
    claim_sat = {t: [lab for lab, f, _n in claims if f(BPL._probe(t))] for t in ok}

    def score(t: str) -> tuple:
        return (0 if subj[t] == pref else 1,
                1 if t in used_before else 0,
                1 if RB.is_puzzle(t) else 0,
                1 if t in RB.TRACING_TYPES else 0,
                _h(term, grade, focus, t, "retry") % 997 if retry else _h(term, grade, focus, t) % 997)

    order = sorted(ok, key=score)
    picks: list[str] = []

    def can(t: str) -> bool:
        if picks.count(t) >= RB.MAX_PER_TYPE:
            return False
        if t in RB.TRACING_TYPES and tcap is not None and sum(1 for x in picks if x in RB.TRACING_TYPES) >= tcap:
            return False
        if RB.is_puzzle(t) and sum(1 for x in picks if RB.is_puzzle(x)) >= pcap:
            return False
        return True

    # 1. what the term promises: enough pages of each claim
    for lab, f, need in claims:
        want = math.ceil(need * pages - 1e-9)
        sat = [t for t in order if lab in claim_sat[t]]
        for rnd in range(RB.MAX_PER_TYPE):
            for t in sat:
                if sum(1 for x in picks if lab in claim_sat[x]) >= want or len(picks) >= pages:
                    break
                if picks.count(t) == rnd and can(t):
                    picks.append(t)
    # 2. distinct types up to the floor, then repeats; the plan's focus first
    for t in order:
        if len(picks) >= pages or len(set(picks)) >= need_d:
            break
        if t not in picks and can(t):
            picks.append(t)
    # 3. fill: a second page of a type the plan already uses (its focus) before reaching for new types, so the three
    #    plans of an order stay different packets instead of three orders of the same 15 types
    for t in [x for x in order if x in picks]:
        if len(picks) >= pages:
            break
        if picks.count(t) < RB.MAX_PER_TYPE and can(t) and not RB.is_puzzle(t) and t not in RB.TRACING_TYPES:
            picks.append(t)
    for rnd in range(RB.MAX_PER_TYPE):
        for t in order:
            if len(picks) >= pages:
                break
            if picks.count(t) <= rnd and can(t):
                picks.append(t)
    picks = picks[:pages]
    return _arrange(picks, term, grade, focus + ("-retry" if retry else ""), catalogue)


def _arrange(picks: list[str], term: str, grade: str, focus: str, catalogue: list[dict] | None) -> list[str]:
    """Page order: subjects alternate, same type never on neighbouring pages where avoidable, no same puzzle back to back,
    and the opening is not the opening of a packet the catalogue already sells."""
    peer_open = [p["mechanics"][:VY.OPENING] for p in catalogue or []]
    groups: dict[str, list[str]] = {}
    for t in sorted(picks, key=lambda t: _h(term, focus, "o", t)):
        groups.setdefault(_subject_of(t), []).append(t)
    seq: list[str] = []
    keys = sorted(groups, key=lambda k: -len(groups[k]))
    while any(groups.values()):
        for k in keys:
            if groups[k]:
                # avoid the same type right after itself
                i = next((j for j, t in enumerate(groups[k]) if not seq or t != seq[-1]), 0)
                seq.append(groups[k].pop(i))
    def bad(trial, strict):
        puz = any(RB.is_puzzle(trial[m]) and RB.is_puzzle(trial[m + 1]) and RB.puzzle_key(trial[m]) == RB.puzzle_key(trial[m + 1])
                  for m in range(len(trial) - 1))
        if puz or trial[:VY.OPENING] in peer_open:
            return True
        if strict and (any(trial[m] == trial[m + 1] for m in range(len(trial) - 1))
                       or len(set(trial[:VY.OPENING])) < min(VY.OPENING, len(set(trial)))):
            return True
        return False
    for strict in (True, False):
        for shift in range(len(seq)):
            trial = seq[shift:] + seq[:shift]
            if not bad(trial, strict):
                return trial
        # a repeated type in the opening: move its second page behind the opening
        trial = list(seq)
        for i in range(1, min(VY.OPENING, len(trial))):
            if trial[i] in trial[:i]:
                j = next((k for k in range(VY.OPENING, len(trial)) if trial[k] not in trial[:VY.OPENING]), None)
                if j is not None:
                    trial[i], trial[j] = trial[j], trial[i]
        if not bad(trial, False):
            return trial
    return seq


def _name(term: str, focus: str, theme_label: str, subject: str) -> str:
    """A product name with no grade words that promises only what the plan holds."""
    small = {"of", "the", "and", "a", "an", "to", "in", "on", "for"}
    words = [w for w in re.split(r"\s+", term.strip()) if w and
             not re.fullmatch(r"(prek|pre-k|preschool|kindergarten|k|1st|2nd|first|second|grade|activities|activity|"
                              r"packet|worksheets?|printables?)", w, re.I)]
    base = " ".join(w if w.isupper() else (w.lower() if k and w.lower() in small else w.capitalize())
                    for k, w in enumerate(words)) or theme_label or "Seasonal"
    tail = {"primary": "Practice Pack", "second": "Skills Pack", "gaps": "Skill Builders"}[focus]
    if not re.search(MQA.ELA_WORDS_RX + "|" + MQA.MATH_WORDS_RX, base, re.I):
        tail = {"math": "Math " + tail, "ela": "Literacy " + tail, "science": "Science " + tail}.get(subject, tail)
    return f"{base} {tail}"


def skeletons(term: str, grade: str, pages: int, notes: str = "", retry=False) -> list[dict]:
    """Three complete plans (types, order, pictures and code-default creative fields)."""
    from . import blueprints as BPL
    band = BPL.band_of(grade)
    theme, pics = _theme(term, notes)
    try:
        from . import mstheme as TH
        label = TH.LABEL.get(theme) or ""
    except Exception:  # noqa: BLE001
        label = ""
    c0 = {"slug": "bp-planner", "grades": [grade], "grade": grade, "activities": []}
    catalogue = VY.peers(Path("/nonexistent") / "bp-planner", c0)
    taken = {CO.norm_title(x) for x in BPL._own(band)[0]}
    # Step 2: pages OTHER stores already delivered. Their titles and (type, lead picture) pairs are deprioritized.
    try:
        others = CO.other_store_pages({"grades": [grade]})
    except Exception:  # noqa: BLE001 - the registry is an optimisation, never a reason to fail planning
        others = []
    other_pairs = {(r["type"], r["lead_art"]) for r in others if r.get("type") and r.get("lead_art")}
    taken |= {r["ntitle"] for r in others if r.get("ntitle")}
    out, avoid = [], []
    for k, focus in enumerate(FOCI):
        types = plan_mix(term, grade, pages, focus, avoid, catalogue, retry=retry)
        avoid.append(set(types))
        subj = max(("math", "ela", "readiness", "science"), key=lambda s: sum(1 for t in types if _subject_of(t) == s))
        from .common import store_prefer
        # Step 2: this store's own primary slice of the theme pictures leads; the rest is the fallback.
        pics = store_prefer(pics, salt=f"pictures|{theme}") if pics else pics
        from .common import store_slice_size
        n_primary = store_slice_size(pics) if pics else 0
        primary, fallback = pics[:n_primary], pics[n_primary:]
        start = _h(term, grade, focus) % max(1, len(primary)) if primary else 0
        pool = primary[start:] + primary[:start] + fallback     # primary slice first, the rest only as fallback
        acts = []
        used_art: set[str] = set()
        for i, t in enumerate(types):
            art = pool[i % len(pool)] if pool else ""
            if pool and other_pairs:
                # pick the first picture (in this store's order) whose (type, picture) no other store delivered
                for j in range(len(pool)):
                    cand = pool[(i + j) % len(pool)]
                    if (t, cand) not in other_pairs and cand not in used_art:
                        art = cand
                        break
            if art:
                used_art.add(art)
            a = {"type": t, "art": art, "kind": BPL.kind_of(t),
                 "standard": RB.standard_for(t, band),
                 "why_this_level": f"{RB.describe(t).capitalize()}: on-grade practice for {RB.GRADE_LABEL.get(band, grade)}."}
            acts.append(a)
        bp = {"key": "ABC"[k], "name": _name(term, focus, label, subj), "focus": f"{focus} focus ({subj})",
              "why_it_wins": "Planned from the rulebook: every page is no-prep, on grade and different from the "
                             "studio's own catalogue.",
              "competitiveness": 9 - k, "theme_art": sorted({a["art"] for a in acts if a["art"]})[:8],
              "activities": acts, "planner": "code"}
        for a in acts:
            BPL._retitle(a, taken)
            if a.get("type") in getattr(RB, "SCIENCE_TYPES", ()):
                from . import msscience as SCI
                a["kind"] = "science"
                a["skill"] = SCI.SCIENCE_SKILL.get(a["type"], a.get("skill") or "")
                a["standard"] = SCI.SCIENCE_STANDARDS.get(a["type"], {}).get(band, a.get("standard") or "")
                title = SCI.SCIENCE_TITLE.get(a["type"], a.get("title") or "Science")
                if label and label.lower() not in title.lower():
                    title = f"{label} {title}"
                a["title"] = title[:60]
        out.append(bp)
    return out


CREATIVE = """You write the words for printable no-prep packets for Teachers Pay Teachers. The page types, their order
and their pictures are FIXED: do not add, remove, reorder or retype pages, and do not change a picture.

Search term: {term}
Grade: {grade}
Seller's notes: {notes}

WHAT COMPETITORS SELL FOR THIS TERM:
{market}

Titles this studio already uses (never reuse): {own_titles}

The three packets and their fixed pages:
{plans}

For each packet write: name (short product name, no grade words, promising only what its pages hold), focus (one line),
why_it_wins (one sentence citing the market evidence), competitiveness (integer 1-10, distinct per packet), and per page:
title (new, names the theme, describes what the page type does), skill (short), standard (a real code for the grade),
Every title and skill must promise exactly the task written in brackets after its page type: never a different
response (circle instead of write, match instead of label) and never only part of it.
why_this_level (one sentence).
Return ONLY this JSON: {{"blueprints": [{{"key": "A", "name": "...", "focus": "...", "why_it_wins": "...",
"competitiveness": 9, "pages": [{{"title": "...", "skill": "...", "standard": "...", "why_this_level": "..."}}]}}]}}"""


def creative_prompt(term: str, grade: str, notes: str, market_txt: str, own_titles: list[str], bps: list[dict]) -> str:
    from . import blueprints as BPL
    lines = []
    for b in bps:
        lines.append(f"Packet {b['key']} ({b['focus']}):")
        for i, a in enumerate(b["activities"], 1):
            lines.append(f"  {i}. {a['type']} ({BPL.describe(a['type'])}), picture: {a['art'] or 'none'}")
    return CREATIVE.format(term=term, grade=grade, notes=notes or "none", market=market_txt,
                           own_titles="; ".join(own_titles[:150]) or "none", plans="\n".join(lines))


def merge_creative(bps: list[dict], answer: dict) -> int:
    """Copy the model's words onto the fixed plans; types, order and pictures never change. Returns fields taken."""
    got = {str(b.get("key")): b for b in (answer or {}).get("blueprints") or [] if isinstance(b, dict)}
    n = 0
    for b in bps:
        g = got.get(b["key"])
        if not g:
            continue
        for k in ("name", "focus", "why_it_wins"):
            if isinstance(g.get(k), str) and g[k].strip():
                b[k] = g[k].strip()[:300]; n += 1
        try:
            b["competitiveness"] = int(g.get("competitiveness")); n += 1
        except (TypeError, ValueError):
            pass
        pages = g.get("pages") if isinstance(g.get("pages"), list) else []
        for a, p in zip(b["activities"], pages):
            if not isinstance(p, dict):
                continue
            for k in ("title", "skill", "standard", "why_this_level"):
                if isinstance(p.get(k), str) and p[k].strip():
                    a[k] = p[k].strip()[:200]; n += 1
    return n