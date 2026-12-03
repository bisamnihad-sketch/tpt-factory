"""Google Drive delivery for finished products.

Uses the owner's own Google account (OAuth, full drive scope) — a service
account cannot upload into a personal My Drive because it has no storage quota.

Layout:
    iTpt Workspace/                     <- looked up by name once, id cached in settings
        Oak & Wonder Studio/            <- one folder per store
        Store 1/
        Store 2/
            <product slug>/             <- one folder per product (-v2, -v3 on rebuild)

A store folder is shared viewer-only (no notification) with the Gmail saved on
that account, once; the workspace folder itself is never shared. Finished builds
are delivered automatically (server.drive_auto_deliver), with a manual retry.
"""
from __future__ import annotations

import fcntl
import json
import mimetypes
import os
import tempfile
import time
from pathlib import Path

from . import db

TOKEN_PATH = "/root/.hermes/google_token.json"
WORKSPACE_NAME = "iTpt Workspace"
FOLDER_MIME = "application/vnd.google-apps.folder"


class DriveError(RuntimeError):
    pass


def _creds():
    from google.auth.transport.requests import Request as GReq
    from google.oauth2.credentials import Credentials

    if not os.path.isfile(TOKEN_PATH):
        raise DriveError("no Drive token at %s" % TOKEN_PATH)
    data = json.loads(Path(TOKEN_PATH).read_text())
    creds = Credentials.from_authorized_user_file(TOKEN_PATH, scopes=data.get("scopes"))
    if not creds.valid and creds.refresh_token:
        lock_path = TOKEN_PATH + ".lock"
        with open(lock_path, "a+", encoding="utf-8") as lfh:
            fcntl.flock(lfh.fileno(), fcntl.LOCK_EX)
            # Re-read in case another process already refreshed while we waited
            data2 = json.loads(Path(TOKEN_PATH).read_text())
            creds = Credentials.from_authorized_user_file(TOKEN_PATH, scopes=data2.get("scopes"))
            if not creds.valid and creds.refresh_token:
                creds.refresh(GReq())
                tmp = tempfile.NamedTemporaryFile(
                    "w", dir=os.path.dirname(TOKEN_PATH), prefix=".token.", suffix=".tmp",
                    delete=False, encoding="utf-8",
                )
                try:
                    tmp.write(creds.to_json())
                    tmp.flush()
                    os.fsync(tmp.fileno())
                    tmp.close()
                    os.chmod(tmp.name, 0o600)
                    os.replace(tmp.name, TOKEN_PATH)
                except Exception:
                    try:
                        tmp.close()
                        os.unlink(tmp.name)
                    except OSError:
                        pass
                    raise
    if not creds.valid:
        raise DriveError("Drive token is not usable; re-authorise the Google account")
    return creds


def service():
    from googleapiclient.discovery import build

    return build("drive", "v3", credentials=_creds(), cache_discovery=False)


def storage_quota(svc=None) -> dict:
    """Read-only current storageQuota from the Drive API.

    Returns {"usage": int, "limit": int | None} in bytes. limit is
    None when the account has no stated cap. Raises DriveError if the
    check cannot run (missing token, network, or an unexpected payload).
    """
    try:
        svc = svc or service()
        about = svc.about().get(fields="storageQuota").execute()
    except DriveError:
        raise
    except Exception as exc:
        raise DriveError("could not read Drive storage quota: %s" % exc)
    quota = (about or {}).get("storageQuota") or {}
    if quota.get("usage") is None:
        raise DriveError("Drive storageQuota did not include usage")
    try:
        usage = int(quota["usage"])
        limit = int(quota["limit"]) if quota.get("limit") is not None else None
    except (TypeError, ValueError) as exc:
        raise DriveError("Drive storageQuota was not numeric: %s" % exc)
    return {"usage": usage, "limit": limit}


# --------------------------------------------------------------------- folders
def workspace_id(svc=None, refresh: bool = False) -> str:
    """The 'iTpt Workspace' folder. Found by name once, then kept in settings."""
    if not refresh:
        cached = db.setting("drive_workspace_id")
        if cached:
            return cached
    svc = svc or service()
    q = ("name = '%s' and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
         % WORKSPACE_NAME.replace("'", "\\'"))
    got = svc.files().list(q=q, fields="files(id,name)", pageSize=5).execute().get("files", [])
    if not got:
        raise DriveError("no '%s' folder in this Drive" % WORKSPACE_NAME)
    db.set_setting("drive_workspace_id", got[0]["id"])
    return got[0]["id"]


