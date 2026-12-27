"""The five marketing assets, derived from the packet - no agent, no hand-written spec.

  tools/ow thumbs build/<slug>                 # render + check (uses the spec's pack)
  tools/ow thumbs build/<slug> --check         # print the derived spec, write nothing
  tools/ow thumbs build/<slug> --pack autumn   # pick a scene pack
  tools/ow thumbs build/<slug> --render        # render only, skip QA

Everything the thumbnails say comes from content.json + meta.json (TOC/KEYMAP) + the packet's own
page renders, so a wrong page, a wrong page count or a title that does not match the contents is
impossible by construction. The desk photos come from the scene bank: a vetted pack, not five new
image calls per build.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import scenebank as SB
from . import brand_profile as BP, pageprint
from .common import ROOT

ASSETS = ("cover", "thumb-1", "thumb-2", "thumb-3", "thumb-4")
# one bank slot per asset: a cover needs a single sheet, the thumbnails show two.
# SLOT choice is a QA constraint, not decoration: marketing_coral overrides each asset's
# hand_side from the chosen scene's meta ("the photo owns its pose"), so the scene alone
# decides where the hand lands. thumb-4 shows a colour_by_code page, whose numeral key
# runs across BOTH sheets - the old two-d scene rested its hand on the right sheet's
# lower rows, straight over those answers, and vision failed the thumbnail four builds
# running while hand_side=none was silently ignored. two-a's hand rests on the LEFT sheet.
SLOT_FOR = {"cover": "hero", "thumb-1": "two-d", "thumb-2": "two-b", "thumb-3": "two-c", "thumb-4": "two-a"}
BUSY_CHECKS = ("pages sit inside their sheets", "page reads as white paper (not shadowed)",
               "child's hand present (brand hand on)", "pages fully in frame (not cut by edge or band)")


def MV_use_v10() -> bool:
    from . import marketing_v10 as MV
    return MV.use_v10()


def _page(pages: dict, n) -> str:
    return pages[int(n)]


GENERIC = ("activities", "activity", "packet", "set", "pack", "unit", "bundle", "worksheets", "printables")


def _theme(C: dict, meta: dict) -> str:
    """A short theme for the title: the order's term, filler words dropped, at most two words."""
    raw = (C.get("term") or C.get("theme") or "").split("/")[0].split(",")[0].strip()
    words = [w for w in raw.split() if w.lower() not in
             ("and", "the", "a", "of", "no", "prep", "preschool", "prek", "pre-k", "kindergarten")]
    while len(words) > 1 and words[-1].lower() in GENERIC: words.pop()
    return " ".join(words[:3]).upper() or meta["slug"].split("-")[0].upper()


def _phrase(theme: str) -> str:
    """Theme + "ACTIVITIES", with the word appearing exactly once.

    An order term like "thanksgiving activities preschool" makes _theme return
    "THANKSGIVING ACTIVITIES"; the asset strings then appended ACTIVITIES again,
    rendering the cover as "THANKSGIVING ACTIVITIES|ACTIVITIES" and the pill as
    "12 THANKSGIVING ACTIVITIES ACTIVITIES + ANSWER KEYS". A term with the word in the
    middle (gratitude activities sel) slipped past the ends-with check and produced
    "GRATITUDE ACTIVITIES SEL ACTIVITIES". Drop every copy, then add one at the end.
    """
    t = " ".join(w for w in (theme or "").split() if w.lower() not in ("activities", "activity"))
    return (t + " ACTIVITIES").strip()


def _ends_with_activity(s: str) -> bool:
    return s.upper().rstrip().endswith(("ACTIVITIES", "ACTIVITY"))


def _cover_title(theme: str) -> str:
    """"THANKSGIVING|ACTIVITIES" - two lines, never repeating the word."""
    phrase = _phrase(theme)
    words = phrase.split()
    if len(words) > 1 and _ends_with_activity(words[-1]):
        return " ".join(words[:-1]).upper() + "|" + words[-1].upper()
    return phrase.upper()


