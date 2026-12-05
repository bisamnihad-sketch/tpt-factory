"""Per-build and per-account resource/cost metering."""
from __future__ import annotations

import glob
import json
import os
import re
import time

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



_IMAGE_INDEX = {"at": 0.0, "meta": {}, "results": {}}
_SKIP_PARTS = ("/heal-test/", "/cbc-test/", "/backup")


def _norm_slug(name: str) -> str:
    name = os.path.basename((name or "").rstrip("/"))
    for pref in ("products-", "build-"):
        if name.startswith(pref):
            name = name[len(pref):]
    return name


def _order_roots() -> list[str]:
    roots = ["/opt/tpt/TPT/orders"]
    roots += glob.glob("/opt/tpt/workspaces/*/orders")
    roots += glob.glob("/opt/tpt/workspaces/*/project/orders")
    return [r for r in roots if os.path.isdir(r)]


def _image_index() -> tuple[dict, dict]:
    now = time.time()
    if _IMAGE_INDEX["meta"] or _IMAGE_INDEX["results"]:
        if now - _IMAGE_INDEX["at"] < 60:
            return _IMAGE_INDEX["meta"], _IMAGE_INDEX["results"]
    meta: dict[str, list[str]] = {}
    for p in glob.glob("/opt/tpt/**/meta.json", recursive=True):
        try:
            data = json.loads(open(p, encoding="utf-8").read())
        except Exception:
            continue
        if not isinstance(data, dict) or not data.get("order_id"):
            continue
        log = os.path.join(os.path.dirname(p), "generation-log.jsonl")
        if os.path.isfile(log):
            meta.setdefault(str(data["order_id"]), []).append(log)
    results: dict[str, dict] = {}
    for root in _order_roots():
        for p in glob.glob(os.path.join(root, "*.done.json")) + glob.glob(os.path.join(root, "*.failed.json")):
            oid = os.path.basename(p).split(".", 1)[0]
            if oid in results and p.endswith(".failed.json"):
                continue
            try:
                data = json.loads(open(p, encoding="utf-8").read())
            except Exception:
                continue
            if isinstance(data, dict):
                results[oid] = data
    _IMAGE_INDEX["at"] = now
    _IMAGE_INDEX["meta"] = meta
    _IMAGE_INDEX["results"] = results
    return meta, results


def _log_score(path: str, slug: str) -> int:
    score = 0
    if any(part in path for part in _SKIP_PARTS):
        score -= 50
    if "/_archive/" in path:
        score -= 20
    if slug and _norm_slug(os.path.dirname(path)) == slug:
        score += 30
    if "/products/" in path:
        score += 5
    if "/build/" in path:
        score += 3
    return score


def resolve_build_images(build_id: str, stored, status: str = "") -> int | None:
    """Images generated for one build.

    The builds.images column is often NULL, and sometimes 0 even when the
    product's generation log has entries. Prefer that log. A failed or stopped
    build with no log counts as 0. A finished build with no log stays unknown.
    """
    meta, results = _image_index()
    data = results.get(build_id) or {}
    folder = str(data.get("output_folder") or "") if isinstance(data, dict) else ""
    slug = ""
    if isinstance(data, dict):
        slug = str(data.get("output_slug") or data.get("slug") or "")
    if folder and not os.path.isabs(folder):
        folder = os.path.join("/opt/tpt/TPT", folder)
    if not slug and folder:
        slug = _norm_slug(folder)

    chosen = ""
    out_log = os.path.join(folder, "generation-log.jsonl") if folder else ""
    if out_log and os.path.isfile(out_log):
        chosen = out_log
    else:
        cands = list(dict.fromkeys(meta.get(build_id) or []))
        if slug:
            matched = [p for p in cands if _norm_slug(os.path.dirname(p)) == slug]
            if matched:
                cands = matched
            elif cands:
                # Order id was copied onto other products. Do not guess.
                slugs = {_norm_slug(os.path.dirname(p)) for p in cands}
                if len(slugs) > 1:
                    cands = []
        elif cands:
            slugs = {_norm_slug(os.path.dirname(p)) for p in cands}
            if len(slugs) > 1:
                cands = []
        if cands:
            chosen = sorted(cands, key=lambda p: _log_score(p, slug), reverse=True)[0]

    if chosen:
        return _count_generated_images(chosen)
    if stored is not None:
        try:
            stored_n = int(stored)
        except (TypeError, ValueError):
            stored_n = None
        if stored_n:
            return stored_n
        if stored_n == 0 and status in ("failed", "stopped"):
            return 0
        if stored_n == 0 and not folder:
            # Recorded zero with no product folder: treat as no images.
            return 0
    if status in ("failed", "stopped"):
        return 0
    return None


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
        " COALESCE(SUM(tokens), 0) total_tokens,"
        " AVG(CASE WHEN started_at IS NOT NULL AND ended_at IS NOT NULL"
        "     THEN (julianday(ended_at) - julianday(started_at)) * 1440.0 END) avg_duration_min"
        " FROM builds WHERE user_id = ?",
        (user_id,),
    ) or {}
    image_total = 0
    image_known = 0
    for b in db.rows("SELECT id, status, images FROM builds WHERE user_id = ?", (user_id,)):
        resolved = resolve_build_images(b["id"], b.get("images"), b.get("status") or "")
        if resolved is None:
            continue
        image_total += resolved
        image_known += 1
    return {
        "total_builds": int(row.get("total_builds") or 0),
        "done_builds": int(row.get("done_builds") or 0),
        "failed_builds": int(row.get("failed_builds") or 0),
        "total_images": image_total if image_known else None,
        "total_tokens": int(row.get("total_tokens") or 0),
        "avg_duration_min": round(float(row.get("avg_duration_min") or 0.0), 1),
    }
