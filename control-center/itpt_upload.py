"""Owner-only iTPT Upload inventory: multi-source, persisted metadata.

Collects Oak & Wonder Studio products from the canonical owner workspace,
deduplicates matching records across sources, preserves multi-values, and
filters the iTPT Upload view to finished upload-ready, queued/running upload,
saved draft, and published items (excluding planned, building, incomplete, and
rejected items) before computing grade/niche/theme counts and search.
Never invents classifications from titles, slugs, or renderers, never equates
niche with theme, and never publishes.
"""
from __future__ import annotations

import json
import os
import re
import time

import products as PR
from saas import db as SDB
from saas import users as SU
from saas import workspaces as WS

UNTAGGED = "Untagged"
UNTAGGED_FILTER = "__untagged__"

_GRADE_SYNONYMS = {
    "prek": "PreK",
    "pre-k": "PreK",
    "pre k": "PreK",
    "preschool": "PreK",
    "prekindergarten": "PreK",
    "pre-kindergarten": "PreK",
    "pk": "PreK",
    "k": "K",
    "kinder": "K",
    "kindergarten": "K",
    "1": "1st",
    "1st": "1st",
    "1st grade": "1st",
    "first": "1st",
    "first grade": "1st",
    "grade 1": "1st",
    "2": "2nd",
    "2nd": "2nd",
    "2nd grade": "2nd",
    "second": "2nd",
    "second grade": "2nd",
    "grade 2": "2nd",
    "3": "3rd",
    "3rd": "3rd",
    "3rd grade": "3rd",
    "third": "3rd",
    "third grade": "3rd",
    "grade 3": "3rd",
}
_GRADE_ORDER = {"PreK": 0, "K": 1, "1st": 2, "2nd": 3, "3rd": 4}
_SLUG_RX = re.compile(r"^[a-z0-9][a-z0-9._-]{0,120}$", re.I)


def _rj(path: str, default=None):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def _as_dict(val) -> dict:
    return val if isinstance(val, dict) else {}


def _as_seq(val) -> list | tuple:
    return val if isinstance(val, (list, tuple)) else ()


def _clean_slug(raw: str | None) -> str | None:
    s = str(raw or "").strip()
    if not s or not _SLUG_RX.match(s):
        return None
    return PR.ALIASES.get(s, s)


def _extract_strs(val) -> list[str]:
    if val is None or isinstance(val, (bool, dict)):
        return []
    if isinstance(val, (list, tuple, set)):
        out = []
        for item in val:
            out.extend(_extract_strs(item))
        return out
    s = str(val).strip()
    return [s] if s else []