_TYPE_SKILL_LABELS = {
    "picture_graph": "PICTURE GRAPHS",
    "number_bonds": "NUMBER BONDS",
    "compare_quantities": "COMPARING",
    "addition_pictures": "ADDITION",
    "subtraction_pictures": "SUBTRACTION",
    "ten_frames": "TEN FRAMES",
    "missing_numbers": "NUMBER ORDER",
    "count_and_write": "COUNTING",
    "count_and_circle": "COUNTING",
    "count_and_graph": "GRAPHING",
    "shape_hunt": "SHAPES",
    "pattern_ab": "PATTERNS",
    "pattern_complete": "PATTERNS",
    "dot_to_dot": "NUMBER ORDER",
    "size_order": "MEASUREMENT",
    "place_value": "PLACE VALUE",
    "skip_counting": "SKIP COUNTING",
    "time_clock": "TELLING TIME",
    "money_coins": "COINS & MONEY",
    "fractions": "FRACTIONS",
    "word_problems": "WORD PROBLEMS",
    "rhyming": "RHYMING",
    "syllables": "SYLLABLES",
    "beginning_sounds": "BEGINNING SOUNDS",
    "ending_sounds": "ENDING SOUNDS",
    "letter_match": "LETTER MATCH",
    "alphabet_order": "ABC ORDER",
    "vocabulary": "VOCABULARY",
    "sequencing": "SEQUENCING",
    "sequence_123": "SEQUENCING",
    "sentence_scramble": "SENTENCE BUILDING",
    "fill_blank": "VOCABULARY",
    "match_pairs": "MATCHING",
    "sort_categories": "SORTING",
    "find_difference": "VISUAL SKILLS",
    "i_spy": "I SPY COUNTING",
}


def _skills(acts: list[dict], content: dict | None = None) -> str:
    """Punchy, concrete 3-4 skill list for thumb-4 ('SKILLS INSIDE').

    Extracts distinct classroom skills from the packet's actual activities and
    filters out any label that would violate mqa.title_rule, so the strip is
    always specific, teacher-friendly, and 100% truthful (never a single weak
    word like 'NUMBERS').
    """
    from . import mqa                      # local: mqa imports this module's siblings
    c_obj = content if isinstance(content, dict) else {"activities": acts}
    counts: dict[str, int] = {}
    order: list[str] = []
    for a in acts:
        atype = str(a.get("type") or "").strip().lower()
        lbl = _TYPE_SKILL_LABELS.get(atype)
        if not lbl:
            raw_sk = str(a.get("skill") or "").strip()
            if raw_sk and len(raw_sk.split()) <= 3:
                lbl = raw_sk.upper()
        if not lbl:
            continue
        if lbl not in counts:
            order.append(lbl)
        counts[lbl] = counts.get(lbl, 0) + 1

    safe: list[str] = []
    for lbl in order:
        if mqa.title_rule(c_obj, [lbl]):
            continue
        if lbl not in safe:
            safe.append(lbl)
        if len(safe) >= 4:
            break

    if len(safe) >= 2:
        return " • ".join(safe[:4])

    n = max(1, len(acts))
    def backed(f) -> bool:
        return sum(1 for a in acts if f(a)) / n >= 0.5
    for cond, w in (
        (backed(mqa._is_math), "MATH PRACTICE"),
        (backed(mqa._is_ela), "LITERACY PRACTICE"),
        (backed(mqa._is_reading_comp), "READING"),
        (backed(mqa._is_writing), "WRITING"),
    ):
        if cond and w not in safe and not mqa.title_rule(c_obj, [w]):
            safe.append(w)
    if len(safe) >= 2:
        return " • ".join(safe[:4])
    return "NO PREP PRACTICE • CENTERS • MORNING WORK • HOMEWORK"

