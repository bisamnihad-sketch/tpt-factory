"""Serialized TpT browser upload queue and public storefront reconciliation.

One Chromium instance on CDP 127.0.0.1:9666 handles TpT Digital Download draft uploads,
so concurrent uploads would fight over tabs and form state. This module serializes
uploads through SQLite (`upload_queue`), enforces a hard timeout, retries transient
failures, and reconciles local `products/<slug>/` folders against live TpT storefront
listings without publishing anything live.
"""
from __future__ import annotations

import fcntl
import html as _html
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from . import db as SDB

UPLOAD_LOCK = threading.RLock()
UPLOAD_TIMEOUT_S = int(os.environ.get("TPT_UPLOAD_TIMEOUT_S", "900"))
DEFAULT_STORE_URL = "https://www.teacherspayteachers.com/store/oak-wonder-studio"
_STOP_WORDS = {"for", "and", "the", "no", "prep", "packet", "pack", "activities", "pages", "activity", "worksheets"}
_TERMINAL_DONE = {"draft_verified_inactive", "draft_saved_inactive"}
_TRANSIENT_HINTS = ("cdp", "connection", "refused", "timeout", "timed out", "target closed", "browser", "crashed")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _parse_iso(val: str | None) -> datetime | None:
    if not val:
        return None
    try:
        dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _rj(path: str | Path, default=None):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def _wj(path: str | Path, obj) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=".up.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, indent=2, ensure_ascii=False)
        os.replace(tmp, str(p))
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def cdp_ok(port: int = 9666, timeout: float = 2.5) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{int(port)}/json/version", timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def _alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        pid = int(pid)
        with open(f"/proc/{pid}/stat", encoding="utf-8") as fh:
            state = fh.read().rsplit(")", 1)[1].split()[0]
        if state != "Z":
            return True
        try:
            os.waitpid(pid, os.WNOHANG)
        except Exception:
            pass
        return False
    except Exception:
        return False


def _position(job_id: str) -> int:
    row = SDB.row("SELECT created_at, status FROM upload_queue WHERE id = ?", (job_id,))
    if not row or row["status"] != "queued":
        return 0
    cnt = SDB.row(
        "SELECT COUNT(*) n FROM upload_queue WHERE status = 'queued' AND created_at <= ?",
        (row["created_at"],),
    )
    return int((cnt or {}).get("n") or 1)


def _format_job(row: dict | None) -> dict | None:
    if not row:
        return None
    out = dict(row)
    try:
        out["result"] = json.loads(out.pop("result_json", "{}") or "{}")
    except Exception:
        out["result"] = {}
    out["submit"] = bool(out.get("submit"))
    if out.get("status") == "queued":
        out["position"] = _position(out["id"])
    return out


def for_slug(user_id: str, slug: str) -> dict | None:
    row = SDB.row(
        "SELECT * FROM upload_queue WHERE user_id = ? AND slug = ? "
        "AND status IN ('queued', 'uploading') ORDER BY created_at DESC LIMIT 1",
        (user_id, slug),
    )
    if not row:
        row = SDB.row(
            "SELECT * FROM upload_queue WHERE user_id = ? AND slug = ? ORDER BY created_at DESC LIMIT 1",
            (user_id, slug),
        )
    return _format_job(row)


def enqueue(user_id: str, slug: str, product_dir: str, submit: bool = True, max_attempts: int = 2) -> tuple[int, dict]:
    if not os.path.isfile(os.path.join(product_dir, "listing.json")):
        return 400, {"error": "listing.json is missing — nothing to fill the form from"}
    with UPLOAD_LOCK:
        active = SDB.row(
            "SELECT * FROM upload_queue WHERE user_id = ? AND slug = ? AND status IN ('queued', 'uploading')",
            (user_id, slug),
        )
        if active:
            job = _format_job(active)
            return 409, {
                "error": f"an upload is already {active['status']} for this product",
                "job": job,
                "pid": active.get("pid"),
            }
        jid = uuid.uuid4().hex[:10]
        now = _now()
        SDB.execute(
            "INSERT INTO upload_queue(id, user_id, slug, product_dir, submit, status, max_attempts, created_at) "
            "VALUES(?,?,?,?,?,'queued',?,?)",
            (jid, user_id, slug, product_dir, 1 if submit else 0, max(1, int(max_attempts)), now),
        )
        job = _format_job(SDB.row("SELECT * FROM upload_queue WHERE id = ?", (jid,)))
        return 200, {
            "ok": True,
            "queued": True,
            "id": jid,
            "position": job.get("position", 1),
            "submit": bool(submit),
            "job": job,
        }


