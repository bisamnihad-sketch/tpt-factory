"""Automated iTpT pipeline health probes and deduplicated Telegram alerts.

CLI:
  PYTHONPATH=tools .venv/bin/python -m saas.health --json --dry-run
  PYTHONPATH=tools .venv/bin/python -m saas.health --alert
  PYTHONPATH=tools .venv/bin/python -m saas.health --digest
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import db as SDB

DEFAULT_ROOT = os.environ.get("OAK_ROOT", "/opt/tpt/TPT")
DEFAULT_PINTEREST_DIR = os.environ.get("TPT_PINTEREST_DIR", "/opt/tpt-pinterest-publisher")
DEFAULT_BACKUPS_DIR = os.environ.get("TPT_BACKUPS_DIR", "/opt/tpt/backups")
DEFAULT_ALERT_STATE = os.environ.get("TPT_HEALTH_STATE", "/opt/tpt/data/health_alert_state.json")
DEFAULT_CDP_PORT = int(os.environ.get("TPT_CDP_PORT", "9666"))

_SEV_RANK = {"ok": 0, "info": 0, "warn": 1, "critical": 2}


def _now_dt() -> datetime:
    return datetime.now(timezone.utc)


def _now_iso() -> str:
    return _now_dt().isoformat(timespec="seconds")


def _parse_iso(val: str | None) -> datetime | None:
    if not val:
        return None
    try:
        dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _read_json(path: str | Path, default=None):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def _write_json(path: str | Path, obj) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=".hl.", suffix=".tmp")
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


def _worst_sev(*sevs: str) -> str:
    best = "ok"
    for s in sevs:
        if _SEV_RANK.get(s, 0) > _SEV_RANK.get(best, 0):
            best = s
    return best


def _tg_config() -> tuple[str, str]:
    tok = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_HOME_CHAT", "8308289676").strip()
    if not tok and os.path.isfile("/root/.hermes/.env"):
        try:
            with open("/root/.hermes/.env", encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if line.startswith("TELEGRAM_BOT_TOKEN="):
                        tok = line.split("=", 1)[1].strip().strip("\"'")
                    elif line.startswith("TELEGRAM_HOME_CHAT="):
                        chat = line.split("=", 1)[1].strip().strip("\"'") or chat
        except Exception:
            pass
    return tok, chat


def _check_db(backups_dir: str) -> tuple[dict, list[dict]]:
    alerts: list[dict] = []
    db_ok = False
    try:
        SDB.row("SELECT 1 ok")
        db_ok = True
    except Exception as exc:
        alerts.append({
            "id": "db_unreachable",
            "severity": "critical",
            "title": "SQLite DB unreachable",
            "detail": str(exc)[:200],
        })

    backups = sorted(glob.glob(os.path.join(backups_dir, "app-*.db")))
    latest_backup = os.path.basename(backups[-1]) if backups else None
    backup_age_h = None
    backup_sev = "ok"
    if not backups:
        backup_sev = "warn"
        alerts.append({
            "id": "backup_missing",
            "severity": "warn",
            "title": "No SQLite backup found",
            "detail": f"No app-*.db files in {backups_dir}",
        })
    else:
        age_s = max(0.0, time.time() - os.path.getmtime(backups[-1]))
        backup_age_h = round(age_s / 3600.0, 1)
        if backup_age_h > 36.0:
            backup_sev = "warn"
            alerts.append({
                "id": "backup_stale",
                "severity": "warn",
                "title": "SQLite backup stale",
                "detail": f"Latest backup {latest_backup} is {backup_age_h}h old (>36h)",
            })

    sev = _worst_sev("critical" if not db_ok else "ok", backup_sev)
    return {
        "status": sev,
        "db_ok": db_ok,
        "latest_backup": latest_backup,
        "backup_age_h": backup_age_h,
    }, alerts



def _drive_storage_quota() -> dict | None:
    """Live Drive storageQuota, or None when the check could not run."""
    try:
        from . import drive as DRIVE
        return DRIVE.storage_quota()
    except Exception:
        return None


def _quota_has_room(quota: dict | None) -> bool | None:
    """True if Drive has free space, False if it is full, None if unknown."""
    if not quota or quota.get("usage") is None:
        return None
    limit = quota.get("limit")
    if limit is None:
        return True
    try:
        return int(quota["usage"]) < int(limit)
    except (TypeError, ValueError):
        return None


def _is_quota_error(err: str) -> bool:
    low = (err or "").lower()
    if "quota" in low or "storage" in low:
        return True
    # Older audit rows were stored at 206 chars and cut off before "quota"/"storage".
    # The auto-deliver quota failure was HttpError 403 on the Drive upload endpoint.
    if "httperror 403" in low and (
        "googleapis.com/upload/drive" in low or "/drive/v3/files" in low
    ):
        return True
    return False


def _drive_records_for_slug(root: str, slug: str) -> list[dict]:
    if not slug:
        return []
    paths = [os.path.join(root, "products", slug, "drive.json")]
    paths.extend(glob.glob(os.path.join(root, "workspaces", "*", "products", slug, "drive.json")))
    recs: list[dict] = []
    for fp in paths:
        if os.path.isfile(fp):
            recs.append(_read_json(fp, {}) or {})
    return recs


def _drive_delivery_succeeded(root: str, slug: str) -> bool:
    """True when the product's current drive.json already records a successful delivery."""
    return any((d or {}).get("status") == "done" for d in _drive_records_for_slug(root, slug))


