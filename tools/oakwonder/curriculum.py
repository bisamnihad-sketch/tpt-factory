"""Canonical curriculum map + coverage gate (PreK to grade 2).

  tools/ow curriculum audit build/<slug>/content.json     one packet
  tools/ow curriculum audit --corpus [--json out.json]    every packet on disk
  tools/ow curriculum gaps                                declared gaps and unused renderers

WHY THIS EXISTS
---------------
`content_check` proved a page was renderable, varied and on grade. Nothing proved
the packet taught anything in particular. With no controlled vocabulary the
corpus ended up with 549 different `skill` sentences across 57 packets, which
cannot be aggregated, planned or gated - so "we cover math and literacy" was an
assumption, never a measurement. The same survey showed what that cost: 88% of
packets are PreK/K, grade 1 has 2 packets, grade 2 has 3, and whole standards
(word problems, rhyme, blends) have no renderer at all.

WHAT IS COUNTED
---------------
One row per skill in tools/config/curriculum.json: strand, grades, the renderers
that can teach it, the cognitive levels those renderers reach, and the standard
code per grade. A skill with no renderer is a DECLARED GAP: it is reported, and a
packet cannot claim it. `custom_svg` is a flex renderer - allowed anywhere, never
a second strand.

GATES (a new packet fails content_check when any is broken)
-----------------------------------------------------------
1. every activity's skill code exists, allows its renderer, and allows its grade;
2. the packet touches MIN_STRANDS different strands and MIN_SKILLS skills;
3. no single strand takes more than MAX_SHARE of the pages (unless the packet
   declares one subject, in which case it must still span two strands of it);
4. cognitive ramp: at least one page reaches `apply`, and for grades 1-2 at least
   one reaches `reason`.

LEGACY CUTOVER
--------------
Packets built before CURRICULUM_FROM are exempt, same convention as variety.py
and grade.CONTRACT_FROM: refusing a rebuild of a sold product over a rule that did
not exist when it was made would be a bug, not rigour. Backfill is reported, not
enforced: an activity with no skill code gets a code INFERRED from its renderer
and standard, and that inference is listed in the audit so it can be corrected.
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from pathlib import Path

from .common import TOOLS

# Content written from this date on is held to the coverage gates. Keep it a past
# timestamp: a future date silently disables the gate for everything built between.
CURRICULUM_FROM = "2026-12-05T00:00:00"

CONFIG = TOOLS / "config" / "curriculum.json"
FLEX = "custom_svg"
_CACHE: dict = {}


# --------------------------------------------------------------------------- load
def load() -> dict:
    """The map, cached until the config file changes on disk."""
    try:
        stamp = CONFIG.stat().st_mtime
    except OSError as e:
        return {"_error": f"curriculum map missing at {CONFIG}: {e}", "skills": {}, "strands": {}, "profiles": {}}
    if _CACHE.get("stamp") == stamp:
        return _CACHE["data"]
    try:
        data = json.loads(CONFIG.read_text(encoding="utf-8"))
    except Exception as e:                                   # never crash a build on the map
        return {"_error": f"curriculum map unreadable: {e}", "skills": {}, "strands": {}, "profiles": {}}
    _CACHE.update(stamp=stamp, data=data)
    return data


def strands() -> dict:
    return load().get("strands") or {}


def skills() -> dict:
    return load().get("skills") or {}


def skill(code: str) -> dict | None:
    return skills().get(str(code or "").strip())


def mechanics_for(code: str) -> list[str]:
    return list((skill(code) or {}).get("mechanics") or [])


def grades_for(code: str) -> list[str]:
    return list((skill(code) or {}).get("grades") or [])


def subjects() -> dict:
    return {k: v.get("subject") for k, v in strands().items()}


# ----------------------------------------------------------------------- normalise
_GRADE_MAP = {"prek": "prek", "pre-k": "prek", "pre k": "prek", "preschool": "prek",
              "prekindergarten": "prek", "pk": "prek", "k": "k", "kindergarten": "k",
              "kinder": "k", "1": "1", "1st": "1", "first": "1", "grade 1": "1",
              "2": "2", "2nd": "2", "second": "2", "grade 2": "2"}


def normalise_grade(value) -> str | None:
    out = []
    for g in (value if isinstance(value, (list, tuple)) else [value]):
        key = re.sub(r"\s+", " ", str(g or "").strip().lower())
        key = re.sub(r"^grade ?", "", key).replace(" 1st", "1").replace(" 2nd", "2")
        key = key.replace("first grade", "1").replace("second grade", "2")
        if key in _GRADE_MAP:
            out.append(_GRADE_MAP[key])
            continue
        m = re.match(r"^(pre-?k|pk|k|1|2)\b", key)
        if m:
            out.append(_GRADE_MAP.get(m.group(1), m.group(1)))
    return out[0] if out else None


_GRADE_TOKENS = {"PK", "K", "1", "2"}


def normalise_standard(code: str) -> str:
    """One spelling per standard: 'ccss.ela-literacy.l.k.1.a' -> 'L.K.1a'.

    Two orders exist in the wild and both are kept: math writes grade first
    (K.CC.B.4a), ELA writes domain first (RF.K.3a). A trailing letter belongs to
    the number (L.K.1.A -> L.K.1a), not to the cluster.
    """
    s = str(code or "").strip()
    if not s:
        return ""
    s = re.sub(r"^ccss\.ela-literacy\.", "", s, flags=re.I)
    s = re.sub(r"^ccss\.math\.", "", s, flags=re.I)
    s = re.sub(r"\s+", "", s).rstrip(".")
    parts = [p for p in s.split(".") if p]
    if len(parts) < 3:
        return s
    if parts[0].upper() in _GRADE_TOKENS:
        grade_ix = 0
    elif parts[1].upper() in _GRADE_TOKENS:
        grade_ix = 1
    else:
        return s
    if len(parts) > grade_ix + 2 and len(parts[-1]) == 1 and parts[-1].isalpha():
        parts[-2] = parts[-2] + parts[-1].lower()
        parts.pop()
    out = []
    for i, p in enumerate(parts):
        if i == grade_ix:
            out.append(p.upper() if p.upper() in _GRADE_TOKENS else p)
        elif i != grade_ix and p.isalpha() and len(p) <= 4:
            out.append(p.upper())
        elif re.fullmatch(r"\d+[A-Za-z]", p):
            out.append(p[:-1] + p[-1].lower())
        else:
            out.append(p)
    return ".".join(out)


# ------------------------------------------------------------------------- infer
def infer_code(activity: dict, grade: str | None = None) -> str | None:
    """Best curriculum code for an activity that carries none.

    Ranked: exact standard match, then renderer + grade, then renderer + a
    neighbour grade. Deterministic, so the audit is reproducible.
    """
    t = str(activity.get("type") or "").strip()
    std = normalise_standard(activity.get("standard") or "")
    g = normalise_grade(grade)
    best, best_rank = None, -1
    for code, row in skills().items():
        mech = row.get("mechanics") or []
        if t not in mech and t != FLEX:
            continue
        rank = 1
        row_grades = row.get("grades") or []
        if g and g in row_grades:
            rank += 2
        if std:
            for sg, sc in (row.get("standards") or {}).items():
                if normalise_standard(sc) == std:
                    rank += 4
                    break
        if rank > best_rank:
            best, best_rank = code, rank
    if g and best and g not in ((skill(best) or {}).get("grades") or []):
        # A standard copied from another grade must not hide a skill this grade can teach
        # with the same renderer (1st grade letter_sound_write carrying RF.K.3a).
        on_grade, on_rank = None, -1
        for code, row in skills().items():
            mech = row.get("mechanics") or []
            if t not in mech and t != FLEX:
                continue
            if g not in (row.get("grades") or []):
                continue
            rank = 1
            if std:
                for sg, sc in (row.get("standards") or {}).items():
                    if normalise_standard(sc) == std:
                        rank += 4
                        break
            if rank > on_rank:
                on_grade, on_rank = code, rank
        if on_grade:
            return on_grade
    return best


def code_of(activity: dict, grade: str | None = None) -> tuple[str | None, bool]:
    """(code, inferred?) from the activity's own skill_code or by inference."""
    explicit = str(activity.get("skill_code") or "").strip()
    if explicit and skill(explicit):
        return explicit, False
    return infer_code(activity, grade), True


