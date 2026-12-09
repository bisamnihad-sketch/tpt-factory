"""Product catalogue for the Control Center: scans TPT/products/*/ on every load,
merges data/products.json, and runs the row actions (open, status, rebuild, upload, remove)."""
import json, os, re, glob, shutil, subprocess, sys, time, threading
from datetime import datetime

STATUSES = ["Draft", "Ready for review", "Check", "Ready to upload", "Uploaded (draft on TpT)", "Published", "Not approved"]
ALIASES = {"fall-prek-centers": "fall-pre-k-centers"}          # old products.json ids -> folder names
SAFE_EXT = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
            ".md": "text/plain", ".txt": "text/plain", ".json": "application/json"}
GRADE_TEXT = [("PreK", r"\bpre[\s-]?k\b|\bprek\b|preschool"), ("K", r"kindergarten|\bkinder\b|(?<!pre-)(?<!pre )\bk\b"),
              ("1st", r"\b1st\b|first grade"), ("2nd", r"\b2nd\b|second grade")]
SLUG_RX = re.compile(r"^[a-z0-9][a-z0-9._-]{0,120}$")
_PAGES = {}; _LOCK = threading.Lock()

def _rj(p, d=None):
    try:
        with open(p, encoding="utf-8") as f: return json.load(f)
    except Exception: return d
def _wj(p, o):
    os.makedirs(os.path.dirname(p), exist_ok=True); t = p + ".tmp"
    with open(t, "w", encoding="utf-8") as f: json.dump(o, f, indent=1, ensure_ascii=False)
    os.replace(t, p)
def _now(): return datetime.now().astimezone().isoformat(timespec="seconds")
def _iso(ts): return datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")

class Ctx:
    def __init__(self, root, data): self.root, self.data = root, data
    products = property(lambda s: os.path.join(s.root, "products"))
    meta_path = property(lambda s: os.path.join(s.data, "products.json"))
    removed_path = property(lambda s: os.path.join(s.data, "removed_products.json"))
    upload_dir = property(lambda s: os.path.join(s.data, "uploads"))

def folder(ctx, slug):
    """Absolute folder for a slug, or None. Only direct children of products/ are allowed."""
    if not slug or not SLUG_RX.match(slug): return None
    base = os.path.realpath(ctx.products); p = os.path.realpath(os.path.join(base, slug))
    return p if os.path.dirname(p) == base and os.path.isdir(p) else None

def safe_file(ctx, slug, name):
    d = folder(ctx, slug)
    if not d or not name or "/" in name or "\\" in name or name.startswith("."): return None
    p = os.path.realpath(os.path.join(d, name))
    if os.path.dirname(p) != d or not os.path.isfile(p) or os.path.splitext(p)[1].lower() not in SAFE_EXT: return None
    return p

# ---------------------------------------------------------------- reading a folder
def pdf_pages(p):
    st = os.stat(p); k = (p, st.st_mtime, st.st_size)
    with _LOCK:
        if k in _PAGES: return _PAGES[k]
    n = None
    try:
        import pypdf; n = len(pypdf.PdfReader(p).pages)
    except Exception:
        for cmd in (["pdfinfo", p], ["mdls", "-raw", "-name", "kMDItemNumberOfPages", p]):
            try:
                out = subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout
                m = re.search(r"Pages:\s+(\d+)", out) if cmd[0] == "pdfinfo" else re.fullmatch(r"\s*(\d+)\s*", out)
                if m: n = int(m.group(1)); break
            except Exception: pass
        if n is None:
            try:
                with open(p, "rb") as f: b = f.read()
                c = re.findall(rb"/Count\s+(\d+)", b); n = max(map(int, c)) if c else (len(re.findall(rb"/Type\s*/Page[^s]", b)) or None)
            except Exception: n = None
    with _LOCK:
        if len(_PAGES) >= 1024: _PAGES.clear()
        _PAGES[k] = n
    return n