def _check_drive(root: str, now: datetime) -> tuple[dict, list[dict]]:
    alerts: list[dict] = []
    cutoff_7d = now - timedelta(days=7)
    cutoff_24h = now - timedelta(hours=24)

    patterns = [
        os.path.join(root, "products", "*", "drive.json"),
        os.path.join(root, "workspaces", "*", "products", "*", "drive.json"),
    ]
    failed_recent: list[dict] = []
    failed_24h = 0
    for pat in patterns:
        for fp in glob.glob(pat):
            d = _read_json(fp, {}) or {}
            if d.get("status") != "failed":
                continue
            dt = _parse_iso(d.get("tried_at"))
            if dt is None:
                dt = datetime.fromtimestamp(os.path.getmtime(fp), tz=timezone.utc)
            if dt >= cutoff_7d:
                slug = os.path.basename(os.path.dirname(fp))
                err = str(d.get("error") or "")
                failed_recent.append({"slug": slug, "tried_at": dt.isoformat(timespec="seconds"), "error": err[:400]})
                if dt >= cutoff_24h:
                    failed_24h += 1

    # Also check audit_log for recent failures not yet reflected or across tenants.
    # A later successful delivery (drive.json status=done) supersedes a historical audit failure.
    audit_fails = 0
    audit_err = ""
    try:
        rows = SDB.rows(
            "SELECT ts, target, detail FROM audit_log WHERE action = 'drive_deliver_failed' AND ts >= ? ORDER BY id DESC LIMIT 20",
            (cutoff_24h.isoformat(timespec="seconds"),),
        )
        kept = []
        for row in rows or []:
            slug = str(row.get("target") or "").strip()
            if _drive_delivery_succeeded(root, slug):
                continue
            kept.append(row)
        audit_fails = len(kept)
        if kept:
            audit_err = str(kept[0].get("detail") or "")[:400]
    except Exception:
        pass

    failed_recent.sort(key=lambda x: x["tried_at"], reverse=True)
    latest_error = (failed_recent[0]["error"] if failed_recent else "") or audit_err
    affected = [x["slug"] for x in failed_recent]

    sev = "ok"
    if failed_24h > 0 or audit_fails > 0:
        sev = "critical"
    elif failed_recent:
        sev = "warn"

    quota_recent = [x for x in failed_recent if _is_quota_error(x["error"])]
    other_recent = [x for x in failed_recent if not _is_quota_error(x["error"])]
    audit_is_quota = bool(audit_err and _is_quota_error(audit_err))
    audit_is_other = bool(audit_fails and not audit_is_quota)

    live_quota = None
    quota_room = None
    if sev != "ok" and (quota_recent or audit_is_quota or _is_quota_error(latest_error)):
        # Only a successful live read can drop a historical quota alert.
        live_quota = _drive_storage_quota()
        quota_room = _quota_has_room(live_quota)

    if sev != "ok":
        suppress_quota = quota_room is True
        if suppress_quota and not other_recent and not audit_is_other:
            # Historical quota/storage failures only, and Drive currently has room.
            sev = "ok"
        elif suppress_quota and (other_recent or audit_is_other):
            other_24h = sum(
                1 for x in other_recent
                if _parse_iso(x["tried_at"]) is not None and _parse_iso(x["tried_at"]) >= cutoff_24h
            )
            if audit_is_other:
                other_24h = max(other_24h, audit_fails)
            other_sev = "critical" if other_24h > 0 else "warn"
            other_err = (other_recent[0]["error"] if other_recent else "") or (audit_err if audit_is_other else "")
            alerts.append({
                "id": "drive_delivery",
                "severity": other_sev,
                "title": "Google Drive delivery failing",
                "detail": f"{len(other_recent) or audit_fails} failed product(s) (24h={other_24h}): {other_err[:240]}",
            })
            sev = other_sev
        else:
            # Live quota is full, or the live check could not run: keep prior behaviour.
            is_quota = _is_quota_error(latest_error)
            alerts.append({
                "id": "drive_quota" if is_quota else "drive_delivery",
                "severity": sev,
                "title": "Google Drive quota exceeded" if is_quota else "Google Drive delivery failing",
                "detail": f"{len(failed_recent) or audit_fails} failed product(s) (24h={max(failed_24h, audit_fails)}): {latest_error[:240]}",
            })

    result = {
        "status": sev,
        "failed_count": len(failed_recent),
        "failed_24h": max(failed_24h, audit_fails),
        "affected_slugs": affected[:15],
        "latest_error": latest_error,
    }
    if live_quota is not None:
        result["quota_usage"] = live_quota.get("usage")
        result["quota_limit"] = live_quota.get("limit")
        result["quota_has_room"] = quota_room
    return result, alerts


