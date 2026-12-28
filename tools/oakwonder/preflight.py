"""Step 1 reliability layer: one generator-to-QA contract, checked and healed before art and rendering.

  preflight_check(content, ...)          -> report of every deterministic rule a downstream gate applies
  sanitize_and_validate(content, ...)    -> fixes the recoverable mismatches, then re-runs preflight_check
  listing_title_for(content, ...)        -> the listing title the generator writes, made contract-clean
  heal_marketing_titles(build_dir)       -> one bounded in-pipeline heal of a title/subject marketing rejection

The rules are not copied here. Each one is the gate's own function, so the generator and the gate cannot drift:
  mqa.title_rule                  title / listing / cover promises vs the real activity mix, subject exclusivity
  blueprints.unsupported_subject  science / social studies have no page types
  blueprints.clean_picture_titles raw picture keys ("Tree_Pine") in titles
  msplan.plan + multisection.validate   multi-section schema, Yes/No statements, pictures
  corpus.rendered_repeats         pages another store already ships
  content_check.THANKS_MAX        thank-you line length

Healing never weakens a gate: it edits only generated wording (listing title, cover title, packet title claims,
raw picture names, over-long titles) and the real gate is re-run afterwards. Pages are never changed here, and the
seller's search term is never edited, so an off-subject packet stays a real failure.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

ACTIVITY_TITLE_MAX = 60      # msplan.page_title replaces a longer activity title with a generic theme title
LISTING_TITLE_MAX = 80       # TpT listing title limit used by listing.py / autobuild.py

_PROMISE = re.compile(r"'(?P<text>.+?)' promises (?P<label>.+?), but only (?P<k>\d+) of (?P<n>\d+)", re.S)
_RAW_KEY = re.compile(r"\b[A-Za-z0-9]+(?:_[A-Za-z0-9]+)+\b")


def _norm(x) -> str:
    return " ".join(str(x or "").replace("|", " ").lower().split())


def _claim_problems(problems) -> list[str]:
    return [p for p in problems or [] if _PROMISE.search(str(p))]


def _subject_problems(problems) -> list[str]:
    return [p for p in problems or [] if "contains" in str(p) and "activity page(s)" in str(p)]


def generated_listing_title(content: dict, meta: dict | None = None) -> str:
    """The title listing.py / autobuild.py generate for this packet (rendered titles when meta has a TOC)."""
    from . import listing as LST
    from . import listing_copy as LC
    acts = LST.rendered_activities(content, meta or {})
    if not acts:
        return str(content.get("title") or "")
    slug = (meta or {}).get("slug") or content.get("slug") or ""
    grades = LST._map_grades(content.get("grades") or ([content["grade"]] if content.get("grade") else []),
                             slug, content.get("title") or "")
    return LC.seo_title(content, grades, acts, slug)[:LISTING_TITLE_MAX].strip()



_SMALL = {"a", "an", "the", "of", "and", "to", "in", "on", "for", "by", "or", "with"}


def tidy_title(text: str) -> str:
    """Drop connectors left dangling by a removed claim: 'Spring & Activities' -> 'Spring Activities'."""
    t = " ".join(str(text or "").split())
    head, sep, tail = t.partition("|")
    for _ in range(3):
        head = re.sub(r"\s+(?:&|and|\+)\s+(?=(?:&|and|\+)\b)", " ", head, flags=re.I)
        head = re.sub(r"(?:^|\s)(?:&|and|\+)\s+(?=(Activities|Worksheets|Pages|Packet|Pack)\b)", " ", head, flags=re.I)
        head = re.sub(r"\s+(?:&|and|\+)\s*$", "", head, flags=re.I)
        head = re.sub(r"^\s*(?:&|and|\+)\s+", "", head, flags=re.I)
    head = " ".join(head.split())
    tail = " ".join(tail.split())
    return f"{head} | {tail}" if sep and tail else head


def _capitalise_like(original: str, cleaned: str) -> str:
    """Keep title case after a raw picture key is expanded: 'Teddy_Bears' -> 'Teddy Bears'."""
    if not any(w[:1].isupper() for w in str(original).split()):
        return cleaned
    out = []
    for k, w in enumerate(cleaned.split(" ")):
        if w and w[0].islower() and (k == 0 or w.lower() not in _SMALL):
            w = w[0].upper() + w[1:]
        out.append(w)
    return " ".join(out)


_SUBJECT_WORDS = re.compile(
    r"\b(math|literacy|ela|phonics|reading|writing)\b(?:\s*(?:&|and)\s*\b(math|literacy|ela|phonics|reading|writing)\b)?",
    re.I)


def term_names_one_subject(content: dict) -> bool:
    from . import mqa as MQA
    term = str(content.get("term") or "")
    ela = bool(re.search(MQA.ELA_WORDS_RX, term, re.I))
    math = bool(re.search(MQA.MATH_WORDS_RX, term, re.I))
    return ela != math


def strip_subject_words(text: str) -> str:
    head, sep, tail = str(text or "").partition("|")
    head = " ".join(_SUBJECT_WORDS.sub(" ", head).split())
    if head and not re.search(r"\b(activities|worksheets|pages|packet|pack|builders|practice|skills)\b", head, re.I):
        head += " Activities"
    return tidy_title(f"{head} | {tail}" if sep else head)


def repair_title(content: dict, text: str, limit: int = LISTING_TITLE_MAX) -> tuple[str, list[str]]:
    """Drop every claim `text` makes that the activities do not deliver (mqa.title_rule), keep it readable."""
    from . import heal as HL
    from . import mqa as MQA
    cur = " ".join(str(text or "").split())
    notes: list[str] = []
    for _ in range(4):
        probs = _claim_problems(MQA.title_rule(content, [cur]))
        if not probs:
            break
        holder = {"title": cur}
        HL.fix_title_claims(holder, probs)
        new = " ".join(str(holder.get("title") or "").split())
        if not new or new == cur or len(new.split()) < 2:
            from . import listing_copy as LC
            acts = content.get("activities") or []
            subj = LC.subject_word(acts)
            if _claim_problems(MQA.title_rule(content, [subj])):
                math_n = sum(1 for a in acts if MQA._is_math(a))
                subj = "Math" if math_n * 2 >= max(1, len(acts)) else "Literacy"
            new = f"{subj} Activities"
        new = tidy_title(new)
        notes.append(f"'{cur}' -> '{new}'")
        cur = new
    if len(cur) > limit:
        cur = HL.shorten_title(cur, limit)
    return cur, notes


def listing_title_for(content: dict, title: str | None = None, meta: dict | None = None) -> str:
    """A listing title that passes mqa.title_rule against this packet's activities."""
    from . import mqa as MQA
    t = " ".join(str(title if title is not None else generated_listing_title(content, meta)).split())
    if not content.get("activities"):
        return t
    if _claim_problems(MQA.title_rule(content, [t])):
        t, _ = repair_title(content, t)
    if t and not term_names_one_subject(content) and _subject_problems(MQA.title_rule(content, [content.get("title", ""), t])):
        t = strip_subject_words(t) or t
    return t


