"""Stage 3: reference uploads, brand.json shape, onboarding flags, add-only migration."""
from __future__ import annotations

import base64
import http.client
import io
import json
import os
import sqlite3
import threading
import unittest
from http.server import ThreadingHTTPServer

import _support

import server
from oakwonder import brand_profile as BP
from saas import auth as SA
from saas import db as SDB
from saas import users as SU

WS = _support.workspace_base(_support.tmpdir("ws"))


def image(fmt="PNG", size=(400, 320), color=(200, 40, 60)):
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", size, color).save(b, fmt)
    return base64.b64encode(b.getvalue()).decode()


def payload(fmt="PNG", size=(400, 320), color=(200, 40, 60), name="cover.png"):
    return {"name": name, "data": image(fmt, size, color)}


class References(unittest.TestCase):
    def setUp(self):
        self.a = _support.make_user("ref-a-%s@example.com" % self._testMethodName, "A Store")
        self.b = _support.make_user("ref-b-%s@example.com" % self._testMethodName, "B Store")

    def test_upload_stores_png_and_updates_brand(self):
        code, out = server.ref_upload(self.a, payload())
        self.assertEqual(code, 200, out)
        ref = out["ref"]
        self.assertRegex(ref["sha"], r"^[0-9a-f]{16}$")
        self.assertEqual(ref["file"], ref["sha"] + ".png")
        self.assertEqual((ref["w"], ref["h"]), (400, 320))
        path = os.path.join(server.ref_dir(self.a), ref["file"])
        self.assertTrue(os.path.isfile(path))
        with open(path, "rb") as f:
            self.assertEqual(f.read(8), b"\x89PNG\r\n\x1a\n")
        self.assertIn(ref["sha"], BP.load(server.brand_file(self.a))["references"])

    def test_reencode_strips_metadata(self):
        from PIL import Image
        b = io.BytesIO()
        im = Image.new("RGB", (400, 300), (10, 120, 200))
        im.save(b, "PNG", pnginfo=None)
        src = Image.open(io.BytesIO(b.getvalue()))
        src.info["comment"] = b"secret-camera-note"
        b2 = io.BytesIO()
        src.save(b2, "PNG", pnginfo=__import__("PIL.PngImagePlugin", fromlist=["PngInfo"]).PngInfo())
        data = base64.b64encode(b2.getvalue()).decode()
        code, out = server.ref_upload(self.a, {"name": "x.png", "data": data})
        self.assertEqual(code, 200, out)
        with open(os.path.join(server.ref_dir(self.a), out["ref"]["file"]), "rb") as f:
            self.assertNotIn(b"secret-camera-note", f.read())

    def test_format_matrix(self):
        jpeg = payload("JPEG", name="cover.jpg")
        webp = payload("WEBP", name="cover.webp")
        self.assertEqual(server.ref_upload(self.a, jpeg)[0], 200)
        self.assertEqual(server.ref_upload(self.a, webp)[0], 200)
        gif = payload("GIF", name="cover.gif")
        code, out = server.ref_upload(self.a, gif)
        self.assertEqual(code, 400)
        self.assertIn("PNG, JPEG or WebP", out["error"])

    def test_size_matrix(self):
        code, out = server.ref_upload(self.a, payload(size=(200, 320)))
        self.assertEqual(code, 400)
        self.assertIn("300 px", out["error"])

        code, out = server.ref_upload(self.a, payload(size=(4001, 320)))
        self.assertEqual(code, 400)
        self.assertIn("4000 px", out["error"])

        huge = base64.b64encode(os.urandom(11 * 1024 * 1024)).decode()
        code, out = server.ref_upload(self.a, {"name": "big.png", "data": huge})
        self.assertEqual(code, 400)
        self.assertIn("too large", out["error"])

    def test_bad_payloads(self):
        for body in ({}, {"data": ""}, {"data": "not base64 !!"},
                     {"data": "data:image/png;base64,AAAA"}, {"data": "AAAA"}):
            code, out = server.ref_upload(self.a, body)
            self.assertEqual(code, 400, body)
            self.assertIn("error", out)
        self.assertEqual(BP.load(server.brand_file(self.a)).get("references", []), [])

    def test_sixth_reference_is_refused(self):
        shas = []
        for i in range(5):
            code, out = server.ref_upload(self.a, payload(color=(10 + i * 20, 90, 160)))
            self.assertEqual(code, 200, out)
            shas.append(out["ref"]["sha"])
        self.assertEqual(len(set(shas)), 5)

        code, out = server.ref_upload(self.a, payload(color=(250, 250, 5)))
        self.assertEqual(code, 400)
        self.assertIn("limit", out["error"])
        self.assertEqual(len(server.brand_get(self.a)["references"]), 5)

        code, out = server.ref_delete(self.a, shas[0])
        self.assertEqual(code, 200)
        self.assertEqual(len(server.brand_get(self.a)["references"]), 4)
        self.assertEqual(server.ref_upload(self.a, payload(color=(250, 250, 5)))[0], 200)

    def test_same_image_is_idempotent(self):
        code1, one = server.ref_upload(self.a, payload())
        code2, two = server.ref_upload(self.a, payload())
        self.assertEqual((code1, code2), (200, 200))
        self.assertEqual(one["ref"]["sha"], two["ref"]["sha"])
        self.assertEqual(len(server.brand_get(self.a)["references"]), 1)

    def test_delete_removes_file_and_entry(self):
        code, out = server.ref_upload(self.a, payload())
        sha = out["ref"]["sha"]
        path = os.path.join(server.ref_dir(self.a), out["ref"]["file"])
        self.assertEqual(server.ref_delete(self.a, sha)[0], 200)
        self.assertFalse(os.path.exists(path))
        self.assertNotIn(sha, server.brand_get(self.a).get("references", []))
        self.assertEqual(server.ref_delete(self.a, sha)[0], 404)

    def test_path_safety(self):
        for bad in ("../../brand.json", "../../../etc/passwd", "..", "", "ABCDEF0123456789",
                    "0123456789abcdef/../../x", "%2e%2e%2f%2e%2e%2fbrand.json"):
            self.assertEqual(server.ref_lookup(self.a, bad), (None, None), bad)
        _, out = server.ref_upload(self.a, payload())
        prof, path = server.ref_lookup(self.a, out["ref"]["file"][:-4])
        self.assertTrue(prof)
        base = os.path.realpath(server.ref_dir(self.a))
        self.assertTrue(os.path.realpath(path).startswith(base + os.sep))

    def test_tenant_isolation(self):
        _, out = server.ref_upload(self.a, payload())
        sha = out["ref"]["sha"]
        self.assertEqual(server.ref_lookup(self.b, sha), (None, None))
        self.assertNotIn(sha, server.brand_get(self.b).get("references", []))
        self.assertFalse(os.path.exists(os.path.join(server.ref_dir(self.b), sha + ".png")))
        self.assertFalse(server.ref_delete(self.b, sha)[0] == 200)
        self.assertTrue(os.path.exists(os.path.join(server.ref_dir(self.a), sha + ".png")))


