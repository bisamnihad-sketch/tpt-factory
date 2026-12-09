"""Cross-instance lock for the shared TpT upload browser (/run/lock/tpt-uploader.lock).

Nothing here uploads: the "uploader" is a small fake script that records that it was started
and sleeps for a moment. The lock file is a temp file, never the real /run/lock one."""
from __future__ import annotations

import fcntl
import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

import _support  # noqa: F401
from saas import db as SDB, uploads as UP


def _fake_uploader(tmp: Path, sleep_s: float = 0.0) -> Path:
    fake = tmp / "fake_upload.py"
    fake.write_text(
        "import json, pathlib, sys, time\n"
        "d = pathlib.Path(sys.argv[sys.argv.index('--product-dir') + 1])\n"
        "(d / 'started.marker').write_text('started')\n"
        "time.sleep(%r)\n"
        "(d / 'upload-status.json').write_text(json.dumps({'status': 'draft_verified_inactive'}))\n" % sleep_s
    )
    return fake


class UploaderLockTests(unittest.TestCase):
    def setUp(self):
        _support.db()
        SDB.execute("DELETE FROM upload_queue")
        self.lock = os.path.join(_support.tmpdir("uplock"), "tpt-uploader.lock")
        self.env = mock.patch.dict(os.environ, {"TPT_UPLOADER_LOCK": self.lock})
        self.env.start()
        self.prod = Path(_support.tmpdir("uplock-prod")) / "alpha-pack"
        self.prod.mkdir(parents=True)
        now = SDB.now_iso()
        SDB.execute(
            "INSERT INTO upload_queue(id, user_id, slug, product_dir, status, submit, attempts, max_attempts, created_at) "
            "VALUES('job1', 'u1', 'alpha-pack', ?, 'queued', 0, 0, 2, ?)",
            (str(self.prod), now),
        )

    def tearDown(self):
        self.env.stop()

    def _hold_elsewhere(self):
        """Another process (the other instance) holding the shared lock."""
        fd = os.open(self.lock, os.O_CREAT | os.O_RDWR, 0o666)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fd

    def _status(self):
        return SDB.row("SELECT status, error FROM upload_queue WHERE id = 'job1'")

    def test_lock_helpers(self):
        other = self._hold_elsewhere()
        try:
            self.assertIsNone(UP.acquire_uploader_lock())
        finally:
            os.close(other)
        fd = UP.acquire_uploader_lock()
        self.assertIsNotNone(fd)
        os.close(fd)

    def test_queue_waits_while_other_instance_holds_lock_then_starts(self):
        fake = _fake_uploader(Path(_support.tmpdir("uplock-bin")))
        other = self._hold_elsewhere()
        with mock.patch.object(UP, "cdp_ok", return_value=True):
            r = UP.tick(str(fake))
            self.assertEqual(r["action"], "waiting_lock")
            row = self._status()
            self.assertEqual(row["status"], "queued")
            self.assertIn("shared TpT upload browser is busy", row["error"])
            self.assertFalse((self.prod / "started.marker").exists())
            os.close(other)   # the other instance's upload finished
            r = UP.tick(str(fake))
            self.assertEqual(r["action"], "started")

    def test_started_uploader_keeps_lock_until_it_exits(self):
        fake = _fake_uploader(Path(_support.tmpdir("uplock-bin")), sleep_s=2.0)
        with mock.patch.object(UP, "cdp_ok", return_value=True):
            self.assertEqual(UP.tick(str(fake))["action"], "started")
        for _ in range(40):
            if (self.prod / "started.marker").exists():
                break
            time.sleep(0.05)
        # the dashboard's own copy of the fd was closed after the spawn, yet the child holds the lock
        self.assertIsNone(UP.acquire_uploader_lock())
        for _ in range(80):
            fd = UP.acquire_uploader_lock()
            if fd is not None:
                os.close(fd)
                break
            time.sleep(0.05)
        else:
            self.fail("lock not released after the uploader exited")

    def test_direct_start_refuses_while_lock_held(self):
        sys.path.insert(0, os.path.join(_support.ROOT, "control-center"))
        import products as PR
        fake = _fake_uploader(Path(_support.tmpdir("uplock-bin")))
        (self.prod / "listing.json").write_text(json.dumps({"title": "Alpha"}))
        other = self._hold_elsewhere()
        try:
            with mock.patch.object(PR, "folder", return_value=str(self.prod)), \
                 mock.patch.object(PR, "tpt_upload_status", return_value={}), \
                 mock.patch.object(PR, "UPLOADER", str(fake)), \
                 mock.patch("urllib.request.urlopen", return_value=mock.MagicMock()):
                code, out = PR.tpt_upload_start({}, "alpha-pack", submit=False, user_id=None)
        finally:
            os.close(other)
        self.assertEqual(code, 409)
        self.assertIn("busy", out["error"])
        self.assertFalse((self.prod / "started.marker").exists())


if __name__ == "__main__":
    unittest.main()