def parse_listing_md(t):
    out = {}
    m = re.search(r"\*\*(?:SEO\s+)?Title[^*]*\*\*\s*:?\s*(.+)", t, re.I)
    if m:
        v = m.group(1).strip()
        if not v or v.startswith("**"):
            m2 = re.search(r"\*\*(?:SEO\s+)?Title[^*]*\*\*\s*\n+\s*(.+)", t, re.I); v = m2.group(1).strip() if m2 else ""
        out["title"] = v.strip("* ")
    m = re.search(r"\*\*Price[^*]*\*\*\s*:?\s*\$?\s*([\d.]+)", t)
    if m: out["price"] = float(m.group(1))
    m = re.search(r"(?:^##+\s*Description|\*\*Description\*\*)\s*\n(.*?)(?=\n##+\s|\n\*\*(?:Tags|Keywords)\b|\Z)", t, re.S | re.M | re.I)
    if m: out["description"] = m.group(1).strip()
    m = re.search(r"(?:^##+\s*(?:Tags|Keywords)|\*\*(?:Tags|Keywords)[^*]*\*\*)\s*:?\s*\n?(.*?)(?=\n##+\s|\n\*\*|\Z)", t, re.S | re.M | re.I)
    if m: out["tags"] = [x.strip(" -*") for x in re.split(r"[,\n]", m.group(1)) if x.strip(" -*")]
    m = re.search(r"\*\*Grade[^*]*\*\*\s*:?\s*(.+)", t)
    if m:
        out["grades"] = [x.strip() for x in re.split(r"[,/]", m.group(1)) if x.strip()]
        out["grade_levels"] = out["grades"]
    m = re.search(r"\*\*Subjects?[^*]*\*\*\s*:?\s*(.+)", t)
    if m: out["subjects"] = [x.strip() for x in re.split(r",", m.group(1)) if x.strip()]
    return out

def _pick(files, *pats):
    for pat in pats:
        for f in files:
            if re.search(pat, f, re.I): return f
    return None

def order_links(ctx, orders):
    """slug -> info from dashboard orders and TPT/orders/*.done.json (by output_folder)."""
    links = {}
    for dj in glob.glob(os.path.join(ctx.root, "orders", "*.done.json")):
        d = _rj(dj, {}) or {}; of = d.get("output_folder")
        if not of: continue
        oid = os.path.basename(dj)[:-len(".done.json")]
        od = _rj(os.path.join(ctx.root, "orders", oid + ".json"), {}) or {}
        links[os.path.basename(of.rstrip("/"))] = {"order_id": oid, "qa_passed": d.get("qa_passed"), "summary": d.get("summary"),
            "finished": _iso(os.path.getmtime(dj)), "term": od.get("term"), "grades": od.get("grades"), "pages": od.get("activity_pages")}
    for o in orders or []:
        r = o.get("hermes_result") or {}; of = r.get("output_folder")
        if of:
            l = links.setdefault(os.path.basename(of.rstrip("/")), {}); l.update({k: v for k, v in {
                "order_id": o["id"], "qa_passed": r.get("qa_passed"), "summary": r.get("summary"), "finished": o.get("hermes_finished"),
                "term": o.get("term"), "grades": o.get("grades"), "pages": o.get("pages")}.items() if v is not None})
        if o.get("output_slug"):
            links.setdefault(o["output_slug"], {}).setdefault("order_id", o["id"])
    return links

def meta_index(ctx):
    idx = {}
    for m in _rj(ctx.meta_path, []) or []:
        if isinstance(m, dict) and m.get("id"): idx[m.get("folder") or ALIASES.get(m["id"], m["id"])] = m
    return idx

def _tpt_state(d, q_job=None):
    """Where this product stands on TpT, from what the uploader last wrote to the folder."""
    st = _rj(os.path.join(d, "upload-status.json"), None) or {}
    job = _rj(_job_path(d), {}) or {}
    running = bool(job.get("pid") and _alive(job["pid"]))
    queued = False
    queue_id = None
    queue_pos = None
    if isinstance(q_job, dict):
        qs = q_job.get("status")
        if qs == "uploading":
            running = bool(q_job.get("pid") and _alive(q_job["pid"])) or running
            queue_id = q_job.get("id")
        elif qs == "queued":
            queued = True
            queue_id = q_job.get("id")
            queue_pos = q_job.get("position")
    saved = (st.get("saved_check") or {}).get("url") or st.get("url") or ""
    m = re.search(r"editNext/(\d+)", saved)
    item = m.group(1) if m else (st.get("item_id") or st.get("storefront_item_id") or None)
    skipped = [x for x in (st.get("skipped") or []) if not str(x).startswith("PDF file already")]
    state = st.get("status")
    if running:
        state = "running"
    elif queued and not state:
        state = "queued"
    elif not state and isinstance(q_job, dict) and q_job.get("status") == "failed":
        state = "upload_failed"
    return {"state": state,
            "at": st.get("at") or st.get("storefront_checked_at"),
            "running": running,
            "queued": queued,
            "queue_id": queue_id,
            "queue_position": queue_pos,
            "item_id": item,
            "storefront_live": bool(st.get("storefront_live")),
            "storefront_url": st.get("storefront_url"),
            "url": ("https://www.teacherspayteachers.com/itemsDigital/editNext/%s" % item) if item else None,
            "skipped": skipped, "title": st.get("title"),
            "error": st.get("error") or (q_job.get("error") if isinstance(q_job, dict) and q_job.get("status") == "failed" else None),
            "files_ok": (st.get("saved_check") or {}).get("files_ok")}