def _clean_raw(text: str) -> str:
    from . import blueprints as BPL
    holder = {"name": str(text or ""), "activities": []}
    try:
        BPL.clean_picture_titles(holder)
    except Exception:  # noqa: BLE001
        return str(text or "")
    return _capitalise_like(str(text or ""), holder["name"])


def plan_specs(content: dict) -> tuple[dict, list[str]]:
    from . import msplan as MSP
    specs: dict[int, dict] = {}
    problems: list[str] = []
    for i, a in enumerate(content.get("activities") or []):
        if not isinstance(a, dict):
            problems.append(f"activity #{i + 1}: not an object")
            continue
        try:
            sp = MSP.plan(copy.deepcopy(a), content, i)
        except Exception as exc:  # noqa: BLE001
            problems.append(f"activity #{i + 1} '{a.get('title', '')}' ({a.get('type')}): multi-section planning failed: "
                            f"{type(exc).__name__}: {exc}")
            continue
        if sp is None:
            problems.append(f"activity #{i + 1} '{a.get('title', '')}' ({a.get('type')}): multi-section planning refused the page")
            continue
        specs[i] = sp
    return specs, problems


def _is_multisection(content: dict) -> bool:
    return str(content.get("page_style") or "").lower() != "legacy"


def preflight_check(content: dict, listing_title: str | None = None, specs: dict | None = None,
                    build_dir=None, marketing_texts: list[str] | None = None,
                    plan_pages: bool = True, meta: dict | None = None) -> dict:
    """Every deterministic generator-to-QA rule, in seconds.
    Returns {"ok", "problems", "warnings", "listing_title", "specs"}."""
    from . import blueprints as BPL
    from . import content_check as CC
    from . import mqa as MQA
    problems: list[str] = []
    warnings: list[str] = []
    acts = [a for a in (content.get("activities") or []) if isinstance(a, dict)]

    try:
        bad_subject = BPL.unsupported_subject(str(content.get("term") or ""), "")
    except Exception:  # noqa: BLE001
        bad_subject = ""
    if bad_subject:
        problems.append(f"unsupported subject: '{content.get('term')}' asks for {bad_subject}, which has no page types")

    titled = [("packet title", content.get("title"))] + [(f"activity #{i + 1} title", a.get("title")) for i, a in enumerate(acts)]
    for label, t in titled:
        if t and _RAW_KEY.search(str(t)):
            problems.append(f"{label} '{t}' shows a raw picture name")

    for i, a in enumerate(acts):
        t = str(a.get("title") or "")
        if len(t) > ACTIVITY_TITLE_MAX:
            problems.append(f"activity #{i + 1} title '{t}' is {len(t)} characters (max {ACTIVITY_TITLE_MAX}); "
                            "the page would print a generic title instead of the approved one")

    tl = str(content.get("thanks_line") or "")
    if len(tl) > CC.THANKS_MAX:
        warnings.append(f"thanks_line is {len(tl)} characters (max {CC.THANKS_MAX})")

    for i, a in enumerate(acts):
        s = a.get("sections")
        if isinstance(s, list) and s and not any(isinstance(x, dict) for x in s):
            problems.append(f"activity #{i + 1}: sections is a list of preview names, not section objects")

    if acts and not content.get("rebuild_of"):
        from . import curriculum as CU
        problems += [f"curriculum: {e}" for e in CU.grade_errors(content)]
        from . import packet as PK
        if PK.page_style(content) != "multisection":
            from . import answerability as ANS
            problems += [f"answerability: {e}" for e in ANS.content_problems(content, drafted_only=True)]
            from . import task_contract as TC
            problems += [f"direction parity: {e}" for e in TC.content_problems(content)]

    lt = listing_title
    if lt is None and acts:
        try:
            lt = generated_listing_title(content, meta)
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"listing title could not be generated: {exc}")
            lt = ""
    texts = [content.get("title", ""), lt or ""] + list(marketing_texts or [])
    try:
        for p in MQA.title_rule(content, [x for x in texts if x]):
            problems.append(f"title rule: {p}")
        for p in _subject_problems(MQA.title_rule(content, [content.get("term", "")])):
            problems.append(f"subject mix: {p}")
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"title rule could not run: {exc}")
    if lt and len(lt) > LISTING_TITLE_MAX:
        problems.append(f"listing title is {len(lt)} characters (max {LISTING_TITLE_MAX})")

    if specs is None and plan_pages and acts and _is_multisection(content):
        specs, plan_problems = plan_specs(content)
        problems += plan_problems
    if specs:
        from . import multisection as MS
        for i, sp in sorted(specs.items()):
            try:
                v = MS.validate(sp)
            except Exception as exc:  # noqa: BLE001
                v = [f"validate raised {type(exc).__name__}: {exc}"]
            for x in v:
                problems.append(f"activity #{i + 1} multi-section: {x}")
        try:
            from . import msplan as MSP
            problems += MSP.skill_alignment_problems(content, specs)
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"skill alignment check could not run: {exc}")
        for i, sp in sorted(specs.items()):
            if i >= len(acts):
                continue
            want = str(acts[i].get("title") or "").strip()
            got = str(sp.get("title") or "").strip()
            if want and got and _norm(want) != _norm(got) and not re.search(r"\btrac", want, re.I) \
                    and len(want) <= ACTIVITY_TITLE_MAX:
                warnings.append(f"activity #{i + 1} approved title '{want}' is printed as '{got}'")

    if build_dir and specs:
        try:
            from . import corpus as CO
            for r in CO.rendered_repeats(content, Path(build_dir), specs):
                warnings.append(f"cross-store repeat: activity #{r['i']} '{r['title']}' repeats {r['same_as']} ({r['why']})")
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"cross-store repeat check skipped: {exc}")

    return {"ok": not problems, "problems": problems, "warnings": warnings, "listing_title": lt or "", "specs": specs or {}}