class Onboarding(unittest.TestCase):
    def setUp(self):
        self.u = _support.make_user("ob-%s@example.com" % self._testMethodName, "Store Name")

    def test_needed_until_done(self):
        code, view = server.onboarding_view(self.u)
        self.assertEqual(code, 200)
        self.assertTrue(view["needed"])
        self.assertEqual(view["store_name"], "Store Name")
        self.assertEqual(view["references"], [])

        code, done = server.onboarding_done(self.u, {})
        self.assertEqual(code, 200)
        self.assertTrue(done["look_setup_at"])
        self.assertFalse(server.onboarding_view(SU.get(self.u["id"]))[1]["needed"])

    def test_changeing_password_blocks_the_step(self):
        SU.update(self.u["id"], must_change_password=True)
        self.assertFalse(server.onboarding_view(SU.get(self.u["id"]))[1]["needed"])

    def test_references_alone_are_not_needed(self):
        _, ref = server.ref_upload(self.u, payload())
        view = server.onboarding_view(SU.get(self.u["id"]))[1]
        self.assertFalse(view["needed"])
        self.assertEqual([r["sha"] for r in view["references"]], [ref["ref"]["sha"]])

    def test_done_saves_store_name(self):
        server.onboarding_done(self.u, {"store_name": "  Renamed Shop  "})
        self.assertEqual(server.brand_get(SU.get(self.u["id"]))["store_name"], "Renamed Shop")
        self.assertEqual(SU.get(self.u["id"])["store_name"], "Renamed Shop")

    def test_skip_changes_nothing_else(self):
        before = server.brand_get(self.u)
        server.onboarding_done(self.u, {})
        after = server.brand_get(self.u)
        self.assertEqual(before, after)
        self.assertEqual(after.get("references", []), [])


