"""Offline, read-only replay of the v2 registry + validator over the iTPT corpus (Milestone 1).

  python -m oakwonder.v2.replay --corpus /tmp/v2_m1/corpus --out /tmp/v2_m1/replay

Reads chosen blueprints and delivered content.json files, never writes into the corpus.
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import os
import time

from . import registry as R
from . import validator as V


def chosen_blueprints(corpus: str) -> list[tuple[str, dict]]:
    out = []
    pats = [os.path.join(corpus, "blue", "*.json")] + [os.path.join(corpus, "bp_*", "*.json")]
    for pat in pats:
        for f in sorted(glob.glob(pat)):
            with open(f) as fh:
                d = json.load(fh)
            if isinstance(d, dict) and d.get("chosen") is not None:
                out.append((f, d))
    return out


def delivered_products(corpus: str) -> list[str]:
    files = glob.glob(os.path.join(corpus, "products", "*", "content.json"))
    files += glob.glob(os.path.join(corpus, "ws_products", "*", "*", "content.json"))
    files = [f for f in files if "_archive" not in f]
    files += glob.glob(os.path.join(corpus, "build_fallback", "*", "content.json"))
    return sorted(files)


def known_clipart() -> set[str] | None:
    here = os.path.dirname(os.path.abspath(__file__))
    for root in (os.path.join(here, "..", "..", ".."), "/opt/tpt/TPT"):
        d = os.path.join(root, "shared", "clipart", "clean")
        if os.path.isdir(d):
            return {f[:-4] for f in os.listdir(d) if f.endswith(".png")}
    return None


def replay_blueprints(bps) -> dict:
    stats = collections.Counter()
    by_grade = collections.defaultdict(collections.Counter)
    problems = collections.Counter()
    templates = collections.Counter()
    modes = collections.Counter()
    types = collections.Counter()
    offered = collections.Counter()
    for f, d in bps:
        g = R.norm_grade(d.get("grade"))
        stats["blueprints"] += 1
        bp_ok = True
        for b in d.get("blueprints") or []:
            for a in b.get("activities") or []:
                try:
                    R.map_blueprint_type(a.get("type"), g)
                    offered["mapped"] += 1
                except R.MappingError as ex:
                    offered[ex.code] += 1
            if b.get("key") != d.get("chosen"):
                continue
            for a in b.get("activities") or []:
                stats["activities"] += 1
                types[a.get("type")] += 1
                try:
                    t, m = R.map_blueprint_type(a.get("type"), g)
                    stats["mapped"] += 1
                    templates[t] += 1
                    modes[m] += 1
                    by_grade[g]["mapped"] += 1
                except R.MappingError as ex:
                    bp_ok = False
                    stats[ex.code] += 1
                    by_grade[g][ex.code] += 1
                    problems[(ex.code, str(a.get("type")), g)] += 1
        stats["blueprints_fully_mapped"] += bp_ok
    return {
        "blueprints": stats["blueprints"],
        "blueprints_fully_mapped": stats["blueprints_fully_mapped"],
        "chosen_activities": stats["activities"],
        "mapped": stats["mapped"],
        "unmapped_unsupported": stats["unsupported_type"],
        "off_grade": stats["off_grade"],
        "unknown_grade": stats["unknown_grade"],
        "distinct_activity_types": len(types),
        "by_grade": {k: dict(v) for k, v in by_grade.items()},
        "templates_used": dict(templates.most_common()),
        "modes_used": len(modes),
        "problems": [{"code": c, "type": t, "grade": g, "count": n} for (c, t, g), n in problems.most_common()],
        "all_offered_blueprints_activities": dict(offered),
    }


def replay_products(files, clipart) -> dict:
    pk = collections.Counter()
    act = collections.Counter()
    err_codes = collections.Counter()
    err_by_type = collections.defaultdict(collections.Counter)
    legacy_codes = collections.Counter()
    warn_codes = collections.Counter()
    examples = collections.defaultdict(list)
    packets_with = collections.defaultdict(set)
    lat = []
    grades = collections.Counter()
    unmapped_keys = collections.Counter()
    for f in files:
        with open(f) as fh:
            d = json.load(fh)
        slug = os.path.basename(os.path.dirname(f))
        grades[str(d.get("grade"))] += 1
        t0 = time.perf_counter()
        res = V.validate_packet(d, known_pictures=clipart)
        lat.append((time.perf_counter() - t0) * 1000)
        pk["packets"] += 1
        errs = [r for r in res if r["severity"] == "error"]
        content_errs = [r for r in errs if r["code"] not in ("direction_mismatch",)]
        non_grade = [r for r in content_errs if r["code"] != "off_grade"]
        if not errs:
            pk["clean"] += 1
        if not content_errs:
            pk["clean_ignoring_direction"] += 1
        if not non_grade:
            pk["clean_ignoring_direction_and_off_grade"] += 1
        if any(r["severity"] == "legacy" for r in res):
            pk["with_legacy_shapes_or_aliases"] += 1
        for a in d.get("activities") or []:
            act["activities"] += 1
        bad_acts = {r["activity_index"] for r in errs}
        bad_content = {r["activity_index"] for r in content_errs}
        act["activities_with_errors"] += len(bad_acts)
        act["activities_with_content_errors"] += len(bad_content)
        for r in res:
            i = r["activity_index"]
            t = (d["activities"][i].get("type") if 0 <= i < len(d.get("activities") or []) else None)
            if r["severity"] == "error":
                err_codes[r["code"]] += 1
                err_by_type[r["code"]][t] += 1
                packets_with[r["code"]].add(slug)
                key = (r["code"], t)
                if len(examples[key]) < 3:
                    examples[key].append({"product": slug, "grade": d.get("grade"), "field": r["field"],
                                          "message": r["message"]})
            elif r["severity"] == "legacy":
                legacy_codes[r["code"]] += 1
            else:
                warn_codes[r["code"]] += 1
            if r["code"] == "unmapped_clipart":
                unmapped_keys[r["message"].split("'")[1]] += 1
    lat.sort()
    n = len(lat)
    return {
        "packets": pk["packets"],
        "grades": dict(grades),
        "packets_clean": pk["clean"],
        "packets_clean_ignoring_direction": pk["clean_ignoring_direction"],
        "packets_clean_ignoring_direction_and_off_grade": pk["clean_ignoring_direction_and_off_grade"],
        "packets_with_legacy_shapes_or_aliases": pk["with_legacy_shapes_or_aliases"],
        "activities": act["activities"],
        "activities_with_errors": act["activities_with_errors"],
        "activities_with_content_errors_excl_direction": act["activities_with_content_errors"],
        "error_counts_by_code": dict(err_codes.most_common()),
        "packets_affected_by_code": {k: len(v) for k, v in packets_with.items()},
        "error_types_by_code": {k: dict(v.most_common(8)) for k, v in err_by_type.items()},
        "legacy_counts_by_code": dict(legacy_codes.most_common()),
        "warning_counts_by_code": dict(warn_codes.most_common()),
        "unmapped_clipart_keys": dict(unmapped_keys.most_common(20)),
        "latency_ms": {"median": round(lat[n // 2], 3), "p95": round(lat[int(n * 0.95)], 3), "max": round(lat[-1], 3)},
        "examples": {f"{c} | {t}": v for (c, t), v in examples.items()},
    }


def to_markdown(bp: dict, pr: dict, summary: dict) -> str:
    L = ["# iTPT v2 — Milestone 1 replay (offline, read-only)", "",
         f"Registry: {summary['templates']} templates, {summary['modes']} canonical modes, "
         f"{summary['activity_types']} activity types.", "",
         "## Chosen blueprints", "",
         f"- Chosen blueprints replayed: **{bp['blueprints']}**",
         f"- Chosen activities: **{bp['chosen_activities']}** ({bp['distinct_activity_types']} distinct types)",
         f"- Mapped to a (template, mode): **{bp['mapped']}**",
         f"- Unsupported / unmapped: **{bp['unmapped_unsupported']}**",
         f"- Off-grade: **{bp['off_grade']}**",
         f"- Blueprints fully mapped: **{bp['blueprints_fully_mapped']} / {bp['blueprints']}**",
         f"- Templates used: {json.dumps(bp['templates_used'])}",
         f"- By grade: {json.dumps(bp['by_grade'])}",
         f"- All offered blueprints (A/B/C) activities: {json.dumps(bp['all_offered_blueprints_activities'])}", "",
         "## Delivered content.json products", "",
         f"- Products replayed: **{pr['packets']}** ({json.dumps(pr['grades'])})",
         f"- Activities: **{pr['activities']}**",
         f"- Packets clean (no errors at all): **{pr['packets_clean']}**",
         f"- Packets clean ignoring legacy direction wording: **{pr['packets_clean_ignoring_direction']}**",
         f"- Packets clean ignoring direction wording and legacy off-grade pages: "
         f"**{pr['packets_clean_ignoring_direction_and_off_grade']}**",
         f"- Packets using legacy aliases / shapes (normalizable): **{pr['packets_with_legacy_shapes_or_aliases']}**",
         f"- Activities with any error: **{pr['activities_with_errors']}**; excluding direction wording: "
         f"**{pr['activities_with_content_errors_excl_direction']}**",
         f"- Validation latency per packet (ms): {json.dumps(pr['latency_ms'])}", "",
         "### Error counts by code", ""]
    for k, v in pr["error_counts_by_code"].items():
        L.append(f"- `{k}`: {v} (packets affected: {pr['packets_affected_by_code'].get(k, 0)}; "
                 f"types: {json.dumps(pr['error_types_by_code'].get(k, {}))})")
    L += ["", "### Legacy aliases / shapes (not errors)", ""]
    for k, v in pr["legacy_counts_by_code"].items():
        L.append(f"- `{k}`: {v}")
    L += ["", "### Warnings", ""]
    for k, v in pr["warning_counts_by_code"].items():
        L.append(f"- `{k}`: {v}")
    if pr["unmapped_clipart_keys"]:
        L += ["", f"### Unmapped clipart keys: {json.dumps(pr['unmapped_clipart_keys'])}"]
    L += ["", "### Examples", ""]
    for k, v in pr["examples"].items():
        L.append(f"- {k}")
        for e in v:
            L.append(f"  - {e['product']} ({e['grade']}) {e['field']}: {e['message']}")
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default="/tmp/v2_m1/corpus")
    ap.add_argument("--out", default="/tmp/v2_m1/replay")
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    bp = replay_blueprints(chosen_blueprints(a.corpus))
    pr = replay_products(delivered_products(a.corpus), known_clipart())
    summary = R.summary()
    with open(os.path.join(a.out, "replay_m1.json"), "w") as fh:
        json.dump({"registry": summary, "blueprints": bp, "products": pr}, fh, indent=1)
    with open(os.path.join(a.out, "REPLAY_M1.md"), "w") as fh:
        fh.write(to_markdown(bp, pr, summary))
    print(json.dumps({"registry": summary, "blueprints": {k: v for k, v in bp.items() if k != "problems"},
                      "products": {k: v for k, v in pr.items() if k != "examples"}}, indent=1))


if __name__ == "__main__":
    main()