def _systemd_unit_state(unit: str) -> dict | None:
    if not shutil.which("systemctl"):
        return None
    try:
        res = subprocess.run(
            ["systemctl", "show", "-p", "LoadState,ActiveState,SubState,Result", unit],
            capture_output=True, text=True, timeout=4,
        )
        if res.returncode != 0:
            return None
        info = {}
        for line in res.stdout.splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                info[k.strip()] = v.strip()
        if info.get("LoadState") != "loaded":
            return None
        return info
    except Exception:
        return None


def _check_pinterest(pinterest_dir: str, now: datetime) -> tuple[dict, list[dict]]:
    alerts: list[dict] = []
    state_path = os.path.join(pinterest_dir, "state.json")
    if not os.path.isdir(pinterest_dir):
        return {"status": "ok", "configured": False}, alerts

    st = _read_json(state_path, {}) or {}
    last_sync_dt = _parse_iso(st.get("last_sync"))
    sync_age_h = round((now - last_sync_dt).total_seconds() / 3600.0, 1) if last_sync_dt else None

    sev = "ok"
    if not st or last_sync_dt is None:
        sev = "warn"
        alerts.append({
            "id": "pinterest_no_state",
            "severity": "warn",
            "title": "Pinterest state missing",
            "detail": f"No valid last_sync in {state_path}",
        })
    elif sync_age_h is not None and sync_age_h > 36.0:
        sev = "critical"
        alerts.append({
            "id": "pinterest_sync_stale",
            "severity": "critical",
            "title": "Pinterest sync stale",
            "detail": f"last_sync was {sync_age_h}h ago (>36h); pending={st.get('pending', 0)}",
        })

    units = {}
    for unit in ("tpt-pinterest-sync.service", "tpt-pinterest-poster.service"):
        u = _systemd_unit_state(unit)
        if not u:
            continue
        units[unit] = u
        res_val = u.get("Result", "")
        if res_val and res_val != "success":
            sev = "critical"
            alerts.append({
                "id": f"systemd_{unit.replace('.', '_')}",
                "severity": "critical",
                "title": f"{unit} failed",
                "detail": f"ActiveState={u.get('ActiveState')} Result={res_val}",
            })

    return {
        "status": sev,
        "configured": True,
        "last_sync": st.get("last_sync"),
        "sync_age_h": sync_age_h,
        "pending": st.get("pending", 0),
        "posted": st.get("posted", 0),
        "failed": st.get("failed", 0),
        "units": units,
    }, alerts