def cancel(job_id: str, user: dict | None = None) -> tuple[int, dict]:
    pid = None
    with UPLOAD_LOCK:
        row = SDB.row("SELECT * FROM upload_queue WHERE id = ?", (job_id,))
        if not row:
            return 404, {"error": "no such upload job"}
        if user is not None and user.get("role") != "owner" and row["user_id"] != user.get("id"):
            return 403, {"error": "not your upload job"}
        if row["status"] == "queued":
            SDB.execute(
                "UPDATE upload_queue SET status = 'cancelled', ended_at = ?, error = 'cancelled' WHERE id = ?",
                (_now(), job_id),
            )
            return 200, {"ok": True, "cancelled": True, "job": _format_job(SDB.row("SELECT * FROM upload_queue WHERE id = ?", (job_id,)))}
        if row["status"] == "uploading":
            pid = row.get("pid")
            SDB.execute(
                "UPDATE upload_queue SET status = 'cancelled', ended_at = ?, error = 'cancelled while uploading' WHERE id = ?",
                (_now(), job_id),
            )
        else:
            return 409, {"error": f"upload job is already {row['status']}"}

    if pid and _alive(pid):
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(int(pid), sig)
            except Exception:
                try:
                    os.kill(int(pid), sig)
                except Exception:
                    pass
            if sig == signal.SIGTERM:
                time.sleep(0.5)
    return 200, {"ok": True, "cancelled": True, "job": _format_job(SDB.row("SELECT * FROM upload_queue WHERE id = ?", (job_id,)))}


def queue_view(user: dict | None = None, cdp_port: int = 9666) -> dict:
    is_owner = not user or user.get("role") == "owner"
    if is_owner:
        rows = SDB.rows("SELECT * FROM upload_queue ORDER BY created_at DESC LIMIT 100")
    else:
        rows = SDB.rows(
            "SELECT * FROM upload_queue WHERE user_id = ? ORDER BY created_at DESC LIMIT 100",
            (user["id"],),
        )
    formatted = [_format_job(r) for r in rows]
    running = [j for j in formatted if j["status"] == "uploading"]
    queued = sorted([j for j in formatted if j["status"] == "queued"], key=lambda x: x["created_at"])
    for idx, qj in enumerate(queued, 1):
        qj["position"] = idx
    recent = [j for j in formatted if j["status"] in ("done", "failed", "cancelled")][:20]
    return {
        "cdp_ok": cdp_ok(cdp_port),
        "cdp_port": int(cdp_port),
        "running": running,
        "queued": queued,
        "recent": recent,
        "counts": {
            "running": len(running),
            "queued": len(queued),
            "done": sum(1 for j in formatted if j["status"] == "done"),
            "failed": sum(1 for j in formatted if j["status"] == "failed"),
        },
    }


def _kill_proc_group(pid: int | None) -> None:
    if not pid:
        return
    for sig in (signal.SIGTERM, signal.SIGKILL):
        if not _alive(pid):
            break
        try:
            os.killpg(int(pid), sig)
        except Exception:
            try:
                os.kill(int(pid), sig)
            except Exception:
                pass
        if sig == signal.SIGTERM:
            time.sleep(0.5)


def _is_transient_failure(st: dict, err: str) -> bool:
    txt = (err + " " + str(st.get("error") or "")).lower()
    if not st or not st.get("status"):
        return True
    return any(h in txt for h in _TRANSIENT_HINTS)


# Cross-instance lock for the ONE shared TpT upload browser (CDP 9666). Every Control Center on
# this host (itpt and the admin copy) takes this flock before starting an uploader; the uploader
# process inherits the fd, so the kernel releases the lock when that uploader exits.
UPLOADER_LOCK = os.environ.get("TPT_UPLOADER_LOCK", "/run/lock/tpt-uploader.lock")