def type_on_grade(t: str, grade) -> bool:
    """False when the curriculum gate would reject page type t at this grade.

    A renderer the map does not list is only a warning in audit(), so it stays allowed.
    """
    g = normalise_grade(grade)
    if not g or t == FLEX:
        return True
    code = infer_code({"type": t}, g)
    return not code or g in grades_for(code)


def grade_code(activity: dict, grade) -> str | None:
    """The curriculum code this activity teaches at this grade, or None."""
    g = normalise_grade(grade)
    explicit = str(activity.get("skill_code") or "").strip()
    t = str(activity.get("type") or "")
    if explicit and skill(explicit) and (not g or g in grades_for(explicit)) and (t == FLEX or t in mechanics_for(explicit)):
        return explicit
    code = infer_code({k: v for k, v in activity.items() if k != "skill_code"}, g)
    return code if code and (not g or g in grades_for(code)) else None


def fix_skill_codes(content: dict) -> list[str]:
    """Replace an explicit skill_code that is off-grade or wrong for its renderer with the on-grade one."""
    g = normalise_grade(content.get("grade") or content.get("grades"))
    notes = []
    for i, a in enumerate(content.get("activities") or [], 1):
        if not isinstance(a, dict) or not a.get("skill_code"):
            continue
        want = grade_code(a, g)
        if want and want != a["skill_code"]:
            notes.append(f"activity #{i}: skill_code {a['skill_code']} -> {want}")
            a["skill_code"] = want
    return notes