def _check_upload_browser(cdp_port: int, now: datetime) -> tuple[dict, list[dict]]:
    alerts: list[dict] = []
    cdp_ok = False
    cdp_err = ""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{int(cdp_port)}/json/version", timeout=2) as r:
            cdp_ok = r.status == 200
    except Exception as exc:
        cdp_err = str(exc)[:140]

    sev = "ok"
    if not cdp_ok:
        sev = "critical"
        alerts.append({
            "id": "tpt_browser_down",
            "severity": "critical",
            "title": f"TpT upload browser down (CDP :{cdp_port})",
            "detail": cdp_err or "Connection refused",
        })

    queued_n = 0
    uploading_n = 0
    stalled_uploads: list[str] = []
    failed_24h = 0
    try:
        tbl = SDB.row("SELECT name FROM sqlite_master WHERE type='table' AND name='upload_queue'")
        if tbl:
            rows = SDB.rows("SELECT id, slug, status, started_at, ended_at FROM upload_queue WHERE status IN ('queued', 'uploading', 'failed')")
            cutoff = now - timedelta(hours=24)
            for r in rows:
                if r["status"] == "queued":
                    queued_n += 1
                elif r["status"] == "uploading":
                    uploading_n += 1
                    st_dt = _parse_iso(r.get("started_at"))
                    if st_dt and (now - st_dt).total_seconds() > 20 * 60:
                        stalled_uploads.append(r["slug"])
                elif r["status"] == "failed":
                    ed = _parse_iso(r.get("ended_at"))
                    if ed and ed >= cutoff:
                        failed_24h += 1
    except Exception:
        pass

    if stalled_uploads:
        sev = "critical"
        alerts.append({
            "id": "upload_stalled",
            "severity": "critical",
            "title": "TpT upload stalled (>20m)",
            "detail": ", ".join(stalled_uploads[:5]),
        })

    return {
        "status": sev,
        "cdp_ok": cdp_ok,
        "cdp_port": int(cdp_port),
        "queued": queued_n,
        "uploading": uploading_n,
        "stalled": stalled_uploads,
        "failed_24h": failed_24h,
    }, alerts


