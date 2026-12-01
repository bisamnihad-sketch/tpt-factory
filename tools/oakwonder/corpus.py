"""Every packet this studio has made, across the owner tree AND every seller workspace.

  tools/ow corpus term "<search term>" --grades K PreK   # products already made for a term
  tools/ow corpus repeats build/<slug>/content.json      # pages that repeat the catalogue

WHY THIS EXISTS
---------------
variety.peers() reads build/ and products/ under ONE root, so a seller's packet was never compared
with the owner's or another seller's, and activity_log only prints a report. Measured on
2026-11-17: 33 products from just 12 search terms ("thanksgiving activities preschool" built 6
times), and page titles like "Count the Pies" shipped in 8 products. A teacher who buys two of them
gets the same pages twice, whichever account made them.

This module is the one reader of the whole catalogue. It answers two questions:
  * `for_term`  - which products already exist for this term and grade (the queue warning);
  * `repeats`   - which pages of a new packet repeat a page another product already ships
                  (the content_check gate, see check()).

A page REPEATS another when both are for an overlapping grade band and either
  - the normalised title is the same ("Count the Pies" == "count pies"), or
  - the page type AND its main picture are the same (count_and_circle with pies).
"""
from __future__ import annotations

import datetime
import json
import os
import re
from pathlib import Path

OWNER_ROOT = Path("/opt/tpt/TPT")
WS_BASE = Path("/opt/tpt/workspaces")

# Packets written before this are exempt from the gate (already sold or reviewed). Same convention
# as variety.VARIETY_FROM and grade.CONTRACT_FROM.
CATALOGUE_FROM = "2026-11-17T01:00:00"

# A new packet may share a little with the catalogue (a theme has only so many pictures), but not
# much: more than this many type+picture repeats fails, and every repeated title fails.
MAX_TYPE_ART_REPEATS = 2

_GRADE_WORDS = {"prek", "pre", "k", "kindergarten", "kinder", "preschool", "1st", "first", "2nd", "second",
                "grade", "grades", "3rd", "third"}
_FILLER = {"activities", "activity", "printable", "printables", "packet", "pack", "worksheets", "worksheet",
           "no", "prep", "noprep", "and", "for", "the", "a", "of", "fun", "free"}
_TITLE_STOP = {"the", "a", "an", "and", "to", "of", "it", "them", "my"}


def _roots() -> list[tuple[str, Path, list[Path]]]:
    """(label, workspace root, [dirs that hold <slug>/content.json])."""
    env = os.environ.get("TPT_CORPUS_ROOTS")
    if env:                                    # tests point the catalogue at a temp tree
        out = []
        for i, r in enumerate(x for x in env.split(os.pathsep) if x):
            p = Path(r); out.append((f"root{i}", p, [p / "products", p / "build", p / "project" / "build"]))
        return out
    out = [("owner", OWNER_ROOT, [OWNER_ROOT / "products", OWNER_ROOT / "build"])]
    if WS_BASE.is_dir():
        for w in sorted(WS_BASE.iterdir()):
            if w.is_dir():
                out.append((w.name, w, [w / "products", w / "project" / "build"]))
    return out


def norm_band(grades) -> set[str]:
    if isinstance(grades, str):
        grades = [grades]
    out = set()
    for g in grades or []:
        g = str(g or "").strip().lower().replace("-", "").replace(" ", "")
        if not g:
            continue
        if g in ("prek", "preschool", "prekindergarten", "pk", "tk"):
            out.add("prek")
        elif g in ("k", "kindergarten", "kinder"):
            out.add("k")
        elif g.startswith("1") or g.startswith("first"):
            out.add("1")
        elif g.startswith("2") or g.startswith("second"):
            out.add("2")
        else:
            out.add(g)
    return out


def norm_term(term: str) -> str:
    """'Thanksgiving Activities Preschool' -> 'thanksgiving'. Grade and filler words go."""
    w = re.sub(r"[^a-z0-9 ]+", " ", str(term or "").lower()).split()
    return " ".join(x for x in w if x not in _GRADE_WORDS and x not in _FILLER)


