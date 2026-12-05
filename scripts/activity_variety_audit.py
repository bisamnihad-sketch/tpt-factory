#!/usr/bin/env python3
"""Read-only activity-variety audit over the packet corpus.

  python3 scripts/activity_variety_audit.py                # build/ + products/
  python3 scripts/activity_variety_audit.py --root /opt/tpt/TPT
  python3 scripts/activity_variety_audit.py --json

Reads `<root>/{build,products}/*/content.json`. Never writes, never spends, never
touches a pipeline record. Reports, per packet: page count, distinct mechanics,
pages that repeat a mechanic already used in the same packet, the first three
mechanics, the custom_svg count, and the opening clash against same-grade peers.
Then the corpus rollup and the most similar packet pairs per grade band.

The blocking gate is tools/oakwonder/variety.py; this script is the operator's
measurement view of the same numbers.
"""
from __future__ import annotations

import argparse
import collections
import itertools
import json
import re
import sys
from pathlib import Path

NON_ACTIVITY = {"cover", "whats_included", "answer_key", "thank_you", "contents"}


def load_packets(root: Path) -> list[dict]:
    out = []
    seen: set[str] = set()
    for parent in ("build", "products"):
        for p in sorted((root / parent).glob("*/content.json")):
            try:
                c = json.loads(p.read_text(encoding="utf-8"))
            except Exception as e:
                print(f"skip {p}: {e}", file=sys.stderr)
                continue
            slug = c.get("slug") or p.parent.name
            # products/ is the delivered COPY of a build/ folder: counting both makes
            # every packet clash with "itself" and doubles the corpus.
            base = re.sub(r"-v\d+$", "", slug)
            if base in seen:
                continue
            seen.add(base)
            mech = [str(a.get("type") or "untyped") for a in c.get("activities") or []]
            mech = [m for m in mech if m not in NON_ACTIVITY]
            grades = c.get("grades") or ([c["grade"]] if c.get("grade") else [])
            g = str(grades[0] if grades else "").lower()
            band = "prek" if "pre" in g or "preschool" in g else ("k" if "k" in g else g)
            out.append({"slug": slug, "base": base, "where": f"{parent}/{p.parent.name}",
                        "term": c.get("term"), "band": band, "mechanics": mech,
                        "counts": dict(collections.Counter(mech))})
    return out


def report(packets: list[dict]) -> dict:
    for p in packets:
        p["pages"] = len(p["mechanics"])
        p["distinct"] = len(p["counts"])
        p["repeats"] = sum(k - 1 for k in p["counts"].values() if k > 1)
        p["opening"] = p["mechanics"][:3]
        p["custom_svg"] = p["counts"].get("custom_svg", 0)

    clashes = {}
    for p in packets:
        same_band = [q for q in packets
                     if q is not p and q["band"] == p["band"] and len(q["opening"]) == 3]
        hit = sorted(q["base"] for q in same_band if q["opening"] == p["opening"])
        if hit:
            # One entry per unordered pair: the clash is mutual by definition, and the
            # pair itself is the finding — not which one was scanned first.
            key = tuple(sorted([p["base"]] + hit))
            clashes[key] = list(key)

    pairs = []
    for a, b in itertools.combinations([p for p in packets if p["pages"]], 2):
        if a["band"] != b["band"]:
            continue
        A, B = set(a["mechanics"]), set(b["mechanics"])
        if A and B:
            pairs.append({"jaccard": round(len(A & B) / len(A | B), 2),
                          "a": a["slug"], "b": b["slug"], "shared": sorted(A & B)})
    pairs.sort(key=lambda r: -r["jaccard"])

    pages = sum(p["pages"] for p in packets)
    repeats = sum(p["repeats"] for p in packets)
    by_band = collections.defaultdict(lambda: {"packets": 0, "pages": 0, "distinct": []})
    for p in packets:
        b = by_band[p["band"]]
        b["packets"] += 1
        b["pages"] += p["pages"]
        b["distinct"].append(p["distinct"])

    return {"packets": packets, "opening_clashes": clashes, "similar_pairs": pairs[:10],
            "totals": {"packets": len(packets), "pages": pages,
                       "repeat_pages": repeats,
                       "repeat_share": round(repeats / pages, 3) if pages else 0,
                       "packets_below_6_distinct": sum(1 for p in packets if p["distinct"] < 6),
                       "packets_with_opening_clash": len(clashes)},
            "by_band": {k: {"packets": v["packets"], "pages": v["pages"],
                            "avg_distinct": round(sum(v["distinct"]) / v["packets"], 2)}
                        for k, v in by_band.items()}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="/opt/tpt/TPT")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    root = Path(a.root)
    if not (root / "build").is_dir():
        print(f"no build/ under {root}", file=sys.stderr)
        return 2
    packets = load_packets(root)
    rep = report(packets)
    if a.json:
        print(json.dumps(rep, indent=2, ensure_ascii=False))
        return 0

    print(f"{'packet':44s} {'band':5s} {'pp':>3s} {'typs':>4s} {'rep':>4s} {'svg':>4s}  opening")
    for p in sorted(rep["packets"], key=lambda x: (x["band"], -x["distinct"])):
        print(f"{p['slug'][:44]:44s} {p['band']:5s} {p['pages']:3d} {p['distinct']:4d} "
              f"{p['repeats']:4d} {p['custom_svg']:4d}  {' -> '.join(p['opening'])}")
    t = rep["totals"]
    print(f"\npages {t['pages']}  repeat-pages {t['repeat_pages']} ({t['repeat_share']:.0%})  "
          f"packets <6 distinct {t['packets_below_6_distinct']}/{t['packets']}  "
          f"opening clashes {t['packets_with_opening_clash']}")
    for band, v in rep["by_band"].items():
        print(f"  {band:5s} packets {v['packets']:2d}  pages {v['pages']:3d}  avg distinct {v['avg_distinct']}")
    if rep["opening_clashes"]:
        print("\nopening clashes (same first three mechanics, same grade band):")
        for hits in rep["opening_clashes"].values():
            print(f"  <-> {', '.join(hits)}")
    if rep["similar_pairs"]:
        print("\nmost similar same-band pairs (Jaccard on mechanics):")
        for r in rep["similar_pairs"][:5]:
            print(f"  {r['jaccard']:.2f}  {r['a']} ~ {r['b']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
