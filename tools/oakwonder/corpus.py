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


# ---------------------------------------------------------------- rendered cross-store repeats (Phase 1, Dec 2026)
_SKIP_KEYS = {"title", "brand", "header", "footer", "tagline", "motto", "bubble_left", "bubble_right", "decor", "mascot",
              "product_art", "neutral_pictures", "theme", "family", "size", "cap", "row_h", "left_w", "right_w", "span", "num",
              "h", "flex", "wide", "max_words"}


def _tokens(x, out: list, key: str = "") -> None:
    if key in _SKIP_KEYS:
        return
    if isinstance(x, dict):
        for k, v in x.items():
            _tokens(v, out, k)
    elif isinstance(x, (list, tuple)):
        for v in x:
            _tokens(v, out, key)
    elif isinstance(x, bool) or x is None:
        return
    elif isinstance(x, (int, float)):
        out.append(str(x))
    elif isinstance(x, str):
        s = re.sub(r"<[^>]+>", " ", x).lower()
        out.extend(re.findall(r"[a-z0-9']+", s))


def page_signature(activity: dict, spec: dict | None) -> dict:
    """What a buyer sees on one activity page: its printed title and the pictures / words / numbers on it.
    Multi-section pages are read from the rendered spec (pages/aNN.json); classic pages from the drafted params,
    which is exactly what the classic renderer draws."""
    toks: list = []
    if spec:
        _tokens(spec.get("rows") or [], toks)
        title = spec.get("title") or activity.get("title") or ""
    else:
        _tokens(activity.get("params") or {}, toks)
        title = activity.get("title") or ""
    return {"type": activity.get("type") or "", "title": title, "ntitle": norm_title(title), "tokens": sorted(set(toks))}


def _content_tokens(toks: list) -> list:
    """Pictures and words only: number ranges are shared by every counting page and do not show repeated content."""
    return [x for x in toks if not x.isdigit()]


def _similar(a: list, b: list) -> float:
    sa, sb = set(a), set(b)
    return len(sa & sb) / len(sa | sb) if sa and sb else 0.0


def _peer_pages(folder: Path | None):
    caller = _caller_workspace(folder)
    for p in packets():
        if caller != "owner" and p["workspace"] == caller:
            continue                      # a store may repeat itself; this gate is about OTHER stores
        if caller == "owner" and p["workspace"] == "owner":
            continue
        d = Path(p["path"])
        try:
            c = json.loads((d / "content.json").read_text(encoding="utf-8"))
        except Exception:
            continue
        pages = []
        for i, a in enumerate(c.get("activities") or []):
            spec = None
            f = d / "pages" / f"a{i + 1:02d}.json"
            if f.is_file():
                try:
                    spec = json.loads(f.read_text(encoding="utf-8"))
                except Exception:
                    spec = None
            pages.append(page_signature(a, spec))
        yield p, pages


def rendered_repeats(content: dict, folder: Path, specs: dict | None = None) -> list[dict]:
    """Pages of this build that repeat a page another store already ships (same printed title, or same activity type
    with at least 80% of the same pictures/words/numbers on the rendered page)."""
    folder = Path(folder)
    mine_slug = {_base(content.get("slug") or folder.name), _base(content.get("rebuild_of") or "")} - {""}
    band = norm_band(content.get("grades") or content.get("grade"))
    mine = []
    for i, a in enumerate(content.get("activities") or []):
        sp = (specs or {}).get(i)
        if sp is None:
            f = folder / "pages" / f"a{i + 1:02d}.json"
            if f.is_file():
                try:
                    sp = json.loads(f.read_text(encoding="utf-8"))
                except Exception:
                    sp = None
        mine.append(page_signature(a, sp))
    peers = [(p, pages) for p, pages in _peer_pages(folder) if p["base"] not in mine_slug and (not band or not p["band"] or band & p["band"])]
    out = []
    for i, m in enumerate(mine, 1):
        for p, pages in peers:
            hit = None
            for q in pages:
                if m["ntitle"] and m["ntitle"] == q["ntitle"]:
                    hit = "title"; break
                if m["type"] and m["type"] == q["type"] and _similar(_content_tokens(m["tokens"]), _content_tokens(q["tokens"])) >= 0.8:
                    hit = "same page content"; break
            if hit:
                out.append({"i": i, "title": m["title"], "why": hit, "same_as": p["slug"]})
                break
    return out


# ---------------------------------------------------------------- delivered-page registry (Step 2 uniqueness, Dec 2026)
# A lightweight index of the pages OTHER stores have already delivered (products/), so blueprint planning and
# multi-section planning can avoid them BEFORE anything is rendered, instead of only failing/repairing at the gate.
# Each record: (activity_type, normalized_title, lead_art, section_types, content_fingerprint).
import hashlib as _hashlib
import zlib as _zlib2

_REGISTRY_CACHE: dict = {}


def _section_types(spec: dict | None) -> list[str]:
    if not spec:
        return []
    out = []
    for row in spec.get("rows") or []:
        for s in (row.get("sections") or []) if isinstance(row, dict) else []:
            t = s.get("type") if isinstance(s, dict) else None
            if t and t != "badge":
                out.append(str(t))
    return out