def norm_title(title: str) -> str:
    w = re.sub(r"[^a-z0-9 ]+", " ", str(title or "").lower()).split()
    w = [x[:-1] if len(x) > 3 and x.endswith("s") and not x.endswith("ss") else x for x in w]
    return " ".join(x for x in w if x not in _TITLE_STOP)


def _arts(v, out):
    if isinstance(v, dict):
        for k, x in v.items():
            if isinstance(x, str) and (k == "art" or k.endswith("_art")) and x.strip():
                out.append(x.strip().lower())
            else:
                _arts(x, out)
    elif isinstance(v, list):
        for x in v:
            _arts(x, out)


def main_art(activity: dict) -> str:
    """The picture a page is about: the most used art name in its params ('' when none)."""
    out: list[str] = []
    _arts(activity.get("params") or {}, out)
    if not out:
        return ""
    return max(sorted(set(out)), key=out.count)


def _base(slug: str) -> str:
    return re.sub(r"-v\d+$", "", str(slug or ""))


def _term_of(c: dict, folder: Path) -> str:
    t = c.get("term")
    if not t:
        try:
            t = json.loads((folder / "brief.json").read_text(encoding="utf-8")).get("term")
        except Exception:
            t = None
    return str(t or c.get("title") or folder.name)


def packets() -> list[dict]:
    """One entry per packet (a build and its delivered products/ copy count once)."""
    seen: set[tuple[str, str]] = set(); out: list[dict] = []
    for label, root, dirs in _roots():
        for d in dirs:
            if not d.is_dir():
                continue
            for cp in sorted(d.glob("*/content.json")):
                if "_archive" in cp.parts:
                    continue
                try:
                    c = json.loads(cp.read_text(encoding="utf-8"))
                except Exception:
                    continue
                slug = c.get("slug") or cp.parent.name
                key = (label, _base(slug))
                if key in seen:
                    continue
                seen.add(key)
                out.append({"workspace": label, "slug": slug, "base": _base(slug), "path": str(cp.parent),
                            "term": _term_of(c, cp.parent), "band": norm_band(c.get("grades") or c.get("grade")),
                            "shipped": d.name == "products", "rebuild_of": c.get("rebuild_of"),
                            "pages": [{"type": a.get("type") or "", "title": a.get("title") or "",
                                       "ntitle": norm_title(a.get("title")), "art": main_art(a)}
                                      for a in c.get("activities") or []]})
    return out


def for_term(term: str, grades, exclude: str | None = None) -> list[dict]:
    """Packets already made for this search term in an overlapping grade band."""
    want = norm_term(term); band = norm_band(grades)
    if not want:
        return []
    wt = set(want.split())
    out = []
    for p in packets():
        if exclude and p["base"] == _base(exclude):
            continue
        if band and p["band"] and not (band & p["band"]):
            continue
        have = norm_term(p["term"]); ht = set(have.split())
        same = have == want or (wt and ht and len(wt & ht) / len(wt | ht) >= 0.75)
        if same:
            out.append({"workspace": p["workspace"], "slug": p["slug"], "term": p["term"],
                        "grades": sorted(p["band"]), "shipped": p["shipped"]})
    return out


def _caller_workspace(folder: Path | None = None) -> str:
    """Return the tenant workspace id when called from a seller workspace, else 'owner'."""
    env = os.environ.get("TPT_CORPUS_ROOTS")
    candidates = []
    if folder is not None:
        candidates.append(Path(folder).resolve())
    oak_root = os.environ.get("OAK_ROOT")
    if oak_root:
        candidates.append(Path(oak_root).resolve())
    if env:
        roots = [Path(x).resolve() for x in env.split(os.pathsep) if x]
        for cand in candidates:
            for i, root in enumerate(roots):
                if cand == root or root in cand.parents:
                    return f"root{i}"
        return "owner"
    ws_base = WS_BASE.resolve()
    for cand in candidates:
        if ws_base in cand.parents:
            rel = cand.relative_to(ws_base)
            if rel.parts:
                return rel.parts[0]
    return "owner"