def sanitize_and_validate(content: dict, listing_title: str | None = None, specs: dict | None = None,
                          build_dir=None, marketing_texts: list[str] | None = None,
                          plan_pages: bool = True, meta: dict | None = None) -> dict:
    """Fix recoverable wording mismatches in `content` (in place), then run the contract again.
    Returns the final report plus "fixes" and the contract-clean "listing_title"."""
    from . import heal as HL
    fixes: list[str] = []
    acts = [a for a in (content.get("activities") or []) if isinstance(a, dict)]

    if content.get("title") and _RAW_KEY.search(str(content["title"])):
        new = _clean_raw(content["title"])
        if new != content["title"]:
            fixes.append(f"packet title '{content['title']}' -> '{new}' (raw picture name)")
            content["title"] = new
    for i, a in enumerate(acts):
        t = str(a.get("title") or "")
        if t and _RAW_KEY.search(t):
            new = _clean_raw(t)
            if new != t:
                fixes.append(f"activity #{i + 1} title '{t}' -> '{new}' (raw picture name)")
                a["title"] = new

    for i, a in enumerate(acts):
        t = str(a.get("title") or "")
        if len(t) > ACTIVITY_TITLE_MAX:
            new = HL.shorten_title(t, ACTIVITY_TITLE_MAX)
            if new and new != t:
                fixes.append(f"activity #{i + 1} title shortened to {ACTIVITY_TITLE_MAX} characters: '{t}' -> '{new}'")
                a["title"] = new

    if acts and not content.get("rebuild_of"):
        from . import curriculum as CU
        fixes += CU.fix_skill_codes(content)
        from . import task_contract as TC
        fixes += TC.heal(content)

    for a in acts:
        s = a.get("sections")
        if isinstance(s, list) and s and not any(isinstance(x, dict) for x in s):
            a.pop("sections", None)
            fixes.append("dropped blueprint preview section names")

    # subject exclusivity: a mixed packet (early finishers, morning work) whose generated name says
    # "Literacy" is judged as an ELA packet and its math pages fail marketing QA. When the seller's term
    # names no single subject, drop the subject word from the generated packet title. A term that names
    # one subject keeps the failure: the pages, not the wording, are wrong.
    if acts and content.get("title") and not term_names_one_subject(content):
        from . import mqa as MQA
        if _subject_problems(MQA.title_rule(content, [content.get("title", "")])):
            ct = str(content.get("title") or "")
            new = strip_subject_words(ct)
            if new and new != ct:
                fixes.append(f"packet title '{ct}' -> '{new}' (mixed packet, subject word dropped)")
                content["title"] = new

    if content.get("title") and acts:
        new, notes = repair_title(content, content["title"], limit=200)
        if notes and new != content["title"]:
            fixes.append(f"packet title no longer promises what the pages lack: '{content['title']}' -> '{new}'")
            content["title"] = new

    lt_in = listing_title
    if lt_in is None and acts:
        try:
            lt_in = generated_listing_title(content, meta)
        except Exception:  # noqa: BLE001
            lt_in = ""
    lt = listing_title_for(content, lt_in, meta) if acts else (lt_in or "")
    if acts and lt and not term_names_one_subject(content):
        from . import mqa as MQA
        if _subject_problems(MQA.title_rule(content, [content.get("title", ""), lt])):
            new = strip_subject_words(lt)
            if new and new != lt:
                lt = new
    if lt_in and lt != lt_in:
        fixes.append(f"listing title '{lt_in}' -> '{lt}'")

    rep = preflight_check(content, listing_title=lt, specs=specs, build_dir=build_dir,
                          marketing_texts=marketing_texts, plan_pages=plan_pages, meta=meta)
    rep["fixes"] = fixes
    rep["listing_title"] = lt
    return rep