def find_child_folder(parent_id: str, name: str, svc=None) -> str | None:
    svc = svc or service()
    q = ("name = '%s' and '%s' in parents and mimeType = 'application/vnd.google-apps.folder'"
         " and trashed = false" % (name.replace("'", "\\'"), parent_id))
    got = svc.files().list(q=q, fields="files(id,name)", pageSize=5).execute().get("files", [])
    return got[0]["id"] if got else None


def create_folder(parent_id: str, name: str, svc=None) -> str:
    svc = svc or service()
    meta = {"name": name, "mimeType": FOLDER_MIME, "parents": [parent_id]}
    created = svc.files().create(body=meta, fields="id,name,webViewLink").execute()
    return created["id"]


def ensure_store_folder(store_name: str, svc=None, create: bool = True) -> dict:
    """(Re)use a store subfolder under iTpt Workspace, creating it when missing."""
    svc = svc or service()
    ws = workspace_id(svc)
    fid = find_child_folder(ws, store_name, svc)
    if not fid and not create:
        raise DriveError("no '%s' folder under %s" % (store_name, WORKSPACE_NAME))
    if not fid:
        fid = create_folder(ws, store_name, svc)
    info = svc.files().get(fileId=fid, fields="id,name,webViewLink").execute()
    return {"id": fid, "name": info["name"], "url": info.get("webViewLink", "")}


def unique_product_folder(store_id: str, slug: str, svc=None) -> str:
    """<slug>, then <slug>-v2, -v3 … — a rebuild never overwrites the last one."""
    svc = svc or service()
    base, n = slug, 1
    while True:
        name = base if n == 1 else "%s-v%d" % (base, n)
        if not find_child_folder(store_id, name, svc):
            return create_folder(store_id, name, svc)
        n += 1


# ------------------------------------------------------------------ sharing
def share_with(folder_id: str, email: str, role: str = "reader", svc=None) -> dict:
    """Give one Gmail access to one folder. Returns the permission record."""
    svc = svc or service()
    role = "writer" if role in ("writer", "editor", "edit") else "reader"
    body = {"type": "user", "role": role, "emailAddress": email}
    perm = svc.permissions().create(fileId=folder_id, body=body, sendNotificationEmail=False,
                                    fields="id,role,type,emailAddress").execute()
    # Drive returns an id even for an address it will not actually grant (typos,
    # aliases). Confirm the permission really exists before telling anyone it does.
    try:
        svc.permissions().get(fileId=folder_id, permissionId=perm["id"],
                              fields="id,role,type,emailAddress").execute()
    except Exception:
        raise DriveError("Drive refused to share with %s — check that the address is a real "
                         "Google account" % email)
    return perm


def permissions_of(folder_id: str, svc=None) -> list[dict]:
    svc = svc or service()
    got = svc.permissions().list(fileId=folder_id,
                                 fields="permissions(id,type,role,emailAddress)").execute()
    return got.get("permissions", [])


def revoke_email(folder_id: str, email: str, svc=None) -> int:
    svc = svc or service()
    n = 0
    for p in permissions_of(folder_id, svc):
        if (p.get("emailAddress") or "").lower() == (email or "").lower() and p.get("type") == "user":
            svc.permissions().delete(fileId=folder_id, permissionId=p["id"]).execute()
            n += 1
    return n


# ----------------------------------------------------------------- uploading
def upload_file(local_path: str, parent_id: str, name: str | None = None, svc=None,
                attempts: int = 3) -> dict:
    from googleapiclient.http import MediaFileUpload

    svc = svc or service()
    name = name or os.path.basename(local_path)
    mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
    last = None
    for i in range(attempts):
        try:
            media = MediaFileUpload(local_path, mimetype=mime,
                                    resumable=os.path.getsize(local_path) > 8 * 1024 * 1024)
            return svc.files().create(
                body={"name": name, "parents": [parent_id]},
                media_body=media, fields="id,name,size,webViewLink",
            ).execute()
        except Exception as e:                      # network blips, quota hiccups
            last = e
            time.sleep(1.5 * (i + 1))
    raise DriveError("upload of %s failed after %d tries: %s" % (name, attempts, last))


