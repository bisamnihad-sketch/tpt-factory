"""Fix 2: finished builds go to Drive automatically, idempotently, and a Drive failure never fails the build."""
from __future__ import annotations

import json
import os
import re
import unittest

import _support

from saas import drive as DV

import server


class _Req:
    def __init__(self, fn): self.fn = fn
    def execute(self): return self.fn()


class FakeDrive:
    """Just enough of the Drive v3 client: folders, files, permissions."""
    def __init__(self):
        self.items = {"ws": {"id": "ws", "name": DV.WORKSPACE_NAME, "parents": [], "folder": True}}
        self.perms = {}; self.n = 0; self.uploads = 0; self.shares = 0

    def _id(self):
        self.n += 1; return "f%d" % self.n

    def files(self): return self
    def permissions(self): return _Perms(self)

    def list(self, q="", fields="", pageSize=0, pageToken=None):
        def run():
            name = re.search(r"name = '([^']*)'", q); parent = re.search(r"'([^']+)' in parents", q)
            out = [v for v in self.items.values()
                   if (not name or v["name"] == name.group(1)) and (not parent or parent.group(1) in v["parents"])
                   and ("folder" not in q or v.get("folder"))]
            return {"files": [{"id": v["id"], "name": v["name"]} for v in out]}
        return _Req(run)

    def create(self, body=None, fields="", media_body=None):
        def run():
            i = self._id(); self.items[i] = {"id": i, "name": body["name"], "parents": body.get("parents", []),
                                             "folder": media_body is None}
            if media_body is not None: self.uploads += 1
            return {"id": i, "name": body["name"], "size": "1", "webViewLink": "https://drive/" + i}
        return _Req(run)

    def get(self, fileId=None, fields=""):
        return _Req(lambda: dict(self.items[fileId], webViewLink="https://drive/" + fileId, trashed=False))


class _Perms:
    def __init__(self, d): self.d = d
    def list(self, fileId=None, fields=""):
        return _Req(lambda: {"permissions": list(self.d.perms.get(fileId, []))})
    def create(self, fileId=None, body=None, sendNotificationEmail=True, fields=""):
        assert sendNotificationEmail is False and body["role"] == "reader"
        def run():
            p = {"id": "p%d" % len(self.d.perms.get(fileId, [])), "type": "user", "role": body["role"],
                 "emailAddress": body["emailAddress"]}
            self.d.perms.setdefault(fileId, []).append(p); self.d.shares += 1; return p
        return _Req(run)
    def get(self, fileId=None, permissionId=None, fields=""):
        return _Req(lambda: next(p for p in self.d.perms[fileId] if p["id"] == permissionId))


class DriveAuto(unittest.TestCase):
    def setUp(self):
        _support.workspace_base(_support.tmpdir("ws"))
        self.user = _support.make_user("drive-%s@example.com" % self._testMethodName, store="Drive Test Store")
        from saas import users as SU
        SU.update(self.user["id"], drive_email="seller@gmail.com")
        self.user = SU.get(self.user["id"])
        self.fake = FakeDrive()
        self._svc = DV.service; DV.service = lambda: self.fake
        from saas import db as SDB
        SDB.set_setting("drive_workspace_id", "ws")
        ctx = server.pctx(self.user)
        self.slug = "pumpkin-test"
        d = os.path.join(ctx.products, self.slug); os.makedirs(d, exist_ok=True)
        for n in ("pumpkin-test-packet.pdf", "cover.png", "cover-page.png", "thumb-1.png", "thumb-2.png",
                  "thumb-3.png", "thumb-4.png"):
            (lambda f: (f.write(b"x"), f.close()))(open(os.path.join(d, n), "wb"))
        self.dir = d

    def tearDown(self):
        DV.service = self._svc

    def test_auto_deliver_uploads_once_and_shares_once(self):
        server.drive_auto_deliver(self.user, "oid1", {"output_folder": "products/" + self.slug})
        st = json.load(open(os.path.join(self.dir, "drive.json")))
        self.assertEqual(st["status"], "done")
        # Owner rule: cover.png and cover-page.png never go to Drive (PDF + thumb-1..4 + listing).
        self.assertNotIn("cover.png", st["files"])
        self.assertNotIn("cover-page.png", st["files"])
        self.assertIn("thumb-4.png", st["files"])
        self.assertIn("listing.txt", st["files"])
        self.assertEqual(self.fake.uploads, 6)          # packet pdf + 4 thumbs + listing
        self.assertEqual(self.fake.shares, 1)
        up = self.fake.uploads
        server.drive_auto_deliver(self.user, "oid1", {"output_folder": "products/" + self.slug})
        self.assertEqual(self.fake.uploads, up)          # no duplicate upload
        self.assertEqual(self.fake.shares, 1)            # no reshare
        store = [v for v in self.fake.items.values() if v["name"] == "Drive Test Store"]
        self.assertEqual(len(store), 1)

    def test_failure_is_recorded_not_raised_and_retry_resumes(self):
        orig = DV.upload_file; calls = {"n": 0}
        def flaky(path, parent, name=None, svc=None, attempts=3):
            calls["n"] += 1
            if calls["n"] == 3: raise DV.DriveError("quota hiccup")
            return orig(path, parent, name, svc, attempts=1)
        DV.upload_file = flaky
        try:
            server.drive_auto_deliver(self.user, "oid2", {"output_folder": self.slug})   # must not raise
        finally:
            DV.upload_file = orig
        st = json.load(open(os.path.join(self.dir, "drive.json")))
        self.assertEqual(st["status"], "failed"); self.assertIn("quota", st["error"])
        code, out = server.drive_deliver_product(self.user, self.slug, None, "")       # manual retry
        self.assertEqual(code, 200)
        self.assertEqual(out["folder_id"], st["folder_id"])                             # same folder, resumed
        self.assertEqual(len(out["skipped"]), 2)
        folders = [v for v in self.fake.items.values() if v.get("folder") and v["name"].startswith(self.slug)]
        self.assertEqual(len(folders), 1)


if __name__ == "__main__":
    unittest.main()
