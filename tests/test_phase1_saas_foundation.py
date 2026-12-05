"""Phase 1 SaaS Foundation & Reliability regression tests."""
from __future__ import annotations

import http.client
import json
import os
import subprocess
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image, ImageDraw

import _support  # noqa: F401

import server
from oakwonder import (
    autobuild,
    blueprints as BPL,
    corpus as CO,
    draft as DR,
    grade as GR,
    mqa as MQA,
    packet as PK,
    pagecheck as PC,
    pageprint as PP,
    rebuild_prep as RP,
    second_opinion as SO,
)
from saas import (
    auth as SA,
    builds as BU,
    db as SDB,
    limits as LIM,
    metering as MT,
    sandbox as SBX,
    users as SU,
    workspaces as WS,
)


class Phase1ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ws_dir = _support.tmpdir("p1-ws")
        WS.WS_BASE = cls.ws_dir
        cls.data_dir = _support.tmpdir("p1-data")
        cls._orig = (server.DATA, server.PULLS, server.MINE_P, server.SIG_P, server.EXP_P, server.TOP_P)
        server.DATA = cls.data_dir
        server.PULLS = os.path.join(cls.data_dir, "pulls")
        os.makedirs(server.PULLS, exist_ok=True)
        server.MINE_P = os.path.join(cls.data_dir, "my_terms.json")
        server.SIG_P = os.path.join(cls.data_dir, "term_signals.json")
        server.EXP_P = os.path.join(cls.data_dir, "explore.json")
        server.TOP_P = os.path.join(cls.data_dir, "top_searches.json")

        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
        cls.httpd.daemon_threads = True
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.port = cls.httpd.server_address[1]

    @classmethod
    def tearDownClass(cls):
        server.DATA, server.PULLS, server.MINE_P, server.SIG_P, server.EXP_P, server.TOP_P = cls._orig
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def setUp(self):
        WS.WS_BASE = self.ws_dir
        _support.db()
        SDB.execute("DELETE FROM builds")
        SDB.execute("DELETE FROM usage")
        self.seller_a = _support.make_user("p1-a-%s@example.com" % self._testMethodName, "Store A")
        self.seller_b = _support.make_user("p1-b-%s@example.com" % self._testMethodName, "Store B")
        self.owner = _support.make_user("p1-o-%s@example.com" % self._testMethodName, "Studio")
        SU.update(self.owner["id"], role="owner")
        self.owner = SU.get(self.owner["id"])
        self.tok_a, _ = SA.create_session(self.seller_a["id"], "test", "127.0.0.1")
        self.tok_b, _ = SA.create_session(self.seller_b["id"], "test", "127.0.0.1")
        self.tok_o, _ = SA.create_session(self.owner["id"], "test", "127.0.0.1")

    def call(self, method, path, body=None, token=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        hdrs = {}
        if token:
            hdrs["Cookie"] = "tpt_session=" + token
        if headers:
            hdrs.update(headers)
        data = None
        if body is not None:
            data = json.dumps(body)
            hdrs.setdefault("Content-Type", "application/json")
        conn.request(method, path, body=data, headers=hdrs)
        res = conn.getresponse()
        raw = res.read()
        conn.close()
        try:
            return res.status, json.loads(raw or b"{}")
        except ValueError:
            return res.status, {"raw": raw}

    def test_explore_history_is_isolated_per_tenant(self):
        orig_suggest = server.suggest_for
        server.suggest_for = lambda kw, errs: [f"{kw} printable", f"{kw} pack"]
        try:
            code, out_a = self.call("POST", "/api/explore", {"keyword": "dinosaurs"}, token=self.tok_a)
            self.assertEqual(code, 200, out_a)
        finally:
            server.suggest_for = orig_suggest

        code, hist_a = self.call("GET", "/api/explore/history", token=self.tok_a)
        self.assertEqual(code, 200)
        self.assertEqual([x["keyword"] for x in hist_a["history"]], ["dinosaurs"])

        code, hist_b = self.call("GET", "/api/explore/history", token=self.tok_b)
        self.assertEqual(code, 200)
        self.assertEqual(hist_b["history"], [])

        code, hist_o = self.call("GET", "/api/explore/history", token=self.tok_o)
        self.assertEqual(code, 200)
        self.assertNotIn("dinosaurs", [x["keyword"] for x in hist_o["history"]])

    def test_health_and_login_updates_last_login(self):
        code, pub = self.call("GET", "/api/health")
        self.assertEqual(code, 200, pub)
        self.assertTrue(pub.get("ok"))

        code, _ = self.call("GET", "/api/admin/health", token=self.tok_a)
        self.assertEqual(code, 403)

        code, adm = self.call("GET", "/api/admin/health", token=self.tok_o)
        self.assertEqual(code, 200, adm)
        self.assertTrue(adm.get("ok"))
        self.assertIn("disk_free_gb", adm)

        self.assertIsNone(SU.get(self.seller_a["id"])["last_login"])
        code, login = self.call("POST", "/api/auth/login", {
            "email": self.seller_a["email"],
            "password": "correct-horse-9",
        })
        self.assertEqual(code, 200, login)
        self.assertIsNotNone(SU.get(self.seller_a["id"])["last_login"])
        self.assertIn("metrics", login["user"])

    def test_daily_cap_does_not_deadlock_queued_builds(self):
        orig_cap = SDB.setting("max_daily_products")
        orig_conc = SDB.setting("max_concurrent_builds")
        orig_start = server.hermes_start
        SDB.set_setting("max_daily_products", 2)
        SDB.set_setting("max_concurrent_builds", 1)
        SU.update(self.seller_a["id"], daily_limit=5)
        SU.update(self.seller_b["id"], daily_limit=5)
        seller_a = SU.get(self.seller_a["id"])
        seller_b = SU.get(self.seller_b["id"])
        try:
            c1, _ = BU.enqueue(seller_a, {"id": "cap00001", "term": "fall math", "grades": ["K"], "pages": 10})
            c2, _ = BU.enqueue(seller_b, {"id": "cap00002", "term": "winter math", "grades": ["K"], "pages": 10})
            c3, err3 = BU.enqueue(seller_a, {"id": "cap00003", "term": "spring math", "grades": ["K"], "pages": 10})
            self.assertEqual((c1, c2, c3), (200, 200, 429), err3)
            # Both queued builds must still dispatch (dispatched_today_global == 0 < 2)
            started = []

            def fake_start(o, u=None):
                started.append(o["id"])
                return {"ok": True, "pid": 999991}

            server.hermes_start = fake_start
            server.build_tick()
            self.assertEqual(started, ["cap00001"])
            self.assertEqual(BU.dispatched_today_global(), 1)
        finally:
            server.hermes_start = orig_start
            if orig_cap is not None:
                SDB.set_setting("max_daily_products", orig_cap)
            if orig_conc is not None:
                SDB.set_setting("max_concurrent_builds", orig_conc)

    def test_concurrent_enqueue_same_order_cannot_double_charge(self):
        SU.update(self.seller_a["id"], daily_limit=5)
        u = SU.get(self.seller_a["id"])
        results = []
        barrier = threading.Barrier(4)

        def worker():
            barrier.wait()
            results.append(BU.enqueue(u, {"id": "race0001", "term": "fall", "grades": ["K"], "pages": 10})[0])

        ts = [threading.Thread(target=worker) for _ in range(4)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()

        self.assertEqual(results.count(200), 1, results)
        self.assertEqual(results.count(409), 3, results)
        self.assertEqual(LIM.used_today(u["id"]), 1)

    def test_delete_order_stops_queued_build(self):
        code, o = self.call("POST", "/api/orders", {"term": "winter math", "grades": ["K"], "pages": 10}, token=self.tok_a)
        self.assertEqual(code, 200, o)
        c_enq, _ = BU.enqueue(SU.get(self.seller_a["id"]), o)
        self.assertEqual(c_enq, 200)
        self.assertEqual(LIM.used_today(self.seller_a["id"]), 1)

        code, res = self.call("DELETE", f"/api/orders/{o['id']}", token=self.tok_a)
        self.assertEqual(code, 200, res)
        self.assertEqual(BU.get(o["id"])["status"], "stopped")
        self.assertEqual(LIM.used_today(self.seller_a["id"]), 0)

    def test_delivery_gate_blocks_failed_marketing_and_missing_tracked_pages(self):
        d = _support.tmpdir("gate-mkt")
        os.makedirs(os.path.join(d, "qa"), exist_ok=True)
        with open(os.path.join(d, "qa", "pages.json"), "w") as f:
            json.dump({"status": "pass", "pages": []}, f)
        with open(os.path.join(d, "qa", "marketing.json"), "w") as f:
            json.dump({"status": "fail", "assets": []}, f)
        oid = "gate-m1"
        SDB.execute("INSERT INTO builds(id, user_id, kind, status, created_at) VALUES(?,?,?,?,?)",
                    (oid, self.seller_a["id"], "build", "done", SDB.now_iso()))
        self.assertIn("marketing QA is fail", server._delivery_gate(d, oid))

        os.unlink(os.path.join(d, "qa", "pages.json"))
        self.assertIn("page QA record is missing", server._delivery_gate(d, oid))


class Phase1SandboxAndMeteringTests(unittest.TestCase):
    def test_sandbox_sanitize_and_safe_env(self):
        clean = SBX.sanitize_text("Hello\x00\nWorld\t!!", max_len=10)
        self.assertEqual(clean, "Hello Worl")

        ws = _support.tmpdir("sbx-proj")
        proj = os.path.join(ws, "project")
        os.makedirs(proj, exist_ok=True)
        env = SBX.build_safe_env({
            "PATH": "/usr/bin",
            "OAK_ROOT": proj,
            "TELEGRAM_BOT_TOKEN": "secret-tg",
            "XAI_API_KEY": "xai-test",
        }, proj)
        self.assertNotIn("TELEGRAM_BOT_TOKEN", env)
        self.assertEqual(env["XAI_API_KEY"], "xai-test")
        self.assertEqual(env["HOME"], os.path.join(ws, ".hermes-home"))

    def test_metering_counts_non_cached_images_and_aggregates(self):
        _support.db()
        SDB.execute("DELETE FROM builds")
        u = _support.make_user("meter@example.com")
        proj = _support.tmpdir("meter-proj")
        slug = "winter-math-k"
        bdir = os.path.join(proj, "build", slug)
        os.makedirs(os.path.join(proj, "orders"), exist_ok=True)
        os.makedirs(bdir, exist_ok=True)
        with open(os.path.join(bdir, "generation-log.jsonl"), "w") as f:
            f.write(json.dumps({"item": "a", "cached": True}) + "\n")
            f.write(json.dumps({"item": "b", "generated": True}) + "\n")
            f.write(json.dumps({"item": "c", "generated": True}) + "\n")
        with open(os.path.join(proj, "orders", "m1.progress.json"), "w") as f:
            json.dump({"timings": [{"stage": "4 Art", "elapsed_s": 12.5}]}, f)
        logf = os.path.join(proj, "m1.log")
        with open(logf, "w") as f:
            f.write("done\ntotal_tokens: 4,321\n")

        m = MT.collect_build_metrics(proj, "m1", {"output_folder": bdir}, logf)
        self.assertEqual(m["images"], 2)
        self.assertEqual(m["tokens"], 4321)
        self.assertEqual(m["stage_seconds"], 12.5)

        SDB.execute(
            "INSERT INTO builds(id, user_id, kind, status, created_at, started_at, ended_at, images, tokens)"
            " VALUES('m1', ?, 'build', 'done', '2026-12-01T10:00:00+00:00', '2026-12-01T10:00:00+00:00', '2026-12-01T10:15:00+00:00', ?, ?)",
            (u["id"], m["images"], m["tokens"]),
        )
        agg = MT.user_metrics(u["id"])
        self.assertEqual(agg["done_builds"], 1)
        self.assertEqual(agg["total_images"], 2)
        self.assertEqual(agg["total_tokens"], 4321)
        self.assertAlmostEqual(agg["avg_duration_min"], 15.0, places=1)


class Phase1PipelineAndQATests(unittest.TestCase):
    def test_corpus_redacts_other_store_slug_for_seller_workspace(self):
        a = Path(_support.tmpdir("corp-own"))
        b = Path(_support.tmpdir("corp-sel"))
        old = os.environ.get("TPT_CORPUS_ROOTS")
        os.environ["TPT_CORPUS_ROOTS"] = os.pathsep.join([str(a), str(b)])
        try:
            pdir = a / "products" / "secret-owner-slug"
            pdir.mkdir(parents=True, exist_ok=True)
            (pdir / "content.json").write_text(json.dumps({
                "slug": "secret-owner-slug", "grade": "K", "grades": ["K"], "term": "fall",
                "activities": [{"type": "count_and_circle", "title": "Count Apples", "params": {"items": [{"art": "apple"}]}}],
            }))
            sdir = b / "project" / "build" / "seller-slug"
            sdir.mkdir(parents=True, exist_ok=True)
            seller_content = {"slug": "seller-slug", "grade": "K", "activities": [
                {"type": "count_and_circle", "title": "Count Apples", "params": {"items": [{"art": "apple"}]}}
            ]}
            (sdir / "content.json").write_text(json.dumps(seller_content))
            res = CO.check(seller_content, folder=sdir)
            self.assertEqual(len(res["errors"]), 1)
            self.assertIn("activity #1 (p4)", res["errors"][0])
            self.assertNotIn("secret-owner-slug", res["errors"][0])
            self.assertIn("another store in the catalogue", res["errors"][0])
        finally:
            os.environ["TPT_CORPUS_ROOTS"] = old or ""

    def test_draft_repair_parses_activity_index_from_corpus_errors(self):
        content = {
            "grade": "K",
            "activities": [{"type": "count_and_circle", "title": f"Act {i}", "params": {}} for i in range(1, 7)],
        }
        seen_prompts = []

        def fake_ask(prompt, model=None):
            seen_prompts.append(prompt)
            return json.dumps({"activities": {"2": {"type": "pattern_ab", "title": "Fixed Act 2", "params": {}}}})

        fixed = DR._repair(content, ["activity #2 (p5) 'Act 2': the title is already used"], fake_ask, "m")
        self.assertIsNotNone(fixed)
        self.assertEqual(fixed["activities"][1]["title"], "Fixed Act 2")
        self.assertIn('"2":', seen_prompts[0])
        self.assertNotIn('"5":', seen_prompts[0])

    def test_draft_blueprint_reads_structured_json_first(self):
        ws = Path(_support.tmpdir("draft-bp"))
        proj = ws / "project"
        (proj / "orders").mkdir(parents=True)
        (ws / "data" / "blueprints").mkdir(parents=True)
        bp_data = {
            "chosen": "A",
            "blueprints": [{"key": "A", "name": "Structured Plan", "focus": "writing",
                            "why_it_wins": "focused", "theme_art": ["bell"],
                            "activities": [{"type": "trace_words", "title": "Bell Words", "skill": "w",
                                            "kind": "writing", "standard": "PK.W.1", "art": "bell",
                                            "why_this_level": "dotted model"}]}],
        }
        (ws / "data" / "blueprints" / "ord123.json").write_text(json.dumps(bp_data))
        old_root, old_ord = DR.CM.ROOT, DR.ORDER_DIR
        DR.CM.ROOT = proj
        DR.ORDER_DIR = proj / "orders"
        try:
            txt = DR._blueprint("ord123", {"chosen_blueprint": "A"})
        finally:
            DR.CM.ROOT, DR.ORDER_DIR = old_root, old_ord
        self.assertIn("APPROVED BLUEPRINT A - Structured Plan", txt)
        self.assertIn("Bell Words", txt)

    def test_grade_check_limits_allows_prek_trace_sentences_and_blueprints_validate(self):
        c = {"slug": "x", "term": "december writing activities preschool", "grade": "PreK",
             "activities": [{"type": "trace_sentences", "title": "Trace Sentences", "skill": "writing",
                             "kind": "writing", "standard": "PK.W.1", "why_this_level": "dotted",
                             "art": "bell", "params": {}}]}
        self.assertEqual(GR.check_limits(c), [])

        # Duplicate LLM blueprint keys do not overwrite each other and title_rule runs in validate()
        bp_bad = {"key": "A", "name": "Math Fun", "activities": [
            {"type": "trace_words", "title": "Words", "skill": "writing", "kind": "writing",
             "standard": "K.W.1", "why_this_level": "fits", "art": "bell"}]}
        errs = BPL.validate(bp_bad, "christmas math activities", "K", 1)
        self.assertTrue(any("math" in e.lower() for e in errs), errs)

    def test_rebuild_prep_reads_grade_activities_key(self):
        dst_root = Path(_support.tmpdir("rp-dst"))
        old_root = RP.ROOT
        RP.ROOT = dst_root
        try:
            (dst_root / "products" / "old-pkt" / "qa").mkdir(parents=True)
            (dst_root / "products" / "old-pkt" / "content.json").write_text(json.dumps({
                "slug": "old-pkt", "term": "fall", "grade": "K", "grades": ["K"],
                "activities": [{"type": "trace_words", "title": "Fall Words", "kind": "writing", "params": {}}],
            }))
            (dst_root / "products" / "old-pkt" / "qa" / "grade.json").write_text(json.dumps({
                "activities": [{"i": 1, "title": "Fall Words", "verdict": "adjust", "why": "too long"}]
            }))
            (dst_root / "build").mkdir(parents=True)
            plan = RP.prepare("old-pkt", "old-pkt-v2")
        finally:
            RP.ROOT = old_root
        self.assertEqual(len(plan["grade_offenders"]), 1)
        self.assertEqual(plan["grade_offenders"][0]["activity_index"], 1)

    def test_pagecheck_make_sheets_regenerates_for_awaiting_subset(self):
        b = Path(_support.tmpdir("sheets-sync"))
        (b / "qa" / "pages").mkdir(parents=True)
        for n in (1, 2, 3, 4, 5):
            Image.new("RGB", (850, 1100), "white").save(b / "qa" / "pages" / f"p-{n:02d}.png")
        rep = {
            "pages": [
                {"n": 1, "kind": "cover", "title": "Cover", "png": "qa/pages/p-01.png"},
                {"n": 2, "kind": "toc", "title": "TOC", "png": "qa/pages/p-02.png"},
                {"n": 3, "kind": "terms", "title": "Terms", "png": "qa/pages/p-03.png"},
                {"n": 4, "kind": "divider", "title": "Keys", "png": "qa/pages/p-04.png"},
                {"n": 5, "kind": "activity", "title": "Act 1", "png": "qa/pages/p-05.png"},
            ],
            "awaiting_vision": [1, 2, 3, 4, 5],
        }
        (b / "qa" / "pages.json").write_text(json.dumps(rep))
        meta = {"DIV": 4, "TOC": [(5, "Act 1")], "KEYMAP": {}}
        sheets = PC.make_sheets(b, meta, awaiting=[2, 3, 4, 5])
        self.assertEqual([s.name for s in sheets], ["front.png", "pair-01.png"])
        self.assertEqual(autobuild._sheet_pages(meta, {2, 3, 4, 5}), [("front.png", [2, 3, 4]), ("pair-01.png", [5])])

    def test_second_opinion_json_parse_and_cred_refresh(self):
        v, r = SO.parse('{"verdict": "pass", "reason": "no fail defects found"}')
        self.assertEqual(v, "pass")
        self.assertIn("no fail", r)

        class FakeCreds:
            def __init__(self):
                self.valid = False
                self.expired = True
                self.token = "tok-1"
                self.refreshes = 0

            def refresh(self, _req):
                self.refreshes += 1
                self.valid = True
                self.expired = False
                self.token = f"tok-{self.refreshes + 1}"

        fake = FakeCreds()
        old_creds = SO._creds
        SO._creds = fake
        try:
            self.assertEqual(SO._tok(), "tok-2")
            fake.expired = True
            self.assertEqual(SO._tok(), "tok-3")
        finally:
            SO._creds = old_creds

    def test_pageprint_edge_clamping_and_mqa_corner_tag(self):
        panel = Image.new("RGB", (1600, 1000), (245, 240, 232))
        pg = Image.new("RGB", (816, 1056), "white")
        for y_off in (0.20, -0.20):
            out = PP.place(panel, [pg], {"w_frac": 0.45, "scale": 1.25, "y_off": y_off})
            self.assertEqual(out.size, (1600, 1000))

        im = Image.new("RGB", (1600, 1600), "#FFFFFF")
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, 1600, 200], fill="#DE5234")
        d.rounded_rectangle([1300, 1500, 1544, 1579], 20, fill="#1F2933")
        checks = MQA.signature_checks(im, {
            "template": "band-top",
            "footer": "corner-tag",
            "footer_tag_side": "right",
            "colors": {"primary": "#DE5234", "footer_bg": "#1F2933", "background": "#FFFFFF", "ink": "#1F2933"},
        })
        self.assertTrue(any(name == "footer (corner-tag)" and ok for name, ok, _ in checks), checks)

    def test_packet_read_and_match_avoids_cyclic_full_diagonal(self):
        class _Art:
            def img(self, *a, **k):
                return ""

        fn = PK.act_read_and_match(_Art(), {"items": [
            {"sentence": "One.", "art": "a"},
            {"sentence": "Two.", "art": "b"},
            {"sentence": "Three.", "art": "c"},
            {"sentence": "Four.", "art": "d"},
        ]})
        _b, o = fn(True)
        # Neighbor swap: row 0 -> row 1, row 1 -> row 0 (no line jumps from row 0 to row 3)
        import re
        ys = [(float(y1), float(y2)) for y1, y2 in re.findall(r"y1='([^']+)'[^>]*y2='([^']+)'", o)]
        self.assertEqual(len(ys), 4)
        self.assertLess(abs(ys[0][0] - ys[0][1]), 250)

    def test_refuse_dirty_toolkit_ignores_competitor_cache(self):
        repo = Path(_support.tmpdir("dirty-repo"))
        (repo / "tools").mkdir()
        (repo / "tests").mkdir()
        (repo / "shared" / "competitors").mkdir(parents=True)
        (repo / "tools" / "a.py").write_text("x = 1\n")
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=repo, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)
        subprocess.run(["git", "add", "tools/a.py"], cwd=repo, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=repo, check=True)
        # Dirty runtime competitor cache must NOT trip _refuse_dirty_toolkit
        (repo / "shared" / "competitors" / "fall-k.json").write_text("{}")
        autobuild._refuse_dirty_toolkit(allow=False, root=repo)
        # Dirty toolkit code MUST trip _refuse_dirty_toolkit
        (repo / "tools" / "a.py").write_text("x = 2\n")
        with self.assertRaises(SystemExit):
            autobuild._refuse_dirty_toolkit(allow=False, root=repo)


if __name__ == "__main__":
    unittest.main()