def scan(ctx, orders, user_id=None):
    os.makedirs(ctx.products, exist_ok=True)
    meta, links = meta_index(ctx), order_links(ctx, orders)
    q_by_slug = {}
    if user_id:
        try:
            from saas import uploads as UP
            qv = UP.queue_view({"id": user_id, "role": "user"}, cdp_port=CDP_PORT)
            for item in qv.get("recent", []) + qv.get("queued", []) + qv.get("running", []):
                q_by_slug[item["slug"]] = item
        except Exception:
            q_by_slug = {}
    rows = []
    for slug in sorted(os.listdir(ctx.products)):
        d = folder(ctx, slug)
        if not d or slug.startswith((".", "_")): continue
        files = sorted(f for f in os.listdir(d) if os.path.isfile(os.path.join(d, f)) and not f.startswith("."))
        pj = _rj(os.path.join(d, "product.json"), {}) or {}
        m, ln = meta.get(slug, {}), links.get(slug, {})
        pdfs = [f for f in files if f.lower().endswith(".pdf")]
        pdf = _pick(pdfs, r"packet", r"letter", r"^(?!.*preview).*") if pdfs else None
        cover = _pick(files, r"^cover\.(png|jpe?g)$", r"cover.*\.(png|jpe?g)$")
        thumb = _pick(files, r"^thumb-?1\.(png|jpe?g)$", r"thumb.*\.(png|jpe?g)$") or cover
        lj = _rj(os.path.join(d, "listing.json"), None) if "listing.json" in files else None
        lm = {}
        if "listing.md" in files:
            try: lm = parse_listing_md(open(os.path.join(d, "listing.md"), encoding="utf-8", errors="ignore").read())
            except Exception: lm = {}
        title = (lj or {}).get("title") or lm.get("title") or m.get("name") or slug.replace("-", " ").title()
        grades = pj.get("grades") or ln.get("grades") or [g for g, rx in GRADE_TEXT if re.search(rx, slug + " " + title, re.I)]
        acts = keys = None
        if ln.get("pages"): acts = keys = ln["pages"]
        s = ln.get("summary") or ""
        if not isinstance(s, str): s = json.dumps(s, ensure_ascii=False)
        mm = re.search(r"(\d+)\s+activit\w*\s+pages?\D{0,30}?(\d+)\s+(?:matching\s+)?answer\s+keys?", s, re.I)
        if mm: acts, keys = int(mm.group(1)), int(mm.group(2))
        # Activities / answer keys: count them from the page check of the finished PDF when it exists.
        # The order summary text is free-form, often stale after a rebuild, and the old fallback copied
        # the activity count into "keys" even when the packet has fewer answer-key pages.
        members = None
        pc = _rj(os.path.join(d, "qa", "pages.json"), None)
        if isinstance(pc, dict) and isinstance(pc.get("pages"), list) and pc["pages"]:
            kinds = [str((e or {}).get("kind") or "") for e in pc["pages"] if isinstance(e, dict)]
            na, nk, nm = kinds.count("activity"), kinds.count("key"), kinds.count("bundle-member")
            if nm and not na: members = nm; acts = keys = None
            elif na: acts, keys = na, nk
        built_by = pj.get("built_by") or ("Hermes" if ln.get("order_id") else "other")
        if pdf: built = _iso(os.path.getmtime(os.path.join(d, pdf)))
        elif files: built = _iso(max(os.path.getmtime(os.path.join(d, f)) for f in files))
        else: built = None
        built = ln.get("finished") or pj.get("built_at") or built
        status = m.get("status") or (m.get("stage") if m.get("stage") in STATUSES else None) or ("Ready for review" if ln.get("qa_passed") else "Draft")
        rows.append({"id": slug, "title": title, "grades": grades, "pages": pdf_pages(os.path.join(d, pdf)) if pdf else None,
            "activities": acts, "keys": keys, "bundle_members": members, "empty": not files, "built_by": built_by, "built": built, "status": status,
            "qa_passed": ln.get("qa_passed", pj.get("qa_passed")), "pdf": pdf, "thumb": thumb, "cover": cover,
            "listing": "listing.json" if lj else ("listing.md" if "listing.md" in files else None),
            "review": "REVIEW.md" if "REVIEW.md" in files else None, "order_id": ln.get("order_id"),
            "rebuild": {"term": ln.get("term") or pj.get("term"), "grades": ln.get("grades") or grades, "pages": ln.get("pages") or pj.get("activity_pages") or acts},
            "notes": m.get("missing") if m.get("missing") not in (None, "Nothing") else None,
            "rebuild_of": pj.get("rebuild_of"), "marketing_missing": marketing_missing(d),
            "tpt": _tpt_state(d, q_by_slug.get(slug)),
            "page_check": (_rj(os.path.join(d, "qa", "pages.json"), {}) or {}).get("status"),
            "marketing_check": (_rj(os.path.join(d, "qa", "marketing.json"), {}) or {}).get("status")})
    return rows