def _lead_art(activity: dict, spec: dict | None) -> str:
    art = main_art(activity) or str(activity.get("art") or "").strip().lower()
    if art:
        return art
    if spec:
        found: list[str] = []

        def walk(x):
            if isinstance(x, dict):
                for k, v in x.items():
                    if k in ("obj", "pic", "art") and isinstance(v, str) and v.strip():
                        found.append(v.strip().lower())
                    else:
                        walk(v)
            elif isinstance(x, list):
                for v in x:
                    walk(v)
        walk(spec.get("rows") or [])
        if found:
            return found[0]
    return ""


def content_fingerprint(tokens) -> str:
    toks = sorted(set(_content_tokens(list(tokens or []))))
    return _hashlib.sha1("|".join(toks).encode()).hexdigest()[:16]


def delivered_signature(activity: dict, spec: dict | None) -> dict:
    sig = page_signature(activity, spec)
    return {"type": sig["type"], "ntitle": sig["ntitle"], "title": sig["title"], "lead_art": _lead_art(activity, spec),
            "section_types": _section_types(spec), "fingerprint": content_fingerprint(sig["tokens"]),
            "tokens": sig["tokens"]}


def _registry_stamp() -> tuple:
    stamp = []
    for label, root, dirs in _roots():
        for d in dirs:
            if d.name != "products" or not d.is_dir():
                continue
            try:
                stamp.append((label, str(d), d.stat().st_mtime_ns, len(list(d.iterdir()))))
            except OSError:
                pass
    return tuple(stamp)


def delivered_registry() -> list[dict]:
    """Every delivered page of every store (cached until a products/ folder changes)."""
    key = (_registry_stamp(), os.environ.get("TPT_CORPUS_ROOTS", ""))
    hit = _REGISTRY_CACHE.get("all")
    if hit and hit[0] == key:
        return hit[1]
    out = []
    for p in packets():
        if not p["shipped"]:
            continue
        d = Path(p["path"])
        try:
            c = json.loads((d / "content.json").read_text(encoding="utf-8"))
        except Exception:
            continue
        for i, a in enumerate(c.get("activities") or []):
            if not isinstance(a, dict):
                continue
            spec = None
            f = d / "pages" / f"a{i + 1:02d}.json"
            if f.is_file():
                try:
                    spec = json.loads(f.read_text(encoding="utf-8"))
                except Exception:
                    spec = None
            rec = delivered_signature(a, spec)
            rec.update({"workspace": p["workspace"], "store_id": str(c.get("store_id") or ""), "slug": p["slug"],
                        "base": p["base"], "band": p["band"]})
            out.append(rec)
    _REGISTRY_CACHE["all"] = (key, out)
    return out


def other_store_pages(content: dict | None = None, folder: Path | None = None) -> list[dict]:
    """Delivered pages of OTHER stores. This store's own delivered pages (same workspace, same store id) and this
    packet's own slug / rebuild source are left out, so a rebuild never avoids itself."""
    from .common import store_identity
    content = content or {}
    me = store_identity(content.get("store_id") or None)
    caller = _caller_workspace(folder) if folder is not None else None
    mine = {_base(content.get("slug") or ""), _base(content.get("rebuild_of") or ""),
            _base(folder.name if folder is not None else "")} - {""}
    band = norm_band(content.get("grades") or content.get("grade"))
    out = []
    for rec in delivered_registry():
        ws = rec["workspace"]
        if ws == me or (rec["store_id"] and rec["store_id"] == me):
            continue
        if caller and caller != "owner" and ws == caller:
            continue
        if rec["base"] in mine and (ws == me or (caller and ws == caller)):
            continue
        if band and rec["band"] and not (band & rec["band"]):
            continue
        out.append(rec)
    return out


def registry_collision(activity: dict, spec: dict | None, others: list[dict]) -> str | None:
    """Why this planned page repeats another store's delivered page, or None.

    A repeat is the same printed title, or the same activity type with the same content fingerprint (the same
    pictures, words and numbers). The softer >= 80% similarity rule of the rendered gate is reported separately by
    registry_near_collision(): most of those shared tokens are the section labels and instructions every page of a
    type prints, so two pages with different pictures can score above 80% and no salt can separate them."""
    m = delivered_signature(activity, spec)
    for q in others:
        if m["ntitle"] and m["ntitle"] == q["ntitle"]:
            return "title"
        if m["type"] and m["type"] == q["type"] and m["fingerprint"] and m["fingerprint"] == q["fingerprint"]:
            return "same page content"
    return None


def registry_near_collision(activity: dict, spec: dict | None, others: list[dict]) -> str | None:
    """An exact repeat, or the same activity type with >= 80% of the same pictures/words (rendered gate rule)."""
    hit = registry_collision(activity, spec, others)
    if hit:
        return hit
    m = delivered_signature(activity, spec)
    mt = set(_content_tokens(m["tokens"]))
    for q in others:
        if m["type"] and m["type"] == q["type"]:
            qt = set(_content_tokens(q["tokens"]))
            if mt and qt and len(mt & qt) / len(mt | qt) >= 0.8:
                return "similar page content"
    return None


def other_store_type_art(content: dict | None = None) -> set[tuple[str, str]]:
    return {(r["type"], r["lead_art"]) for r in other_store_pages(content) if r["type"] and r["lead_art"]}


def other_store_titles(content: dict | None = None) -> set[str]:
    return {r["ntitle"] for r in other_store_pages(content) if r["ntitle"]}
