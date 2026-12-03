"""Deterministic activity-variety gate.

  tools/ow variety build/<slug>/content.json      # audit one packet + its peers
  python3 scripts/activity_variety_audit.py       # read-only corpus audit

WHY THIS EXISTS
---------------
`content_check` validated every activity TYPE, its grade limits and whether the
rows fill the page, but nothing looked at repetition. Measured on the 13 packets
in build/ before this gate: 147 activity pages, 65 of them (44%) repeated a
mechanic the SAME packet already used, four packets used only 4-5 distinct
mechanics out of ~25, and several same-grade packets opened with the identical
first three mechanics (trace_numbers -> count_and_circle -> count_and_write).
A teacher buying thanksgiving-activities-kindergarten and
november-activities-kindergarten got the same packet twice.

`shared/activity_log.json` + its `check()` were meant to catch this and could
not: autobuild called AL.check() and discarded the exit code, and the check
matched on the exact title, so a renamed duplicate walked through.

WHAT IS COUNTED
---------------
A "mechanic" is the activity `type`. `custom_svg` is ONE mechanic however many
pages use it: 18 of the 52 custom pages in the corpus share the same
`<image> + <rect> + <text>` skeleton, so N custom pages can be one activity with
new labels. Counting them separately would let a packet buy variety it does not
have.

GATES (a packet this gate applies to fails content_check when any is broken)
---------------------------------------------------------------------------
1. no mechanic used more than MAX_PER_MECHANIC times in one packet;
2. at least MIN_DISTINCT distinct mechanics (scaled by page count);
3. activity 1..OPENING mechanics must not repeat another packet's opening for
   an overlapping grade band (a reader judges the packet from page one);
4. at most MAX_CUSTOM_SVG custom_svg pages.

Peers are read from the real corpus on disk (build/*/content.json and
products/*/content.json), because files on disk are the packets that exist.
`shared/activity_log.json` is deliberately NOT a peer source: it holds 18
products from an older kit whose type names are not in packet.TYPES, so
comparing against it would compare two different vocabularies.

LEGACY CUTOVER
--------------
Everything written before VARIETY_FROM is exempt (same convention as
grade.CONTRACT_FROM). `variety.exempt()` reports the decision so no caller has
to guess why a packet passed.
"""
from __future__ import annotations

import datetime
import json
import re
from pathlib import Path

# Content written from this date on must be varied. Packets built before it are
# exempt: they are already sold or already reviewed, and refusing them here would
# block rebuilds of real products. This must be a timestamp in the past or
# effectively "now" when the gate ships — a future date silently disables the gate
# for every packet built in between.
VARIETY_FROM = "2026-11-15T23:00:00"

MAX_PER_MECHANIC = 2
MAX_CUSTOM_SVG = 2
OPENING = 3
CUSTOM = "custom_svg"

# pages -> minimum distinct mechanics. A short packet cannot hold six.
MIN_DISTINCT = ((10, 6), (8, 5), (6, 4))


def _norm_band(grades) -> set[str]:
    if isinstance(grades, str):
        grades = [grades]
    out = set()
    for g in grades or []:
        g = str(g or "").strip().lower()
        if not g:
            continue
        if g in ("prek", "pre-k", "pre k", "preschool", "prekindergarten"):
            out.add("prek")
        elif g in ("k", "kindergarten", "kinder"):
            out.add("k")
        elif re.match(r"^1", g):
            out.add("1")
        elif re.match(r"^2", g):
            out.add("2")
        else:
            out.add(g)
    return out


def grades_of(content: dict) -> set[str]:
    return _norm_band(content.get("grades") or content.get("grade"))


def mechanics(content: dict) -> list[str]:
    """One entry per activity page, in order. custom_svg collapses to one bucket."""
    out = []
    for a in content.get("activities") or []:
        t = str(a.get("type") or "").strip()
        out.append(t or "untyped")
    return out


def min_distinct(pages: int) -> int:
    for floor, need in MIN_DISTINCT:
        if pages >= floor:
            return need
    return 0


def _base_slug(slug: str) -> str:
    return re.sub(r"-v\d+$", "", str(slug or ""))


def _load(path: Path) -> dict | None:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return None


def peers(build_dir: Path, content: dict) -> list[dict]:
    """Every other packet that shares a grade band with this one, in EVERY account.

    This used to read build/ and products/ under the packet's own root only, so a seller's packet
    was never compared with the owner's or another seller's: five sellers could each open a PreK
    Thanksgiving packet with the same three pages. The catalogue (corpus.packets) spans the owner
    tree and every workspace, and already counts a build and its delivered copy once.
    """
    from . import corpus as CO
    band = grades_of(content)
    mine = {_base_slug(content.get("slug") or Path(build_dir).name),
            _base_slug(content.get("rebuild_of") or "")} - {""}
    out: list[dict] = []
    seen: set[str] = set()
    for p in CO.packets():
        if p["base"] in mine or (p["workspace"], p["base"]) in seen:
            continue
        if band and p["band"] and not (band & p["band"]):
            continue
        seen.add((p["workspace"], p["base"]))
        out.append({"slug": p["slug"], "grades": sorted(p["band"]),
                    "mechanics": [x["type"] or "untyped" for x in p["pages"]], "path": p["path"]})
    return out