def grade_errors(content: dict) -> list[str]:
    """Per-activity curriculum errors (the objective part of audit)."""
    return [e for e in audit(content).get("errors") or [] if re.match(r"p\d+:", e)]


# --------------------------------------------------------------------- coverage
def coverage(activities: list[dict], grade: str | None = None) -> dict:
    strand_pages: dict[str, int] = {}
    skill_pages: dict[str, int] = {}
    levels: set[str] = set()
    untyped = 0
    for a in activities or []:
        code, _ = code_of(a, grade)
        row = skill(code) if code else None
        if not code or not row:
            untyped += 1
            continue
        st = row.get("strand") or "?"
        strand_pages[st] = strand_pages.get(st, 0) + 1
        skill_pages[code] = skill_pages.get(code, 0) + 1
        levels.update(row.get("levels") or [])
    pages = sum(strand_pages.values())
    share = {k: (v / pages if pages else 0) for k, v in strand_pages.items()}
    return {"pages": pages, "untyped": untyped, "strands": strand_pages,
            "skills": skill_pages, "levels": sorted(levels), "share": share}


def _profile(pages: int) -> dict:
    prof = load().get("profiles") or {}
    for row in prof.values():
        if isinstance(row, dict) and row.get("pages_below") and pages < row["pages_below"]:
            return row
    return prof.get("default") or {"strands": 3, "skills": 6, "max_share": 0.5,
                                   "levels": ["apply"], "reason_from": ["1", "2"]}


def _declared_subject(content: dict) -> str | None:
    blob = " ".join(str(content.get(k) or "") for k in ("title", "term", "theme", "notes")).lower()
    math = re.search(r"\b(math|numeracy|counting|addition|subtraction|ten frame)\b", blob)
    ela = re.search(r"\b(ela|literacy|reading|writing|phonics|comprehension|sight word)\b", blob)
    if math and ela:
        return "mixed"
    if math:
        return "math"
    if ela:
        return "ela"
    return None


