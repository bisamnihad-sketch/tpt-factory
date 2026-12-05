"""Phase 3 tests: direct HTTP planning lane, Playwright pooling, selective rasterization,
in-process swap_page1/pagecache, and cross-process research flock locking.
"""
from __future__ import annotations

import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import _support

ROOT = Path(_support.ROOT)
sys.path.insert(0, str(ROOT / "control-center"))
sys.path.insert(0, str(ROOT / "tools" / "scripts"))


def _make_pdf(path: Path, n_pages: int = 3) -> Path:
    from PIL import Image
    pages = [Image.new("RGB", (200, 260), (240, 240 - i * 30, 200)) for i in range(n_pages)]
    pages[0].save(str(path), "PDF", save_all=True, append_images=pages[1:])
    return path


class DirectPlanningHttpTests(unittest.TestCase):
    def test_no_subprocess_and_direct_http_contract(self):
        from oakwonder import planning as P

        self.assertFalse(hasattr(P, "subprocess"))
        seen_reqs = []

        class Resp:
            def __init__(self, body: dict):
                self._b = json.dumps(body).encode("utf-8")

            def read(self):
                return self._b

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake_urlopen(req, timeout=None):
            seen_reqs.append((req, json.loads(req.data.decode("utf-8"))))
            if len(seen_reqs) == 1:
                return Resp({"choices": [{"message": {"content": ""}, "finish_reason": "length"}]})
            return Resp({"choices": [{"message": {"content": '{"blueprints": []}'}, "finish_reason": "stop"}]})

        with mock.patch.object(P, "_api_key", return_value="k-phase3"), \
             mock.patch.object(P.urllib.request, "urlopen", side_effect=fake_urlopen):
            out = json.loads(P.ask("plan packets"))
        self.assertEqual(out, {"blueprints": []})
        self.assertEqual(len(seen_reqs), 2)
        self.assertEqual(seen_reqs[0][1]["reasoning_effort"], "medium")
        self.assertEqual(seen_reqs[1][1]["reasoning_effort"], "low")
        for req, body in seen_reqs:
            hdrs = {k.lower(): v for k, v in req.header_items()}
            self.assertEqual(hdrs["authorization"], "Bearer k-phase3")
            self.assertTrue(hdrs.get("x-opencode-session"))
            self.assertEqual(body["model"], "glm-5.3-flash")
            self.assertNotIn("tools", body)

        err = P.urllib.error.HTTPError(P.URL, 402, "Payment Required", {}, io.BytesIO(b"quota hit"))
        with mock.patch.object(P, "_api_key", return_value="k-phase3"), \
             mock.patch.object(P.urllib.request, "urlopen", side_effect=err) as m:
            with self.assertRaisesRegex(RuntimeError, "402"):
                P.ask("plan packets")
        self.assertEqual(m.call_count, 1)


class RenderPoolAndSelectiveRasterTests(unittest.TestCase):
    def test_selective_pdf_pages_to_png_renders_only_requested_pages(self):
        from oakwonder import common as CM

        with tempfile.TemporaryDirectory(prefix="p3-pdf-") as td:
            d = Path(td)
            pdf = _make_pdf(d / "sample.pdf", n_pages=4)
            only1 = d / "only1"
            out1 = CM.pdf_pages_to_png(pdf, only1, dpi=72, prefix="p", pages=[1])
            self.assertEqual([p.name for p in out1], ["p-01.png"])
            self.assertEqual(sorted(p.name for p in only1.iterdir()), ["p-01.png"])

            all_dir = d / "all"
            out_all = CM.pdf_pages_to_png(pdf, all_dir, dpi=72, prefix="p")
            self.assertEqual([p.name for p in out_all], ["p-01.png", "p-02.png", "p-03.png", "p-04.png"])

    def test_playwright_browser_reused_and_recovered_after_close(self):
        from oakwonder import common as CM

        CM.close_browser()
        try:
            with tempfile.TemporaryDirectory(prefix="p3-pw-") as td:
                d = Path(td)
                html = d / "a.html"
                html.write_text("<html><body style='margin:0'><h1>Page</h1></body></html>", encoding="utf-8")
                CM.html_to_pdf(html, d / "a.pdf")
                b1 = getattr(CM._BROWSER_LOCAL, "browser", None)
                self.assertIsNotNone(b1)
                CM.html_to_png("<html><body><div>Hi</div></body></html>", d / "a.png", 200, 100)
                b2 = getattr(CM._BROWSER_LOCAL, "browser", None)
                self.assertIs(b1, b2, "expected Chromium browser instance to be reused across calls on the same thread")
                self.assertTrue((d / "a.pdf").is_file() and (d / "a.png").is_file())

                CM.close_browser()
                self.assertIsNone(getattr(CM._BROWSER_LOCAL, "browser", None))
                CM.html_to_pdf(html, d / "b.pdf")
                b3 = getattr(CM._BROWSER_LOCAL, "browser", None)
                self.assertIsNotNone(b3)
                self.assertIsNot(b1, b3)
        finally:
            CM.close_browser()

    def test_swap_page1_runs_in_process_without_hardcoded_paths_and_renders_only_page1(self):
        from PIL import Image
        from oakwonder import pagecheck as PC

        spec = importlib.util.spec_from_file_location("_test_swap_p1", ROOT / "tools" / "scripts" / "swap_page1.py")
        mod = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        spec.loader.exec_module(mod)

        src_text = (ROOT / "tools" / "scripts" / "swap_page1.py").read_text(encoding="utf-8")
        self.assertNotIn("/opt/tpt/TPT", src_text)
        self.assertNotIn("/root/.hermes/cache", src_text)

        with tempfile.TemporaryDirectory(prefix="p3-swap-") as td:
            b = Path(td) / "build"
            (b / "qa" / "pages").mkdir(parents=True)
            (b / "marketing").mkdir(parents=True)
            (b / "meta.json").write_text(json.dumps({"slug": "demo", "TOC": [[4, "Trace"]]}), encoding="utf-8")
            (b / "content.json").write_text(
                json.dumps({"slug": "demo", "title": "Demo", "activities": [{"title": "Trace Letters", "type": "trace"}]}),
                encoding="utf-8",
            )
            _make_pdf(b / "demo-packet.pdf", n_pages=3)
            Image.new("RGB", (400, 520), (30, 140, 140)).save(b / "marketing" / "cover-page.png")
            for idx in (1, 2, 3):
                p = b / "qa" / "pages" / f"p-{idx:02d}.png"
                Image.new("RGB", (200, 260), (255, 255, 255)).save(p)
            pages_json = {
                "status": "pass",
                "awaiting_vision": [],
                "pages": [
                    {"n": 1, "kind": "cover", "png": "qa/pages/p-01.png", "sha": PC.sha(b / "qa/pages/p-01.png"), "ok": True},
                    {"n": 2, "kind": "toc", "png": "qa/pages/p-02.png", "sha": PC.sha(b / "qa/pages/p-02.png"), "ok": True},
                    {"n": 3, "kind": "activity", "png": "qa/pages/p-03.png", "sha": PC.sha(b / "qa/pages/p-03.png"), "ok": True},
                ],
            }
            (b / "qa" / "pages.json").write_text(json.dumps(pages_json), encoding="utf-8")

            calls = []
            orig_pdf_pages = mod.pdf_pages_to_png

            def spy_pdf_pages(*args, **kwargs):
                calls.append(kwargs.get("pages"))
                return orig_pdf_pages(*args, **kwargs)

            with mock.patch.object(mod, "pdf_pages_to_png", side_effect=spy_pdf_pages):
                res = mod.swap(b, b)

            self.assertEqual(calls, [[1]])
            self.assertEqual(res["awaiting_vision"], [1])
            self.assertEqual(res["status"], "awaiting_vision")
            self.assertIsNone(res["pages"][0]["vision"])
            self.assertTrue(res["pages"][1]["ok"])


