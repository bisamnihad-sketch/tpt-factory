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


if __name__ == "__main__":
    unittest.main()