def acquire_uploader_lock() -> int | None:
    """fd holding the exclusive lock, or None when another uploader holds it (non-blocking)."""
    fd = os.open(os.environ.get("TPT_UPLOADER_LOCK", UPLOADER_LOCK), os.O_CREAT | os.O_RDWR | os.O_CLOEXEC, 0o666)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        return None
    return fd


def tick(
    uploader_path: str,
    cdp_port: int = 9666,
    timeout_s: int | None = None,
    notify_fn=None,
) -> dict:
    """Advance the serialized upload queue by one step (check running job, else start next)."""
    cap_s = UPLOAD_TIMEOUT_S if timeout_s is None else int(timeout_s)
    now_dt = datetime.now(timezone.utc)
    now = now_dt.isoformat(timespec="seconds")

    with UPLOAD_LOCK:
        running = SDB.rows("SELECT * FROM upload_queue WHERE status = 'uploading' ORDER BY created_at")
        for r in running:
            pid = r.get("pid")
            alive = _alive(pid)
            st_dt = _parse_iso(r.get("started_at"))
            elapsed = (now_dt - st_dt).total_seconds() if st_dt else 0.0

            if alive and elapsed <= cap_s:
                continue

            if alive and elapsed > cap_s:
                _kill_proc_group(pid)
                err = f"upload timed out after {int(cap_s)}s"
                if int(r.get("attempts") or 1) < int(r.get("max_attempts") or 1):
                    SDB.execute(
                        "UPDATE upload_queue SET status = 'queued', pid = NULL, started_at = NULL, error = ? WHERE id = ?",
                        (err, r["id"]),
                    )
                else:
                    SDB.execute(
                        "UPDATE upload_queue SET status = 'failed', ended_at = ?, error = ? WHERE id = ?",
                        (now, err, r["id"]),
                    )
                    if notify_fn:
                        try:
                            notify_fn(r, "failed", err)
                        except Exception:
                            pass
                continue

            # Process exited
            st = _rj(os.path.join(r["product_dir"], "upload-status.json"), {}) or {}
            up_status = str(st.get("status") or "")
            res_json = json.dumps(st, ensure_ascii=False)[:16000]
            if up_status in _TERMINAL_DONE:
                SDB.execute(
                    "UPDATE upload_queue SET status = 'done', ended_at = ?, error = '', result_json = ? WHERE id = ?",
                    (now, res_json, r["id"]),
                )
                if notify_fn:
                    try:
                        notify_fn(r, "done", up_status)
                    except Exception:
                        pass
            else:
                skipped = st.get("skipped") or []
                err = str(st.get("error") or up_status or "uploader exited without saving draft")[:400]
                if skipped and not st.get("error"):
                    err = f"{up_status}: skipped {', '.join(str(x) for x in skipped[:4])}"[:400]
                if int(r.get("attempts") or 1) < int(r.get("max_attempts") or 1) and _is_transient_failure(st, err):
                    SDB.execute(
                        "UPDATE upload_queue SET status = 'queued', pid = NULL, started_at = NULL, error = ?, result_json = ? WHERE id = ?",
                        (f"retrying: {err[:300]}", res_json, r["id"]),
                    )
                else:
                    SDB.execute(
                        "UPDATE upload_queue SET status = 'failed', ended_at = ?, error = ?, result_json = ? WHERE id = ?",
                        (now, err, res_json, r["id"]),
                    )
                    if notify_fn:
                        try:
                            notify_fn(r, "failed", err)
                        except Exception:
                            pass

        still_running = SDB.rows("SELECT id FROM upload_queue WHERE status = 'uploading'")
        if still_running:
            return {"action": "busy", "running": len(still_running)}

        nxt = SDB.row("SELECT * FROM upload_queue WHERE status = 'queued' ORDER BY created_at LIMIT 1")
        if not nxt:
            return {"action": "idle"}

        if not os.path.isfile(uploader_path):
            SDB.execute(
                "UPDATE upload_queue SET status = 'failed', ended_at = ?, error = ? WHERE id = ?",
                (now, f"uploader script not found: {uploader_path}", nxt["id"]),
            )
            return {"action": "error", "error": "missing uploader"}

        if not cdp_ok(cdp_port):
            SDB.execute(
                "UPDATE upload_queue SET error = ? WHERE id = ?",
                (f"waiting for TpT browser on CDP :{cdp_port}", nxt["id"]),
            )
            return {"action": "waiting_cdp"}

        d = nxt["product_dir"]
        args = [sys.executable, uploader_path, "--slug", nxt["slug"], "--product-dir", d]
        if nxt.get("submit"):
            args.append("--submit")
        log_path = os.path.join(d, "tpt-upload.log")
        os.makedirs(d, exist_ok=True)
        lf = open(log_path, "a", encoding="utf-8")
        lf.write(f"\n=== {now} queued upload start (job {nxt['id']}): {' '.join(args)}\n")
        lf.flush()
        env = dict(os.environ)
        env["PYTHONUNBUFFERED"] = "1"
        env["TPT_CDP_PORT"] = str(int(cdp_port))
        lock_fd = acquire_uploader_lock()
        if lock_fd is None:
            SDB.execute(
                "UPDATE upload_queue SET error = ? WHERE id = ?",
                ("waiting: the shared TpT upload browser is busy with another upload", nxt["id"]),
            )
            lf.close()
            return {"action": "waiting_lock"}

        try:
            pr = subprocess.Popen(
                args,
                cwd=os.path.dirname(uploader_path) or None,
                stdin=subprocess.DEVNULL,
                stdout=lf,
                stderr=subprocess.STDOUT,
                env=env,
                start_new_session=True,
                pass_fds=(lock_fd,),
            )
        finally:
            os.close(lock_fd)   # the uploader child keeps the lock until it exits
        lf.close()
        _wj(os.path.join(d, "tpt-upload.job.json"), {"pid": pr.pid, "started": now, "submit": bool(nxt.get("submit")), "job_id": nxt["id"]})
        SDB.execute(
            "UPDATE upload_queue SET status = 'uploading', pid = ?, started_at = ?, attempts = attempts + 1, error = '' WHERE id = ?",
            (pr.pid, now, nxt["id"]),
        )
        return {"action": "started", "id": nxt["id"], "slug": nxt["slug"], "pid": pr.pid}


