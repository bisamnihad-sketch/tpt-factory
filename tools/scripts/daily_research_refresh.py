#!/usr/bin/env python3
"""Daily automated research refresh for iTPT Control Center (itpt.merchflow.cloud).

1. Pulls fresh Algolia Top-300 searches -> control-center/data/top_searches.json.
2. Pulls configured grade & seasonal seeds -> control-center/data/pulls/<timestamp>.json.
3. Syncs any matching page-1 browse signals from this workspace's own
   control-center/data/research_signals.db (migrated out of the retired
   tpt.merchflow.cloud project on 2026-11-15) into control-center/data/term_signals.json
   (including median_price, totalCount, median_evals, max_evals).
4. Runs live TpT verification (tpt_check.check) on up to --check-limit top unchecked/stale terms.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "control-center"))
sys.path.insert(0, str(ROOT / "tools"))

import server  # type: ignore  # noqa: E402
import tpt_check  # type: ignore  # noqa: E402

# Note: this script used to read the shared signals DB from the retired
# tpt.merchflow.cloud project (/opt/tpt-control-center). That project was removed
# on 2026-11-15; the DB was migrated into this control-center's data/ folder, so
# the path is now resolved relative to ROOT and falls back to the local copy.
SHARED_SIGNALS_DB = Path(os.environ.get("ITPT_SHARED_SIGNALS_DB")
                         or (ROOT / "control-center" / "data" / "research_signals.db"))


def sync_shared_signals() -> int:
    if not SHARED_SIGNALS_DB.is_file():
        return 0
    sigs = server.rj(server.SIG_P, {}) or {}
    added = 0
    try:
        conn = sqlite3.connect(str(SHARED_SIGNALS_DB), timeout=5)
        rows = conn.execute("SELECT term, signal_json, fetched_at FROM signals").fetchall()
        for term, sjson, fetched_at in rows:
            term = (term or "").strip().lower()
            if not term or server.rule(term):
                continue
            try:
                d = json.loads(sjson)
            except Exception:
                continue
            total = d.get("total")
            med = d.get("median_evals")
            mx = d.get("max_evals")
            if total is None or med is None:
                continue
            iso_ts = dt.datetime.fromtimestamp(float(fetched_at), dt.timezone.utc).isoformat(timespec="seconds")
            existing = sigs.get(term) or {}
            if existing.get("received_at", "") >= iso_ts and existing.get("median_price") is not None:
                continue
            sig_in = {
                "term": term,
                "totalCount": total,
                "median_evals": med,
                "max_evals": mx,
                "sample_size": d.get("sample_size") or 24,
                "rated_count": d.get("rated_count") or 0,
                "median_price": d.get("median_price"),
                "url": server.browse_url(term),
                "fetched_at": iso_ts,
                "received_at": iso_ts,
            }
            v, checks = tpt_check.verdict_from_signal(sig_in)
            sig_in["verdict"] = v
            sig_in["checks"] = checks
            sigs[term] = sig_in
            added += 1
        if added:
            server.wj(server.SIG_P, sigs)
    except Exception as e:
        print(f"shared signal sync warning: {e}", file=sys.stderr)
    return added


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check-limit", type=int, default=10, help="Max unchecked terms to deep-check per run")
    ap.add_argument("--quick", action="store_true", help="Use page-1 quick check instead of 3-product deep check")
    args = ap.parse_args(argv)

    t0 = time.time()
    code, top_res = server.top_pull_popular()
    ref_res = server.refresh()
    synced = sync_shared_signals()

    # Clear old check_failures and verify top unchecked/failed terms
    rows = server.terms().get("rows", [])
    candidates = [r["term"] for r in rows if not r.get("blocked") and (r.get("check_failed") or not r.get("verdict") or r.get("stale"))]
    checked_ok = 0
    checked_fail = 0
    seen_p = os.path.join(server.DATA, "seen_terms.json")
    fail_p = os.path.join(server.DATA, "check_failures.json")
    today = time.strftime("%Y-%m-%d")

    for term in candidates[: max(0, args.check_limit)]:
        try:
            rec = tpt_check.check(term, quick=args.quick)
            rec["date"] = today
            rec["source"] = tpt_check.SOURCE
            if not rec.get("check_failed"):
                seen = server.rj(seen_p, {}) or {}
                seen[term] = rec
                server.wj(seen_p, seen)
                fails = server.rj(fail_p, {}) or {}
                if term in fails:
                    fails.pop(term, None)
                    server.wj(fail_p, fails)
                checked_ok += 1
            else:
                checked_fail += 1
        except Exception:
            checked_fail += 1
        time.sleep(1.5)

    final_rows = server.terms().get("rows", [])
    verdicts = {}
    for r in final_rows:
        v = r.get("verdict") or "UNCHECKED"
        verdicts[v] = verdicts.get(v, 0) + 1

    summary = {
        "ok": code == 200 and bool(ref_res.get("ok")),
        "elapsed_s": round(time.time() - t0, 1),
        "top_pulled": top_res.get("count"),
        "seed_counts": ref_res.get("counts"),
        "shared_signals_synced": synced,
        "deep_checked_ok": checked_ok,
        "deep_checked_fail": checked_fail,
        "total_terms": len(final_rows),
        "verdicts": verdicts,
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