def repeats(content: dict, folder: Path | None = None, caller_workspace: str | None = None) -> list[dict]:
    """Pages of `content` that repeat a page another packet already ships, with the product."""
    slug = content.get("slug") or (folder.name if folder else "")
    mine = {_base(slug), _base(content.get("rebuild_of") or "")} - {""}
    band = norm_band(content.get("grades") or content.get("grade"))
    caller_ws = caller_workspace or _caller_workspace(folder)
    peers = [p for p in packets() if p["base"] not in mine and (not band or not p["band"] or band & p["band"])]
    titles: dict[str, str] = {}; typeart: dict[tuple[str, str], str] = {}
    for p in peers:
        if caller_ws != "owner" and p["workspace"] != caller_ws:
            name = "another store in the catalogue"
        else:
            name = p["slug"] if p["workspace"] == "owner" else f"{p['slug']} (another store)"
        for pg in p["pages"]:
            if pg["ntitle"]:
                titles.setdefault(pg["ntitle"], name)
            if pg["art"] and pg["type"] != "custom_svg":
                typeart.setdefault((pg["type"], pg["art"]), name)
    out = []
    for i, a in enumerate(content.get("activities") or [], 1):
        nt = norm_title(a.get("title")); t = a.get("type") or ""; art = main_art(a)
        if nt and nt in titles:
            out.append({"i": i, "title": a.get("title"), "why": "title", "same_as": titles[nt]})
        elif art and (t, art) in typeart:
            out.append({"i": i, "title": a.get("title"), "why": "type+art", "type": t, "art": art,
                        "same_as": typeart[(t, art)]})
    return out


def exempt(folder: Path) -> bool:
    c = Path(folder) / "content.json"
    if not c.exists():
        return True
    made = datetime.datetime.fromtimestamp(c.stat().st_mtime).isoformat()
    return made < CATALOGUE_FROM


def check(content: dict, folder: Path | None = None) -> dict:
    """{'errors': [...], 'warnings': [...]} for content_check. Rebuilds and legacy packets only warn."""
    rep = repeats(content, folder)
    errs, warns = [], []
    for r in rep:
        if r["why"] == "title":
            errs.append(f"activity #{r['i']} (p{r['i'] + 3}) '{r['title']}': the title is already used by {r['same_as']} "
                        f"(same grade band); give the page a title of its own")
    ta = [r for r in rep if r["why"] == "type+art"]
    if len(ta) > MAX_TYPE_ART_REPEATS:
        for r in ta:
            errs.append(f"activity #{r['i']} (p{r['i'] + 3}) '{r['title']}': {r['type']} with '{r['art']}' already ships in "
                        f"{r['same_as']}; {len(ta)} pages repeat a type+picture from the catalogue "
                        f"(max {MAX_TYPE_ART_REPEATS}) - use another page type or another picture")
    else:
        warns += [f"activity #{r['i']} (p{r['i'] + 3}) '{r['title']}': {r['type']} with '{r['art']}' also ships in {r['same_as']}"
                  for r in ta]
    legacy = folder is not None and exempt(folder)
    if content.get("rebuild_of") or legacy:
        return {"errors": [], "warnings": warns + errs, "repeats": rep}
    return {"errors": errs, "warnings": warns, "repeats": rep}


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="tools/ow corpus")
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("term"); t.add_argument("term"); t.add_argument("--grades", nargs="*", default=[])
    r = sub.add_parser("repeats"); r.add_argument("content")
    a = ap.parse_args(argv)
    if a.cmd == "term":
        hits = for_term(a.term, a.grades)
        print(f"{len(hits)} packet(s) already made for '{a.term}'")
        for h in hits:
            print(f"  {h['workspace'][:8]:8} {h['slug']}  {','.join(h['grades'])}")
        return 0
    p = Path(a.content)
    res = check(json.loads(p.read_text(encoding="utf-8")), p.parent)
    for e in res["errors"]:
        print("ERROR", e)
    for w in res["warnings"]:
        print("warn ", w)
    return 1 if res["errors"] else 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