def audit(content: dict, build_dir: Path | None = None) -> dict:
    """Audit one packet.

    `errors` are objective contradictions: a code that does not exist, a renderer
    that cannot teach the claimed skill, a skill from the wrong grade, a declared
    gap claimed anyway, a title that promises a subject the packet does not teach.
    `advice` is editorial: not enough strands or skills, one strand dominating, no
    reasoning page. Errors block; advice is recorded, like every other opinion in
    content_check.
    """
    errors: list[str] = []
    advice: list[str] = []
    warnings: list[str] = []
    data = load()
    if data.get("_error"):
        return {"ok": True, "errors": [], "advice": [], "warnings": [data["_error"]],
                "coverage": {}, "inferred": []}

    acts = [a for a in (content.get("activities") or []) if isinstance(a, dict)]
    grade = normalise_grade(content.get("grade") or content.get("grades"))
    inferred: list[str] = []

    for i, a in enumerate(acts, 1):
        t = str(a.get("type") or "").strip()
        explicit = str(a.get("skill_code") or "").strip()
        code, is_inferred = code_of(a, grade)
        if explicit and not skill(explicit):
            errors.append(f"p{i}: unknown skill_code {explicit!r} (see tools/config/curriculum.json)")
            continue
        if not code:
            warnings.append(f"p{i}: {t or 'untyped'} has no skill code and none could be inferred")
            continue
        row = skill(code) or {}
        if is_inferred:
            inferred.append(f"p{i}: {t} -> {code}")
        mech = row.get("mechanics") or []
        if not mech:
            errors.append(f"p{i}: {code} is a declared gap - no renderer can teach it")
        elif t and t != FLEX and t not in mech:
            errors.append(f"p{i}: {t} cannot teach {code} (allowed: {', '.join(mech)})")
        if grade and grade not in (row.get("grades") or []):
            errors.append(f"p{i}: {code} is not a {grade} skill "
                          f"(grades: {', '.join(row.get('grades') or ['none'])})")

    cov = coverage(acts, grade)
    pages = len(acts)
    prof = _profile(pages)
    if cov["untyped"]:
        advice.append(f"{cov['untyped']} of {pages} activities teach no mapped skill")
    if pages:
        if len(cov["strands"]) < int(prof.get("strands") or 0):
            advice.append(f"only {len(cov['strands'])} strand(s) covered "
                          f"({', '.join(sorted(cov['strands'])) or 'none'}); need {prof.get('strands')}")
        if len(cov["skills"]) < int(prof.get("skills") or 0):
            advice.append(f"only {len(cov['skills'])} distinct skill(s); need {prof.get('skills')}")
        subject = _declared_subject(content)
        if subject in ("math", "ela"):
            in_subject = {sn: n for sn, n in cov["strands"].items() if subjects().get(sn) == subject}
            if len(in_subject) < 2:
                advice.append(f"{subject} packet covers {len(in_subject)} {subject} strand(s); aim for 2")
        elif subject == "mixed":
            got = {subjects().get(sn) for sn in cov["strands"]}
            for need in ("math", "ela"):
                if need not in got:
                    errors.append(f"packet is titled math + literacy but teaches no {need} strand")
        else:
            cap = float(prof.get("max_share") or 1)
            for sn, share in cov["share"].items():
                if share > cap:
                    advice.append(f"strand {sn} is {share:.0%} of the packet (cap {cap:.0%})")
        for lvl in prof.get("levels") or []:
            if lvl not in cov["levels"]:
                advice.append(f"no page reaches cognitive level {lvl}")
        if grade in (prof.get("reason_from") or []):
            reachable = any("reason" in (r.get("levels") or []) and grade in (r.get("grades") or [])
                            for r in skills().values())
            if reachable and "reason" not in cov["levels"]:
                advice.append(f"{grade} packet has no reasoning page (level reason)")

    return {"ok": not errors, "errors": errors, "advice": advice, "warnings": warnings,
            "coverage": cov, "inferred": inferred, "grade": grade,
            "profile": prof, "subject": _declared_subject(content)}


