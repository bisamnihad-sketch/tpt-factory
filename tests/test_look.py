"""Stage 4: deterministic composition traits from synthetic reference images."""
from __future__ import annotations

import json
import os
import random
import unittest

import _support

import server
from oakwonder import look

WS = _support.workspace_base(_support.tmpdir("ws"))


def _dir():
    d = _support.tmpdir("look")
    return d


def band_image(path):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (600, 800), "white")
    ImageDraw.Draw(im).rectangle([0, 0, 599, 199], fill=(51, 102, 204))
    im.save(path)
    return path


def framed_image(path):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (600, 800), "white")
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 599, 799], outline=(34, 34, 34), width=24)
    for i in range(6):
        y = 240 + i * 70
        d.rectangle([90, y, 510, y + 18], fill=(30, 30, 30))
    im.save(path)
    return path


def photo_image(path):
    from PIL import Image
    r = random.Random(7)
    im = Image.new("RGB", (600, 800))
    im.putdata([(r.randrange(256), r.randrange(256), r.randrange(256)) for _ in range(600 * 800)])
    im.save(path)
    return path


class Extract(unittest.TestCase):
    def setUp(self):
        self.d = _dir()

    def test_solid_top_band(self):
        path = band_image(os.path.join(self.d, "band.png"))
        out = look.extract([path])
        self.assertEqual(out["style_guess"], "band")
        self.assertEqual(out["title_zone"], "top")
        self.assertGreaterEqual(out["band_ratio"], 0.2)
        self.assertLessEqual(out["band_ratio"], 0.3)
        self.assertFalse(out["frame"])
        self.assertGreater(out["confidence"], 0.5)

    def test_framed_flat_page(self):
        path = framed_image(os.path.join(self.d, "frame.png"))
        out = look.extract([path])
        self.assertTrue(out["frame"])
        self.assertEqual(out["style_guess"], "type_led")
        self.assertEqual(out["title_zone"], "top")
        self.assertGreater(out["text_density"], 0.2)

    def test_noisy_photo(self):
        path = photo_image(os.path.join(self.d, "photo.png"))
        out = look.extract([path])
        self.assertEqual(out["style_guess"], "photo_led")
        self.assertFalse(out["frame"])
        self.assertEqual(out["band_ratio"], 0.0)

    def test_shape_and_ranges(self):
        path = band_image(os.path.join(self.d, "band.png"))
        out = look.extract([path])
        for key in ("style_guess", "palette", "title_zone", "band_ratio", "frame",
                    "text_density", "confidence"):
            self.assertIn(key, out)
        self.assertIn(out["style_guess"], look.STYLES)
        self.assertIn(out["title_zone"], look.ZONES)
        self.assertIsInstance(out["frame"], bool)
        for k in ("band_ratio", "text_density", "confidence"):
            self.assertGreaterEqual(out[k], 0.0)
            self.assertLessEqual(out[k], 1.0)
        self.assertTrue(1 <= len(out["palette"]) <= 5)
        for c in out["palette"]:
            self.assertRegex(c, r"^#[0-9A-F]{6}$")

    def test_deterministic(self):
        path = framed_image(os.path.join(self.d, "frame.png"))
        self.assertEqual(look.extract([path]), look.extract([path]))

    def test_odd_inputs_never_crash(self):
        empty = look.extract([])
        self.assertEqual(empty["confidence"], 0.0)
        self.assertEqual(empty["palette"], [])
        self.assertIn(empty["style_guess"], look.STYLES)
        # a missing file, a text file, and a 1 px image
        junk = os.path.join(self.d, "junk.png")
        with open(junk, "w") as f:
            f.write("not an image")
        tiny = os.path.join(self.d, "tiny.png")
        from PIL import Image
        Image.new("RGB", (1, 1), "white").save(tiny)
        out = look.extract([os.path.join(self.d, "missing.png"), junk, tiny])
        self.assertIn(out["style_guess"], look.STYLES)
        self.assertGreaterEqual(out["confidence"], 0.0)

    def test_majority_across_images(self):
        a = band_image(os.path.join(self.d, "a.png"))
        b = band_image(os.path.join(self.d, "b.png"))
        c = photo_image(os.path.join(self.d, "c.png"))
        out = look.extract([a, b, c])
        self.assertEqual(out["style_guess"], "band")
        self.assertEqual(out["title_zone"], "top")


class LookEndpoint(unittest.TestCase):
    def setUp(self):
        self.u = _support.make_user("look-%s@example.com" % self._testMethodName)

    def test_extract_is_stored_as_shadow(self):
        d = _dir()
        from PIL import Image
        import base64
        import io
        b = io.BytesIO()
        band_image_ref = band_image(os.path.join(d, "band.png"))
        Image.open(band_image_ref).save(b, "PNG")
        data = base64.b64encode(b.getvalue()).decode()

        code, out = server.ref_upload(self.u, {"name": "band.png", "data": data})
        self.assertEqual(code, 200, out)

        code, res = server.look_extract(self.u)
        self.assertEqual(code, 200, res)
        got = res["look"]
        self.assertEqual(got["style_guess"], "band")
        self.assertIs(got["applied"], False)
        self.assertEqual(got["source"], "extracted")

        stored = server.brand_get(self.u)["look"]
        self.assertEqual(stored, json.loads(json.dumps(got)))
        self.assertEqual(server.look_extract(self.u)[1]["look"], got)

    def test_refuses_without_references(self):
        code, out = server.look_extract(self.u)
        self.assertEqual(code, 400)
        self.assertIn("reference", out["error"])
        self.assertNotIn("look", server.brand_get(self.u))


if __name__ == "__main__":
    unittest.main()
