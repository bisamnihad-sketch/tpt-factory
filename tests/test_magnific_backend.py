"""Magnific (GPT-2.5) lane: routing, request shape, and download — all no-paid."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import lib.generate as G          # noqa: E402
import lib.magnific as M          # noqa: E402


class RoutingTest(unittest.TestCase):
    def test_brand_selects_magnific(self):
        brand = {"image_generation": {"backend": "magnific", "models": {"magnific": "gpt-2-mini"}}}
        self.assertEqual(G.resolve_backend(brand), "magnific")

    def test_model_and_settings_come_from_brand(self):
        brand = {"image_generation": {
            "backend": "magnific", "models": {"magnific": "gpt-2-mini"},
            "magnific": {"variant": "sunburst", "quality": "high"}}}
        s = G._magnific_settings(brand)
        self.assertEqual(s["model"], "gpt-2-mini")
        self.assertEqual((s["variant"], s["quality"]), ("sunburst", "high"))

    def test_defaults_when_brand_is_silent(self):
        s = G._magnific_settings({})
        self.assertEqual(s["model"], "gpt-2-mini")
        self.assertEqual((s["variant"], s["quality"]), ("flare", "low"))


class RatioTest(unittest.TestCase):
    def test_exact_ratios_pass_through(self):
        for r in ("1:1", "4:3", "3:4", "16:9", "21:9"):
            self.assertEqual(M._ratio(r), r)

    def test_unknown_ratio_snaps_to_nearest(self):
        self.assertEqual(M._ratio("2.35:1"), "21:9")
        self.assertEqual(M._ratio("landscape"), "1:1")


class GenerateWireTest(unittest.TestCase):
    """The exact images_generate payload, then a completed creation download."""

    def test_payload_and_download(self):
        calls = []
        state = {"sid": None}

        def fake_session(timeout):
            return "sid-1", "tok"

        def fake_rpc(method, params, session_id, timeout, token, rpc_id=1):
            calls.append((method, params))
            if method == "tools/call" and params["name"] == "images_generate":
                return ({"content": [{"type": "text", "text": json.dumps(
                    {"creations": [{"identifier": "ABC123", "status": "queued"}]})}]}, "sid-1")
            if method == "tools/call" and params["name"] == "creations_wait":
                return ({"content": [{"type": "text", "text": json.dumps({"results": [
                    {"identifier": "ABC123", "status": "completed",
                     "results": {"url": "https://cdn.example/render.png"}}]})}]}, "sid-1")
            raise AssertionError(f"unexpected call {method} {params}")

        class FakeResp:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def read(self): return b"PNGDATA"

        with mock.patch.object(M, "_session", fake_session), \
             mock.patch.object(M, "_rpc", fake_rpc), \
             mock.patch.object(M.urllib.request, "urlopen", lambda *a, **k: FakeResp()):
            data = M.generate("a hen", model="gpt-2-mini", aspect_ratio="4:3",
                              image_size="1K", quality="low", variant="flare")

        self.assertEqual(data, b"PNGDATA")
        method, params = calls[0]
        self.assertEqual(method, "tools/call")
        self.assertEqual(params["name"], "images_generate")
        args = params["arguments"]
        self.assertEqual(args["mode"], "gpt-2-mini")
        self.assertEqual(args["resolution"], "1k")
        self.assertEqual(args["aspectRatio"], "4:3")
        self.assertEqual(args["count"], 1)
        self.assertEqual(args["extraSettings"], {"quality": "low", "variant": "flare"})


class GenerateImageTest(unittest.TestCase):
    def test_generate_image_writes_png_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "hen.png"
            seen = {}

            def fake_generate(prompt, model=None, aspect_ratio="1:1", image_size="1K",
                              quality="low", variant="flare", timeout=300):
                seen.update(prompt=prompt, model=model, aspect_ratio=aspect_ratio,
                            image_size=image_size, quality=quality, variant=variant)
                return b"PNGDATA"

            with mock.patch.object(M, "generate", fake_generate):
                G.generate_image("a hen", out, aspect_ratio="1:1", image_size="1K",
                                 backend="magnific", brand={"image_generation": {
                                     "backend": "magnific",
                                     "models": {"magnific": "gpt-2-mini"},
                                     "magnific": {"variant": "flare", "quality": "low"}}},
                                 max_retries=0)
            self.assertEqual(out.read_bytes(), b"PNGDATA")
            self.assertEqual(seen["model"], "gpt-2-mini")
            self.assertEqual(seen["quality"], "low")


if __name__ == "__main__":
    unittest.main()