def exempt(build_dir: Path) -> tuple[bool, str]:
    c = Path(build_dir) / "content.json"
    if not c.exists():
        return True, "no content.json"
    made = datetime.datetime.fromtimestamp(c.stat().st_mtime).isoformat()
    if made < VARIETY_FROM:
        return True, f"content.json written {made} before VARIETY_FROM {VARIETY_FROM}"
    return False, f"content.json written {made}"


def audit(content: dict, peer_list: list[dict] | None = None, pages: int | None = None) -> dict:
    """Grade-independent variety verdict for one packet (no file access needed)."""
    mech = mechanics(content)
    n = pages if pages is not None else len(mech)
    counts: dict[str, int] = {}
    for m in mech:
        counts[m] = counts.get(m, 0) + 1
    distinct = len(counts)
    errors: list[str] = []
    warnings: list[str] = []
    need = min_distinct(n)

    if n >= 6:
        for m, k in sorted(counts.items(), key=lambda kv: -kv[1]):
            if k > MAX_PER_MECHANIC:
                used = [i + 1 for i, x in enumerate(mech) if x == m]
                errors.append(f"{k} pages use '{m}' (max {MAX_PER_MECHANIC} per packet): "
                              + ", ".join(f"activity #{p}" for p in used)
                              + f" - change at least {k - MAX_PER_MECHANIC} of them to a different mechanic")
        if distinct < need:
            common = max(counts, key=lambda t: counts[t]) if counts else ""
            cand = [i + 1 for i, x in enumerate(mech) if x == common][-1:]
            errors.append(f"only {distinct} distinct mechanic(s) across {n} pages; "
                          f"a packet this size needs at least {need}"
                          + (": change " + ", ".join(f"activity #{p}" for p in cand)
                             + " to a mechanic the packet does not already use" if cand else ""))
        if counts.get(CUSTOM, 0) > MAX_CUSTOM_SVG:
            extra_custom = [i + 1 for i, x in enumerate(mech) if x == CUSTOM][MAX_CUSTOM_SVG:]
            errors.append(f"{counts[CUSTOM]} pages use custom_svg (max {MAX_CUSTOM_SVG}); "
                          f"custom pages share one skeleton and are counted as one mechanic"
                          + (": replace " + ", ".join(f"activity #{p}" for p in extra_custom) if extra_custom else ""))

    opening = mech[:OPENING]
    clashes = []
    for p in peer_list or []:
        if len(opening) == OPENING and p["mechanics"][:OPENING] == opening:
            clashes.append(p["slug"])
    if clashes:
        errors.append(f"activities 1-{OPENING} repeat the opening of {', '.join(sorted(clashes))} "
                      f"({opening}); a buyer judges the packet from page one - vary the first pages")

    if n >= 8 and distinct == n:
        warnings.append("every page uses a different mechanic; check the packet still has a "
                        "supported-to-independent progression and not 20 unrelated sheets")

    return {"pages": n, "distinct": distinct, "need_distinct": need,
            "counts": dict(sorted(counts.items(), key=lambda kv: -kv[1])),
            "opening": opening, "custom_svg": counts.get(CUSTOM, 0),
            "repeated_pages": sum(k - 1 for k in counts.values() if k > 1),
            "opening_clash": sorted(clashes), "errors": errors, "warnings": warnings,
            "ok": not errors}


def audit_path(build_dir: Path, content: dict) -> dict:
    """Audit `content` itself, with peers from the corpus. `check()` reads content.json from
    disk, which is the wrong file while a repair is being validated as a candidate: the gate
    then keeps reporting the old packet's mechanic counts and the repair can never converge."""
    bd = Path(build_dir)
    skip, why = exempt(bd)
    try:
        peers_list = peers(bd, content)
    except Exception:  # noqa: BLE001 - peers are advisory, never a reason to fail a build
        peers_list = []
    res = audit(content, peers_list, pages=len(content.get("activities") or []))
    res["exempt"], res["exempt_reason"] = skip, why
    if skip:
        res["warnings"] = list(res["warnings"]) + [f"variety gate skipped: {why}"]
        res["ok"] = True
    return res


def check(build_dir: Path) -> dict:
    """Audit a build directory against the packet corpus on disk."""
    build_dir = Path(build_dir)
    c = _load(build_dir / "content.json")
    if c is None:
        return {"ok": False, "errors": [f"no readable content.json in {build_dir}"], "warnings": []}
    return audit_path(build_dir, c)


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="tools/ow variety")
    ap.add_argument("build", help="build/<slug> (or its content.json)")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    a = ap.parse_args(argv)
    p = Path(a.build)
    res = check(p if p.is_dir() else p.parent)
    if a.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        print(f"{res.get('pages', 0)} pages, {res.get('distinct', 0)} distinct mechanics "
              f"(need {res.get('need_distinct', 0)}), {res.get('repeated_pages', 0)} repeat page(s), "
              f"custom_svg {res.get('custom_svg', 0)}")
        print(f"opening: {res.get('opening')}")
        for w in res.get("warnings") or []:
            print("WARN:", w)
        for e in res.get("errors") or []:
            print("ERROR:", e)
        print("PASS" if res.get("ok") else "FAIL")
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
