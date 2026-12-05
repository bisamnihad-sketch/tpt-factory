"""Shared test bootstrap: deterministic env, import paths, temporary DB/workspaces."""
from __future__ import annotations

import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
GOLDEN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "golden")

_TMP = tempfile.mkdtemp(prefix="ow-tests-")

os.environ["TPT_DB"] = os.path.join(_TMP, "app.db")   # never the live DB, even if exported
os.environ["TPT_AUTH"] = "1"
os.environ["OAK_BRAND"] = os.path.join(FIXTURES, "brand.json")
os.environ.setdefault("ART_MIN_INTERVAL", "0")
os.environ.pop("OAK_ROOT", None)
# the catalogue (oakwonder.corpus) reads every workspace on the server; tests get an empty one
os.makedirs(os.path.join(_TMP, "corpus"), exist_ok=True)
os.environ["TPT_CORPUS_ROOTS"] = os.path.join(_TMP, "corpus")
os.environ["TPT_COMPETITOR_CACHE"] = os.path.join(_TMP, "competitors")   # never the live cache

for p in (os.path.join(ROOT, "control-center"), os.path.join(ROOT, "tools")):
    if p not in sys.path:
        sys.path.insert(0, p)

# Isolate owner workspace/data too: tests creating role="owner" accounts must NEVER
# overwrite the live /opt/tpt/TPT/control-center/data/orders.json or orders/.
_OWNER_ROOT = os.path.join(_TMP, "owner-root")
_OWNER_DATA = os.path.join(_TMP, "owner-data")
os.makedirs(os.path.join(_OWNER_ROOT, "orders", "logs"), exist_ok=True)
os.makedirs(os.path.join(_OWNER_ROOT, "products"), exist_ok=True)
os.makedirs(_OWNER_DATA, exist_ok=True)
from saas import workspaces as _WS  # noqa: E402
_WS.OWNER_ROOT = _OWNER_ROOT
_WS.GLOBAL_DATA = _OWNER_DATA
_WS.WS_BASE = os.path.join(_TMP, "workspaces")


def tmpdir(name="t"):
    return tempfile.mkdtemp(prefix=name + "-", dir=_TMP)


def db():
    from saas import db as SDB
    SDB.init()
    return SDB


def make_user(email, store="Test Store"):
    """A non-owner account in the throwaway DB."""
    from saas import users as SU
    db()
    try:
        SU.soft_delete(SU.by_email(email)["id"])
    except Exception:
        pass
    return SU.create(email, "correct-horse-9", store_name=store, must_change_password=False)


def workspace_base(path):
    """Point tenant workspaces at a temp dir instead of /opt/tpt/workspaces."""
    from saas import workspaces as WS
    WS.WS_BASE = path
    return WS