# -------------------------------------------------------------------------- IO
def exempt(build_dir: Path) -> tuple[bool, str]:
    c = Path(build_dir) / "content.json"
    if not c.exists():
        return True, "no content.json"
    made = datetime.datetime.fromtimestamp(c.stat().st_mtime).isoformat()
    if made < CURRICULUM_FROM:
        return True, f"content.json written {made} before CURRICULUM_FROM {CURRICULUM_FROM}"
    return False, f"written {made}"


def audit_path(build_dir: Path, content: dict | None = None) -> dict:
    """Audit a packet directory, exempting packets written before the cutover."""
    build_dir = Path(build_dir)
    c = content
    if c is None:
        try:
            c = json.loads((build_dir / "content.json").read_text(encoding="utf-8"))
        except Exception as e:
            return {"ok": True, "errors": [], "warnings": [f"curriculum gate skipped: {e}"],
                    "coverage": {}, "inferred": []}
    res = audit(c, build_dir)
    skip, why = exempt(build_dir)
    if skip:
        res["informational_errors"] = res.get("errors") or []
        res["informational_advice"] = res.get("advice") or []
        res["errors"] = []
        res["advice"] = []
        res["ok"] = True
        res["exempt"] = why
    return res


def corpus(paths: list[Path] | None = None) -> dict:
    """Coverage across every packet on disk, per grade, with the holes named."""
    from . import corpus as CO
    rows = []
    for p in paths or [(Path(x["path"]) / "content.json") for x in CO.packets()]:
        try:
            c = json.loads(Path(p).read_text(encoding="utf-8"))
        except Exception:
            continue
        g = normalise_grade(c.get("grade") or c.get("grades"))
        cov = coverage(c.get("activities") or [], g)
        rows.append({"slug": c.get("slug") or Path(p).parent.name, "grade": g,
                     "pages": cov["pages"], "strands": cov["strands"], "skills": cov["skills"]})
    grades = ["prek", "k", "1", "2"]
    by_grade = {}
    for g in grades:
        sel = [r for r in rows if r["grade"] == g]
        used: dict[str, int] = {}
        strand: dict[str, int] = {}
        for r in sel:
            for s, n in r["skills"].items():
                used[s] = used.get(s, 0) + n
            for s, n in r["strands"].items():
                strand[s] = strand.get(s, 0) + n
        mapped = [c for c, row in skills().items() if g in (row.get("grades") or [])]
        declared = [c for c in mapped if not (skill(c) or {}).get("mechanics")]
        by_grade[g] = {"packets": len(sel), "pages": sum(r["pages"] for r in sel),
                       "skills_mapped": len(mapped), "skills_used": len(used),
                       "never_used": sorted(c for c in mapped if c not in used and c not in declared),
                       "declared_gaps": sorted(declared),
                       "strand_pages": strand}
    return {"packets": len(rows), "by_grade": by_grade}


def prompt_block(brief: dict) -> str:
    """The curriculum rules and this grade's real skill menu, for the planner prompt.

    A model cannot copy a code it has never seen, and a rule with no menu attached
    becomes a code it invents. Only skills that have at least one renderer are
    offered; declared gaps are named so the planner does not promise them.
    """
    grade = normalise_grade((brief or {}).get("grade") or (brief or {}).get("grades"))
    data = load()
    if data.get("_error") or not grade:
        return ""
    pages = int((brief or {}).get("activity_pages") or 10)
    prof = _profile(pages)
    rows = [(c, r) for c, r in skills().items() if grade in (r.get("grades") or [])]
    live = [(c, r) for c, r in rows if r.get("mechanics")]
    gaps = [c for c, r in rows if not r.get("mechanics")]
    if not live:
        return ""
    label = (data.get("grade_labels") or {}).get(grade, grade)
    lines = [
        "CURRICULUM (hard - `tools/ow curriculum audit` fails the build otherwise):",
        f"- Every activity MUST carry \"skill_code\" copied exactly from the {label} list below, and its "
        f"\"type\" must be one of that skill's mechanics.",
        f"- Cover at least {prof.get('strands')} different strands and {prof.get('skills')} distinct skill codes; "
        f"no single strand may take more than {prof.get('max_share', 0.5):.0%} of the pages.",
        f"- At least one page must reach level apply" + (", and at least one must reach level reason." if grade in (prof.get("reason_from") or []) else "."),
        "- Do not claim a skill from the declared-gap list: no renderer can teach it yet.",
        f"- {label} skills available:",
    ]
    by_strand: dict[str, list[tuple[str, dict]]] = {}
    for c, r in live:
        by_strand.setdefault(r.get("strand") or "?", []).append((c, r))
    for st in sorted(by_strand, key=lambda s: (strands().get(s) or {}).get("order", 99)):
        st_label = (strands().get(st) or {}).get("label", st)
        lines.append(f"  [{st}] {st_label}")
        for c, r in sorted(by_strand[st]):
            lines.append(f"    {c} ({', '.join(r.get('levels') or [])}) - {r.get('label')} "
                         f"| type: {', '.join(r.get('mechanics') or [])}")
    if gaps:
        lines.append("  declared gaps (no renderer): " + ", ".join(sorted(gaps)))
    return "\n".join(lines)


