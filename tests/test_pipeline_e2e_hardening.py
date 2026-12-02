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

        with mock.patch("shutil.which", return_value=None):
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

    def test_hermes_start_uses_direct_runner_and_archives_old_results(self):
        u = SU.create("dir-run@example.com", "StrongPass123!", role="owner", store_name="Test")
        ws = WS.ensure(u)
        proj = Path(ws["root"])
        od = proj / "orders"
        od.mkdir(parents=True, exist_ok=True)
        (od / "o3.done.json").write_text('{"old": true}')
        order = {"id": "o3", "term": "snow", "grades": ["K"], "pages": 10, "chosen_blueprint": "A"}
        fake_pr = mock.Mock(pid=424242)
        with mock.patch.object(server.subprocess, "Popen", return_value=fake_pr) as pop:
            res = server.hermes_start(order, u)
        self.assertTrue(res["ok"])
        self.assertEqual(res["runner"], "direct")
        cmd = pop.call_args[0][0]
        self.assertTrue(any("build" in str(x) for x in cmd))
        self.assertFalse((od / "o3.done.json").exists())
        self.assertTrue(list((od / "_history").glob("o3-*.done.json")))
        written = json.loads((od / "o3.json").read_text())
        self.assertEqual(written["chosen_blueprint"], "A")


if __name__ == "__main__":
    unittest.main()