def update_file(local_path: str, file_id: str, name: str | None = None, svc=None,
                attempts: int = 3) -> dict:
    from googleapiclient.http import MediaFileUpload

    svc = svc or service()
    name = name or os.path.basename(local_path)
    mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
    last = None
    for i in range(attempts):
        try:
            media = MediaFileUpload(local_path, mimetype=mime,
                                    resumable=os.path.getsize(local_path) > 8 * 1024 * 1024)
            files_Resource = svc.files()
            if hasattr(files_Resource, "update"):
                return files_Resource.update(
                    fileId=file_id, body={"name": name},
                    media_body=media, fields="id,name,size,webViewLink",
                ).execute()
            return upload_file(local_path, "", name, svc, attempts=1)
        except Exception as e:
            last = e
            time.sleep(1.5 * (i + 1))
    raise DriveError("update of %s failed after %d tries: %s" % (name, attempts, last))


def list_files_map(folder_id: str, svc=None) -> dict[str, dict]:
    svc = svc or service()
    q = "'%s' in parents and trashed = false" % folder_id
    out: dict[str, dict] = {}
    tok = None
    while True:
        r = svc.files().list(q=q, fields="nextPageToken,files(id,name,size)", pageSize=200, pageToken=tok).execute()
        for f in r.get("files", []):
            if f.get("name"):
                out[f["name"]] = f
        tok = r.get("nextPageToken")
        if not tok:
            return out


def list_names(folder_id: str, svc=None) -> set:
    return set(list_files_map(folder_id, svc).keys())


def ensure_shared(folder_id: str, email: str, svc=None, log=None, role: str = "reader") -> str:
    """Share store folder with one Gmail (no notification email). 'already' if it has access."""
    email = (email or "").strip()
    if not email:
        return "nobody"
    role = "writer" if str(role or "").lower() in ("writer", "editor", "edit") else "reader"
    svc = svc or service()
    for p in permissions_of(folder_id, svc):
        if (p.get("emailAddress") or "").lower() == email.lower():
            return "already"
    share_with(folder_id, email, role, svc)
    if log:
        log("shared store folder (%s) with the store Gmail" % ("writer" if role == "writer" else "viewer"))
    return "shared"


def deliver_product(user: dict, slug: str, files: list[tuple[str, str]], svc=None,
                    log=None, folder_id: str | None = None, on_folder=None,
                    update_existing: bool = False) -> dict:
    """iTpt Workspace/<store>/<slug[-vN]>/ + the given (path, name) pairs.

    Idempotent: pass the folder_id of an earlier partial attempt and files that are
    already there (by name) are skipped unless update_existing=True (in-place refresh
    when a product's files were updated). The STORE folder is shared viewer-only with
    the account's Gmail (once; no notification); product folders inherit it."""
    svc = svc or service()
    store_name = (user.get("drive_folder_name") or user.get("store_name") or "").strip()
    if not store_name:
        raise DriveError("this account has no store folder name")
    store = ensure_store_folder(store_name, svc)
    if folder_id:
        try:
            meta = svc.files().get(fileId=folder_id, fields="id,trashed,parents").execute()
            if meta.get("trashed") or store["id"] not in (meta.get("parents") or []):
                folder_id = None
        except Exception:
            folder_id = None
    if not folder_id:
        folder_id = unique_product_folder(store["id"], slug, svc)
    if on_folder:
        on_folder(folder_id, store)
    have_map = list_files_map(folder_id, svc)
    uploaded, skipped = [], []
    for path, name in files:
        if not os.path.isfile(path):
            continue
        if name in have_map:
            rem = have_map[name]
            if update_existing and rem.get("id"):
                rec = update_file(path, rem["id"], name, svc)
                uploaded.append({"name": rec.get("name", name), "id": rec.get("id", rem["id"]), "size": rec.get("size"), "updated": True})
                if log:
                    log("updated %s in place (%s bytes)" % (name, rec.get("size")))
                continue
            skipped.append(name)
            continue
        rec = upload_file(path, folder_id, name, svc)
        uploaded.append({"name": rec.get("name"), "id": rec.get("id"), "size": rec.get("size")})
        if log:
            log("uploaded %s (%s bytes)" % (rec.get("name"), rec.get("size")))
    info = svc.files().get(fileId=folder_id, fields="id,name,webViewLink").execute()
    share = "nobody"
    if user.get("drive_email"):
        try:
            share = ensure_shared(
                store["id"],
                user["drive_email"],
                svc,
                log,
                role=user.get("drive_permission") or "reader",
            )
        except Exception as e:
            share = "failed"
            if log:
                log("share failed: %s" % e)
    return {"folder_id": folder_id, "folder_url": info.get("webViewLink", ""),
            "store": store, "files": uploaded, "skipped": skipped, "share": share}
