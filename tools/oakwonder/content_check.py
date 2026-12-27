"""Deterministic pre-grade & pre-render content validator (Step 3 gate).

  tools/ow content_check build/<slug>/content.json

Validates before spending LLM review or Vertex image credits:
1. Activity count matches activity_pages.
2. Every activity type is in packet.TYPES; flags banned 'maze' in new builds and warns on custom_svg.
3. Every activity carries skill, standard, and why_this_level.
4. Grade limits (grade.check_limits) and subject exclusivity (mqa.title_rule) pass.
5. No page repeats a product already in the catalogue, across every account (corpus.check).
6. Curriculum progression check for Math (5-phase ladder variety) and Science/Inquiry units.
6. Lists available shared/clipart/clean cache matches for the planned art items.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

from . import art as ART, grade as GR, mqa, packet as PK
from . import variety as VY
from . import curriculum as CU
from . import corpus as CO

# The list param each renderer needs, by its contract name. packet._params also accepts the
# synonyms the planner invents (groups for items, patterns for rows), so this only fires when
# the page really cannot be drawn.
NEEDS_LIST = {
    "count_and_circle": "items", "count_and_write": "items", "ten_frames": "items",
    "addition_pictures": "items", "subtraction_crossout": "items",
    "compare_quantities": "items", "bigger_smaller": "items", "order_by_size": "items",
    "category_sort": "items", "sequence_123": "rows", "missing_numbers": "rows",
    "pattern_ab": "rows", "shape_hunt": "rows", "trace_numbers": "numbers",
    "trace_words": "words", "trace_and_copy_words": "words", "word_search": "words",
    "match_same": "art", "dot_to_dot": "picture",
    "word_problem": "items", "rhyme": "rows", "blends_cvce": "items", "vowel_teams": "items",
}
from . import activities_extra as AX


THANKS_MAX = 100          # characters; the thank-you page wraps at 60 per line
THANKS_MAX_ERROR = 240


_STOP = {"the", "a", "an", "and", "of", "to", "in", "on", "it", "for", "with", "your", "my", "by", "at", "is"}


def _stem(w: str) -> str:
    if w.endswith("ing") and len(w) > 5:
        w = w[:-3]
    if w.endswith("e") and len(w) > 3:
        w = w[:-1]
    for suf in ("ies", "es", "s"):
        if w.endswith(suf) and len(w) > len(suf) + 2:
            return w[: -len(suf)] + ("y" if suf == "ies" else "")
    return w


def title_tokens(title, act: dict | None = None) -> frozenset:
    """Meaningful words of a page title: lower case, no stop words, singular. Numbers stay: Page 2 is not Page 3."""
    words = re.findall(r"[a-z]+|\d+", str(title or "").lower())
    return frozenset(_stem(w) for w in words if w not in _STOP and (len(w) > 1 or w.isdigit()))


def _same_title(a: frozenset, b: frozenset) -> bool:
    if not a or not b:
        return False
    return a == b or (min(len(a), len(b)) >= 2 and len(a & b) / len(a | b) >= 0.75)


def _as_params_dict(raw) -> dict:
    """Normalise list-shaped params (e.g. planner emitted a bare list) into a dict."""
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, list):
        return {"items": raw}
    return {}


def collect_arts(obj) -> list[str]:
    """Every picture name a page's params mention, at any depth (art, target_art, picture, others...)."""
    out: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("art", "target_art", "target", "picture", "name") and isinstance(v, str) and v.strip() and k != "name":
                out.append(v.strip())
            elif k in ("others", "arts") and isinstance(v, list):
                out += [x for x in v if isinstance(x, str) and x.strip()]
            else:
                out += collect_arts(v)
    elif isinstance(obj, list):
        for x in obj:
            out += collect_arts(x)
    return out


def _has_word(x) -> bool:
    """An entry names something (a picture, a word); a bare numeral does not make a page distinct."""
    if isinstance(x, str):
        return len(x.strip()) > 1 and not x.strip().isdigit()
    if isinstance(x, dict):
        return any(_has_word(v) for v in x.values())
    if isinstance(x, list):
        return any(_has_word(v) for v in x)
    return False


