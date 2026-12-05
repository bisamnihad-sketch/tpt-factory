"""End-to-end hardening regression tests for all 5 iTpT pipeline upgrades."""
from __future__ import annotations

import http.client
import json
import os
import subprocess
import sys
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from PIL import Image

import _support  # noqa: F401
import server
from oakwonder import autobuild, build as OWB, common as CM, draft as DR, grade as GR, second_opinion as SO
from saas import auth as SA, builds as BU, db as SDB, health as HEALTH, uploads as UP, users as SU, workspaces as WS


def _req(port: int, method: str, path: str, body: dict | None = None, cookie: str = "") -> tuple[int, dict]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    hdrs = {}
    raw = None
    if body is not None:
        hdrs["Content-Type"] = "application/json"
        raw = json.dumps(body).encode("utf-8")
    if cookie:
        hdrs["Cookie"] = cookie
    conn.request(method, path, body=raw, headers=hdrs)
    resp = conn.getresponse()
    data = resp.read().decode("utf-8", "replace")
    conn.close()
    try:
        return resp.status, json.loads(data)
    except Exception:
        return resp.status, {"raw": data}


class HealthProbeTests(unittest.TestCase):
    def setUp(self):
        _support.db()
        SDB.execute("DELETE FROM builds")
        SDB.execute("DELETE FROM audit_log")
        SDB.execute("DELETE FROM upload_queue")
        self.root = Path(_support.tmpdir("hl-root"))
        (self.root / "products" / "pack-a").mkdir(parents=True)
        (self.root / "orders").mkdir(parents=True)
        self.pdir = Path(_support.tmpdir("hl-pin"))
        self.bdir = Path(_support.tmpdir("hl-bak"))
        (self.bdir / "app-2026-12-02.db").write_text("db")

    def test_detects_drive_quota_pinterest_stale_cdp_down_and_stuck_build(self):
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        (self.root / "products" / "pack-a" / "drive.json").write_text(
            json.dumps({
                "status": "failed",
                "tried_at": now,
                "error": "HttpError 403: The user's Drive storage quota has been exceeded.",
            })
        )
        old_ts = (datetime.now(timezone.utc) - timedelta(hours=48)).isoformat(timespec="seconds")
        (self.pdir / "state.json").write_text(json.dumps({"last_sync": old_ts, "pending": 5}))

        old_started = (datetime.now(timezone.utc) - timedelta(minutes=95)).isoformat(timespec="seconds")
        SDB.execute(
            "INSERT INTO builds(id, user_id, kind, order_json, status, pid, created_at, started_at) "
            "VALUES('ord1', 'u1', 'build', '{}', 'building', 999999, ?, ?)",
            (old_started, old_started),
        )

        with mock.patch("shutil.which", return_value=None), \
             mock.patch.object(HEALTH, "_drive_storage_quota", return_value=None):
            rep = HEALTH.collect(
                root=str(self.root),
                pinterest_dir=str(self.pdir),
                cdp_port=59999,
                stuck_min=75,
                backups_dir=str(self.bdir),
            )
        self.assertEqual(rep["severity"], "critical")
        ids = {a["id"] for a in rep["alerts"]}
        self.assertIn("drive_quota", ids)
        self.assertIn("pinterest_sync_stale", ids)
        self.assertIn("tpt_browser_down", ids)
        self.assertIn("builds_stuck", ids)


    def _write_drive_fail(self, slug: str, error: str, hours_ago: float = 1):
        d = self.root / "products" / slug
        d.mkdir(parents=True, exist_ok=True)
        tried = (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat(timespec="seconds")
        (d / "drive.json").write_text(json.dumps({
            "status": "failed",
            "tried_at": tried,
            "error": error,
        }))

    def _collect_drive_only(self, quota):
        with mock.patch("shutil.which", return_value=None), \
             mock.patch.object(HEALTH, "_drive_storage_quota", return_value=quota):
            return HEALTH.collect(
                root=str(self.root),
                pinterest_dir=str(self.pdir),
                cdp_port=59999,
                stuck_min=75,
                backups_dir=str(self.bdir),
            )

    def test_stale_quota_alert_clears_when_drive_has_room(self):
        self._write_drive_fail(
            "pack-a",
            "HttpError 403: The user\'s Drive storage quota has been exceeded.",
        )
        (self.pdir / "state.json").write_text(json.dumps({
            "last_sync": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "pending": 0,
        }))
        rep = self._collect_drive_only({"usage": 47916627196, "limit": 5497558138880})
        ids = {a["id"] for a in rep["alerts"]}
        self.assertNotIn("drive_quota", ids)
        self.assertEqual(rep["checks"]["drive"]["status"], "ok")
        self.assertTrue(rep["checks"]["drive"]["quota_has_room"])
        self.assertEqual(rep["checks"]["drive"]["failed_count"], 1)

    def test_quota_alert_remains_when_live_quota_check_fails(self):
        self._write_drive_fail(
            "pack-a",
            "HttpError 403: The user\'s Drive storage quota has been exceeded.",
        )
        (self.pdir / "state.json").write_text(json.dumps({
            "last_sync": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "pending": 0,
        }))
        rep = self._collect_drive_only(None)
        ids = {a["id"] for a in rep["alerts"]}
        self.assertIn("drive_quota", ids)
        self.assertEqual(rep["checks"]["drive"]["status"], "critical")
        self.assertNotIn("quota_has_room", rep["checks"]["drive"])

    def test_quota_alert_remains_when_drive_is_actually_full(self):
        self._write_drive_fail(
            "pack-a",
            "HttpError 403: The user\'s Drive storage quota has been exceeded.",
        )
        (self.pdir / "state.json").write_text(json.dumps({
            "last_sync": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "pending": 0,
        }))
        rep = self._collect_drive_only({"usage": 5497558138880, "limit": 5497558138880})
        ids = {a["id"] for a in rep["alerts"]}
        self.assertIn("drive_quota", ids)
        self.assertEqual(rep["checks"]["drive"]["status"], "critical")
        self.assertFalse(rep["checks"]["drive"]["quota_has_room"])

    def test_non_quota_delivery_alert_not_cleared_when_drive_has_room(self):
        self._write_drive_fail(
            "pack-a",
            "HttpError 403: The user\'s Drive storage quota has been exceeded.",
            hours_ago=2,
        )
        self._write_drive_fail(
            "pack-b",
            "HttpError 401: Invalid Credentials",
            hours_ago=1,
        )
        (self.pdir / "state.json").write_text(json.dumps({
            "last_sync": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "pending": 0,
        }))
        rep = self._collect_drive_only({"usage": 100, "limit": 10000})
        ids = {a["id"] for a in rep["alerts"]}
        self.assertNotIn("drive_quota", ids)
        self.assertIn("drive_delivery", ids)
        self.assertEqual(rep["checks"]["drive"]["status"], "critical")
        self.assertTrue(rep["checks"]["drive"]["quota_has_room"])



    def _write_pinterest_ok(self):
        (self.pdir / "state.json").write_text(json.dumps({
            "last_sync": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "pending": 0,
        }))

    def _insert_audit_fail(self, slug: str, detail: str, hours_ago: float = 1):
        ts = (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat(timespec="seconds")
        SDB.execute(
            "INSERT INTO audit_log(ts, action, target, detail) VALUES(?, 'drive_deliver_failed', ?, ?)",
            (ts, slug, detail),
        )

    def test_audit_failure_ignored_when_drive_json_is_done(self):
        truncated = (
            "auto: upload of pack-a-packet.pdf failed after 3 tries: "
            "<HttpError 403 when requesting https://www.googleapis.com/upload/drive/v3/files"
            "?fields=id%2Cname%2Csize%2CwebViewL"
        )
        self._insert_audit_fail("pack-a", truncated, hours_ago=22)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        (self.root / "products" / "pack-a" / "drive.json").write_text(json.dumps({
            "status": "done",
            "tried_at": now,
            "delivered_at": now,
            "error": "",
        }))
        self._write_pinterest_ok()
        # Even if the live quota check cannot run, a completed delivery clears the stale audit row.
        rep = self._collect_drive_only(None)
        ids = {a["id"] for a in rep["alerts"]}
        self.assertNotIn("drive_quota", ids)
        self.assertNotIn("drive_delivery", ids)
        self.assertEqual(rep["checks"]["drive"]["status"], "ok")
        self.assertEqual(rep["checks"]["drive"]["failed_24h"], 0)

    def test_truncated_quota_audit_clears_when_drive_has_room(self):
        truncated = (
            "auto: upload of pack-a-packet.pdf failed after 3 tries: "
            "<HttpError 403 when requesting https://www.googleapis.com/upload/drive/v3/files"
            "?fields=id%2Cname%2Csize%2CwebViewL"
        )
        self._insert_audit_fail("pack-a", truncated, hours_ago=1)
        self._write_pinterest_ok()
        rep = self._collect_drive_only({"usage": 47916627196, "limit": 5497558138880})
        ids = {a["id"] for a in rep["alerts"]}
        self.assertNotIn("drive_quota", ids)
        self.assertNotIn("drive_delivery", ids)
        self.assertEqual(rep["checks"]["drive"]["status"], "ok")
        self.assertTrue(rep["checks"]["drive"]["quota_has_room"])

    def test_truncated_quota_audit_remains_when_live_check_fails(self):
        truncated = (
            "auto: upload of pack-a-packet.pdf failed after 3 tries: "
            "<HttpError 403 when requesting https://www.googleapis.com/upload/drive/v3/files"
            "?fields=id%2Cname%2Csize%2CwebViewL"
        )
        self._insert_audit_fail("pack-a", truncated, hours_ago=1)
        self._write_pinterest_ok()
        rep = self._collect_drive_only(None)
        ids = {a["id"] for a in rep["alerts"]}
        self.assertIn("drive_quota", ids)
        self.assertEqual(rep["checks"]["drive"]["status"], "critical")


    def test_alert_dedup_and_recovery(self):
        state_file = str(self.root / "alert_state.json")
        rep_bad = {
            "severity": "critical",
            "alerts": [{"id": "drive_quota", "severity": "critical", "title": "Drive full", "detail": "403"}],
            "checks": {"builds": {"running": 0, "queued": 0, "failed_24h": 0}, "drive": {"status": "critical", "failed_24h": 1}, "pinterest": {"status": "ok"}, "upload_browser": {"cdp_port": 9666, "cdp_ok": True, "queued": 0}, "host": {"disk_used_pct": 10, "disk_free_gb": 50, "mem_avail_mb": 2000}, "backlog": {"live": 0, "drafts": 0, "ready_to_upload": 0, "needs_attention": 0}},
        }
        with mock.patch.object(HEALTH, "_send_telegram", return_value=True) as send:
            d1 = HEALTH.dispatch_alerts(rep_bad, state_path=state_file, cooldown_s=3600)
            self.assertEqual(d1["notified_alerts"], ["drive_quota"])
            self.assertTrue(d1["sent"])
            self.assertEqual(send.call_count, 1)

            # Second call within cooldown should suppress duplicate
            d2 = HEALTH.dispatch_alerts(rep_bad, state_path=state_file, cooldown_s=3600)
            self.assertEqual(d2["notified_alerts"], [])
            self.assertEqual(send.call_count, 1)

            # Recovery triggers once when alert clears
            rep_ok = dict(rep_bad, severity="ok", alerts=[])
            d3 = HEALTH.dispatch_alerts(rep_ok, state_path=state_file, cooldown_s=3600)
            self.assertEqual(d3["recovered"], ["Drive full"])
            self.assertEqual(send.call_count, 2)


class UploadQueueAndReconcileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ws_dir = _support.tmpdir("up-ws")
        WS.WS_BASE = cls.ws_dir
        cls.data_dir = _support.tmpdir("up-data")
        cls._orig = (server.DATA, server.PULLS)
        server.DATA = cls.data_dir
        server.PULLS = os.path.join(cls.data_dir, "pulls")
        os.makedirs(server.PULLS, exist_ok=True)
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
        cls.httpd.daemon_threads = True
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.port = cls.httpd.server_address[1]

    @classmethod
    def tearDownClass(cls):
        server.DATA, server.PULLS = cls._orig
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def setUp(self):
        WS.WS_BASE = self.ws_dir
        _support.db()
        SDB.execute("DELETE FROM upload_queue")
        SDB.execute("DELETE FROM sessions")
        SDB.execute("DELETE FROM users")
        self.owner = SU.create(
            "owner-up@example.com", "StrongPass123!", role="owner",
            store_name="Oak & Wonder Studio", must_change_password=False,
        )
        self.tok, _ = SA.create_session(self.owner["id"], "test", "127.0.0.1")
        self.cookie = f"tpt_session={self.tok}"
        self.proot = Path(WS.project_root(self.owner)) / "products"
        self.proot.mkdir(parents=True, exist_ok=True)

    def test_serialized_upload_queue_and_http(self):
        p1 = self.proot / "alpha-pack"
        p2 = self.proot / "beta-pack"
        p_no_lst = self.proot / "missing-lst"
        for d in (p1, p2, p_no_lst):
            d.mkdir(parents=True, exist_ok=True)
        (p1 / "listing.json").write_text(json.dumps({"title": "Alpha Pack"}))
        (p2 / "listing.json").write_text(json.dumps({"title": "Beta Pack"}))

        code_bad, _ = UP.enqueue(self.owner["id"], "missing-lst", str(p_no_lst))
        self.assertEqual(code_bad, 400)

        c1, r1 = UP.enqueue(self.owner["id"], "alpha-pack", str(p1))
        self.assertEqual(c1, 200)
        c_dup, _ = UP.enqueue(self.owner["id"], "alpha-pack", str(p1))
        self.assertEqual(c_dup, 409)
        c2, r2 = UP.enqueue(self.owner["id"], "beta-pack", str(p2))
        self.assertEqual(c2, 200)
        self.assertEqual(r2["position"], 2)

        # Cancel beta via HTTP
        sc, body = _req(self.port, "POST", f"/api/uploads/queue/{r2['id']}/cancel", {}, self.cookie)
        self.assertEqual(sc, 200)
        self.assertEqual(body["job"]["status"], "cancelled")

        # Tick with fake uploader script that writes draft_verified_inactive
        fake_up = Path(_support.tmpdir("up-bin")) / "fake_upload.py"
        fake_up.write_text(
            "import json, pathlib, sys\n"
            "d = pathlib.Path(sys.argv[sys.argv.index('--product-dir')+1])\n"
            "(d / 'upload-status.json').write_text(json.dumps({'status': 'draft_verified_inactive', 'item_id': '999'}))\n"
        )
        with mock.patch.object(UP, "cdp_ok", return_value=True):
            t1 = UP.tick(str(fake_up), cdp_port=9666)
            self.assertEqual(t1["action"], "started")
            # Wait briefly for fake uploader to exit, then tick again to reap & finish
            for _ in range(30):
                UP.tick(str(fake_up), cdp_port=9666)
                job = UP.for_slug(self.owner["id"], "alpha-pack")
                if job and job["status"] == "done":
                    break
                time.sleep(0.05)
            job = UP.for_slug(self.owner["id"], "alpha-pack")
            self.assertEqual(job["status"], "done")

    def test_storefront_reconcile(self):
        root = Path(_support.tmpdir("rec-prod"))
        # 1. Live product
        d_live = root / "winter-counting-k"
        d_live.mkdir(parents=True)
        (d_live / "listing.json").write_text(json.dumps({"title": "Winter Counting Kindergarten Worksheets"}))
        (d_live / "winter-counting-k-packet.pdf").write_bytes(b"%PDF")
        # 2. Ready product
        d_ready = root / "christmas-math-1st"
        (d_ready / "qa").mkdir(parents=True)
        (d_ready / "qa" / "pages.json").write_text(json.dumps({"status": "pass"}))
        (d_ready / "qa" / "marketing.json").write_text(json.dumps({"status": "pass"}))
        (d_ready / "listing.json").write_text(json.dumps({"title": "Christmas Math 1st Grade"}))
        (d_ready / "christmas-math-1st-packet.pdf").write_bytes(b"%PDF")
        # 3. Draft verified
        d_draft = root / "grateful-prek"
        d_draft.mkdir(parents=True)
        (d_draft / "listing.json").write_text(json.dumps({"title": "Grateful PreK"}))
        (d_draft / "upload-status.json").write_text(json.dumps({"status": "draft_verified_inactive", "item_id": "123"}))

        def fake_fetch(url: str) -> tuple[str, str]:
            if "store/oak-wonder-studio?page=1" in url:
                return url, '<a href="/Product/Winter-Counting-Kindergarten-Worksheets-18505043">x</a>'
            if "store/oak-wonder-studio?page=" in url:
                return url, "<html></html>"
            if "/Product/18505043" in url:
                return url, '<script type="application/ld+json">{"@type":"Product","name":"Winter Counting Kindergarten Worksheets","offers":{"availability":"InStock"}}</script>'
            return url, ""

        rep = UP.reconcile_storefront(products_root=str(root), fetch_fn=fake_fetch, stamp_files=True)
        self.assertEqual(rep["live_count"], 1)
        self.assertEqual(rep["live_on_storefront"], ["winter-counting-k"])
        self.assertEqual(rep["ready_to_upload"], ["christmas-math-1st"])
        self.assertEqual(rep["draft_verified"], ["grateful-prek"])
        stamped = json.loads((d_live / "upload-status.json").read_text())
        self.assertTrue(stamped["storefront_live"])
        self.assertEqual(stamped["storefront_item_id"], "18505043")


class VisionArbitrationAndPrekTests(unittest.TestCase):
    def test_marketing_and_cover_arbitration(self):
        td = Path(_support.tmpdir("arb"))
        img = td / "thumb-2.png"
        Image.new("RGB", (64, 64), (255, 255, 255)).save(img)

        with mock.patch.object(SO, "ask", side_effect=[
            '{"verdict":"pass","reason":"flat clean pages"}',
            '{"verdict":"pass","reason":"shadow only, bare desk"}',
        ]):
            v, note, ballots = SO.arbitrate_marketing(img, {"asset": "thumb-2", "look_for": "flat pages"}, "false fail")
            self.assertEqual(v, "pass")
            self.assertIn("arbitrated 2/3", note)
            self.assertEqual(len(ballots), 2)

        with mock.patch.object(SO, "ask", side_effect=[
            '{"verdict":"pass","reason":"looks ok"}',
            '{"verdict":"fail","reason":"real overlap"}',
        ]):
            v, _note, _ = SO.arbitrate_cover(img, "clipped title")
            self.assertEqual(v, "fail")

    def test_prek_blocks_syllable_clap(self):
        self.assertIn("syllable_clap", GR.PREK_NOT_ON_GRADE)


class DirectBuildOrchestratorTests(unittest.TestCase):
    def setUp(self):
        _support.db()
        SDB.execute("DELETE FROM builds")
        self.ws_dir = _support.tmpdir("bld-ws")
        WS.WS_BASE = self.ws_dir
        self.root = Path(_support.tmpdir("bld-root"))
        (self.root / "orders" / "logs").mkdir(parents=True)
        (self.root / "control-center").mkdir(parents=True)
        (self.root / "products" / "test-pack-k").mkdir(parents=True)
        (self.root / "build" / "test-pack-k").mkdir(parents=True)
        (self.root / "orders" / "ord99.json").write_text(json.dumps({
            "order_id": "ord99",
            "term": "test pack",
            "grades": ["K"],
            "activity_pages": 10,
        }))
        (self.root / "build" / "test-pack-k" / "content.json").write_text(json.dumps({
            "slug": "test-pack-k",
            "grade": "K",
            "grades": ["K"],
            "activities": [{"type": "trace_words", "title": "Trace"}],
        }))
        (self.root / "build" / "test-pack-k" / "meta.json").write_text(json.dumps({"NP": 24}))

    def test_run_order_happy_and_bounded_repair(self):
        with mock.patch.object(CM, "ROOT", self.root), \
             mock.patch.object(OWB.PRG, "ROOT", self.root), \
             mock.patch.object(OWB.DR, "ORDER_DIR", self.root / "orders"), \
             mock.patch.object(OWB.DR, "BUILD_DIR", self.root / "build"), \
             mock.patch.object(OWB.AB, "_refuse_dirty_toolkit"), \
             mock.patch.object(OWB.DR, "draft", return_value=0):
            (self.root / "products" / "test-pack-k" / "listing.json").write_text(json.dumps({"title": "Test Pack"}))
            # First autobuild fails with exit 3, repair returns True, second passes
            (self.root / "build" / "test-pack-k" / "qa").mkdir(parents=True, exist_ok=True)
            (self.root / "build" / "test-pack-k" / "qa" / "pages.json").write_text(json.dumps({
                "status": "fail",
                "pages": [{"n": 4, "ok": False, "kind": "activity", "title": "Trace", "auto": [], "vision": {"note": "bad"}}],
            }))
            (self.root / "build" / "test-pack-k" / "meta.json").write_text(json.dumps({"NP": 24, "TOC": [[4, "Trace"]], "KEYMAP": {}}))
            with mock.patch.object(OWB.AB, "run_autobuild", side_effect=[3, 0]), \
                 mock.patch.object(OWB, "_repair_content", return_value=True):
                rc = OWB.run_order("ord99", timeout_min=10, max_repairs=2, allow_dirty=True)
            self.assertEqual(rc, 0)
            done = json.loads((self.root / "orders" / "ord99.done.json").read_text())
            self.assertTrue(done["qa_passed"])
            self.assertEqual(done["runner"], "ow-build")

    def test_run_order_writes_failed_when_repairs_exhausted(self):
        with mock.patch.object(CM, "ROOT", self.root), \
             mock.patch.object(OWB.PRG, "ROOT", self.root), \
             mock.patch.object(OWB.DR, "ORDER_DIR", self.root / "orders"), \
             mock.patch.object(OWB.DR, "BUILD_DIR", self.root / "build"), \
             mock.patch.object(OWB.AB, "_refuse_dirty_toolkit"), \
             mock.patch.object(OWB.DR, "draft", return_value=0), \
             mock.patch.object(OWB.AB, "run_autobuild", return_value=2), \
             mock.patch.object(OWB, "_repair_content", return_value=False):
            rc = OWB.run_order("ord99", timeout_min=10, max_repairs=1, allow_dirty=True)
        self.assertNotEqual(rc, 0)
        failed = json.loads((self.root / "orders" / "ord99.failed.json").read_text())
        self.assertEqual(failed["runner"], "ow-build")

    def test_order_db_reconciliation(self):
        u = SU.create("rec-ord@example.com", "StrongPass123!", role="owner", store_name="Test")
        ws = WS.ensure(u)
        o_file = Path(ws["data"]) / "orders.json"
        o_file.write_text(json.dumps([
            {"id": "o1", "term": "x", "grades": ["K"], "pages": 10, "status": "Building (Hermes)", "hermes_result": {"qa_passed": True}},
            {"id": "o2", "term": "y", "grades": ["K"], "pages": 10, "status": "Building (Hermes)"},
        ]))
        SDB.execute(
            "INSERT INTO builds(id, user_id, kind, order_json, status, created_at, ended_at, error) "
            "VALUES('o1', ?, 'build', '{}', 'done', '2026-12-02T10:00:00Z', '2026-12-02T10:20:00Z', '')",
            (u["id"],),
        )
        SDB.execute(
            "INSERT INTO builds(id, user_id, kind, order_json, status, created_at, ended_at, error) "
            "VALUES('o2', ?, 'build', '{}', 'failed', '2026-12-02T10:00:00Z', '2026-12-02T10:15:00Z', 'boom')",
            (u["id"],),
        )
        orders = server.orders_of(u)
        by_id = {o["id"]: o for o in orders}
        self.assertEqual(by_id["o1"]["status"], "Hermes done")
        self.assertEqual(by_id["o2"]["status"], "Hermes failed")
        self.assertEqual(by_id["o2"]["hermes_result"]["reason"], "boom")

    def test_hermes_start_uses_the_configured_runner_and_archives_old_results(self):
        u = SU.create("dir-run@example.com", "StrongPass123!", role="owner", store_name="Test")
        ws = WS.ensure(u)
        proj = Path(ws["root"])
        od = proj / "orders"
        od.mkdir(parents=True, exist_ok=True)
        (proj / "HERMES_PLAYBOOK.md").write_text("# playbook\n")
        (od / "o3.done.json").write_text('{"old": true}')
        order = {"id": "o3", "term": "snow", "grades": ["K"], "pages": 10, "chosen_blueprint": "A"}
        fake_pr = mock.Mock(pid=424242)
        cfg = dict(server.hcfg())
        cfg.update({"build_runner": "hermes", "bin": sys.executable,
                    "args": ["chat", "--in", "{project}", "--query-file", "{prompt_file}"]})
        with mock.patch.object(server, "hcfg", return_value=cfg), \
                mock.patch.object(server.subprocess, "Popen", return_value=fake_pr) as pop:
            res = server.hermes_start(order, u)
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["runner"], "hermes")
        cmd = pop.call_args[0][0]
        self.assertEqual(cmd[0], sys.executable)
        self.assertTrue((od / "o3.prompt.txt").is_file())
        self.assertFalse((od / "o3.done.json").exists())
        self.assertTrue(list((od / "_history").glob("o3-*.done.json")))
        written = json.loads((od / "o3.json").read_text())
        self.assertEqual(written["chosen_blueprint"], "A")

    def test_direct_runner_is_still_selectable(self):
        u = SU.create("dir-run2@example.com", "StrongPass123!", role="owner", store_name="Test")
        od = Path(WS.ensure(u)["root"]) / "orders"
        od.mkdir(parents=True, exist_ok=True)
        order = {"id": "o4", "term": "snow", "grades": ["K"], "pages": 10}
        cfg = dict(server.hcfg()); cfg["build_runner"] = "direct"
        with mock.patch.object(server, "hcfg", return_value=cfg), \
                mock.patch.object(server.subprocess, "Popen", return_value=mock.Mock(pid=5)) as pop:
            res = server.hermes_start(order, u)
        self.assertEqual(res["runner"], "direct")
        self.assertTrue(any("build" in str(x) for x in pop.call_args[0][0]))


class AdminBuildsControlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ws_dir = _support.tmpdir("ab-ws")
        WS.WS_BASE = cls.ws_dir
        cls.data_dir = _support.tmpdir("ab-data")
        cls._orig = (server.DATA, server.PULLS)
        server.DATA = cls.data_dir
        server.PULLS = os.path.join(cls.data_dir, "pulls")
        os.makedirs(server.PULLS, exist_ok=True)
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
        cls.httpd.daemon_threads = True
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.port = cls.httpd.server_address[1]

    @classmethod
    def tearDownClass(cls):
        server.DATA, server.PULLS = cls._orig
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def setUp(self):
        WS.WS_BASE = self.ws_dir
        _support.db()
        SDB.execute("DELETE FROM builds")
        SDB.execute("DELETE FROM sessions")
        SDB.execute("DELETE FROM users")
        self.owner = SU.create("owner-ab@example.com", "StrongPass123!", role="owner", store_name="Oak & Wonder Studio", must_change_password=False)
        self.saas = SU.create("saas-ab@example.com", "StrongPass123!", role="user", store_name="Sunny Desk", must_change_password=False)
        self.otok, _ = SA.create_session(self.owner["id"], "test", "127.0.0.1")
        self.utok, _ = SA.create_session(self.saas["id"], "test", "127.0.0.1")
        self.ocookie = f"tpt_session={self.otok}"
        self.ucookie = f"tpt_session={self.utok}"

    def test_admin_builds_list_pause_resume_stop_delete_and_rbac(self):
        # 1. Seed a queued SaaS user order and a running dummy owner process
        o_saas = {"id": "saas0001", "term": "winter math", "grades": ["K"], "pages": 10, "status": "Queued for build"}
        o_own = {"id": "own00001", "term": "christmas ela", "grades": ["1st"], "pages": 12, "status": "Building (Hermes)"}
        server.save_orders(self.saas, [o_saas])
        server.save_orders(self.owner, [o_own])

        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        pr = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)", "oakwonder.build"],
            start_new_session=True,
        )
        try:
            log_p = Path(WS.project_root(self.owner)) / "orders" / "logs"
            log_p.mkdir(parents=True, exist_ok=True)
            (log_p / "own00001.log").write_text("line 1\nline 2\n")
            SDB.execute(
                "INSERT INTO builds(id, user_id, kind, order_json, status, pid, log_path, created_at, started_at) "
                "VALUES('own00001', ?, 'build', ?, 'building', ?, ?, ?, ?)",
                (self.owner["id"], json.dumps(o_own), pr.pid, str(log_p / "own00001.log"), now, now),
            )
            SDB.execute(
                "INSERT INTO builds(id, user_id, kind, order_json, status, created_at) "
                "VALUES('saas0001', ?, 'build', ?, 'queued', ?)",
                (self.saas["id"], json.dumps(o_saas), now),
            )

            # Non-owner is blocked with 403
            sc, _ = _req(self.port, "GET", "/api/admin/builds", None, self.ucookie)
            self.assertEqual(sc, 403)
            sc, _ = _req(self.port, "POST", "/api/admin/builds/own00001/pause", {}, self.ucookie)
            self.assertEqual(sc, 403)

            # Owner sees both builds with clear account attribution
            sc, body = _req(self.port, "GET", "/api/admin/builds", None, self.ocookie)
            self.assertEqual(sc, 200)
            by_id = {b["id"]: b for b in body["builds"]}
            self.assertTrue(by_id["own00001"]["is_owner"])
            self.assertFalse(by_id["saas0001"]["is_owner"])
            self.assertEqual(by_id["saas0001"]["store_name"], "Sunny Desk")

            # Pause running owner build -> SIGSTOP state 'T'
            sc, res = _req(self.port, "POST", "/api/admin/builds/own00001/pause", {}, self.ocookie)
            self.assertEqual(sc, 200)
            self.assertEqual(res["build"]["status"], "paused")
            st_char = Path(f"/proc/{pr.pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
            self.assertEqual(st_char, "T")

            # Resume paused owner build -> SIGCONT running again
            sc, res = _req(self.port, "POST", "/api/admin/builds/own00001/resume", {}, self.ocookie)
            self.assertEqual(sc, 200)
            self.assertEqual(res["build"]["status"], "building")

            # Pause again then Stop -> SIGCONT + SIGTERM cleanly terminates paused proc
            sc, _ = _req(self.port, "POST", "/api/admin/builds/own00001/pause", {}, self.ocookie)
            self.assertEqual(sc, 200)
            sc, res = _req(self.port, "POST", "/api/admin/builds/own00001/stop", {}, self.ocookie)
            self.assertEqual(sc, 200)
            self.assertEqual(res["build"]["status"], "stopped")
            pr.wait(timeout=5)

            # Fetch log via admin endpoint
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
            conn.request("GET", "/api/admin/builds/own00001/log", headers={"Cookie": self.ocookie})
            lresp = conn.getresponse()
            ltxt = lresp.read().decode("utf-8")
            conn.close()
            self.assertEqual(lresp.status, 200)
            self.assertIn("line 2", ltxt)

            # Pause queued SaaS build then Delete it -> removed from DB & SaaS orders.json
            sc, res = _req(self.port, "POST", "/api/admin/builds/saas0001/pause", {}, self.ocookie)
            self.assertEqual(sc, 200)
            self.assertEqual(res["build"]["status"], "paused")
            sc, res = _req(self.port, "POST", "/api/admin/builds/saas0001/delete", {}, self.ocookie)
            self.assertEqual(sc, 200)
            self.assertIsNone(BU.get("saas0001"))
            self.assertEqual(server.orders_of(self.saas), [])
        finally:
            if pr.poll() is None:
                pr.kill()
                pr.wait(timeout=5)

    def test_catalog_handles_bool_in_grades(self):
        import catalog as CAT
        rows = [
            {"id": "p1", "title": "Winter Pack", "grades": ["K", False], "built": "2026-12-01", "pdf": None},
            {"id": "p2", "title": "Winter Pack", "grades": [True, "K"], "built": None, "pdf": None},
        ]
        with mock.patch.object(CAT, "_scan_user", return_value=rows):
            res = CAT.build([self.owner, self.saas], {}, {}, force=True)
        self.assertEqual(res["totals"]["products"], 4)


class ShapeHuntAndDraftReuseTests(unittest.TestCase):
    def test_shape_hunt_rejects_malformed_rows_cleanly(self):
        from oakwonder import activities_extra as AX

        for bad in ({"target": "circle"}, [["circle"]], "circle"):
            with self.assertRaises(ValueError):
                AX.act_shape_hunt(None, {"rows": bad})

    def test_draft_type_schemas_extracts_contract(self):
        out = DR._type_schemas(["shape_hunt", "bigger_smaller"])
        self.assertIn("shape_hunt:", out)
        self.assertIn("rows", out)
        self.assertIn("bigger_smaller:", out)
        self.assertIn("items", out)

    def test_build_redrafts_when_existing_content_fails_content_check(self):
        root = Path(_support.tmpdir("redraft"))
        (root / "orders" / "logs").mkdir(parents=True)
        (root / "products" / "test-pack-k").mkdir(parents=True)
        (root / "build" / "test-pack-k").mkdir(parents=True)
        (root / "orders" / "ord100.json").write_text(json.dumps({
            "order_id": "ord100",
            "term": "test pack",
            "grades": ["K"],
            "activity_pages": 1,
        }))
        (root / "build" / "test-pack-k" / "content.json").write_text(json.dumps({
            "order_id": "ord100",
            "slug": "test-pack-k",
            "grade": "K",
            "grades": ["K"],
            "activities": [],
        }))
        (root / "build" / "test-pack-k" / "art_plan.json").write_text(json.dumps({"items": []}))
        (root / "products" / "test-pack-k" / "listing.json").write_text(json.dumps({"title": "T"}))

        with mock.patch.object(CM, "ROOT", root), \
             mock.patch.object(OWB.PRG, "ROOT", root), \
             mock.patch.object(OWB.DR, "ORDER_DIR", root / "orders"), \
             mock.patch.object(OWB.DR, "BUILD_DIR", root / "build"), \
             mock.patch.object(OWB.AB, "_refuse_dirty_toolkit"), \
             mock.patch.object(OWB.CC, "check_content", return_value={"ok": False, "errors": ["bad"]}), \
             mock.patch.object(OWB.DR, "draft", return_value=0) as draft_fn, \
             mock.patch.object(OWB.AB, "run_autobuild", return_value=0):
            rc = OWB.run_order("ord100", timeout_min=10, allow_dirty=True)
        self.assertEqual(rc, 0)
        self.assertEqual(draft_fn.call_count, 1)


class AutonomousSwapTests(unittest.TestCase):
    def test_all_active_packet_types_have_schemas(self):
        from oakwonder import packet as PK

        active = [t for t in PK.TYPES if t not in ("maze", "custom_svg")]
        schemas = DR._type_schemas(active)
        for t in active:
            self.assertIn(f"- {t}:", schemas)

    def test_eligible_swap_types_respects_subject_grade_and_cap(self):
        content = {
            "grade": "K",
            "grades": ["K"],
            "term": "winter math kindergarten",
            "activities": [
                {"type": "ten_frames", "kind": "math"},
                {"type": "ten_frames", "kind": "math"},
                {"type": "shape_hunt", "kind": "math"},
            ],
        }
        elig = DR._eligible_swap_types(content, [3])
        self.assertNotIn("ten_frames", elig)         # at MAX_PER_MECHANIC=2
        self.assertNotIn("shape_hunt", elig)         # failing type excluded
        self.assertNotIn("trace_words", elig)        # ELA excluded for math term
        self.assertNotIn("count_money", elig)        # 2nd grade excluded for K
        self.assertIn("addition_pictures", elig)     # valid on-grade math replacement

    def test_repair_with_allow_swap_applies_valid_swap_and_rejects_invalid(self):
        content = {
            "grade": "K",
            "grades": ["K"],
            "term": "winter math",
            "activities": [
                {"type": "shape_hunt", "title": "Find Circle", "params": {"rows": "bad"}},
            ],
        }
        seen_prompts = []

        def fake_ask(prompt, model=None):
            seen_prompts.append(prompt)
            return json.dumps({
                "activities": {
                    "1": {
                        "type": "compare_quantities",
                        "title": "Compare Cocoa Cups",
                        "instr": "Circle the group with more.",
                        "skill": "counting and comparing",
                        "kind": "math",
                        "standard": "K.CC.C.6",
                        "why_this_level": "Compares sets within 10 for Kindergarten.",
                        "params": {"items": [{"art": "cocoa_cup", "a": 3, "b": 5}] * 4},
                    }
                }
            })

        fixed = DR._repair(content, ["activity p1 'Find Circle': bad rows"], fake_ask, "m", allow_swap=True)
        self.assertIsNotNone(fixed)
        self.assertEqual(fixed["activities"][0]["type"], "compare_quantities")
        self.assertIn("AUTONOMOUS TYPE SWAP ALLOWED", seen_prompts[0])

        # Invalid renderer name is rejected
        bad = DR._repair(
            content,
            ["activity p1 'Find Circle': bad rows"],
            lambda p, model=None: json.dumps({"activities": {"1": {"type": "nonexistent_type"}}}),
            "m",
            allow_swap=True,
        )
        self.assertIsNone(bad)

        # Syncing art plan picks up new art from swapped activity
        apath = Path(_support.tmpdir("swap-art")) / "art_plan.json"
        DR._sync_art_plan_file(apath, fixed, "winter-math-k")
        plan = json.loads(apath.read_text())
        self.assertIn("cocoa_cup", [i["name"] for i in plan["items"]])

    def test_build_logs_swap_in_done_summary(self):
        b = Path(_support.tmpdir("swap-sum"))
        (b / "qa").mkdir(parents=True)
        (b / "content.json").write_text(json.dumps({
            "slug": "winter-math-k",
            "grade": "K",
            "grades": ["K"],
            "term": "winter math",
            "activities": [{"type": "shape_hunt", "title": "Find Circle", "params": {}}],
        }))
        (b / "art_plan.json").write_text(json.dumps({"items": []}))
        swaps = []
        swapped_doc = {
            "slug": "winter-math-k",
            "grade": "K",
            "grades": ["K"],
            "term": "winter math",
            "activities": [{"type": "compare_quantities", "title": "Compare Cups", "params": {"items": [{"art": "cup"}]}}],
        }
        # The gate itself is covered by tests/test_content_gate_repair.py; here the swap log is
        # the subject, so the repair is allowed to pass the gate.
        with mock.patch.object(DR, "_repair", return_value=swapped_doc), \
             mock.patch("oakwonder.contentrepair.CC.check_content",
                        return_value={"ok": True, "errors": [], "warnings": []}):
            ok = OWB._repair_content(b, ["p1 failed"], allow_swap=True, swaps=swaps)
        self.assertTrue(ok)
        self.assertEqual(swaps, ["p1 shape_hunt->compare_quantities"])
        summary = OWB._build_summary("winter-math-k", b, 1, swaps)
        self.assertIn("swapped p1 shape_hunt->compare_quantities", summary)


if __name__ == "__main__":
    unittest.main()
