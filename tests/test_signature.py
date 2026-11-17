"""Store signature: validation, analyze (Gemini stubbed), preview render, save, owner protection."""
from __future__ import annotations
import base64, io, json, os, unittest
import _support
import server
from oakwonder import brand_profile as BP, style_extract as SX, layouts as L

WS = _support.workspace_base(_support.tmpdir("ws-sig"))
ACTOR = {"id": "0" * 32, "email": "owner@example.com"}


def ref(color=(30, 90, 60)):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (600, 600), (250, 248, 240)); d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 600, 170], fill=color); d.rectangle([150, 220, 450, 560], fill="white", outline=(160, 160, 160))
    b = io.BytesIO(); im.save(b, "PNG"); return {"name": "r.png", "data": base64.b64encode(b.getvalue()).decode()}


class Signature(unittest.TestCase):
    def setUp(self):
        self.u = _support.make_user("sig-%s@example.com" % self._testMethodName, "Sig Store")
        self._g = SX.gemini; SX.gemini = lambda paths, prefs, stats: {}  # never spend calls in tests

    def tearDown(self):
        SX.gemini = self._g

    def test_clean_signature(self):
        s = BP.clean_signature({"template": "split-side", "colors": {"primary": "#12ab34", "ink": "nope"},
                                "title_font": "Anton; rm -rf", "badge": "pill", "frame": "yes", "evil": 1})
        self.assertEqual(s["template"], "split-side")
        self.assertEqual(s["colors"], {"primary": "#12AB34"})
        self.assertNotIn("title_font", s); self.assertNotIn("frame", s); self.assertNotIn("evil", s)
        self.assertEqual(BP.clean_signature({"template": "copy-someone"}), {})

    def test_owner_is_a_style_target(self):
        # The owner edits the studio's own look from the Brand panel, so the owner is a valid
        # target. The studio defaults are protected by signature_owner (set only on Save) and by
        # style_reset, which is owner-only.
        owner = _support.make_user("own-%s@example.com" % self._testMethodName, "Oak & Wonder Studio")
        server.SU.update(owner["id"], role="owner")
        o = server.SU.get(owner["id"])
        self.assertEqual(o.get("role"), "owner")
        t, err = server._style_target(o["id"])
        self.assertIsNone(err); self.assertEqual(t["id"], o["id"])
        self.assertEqual(server._style_target("0" * 32)[1][0], 404)

    def test_reset_is_owner_only(self):
        self.assertNotEqual(self.u.get("role"), "owner")
        self.assertEqual(server.style_reset(self.u, ACTOR, "")[0], 403)

    def test_analyze_preview_save(self):
        self.assertEqual(server.style_analyze(self.u, {}, ACTOR, "")[0], 400)
        self.assertEqual(server.ref_upload(self.u, ref())[0], 200)
        code, out = server.style_analyze(self.u, {"prefs": "bold and minimal, #E65A8C"}, ACTOR, "")
        self.assertEqual(code, 200, out)
        sig = out["signature"]
        self.assertIn(sig["template"], L.TEMPLATES)
        self.assertEqual(sig["colors"]["primary"], "#E65A8C")
        code, prev = server.style_preview(self.u, {"signature": sig})
        self.assertEqual(code, 200, prev)
        for k in ("cover", "thumb1", "portrait"):
            self.assertTrue(prev["images"][k].startswith("data:image/jpeg;base64,"))
        self.assertNotIn("signature", BP.load(server.brand_file(self.u)))  # preview never saves
        code, saved = server.style_save(self.u, {"signature": sig}, ACTOR, "")
        self.assertEqual(code, 200, saved)
        on_disk = json.load(open(server.brand_file(self.u)))
        self.assertEqual(on_disk["signature"]["template"], sig["template"])

    def test_font_upload(self):
        self.assertEqual(server.font_upload(self.u, {"data": base64.b64encode(b"hello world").decode()}, ACTOR, "")[0], 400)
        fp = L.available_fonts()["Anton"]
        code, out = server.font_upload(self.u, {"data": base64.b64encode(open(fp, "rb").read()).decode()}, ACTOR, "")
        self.assertEqual(code, 200, out)
        self.assertIn(out["font"], out["fonts"])

    def test_every_template_renders(self):
        from PIL import Image
        kit = os.path.abspath(server.PREVIEW_KIT); spec = json.load(open(os.path.join(kit, "spec.json")))
        spec["assets"] = spec["assets"][:1]
        for t in L.TEMPLATES:
            out = _support.tmpdir("tpl-" + t)
            from pathlib import Path
            L.render_set(spec, Path(kit), Path(out), {"template": t}, "Sig Store")
            self.assertEqual(Image.open(os.path.join(out, "cover.png")).size, (1600, 1600))
            self.assertEqual(Image.open(os.path.join(out, "cover-page.png")).size, (1632, 2112))


class StudioBrandFallback(unittest.TestCase):
    """A studio build that lost $OAK_BRAND must still read the saved signature.

    Coded defaults hide the Brand panel save, and marketing_coral then paints coral.
    A seller root with no brand file must not pick up the studio signature.
    """

    def test_studio_root_without_oak_brand_reads_saved_signature(self):
        kit = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        saved = os.path.join(kit, "control-center", "data", "brand.json")
        self.assertTrue(os.path.isfile(saved), saved)
        with open(saved, encoding="utf-8") as f:
            on_disk = json.load(f)
        old_b, old_r = os.environ.get("OAK_BRAND"), os.environ.get("OAK_ROOT")
        try:
            os.environ.pop("OAK_BRAND", None)
            os.environ["OAK_ROOT"] = kit
            got = BP.load()
        finally:
            if old_b is None:
                os.environ.pop("OAK_BRAND", None)
            else:
                os.environ["OAK_BRAND"] = old_b
            if old_r is None:
                os.environ.pop("OAK_ROOT", None)
            else:
                os.environ["OAK_ROOT"] = old_r
        self.assertEqual((got.get("signature") or {}).get("template"),
                         (on_disk.get("signature") or {}).get("template"))
        self.assertIs(got.get("signature_owner"), on_disk.get("signature_owner") is True)

    def test_seller_root_does_not_take_studio_signature(self):
        old_b, old_r = os.environ.get("OAK_BRAND"), os.environ.get("OAK_ROOT")
        try:
            os.environ.pop("OAK_BRAND", None)
            os.environ["OAK_ROOT"] = _support.tmpdir("seller-root")
            got = BP.load()
        finally:
            if old_b is None:
                os.environ.pop("OAK_BRAND", None)
            else:
                os.environ["OAK_BRAND"] = old_b
            if old_r is None:
                os.environ.pop("OAK_ROOT", None)
            else:
                os.environ["OAK_ROOT"] = old_r
        self.assertIsNone((got.get("signature") or {}).get("template"))
        self.assertIs(got.get("signature_owner"), False)


if __name__ == "__main__":
    unittest.main()