# ---------------------------------------------------------------- storefront reconciliation
def _default_fetch(url: str) -> tuple[str, str]:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.geturl(), resp.read().decode("utf-8", "replace")


def _extract_jsonld_product(body: str) -> dict:
    def find_prod(obj):
        if isinstance(obj, dict):
            t = obj.get("@type")
            if t == "Product" or (isinstance(t, list) and "Product" in t):
                return obj
            for key in ("@graph", "mainEntity"):
                if key in obj:
                    got = find_prod(obj[key])
                    if got:
                        return got
        elif isinstance(obj, list):
            for item in obj:
                got = find_prod(item)
                if got:
                    return got
        return None

    for m in re.finditer(r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', body or "", re.I | re.S):
        raw = m.group(1).strip()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except Exception:
            continue
        got = find_prod(data)
        if got:
            return got
    return {}


def _tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", str(text or "").lower())) - _STOP_WORDS


def _match_slug(title: str, item_id: str, local_index: list[tuple[str, set[str], str]]) -> str | None:
    for slug, _toks, known_id in local_index:
        if known_id and str(known_id) == str(item_id):
            return slug
    tt = _tokens(title)
    if not tt:
        return None
    best_slug = None
    best_score = 0.0
    for slug, ltoks, _known_id in local_index:
        union = len(tt | ltoks)
        if not union:
            continue
        score = len(tt & ltoks) / union
        if score > best_score:
            best_score = score
            best_slug = slug
    return best_slug if best_score >= 0.72 else None


def reconcile_storefront(
    products_root: str = "/opt/tpt/TPT/products",
    store_url: str = DEFAULT_STORE_URL,
    fetch_fn=None,
    stamp_files: bool = True,
) -> dict:
    """Reconcile local products/ against public InStock TpT storefront listings."""
    fetch = fetch_fn or _default_fetch
    pdir = Path(products_root)
    discovered_ids: list[str] = []
    seen: set[str] = set()
    fetch_errors: list[str] = []

    for page in range(1, 11):
        try:
            _url, body = fetch(f"{store_url}?page={page}")
        except Exception as exc:
            fetch_errors.append(f"page {page}: {exc}")
            break
        pids = re.findall(r"/Product/[A-Za-z0-9\-_]+-(\d{7,9})", body)
        added = 0
        for pid in pids:
            if pid not in seen:
                seen.add(pid)
                discovered_ids.append(pid)
                added += 1
        if added == 0:
            break

    local_index: list[tuple[str, set[str], str]] = []
    slugs = sorted(p.name for p in pdir.iterdir() if p.is_dir() and not p.name.startswith((".", "_"))) if pdir.is_dir() else []
    slug_set = set(slugs)

    for slug in slugs:
        d = pdir / slug
        lst = _rj(d / "listing.json", {}) or {}
        up = _rj(d / "upload-status.json", {}) or {}
        saved_url = str(((up.get("saved_check") or {}).get("url")) or up.get("url") or "")
        m = re.search(r"/editNext/(\d+)", saved_url)
        known_id = (m.group(1) if m else "") or str(up.get("item_id") or lst.get("tpt_item_id") or "")
        title = str(lst.get("title") or slug.replace("-", " "))
        local_index.append((slug, _tokens(title), known_id))

    def _inspect_item(pid: str) -> dict | None:
        try:
            url, body = fetch(f"https://www.teacherspayteachers.com/Product/{pid}")
        except Exception:
            return None
        if "/Product/" not in url or not re.search(r'"availability"\s*:\s*"InStock"', body):
            return None
        ld = _extract_jsonld_product(body)
        title = _html.unescape(str(ld.get("name") or "")).strip()
        if not title:
            tm = re.search(r"<title>([^<]+)</title>", body, re.I)
            title = _html.unescape(tm.group(1)).split("|")[0].strip() if tm else f"Product {pid}"
        return {"item_id": pid, "url": url, "title": title}

    live_items: list[dict] = []
    if discovered_ids:
        with ThreadPoolExecutor(max_workers=min(6, len(discovered_ids))) as ex:
            for item in ex.map(_inspect_item, discovered_ids):
                if item:
                    live_items.append(item)

    now = _now()
    matched_slugs: dict[str, dict] = {}
    unmatched_live: list[dict] = []
    for item in live_items:
        slug = _match_slug(item["title"], item["item_id"], local_index)
        if not slug:
            unmatched_live.append(item)
            continue
        matched_slugs[slug] = item
        if stamp_files:
            up_path = pdir / slug / "upload-status.json"
            cur = _rj(up_path, {})
            if not isinstance(cur, dict):
                cur = {}
            cur.update({
                "storefront_live": True,
                "storefront_item_id": item["item_id"],
                "storefront_url": item["url"],
                "storefront_checked_at": now,
            })
            if not cur.get("status"):
                cur["status"] = "live_on_storefront"
            _wj(up_path, cur)

    live_on_storefront: list[str] = []
    draft_verified: list[str] = []
    needs_attention: list[str] = []
    ready_to_upload: list[str] = []
    superseded_or_incomplete: list[str] = []

    for slug in slugs:
        d = pdir / slug
        up = _rj(d / "upload-status.json", {}) or {}
        st = str(up.get("status") or "")
        if slug in matched_slugs or up.get("storefront_live"):
            live_on_storefront.append(slug)
        elif st in _TERMINAL_DONE:
            draft_verified.append(slug)
        elif st in ("submit_problem", "form_filled_not_submitted", "upload_failed"):
            needs_attention.append(slug)
        else:
            pqa = (_rj(d / "qa" / "pages.json", {}) or {}).get("status")
            mqa = (_rj(d / "qa" / "marketing.json", {}) or {}).get("status")
            has_lst = (d / "listing.json").is_file()
            has_pdf = any(p.suffix.lower() == ".pdf" for p in d.iterdir() if p.is_file())
            if f"{slug}-v2" in slug_set or not (pqa == "pass" and mqa == "pass" and has_lst and has_pdf):
                superseded_or_incomplete.append(slug)
            else:
                ready_to_upload.append(slug)

    return {
        "checked_at": now,
        "storefront_url": store_url,
        "discovered_count": len(discovered_ids),
        "live_count": len(live_items),
        "matched_count": len(matched_slugs),
        "unmatched_live": unmatched_live,
        "fetch_errors": fetch_errors,
        "live_on_storefront": live_on_storefront,
        "draft_verified": draft_verified,
        "needs_attention": needs_attention,
        "ready_to_upload": ready_to_upload,
        "superseded_or_incomplete": superseded_or_incomplete,
    }
