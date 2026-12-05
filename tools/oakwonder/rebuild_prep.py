"""Clone an existing product/build into build/<new_slug> for a targeted rebuild.

  tools/ow rebuild_prep <old_slug> <new_slug> [--order <id>]

Copies content.json, art/clean/, qa/pages.json (keeping SHA-verified vision verdicts),
qa/marketing.json, hi/, marketing/, and listing.md into build/<new_slug>/, updates the
slug and order_id, and writes build/<new_slug>/rebuild_plan.json listing only the
corrupted/failed pages, grade offenders, or title-rule mismatches so passing pages and
art are never rebuilt from scratch.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from . import mqa
from .common import ROOT

COPY_DIRS = ("art", "hi", "marketing", "qa")
COPY_FILES = (
    "art_plan.json",
    "brief.json",
    "content.json",
    "generation-log.jsonl",
    "listing.md",
    "listing.json",
    "marketing-coral.json",
    "marketing.json",
    "meta.json",
    "samples.html",
    "samples.pdf",
)


def _rj(p: Path, default=None):
    if not p.is_file():
        return default
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def _wj(p: Path, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")


def _copy_if_missing(src: Path, dst: Path):
    if not src.exists() or dst.exists():
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        shutil.copytree(src, dst, dirs_exist_ok=True)
    else:
        shutil.copy2(src, dst)


def prepare(old_slug: str, new_slug: str, order_id: str | None = None, root: Path | None = None) -> dict:
    base = Path(root or ROOT)
    b_old = base / "build" / old_slug
    p_old = base / "products" / old_slug
    if not b_old.is_dir() and not p_old.is_dir():
        raise SystemExit(f"neither build/{old_slug} nor products/{old_slug} exists in {base}")

    dst = base / "build" / new_slug
    dst.mkdir(parents=True, exist_ok=True)

    # 1. Copy directories and files from build/<old_slug> first, then fallback to products/<old_slug>
    for src_root in (b_old, p_old):
        if not src_root.is_dir():
            continue
        for dname in COPY_DIRS:
            sdir = src_root / dname
            if sdir.is_dir():
                shutil.copytree(sdir, dst / dname, dirs_exist_ok=True)
        for fname in COPY_FILES:
            _copy_if_missing(src_root / fname, dst / fname)
        for col in src_root.glob("_colored_*.png"):
            _copy_if_missing(col, dst / col.name)
        for mfile in ("cover.png", "cover-page.png", "thumb-1.png", "thumb-2.png", "thumb-3.png", "thumb-4.png"):
            _copy_if_missing(src_root / mfile, dst / "marketing" / mfile)

    # Copy existing PDF as draft.pdf if qa/draft.pdf is missing so page hashes stay aligned
    old_pdf = (b_old / f"{old_slug}-packet.pdf") if (b_old / f"{old_slug}-packet.pdf").is_file() else (p_old / f"{old_slug}-packet.pdf")
    if old_pdf.is_file():
        _copy_if_missing(old_pdf, dst / "qa" / "draft.pdf")

    # 2. Rewrite slug and order_id in JSON state files
    content = _rj(dst / "content.json", {}) or {}
    if content:
        content["slug"] = new_slug
        content["rebuild_of"] = old_slug
        if order_id:
            content["order_id"] = order_id
        _wj(dst / "content.json", content)

    meta = _rj(dst / "meta.json", {}) or {}
    if meta:
        meta["slug"] = new_slug
        if order_id:
            meta["order_id"] = order_id
        _wj(dst / "meta.json", meta)

    pages_qa = _rj(dst / "qa" / "pages.json", None)
    if pages_qa:
        pages_qa["slug"] = new_slug
        if order_id:
            pages_qa["order_id"] = order_id
        _wj(dst / "qa" / "pages.json", pages_qa)

    mk_qa = _rj(dst / "qa" / "marketing.json", None)
    if mk_qa:
        mk_qa["slug"] = new_slug
        _wj(dst / "qa" / "marketing.json", mk_qa)

    # 3. Diagnose corrupted/failed pages, grade offenders, and title-rule issues
    toc = meta.get("TOC") or []
    keymap = {int(k): int(v) for k, v in (meta.get("KEYMAP") or {}).items()}
    rev_keymap = {v: k for k, v in keymap.items()}
    page_to_act_idx = {int(p): i + 1 for i, (p, *_) in enumerate(toc)}

    corrupted_pdf_pages = []
    bad_act_indices = set()

    if pages_qa and isinstance(pages_qa.get("pages"), list):
        for e in pages_qa["pages"]:
            n = int(e["n"])
            failed_checks = [c["check"] for c in (e.get("auto") or []) if not c.get("ok")]
            v = e.get("vision") or {}
            v_fail = v.get("verdict") == "fail"
            if not e.get("ok") or failed_checks or v_fail:
                act_p = n if n in page_to_act_idx else rev_keymap.get(n)
                act_idx = page_to_act_idx.get(act_p) if act_p else None
                if act_idx:
                    bad_act_indices.add(act_idx)
                corrupted_pdf_pages.append({
                    "page": n,
                    "kind": e.get("kind"),
                    "title": e.get("title"),
                    "activity_index": act_idx,
                    "failed_checks": failed_checks,
                    "vision_verdict": v.get("verdict"),
                    "vision_note": v.get("note"),
                })

    grade_qa = _rj(dst / "qa" / "grade.json", None)
    grade_offenders = []
    grade_items = (
        grade_qa.get("activities")
        if isinstance((grade_qa or {}).get("activities"), list)
        else (grade_qa or {}).get("pages")
    )
    if grade_qa and isinstance(grade_items, list):
        for g in grade_items:
            if g.get("verdict") in ("adjust", "relabel"):
                idx = int(g.get("i") or 0)
                if idx:
                    bad_act_indices.add(idx)
                grade_offenders.append({
                    "activity_index": idx,
                    "title": g.get("title"),
                    "verdict": g.get("verdict"),
                    "why": g.get("why"),
                })

    listing_md = (dst / "listing.md").read_text(encoding="utf-8") if (dst / "listing.md").is_file() else ""
    title_rule_issues = mqa.title_rule(
        content,
        [content.get("title", ""), content.get("term", ""), mqa.listing_title(listing_md)],
    ) if content else []

    non_writing_activities = []
    if any("writing pages" in iss for iss in title_rule_issues):
        for i, a in enumerate(content.get("activities") or [], 1):
            if not mqa._is_writing(a):
                non_writing_activities.append({
                    "activity_index": i,
                    "pdf_page": i + 3,
                    "title": a.get("title"),
                    "type": a.get("type"),
                    "kind": a.get("kind"),
                })

    corrupted_marketing = []
    if mk_qa and isinstance(mk_qa.get("assets"), list):
        for a in mk_qa["assets"]:
            if not a.get("ok"):
                corrupted_marketing.append({
                    "asset": a.get("asset"),
                    "failed_checks": [c["check"] for c in (a.get("auto") or []) if not c.get("ok")],
                    "vision_verdict": (a.get("vision") or {}).get("verdict"),
                    "vision_note": (a.get("vision") or {}).get("note"),
                })

    total_acts = len(content.get("activities") or [])
    intact_activities = [i for i in range(1, total_acts + 1) if i not in bad_act_indices]

    plan = {
        "old_slug": old_slug,
        "new_slug": new_slug,
        "order_id": order_id,
        "build_dir": str(dst),
        "total_activities": total_acts,
        "corrupted_pdf_pages": corrupted_pdf_pages,
        "grade_offenders": grade_offenders,
        "title_rule_issues": title_rule_issues,
        "non_writing_activities": non_writing_activities,
        "corrupted_marketing": corrupted_marketing,
        "intact_activities": intact_activities,
    }
    _wj(dst / "rebuild_plan.json", plan)
    return plan


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Clone a product/build into build/<new_slug> for targeted page rebuild.")
    ap.add_argument("old_slug")
    ap.add_argument("new_slug")
    ap.add_argument("--order", default=None)
    args = ap.parse_args(argv)
    plan = prepare(args.old_slug, args.new_slug, order_id=args.order)
    print(json.dumps(plan, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