def set_status(ctx, slug, status):
    if status not in STATUSES: return 400, {"error": "unknown status"}
    if not folder(ctx, slug): return 404, {"error": "no such product folder"}
    ms = _rj(ctx.meta_path, []) or []
    for m in ms:
        if (m.get("folder") or ALIASES.get(m.get("id"), m.get("id"))) == slug:
            m["status"] = status; m["status_changed"] = _now(); break
    else:
        ms.append({"id": slug, "status": status, "status_changed": _now()})
    _wj(ctx.meta_path, ms); return 200, {"ok": True, "status": status}

# ---------------------------------------------------------------- open
def next_version(ctx, slug):
    base = re.sub(r"-v\d+$", "", slug); n = 2
    removed = {r.get("slug") for r in (_rj(ctx.removed_path, []) or [])}
    while os.path.exists(os.path.join(ctx.products, f"{base}-v{n}")) or os.path.exists(os.path.join(ctx.root, "build", f"{base}-v{n}")) or f"{base}-v{n}" in removed:
        n += 1
    return f"{base}-v{n}"

# ---------------------------------------------------------------- remove / restore
def remove(ctx, slug):
    d = folder(ctx, slug)
    if not d: return 404, {"error": "no such product folder"}
    ts = datetime.now().strftime("%Y%m%d-%H%M%S"); dest = os.path.join(ctx.root, "_archive", "removed-products", f"{slug}-{ts}")
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if os.path.exists(dest): return 409, {"error": "archive folder already exists"}
    title = next((r["title"] for r in scan(ctx, []) if r["id"] == slug), slug)
    shutil.move(d, dest)
    rs = _rj(ctx.removed_path, []) or []
    rs.insert(0, {"slug": slug, "title": title, "path": dest, "removed_at": _now()}); _wj(ctx.removed_path, rs)
    return 200, {"ok": True, "moved_to": dest}

def removed(ctx):
    return [r for r in (_rj(ctx.removed_path, []) or []) if os.path.isdir(r.get("path", ""))]

def restore(ctx, slug, path):
    rs = _rj(ctx.removed_path, []) or []
    r = next((x for x in rs if x.get("slug") == slug and (not path or x.get("path") == path)), None)
    if not r or not os.path.isdir(r["path"]): return 404, {"error": "nothing to restore"}
    arch = os.path.realpath(os.path.join(ctx.root, "_archive", "removed-products"))
    if os.path.dirname(os.path.realpath(r["path"])) != arch: return 400, {"error": "unexpected archive path"}
    dest = os.path.join(ctx.products, slug)
    if os.path.exists(dest): return 409, {"error": f"products/{slug} already exists; rename or remove it first"}
    shutil.move(r["path"], dest); rs.remove(r); _wj(ctx.removed_path, rs)
    return 200, {"ok": True, "restored": dest}

# ---------------------------------------------------------------- detail panel: assets, page strip, QA, small cached thumbnails
MK_ASSETS = ["cover", "thumb-1", "thumb-2", "thumb-3", "thumb-4"]
ASSET_RX = re.compile(r"^(?:(cover|thumb-[1-4])\.(png|jpe?g)|qa/pages/p-\d{2,3}\.png|page/\d{1,3})$")

