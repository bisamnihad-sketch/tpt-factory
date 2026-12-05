#!/usr/bin/env python3
"""Grade-mix report and next-batch planner for iTPT.

  tools/py tools/scripts/grade_mix.py                # status + next batch
  tools/py tools/scripts/grade_mix.py --json         # machine output
  tools/py tools/scripts/grade_mix.py --per-grade 3  # deeper shortlist

The order mix drifted: 88% of packets are PreK/K while the market target gives
1st and 2nd the same weight. This reads orders.json + the corpus, reports the
gap against control-center/data/grade_mix.json, and proposes the next orders
from terms that are promoted but not yet built. It never creates anything; the
batch payload is what the queue endpoint takes.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

DATA = ROOT / "control-center" / "data"
MIX_P = DATA / "grade_mix.json"
GRADES = ["PreK", "K", "1st", "2nd"]
DEFAULT = {"target": {"PreK": 1, "K": 1, "1st": 2, "2nd": 2}, "window_days": 45, "pages": 12}


def rj(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default


def mix_conf() -> dict:
    c = rj(MIX_P, {}) or {}
    return {"target": c.get("target") or DEFAULT["target"],
            "window_days": int(c.get("window_days") or DEFAULT["window_days"]),
            "pages": int(c.get("pages") or DEFAULT["pages"])}


def norm(gs) -> str | None:
    for g in gs or []:
        s = str(g).strip().lower()
        if s.startswith("pre") or s in ("pk", "preschool"):
            return "PreK"
        if s.startswith("k"):
            return "K"
        if s.startswith("1"):
            return "1st"
        if s.startswith("2"):
            return "2nd"
    return None


def order_mix(window_days: int) -> dict:
    rows = rj(DATA / "orders.json", []) or []
    counts = Counter()
    for o in rows:
        g = norm(o.get("grades"))
        if g:
            counts[g] += 1
    total = sum(counts.values()) or 1
    return {"counts": {g: counts.get(g, 0) for g in GRADES}, "total": total,
            "share": {g: round(counts.get(g, 0) / total, 3) for g in GRADES}}


def shipped_mix() -> dict:
    """Packets actually on disk, per grade (the corpus, not the order list)."""
    from oakwonder import corpus as CO
    counts = Counter()
    # owner tree only: workspaces contain seller and test packets that would flatter
    # the mix (and are not our shelf)
    for p in CO.packets():
        if p.get("workspace") != "owner":
            continue
        band = (p.get("band") or set())
        for g, tag in (("prek", "PreK"), ("k", "K"), ("1", "1st"), ("2", "2nd")):
            if g in band:
                counts[tag] += 1
    total = sum(counts.values()) or 1
    return {"counts": {g: counts.get(g, 0) for g in GRADES},
            "share": {g: round(counts.get(g, 0) / total, 3) for g in GRADES}, "total": total}


def deficit(conf: dict, mix: dict) -> dict:
    want = conf["target"]
    wsum = sum(want.values()) or 1
    target = {g: want.get(g, 0) / wsum for g in GRADES}
    return {g: round(target[g] - mix["share"].get(g, 0), 3) for g in GRADES}


def built_terms() -> dict[str, set[str]]:
    from oakwonder import corpus as CO
    out: dict[str, set[str]] = {g: set() for g in GRADES}
    for p in CO.packets():
        if p.get("workspace") != "owner":
            continue
        term = str(p.get("term") or "").lower().strip()
        for g, tag in (("prek", "PreK"), ("k", "K"), ("1", "1st"), ("2", "2nd")):
            if g in (p.get("band") or set()) and term:
                out[tag].add(term)
    return out


SKIP_RX = ("craft", "coloring", "colouring", "bulletin", "clipart", "svg", "free", "bundle",
           "clip art", "digital", "boom card", "google slide", "escape room")


def expand_pool(limit: int = 6) -> dict[str, list[dict]]:
    """1st/2nd variants of TpT's own popular searches.

    The promoted list is thin at these grades (most of its 1st/2nd terms are already
    built), so the pool is topped up from the pulled popular list: real queries, in
    TpT's own order, never an invented phrase. Craft/coloring/bulletin bases are
    dropped - they are not our product.
    """
    top = rj(DATA / "top_searches.json", {}) or {}
    bases: list[str] = []
    for cap in top.get("captures") or []:
        for t in cap.get("terms") or []:
            s = str(t).lower().strip()
            if not s or any(k in s for k in SKIP_RX):
                continue
            # a base that already names a grade is not a base
            if any(k in s for k in ("preschool", "kindergarten", "1st", "2nd", "first grade", "second grade")):
                continue
            if s not in bases:
                bases.append(s)
    out = {g: [] for g in GRADES}
    for tag, suffix in (("1st", "1st grade"), ("2nd", "2nd grade")):
        for base in bases:
            if len(out[tag]) >= limit:
                break
            out[tag].append({"term": f"{base} {suffix}", "grade": tag, "base": base,
                             "source": "top-search", "total": None, "median_evals": None})
    return out


def _season(term: str, grade: str) -> tuple[float, str]:
    """How close the term is to its buying window; passed seasons score 20."""
    try:
        sys.path.insert(0, str(ROOT / "control-center"))
        import tpt_check
        return tpt_check.season_window_score(term, grade)
    except Exception:
        return 60.0, "unknown"


def candidates(conf: dict, per_grade: int = 4) -> dict:
    mine = rj(DATA / "my_terms.json", []) or []
    built = built_terms()
    sigs = rj(DATA / "term_signals.json", {}) or {}
    out: dict[str, list[dict]] = {g: [] for g in GRADES}
    for item in mine:
        term = str(item.get("term") or "").strip()
        g = None
        for tag, rx in (("PreK", ("preschool", "prek")), ("K", ("kindergarten",)),
                        ("1st", ("1st", "first")), ("2nd", ("2nd", "second"))):
            if any(k in term.lower() for k in rx):
                g = tag
                break
        if not g or term.lower() in built[g]:
            continue
        if any(k in term.lower() for k in SKIP_RX):
            continue
        s = sigs.get(term) or {}
        season, window = _season(term, g)
        if season <= 20:                       # Thanksgiving in December is not a buy
            continue
        out[g].append({"term": term, "grade": g,
                       "total": s.get("totalCount"),
                       "median_evals": s.get("median_evals"),
                       "verdict": s.get("verdict"), "season": season, "window": window})
    for g in out:
        out[g].sort(key=lambda r: (-(r.get("season") or 0), r["total"] is None, -(r["total"] or 0)))
        out[g] = out[g][:per_grade]
    # top up 1st/2nd from real popular searches when the promoted list is exhausted
    extra = expand_pool(limit=per_grade * 2)
    for g in ("1st", "2nd"):
        have = {c["term"] for c in out[g]} | built[g] | {str(x.get("term")) for x in mine}
        for c in extra[g]:
            if len(out[g]) >= per_grade:
                break
            if c["term"] not in have:
                season, window = _season(c["term"], g)
                if season <= 20:
                    continue
                c.update(season=season, window=window)
                out[g].append(c)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--per-grade", type=int, default=3)
    ap.add_argument("--apply", action="store_true",
                    help="promote the batch into my_terms.json and write data/next_batch.json")
    ns = ap.parse_args(argv)
    conf = mix_conf()
    om, sm = order_mix(conf["window_days"]), shipped_mix()
    d = deficit(conf, sm)
    cands = candidates(conf, ns.per_grade)
    # the batch: grades by deficit, one order each per round, under-served first
    batch = []
    for round_ in range(3):
        for g in sorted(GRADES, key=lambda x: -d[x]):
            if d[g] <= 0:
                continue
            if len(cands[g]) > round_:
                c = cands[g][round_]
                batch.append({"term": c["term"], "grades": [g], "pages": conf["pages"]})
            if len(batch) >= 6:
                break
        if len(batch) >= 6:
            break
    res = {"config": conf, "orders": om, "shipped": sm, "deficit": d,
           "candidates": cands, "batch": batch}
    if ns.apply and batch:
        # 1. promote into My Terms so the queue UI offers them (backup first)
        mine_p = DATA / "my_terms.json"
        mine = rj(mine_p, []) or []
        have = {str(x.get("term")).lower() for x in mine}
        stamp = __import__("datetime").datetime.now().isoformat(timespec="seconds")
        added = [{"term": b["term"], "from": "mix-shift", "added_at": stamp}
                 for b in batch if b["term"].lower() not in have]
        if added:
            (DATA / ("my_terms.json.bak-" + stamp.replace(":", "").replace("-", ""))).write_text(
                json.dumps(mine, indent=1), encoding="utf-8")
            mine_p.write_text(json.dumps(mine + added, indent=1), encoding="utf-8")
        # 2. the exact body /api/orders/batch takes, for one click (or curl with a session)
        payload = {"items": [{"term": b["term"], "grades": b["grades"], "pages": b["pages"]} for b in batch]}
        (DATA / "next_batch.json").write_text(json.dumps(payload, indent=1), encoding="utf-8")
        res["applied"] = {"promoted": len(added), "payload": str(DATA / "next_batch.json")}
    if ns.json:
        print(json.dumps(res, indent=1))
        return 0
    print("Orders     : " + "  ".join(f"{g} {om['counts'][g]}" for g in GRADES) + f"  (total {om['total']})")
    print("Shipped    : " + "  ".join(f"{g} {sm['counts'][g]}" for g in GRADES) + f"  (total {sm['total']})")
    print("Target     : " + "  ".join(f"{g} {conf['target'][g]}" for g in GRADES))
    print("Gap (share): " + "  ".join(f"{g} {d[g]:+.0%}" for g in GRADES))
    print("\nNext orders:")
    for b in batch:
        print(f"  {b['grades'][0]:4s} {b['pages']}p  {b['term']}")
    for g in GRADES:
        if cands[g] and d[g] > 0:
            print(f"\n{g} pool: " + "; ".join(c["term"] for c in cands[g]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