def _dedupe_ci(values: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for raw in values:
        s = str(raw or "").strip()
        if not s:
            continue
        key = s.casefold()
        if key not in seen:
            seen.add(key)
            out.append(s)
    return out


def _norm_grade(raw: str) -> str:
    s = re.sub(r"\s+", " ", str(raw or "").strip())
    if not s:
        return ""
    return _GRADE_SYNONYMS.get(s.lower(), s)


def _grade_sort_key(g: str) -> tuple[int, str]:
    return (_GRADE_ORDER.get(g, 99), g.casefold())


def _parse_listing_md_full(text: str) -> dict:
    parsed = PR.parse_listing_md(text) or {}
    m = re.search(r"\*\*Skills?[^*]*\*\*\s*:?\s*(.+)", text, re.I)
    if m:
        parsed["skills"] = [x.strip(" -*") for x in re.split(r"[,;\n]", m.group(1)) if x.strip(" -*")]
    m = re.search(r"\*\*Niches?[^*]*\*\*\s*:?\s*(.+)", text, re.I)
    if m:
        parsed["niches"] = [x.strip(" -*") for x in re.split(r"[,;\n]", m.group(1)) if x.strip(" -*")]
    m = re.search(r"\*\*Themes?[^*]*\*\*\s*:?\s*(.+)", text, re.I)
    if m:
        parsed["themes"] = [x.strip(" -*") for x in re.split(r"[,;\n]", m.group(1)) if x.strip(" -*")]
    return parsed


def _read_folder_sources(folder_path: str) -> dict:
    """Read persisted metadata files from one products/<slug> or build/<slug> dir."""
    if not os.path.isdir(folder_path):
        return {}
    files = sorted(
        f for f in os.listdir(folder_path)
        if not f.startswith(".") and os.path.isfile(os.path.join(folder_path, f))
    )
    pdfs = [f for f in files if f.lower().endswith(".pdf")]
    pdf = PR._pick(pdfs, r"packet", r"letter", r"^(?!.*preview).*") if pdfs else None
    cover = PR._pick(files, r"^cover\.(png|jpe?g)$", r"cover.*\.(png|jpe?g)$")
    thumb = PR._pick(files, r"^thumb-?1\.(png|jpe?g)$", r"thumb.*\.(png|jpe?g)$") or cover
    lm = {}
    if "listing.md" in files:
        try:
            with open(os.path.join(folder_path, "listing.md"), encoding="utf-8", errors="ignore") as fh:
                lm = _parse_listing_md_full(fh.read())
        except Exception:
            lm = {}
    return {
        "files": files,
        "pdf": pdf,
        "cover": cover,
        "thumb": thumb,
        "product": _as_dict(_rj(os.path.join(folder_path, "product.json"), {})),
        "content": _as_dict(_rj(os.path.join(folder_path, "content.json"), {})),
        "brief": _as_dict(_rj(os.path.join(folder_path, "brief.json"), {})),
        "meta": _as_dict(_rj(os.path.join(folder_path, "meta.json"), {})),
        "listing": _as_dict(_rj(os.path.join(folder_path, "listing.json"), {})),
        "listing_md": lm,
        "qa_pages": _rj(os.path.join(folder_path, "qa", "pages.json"), None),
        "qa_marketing": _rj(os.path.join(folder_path, "qa", "marketing.json"), None),
        "upload_status": _rj(os.path.join(folder_path, "upload-status.json"), None),
        "has_listing_json": "listing.json" in files,
        "has_listing_md": "listing.md" in files,
    }


def _tpt_state_readonly(
    folder_path: str | None,
    q_job: dict | None = None,
    queue_position: int | None = None,
) -> dict:
    """Read-only TpT status from upload-status.json and SQLite queue row (no network)."""
    st = _as_dict(_rj(os.path.join(folder_path, "upload-status.json"), None)) if folder_path else {}
    job = _as_dict(_rj(PR._job_path(folder_path), {})) if folder_path else {}
    running = bool(job.get("pid") and PR._alive(job["pid"]))
    queued = False
    queue_id = None
    if isinstance(q_job, dict):
        qs = q_job.get("status")
        if qs == "uploading":
            running = bool(q_job.get("pid") and PR._alive(q_job["pid"])) or running
            queue_id = q_job.get("id")
        elif qs == "queued":
            queued = True
            queue_id = q_job.get("id")
    saved = _as_dict(st.get("saved_check")).get("url") or st.get("url") or ""
    m = re.search(r"editNext/(\d+)", saved)
    item = m.group(1) if m else (st.get("item_id") or st.get("storefront_item_id") or None)
    skipped = [x for x in _as_seq(st.get("skipped")) if not str(x).startswith("PDF file already")]
    state = st.get("status")
    if running:
        state = "running"
    elif queued and not state:
        state = "queued"
    elif not state and isinstance(q_job, dict) and q_job.get("status") == "failed":
        state = "upload_failed"
    return {
        "state": state,
        "at": st.get("at") or st.get("storefront_checked_at"),
        "running": running,
        "queued": queued,
        "queue_id": queue_id,
        "queue_position": queue_position if queued else None,
        "item_id": item,
        "storefront_live": bool(st.get("storefront_live")),
        "storefront_url": st.get("storefront_url"),
        "url": ("https://www.teacherspayteachers.com/itemsDigital/editNext/%s" % item) if item else None,
        "skipped": skipped,
        "error": st.get("error") or (q_job.get("error") if isinstance(q_job, dict) and q_job.get("status") == "failed" else None),
    }


def _superseded_slug(slug: str | None, prod_slugs: set[str]) -> str | None:
    if not slug:
        return None
    m = re.match(r"^(.*)-v(\d+)$", slug)
    if m:
        cand = f"{m.group(1)}-v{int(m.group(2)) + 1}"
    else:
        cand = f"{slug}-v2"
    return cand if cand in prod_slugs else None


def _upload_readiness(
    *,
    slug: str | None,
    in_products: bool,
    in_build: bool,
    status: str | None,
    order_status: str | None,
    has_pdf: bool,
    has_listing: bool,
    qa_passed,
    page_check: str | None,
    marketing_check: str | None,
    tpt: dict,
    prod_slugs: set[str],
) -> tuple[bool, str, str | None]:
    """Evaluate existing TpT private-draft readiness and duplicate guards."""
    if tpt.get("storefront_live"):
        return False, "live", None
    if tpt.get("state") in ("draft_verified_inactive", "draft_saved_inactive"):
        return False, "draft", None
    if tpt.get("running"):
        return False, "running", None
    if tpt.get("queued"):
        return False, "queued", None

    if not in_products:
        if in_build:
            detail = f" ({order_status})" if order_status else " (not in products/)"
            return False, "not_ready", f"In build only{detail}"
        detail = f" ({order_status})" if order_status else ""
        return False, "not_ready", f"Not built yet{detail}" if order_status else "Planned only (not built yet)"

    newer = _superseded_slug(slug, prod_slugs)
    if newer:
        return False, "not_ready", f"Superseded by {newer}"

    if status == "Not approved":
        return False, "not_ready", "Status is Not approved"

    if not has_pdf and not has_listing:
        return False, "not_ready", "Missing PDF & listing.json"

    reasons: list[str] = []
    if not has_pdf:
        reasons.append("Missing PDF")
    if not has_listing:
        reasons.append("Missing listing.json")
    if not reasons:
        if qa_passed is False or page_check == "fail":
            reasons.append("Page QA failed")
        elif page_check == "awaiting_vision":
            reasons.append("Page QA awaiting check")
        elif page_check != "pass":
            reasons.append("Page QA not passed")

        if marketing_check == "fail":
            reasons.append("Marketing QA failed")
        elif marketing_check == "awaiting_vision":
            reasons.append("Marketing QA awaiting check")
        elif marketing_check != "pass":
            reasons.append("Marketing QA not passed")

    if reasons:
        return False, "not_ready", "; ".join(reasons)
    return True, "ready", None


def resolve_owner_workspace(user: dict | None) -> tuple[dict, dict]:
    """Enforce owner/admin role and return canonical (owner_user, workspace_paths)."""
    if not user or not WS.is_owner(user):
        raise PermissionError("Owner only.")
    canonical = SU.owner() or user
    return canonical, WS.for_user(canonical)


def _owner_ids(user: dict, canonical: dict) -> list[str]:
    ids: list[str] = []
    for u in (canonical, user):
        uid = (u or {}).get("id")
        if uid and uid not in ids:
            ids.append(uid)
    return ids


def _load_orders(w: dict, owner_ids: list[str]) -> list[dict]:
    """Load owner orders from data/orders.json + orders/*.json, reconciled with builds DB."""
    by_id: dict[str, dict] = {}
    order_list: list[dict] = []

    raw_orders = _rj(os.path.join(w["data"], "orders.json"), []) or []
    if isinstance(raw_orders, list):
        for o in raw_orders:
            if isinstance(o, dict) and o.get("id"):
                oid = str(o["id"])
                copy_o = dict(o)
                by_id[oid] = copy_o
                order_list.append(copy_o)

    # Reconcile authoritative SQLite builds rows if DB is initialized.
    if owner_ids:
        try:
            ph = ",".join("?" for _ in owner_ids)
            b_rows = SDB.rows(
                f"SELECT id, status, pid, log_path, started_at, ended_at, error, order_json"
                f" FROM builds WHERE user_id IN ({ph})",
                tuple(owner_ids),
            )
            for b in b_rows:
                oid = str(b.get("id") or "")
                if not oid:
                    continue
                if oid not in by_id:
                    try:
                        oj = json.loads(b.get("order_json") or "{}")
                    except Exception:
                        oj = {}
                    if isinstance(oj, dict):
                        stub = dict(oj)
                        stub.setdefault("id", oid)
                        by_id[oid] = stub
                        order_list.append(stub)
                o = by_id[oid]
                bs = b.get("status")
                cur = o.get("status")
                if bs == "queued" and cur in ("New", "Building (Hermes)", None, ""):
                    o["status"] = "Queued for build"
                elif bs == "building":
                    o["status"] = "Building (Hermes)"
                elif bs == "paused":
                    o["status"] = "Paused"
                elif bs == "done" and cur in ("New", "Queued for build", "Building (Hermes)", None, ""):
                    r = _as_dict(o.get("hermes_result"))
                    o["status"] = "Hermes done" if r.get("qa_passed") is True else "Needs review"
                elif bs == "failed" and cur in ("New", "Queued for build", "Building (Hermes)", None, ""):
                    o["status"] = "Hermes failed"
                elif bs == "stopped" and cur in ("New", "Queued for build", "Building (Hermes)", None, ""):
                    o["status"] = "Hermes stopped"
        except Exception:
            pass

    odir = w["orders"]
    if os.path.isdir(odir):
        for fn in sorted(os.listdir(odir)):
            if fn.startswith((".", "_")):
                continue
            fp = os.path.join(odir, fn)
            if not os.path.isfile(fp):
                continue
            if fn.endswith(".done.json"):
                oid = fn[:-len(".done.json")]
                dj = _as_dict(_rj(fp, {}))
                o = by_id.get(oid)
                if o is None:
                    o = {"id": oid, "status": "Hermes done" if dj.get("qa_passed") else "Needs review"}
                    by_id[oid] = o
                    order_list.append(o)
                o.setdefault("_done", dj)
            elif fn.endswith(".failed.json"):
                oid = fn[:-len(".failed.json")]
                fj = _as_dict(_rj(fp, {}))
                o = by_id.get(oid)
                if o is None:
                    o = {"id": oid, "status": "Hermes failed"}
                    by_id[oid] = o
                    order_list.append(o)
                o.setdefault("_failed", fj)
            elif fn.endswith(".progress.json"):
                oid = fn[:-len(".progress.json")]
                pj = _as_dict(_rj(fp, {}))
                o = by_id.get(oid)
                if o is None:
                    o = {"id": oid, "status": "Building (Hermes)"}
                    by_id[oid] = o
                    order_list.append(o)
                o.setdefault("_progress", pj)
            elif fn.endswith(".json"):
                oid = fn[:-len(".json")]
                oj = _rj(fp, {}) or {}
                if not isinstance(oj, dict):
                    continue
                o = by_id.get(oid)
                if o is None:
                    o = dict(oj)
                    o.setdefault("id", oid)
                    by_id[oid] = o
                    order_list.append(o)
                else:
                    for k in ("term", "grades", "niche", "niches", "theme", "themes", "skill", "skills", "output_slug", "bundle", "chosen_blueprint"):
                        if k not in o and k in oj:
                            o[k] = oj[k]

    # Attach chosen blueprint metadata if present
    bp_dir = os.path.join(w["data"], "blueprints")
    for o in order_list:
        oid = str(o.get("id") or "")
        cb = o.get("chosen_blueprint")
        if oid and cb:
            bp_doc = _as_dict(_rj(os.path.join(bp_dir, f"{oid}.json"), {}))
            bp = next((b for b in _as_seq(bp_doc.get("blueprints")) if isinstance(b, dict) and b.get("key") == cb), None)
            if bp:
                o["_blueprint"] = bp

    return order_list


def _order_slug(o: dict, slug_by_order_id: dict[str, str]) -> str | None:
    oid = str(o.get("id") or "")
    if oid and oid in slug_by_order_id:
        return slug_by_order_id[oid]
    res = _as_dict(o.get("hermes_result"))
    done = _as_dict(o.get("_done"))
    for of in (res.get("output_folder"), done.get("output_folder")):
        if isinstance(of, str) and of.strip():
            cand = _clean_slug(os.path.basename(of.rstrip("/\\")))
            if cand and cand not in ("products", "build"):
                return cand
    for raw in (
        o.get("output_slug"),
        _as_dict(o.get("bundle")).get("slug"),
        _as_dict(o.get("_progress")).get("slug"),
        _as_dict(o.get("_failed")).get("slug"),
    ):
        cand = _clean_slug(raw)
        if cand:
            return cand
    return None


def _extract_niches(docs: list[dict]) -> list[str]:
    explicit: list[str] = []
    for d in docs:
        if not isinstance(d, dict):
            continue
        for k in ("niches", "niche"):
            explicit.extend(_extract_strs(d.get(k)))
    if explicit:
        return _dedupe_ci(explicit)

    terms: list[str] = []
    for d in docs:
        if not isinstance(d, dict):
            continue
        terms.extend(_extract_strs(d.get("term")))
    return _dedupe_ci(terms)


def _extract_themes(docs: list[dict]) -> list[str]:
    """Extract distinct persisted themes strictly from theme/themes fields."""
    raw: list[str] = []
    for d in docs:
        if not isinstance(d, dict):
            continue
        for k in ("themes", "theme"):
            raw.extend(_extract_strs(d.get(k)))
    return _dedupe_ci(raw)


def _extract_grades(docs: list[dict]) -> list[str]:
    raw: list[str] = []
    for d in docs:
        if not isinstance(d, dict):
            continue
        for k in ("grades", "grade", "grade_levels", "tpt_grades"):
            raw.extend(_extract_strs(d.get(k)))
    normed = [_norm_grade(x) for x in raw]
    return _dedupe_ci([g for g in normed if g])


def _extract_activity_skills(activities) -> list[str]:
    out: list[str] = []
    for act in _as_seq(activities):
        if not isinstance(act, dict):
            continue
        act_skills = _extract_strs(act.get("skills")) + _extract_strs(act.get("skill"))
        if not act_skills:
            act_skills = _extract_strs(act.get("skill_codes")) + _extract_strs(act.get("skill_code"))
        out.extend(act_skills)
    return out


def _extract_skills(docs: list[dict], blueprint: dict | None = None) -> list[str]:
    raw: list[str] = []
    for d in docs:
        if not isinstance(d, dict):
            continue
        for k in ("skills", "skill", "skill_codes", "skill_code"):
            raw.extend(_extract_strs(d.get(k)))
        raw.extend(_extract_activity_skills(d.get("activities")))
        for toc in _as_seq(d.get("TOC")):
            if isinstance(toc, (list, tuple)) and len(toc) >= 3:
                raw.extend(_extract_strs(toc[2]))
    if isinstance(blueprint, dict):
        raw.extend(_extract_activity_skills(blueprint.get("activities")))
    return _dedupe_ci(raw)


def collect_inventory(user: dict | None) -> list[dict]:
    """Scan all owner-workspace product sources and deduplicate matching records."""
    canonical, w = resolve_owner_workspace(user)
    owner_ids = _owner_ids(user, canonical)
    ctx = PR.Ctx(w["root"], w["data"])

    removed_slugs = {
        _clean_slug(r.get("slug"))
        for r in PR.removed(ctx)
        if isinstance(r, dict) and _clean_slug(r.get("slug"))
    }

    # Upload queue rows from SQLite (without CDP network check)
    q_by_slug: dict[str, dict] = {}
    q_positions: dict[str, int] = {}
    if owner_ids:
        try:
            ph = ",".join("?" for _ in owner_ids)
            rows = SDB.rows(
                f"SELECT * FROM upload_queue WHERE user_id IN ({ph}) ORDER BY created_at DESC",
                tuple(owner_ids),
            )
            queued_rows = sorted(
                (dict(r) for r in rows if r.get("status") == "queued"),
                key=lambda r: str(r.get("created_at") or ""),
            )
            for pos, qr in enumerate(queued_rows, 1):
                qs = _clean_slug(qr.get("slug"))
                if qs and qs not in q_positions:
                    q_positions[qs] = pos
            for r in rows:
                s = _clean_slug(r.get("slug"))
                if s and s not in q_by_slug:
                    q_by_slug[s] = dict(r)
        except Exception:
            q_by_slug = {}
            q_positions = {}

    # 1. products/<slug>/
    prod_dirs: dict[str, tuple[str, dict]] = {}
    if os.path.isdir(w["products"]):
        for name in sorted(os.listdir(w["products"])):
            if name.startswith((".", "_")):
                continue
            full = os.path.join(w["products"], name)
            slug = _clean_slug(name)
            if slug and os.path.isdir(full):
                prod_dirs[slug] = (full, _read_folder_sources(full))

    # 2. build/<slug>/
    build_root = os.path.join(w["root"], "build")
    build_dirs: dict[str, tuple[str, dict]] = {}
    if os.path.isdir(build_root):
        for name in sorted(os.listdir(build_root)):
            if name.startswith((".", "_")):
                continue
            full = os.path.join(build_root, name)
            slug = _clean_slug(name)
            if slug and os.path.isdir(full):
                build_dirs[slug] = (full, _read_folder_sources(full))

    # 3. data/products.json
    meta_by_slug: dict[str, dict] = {}
    for m in _as_seq(_rj(ctx.meta_path, [])):
        if isinstance(m, dict) and m.get("id"):
            slug = _clean_slug(m.get("folder") or m["id"])
            if slug:
                meta_by_slug[slug] = m

    # 4. shared/activity_log.json (read-only)
    alog_by_slug: dict[str, dict] = {}
    alog = _as_dict(_rj(os.path.join(w["root"], "shared", "activity_log.json"), {}))
    for p in _as_seq(alog.get("products")):
        if isinstance(p, dict) and p.get("slug"):
            slug = _clean_slug(p["slug"])
            if slug:
                alog_by_slug[slug] = p

    # Map order_id -> slug from folder metadata when present
    slug_by_order_id: dict[str, str] = {}
    for slug, (_, info) in list(build_dirs.items()) + list(prod_dirs.items()):
        for doc_key in ("product", "meta", "brief", "content"):
            oid = str((info.get(doc_key) or {}).get("order_id") or "").strip()
            if oid:
                slug_by_order_id.setdefault(oid, slug)

    # 5. orders (data/orders.json + orders/*.json + builds DB)
    orders = _load_orders(w, owner_ids)
    orders_by_slug: dict[str, list[dict]] = {}
    unlinked_orders: list[dict] = []
    for o in orders:
        slug = _order_slug(o, slug_by_order_id)
        if slug:
            orders_by_slug.setdefault(slug, []).append(o)
        else:
            unlinked_orders.append(o)

    prod_slugs = set(prod_dirs)
    all_slugs = sorted(
        (prod_slugs | set(build_dirs) | set(meta_by_slug) | set(orders_by_slug))
        - (removed_slugs - prod_slugs - set(build_dirs))
    )

    items: list[dict] = []
    for slug in all_slugs:
        p_path, p_info = prod_dirs.get(slug, (None, {}))
        b_path, b_info = build_dirs.get(slug, (None, {}))
        m_row = meta_by_slug.get(slug, {})
        a_row = alog_by_slug.get(slug, {})
        rel_orders = orders_by_slug.get(slug, [])
        latest_order = rel_orders[-1] if rel_orders else None

        in_products = bool(p_path)
        in_build = bool(b_path)
        if not in_products and not in_build and not m_row:
            # Order-only record that resolved to a slug (e.g. output_slug before build dir exists)
            if latest_order and latest_order.get("status") == "Cancelled":
                continue

        sources: list[str] = []
        if in_products:
            sources.append("products")
        if in_build:
            sources.append("build")
        if m_row:
            sources.append("products.json")
        if rel_orders:
            sources.append("orders")
        if a_row:
            sources.append("activity_log")

        # Precedence for persisted metadata: products/ docs, then build/ docs, then products.json / orders / activity_log
        docs = [
            p_info.get("listing") or {},
            p_info.get("listing_md") or {},
            p_info.get("product") or {},
            p_info.get("content") or {},
            p_info.get("meta") or {},
            p_info.get("brief") or {},
            b_info.get("listing") or {},
            b_info.get("listing_md") or {},
            b_info.get("product") or {},
            b_info.get("content") or {},
            b_info.get("meta") or {},
            b_info.get("brief") or {},
            m_row,
            *[o for o in rel_orders],
            a_row,
        ]
        bp = (latest_order or {}).get("_blueprint")
        niches = _extract_niches(docs)
        themes = _extract_themes(docs)
        grades = _extract_grades(docs)
        skills = _extract_skills(docs, blueprint=bp)

        bundle_info = (latest_order or {}).get("bundle") if isinstance((latest_order or {}).get("bundle"), dict) else {}
        title = (
            (p_info.get("listing") or {}).get("title")
            or (p_info.get("listing_md") or {}).get("title")
            or (p_info.get("product") or {}).get("title")
            or (p_info.get("product") or {}).get("name")
            or (p_info.get("content") or {}).get("title")
            or (b_info.get("listing") or {}).get("title")
            or (b_info.get("listing_md") or {}).get("title")
            or (b_info.get("product") or {}).get("title")
            or (b_info.get("content") or {}).get("title")
            or (b_info.get("brief") or {}).get("title")
            or m_row.get("name")
            or m_row.get("title")
            or bundle_info.get("title")
            or (latest_order or {}).get("chosen_blueprint_name")
            or (latest_order or {}).get("term")
            or (b_info.get("brief") or {}).get("term")
            or slug.replace("-", " ").title()
        )

        qa_pages = p_info.get("qa_pages") or b_info.get("qa_pages")
        qa_mk = p_info.get("qa_marketing") or b_info.get("qa_marketing")
        done_qa = None
        for o in reversed(rel_orders):
            r = _as_dict(o.get("hermes_result")) or _as_dict(o.get("_done"))
            if "qa_passed" in r and r["qa_passed"] is not None:
                done_qa = r["qa_passed"]
                break
        pj = p_info.get("product") or b_info.get("product") or {}
        qa_passed = done_qa if done_qa is not None else pj.get("qa_passed")
        if qa_passed is None and isinstance(qa_pages, dict) and qa_pages.get("status"):
            qa_passed = qa_pages.get("status") == "pass"

        if in_products:
            status = (
                m_row.get("status")
                or (m_row.get("stage") if m_row.get("stage") in PR.STATUSES else None)
                or ("Ready for review" if qa_passed else "Draft")
            )
        elif m_row and (m_row.get("status") or m_row.get("stage")):
            status = m_row.get("status") or m_row.get("stage")
        elif latest_order and latest_order.get("status"):
            status = latest_order.get("status")
        else:
            status = "Draft (build)"

        pdf = p_info.get("pdf") or b_info.get("pdf")
        pages = None
        if isinstance(qa_pages, dict) and qa_pages.get("pages_total"):
            pages = qa_pages.get("pages_total")
        elif (p_info.get("meta") or b_info.get("meta") or {}).get("NP"):
            pages = (p_info.get("meta") or b_info.get("meta") or {}).get("NP")
        elif p_path and p_info.get("pdf"):
            pages = PR.pdf_pages(os.path.join(p_path, p_info["pdf"]))

        built_at = (
            (latest_order or {}).get("hermes_finished")
            or pj.get("built_at")
            or (latest_order or {}).get("created")
        )
        if not built_at:
            for root_dir, info in ((p_path, p_info), (b_path, b_info)):
                if root_dir and info.get("files"):
                    try:
                        built_at = PR._iso(max(os.path.getmtime(os.path.join(root_dir, f)) for f in info["files"]))
                        break
                    except OSError:
                        pass

        tpt = _tpt_state_readonly(p_path or b_path, q_by_slug.get(slug), queue_position=q_positions.get(slug))
        thumb = p_info.get("thumb") if in_products else None
        has_pdf = bool(pdf)
        has_listing = bool(p_info.get("has_listing_json") or b_info.get("has_listing_json"))
        page_check = (qa_pages or {}).get("status") if isinstance(qa_pages, dict) else None
        marketing_check = (qa_mk or {}).get("status") if isinstance(qa_mk, dict) else None
        order_status = (latest_order or {}).get("status")
        upload_ready, upload_state, not_ready_reason = _upload_readiness(
            slug=slug,
            in_products=in_products,
            in_build=in_build,
            status=status,
            order_status=order_status,
            has_pdf=has_pdf,
            has_listing=has_listing,
            qa_passed=qa_passed,
            page_check=page_check,
            marketing_check=marketing_check,
            tpt=tpt,
            prod_slugs=prod_slugs,
        )

        items.append({
            "id": slug,
            "slug": slug,
            "title": str(title).strip() or slug,
            "niches": niches,
            "themes": themes,
            "grades": grades,
            "skills": skills,
            "status": status,
            "status_editable": in_products,
            "detail_available": in_products,
            "in_products": in_products,
            "in_build": in_build,
            "sources": sources,
            "has_pdf": has_pdf,
            "has_listing": has_listing,
            "pages": pages,
            "qa_passed": qa_passed,
            "page_check": page_check,
            "marketing_check": marketing_check,
            "tpt": tpt,
            "upload_ready": upload_ready,
            "upload_state": upload_state,
            "not_ready_reason": not_ready_reason,
            "thumb": thumb,
            "built": built_at,
            "order_id": (latest_order or {}).get("id"),
            "order_status": order_status,
        })

    # Order-only items that have not resolved to any slug/folder yet
    for o in unlinked_orders:
        if o.get("status") == "Cancelled":
            continue
        oid = str(o.get("id") or "").strip()
        if not oid:
            continue
        bundle_info = o.get("bundle") if isinstance(o.get("bundle"), dict) else {}
        bp = o.get("_blueprint")
        niches = _extract_niches([o])
        themes = _extract_themes([o])
        grades = _extract_grades([o])
        skills = _extract_skills([o], blueprint=bp)
        title = (
            bundle_info.get("title")
            or o.get("chosen_blueprint_name")
            or o.get("term")
            or f"Order {oid}"
        )
        tpt_empty = {"state": None, "running": False, "queued": False}
        order_status = o.get("status")
        upload_ready, upload_state, not_ready_reason = _upload_readiness(
            slug=None,
            in_products=False,
            in_build=False,
            status=order_status or "New",
            order_status=order_status,
            has_pdf=False,
            has_listing=False,
            qa_passed=_as_dict(o.get("hermes_result")).get("qa_passed"),
            page_check=None,
            marketing_check=None,
            tpt=tpt_empty,
            prod_slugs=prod_slugs,
        )
        items.append({
            "id": f"order:{oid}",
            "slug": None,
            "title": str(title).strip(),
            "niches": niches,
            "themes": themes,
            "grades": grades,
            "skills": skills,
            "status": order_status or "New",
            "status_editable": False,
            "detail_available": False,
            "in_products": False,
            "in_build": False,
            "sources": ["orders"],
            "has_pdf": False,
            "has_listing": False,
            "pages": o.get("pages") or o.get("activity_pages"),
            "qa_passed": _as_dict(o.get("hermes_result")).get("qa_passed"),
            "page_check": None,
            "marketing_check": None,
            "tpt": tpt_empty,
            "upload_ready": upload_ready,
            "upload_state": upload_state,
            "not_ready_reason": not_ready_reason,
            "thumb": None,
            "built": o.get("hermes_finished") or o.get("created"),
            "order_id": oid,
            "order_status": order_status,
        })

    items.sort(key=lambda r: (str(r.get("built") or ""), str(r.get("title") or "").casefold()), reverse=True)
    return items


def filter_inventory(
    items: list[dict],
    niche: str = "",
    grade: str = "",
    q: str = "",
    theme: str = "",
) -> list[dict]:
    """Filter inventory items by persisted grade, niche, theme, and optional search."""
    n_want = str(niche or "").strip()
    g_want = str(grade or "").strip()
    t_want = str(theme or "").strip()
    q_want = str(q or "").strip().casefold()

    n_cf = n_want.casefold()
    t_cf = t_want.casefold()
    g_norm = _norm_grade(g_want) if g_want and g_want != UNTAGGED_FILTER else g_want

    out: list[dict] = []
    for item in items:
        niches = item.get("niches") or []
        themes = item.get("themes") or []
        grades = item.get("grades") or []

        if n_want == UNTAGGED_FILTER:
            if niches:
                continue
        elif n_want:
            if not any(n.casefold() == n_cf for n in niches):
                continue

        if g_want == UNTAGGED_FILTER:
            if grades:
                continue
        elif g_want:
            if not any(g.casefold() == g_norm.casefold() for g in grades):
                continue

        if t_want == UNTAGGED_FILTER:
            if themes:
                continue
        elif t_want:
            if not any(t.casefold() == t_cf for t in themes):
                continue

        if q_want:
            hay = " ".join([
                str(item.get("title") or ""),
                str(item.get("slug") or ""),
                str(item.get("status") or ""),
                " ".join(niches),
                " ".join(themes),
                " ".join(grades),
            ]).casefold()
            if q_want not in hay:
                continue

        out.append(item)
    return out


def group_by_niche(items: list[dict], niche: str = "") -> list[dict]:
    """Group items by persisted niche, preserving multi-values and visible Untagged items."""
    n_want = str(niche or "").strip()
    n_cf = n_want.casefold()
    buckets: dict[str, dict] = {}
    untagged: list[dict] = []

    for item in items:
        niches = item.get("niches") or []
        if not niches:
            if not n_want or n_want == UNTAGGED_FILTER:
                untagged.append(item)
            continue
        if n_want == UNTAGGED_FILTER:
            continue
        seen_item_keys: set[str] = set()
        for n in niches:
            key = n.casefold()
            if n_want and key != n_cf:
                continue
            if key in seen_item_keys:
                continue
            seen_item_keys.add(key)
            grp = buckets.setdefault(key, {"niche": n, "untagged": False, "items": []})
            grp["items"].append(item)

    groups = sorted(buckets.values(), key=lambda g: g["niche"].casefold())
    for g in groups:
        g["count"] = len(g["items"])
    if untagged:
        groups.append({
            "niche": UNTAGGED,
            "untagged": True,
            "count": len(untagged),
            "items": untagged,
        })
    return groups


_VISIBLE_UPLOAD_STATES = frozenset({"ready", "queued", "running", "draft", "live"})
_VISIBLE_LIFECYCLE_STATUSES = frozenset({"Uploaded (draft on TpT)", "Published"})


def _include_in_upload_view(item: dict) -> bool:
    """Keep finished upload-ready, queued/running, saved draft, and published items."""
    if item.get("status") == "Not approved":
        return False
    if item.get("upload_ready") or item.get("upload_state") in _VISIBLE_UPLOAD_STATES:
        return True
    return item.get("status") in _VISIBLE_LIFECYCLE_STATUSES


def _facet_counts(
    items: list[dict],
    field: str,
    label_key: str,
    sort_key=None,
) -> tuple[list[str], list[dict], int]:
    """Return (available_values, counts_with_untagged, untagged_count) for a multi-value field."""
    buckets: dict[str, dict] = {}
    untagged = 0
    for item in items:
        vals = item.get(field) or []
        if not vals:
            untagged += 1
            continue
        seen: set[str] = set()
        for val in vals:
            key = val.casefold()
            if key in seen:
                continue
            seen.add(key)
            entry = buckets.setdefault(key, {label_key: val, "count": 0, "untagged": False})
            entry["count"] += 1

    key_fn = (lambda e: sort_key(e[label_key])) if sort_key else (lambda e: e[label_key].casefold())
    counts = sorted(buckets.values(), key=key_fn)
    available = [e[label_key] for e in counts]
    if untagged:
        counts.append({label_key: UNTAGGED, "count": untagged, "untagged": True})
    return available, counts, untagged


def build(user: dict | None, niche: str = "", grade: str = "", q: str = "", theme: str = "") -> dict:
    """Build the owner-only iTPT Upload inventory payload."""
    all_items = [item for item in collect_inventory(user) if _include_in_upload_view(item)]

    available_grades, grade_counts, untagged_grade_count = _facet_counts(
        all_items, "grades", "grade", sort_key=_grade_sort_key,
    )
    available_niches, niche_counts, untagged_niche_count = _facet_counts(
        all_items, "niches", "niche",
    )
    available_themes, theme_counts, untagged_theme_count = _facet_counts(
        all_items, "themes", "theme",
    )

    filtered = filter_inventory(all_items, niche=niche, grade=grade, q=q, theme=theme)
    view_items = [{k: v for k, v in item.items() if k != "skills"} for item in filtered]
    groups = group_by_niche(view_items, niche=niche)

    return {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "statuses": list(PR.STATUSES),
        "items": view_items,
        "groups": groups,
        "filters": {
            "grades": available_grades,
            "grade_counts": grade_counts,
            "niches": available_niches,
            "niche_counts": niche_counts,
            "themes": available_themes,
            "theme_counts": theme_counts,
            "untagged_grades": untagged_grade_count,
            "untagged_niches": untagged_niche_count,
            "untagged_themes": untagged_theme_count,
        },
        "totals": {
            "all_products": len(all_items),
            "matching_products": len(view_items),
            "groups": len(groups),
            "untagged_grade": sum(1 for i in view_items if not (i.get("grades") or [])),
            "untagged_niche": sum(1 for i in view_items if not (i.get("niches") or [])),
            "untagged_theme": sum(1 for i in view_items if not (i.get("themes") or [])),
        },
    }