def _asset_file(d, kind):
    for ext in ("png", "jpg", "jpeg"):
        if os.path.isfile(os.path.join(d, f"{kind}.{ext}")): return f"{kind}.{ext}"
    return None

def marketing_missing(d): return [k for k in MK_ASSETS if not _asset_file(d, k)]

def _venv_py(ctx):
    p = os.path.join(ctx.root, ".venv", "bin", "python")
    return p if os.path.isfile(p) else None

def _render_pages(ctx, slug, d, pdf):
    """PDF -> small page PNGs in data/pagecache/<slug>/ (once per PDF version).

    Uses in-process pypdfium2 when importable to avoid spawning a subprocess per cache miss,
    falling back to the project venv if the control-center Python lacks pypdfium2. Renders into
    a temporary sibling directory and swaps atomically so concurrent readers never see half-built state.
    """
    src = os.path.join(d, pdf)
    st = os.stat(src)
    out = os.path.join(ctx.data, "pagecache", slug)
    stamp = os.path.join(out, ".stamp")
    key = f"{pdf}:{st.st_mtime}:{st.st_size}"
    try:
        if open(stamp).read() == key:
            return out
    except Exception:
        pass

    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp_out = f"{out}.tmp.{os.getpid()}.{threading.get_ident()}"
    shutil.rmtree(tmp_out, ignore_errors=True)
    os.makedirs(tmp_out, exist_ok=True)
    rendered = False
    try:
        try:
            import pypdfium2 as P
            doc = P.PdfDocument(src)
            try:
                scale = 60 / 72
                for i in range(len(doc)):
                    bm = doc[i].render(scale=scale)
                    try:
                        bm.to_pil().convert("RGB").save(os.path.join(tmp_out, f"p-{i+1:02d}.png"))
                    finally:
                        try:
                            bm.close()
                        except Exception:
                            pass
                rendered = True
            finally:
                try:
                    doc.close()
                except Exception:
                    pass
        except ImportError:
            rendered = False

        if not rendered:
            py = _venv_py(ctx)
            if not py:
                return None
            code = ("import sys,pypdfium2 as P\nd=P.PdfDocument(sys.argv[1])\n"
                    "for i in range(len(d)):\n b=d[i].render(scale=60/72)\n b.to_pil().convert('RGB').save(f'{sys.argv[2]}/p-{i+1:02d}.png')\n b.close()\nd.close()")
            r = subprocess.run([py, "-c", code, src, tmp_out], capture_output=True, timeout=180)
            if r.returncode:
                return None

        with open(os.path.join(tmp_out, ".stamp"), "w") as f:
            f.write(key)
        old_tmp = f"{out}.old.{os.getpid()}.{threading.get_ident()}"
        shutil.rmtree(old_tmp, ignore_errors=True)
        if os.path.exists(out):
            os.replace(out, old_tmp)
        os.replace(tmp_out, out)
        shutil.rmtree(old_tmp, ignore_errors=True)
        return out
    finally:
        shutil.rmtree(tmp_out, ignore_errors=True)

def _folder_pdf(d):
    pdfs = sorted(f for f in os.listdir(d)
                  if f.lower().endswith(".pdf") and not f.startswith(".") and os.path.isfile(os.path.join(d, f)))
    return _pick(pdfs, r"packet", r"letter", r"^(?!.*preview).*") if pdfs else None


def asset_path(ctx, slug, name):
    """Absolute path of a whitelisted asset: cover/thumb-N, qa/pages/p-NN.png or page/N (rendered from the PDF)."""
    d = folder(ctx, slug)
    if not d or not ASSET_RX.match(name or ""): return None
    if name.startswith("page/"):
        n = int(name.split("/")[1]); q = os.path.join(d, "qa", "pages", f"p-{n:02d}.png")
        if os.path.isfile(q): return q
        pdf = _folder_pdf(d)
        if not pdf: return None
        out = os.path.join(ctx.data, "pagecache", slug)
        p = os.path.join(out, f"p-{n:02d}.png")
        try:
            st = os.stat(os.path.join(d, pdf))
            key = f"{pdf}:{st.st_mtime}:{st.st_size}"
            with open(os.path.join(out, ".stamp")) as f:
                if f.read() == key and os.path.isfile(p):
                    return p
        except Exception:
            pass
        with _LOCK: out = _render_pages(ctx, slug, d, pdf)
        p = out and os.path.join(out, f"p-{n:02d}.png")
        return p if p and os.path.isfile(p) else None
    p = os.path.realpath(os.path.join(d, name))
    return p if p.startswith(d + os.sep) and os.path.isfile(p) else None