class Routes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
        cls.httpd.daemon_threads = True
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.port = cls.httpd.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def call(self, method, path, token, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Cookie": "tpt_session=" + token}
        data = None
        if body is not None:
            data = json.dumps(body)
            headers["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=headers)
        res = conn.getresponse()
        raw = res.read()
        conn.close()
        try:
            return res.status, json.loads(raw or b"{}")
        except ValueError:
            return res.status, raw

    def test_streams_only_your_own_png(self):
        a = _support.make_user("route-a-%s@example.com" % self._testMethodName)
        b = _support.make_user("route-b-%s@example.com" % self._testMethodName)
        ta, _ = SA.create_session(a["id"], "t", "127.0.0.1")
        tb, _ = SA.create_session(b["id"], "t", "127.0.0.1")
        code, out = server.ref_upload(a, payload())
        sha = out["ref"]["sha"]

        code, body = self.call("GET", "/api/brand/reference/" + sha, ta)
        self.assertEqual(code, 200)
        self.assertEqual(body[:8], b"\x89PNG\r\n\x1a\n")

        self.assertEqual(self.call("GET", "/api/brand/reference/" + sha, tb)[0], 404)
        self.assertEqual(self.call("GET", "/api/brand/reference/..%2f..%2fbrand.json", ta)[0], 404)
        self.assertEqual(self.call("GET", "/api/onboarding", ta)[0], 200)
        code, view = self.call("GET", "/api/onboarding", ta)
        self.assertFalse(view["needed"])
        self.assertEqual(view["references"][0]["sha"], sha)

    def test_post_and_delete_routes(self):
        u = _support.make_user("route-p-%s@example.com" % self._testMethodName)
        t, _ = SA.create_session(u["id"], "t", "127.0.0.1")
        code, out = self.call("POST", "/api/brand/reference", t, payload())
        self.assertEqual(code, 200, out)
        sha = out["ref"]["sha"]
        self.assertEqual(self.call("POST", "/api/brand/reference", t, {"data": "AAAA"})[0], 400)
        self.assertEqual(self.call("DELETE", "/api/brand/reference/" + sha, t)[0], 200)
        self.assertEqual(self.call("GET", "/api/brand/reference/" + sha, t)[0], 404)


class BrandShape(unittest.TestCase):
    def test_look_and_references_are_optional(self):
        plain = BP.normalise({})
        self.assertNotIn("look", plain)
        self.assertNotIn("references", plain)

        good = {"references": ["0123456789abcdef", "fedcba9876543210"],
                "look": {"style_guess": "band", "palette": ["#AABBCC", "#ddccbb"],
                         "title_zone": "top", "band_ratio": 0.25, "frame": True,
                         "text_density": 0.1, "confidence": 0.7,
                         "applied": False, "source": "extracted"}}
        out = BP.normalise(good)
        self.assertEqual(out["references"], good["references"])
        self.assertEqual(out["look"]["style_guess"], "band")
        self.assertEqual(out["look"]["palette"], ["#AABBCC", "#DDCCBB"])
        self.assertIs(out["look"]["frame"], True)

    def test_malformed_values_never_get_through(self):
        out = BP.normalise({
            "references": ["0123456789abcdef", "nope", "../x", 7, "0123456789abcdef",
                           "aaaaaaaaaaaaaaaa", "bbbbbbbbbbbbbbbb", "cccccccccccccccc"],
            "look": {"style_guess": "sparkly", "palette": ["red", "#00FF00", "#12345", 5],
                     "title_zone": "left", "band_ratio": 3, "frame": "yes",
                     "text_density": -0.2, "confidence": True, "applied": "no",
                     "source": 42, "extra": "dropped"},
        })
        self.assertEqual(out["references"], ["0123456789abcdef", "aaaaaaaaaaaaaaaa",
                                             "bbbbbbbbbbbbbbbb", "cccccccccccccccc"])
        self.assertEqual(out["look"], {"palette": ["#00FF00"]})
        for bad in (None, "x", [], {"references": "abc", "look": []}):
            got = BP.normalise(bad)
            self.assertNotIn("references", got)
            self.assertNotIn("look", got)

    def test_write_round_trips_look(self):
        path = os.path.join(_support.tmpdir("brand"), "brand.json")
        prof = {"store_name": "Round", "references": ["0123456789abcdef"],
                "look": {"style_guess": "photo_led", "applied": False, "source": "extracted"}}
        BP.write(path, prof)
        back = BP.load(path)
        self.assertEqual(back["references"], ["0123456789abcdef"])
        self.assertEqual(back["look"]["style_guess"], "photo_led")
        self.assertIs(back["look"]["applied"], False)

    def test_defaults_are_untouched(self):
        self.assertNotIn("look", BP.DEFAULTS)
        self.assertNotIn("references", BP.DEFAULTS)


OLD_USERS = """CREATE TABLE users (
    id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'user', status TEXT NOT NULL DEFAULT 'active',
    store_name TEXT NOT NULL DEFAULT '', tpt_url TEXT NOT NULL DEFAULT '',
    daily_limit INTEGER NOT NULL DEFAULT 2, must_change_password INTEGER NOT NULL DEFAULT 1,
    notes TEXT NOT NULL DEFAULT '', drive_folder_name TEXT NOT NULL DEFAULT '',
    drive_email TEXT NOT NULL DEFAULT '', drive_folder_id TEXT NOT NULL DEFAULT '',
    drive_permission TEXT NOT NULL DEFAULT 'viewer',
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, last_login TEXT, deleted_at TEXT)"""


class Migration(unittest.TestCase):
    def test_add_column_keeps_existing_rows(self):
        old = SDB.DB_PATH
        path = os.path.join(_support.tmpdir("mig"), "old.db")
        try:
            con = sqlite3.connect(path)
            con.executescript(OLD_USERS)
            con.execute("INSERT INTO users(id,email,password_hash,created_at,updated_at)"
                        " VALUES('u1','old@example.com','x','t','t')")
            con.commit()
            con.close()

            SDB.DB_PATH = path
            SDB.init()
            SDB.init()          # idempotent: a second boot must be a no-op
            cols = {r["name"] for r in SDB.rows("PRAGMA table_info(users)")}
            self.assertIn("look_setup_at", cols)
            row = SDB.row("SELECT email, look_setup_at FROM users WHERE id = 'u1'")
            self.assertEqual(row["email"], "old@example.com")
            self.assertEqual(row["look_setup_at"], "")
        finally:
            SDB.DB_PATH = old


if __name__ == "__main__":
    unittest.main()