class ProductsPagecacheTests(unittest.TestCase):
    def test_render_pages_in_process_and_atomic_stamp(self):
        import products as PR

        with tempfile.TemporaryDirectory(prefix="p3-pc-") as td:
            d = Path(td)
            data_dir = d / "data"
            prod_dir = d / "prod"
            data_dir.mkdir()
            prod_dir.mkdir()
            _make_pdf(prod_dir / "demo-packet.pdf", n_pages=2)
            ctx = SimpleNamespace(root=str(ROOT), data=str(data_dir))

            with mock.patch.object(PR.subprocess, "run", side_effect=AssertionError("should run pypdfium2 in-process")):
                out = PR._render_pages(ctx, "demo", str(prod_dir), "demo-packet.pdf")
            self.assertIsNotNone(out)
            out_p = Path(out)
            self.assertTrue((out_p / ".stamp").is_file())
            self.assertTrue((out_p / "p-01.png").is_file())
            self.assertTrue((out_p / "p-02.png").is_file())
            # No leftover .tmp or .old directories
            leftovers = [p.name for p in (data_dir / "pagecache").iterdir() if ".tmp." in p.name or ".old." in p.name]
            self.assertEqual(leftovers, [])


class ResearchCronLockTests(unittest.TestCase):
    def test_cross_process_flock_blocks_until_released_and_cron_skips(self):
        import server
        import daily_research_refresh as DRR

        with tempfile.TemporaryDirectory(prefix="p3-lock-") as td:
            orig_data = server.DATA
            server.DATA = td
            try:
                holder_code = (
                    "import fcntl, os, sys, time; "
                    "fd = os.open(sys.argv[1], os.O_CREAT | os.O_RDWR, 0o600); "
                    "fcntl.flock(fd, fcntl.LOCK_EX); "
                    "print('LOCKED', flush=True); "
                    "time.sleep(float(sys.argv[2]))"
                )
                lock_file = os.path.join(td, ".daily-research-refresh.lock")
                proc = subprocess.Popen(
                    [sys.executable, "-c", holder_code, lock_file, "1.5"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                try:
                    line = proc.stdout.readline().strip()
                    self.assertEqual(line, "LOCKED")
                    # Non-blocking acquisition must raise BlockingIOError while child holds flock
                    with self.assertRaises(BlockingIOError):
                        with server._file_lock("daily-research-refresh", nonblocking=True):
                            pass
                    # daily_research_refresh.main must skip cleanly without running refresh
                    buf = io.StringIO()
                    with mock.patch("sys.stdout", buf), \
                         mock.patch.object(server, "top_pull_popular", side_effect=AssertionError("should skip")):
                        rc = DRR.main(["--check-limit", "1"])
                    self.assertEqual(rc, 0)
                    payload = json.loads(buf.getvalue())
                    self.assertEqual(payload.get("skipped"), "already_running")
                finally:
                    proc.wait(timeout=10)

                # Once child exited, lock can be acquired cleanly
                with server._file_lock("daily-research-refresh", timeout=2.0):
                    pass

                # record_term_check updates seen_terms and clears check_failures under research_data_lock
                ok, reason = server.record_term_check("preschool tracing", {"verdict": "GO", "score": 80}, "2026-12-01")
                self.assertTrue(ok)
                self.assertEqual(reason, "")
                seen = json.loads((Path(td) / "seen_terms.json").read_text(encoding="utf-8"))
                self.assertIn("preschool tracing", seen)
            finally:
                server.DATA = orig_data


if __name__ == "__main__":
    unittest.main()
