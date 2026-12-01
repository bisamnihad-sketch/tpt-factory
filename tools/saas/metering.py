"""Per-build and per-account resource/cost metering."""
from __future__ import annotations

import json
import os
import re

from . import db

_TOKEN_LINE_RX = re.compile(
    r"(?:total_tokens|tokens_used|total tokens)\s*[:=]\s*([0-9][0-9,]*)",
    re.IGNORECASE,
)


def _count_generated_images(log_path: str) -> int:
    if not log_path or not os.path.isfile(log_path):
        return 0
    count = 0
    try:
        with open(log_path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except Exception:
                    continue
                # Count actual generated assets; cached reuses cost $0
                if rec.get("cached") is True or rec.get("source") == "cache":
                    continue
                if rec.get("status") in ("error", "failed") and not rec.get("generated"):
                    continue
                count += 1
    except OSError:
        return 0
    return count


def _progress_seconds(proj: str, oid: str) -> float:
    if not proj or not oid:
        return 0.0
    p = os.path.join(proj, "orders", f"{oid}.progress.json")
    if not os.path.isfile(p):
        return 0.0
    try:
        data = json.loads(open(p, encoding="utf-8").read())
        return round(sum(float(t.get("elapsed_s") or 0.0) for t in (data.get("timings") or [])), 1)
    except Exception:
        return 0.0


def _extract_tokens(log_path: str) -> int | None:
    if not log_path or not os.path.isfile(log_path):
        return None
    try:
        with open(log_path, "rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - 16384))
            tail = fh.read().decode("utf-8", "replace")
    except OSError:
        return None
    matches = _TOKEN_LINE_RX.findall(tail)
    if not matches:
        return None
    try:
        return int(matches[-1].replace(",", ""))
    except ValueError:
        return None


def collect_build_metrics(proj: str, oid: str, result: dict | None = None, log_path: str = "") -> dict:
    """Measure images generated, stage duration, and reported tokens for one build."""
    res = result or {}
    candidates = []
    out_dir = str(res.get("output_folder") or "").strip()
    if out_dir:
        candidates.append(os.path.join(out_dir, "generation-log.jsonl"))
        slug = os.path.basename(out_dir.rstrip("/"))
        if slug and proj:
            candidates.append(os.path.join(proj, "build", slug, "generation-log.jsonl"))
    if proj and oid:
        order_file = os.path.join(proj, "orders", f"{oid}.json")
        if os.path.isfile(order_file):
            try:
                o = json.loads(open(order_file, encoding="utf-8").read())
                slug = str(o.get("output_slug") or "").strip()
                if slug:
                    candidates.append(os.path.join(proj, "build", slug, "generation-log.jsonl"))
            except Exception:
                pass
    images = 0
    for cand in candidates:
        if os.path.isfile(cand):
            images = _count_generated_images(cand)
            break
    return {
        "images": images,
        "tokens": _extract_tokens(log_path),
        "stage_seconds": _progress_seconds(proj, oid),
    }


def user_metrics(user_id: str) -> dict:
    """Aggregate build counts, images, tokens, and average build duration for one account."""
    if not user_id:
        return {
            "total_builds": 0,
            "done_builds": 0,
            "failed_builds": 0,
            "total_images": 0,
            "total_tokens": 0,
            "avg_duration_min": 0.0,
        }
    row = db.row(
        "SELECT COUNT(*) total_builds,"
        " SUM(CASE WHEN status = 'done' THEN 1 ELSE 0 END) done_builds,"
        " SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) failed_builds,"
        " COALESCE(SUM(images), 0) total_images,"
        " COALESCE(SUM(tokens), 0) total_tokens,"
        " AVG(CASE WHEN started_at IS NOT NULL AND ended_at IS NOT NULL"
        "     THEN (julianday(ended_at) - julianday(started_at)) * 1440.0 END) avg_duration_min"
        " FROM builds WHERE user_id = ?",
        (user_id,),
    ) or {}
    return {
        "total_builds": int(row.get("total_builds") or 0),
        "done_builds": int(row.get("done_builds") or 0),
        "failed_builds": int(row.get("failed_builds") or 0),
        "total_images": int(row.get("total_images") or 0),
        "total_tokens": int(row.get("total_tokens") or 0),
        "avg_duration_min": round(float(row.get("avg_duration_min") or 0.0), 1),
    }