def _check_builds(root: str, now: datetime, stuck_min: int, stale_progress_min: int) -> tuple[dict, list[dict]]:
    alerts: list[dict] = []
    running_rows = []
    queued_n = 0
    failed_24h = 0
    try:
        running_rows = SDB.rows("SELECT id, pid, started_at, order_json FROM builds WHERE status = 'building'")
        qr = SDB.row("SELECT COUNT(*) n FROM builds WHERE status = 'queued'") or {}
        queued_n = int(qr.get("n") or 0)
        cutoff = (now - timedelta(hours=24)).isoformat(timespec="seconds")
        fr = SDB.row("SELECT COUNT(*) n FROM builds WHERE status = 'failed' AND ended_at >= ?", (cutoff,)) or {}
        failed_24h = int(fr.get("n") or 0)
    except Exception:
        pass

    stuck: list[dict] = []
    for r in running_rows:
        oid = r["id"]
        st_dt = _parse_iso(r.get("started_at"))
        elapsed_min = round((now - st_dt).total_seconds() / 60.0, 1) if st_dt else 0.0
        prog_path = os.path.join(root, "orders", f"{oid}.progress.json")
        prog_age_min = None
        if os.path.isfile(prog_path):
            prog_age_min = round(max(0.0, time.time() - os.path.getmtime(prog_path)) / 60.0, 1)
        if elapsed_min > stuck_min or (prog_age_min is not None and prog_age_min > stale_progress_min):
            stuck.append({"id": oid, "elapsed_min": elapsed_min, "progress_age_min": prog_age_min})

    sev = "ok"
    if stuck:
        sev = "critical"
        desc = "; ".join(f"{x['id']} (elapsed={x['elapsed_min']}m, prog_age={x['progress_age_min']}m)" for x in stuck[:4])
        alerts.append({
            "id": "builds_stuck",
            "severity": "critical",
            "title": f"{len(stuck)} build(s) stuck or stale",
            "detail": desc,
        })

    return {
        "status": sev,
        "running": len(running_rows),
        "queued": queued_n,
        "failed_24h": failed_24h,
        "stuck": stuck,
    }, alerts