def item_signature(prm: dict) -> frozenset:
    """The entries a page asks about, as canonical strings (items, rows, words, pairs, sentences).
    Bare numerals are left out: two PreK pages that both trace 1 to 5 are not the same entries."""
    sig = set()
    for key in ("items", "rows", "words", "pairs", "sentences"):
        v = prm.get(key)
        if isinstance(v, list):
            for x in v:
                if _has_word(x):
                    sig.add(f"{key}:" + (x.strip().lower() if isinstance(x, str) else json.dumps(x, sort_keys=True, ensure_ascii=False)))
    return frozenset(sig)


def duplicate_items(prm: dict) -> list[str]:
    """Identical entries inside one items/rows list (the same question printed twice)."""
    dups = []
    for key in ("items", "rows", "pairs", "sentences"):
        v = prm.get(key)
        if isinstance(v, list) and len(v) > 1:
            seen = set()
            for x in v:
                sig = json.dumps(x, sort_keys=True, ensure_ascii=False) if not isinstance(x, str) else x.strip().lower()
                if sig in seen:
                    dups.append(f"{key}: {str(sig)[:50]}")
                seen.add(sig)
    return dups


def strict() -> bool:
    """Strict mode keeps every opinionated rule as a build-stopping error (the old behaviour).

    By default only objective problems stop a build: a page the renderer cannot draw, wrong colour
    keys, text that cannot fit, a wrong page count. Repeats, variety, catalogue overlap, grade-label
    opinions and title/subject claims are advice for the seller: they come back as warnings and are
    recorded in the build notes, and never stop the packet."""
    return os.environ.get("TPT_STRICT_CHECKS", "0") == "1"


SVG_BOX = (56.0, 178.0, 760.0, 994.0)          # the content area every renderer draws inside


def _svg_problems(p: dict) -> list[str]:
    """A custom_svg page is hand-written markup, so it gets the gates a renderer cannot skip.

    It was the one page type with no contract at all - 22 sold pages shipped through it, any of
    which could have left the content box, pointed at a file that is not on the machine, or
    carried an answer identical to the question.
    """
    import xml.etree.ElementTree as ET
    out: list[str] = []
    base, ans = p.get("base_svg"), p.get("answer_svg")
    if not (isinstance(base, str) and base.strip()):
        return ["custom_svg needs params.base_svg (the student page)"]
    if not (isinstance(ans, str) and ans.strip()):
        return ["custom_svg needs params.answer_svg (the key overlay)"]
    if " ".join(ans.split()) == " ".join(base.split()):
        out.append("custom_svg answer_svg is identical to base_svg - the key would print no answers")
    for name, svg in (("base_svg", base), ("answer_svg", ans)):
        low = svg.lower()
        if "<script" in low or "javascript:" in low:
            out.append(f"{name} carries script; a printed page never executes anything")
        if re.search(r"(href|src)\s*=\s*['\"]\s*(https?:|file:)", low):
            out.append(f"{name} points at an external file; every picture must come from the packet's art folder")
        try:
            root = ET.fromstring(f"<svg xmlns='http://www.w3.org/2000/svg'>{svg}</svg>")
        except ET.ParseError as e:
            out.append(f"{name} is not well-formed SVG markup ({e})")
            continue
        x0, y0, x1, y1 = SVG_BOX
        stray = []
        for el in root.iter():
            tag = str(el.tag).split("}")[-1]
            for attr, lo, hi in (("x", x0, x1), ("x1", x0, x1), ("x2", x0, x1), ("cx", x0, x1),
                                 ("y", y0, y1), ("y1", y0, y1), ("y2", y0, y1), ("cy", y0, y1)):
                v = (el.get(attr) or "").strip()
                if v and re.fullmatch(r"-?\d+(?:\.\d+)?", v):
                    n = float(v)
                    if not (lo - 6 <= n <= hi + 6):
                        stray.append(f"<{tag} {attr}={v}>")
                        break
            if len(stray) >= 3:
                break
        if stray:
            out.append(f"{name} draws outside the content area {tuple(int(v) for v in SVG_BOX)}: "
                       f"{', '.join(stray)}")
    return out