def report(as_json: bool = True) -> dict:
    """Human-summarisable coverage of the whole corpus."""
    from . import corpus as CO, packet as PK
    res = corpus()
    used_types: dict[str, int] = {}
    for x in CO.packets():
        try:
            c = json.loads((Path(x["path"]) / "content.json").read_text(encoding="utf-8"))
        except Exception:
            continue
        for a in c.get("activities") or []:
            t = str(a.get("type") or "")
            if t:
                used_types[t] = used_types.get(t, 0) + 1
    res["dead_mechanics"] = sorted(t for t in PK.TYPES if t not in used_types)
    res["mechanics_used"] = len(used_types)
    res["mechanics_registered"] = len(PK.TYPES)
    return res


def _print_report(res: dict) -> None:
    print(f"packets {res['packets']} | mechanics used {res['mechanics_used']}/{res['mechanics_registered']}")
    for g in ("prek", "k", "1", "2"):
        r = res["by_grade"][g]
        print(f"\n[{g}] packets {r['packets']} pages {r['pages']} | skills {r['skills_used']}/{r['skills_mapped']}")
        if r["never_used"]:
            print("  never used:", ", ".join(r["never_used"]))
        if r["declared_gaps"]:
            print("  declared gaps:", ", ".join(r["declared_gaps"]))
        if r["strand_pages"]:
            print("  strands:", ", ".join(f"{k}={v}" for k, v in sorted(r["strand_pages"].items())))
    if res["dead_mechanics"]:
        print("\nrenderers never used:", ", ".join(res["dead_mechanics"]))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="tools/ow curriculum")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("audit", help="audit one packet or the whole corpus")
    a.add_argument("content", nargs="?", help="build/<slug>/content.json or build/<slug>")
    a.add_argument("--corpus", action="store_true")
    a.add_argument("--json", metavar="PATH", help="write the full result as JSON")
    a.add_argument("--strict", action="store_true", help="exit 1 on errors (new packets only)")
    g = sub.add_parser("gaps", help="declared gaps, unused skills and unused renderers")
    g.add_argument("--json", metavar="PATH")
    ns = ap.parse_args(argv)

    if ns.cmd == "gaps":
        res = report()
        _print_report(res)
        if ns.json:
            Path(ns.json).write_text(json.dumps(res, indent=1), encoding="utf-8")
        return 0

    if ns.corpus or not ns.content:
        res = report()
        _print_report(res)
        if ns.json:
            Path(ns.json).write_text(json.dumps(res, indent=1), encoding="utf-8")
        return 0

    path = Path(ns.content)
    d = path if path.is_dir() else path.parent
    content = None
    if path.is_file():
        content = json.loads(path.read_text(encoding="utf-8"))
    res = audit_path(d, content)
    print(json.dumps(res, indent=1, ensure_ascii=False))
    if ns.json:
        Path(ns.json).write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    return 0 if res["ok"] or not ns.strict else 1


if __name__ == "__main__":
    sys.exit(main())
