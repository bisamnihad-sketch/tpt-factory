"""Where a user's files live.

The owner keeps the original tree untouched (/opt/tpt/TPT/products, orders,
brand-vault). Everyone else gets /opt/tpt/workspaces/<user_id>/ with the same
shape, plus a `project/` skeleton whose tools/ and shared/ are links back to the
studio kit — read-only in practice, never writable by a build.

SAFETY: `workspace_only()` is the only path a delete may use. It refuses anything
that is not inside WS_BASE, which is what stops an owner-role account from
resolving to the studio tree.
"""
from __future__ import annotations

import os

OWNER_ROOT = "/opt/tpt/TPT"
GLOBAL_DATA = "/opt/tpt/TPT/control-center/data"
WS_BASE = "/opt/tpt/workspaces"
SUBDIRS = ("products", "orders", "uploads", "brand", "data")
SHARED_LINKS = ("tools", "shared", "stages", "brand-vault", ".venv")
SHARED_FILES = ("HERMES_PLAYBOOK.md",)


def is_owner(user) -> bool:
    return bool(user) and user.get("role") == "owner"


def for_user(user) -> dict:
    if is_owner(user):
        return {
            "root": OWNER_ROOT,
            "data": GLOBAL_DATA,
            "products": os.path.join(OWNER_ROOT, "products"),
            "orders": os.path.join(OWNER_ROOT, "orders"),
            "uploads": os.path.join(OWNER_ROOT, "uploads"),
            "brand": os.path.join(OWNER_ROOT, "brand"),
        }
    uid = (user or {}).get("id") or ""
    if not uid:
        raise ValueError("no user")
    root = os.path.join(WS_BASE, uid)
    return {
        "root": root,
        "data": os.path.join(root, "data"),
        "products": os.path.join(root, "products"),
        "orders": os.path.join(root, "orders"),
        "uploads": os.path.join(root, "uploads"),
        "brand": os.path.join(root, "brand"),
    }


def ensure(user) -> dict:
    """Create the workspace skeleton on demand and return the paths."""
    p = for_user(user)
    if is_owner(user):
        return p
    for key in SUBDIRS:
        os.makedirs(p[key], exist_ok=True)
    return p


def project_root(user) -> str:
    """The directory Hermes runs in: the studio tree for the owner, a linked
    skeleton inside the workspace for everyone else."""
    if is_owner(user):
        return OWNER_ROOT
    root = ensure(user)["root"]
    proj = os.path.join(root, "project")
    os.makedirs(proj, exist_ok=True)
    for name, target in (("products", os.path.join(root, "products")),
                         ("orders", os.path.join(root, "orders"))):
        link = os.path.join(proj, name)
        if not os.path.islink(link) and not os.path.exists(link):
            os.symlink(target, link)
    os.makedirs(os.path.join(proj, "build"), exist_ok=True)
    for name in SHARED_LINKS:
        link = os.path.join(proj, name)
        if not os.path.islink(link) and not os.path.exists(link):
            os.symlink(os.path.join(OWNER_ROOT, name), link)
    for name in SHARED_FILES:
        link = os.path.join(proj, name)
        if not os.path.islink(link) and not os.path.exists(link):
            os.symlink(os.path.join(OWNER_ROOT, name), link)
    return proj


def workspace_only(user) -> str:
    """A path that is provably a tenant workspace. Refuses the owner tree."""
    if is_owner(user):
        raise ValueError("the owner account has no workspace to delete")
    uid = (user or {}).get("id")
    if not uid:
        raise ValueError("no user")
    root = os.path.realpath(os.path.join(WS_BASE, uid))
    base = os.path.realpath(WS_BASE)
    if not root.startswith(base + os.sep):
        raise ValueError("refusing to touch %s: outside %s" % (root, WS_BASE))
    return root


def inside(user, path: str) -> bool:
    """True when `path` resolves inside this user's tree (owner: the studio tree)."""
    try:
        base = os.path.realpath(for_user(user)["root"])
        return os.path.realpath(path).startswith(base + os.sep) or os.path.realpath(path) == base
    except (ValueError, OSError):
        return False


def safe_slug(name: str) -> bool:
    return bool(name) and name not in (".", "..") and "/" not in name and "\\" not in name \
        and "\x00" not in name and not os.path.isabs(name)
