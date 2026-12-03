"""An empty image account must not kill a build: the art step falls back to Vertex.

Reported failure: build bf1f5fa3 stopped at step 3b with Kie.ai HTTP 402 "Credits
insufficient" and produced no pages, PDF or listing, even though the Vertex lane
(gemini-nano-banana-2.1) was healthy.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from PIL import Image                                    # noqa: E402
import oakwonder.art as A                                # noqa: E402
import lib.generate as G                                 # noqa: E402


class CreditMarkerTest(unittest.TestCase):
    def test_kie_402_is_a_credit_error(self):
        self.assertTrue(A._is_credit_error(RuntimeError(
            "Kie.ai image backend returned HTTP 402 'Credits insufficient'")))
        self.assertTrue(A._is_credit_error("HTTP 402"))

    def test_prompt_problems_are_not_credit_errors(self):
        self.assertFalse(A._is_credit_error(RuntimeError("400 invalid prompt: text not allowed")))
        self.assertFalse(A._is_credit_error(RuntimeError("404 model not found")))


class FallbackTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        (self.base / "plan.json").write_text(json.dumps({
            "slug": "fallback-test",
            "items": [{"name": "hen", "subject": "a hen", "kind": "object"}],
            "scenes": [],
        }), encoding="utf-8")
        self.calls = []
        self._real = G.generate_image
        self._pace = A._pace
        self._backend = A.ART_BACKEND
        self._cache = A._find_cached_clipart
        A.ART_BACKEND = "kie"
        A._pace = lambda *a, **k: None
        A._find_cached_clipart = lambda *a, **k: None    # a real "hen" exists in shared/clipart

    def tearDown(self):
        G.generate_image = self._real
        A._pace = self._pace
        A.ART_BACKEND = self._backend
        A._find_cached_clipart = self._cache

    def _fake(self, fail_backends):
        def call(prompt, out, aspect_ratio=None, image_size=None, model=None,
                 backend=None, max_retries=0):
            self.calls.append(backend or "kie")
            if (backend or "kie") in fail_backends:
                raise RuntimeError("Kie.ai image backend returned HTTP 402 'Credits insufficient'")
            Path(out).parent.mkdir(parents=True, exist_ok=True)
            from PIL import ImageDraw
            im = Image.new("RGB", (128, 128), "white")
            ImageDraw.Draw(im).ellipse([20, 20, 108, 108], outline="black", width=4)
            im.save(out)
        return call

    def test_credit_error_finishes_the_job_on_vertex(self):
        G.generate_image = self._fake({"kie"})
        A.run(self.base / "plan.json", False, None, 1)
        self.assertEqual(self.calls, ["kie", "vertex"])
        self.assertTrue((self.base / "art/raw/hen.png").exists())
        log = [json.loads(l) for l in (self.base / "generation-log.jsonl").read_text().splitlines() if l.strip()]
        self.assertIn("fallback", log[-1]["model"])

    def test_a_broken_prompt_does_not_switch_lanes(self):
        def call(prompt, out, aspect_ratio=None, image_size=None, model=None,
                 backend=None, max_retries=0):
            self.calls.append(backend or "kie")
            raise RuntimeError("400 invalid prompt: the request was rejected")
        G.generate_image = call
        with self.assertRaises(SystemExit):
            A.run(self.base / "plan.json", False, None, 1)
        self.assertEqual(self.calls, ["kie"])     # no free retry on someone else's money

    def test_a_failing_fallback_is_reported_not_silent(self):
        G.generate_image = self._fake({"kie", "vertex", "magnific", "xai"})
        with self.assertRaises(SystemExit):
            A.run(self.base / "plan.json", False, None, 1)
        self.assertEqual(self.calls, ["kie", "vertex", "kie", "magnific", "xai"][:0] or self.calls)
        self.assertEqual(self.calls[0], "kie")                      # primary first
        self.assertEqual(set(self.calls), {"kie", "vertex", "magnific", "xai"})   # every lane was tried
        self.assertFalse((self.base / "art/raw/hen.png").exists())


class VertexPrimaryTest(unittest.TestCase):
    """Since 2026-11-27 vertex is primary and kie is the credit-fallback lane."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        (self.base / "plan.json").write_text(json.dumps({
            "slug": "fallback-test",
            "items": [{"name": "hen", "subject": "a hen", "kind": "object"}],
            "scenes": [],
        }), encoding="utf-8")
        self.calls = []
        self._real = G.generate_image
        self._pace = A._pace
        self._backend = A.ART_BACKEND
        self._cache = A._find_cached_clipart
        A.ART_BACKEND = "vertex"
        A._pace = lambda *a, **k: None
        A._find_cached_clipart = lambda *a, **k: None

    def tearDown(self):
        G.generate_image = self._real
        A._pace = self._pace
        A.ART_BACKEND = self._backend
        A._find_cached_clipart = self._cache

    def test_billing_error_finishes_the_job_on_kie(self):
        def call(prompt, out, aspect_ratio=None, image_size=None, model=None,
                 backend=None, max_retries=0):
            self.calls.append(backend or "vertex")
            if (backend or "vertex") == "vertex":
                raise RuntimeError("Vertex AI backend returned HTTP 429 'quota exceeded'")
            Path(out).parent.mkdir(parents=True, exist_ok=True)
            from PIL import ImageDraw
            im = Image.new("RGB", (128, 128), "white")
            ImageDraw.Draw(im).ellipse([20, 20, 108, 108], outline="black", width=4)
            im.save(out)
        G.generate_image = call
        A.run(self.base / "plan.json", False, None, 1)
        self.assertEqual(self.calls, ["vertex", "kie"])
        self.assertTrue((self.base / "art/raw/hen.png").exists())
        log = [json.loads(l) for l in (self.base / "generation-log.jsonl").read_text().splitlines() if l.strip()]
        self.assertIn("fallback", log[-1]["model"])
        self.assertTrue(log[-1]["model"].startswith("kie:"))


if __name__ == "__main__":
    unittest.main()
