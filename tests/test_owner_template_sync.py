"""Owner (Oak & Wonder) activity template and brand template stay in sync."""
from __future__ import annotations

import json
import os
from pathlib import Path

import _support  # noqa: F401

from oakwonder import brand_profile as BP
from oakwonder import brand_templates as BT
from oakwonder import marketing_v10 as MV
from saas import db as SDB
from saas import users as SU
from saas import workspaces as WS


def _owner(email: str) -> dict:
    SDB.init()
    u = SU.create(email, "Owner-sync-pass-1!", role="owner", store_name="Oak & Wonder Studio")
    SU.update(u["id"], activity_template="multi-section-branded", brand_template="rainbow-scallop-pop")
    return SU.get(u["id"])


def _brand_path(user: dict) -> Path:
    return Path(WS.ensure(user)["data"]) / "brand.json"


def _seed_owner_brand(user: dict) -> Path:
    path = _brand_path(user)
    path.parent.mkdir(parents=True, exist_ok=True)
    profile = {
        "store_name": "Oak & Wonder Studio",
        "signature_owner": True,
        "brand_template_id": "rainbow-scallop-pop",
        "activity_template": "multi-section-branded",
        "signature": {"template": "rainbow-scallop-pop", "source": "brand-customizer"},
    }
    BP.write(path, profile)
    saved = json.loads(path.read_text(encoding="utf-8"))
    SDB.execute(
        "INSERT INTO brands(user_id, data, updated_at) VALUES(?,?,?)"
        " ON CONFLICT(user_id) DO UPDATE SET data = excluded.data, updated_at = excluded.updated_at",
        (user["id"], json.dumps(saved), SDB.now_iso()),
    )
    return path


def _db_brand(uid: str) -> dict:
    row = SDB.row("SELECT data FROM brands WHERE user_id = ?", (uid,))
    return json.loads(row["data"]) if row and row.get("data") else {}


def test_normalise_and_write_keep_activity_template(tmp_path):
    raw = {
        "store_name": "Oak & Wonder Studio",
        "activity_template": "multi-section-branded",
        "brand_template_id": "rainbow-scallop-pop",
        "signature_owner": True,
        "signature": {"template": "rainbow-scallop-pop"},
    }
    clean = BP.normalise(raw)
    assert clean["activity_template"] == "multi-section-branded"
    assert clean["brand_template_id"] == "rainbow-scallop-pop"
    path = tmp_path / "brand.json"
    BP.write(path, raw)
    loaded = BP.load(path)
    assert loaded["activity_template"] == "multi-section-branded"
    assert loaded["signature"]["template"] == "rainbow-scallop-pop"


def test_owner_brand_template_save_preserves_activity_template():
    user = _owner("owner-brand-sync@example.com")
    path = _seed_owner_brand(user)
    BT.apply_brand_template_to_user(user, "rainbow-scallop-pop", brand_file_path=path)
    disk = json.loads(path.read_text(encoding="utf-8"))
    db = _db_brand(user["id"])
    assert disk.get("activity_template") == "multi-section-branded"
    assert db.get("activity_template") == "multi-section-branded"
    assert disk.get("brand_template_id") == "rainbow-scallop-pop"
    assert (disk.get("signature") or {}).get("template") == "rainbow-scallop-pop"

    BT.save_customized_brand_for_user(
        SU.get(user["id"]),
        "rainbow-scallop-pop",
        {"palette_override": True},
        brand_file_path=path,
    )
    disk = json.loads(path.read_text(encoding="utf-8"))
    db = _db_brand(user["id"])
    assert disk.get("activity_template") == "multi-section-branded"
    assert db.get("activity_template") == "multi-section-branded"
    assert disk.get("brand_template_id") == "rainbow-scallop-pop"
    assert disk.get("signature_owner") is True


def test_owner_activity_template_save_preserves_brand_template():
    user = _owner("owner-activity-sync@example.com")
    path = _seed_owner_brand(user)
    before = json.loads(path.read_text(encoding="utf-8"))
    before["activity_template"] = "multi-section-branded"
    path.write_text(json.dumps(before), encoding="utf-8")
    SDB.execute(
        "UPDATE brands SET data = ? WHERE user_id = ?",
        (json.dumps(before), user["id"]),
    )
    disk = json.loads(path.read_text(encoding="utf-8"))
    assert disk.get("brand_template_id") == "rainbow-scallop-pop"
    assert (disk.get("signature") or {}).get("template") == "rainbow-scallop-pop"
    assert _db_brand(user["id"]).get("brand_template_id") == "rainbow-scallop-pop"


def test_owner_v2_cover_uses_assigned_signature_not_v10(tmp_path, monkeypatch):
    brand = tmp_path / "brand.json"
    BP.write(brand, {
        "store_name": "Oak & Wonder Studio",
        "signature_owner": True,
        "brand_template_id": "rainbow-scallop-pop",
        "activity_template": "multi-section-branded",
        "signature": {"template": "rainbow-scallop-pop", "source": "brand-customizer"},
    })
    monkeypatch.delenv("OAK_ROOT", raising=False)
    monkeypatch.setenv("OAK_BRAND", str(brand))
    monkeypatch.setenv("OAK_COVER_STYLE", "v10")
    assert BP.load(brand).get("activity_template") == "multi-section-branded"
    assert MV.use_v10() is False

    plain = tmp_path / "plain.json"
    BP.write(plain, {"store_name": "Oak & Wonder Studio", "signature_owner": False})
    monkeypatch.setenv("OAK_BRAND", str(plain))
    assert MV.use_v10() is True