def small(ctx, slug, name, size=160):
    """Cached small copy (longest side = size px) in data/thumbcache/. Uses macOS sips, else Pillow; falls back to the original."""
    src = asset_path(ctx, slug, name)
    if not src: return None
    size = max(48, min(int(size or 160), 640))
    out = os.path.join(ctx.data, "thumbcache", slug, re.sub(r"[^\w.-]", "_", name).rsplit(".", 1)[0] + f"-{size}.png")
    if os.path.isfile(out) and os.path.getmtime(out) >= os.path.getmtime(src): return out
    os.makedirs(os.path.dirname(out), exist_ok=True); tmp = out + ".tmp.png"
    try:
        if shutil.which("sips"):
            r = subprocess.run(["sips", "-Z", str(size), "-s", "format", "png", src, "--out", tmp], capture_output=True, timeout=60)
            if r.returncode: raise RuntimeError("sips failed")
        else:
            from PIL import Image
            im = Image.open(src); im.thumbnail((size, size)); im.save(tmp)
        os.replace(tmp, out); return out
    except Exception:
        try: os.remove(tmp)
        except Exception: pass
        return src

def _drive_state(d):
    st = _rj(os.path.join(d, "drive.json"), None)
    if not st: return None
    return {k: st.get(k) for k in ("status", "url", "error", "delivered_at", "tried_at", "attempts", "store", "share", "auto")} | \
        {"status": st.get("status") or ("done" if st.get("folder_id") else None)}

def detail(ctx, slug, orders=None):
    d = folder(ctx, slug)
    if not d: return 404, {"error": "no such product folder"}
    row = next((r for r in scan(ctx, orders or []) if r["id"] == slug), None) or {"id": slug}
    assets = [{"kind": k, "file": _asset_file(d, k)} for k in MK_ASSETS]
    pq = _rj(os.path.join(d, "qa", "pages.json"), None); mq = _rj(os.path.join(d, "qa", "marketing.json"), None)
    if pq is None or mq is None:                                   # fall back to the build folder's reports
        b = os.path.join(ctx.root, "build", slug, "qa")
        pq = pq if pq is not None else _rj(os.path.join(b, "pages.json"), None)
        mq = mq if mq is not None else _rj(os.path.join(b, "marketing.json"), None)
    def slim_pages(r):
        if not r: return None
        return {"status": r.get("status"), "checked_at": r.get("checked_at"), "final_sha": r.get("final_sha"),
                "pages": [{"n": e["n"], "kind": e.get("kind"), "title": e.get("title"), "ok": e.get("ok"),
                           "failed": [f"{a['check']}: {a.get('detail', '')}" for a in e.get("auto", []) if not a.get("ok")],
                           "vision": (e.get("vision") or {}).get("verdict"), "note": (e.get("vision") or {}).get("note")} for e in r.get("pages", [])]}
    def slim_mk(r):
        if not r: return None
        return {"status": r.get("status"), "checked_at": r.get("checked_at"), "title_rule": r.get("title_rule") or [],
                "assets": [{"asset": a["asset"], "ok": a.get("ok"), "failed": [f"{c['check']}: {c.get('detail', '')}" for c in a.get("auto", []) if not c.get("ok")],
                            "vision": (a.get("vision") or {}).get("verdict"), "note": (a.get("vision") or {}).get("note")} for a in r.get("assets", [])]}
    n = row.get("pages") or 0
    _lcode, linfo = listing(ctx, slug)
    return 200, {"product": row, "assets": assets, "marketing_missing": [a["kind"] for a in assets if not a["file"]],
                 "pages": [f"page/{i}" for i in range(1, n + 1)], "qa_pages": slim_pages(pq), "qa_marketing": slim_mk(mq),
                 "listing": row.get("listing"), "listing_data": linfo if _lcode == 200 else None,
                 "draft_ready": os.path.isfile(os.path.join(d, "listing.json")), "drive": _drive_state(d)}


SUBJECT_RX = re.compile(r"\*\*Subject\(s\):\*\*\s*(.+)", re.I)