def _check_host(root: str) -> tuple[dict, list[dict]]:
    alerts: list[dict] = []
    du = shutil.disk_usage(root)
    disk_free_gb = round(du.free / (1024 ** 3), 2)
    disk_used_pct = round((du.used / du.total) * 100.0, 1) if du.total else 0.0

    mem_avail_mb = None
    try:
        with open("/proc/meminfo", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("MemAvailable:"):
                    mem_avail_mb = round(int(line.split()[1]) / 1024.0, 1)
                    break
    except Exception:
        pass

    sev = "ok"
    if disk_used_pct >= 90.0:
        sev = _worst_sev(sev, "critical")
        alerts.append({"id": "disk_full", "severity": "critical", "title": "Disk critically full", "detail": f"{disk_used_pct}% used ({disk_free_gb} GB free)"})
    elif disk_used_pct >= 80.0:
        sev = _worst_sev(sev, "warn")
        alerts.append({"id": "disk_high", "severity": "warn", "title": "Disk usage high", "detail": f"{disk_used_pct}% used ({disk_free_gb} GB free)"})

    if mem_avail_mb is not None:
        if mem_avail_mb < 500.0:
            sev = _worst_sev(sev, "critical")
            alerts.append({"id": "ram_critical", "severity": "critical", "title": "Host RAM critically low", "detail": f"{mem_avail_mb} MB available"})
        elif mem_avail_mb < 900.0:
            sev = _worst_sev(sev, "warn")
            alerts.append({"id": "ram_low", "severity": "warn", "title": "Host RAM low", "detail": f"{mem_avail_mb} MB available"})

    return {
        "status": sev,
        "disk_free_gb": disk_free_gb,
        "disk_used_pct": disk_used_pct,
        "mem_avail_mb": mem_avail_mb,
    }, alerts


def _check_backlog(root: str) -> dict:
    pdir = os.path.join(root, "products")
    if not os.path.isdir(pdir):
        return {"status": "ok", "total": 0, "live": 0, "drafts": 0, "ready_to_upload": 0, "needs_attention": 0}
    slugs = [s for s in sorted(os.listdir(pdir)) if os.path.isdir(os.path.join(pdir, s)) and not s.startswith((".", "_"))]
    slug_set = set(slugs)
    live = 0
    drafts = 0
    ready = 0
    attention = 0
    for s in slugs:
        d = os.path.join(pdir, s)
        up = _read_json(os.path.join(d, "upload-status.json"), {}) or {}
        st = str(up.get("status") or "")
        if up.get("storefront_live"):
            live += 1
        elif st in ("draft_verified_inactive", "draft_saved_inactive"):
            drafts += 1
        elif st in ("submit_problem", "form_filled_not_submitted", "upload_failed"):
            attention += 1
        else:
            # Check if superseded by -v2
            if f"{s}-v2" in slug_set:
                continue
            pqa = (_read_json(os.path.join(d, "qa", "pages.json"), {}) or {}).get("status")
            mqa = (_read_json(os.path.join(d, "qa", "marketing.json"), {}) or {}).get("status")
            has_lst = os.path.isfile(os.path.join(d, "listing.json"))
            has_pdf = any(fn.endswith(".pdf") for fn in os.listdir(d))
            if pqa == "pass" and mqa == "pass" and has_lst and has_pdf:
                ready += 1
    return {
        "status": "ok",
        "total": len(slugs),
        "live": live,
        "drafts": drafts,
        "ready_to_upload": ready,
        "needs_attention": attention,
    }


def collect(
    root: str = DEFAULT_ROOT,
    pinterest_dir: str = DEFAULT_PINTEREST_DIR,
    cdp_port: int = DEFAULT_CDP_PORT,
    stuck_min: int = 75,
    stale_progress_min: int = 25,
    backups_dir: str = DEFAULT_BACKUPS_DIR,
) -> dict:
    """Run all subsystem probes and return a structured health report."""
    now = _now_dt()
    alerts: list[dict] = []

    db_res, a = _check_db(backups_dir)
    alerts.extend(a)
    drive_res, a = _check_drive(root, now)
    alerts.extend(a)
    pin_res, a = _check_pinterest(pinterest_dir, now)
    alerts.extend(a)
    up_res, a = _check_upload_browser(cdp_port, now)
    alerts.extend(a)
    bld_res, a = _check_builds(root, now, stuck_min=stuck_min, stale_progress_min=stale_progress_min)
    alerts.extend(a)
    host_res, a = _check_host(root)
    alerts.extend(a)
    backlog_res = _check_backlog(root)

    sev = _worst_sev(
        db_res["status"],
        drive_res["status"],
        pin_res["status"],
        up_res["status"],
        bld_res["status"],
        host_res["status"],
    )
    return {
        "ok": sev == "ok",
        "severity": sev,
        "checked_at": now.isoformat(timespec="seconds"),
        "checks": {
            "db": db_res,
            "drive": drive_res,
            "pinterest": pin_res,
            "upload_browser": up_res,
            "builds": bld_res,
            "host": host_res,
            "backlog": backlog_res,
        },
        "alerts": alerts,
    }


def _send_telegram(text: str, dry_run: bool = False) -> bool:
    if dry_run or os.environ.get("TPT_NO_TELEGRAM") == "1" or "ow-tests-" in os.environ.get("TPT_DB", ""):
        return False
    tok, chat = _tg_config()
    if not tok or not chat:
        return False
    body = json.dumps({"chat_id": chat, "text": text[:3900], "disable_web_page_preview": True}).encode("utf-8")
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{tok}/sendMessage",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status == 200
    except Exception:
        return False


def _format_digest(report: dict) -> str:
    c = report["checks"]
    b = c["builds"]
    d = c["drive"]
    p = c["pinterest"]
    u = c["upload_browser"]
    h = c["host"]
    bl = c["backlog"]
    icon = "✅" if report["severity"] == "ok" else ("⚠️" if report["severity"] == "warn" else "🚨")
    lines = [
        f"{icon} iTpT Daily Health ({report['severity'].upper()})",
        f"• Builds: {b['running']} running, {b['queued']} queued, {b['failed_24h']} failed (24h)",
        f"• Drive: {d['status']} (24h failed={d['failed_24h']})",
        f"• Pinterest: {p['status']} (pending={p.get('pending', 0)}, sync_age={p.get('sync_age_h')}h)",
        f"• TpT Browser :{u['cdp_port']}: {'OK' if u['cdp_ok'] else 'DOWN'} (upload q={u['queued']})",
        f"• Catalog: {bl['live']} live, {bl['drafts']} draft, {bl['ready_to_upload']} ready, {bl['needs_attention']} check",
        f"• Host: disk {h['disk_used_pct']}% ({h['disk_free_gb']}GB free), RAM {h['mem_avail_mb']}MB",
    ]
    if report["alerts"]:
        lines.append("Active alerts:")
        for al in report["alerts"][:6]:
            lines.append(f"  - [{al['severity']}] {al['title']}: {al['detail'][:120]}")
    return "\n".join(lines)


def dispatch_alerts(
    report: dict,
    state_path: str = DEFAULT_ALERT_STATE,
    cooldown_s: int = 21600,
    digest: bool = False,
    dry_run: bool = False,
) -> dict:
    """Send deduplicated Telegram alerts on new/escalated/expired issues and recoveries."""
    now_ts = time.time()
    state = _read_json(state_path, {"active": {}}) or {"active": {}}
    active: dict = dict(state.get("active") or {})

    # Telegram only: leave all probes and dashboard health data intact.
    allowed = {"builds_stuck", "tpt_browser_down", "upload_stalled"}
    current_by_id = {a["id"]: a for a in (report.get("alerts") or []) if a["id"] in allowed}
    active = {aid: entry for aid, entry in active.items() if aid in allowed}
    to_notify: list[dict] = []
    recovered: list[str] = []

    for aid, al in current_by_id.items():
        prev = active.get(aid)
        escalated = bool(prev and _SEV_RANK.get(al["severity"], 0) > _SEV_RANK.get(prev.get("severity", "ok"), 0))
        expired = bool(prev and (now_ts - float(prev.get("last_sent") or 0)) >= cooldown_s)
        if not prev or escalated or expired:
            to_notify.append(al)

    for aid in list(active.keys()):
        if aid not in current_by_id:
            recovered.append(active[aid].get("title") or aid)
            active.pop(aid, None)

    messages: list[str] = []
    if to_notify or recovered:
        lines = []
        for al in to_notify:
            mark = "🚨" if al["severity"] == "critical" else "⚠️"
            lines.append(f"{mark} iTpT Alert [{al['severity'].upper()}]: {al['title']}\n   {al['detail']}")
        for title in recovered:
            lines.append(f"✅ iTpT Recovered: {title}")
        messages.append("\n".join(lines))

    if digest:
        messages.append(_format_digest(report))

    sent = False
    for msg in messages:
        if _send_telegram(msg, dry_run=dry_run):
            sent = True

    if not dry_run:
        for aid, al in current_by_id.items():
            prev = active.get(aid) or {}
            was_notified = any(x["id"] == aid for x in to_notify)
            active[aid] = {
                "severity": al["severity"],
                "title": al["title"],
                "first_seen": prev.get("first_seen") or _now_iso(),
                "last_sent": now_ts if (was_notified and sent) else float(prev.get("last_sent") or 0),
            }
        _write_json(state_path, {"updated_at": _now_iso(), "active": active})

    return {
        "sent": sent,
        "would_send": bool(messages),
        "notified_alerts": [a["id"] for a in to_notify],
        "recovered": recovered,
        "messages": messages,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="iTpT pipeline health probes and alerting")
    ap.add_argument("--json", action="store_true", help="print JSON health report")
    ap.add_argument("--alert", action="store_true", help="dispatch deduplicated Telegram alerts")
    ap.add_argument("--digest", action="store_true", help="send daily summary digest")
    ap.add_argument("--dry-run", action="store_true", help="evaluate without sending Telegram or updating state")
    args = ap.parse_args(argv)

    rep = collect()
    out: dict = {"health": rep}
    if args.alert or args.digest:
        out["dispatch"] = dispatch_alerts(rep, digest=args.digest, dry_run=args.dry_run)
    if args.json or not (args.alert or args.digest):
        print(json.dumps(out if (args.alert or args.digest) else rep, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