ART_PARAM_KEYS = ("art", "target_art", "start_art", "end_art", "left_art", "right_art",
                  "ref_art", "art_a", "art_b", "picture")


def _art_refs(acts) -> dict[str, set[int]]:
    """Every picture name the pages ask for, and which activity asks for it."""
    refs: dict[str, set[int]] = {}

    def walk(node, i):
        if isinstance(node, dict):
            for k, v in node.items():
                if k in ART_PARAM_KEYS and isinstance(v, str) and v.strip():
                    refs.setdefault(v.strip(), set()).add(i)
                else:
                    walk(v, i)
        elif isinstance(node, list):
            for v in node:
                walk(v, i)

    for i, a in enumerate(acts, 1):
        walk(a.get("params") or {}, i)
    return refs


def _art_known(build_dir: Path) -> set[str]:
    """Names that will resolve at render time: the plan, the build's art, and shared clipart."""
    known = set(ART.available_clipart())
    for sub in ("art/clean", "art/raw"):
        d = build_dir / sub
        if d.is_dir():
            known |= {q.stem for q in d.glob("*.png")}
    ap = build_dir / "art_plan.json"
    if ap.is_file():
        try:
            known |= {str(i.get("name")) for i in (json.loads(ap.read_text()).get("items") or []) if i.get("name")}
        except (OSError, ValueError):
            pass
    return known


def k_story_errors(acts):
    from .multisection import sentences_of
    seen, errors = {}, []
    for i, a in enumerate(acts, 1):
        if a.get('type') not in ('reading_comprehension', 'story_retell'):
            continue
        p = _as_params_dict(a.get('params'))
        text = p.get('passage') or p.get('lines') or p.get('story') or []
        lines = sentences_of(text) if isinstance(text,str) or (isinstance(text,list) and all(isinstance(s,str) for s in text)) else []
        if not 3 <= len(lines) <= 4 or len(set(lines)) != len(lines) or any(len(s.split())>10 for s in lines):
            errors.append(f'activity p{i}: give a K story 3-4 distinct sentences of at most 10 words each')
            continue
        key = ' '.join(' '.join(lines).lower().split())
        if key in seen:
            errors.append(f'activity p{i}: story repeats p{seen[key]}; write a different passage')
        seen[key] = i
    return errors