def sanitize_build(build_dir, label: str = "preflight") -> dict | None:
    """Run sanitize_and_validate on build_dir/content.json before art; write fixes back and record the report."""
    b = Path(build_dir)
    cpath = b / "content.json"
    try:
        content = json.loads(cpath.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None
    before = json.dumps(content, sort_keys=True)
    rep = sanitize_and_validate(content, build_dir=b)
    if json.dumps(content, sort_keys=True) != before:
        tmp = cpath.with_name(cpath.name + ".preflight")
        tmp.write_text(json.dumps(content, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(cpath)
    try:
        (b / "qa").mkdir(exist_ok=True)
        slim = {k: v for k, v in rep.items() if k != "specs"}
        (b / "qa" / "preflight.json").write_text(json.dumps(slim, indent=1, ensure_ascii=False), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    for f in rep.get("fixes") or []:
        print(f"{label}: fixed {f}")
    for p in rep.get("problems") or []:
        print(f"{label}: {p}")
    return rep


# ------------------------------------------------------------------ marketing self-heal
def _spec_paths(b: Path) -> list[Path]:
    return [p for p in (b / "marketing-coral.json", b / "marketing.json") if p.is_file()]


def _replace_heading(md_path: Path, old: str, new: str) -> None:
    if not md_path.is_file():
        return
    lines = md_path.read_text(encoding="utf-8").split("\n")
    for k, ln in enumerate(lines):
        s = ln.strip()
        if s.startswith("# ") and _norm(s[2:]) == _norm(old):
            lines[k] = f"# {new}"
        elif s == old.strip():
            lines[k] = new
    md_path.write_text("\n".join(lines), encoding="utf-8")


def heal_marketing_titles(build_dir) -> dict:
    """One bounded heal for a marketing rejection whose ONLY automatic failure is the title/contents rule.

    Rewrites the generated listing title, printed cover/thumbnail titles and packet-title claims so they promise
    only what the pages deliver. "rerender" is True when a printed marketing text changed. Visual failures are
    never touched, pages are never changed, and the seller's term is never edited.
    Returns {"healed", "rerender", "changes", "remaining"}."""
    from . import mqa as MQA
    b = Path(build_dir)
    out = {"healed": False, "rerender": False, "changes": [], "remaining": []}
    try:
        mrep = json.loads((b / "qa" / "marketing.json").read_text(encoding="utf-8"))
        content = json.loads((b / "content.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return out
    failing = [c for a in mrep.get("assets", []) for c in a.get("auto", []) if not c.get("ok")]
    if not failing or any(c.get("check") != "title matches contents (hard rule)" for c in failing):
        return out
    if not content.get("activities"):
        return out

    md = b / "listing.md"
    lt = MQA.listing_title(md.read_text(encoding="utf-8")) if md.is_file() else ""
    if lt and _claim_problems(MQA.title_rule(content, [lt])):
        new = listing_title_for(content, lt)
        if new and new != lt:
            _replace_heading(md, lt, new)
            lj = b / "listing.json"
            if lj.is_file():
                try:
                    obj = json.loads(lj.read_text(encoding="utf-8"))
                    if _norm(obj.get("title")) == _norm(lt):
                        obj["title"] = new
                        lj.write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")
                except Exception:  # noqa: BLE001
                    pass
            out["changes"].append(f"listing title '{lt}' -> '{new}'")

    ct = str(content.get("title") or "")
    if ct and not term_names_one_subject(content) and _subject_problems(MQA.title_rule(content, [ct])):
        new = strip_subject_words(ct)
        if new and new != ct:
            content["title"] = new
            (b / "content.json").write_text(json.dumps(content, indent=1, ensure_ascii=False), encoding="utf-8")
            out["changes"].append(f"packet title '{ct}' -> '{new}' (mixed packet, subject word dropped)")
            ct = new
    if ct and _claim_problems(MQA.title_rule(content, [ct])):
        new, _ = repair_title(content, ct, limit=200)
        if new and new != ct:
            content["title"] = new
            (b / "content.json").write_text(json.dumps(content, indent=1, ensure_ascii=False), encoding="utf-8")
            out["changes"].append(f"packet title '{ct}' -> '{new}'")

    for sp_path in _spec_paths(b):
        try:
            spec = json.loads(sp_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        changed = False
        slots = []
        for a in spec.get("assets") or []:
            if isinstance(a, dict):
                slots += [(a, "title"), (a, "sub")]
        for key in ("cover", "thumbs"):
            v = spec.get(key)
            for item in (v if isinstance(v, list) else [v] if isinstance(v, dict) else []):
                slots += [(item, "title"), (item, "strip"), (item, "sub")]
        for obj, key in slots:
            t = obj.get(key)
            if not isinstance(t, str) or not t.strip():
                continue
            plain = t.replace("|", " ")
            if not _claim_problems(MQA.title_rule(content, [plain])):
                continue
            new, _ = repair_title(content, plain, limit=max(len(plain), 20))
            if "|" in t and " " in new:
                head, _, tail = new.rpartition(" ")
                new = f"{head}|{tail}"
            if t.isupper():
                new = new.upper()
            if new and new != t:
                obj[key] = new
                changed = True
                out["changes"].append(f"marketing {sp_path.name} {key} '{t}' -> '{new}'")
        if changed:
            sp_path.write_text(json.dumps(spec, indent=1, ensure_ascii=False), encoding="utf-8")
            out["rerender"] = True

    out["healed"] = bool(out["changes"])
    if not out["healed"]:
        out["remaining"] = list(mrep.get("title_rule") or [])
    return out