def listing(ctx, slug):
    """Everything a seller pastes into TpT: title, description, tags, grades, price."""
    d = folder(ctx, slug)
    if not d:
        return 404, {"error": "no such product"}
    info = {"slug": slug, "title": "", "description": "", "tags": [], "grades": [],
            "subjects": [], "price": None, "has_listing_file": False}
    jf = os.path.join(d, "listing.json")
    if os.path.isfile(jf):
        data = _rj(jf, {}) or {}
        info["has_listing_file"] = True
        info["title"] = str(data.get("title") or "")
        info["description"] = str(data.get("description") or "")
        tags = data.get("tags") or data.get("keywords") or []
        info["tags"] = tags if isinstance(tags, list) else [t.strip() for t in str(tags).split(",") if t.strip()]
        grades = data.get("grades") or data.get("grade") or []
        info["grades"] = grades if isinstance(grades, list) else [str(grades)]
        subs = data.get("subjects") or data.get("subject") or []
        info["subjects"] = subs if isinstance(subs, list) else [str(subs)]
        if data.get("price") not in (None, ""):
            try:
                info["price"] = float(str(data["price"]).replace("$", "").strip())
            except ValueError:
                info["price"] = None
    md = os.path.join(d, "listing.md")
    if os.path.isfile(md):
        info["has_listing_file"] = True
        try:
            with open(md, encoding="utf-8") as f:
                parsed = parse_listing_md(f.read())
        except Exception:
            parsed = {}
        for k, v in (parsed or {}).items():
            if k in ("tags", "grades", "subjects"):
                if not info[k] and v:
                    info[k] = v if isinstance(v, list) else [str(v)]
            elif k == "price":
                if info["price"] is None and v not in (None, ""):
                    try:
                        info["price"] = float(str(v).replace("$", "").strip())
                    except ValueError:
                        pass
            elif v and not info.get(k):
                info[k] = str(v)
    return 200, info


def listing_text(info: dict) -> str:
    lines = ["TITLE", info.get("title") or "", "", "DESCRIPTION", info.get("description") or "", "",
             "TAGS", ", ".join(info.get("tags") or []), "",
             "GRADES", ", ".join(info.get("grades") or []), "",
             "SUBJECTS", ", ".join(info.get("subjects") or []), ""]
    if info.get("price") is not None:
        lines += ["PRICE", "$%.2f" % float(info["price"])]
    return "\n".join(lines).strip() + "\n"


def bundle(ctx, slug, dest):
    """Zip the sellable files under a folder named after the product."""
    import zipfile
    d = folder(ctx, slug)
    if not d:
        return None
    files = []
    for f in sorted(os.listdir(d)):
        if f.lower().endswith(".pdf"):
            files.append(f)
    for kind in ("cover.png", "thumb-1.png", "thumb-2.png", "thumb-3.png", "thumb-4.png",
                 "preview.png"):
        if os.path.isfile(os.path.join(d, kind)):
            files.append(kind)
    if not files:
        return None
    code, info = listing(ctx, slug)
    text = listing_text(info) + "\n\n" + open(os.path.join(d, "listing.md"), encoding="utf-8").read() \
        if os.path.isfile(os.path.join(d, "listing.md")) else listing_text(info)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(os.path.join(d, f), arcname="%s/%s" % (slug, f))
        z.writestr("%s/listing.txt" % slug, text)
    return dest


# ---------------------------------------------------------------- TPT upload (browser automation)
# One Chromium on this box is signed in to the TpT seller account (CDP 127.0.0.1:9666).
# The uploader fills the Digital Download form from the files in the product folder and, when
# asked, submits ONCE as a private INACTIVE draft (Make Listing Active verified unticked).
UPLOADER = os.environ.get("TPT_UPLOADER", "/root/tpt-vps/tpt_upload.py")
CDP_PORT = int(os.environ.get("TPT_CDP_PORT", "9666"))


def _alive(pid):
    """True only for a *live* worker. A finished child that nobody reaped sits as a zombie, and
    os.kill(pid, 0) still succeeds on it — that made the row read "uploading…" forever and every
    retry 409. Read the process state and reap it instead."""
    try:
        pid = int(pid)
        with open("/proc/%d/stat" % pid, encoding="utf-8") as fh:
            state = fh.read().rsplit(")", 1)[1].split()[0]
        if state != "Z":
            return True
        try: os.waitpid(pid, os.WNOHANG)      # our own finished child: collect it
        except Exception: pass
        return False
    except Exception:
        return False


def _job_path(d):
    return os.path.join(d, "tpt-upload.job.json")