def check_content(content_path: Path, allow_maze: bool = False, allow_custom_svg: bool = True) -> dict:
    p = Path(content_path)
    C = json.loads(p.read_text(encoding="utf-8"))
    acts = C.get("activities") or []
    want = int(C.get("activity_pages") or len(acts) or 20)
    errors: list[str] = []
    warnings: list[str] = []
    soft: list[str] = []          # advice: an error in strict mode, a warning otherwise

    if len(acts) != want:
        errors.append(f"content has {len(acts)} activities but activity_pages={want}")

    # Two pages that are the same page twice are padding: a buyer sees it, and it is the reason
    # b266cd89 shipped two "Count the Penguins" pages that every gate had passed.
    seen_titles: dict[str, int] = {}
    seen_pairs: dict[tuple[str, str], int] = {}
    seen_sigs: list[tuple[int, str, frozenset]] = []
    seen_loose: list[tuple[int, frozenset, str]] = []
    dup_warnings: list[str] = []
    for i, a in enumerate(acts, 1):
        title_key = " ".join(str(a.get("title") or "").lower().split())
        exact = bool(title_key) and title_key in seen_titles
        if title_key:
            if exact:
                soft.append(f"activity #{i} '{a.get('title')}' repeats the title of activity "
                              f"#{seen_titles[title_key]} - give each page its own title")
            else:
                seen_titles[title_key] = i
        # A title with one word changed ("Count the Penguins" / "Count the Penguin Friends") is the
        # same page twice to a buyer. Compare titles by their meaningful words.
        toks = title_tokens(a.get("title"), a)
        if len(toks) >= 2:
            hit = None if exact else next((j for j, t0, ty0 in seen_loose
                                           if ty0 == str(a.get("type") or "") and _same_title(toks, t0)), None)
            if hit:
                soft.append(f"activity #{i} '{a.get('title')}' is nearly the same title as activity "
                              f"#{hit} - name what this page does differently")
            seen_loose.append((i, toks, str(a.get("type") or "")))
        prm = _as_params_dict(a.get("params"))
        art_key = str(prm.get("art") or prm.get("target_art") or "")
        if art_key:
            pair = (str(a.get("type") or ""), art_key)
            if pair in seen_pairs:
                soft.append(f"activity #{i} '{a.get('title')}' is {pair[0]} on '{art_key}' again "
                              f"(activity #{seen_pairs[pair]} already does that) - change the picture or the page type")
            else:
                seen_pairs[pair] = i
        # The same mechanic can hide inside params.items / rows / words: two pages of one type whose
        # entries are (nearly) the same entries are one page twice, whatever the top-level art says.
        t_ = str(a.get("type") or "")
        isig = item_signature(prm)
        if isig:
            for j, t0, s0 in seen_sigs:
                if t0 == t_ and len(isig) >= 2 and len(s0) >= 2 and len(isig & s0) / len(isig | s0) >= 0.8:
                    soft.append(f"activity #{i} '{a.get('title')}' is {t_} with the same entries as activity "
                                  f"#{j} - change what the child is asked, or the page type")
                    break
            seen_sigs.append((i, t_, isig))
        elif prm and collect_arts(prm):
            whole = frozenset([json.dumps(prm, sort_keys=True, ensure_ascii=False)])
            for j, t0, s0 in seen_sigs:
                if t0 == t_ and whole == s0:
                    soft.append(f"activity #{i} '{a.get('title')}' is exactly activity #{j} again ({t_}, same params)")
                    break
            seen_sigs.append((i, t_, whole))
        dup_items = duplicate_items(prm)
        if dup_items:
            dup_warnings.append(f"activity #{i} '{a.get('title')}' lists the same item more than once "
                                f"({dup_items[0]})")

    warnings.extend(dup_warnings)
    is_rebuild = bool(C.get("rebuild_of"))
    legacy = GR.is_legacy(p.parent)
    if not legacy and not is_rebuild and GR._grade_key(C)=='k':
        errors.extend(k_story_errors(acts))

    # Free text printed on the fixed pages (thank-you page) has a length budget. The packet
    # renderer wraps it, and heal.normalize_content shortens it on every write, so a long line is
    # only a warning here; one beyond any sane length is an error the planner must fix.
    _tl = str(C.get("thanks_line") or "")
    if len(_tl) > THANKS_MAX_ERROR:
        errors.append(f"thanks_line is {len(_tl)} characters; keep it to one short sentence (max {THANKS_MAX})")
    elif len(_tl) > THANKS_MAX:
        warnings.append(f"thanks_line is {len(_tl)} characters (max {THANKS_MAX}); it will be shortened")

    custom_count = 0
    for i, a in enumerate(acts, 1):
        t = a.get("type") or ""
        title = a.get("title") or f"Activity {i}"
        prm = _as_params_dict(a.get("params"))
        if t not in PK.TYPES:
            errors.append(f"activity p{i} '{title}': unknown type '{t}' (must be in packet.TYPES)")
        if t == "maze" and not (allow_maze or is_rebuild or legacy):
            # A bare maze is fine-motor busy work with no standard to cite; the same page with the
            # counting sequence along its corridor is counting/skip-counting practice. Same renderer,
            # same walls - params.path is what makes it a lesson.
            path = prm.get("path")
            ok = isinstance(path, dict) and str(path.get("step", 1)).isdigit() and int(path.get("step", 1)) >= 1
            if not ok:
                errors.append(f"activity #{i} '{title}': maze needs params.path "
                              f'{{"from": 1, "step": 1}} so the corridor counts (PreK/K: step 1, 1st: '
                              f"step 2 or 5, 2nd: step 5, 10 or 100); a bare maze has no standard")
        if t in AX.TYPES:
            # the Nov 2026 types check their own params (a beginning-sound row with no matching picture,
            # a graph with a tie for "most", coins over a dollar) - catch it here, not mid-render
            try:
                AX.TYPES[t](None, _as_params_dict(a.get("params")))
            except (ValueError, KeyError, TypeError, AttributeError) as e:
                errors.append(f"activity p{i} '{title}': {e}")
        if t == "custom_svg":
            custom_count += 1
            if not allow_custom_svg and not is_rebuild and not legacy:
                errors.append(f"activity p{i} '{title}': uses custom_svg; use one of the {len(PK.TYPES)-2} built-in types instead")
            for msg in _svg_problems(prm):
                errors.append(f"activity #{i} '{title}': {msg}")
        prm = _as_params_dict(a.get("params"))
        need = NEEDS_LIST.get(t)
        if need is not None and not legacy and not is_rebuild and not PK._params(prm, need):
            # A page the renderer cannot read is a KeyError 20 minutes into the build; say it
            # here, in the words of the contract, while the repair can still act on it.
            errors.append(f"activity #{i} '{title}': {t} needs params.{need} (non-empty); "
                          f"found params keys {sorted(prm)}")
        if t == "color_by_code":
            from . import colorsense as CS
            code = prm.get("code") or {}
            for msg in CS.check(prm.get("art", ""), code, prm.get("regions") or []):
                # "unused"/"no regions" are hints: the renderer re-derives regions from the picture
                # and gives every colour one, so those two never make a page impossible.
                hint = "not used by any region" in msg or "no numbered regions" in msg
                (warnings if hint else errors).append(f"activity #{i} '{title}': {msg}")
            seen: dict[str, str] = {}
            for ck in sorted(map(str, code)):
                e = code.get(ck) or code.get(int(ck) if ck.isdigit() else ck)
                word = str(e[0]) if isinstance(e, (list, tuple)) and e else str(e)
                hx = (PK.CODE_COLORS.get(word.lower())
                      or (str(e[1]) if isinstance(e, (list, tuple)) and len(e) > 1 else word)).upper()
                if hx in seen:
                    errors.append(f"activity #{i} '{title}': colours {seen[hx]} and {ck} print the same "
                                  f"swatch ({hx}); the legend needs {len(code)} colours a child can tell apart")
                seen[hx] = ck
            # Colour-by-number only works on an outline: ink that is already black cannot take a
            # colour, so a filled illustration ships a black page with an impossible key.
            art = p.parent / "art/clean" / f"{prm.get('art', '')}.png"
            if art.is_file():
                from . import lineart as LA
                share = LA.ink_share(art)
                if share > LA.FILLED_LIMIT:
                    errors.append(f"activity #{i} '{title}': '{prm.get('art')}' is a filled picture "
                                  f"({int(100 * share)}% ink), not a colouring outline - a colour key "
                                  f"can only colour white regions; choose an outline picture or another page type")
                # Judge the page that will print. Seeds are a hint (assign_codes rebalances them),
                # so the question is not "did the planner number the regions" but "does every colour
                # of the key reach paper" - b266cd89 p15 shipped a legend entry with no region.
                try:
                    L = PK.cbc_layout(PK.Art(art.parent), prm)
                except Exception as exc:  # noqa: BLE001 - say it in the build's words, before art is paid
                    errors.append(f"activity #{i} '{title}': the colour page cannot be laid out ({exc})")
                else:
                    printed = {str(lb["code"]) for lb in L["labels"]}
                    if L["labels"] and len(L["labels"]) < 2 * len(code):
                        # One numeral per colour is a legend, not practice: the K reviewer asked for
                        # repeated numeral matching (january-math-activities-kindergarten-k p8).
                        errors.append(f"activity #{i} '{title}': the picture offers {len(L['labels'])} numbered "
                                      f"regions for {len(code)} colours - a colour page needs at least two "
                                      f"regions per colour, so pick a picture with more regions")
                    dead = sorted(set(map(str, code)) - printed)
                    if dead:
                        errors.append(f"activity #{i} '{title}': colour(s) {dead} are in the key but land on "
                                      f"no region - the picture has {len(L['comps'])} colouring regions for "
                                      f"{len(code)} colours; use fewer colours or a picture with more regions")
        if t == "compare_quantities":
            # "Circle the group with more" has no answer when both groups hold the same number
            # (the K reviewer caught 6 vs 6 on january-math-activities-kindergarten-k p10).
            instr = str(a.get("instr") or "")
            if "=" not in instr and not re.search(r"\b(symbol|compare with)\b", instr, re.I):
                for j, it in enumerate(prm.get("items") or [], 1):
                    try:
                        l, rr = int(it.get("left_count")), int(it.get("right_count"))
                    except (TypeError, ValueError, AttributeError):
                        continue
                    if l == rr:
                        errors.append(f"activity #{i} '{title}': row {j} has {l} on both sides - equal groups "
                                      f"cannot answer \"circle the group with more\"; make them unequal or ask "
                                      f"the child to write <, > or =")
        if t == "sequence_123" and not (isinstance(prm.get("rows"), list) and prm["rows"]):
            errors.append(f"activity p{i} '{title}': sequence_123 needs params.rows (the renderer cannot draw it)")
        if t == "read_and_match":
            raw = prm.get("items") or prm.get("sentences") or prm.get("pairs") or []
            sents = [((x.get("sentence") or x.get("text") or "") if isinstance(x, dict) else str(x)) for x in raw]
            for s in sents:
                if len(" ".join(str(s).split())) > 90:
                    errors.append(f"activity p{i} '{title}': a {len(s)}-character sentence will not fit its box (max 90); shorten it")

    known_art = _art_known(p.parent)
    for name, ids in sorted(_art_refs(acts).items()):
        if name in known_art or any(c in known_art for c in ART._canonical_candidates(name)):
            continue
        errors.append(f"activity #{min(ids)}: art '{name}' is not in art_plan.json, art/clean, art/raw or "
                      f"shared clipart - the renderer would refuse this page after the art was paid for")

    if custom_count > 0:
        warnings.append(f"{custom_count}/{len(acts)} activities use custom_svg (prefer built-in packet.TYPES to avoid layout/key drift)")

    if not legacy:
        for miss in GR.missing_fields(C):
            soft.append(f"activity #{miss['i']} '{miss['title']}' missing {', '.join(miss['missing'])}")
        for lim in GR.check_limits(C):
            soft.append(lim)
        # band rules the reviewer enforced on every run: errors for a new packet, warnings for a
        # rebuild (a few sold packets predate them and must stay repairable)
        for band in GR.check_bands(C, C.get("meta")):
            (warnings if is_rebuild else soft).append(band)
        for rep in GR.check_reps(C, C.get("meta")):
            soft.append(rep)
        # Layout preflight: geometry and params a renderer would refuse. Caught here so the page
        # is repaired before any art is paid for, with the page named in the error.
        try:
            errors.extend(PK.preflight(C))
        except Exception as exc:  # noqa: BLE001 - a preflight crash must not mask the real errors
            warnings.append(f"preflight could not run: {exc}")

    # Activity variety (see variety.py): a packet can pass every check above and
    # still be a copy of the last one. Peers come from the corpus on disk.
    variety_res = {}
    if not legacy:
        variety_res = VY.audit_path(p.parent, C)
        if is_rebuild:
            variety_res["warnings"] = list(variety_res.get("warnings") or []) + [
                "variety gate informational for rebuilds: a rebuild keeps the original activity set"]
            # Keep the findings visible in the report, but do not append them to
            # `errors`: a rebuild must not be blocked by a variety rule that its
            # already-sold activity set cannot satisfy.
            variety_res["informational_errors"] = variety_res.get("errors") or []
            variety_res["errors"] = []
            variety_res["ok"] = True
        soft.extend(variety_res.get("errors") or [])
        warnings.extend(variety_res.get("warnings") or [])

    # Curriculum coverage (see curriculum.py): variety proves the pages are different from each
    # other; this proves they teach something in particular, at the right grade, with the right
    # renderer. A packet with no curriculum stream is math-and-literacy in name only.
    curriculum_res = {}
    try:
        curriculum_res = CU.audit_path(p.parent, C)
    except Exception as e:
        warnings.append(f"curriculum check skipped: {e}")
    errors.extend(curriculum_res.get("errors") or [])
    soft.extend(curriculum_res.get("advice") or [])
    warnings.extend(curriculum_res.get("warnings") or [])

    # Catalogue repeats (see corpus.py): variety.py compares against ONE workspace; this compares the
    # packet with every product the studio and its sellers have made for an overlapping grade.
    corpus_res = {}
    try:
        corpus_res = CO.check(C, p.parent)
    except Exception as e:                       # the catalogue is advisory if it cannot be read
        warnings.append(f"catalogue repeat check skipped: {e}")
    soft.extend(corpus_res.get("errors") or [])
    warnings.extend(corpus_res.get("warnings") or [])

    for tr in mqa.title_rule(C, [C.get("title", ""), C.get("term", "")]):
        soft.append(tr)

    # Pedagogical progression hints (Math 5-phase ladder / Science inquiry)
    primary = (C.get("title", "") + " " + C.get("term", "")).lower()
    used_types = {a.get("type") for a in acts}
    if mqa.re.search(mqa.MATH_WORDS_RX, primary) and not mqa.re.search(mqa.ELA_WORDS_RX, primary):
        math_builtins = used_types & set(mqa.MATH_TYPES)
        if len(acts) >= 8 and len(math_builtins) < 3:
            warnings.append(f"Math packet uses only {len(math_builtins)} built-in math mechanics ({sorted(math_builtins)}); "
                            f"use the 5-Phase Mastery Ladder (ten_frames, addition_pictures, subtraction_crossout, number_line_jumps, number_bonds, compare_quantities)")

    if any(w in primary for w in ("life cycle", "plant", "science", "habitat")):
        if not (used_types & {"sequence_123", "category_sort", "label_picture", "reading_comprehension"}):
            warnings.append("Science/Life-Cycle unit should include sequence_123 (growth stages), category_sort (needs vs non-needs), and label_picture")

    # Clipart cache preview
    art_plan_path = p.parent / "art_plan.json"
    cache_hits = []
    if art_plan_path.is_file():
        try:
            ap = json.loads(art_plan_path.read_text(encoding="utf-8"))
            for it in ap.get("items") or []:
                hit = ART._find_cached_clipart(it.get("name", ""), it.get("subject", ""))
                if hit:
                    cache_hits.append(it.get("name", ""))
        except Exception:
            pass

    (errors if strict() else warnings).extend(soft)
    return {
        "ok": len(errors) == 0,
        "advice": list(soft),
        "activities": len(acts),
        "custom_svg_count": custom_count,
        "errors": errors,
        "warnings": warnings,
        "cached_clipart_matches": cache_hits,
        "available_shared_clipart_count": len(ART.available_clipart()),
        "variety": variety_res,
        "curriculum": curriculum_res,
        "catalogue_repeats": corpus_res.get("repeats") or [],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="tools/ow content_check")
    ap.add_argument("content", help="build/<slug>/content.json or build/<slug>")
    ap.add_argument("--allow-maze", action="store_true")
    ap.add_argument("--forbid-custom-svg", action="store_true")
    a = ap.parse_args(argv)
    p = Path(a.content)
    if p.is_dir():
        p = p / "content.json"
    res = check_content(p, allow_maze=a.allow_maze, allow_custom_svg=not a.forbid_custom_svg)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