def derive(build: Path, pack: str | None = None) -> dict:
    """The marketing spec for this packet, straight from its own data."""
    b = Path(build)
    C = json.loads((b / "content.json").read_text(encoding="utf-8"))
    meta = json.loads((b / "meta.json").read_text(encoding="utf-8"))
    acts = C.get("activities") or []
    if not acts: raise SystemExit("content.json has no activities")
    toc = [int(p) for p, *_ in meta["TOC"]]
    keymap = {int(k): int(v) for k, v in meta["KEYMAP"].items()}
    n_act = meta.get("activities") or len(acts)
    grade = (C.get("grade") or (C.get("grades") or ["KINDERGARTEN"])[0]).upper()
    theme = _theme(C, meta)
    files = {p: f"hi/p-{p:02d}.png" for p in range(1, int(meta.get("NP") or 0) + 1)}
    missing = [p for p in files if not (b / files[p]).is_file()]
    if missing: raise SystemExit("missing page renders for pages %s" % missing[:5])

    used: dict[int, int] = {}

    def pick(cands, n=1):
        """n pages for one asset: these candidates first, then any unused page, then the least
        used one (a tiny packet cannot fill nine distinct slots, and one asset never shows a
        page twice)."""
        out = []

        def take1(c):
            if c in files and c not in out:
                out.append(c); used[c] = used.get(c, 0) + 1

        for c in cands:
            if len(out) >= n: break
            if c in files and used.get(c, 0) == 0: take1(c)
        for c in pool:
            if len(out) >= n: break
            if used.get(c, 0) == 0: take1(c)
        for c in sorted(pool, key=lambda x: used.get(x, 0)):
            if len(out) >= n: break
            take1(c)
        return [files[c] for c in out]

    cover_p = toc[0]
    rest = [p for p in toc if p != cover_p]
    colour = [p for p, a in zip(toc, acts) if a.get("type") == "color_by_code"]
    literacy = [p for p, a in zip(toc, acts) if (a.get("kind") or "") in ("literacy", "writing", "reading", "comprehension", "phonics", "ela")]
    pool = rest + [p for p in keymap.values()] + [2] + toc

    brand = BP.active()
    natural_desk = pageprint.aracraft_desk(brand.get("signature"), brand.get("store_name"))
    if natural_desk and rest:
        alternates = [p for p in rest if not colour or p != colour[0]] or rest
        cover = pick([cover_p, alternates[min(3, len(alternates) - 1)]], 2)
    else:
        cover = pick([cover_p])
    # thumb-4 is a COLOURED SAMPLE, so its first page must BE the colour_by_code page. Claim it
    # before the free picks: `pick()` skips a candidate another asset already used, so asking for
    # it late silently handed thumb-4 the next free page and it stopped showing colour at all
    # (test_scenebank caught the drift). Allocating it first also keeps that numeral key off
    # every other asset, which matters because it runs across both sheets.
    t4_colour = pick([colour[0]]) if colour else []
    n_keys = len(keymap)
    key_bit = " + ANSWER KEYS" if n_keys else ""
    keyed_acts = [p for p in toc if p in keymap]
    if n_keys == n_act:
        act3 = rest[-1] if rest else cover_p
        t3 = pick([act3, keymap.get(act3, 0)], 2)
        t3_title, t3_sub = "ANSWER KEYS", "FULL ANSWER KEYS INCLUDED • EASY GRADING & SELF-CHECK"
    elif n_keys:
        act3 = keyed_acts[-1]
        t3 = pick([act3, keymap[act3]], 2)
        t3_title, t3_sub = "ANSWER KEYS", f"{n_keys} ANSWER KEYS INCLUDED • EASY GRADING & SELF-CHECK"
    else:
        act3 = rest[-1] if rest else cover_p
        t3 = pick([act3], 2)
        t3_title, t3_sub = "PRACTICE PAGES", "NO PREP • JUST PRINT & GO! • READY TO USE"
    t1 = pick([2, rest[-2] if len(rest) > 1 else (rest[0] if rest else cover_p)], 2)
    mid = rest[max(0, len(rest) // 2 - 1):] + rest
    t2 = pick(mid, 2)
    t4 = t4_colour + pick(([literacy[-1]] if literacy else []) + rest, 2 - len(t4_colour))

    cover_sub = ("NO PREP • JUST PRINT & GO! • ANSWER KEYS INCLUDED" if n_keys
                 else "NO PREP • JUST PRINT & GO! • CENTERS & MORNING WORK")
    t1_sub = (f"{n_act} NO-PREP PRINTABLES • FULL ANSWER KEYS INCLUDED" if n_keys
              else f"{n_act} PRINT & GO! ACTIVITIES • READY TO USE")
    t2_sub = "CENTERS • MORNING WORK • EARLY FINISHERS • SUB PLANS"

    assets = [
        {"name": "cover", "title": _cover_title(theme),
         "sub": cover_sub,
         "scene": f"@bank/{SLOT_FOR['cover']}", "pages": cover},
        {"name": "thumb-1", "title": "WHAT'S INCLUDED", "sub": t1_sub,
         "scene": f"@bank/{SLOT_FOR['thumb-1']}", "pages": t1},
        {"name": "thumb-2", "title": "LOOK INSIDE", "sub": t2_sub,
         "scene": f"@bank/{SLOT_FOR['thumb-2']}", "pages": t2},
        {"name": "thumb-3", "title": t3_title, "sub": t3_sub,
         "scene": f"@bank/{SLOT_FOR['thumb-3']}", "pages": t3},
        {"name": "thumb-4", "title": "SKILLS INSIDE", "sub": _skills(acts, C),
         "scene": f"@bank/{SLOT_FOR['thumb-4']}", "pages": t4},
    ]
    for a in assets:                    # the scene's own pose decides where the hand mask looks
        if natural_desk:
            a["scene"] = "@bank/desk-empty/hero"
            continue
        m = SB.slot_meta(pack, a["scene"].split("/")[-1]) or {}
        if m.get("hand_side"): a["hand_side"] = m["hand_side"]
    return {
        "_acts": len(acts),
        "grade_label": grade,
        "pages": int(meta.get("NP") or len(files)),
        "pack": pack or C.get("scene_pack") or None,
        "out_dir": "marketing",
        "assets": assets,
    }


def validate(spec: dict, build: Path) -> list[str]:
    """Problems a render or its QA would hit, found before any pixel is drawn."""
    bad = []
    pack = spec.get("pack")
    for a in spec["assets"]:
        if a["scene"].startswith("@bank/"):
            try: SB.resolve(a["scene"], pack)
            except Exception as e: bad.append(f"{a['name']}: {e}")
        if not a.get("pages"): bad.append(f"{a['name']}: no pages")
        for p in a.get("pages", []):
            if not (Path(build) / p).is_file(): bad.append(f"{a['name']}: {p} does not exist")
        if not a.get("title"): bad.append(f"{a['name']}: no title")
    lists = [tuple(a.get("pages", [])) for a in spec["assets"]]
    same = sorted({x for x in lists if lists.count(x) > 1})
    if same: bad.append("two assets show the same pages: %s" % ", ".join(str(x) for x in same))
    flat = [p for a in spec["assets"] for p in a.get("pages", [])]
    dupes = sorted({p for p in flat if flat.count(p) > 1})
    if dupes and (spec.get("_acts") or 0) >= 8:
        bad.append("page(s) shown twice across the set: %s" % ", ".join(dupes))
    if pack:
        bad += [f"pack {pack}: {x}" for x in SB.verify(pack)]
    return bad


def main():
    ap = argparse.ArgumentParser(prog="tools/ow thumbs")
    ap.add_argument("build"); ap.add_argument("--pack"); ap.add_argument("--check", action="store_true")
    ap.add_argument("--render", action="store_true"); ap.add_argument("--retries", type=int, default=1)
    ap.add_argument("--spec", help="write the spec here instead of build/<slug>/marketing-coral.json")
    ap.add_argument("--out", help="render into this folder (default: build/<slug>/marketing)")
    ap.add_argument("--style", choices=("v10", "coral", "bold"), default=os.environ.get("OAK_COVER_STYLE", "v10"),
                    help="v10 (DEFAULT: the studio's locked Canva v10 set - cover + 4 thumbnails on honey wood, hand photo, Chewy/#FF4316), "
                         "coral (the old scene-bank set; also what other stores' brands render), or bold (coral band, lime pill, 3 flat pages on oak; writes build/<slug>/marketing-bold/, never touches marketing/)")
    a = ap.parse_args()
    b = Path(a.build)
    if a.style == "v10" and not MV_use_v10():
        a.style = "coral"            # another store's brand keeps its own look; v10 is Oak & Wonder Studio's
    if a.style == "v10":
        from . import marketing_v10 as MV, mqa
        pack = a.pack or json.loads((b / "content.json").read_text(encoding="utf-8")).get("scene_pack") or "neutral"
        spec = derive(b, pack)
        spec_path = Path(a.spec) if a.spec else b / "marketing-coral.json"
        spec_path.write_text(json.dumps(spec, indent=1, ensure_ascii=False), encoding="utf-8")
        if a.check:
            print(json.dumps(spec, indent=1, ensure_ascii=False)); return 0
        MV.render(spec_path, a.out)
        if a.render: return 0
        rep = mqa.run(b)
        print(mqa.summary(rep))
        failing = [x for x in rep["assets"] if not x["auto_ok"]]
        if failing: print("left for review: %s" % ", ".join(x["asset"] for x in failing)); return 3
        return 0
    if a.style == "bold":
        from . import marketing_bold as MB
        for p in MB.render(b, a.out): print("wrote", p)
        return 0
    pack = a.pack or json.loads((b / "content.json").read_text(encoding="utf-8")).get("scene_pack") \
        or ("neutral" if SB.get("neutral", "hero") else None)
    if not pack:
        raise SystemExit("no scene pack: pass --pack <name>, or create one with tools/ow bank "
                         "(packs: %s)" % (", ".join(x["pack"] for x in SB.packs()) or "none"))
    if not SB.get(pack, "hero"):
        raise SystemExit("scene pack %r is missing or incomplete (slots: %s)" % (pack, ", ".join(SB.SLOTS)))
    spec = derive(b, pack)
    spec_path = Path(a.spec) if a.spec else b / "marketing-coral.json"
    problems = validate(spec, b)
    for p in problems: print("PROBLEM", p)
    if a.check:
        print(json.dumps(spec, indent=1, ensure_ascii=False))
        return 0 if not problems else 2
    if problems: return 2

    spec_path.write_text(json.dumps(spec, indent=1, ensure_ascii=False), encoding="utf-8")
    print("spec", spec_path)

    from . import marketing_coral as MC, mqa
    attempt = 0
    while True:
        MC.render(spec_path, a.out)
        if a.render: return 0
        rep = mqa.run(b)
        print(mqa.summary(rep))
        failing = [x for x in rep["assets"] if not x["auto_ok"]]
        scene_bad = [x for x in failing if any(not c["ok"] and c["check"] in BUSY_CHECKS for c in x["auto"])]
        if not failing: return 0
        if not scene_bad or attempt >= a.retries:
            print("left for review: %s" % ", ".join(x["asset"] for x in failing))
            return 3
        attempt += 1
        alt = SB.alternate(spec.get("pack") or "", [x["asset"] for x in scene_bad], SLOT_FOR)
        if not alt:
            print("no other bank scene to try for %s" % ", ".join(x["asset"] for x in scene_bad)); return 3
        for asset, slot in alt.items():
            next(x for x in spec["assets"] if x["name"] == asset)["scene"] = f"@bank/{slot}"
            SLOT_FOR[asset] = slot
        spec_path.write_text(json.dumps(spec, indent=1, ensure_ascii=False), encoding="utf-8")
        print("retry %d with %s" % (attempt, ", ".join(f"{k}->{v}" for k, v in alt.items())))


if __name__ == "__main__":
    sys.exit(main() or 0)
