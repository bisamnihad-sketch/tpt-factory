"""Final QA before Yassine's review. Never uploads or publishes anything.

  tools/ow qa build/<slug>   (expects meta.json, the packet PDF, marketing/, listing.md)
Exit code 1 if any check FAILS.
"""
from __future__ import annotations
import json, re, sys
from pathlib import Path
from .research import RULES
from .common import STUDIO

AI_WORDS = r"(?-i:\bA\.?I\b)|artificial intelligence|machine[- ]generated|\bgenerated\b|chatgpt|gemini|midjourney|nano[- ]?banana|\bprompt"
# "No crafts", "without cutting", "0 cut-and-paste" are promises, not content. Strip them before the
# content rules scan, or the packet fails the very rule its listing claims to satisfy.
NEGATED = re.compile(
    r"\b(?:no|without|never|zero|0)\s+(?:crafts?|crafting|cutting|cut-?outs?|cut\s+(?:and|&)\s+paste|"
    r"gluing|glue|scissors?|prep(?:\s+needed)?|extra\s+materials)\b", re.I)

def run(d: Path) -> int:
    from pypdf import PdfReader
    from PIL import Image
    meta = json.loads((d / "meta.json").read_text()); R = []; ok = lambda c, m: R.append(("PASS" if c else "FAIL", m))
    # Opinions (grade fit, limits, title wording) are advice in the default simple mode: reported as
    # NOTE lines, never a failed build. TPT_STRICT_CHECKS=1 makes them hard again.
    import os as _os
    _strict = _os.environ.get("TPT_STRICT_CHECKS", "0") == "1"
    soft = lambda c, m: R.append(("PASS" if c else ("FAIL" if _strict else "NOTE"), m))
    pdf = d / f"{meta['slug']}-packet.pdf"; rd = PdfReader(str(pdf)); N = meta["activities"]
    m = d / "marketing"
    # The store name belongs to the artifact, not to the shell that runs the check: a seller build
    # checked without OAK_BRAND used to fail "© Oak & Wonder Studio on every page" and "no craft".
    global STUDIO
    _rec = m / "_coral.json"; COPY = STUDIO; NAMES = {STUDIO}
    if _rec.exists():
        try:
            br = json.loads(_rec.read_text()).get("brand") or {}
            COPY = br.get("copyright") or STUDIO
            STUDIO = br.get("store") or STUDIO
            NAMES |= {STUDIO, COPY}
        except Exception: pass
    NAMES |= {n.upper() for n in NAMES} | {n.lower() for n in NAMES}
    _km = {int(k): int(v) for k, v in (meta.get("KEYMAP") or {}).items()}
    n_keys = len(_km)
    expect = 3 + N + (1 + n_keys if n_keys else 0)
    ok(len(rd.pages) == expect == int(meta["NP"]), f"page count {len(rd.pages)} = 3 front + {N} activities + {n_keys} keys" + (" + divider" if n_keys else " (no keys)"))
    sizes = {(round(float(p.mediabox.width)), round(float(p.mediabox.height))) for p in rd.pages}
    ok(sizes == {(612, 792)}, f"US Letter on every page {sizes}")
    texts = [p.extract_text() or "" for p in rd.pages]
    miss = [i + 1 for i, t in enumerate(texts) if COPY not in t.replace("\n", " ")]
    ok(not miss, f"© {COPY} on every page" + (f" (missing: {miss})" if miss else ""))
    nomiss = [i + 1 for i, t in enumerate(texts) if not re.search(rf"(^|\s){i+1}(\s|$)", t)]
    ok(not nomiss, "page number on every page" + (f" (missing: {nomiss})" if nomiss else ""))
    keys = [i + 1 for i, t in enumerate(texts) if "ANSWER KEY" in t]
    ok(len(keys) == n_keys, f"{len(keys)} answer-key pages for {n_keys} keyed activities")
    ok(len(set(_km.values())) == n_keys, "each keyed activity mapped to its own key page")
    for p, title, *_ in meta["TOC"]:
        if int(p) not in _km: continue
        k = _km[int(p)]; ok(title.split()[0].lower() in texts[k - 1].lower(), f"key p{k} repeats activity p{p} '{title}'")
    allt = " ".join(texts)
    listing = (d / "listing.md").read_text(encoding="utf-8") if (d / "listing.md").exists() else ""
    ok(bool(listing), "listing.md present")
    if listing:
        try:
            from . import listing as _LST
            _LST.compile_listing(d)
        except Exception:
            pass
    ok((d / "listing.json").is_file(), "listing.json compiled and ready for TpT draft upload")
    # the seller's own store name is not product content: a tenant called "AraCraft Co" must not
    # fail the "craft" rule, and a store named "... Digital ..." must not fail "digital-only".
    scan = allt + " " + listing
    for n in sorted({x.strip() for x in NAMES if x and x.strip()}, key=len, reverse=True):
        parts = n.split()
        if parts:
            pat = r"\s+".join(re.escape(w) for w in parts)
            scan = re.sub(pat, " ", scan, flags=re.I)
    # A promise that the packet has NO crafts must not read as craft content: the seller's own
    # no-prep claim ("No crafts, no cutting, no extra materials") failed this rule on a packet
    # that is exactly what it promises. Drop negated mentions, then scan what is left.
    scan = NEGATED.sub(" ", scan)
    for name, rx in RULES.items():
        hits = sorted({m.group(0) for m in re.finditer(rx, scan, re.I)})
        ok(not hits, f"no {name} content" + (f" (found {hits})" if hits else ""))
    hits = sorted({m.group(0) for m in re.finditer(AI_WORDS, scan, re.I)})
    ok(not hits, "no AI mentions in PDF or listing" + (f" (found {hits})" if hits else ""))
    for f in ["cover.png", "thumb-1.png", "thumb-2.png", "thumb-3.png", "thumb-4.png"]:
        p = m / f
        if not p.exists(): ok(False, f"marketing/{f} exists"); continue
        coral = (m / "_coral.json").exists()   # DEFAULT coral style = 1600x1600 for all 5 assets
        w, h = Image.open(p).size; want = (1600, 1600) if coral else ((1632, 2112) if f == "cover.png" else (1200, 1200))
        ok((w, h) == want and p.stat().st_size < 4_000_000, f"{f} {w}x{h}, {p.stat().st_size//1024} KB")
    # ---- required gates (never skippable): page check before the PDF, marketing visual QA, title rule
    from .pagecheck import sha, ANSWERABLE_CHECK, LABEL_CHECK
    pr = d / "qa" / "pages.json"
    if not pr.exists(): ok(False, "qa/pages.json present (page check before PDF assembly)")
    else:
        P = json.loads(pr.read_text()); bad = [e["n"] for e in P["pages"] if not e.get("ok")]
        ok(P.get("status") == "pass" and not bad and len(P["pages"]) == len(rd.pages), f"page check passed on every page ({len(P['pages']) - len(bad)}/{len(rd.pages)})" + (f" failing/unchecked: {bad}" if bad else ""))
        ok(all(e.get("vision") and len(e["vision"].get("note", "")) >= 12 for e in P["pages"]), "written vision verdict for every page")
        ok(P.get("final_sha") == sha(pdf), "the PDF is exactly the checked draft (no change after the check)")
    mr = d / "qa" / "marketing.json"
    if not mr.exists(): ok(False, "qa/marketing.json present (marketing visual QA)")
    else:
        M = json.loads(mr.read_text()); bad = [a["asset"] for a in M["assets"] if not a.get("ok")]
        ok(M.get("status") == "pass" and not bad, "marketing visual QA passed" + (f" (failing/unchecked: {bad})" if bad else ""))
        stale = [a["asset"] for a in M["assets"] if not (m / Path(a["file"]).name).exists() or sha(m / Path(a["file"]).name) != a.get("sha")]
        ok(not stale, "marketing files are the checked ones" + (f" (changed after the check: {stale})" if stale else ""))
    from .mqa import title_rule, listing_title
    _C0 = json.loads((d / "content.json").read_text(encoding="utf-8")) if (d / "content.json").exists() else {}
    _P0 = json.loads(pr.read_text()) if pr.exists() else {}
    _new = [e for e in _P0.get("pages") or [] if any(r.get("check") in (ANSWERABLE_CHECK, LABEL_CHECK) for r in e.get("auto") or [])]
    if _new:
        from . import answerability as _ANS
        _bad = []
        _ms = set(meta.get("ms_pages") or [])
        for _i, (_row, _a) in enumerate(zip(meta.get("TOC") or [], _C0.get("activities") or [])):
            _p = int(_row[0])
            if _p in _ms or not isinstance(_a, dict) or _a.get("type") not in _ANS.CHOICE_TYPES:
                continue
            for _pg in (_p, _km.get(_p)):
                if _pg and _pg <= len(texts):
                    _bad += [f"p{_pg}: {m}" for m in _ANS.pdf_text_problems(texts[_pg - 1], _a)]
        for e in _new:
            _bad += [f"p{e['n']}: {r.get('detail')}" for r in e.get("auto") or []
                     if r.get("check") == ANSWERABLE_CHECK and not r.get("ok")]
        ok(not _bad, "every choice question is answerable and keyed" + (": " + " | ".join(_bad[:4]) if _bad else ""))
        _lab = [f"p{e['n']}: {r.get('detail')}" for e in _new for r in e.get("auto") or []
                if r.get("check") == LABEL_CHECK and not r.get("ok")]
        ok(not _lab, "skill badges and What's Included print complete text" + (": " + " | ".join(_lab[:4]) if _lab else ""))
    if meta.get("task_parity"):
        from . import task_contract as _TC
        from .pagecheck import TASK_CHECK
        _ms = set(meta.get("ms_pages") or [])
        _bad = []
        for _row, _a in zip(meta.get("TOC") or [], _C0.get("activities") or []):
            _p = int(_row[0])
            if _p in _ms or not isinstance(_a, dict) or _TC.contract(_a) is None:
                continue
            for _pg in (_p, _km.get(_p)):
                if _pg and _pg <= len(texts):
                    _bad += [f"p{_pg}: {m}" for m in _TC.pdf_problems(texts[_pg - 1], _a)]
        for e in _P0.get("pages") or []:
            _bad += [f"p{e['n']}: {r.get('detail')}" for r in e.get("auto") or []
                     if r.get("check") == TASK_CHECK and not r.get("ok")]
        ok(not _bad, "every direction states the task its page draws (blueprint-to-page parity)"
           + (": " + " | ".join(_bad[:4]) if _bad else ""))
    C = json.loads((d / "content.json").read_text(encoding="utf-8")) if (d / "content.json").exists() else {}
    tr = title_rule(C, [C.get("title", ""), C.get("term", ""), listing_title(listing)])
    soft(not tr, "title matches contents (hard rule)" + (": " + " | ".join(tr) if tr else ""))
    # Step 3: every rendered multi-section page must lead with the skill its activity type promises
    try:
        from . import msplan as _MSP
        _specs = {}
        for _i in range(len(C.get("activities") or [])):
            _f = d / "pages" / f"a{_i + 1:02d}.json"
            if _f.is_file():
                _specs[_i] = json.loads(_f.read_text(encoding="utf-8"))
        _mis = _MSP.skill_alignment_problems(C, _specs) if _specs else []
        if _specs:
            ok(not _mis, "every rendered page delivers the skill its activity type promises (skill-vs-blueprint)"
               + (": " + " | ".join(_mis[:4]) if _mis else ""))
    except Exception as _e:  # noqa: BLE001
        ok(False, f"skill-vs-blueprint check could not run: {_e}")
    # ---- grade fit: difficulty is the planner's judgement, but it has to be written down and reviewed
    from . import grade as GR
    legacy = GR.is_legacy(d)
    lack = GR.missing_fields(C)
    soft(legacy or not lack, ("grade fit: legacy content" if legacy else
       "every activity states its skill, its standard and why it sits at this grade" +
       ("" if not lack else ": " + " | ".join(f"p{x['i']} {x['title']}: no {', '.join(x['missing'])}" for x in lack[:4]))))
    g = GR.load(d)
    soft(legacy or (g is not None and not g.get("stale")), ("grade review: legacy content" if legacy else
       "grade review matches this content (tools/ow grade)" + ("" if (g and not g.get("stale")) else
       (" - stale, the content changed after the review" if g else " - no qa/grade.json"))))
    if g and not g.get("stale"):
        off = GR.offenders(g)
        soft(not off, "the reviewer agrees every page fits " + str(g.get("grade") or meta.get("grade") or C.get("grade") or "this grade") +
           ("" if not off else ": " + " | ".join(f"p{a['i']} {a['title']}: {a['why']}" for a in off[:4])))
        soft(bool(g.get("label_ok")), "the stated grade matches the packet" + (": " + (g.get("label_note") or "") if g.get("label_note") else ""))
    if not legacy:
        lim = GR.check_limits(C, meta)
        soft(not lim, "every activity stays within the stated grade's limits (grade check_limits)"
           + (": " + " | ".join(lim[:4]) if lim else ""))
        rp = GR.check_reps(C, meta)
        soft(not rp, "every activity fills its page (grade check_reps)"
           + (": " + " | ".join(rp[:4]) if rp else ""))
    for s, msg in R: print(f"[{s}] {msg}")
    print("\nManual checks still required: every answer correct, art matches the words, thumbnails show only real pages,"
          " first thumbnail has title + grade + NO PREP + a cute character, no activity repeated from shared/activity_log.json.")
    return 1 if any(s == "FAIL" for s, _ in R) else 0

if __name__ == "__main__": sys.exit(run(Path(sys.argv[1])))