def tpt_upload_status(ctx, slug, user_id=None):
    """Live state of the TpT upload for one product (queue job + last upload-status.json)."""
    d = folder(ctx, slug)
    if not d:
        return {"running": False, "error": "no such product folder"}
    job = _rj(_job_path(d), {}) or {}
    st = _rj(os.path.join(d, "upload-status.json"), {}) or {}
    q_job = None
    if user_id:
        try:
            from saas import uploads as UP
            q_job = UP.for_slug(user_id, slug)
        except Exception:
            q_job = None
    pid = (q_job or {}).get("pid") or job.get("pid")
    running = bool(pid and _alive(pid)) or (isinstance(q_job, dict) and q_job.get("status") == "uploading" and bool(pid and _alive(pid)))
    queued = isinstance(q_job, dict) and q_job.get("status") == "queued"
    return {"running": running, "queued": queued,
            "queue_id": (q_job or {}).get("id"), "queue_position": (q_job or {}).get("position"),
            "pid": pid, "started": (q_job or {}).get("started_at") or job.get("started"),
            "submit": (q_job or {}).get("submit", job.get("submit")), "log": os.path.join(d, "tpt-upload.log"),
            "state": ("queued" if queued and not st.get("status") else st.get("status")) or ("running" if running else None),
            "storefront_live": bool(st.get("storefront_live")),
            "storefront_url": st.get("storefront_url"),
            "filled": st.get("filled") or [], "skipped": st.get("skipped") or [],
            "resolved": st.get("resolved") or [],
            "make_listing_active": st.get("make_listing_active"), "at": st.get("at"),
            "submit_result": st.get("submit"), "url": st.get("url"),
            "error": st.get("error") or ((q_job or {}).get("error") if (q_job or {}).get("status") == "failed" else None)}


def tpt_upload_start(ctx, slug, submit=True, user_id=None):
    """Enqueue (or start) the uploader for one product folder. Serialized through upload_queue."""
    d = folder(ctx, slug)
    if not d:
        return 404, {"error": "no such product folder"}
    cur = tpt_upload_status(ctx, slug, user_id=user_id)
    if cur.get("running") or cur.get("queued"):
        return 409, dict(cur, error="an upload is already running or queued for this product")
    if cur.get("storefront_live"):
        return 409, dict(cur, error="this product is already live on TpT")
    if cur.get("state") in ("draft_verified_inactive", "draft_saved_inactive"):
        return 409, dict(cur, error="this product is already saved on TpT as a private inactive draft")
    if not os.path.isfile(os.path.join(d, "listing.json")):
        return 400, {"error": "listing.json is missing — nothing to fill the form from"}
    if not os.path.isfile(UPLOADER):
        return 500, {"error": "uploader script not found: " + UPLOADER}
    # preflight: a dead browser used to mean a 2-second silent failure with no record at all
    try:
        import urllib.request as _ur
        _ur.urlopen("http://127.0.0.1:%d/json/version" % CDP_PORT, timeout=3).read(1)
    except Exception:
        return 503, {"error": "the TpT upload browser is not running (CDP 127.0.0.1:%d refused) — start it, then try again" % CDP_PORT}
    if user_id:
        from saas import uploads as UP
        return UP.enqueue(user_id, slug, d, submit=submit)
    from saas import uploads as UP
    lock_fd = UP.acquire_uploader_lock()
    if lock_fd is None:
        return 409, {"error": "the shared TpT upload browser is busy with another upload; try again in a few minutes"}
    try:
        args = [sys.executable, UPLOADER, "--slug", slug, "--product-dir", d]
        if submit:
            args.append("--submit")
        log = os.path.join(d, "tpt-upload.log")
        lf = open(log, "a", encoding="utf-8")
        lf.write("\n=== %s upload start: %s\n" % (_now(), " ".join(args)))
        lf.flush()
        env = dict(os.environ)
        env["PYTHONUNBUFFERED"] = "1"
        pr = subprocess.Popen(args, cwd=os.path.dirname(UPLOADER), stdin=subprocess.DEVNULL,
                              stdout=lf, stderr=subprocess.STDOUT, env=env, start_new_session=True,
                              pass_fds=(lock_fd,))
        lf.close()
    finally:
        os.close(lock_fd)   # the uploader child keeps the lock until it exits
    _wj(_job_path(d), {"pid": pr.pid, "started": _now(), "submit": bool(submit)})
    return 200, {"ok": True, "pid": pr.pid, "submit": bool(submit)}
