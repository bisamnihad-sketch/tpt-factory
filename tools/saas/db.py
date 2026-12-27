"""SQLite access for the console.

No ORM: one short helper per shape, an explicit schema, and `TPT_DB` so every
test can run against a throwaway file. Read `DB_PATH` at import — tests must set
the env var *before* importing this module.
"""
from __future__ import annotations

import os
import sqlite3
import threading
from datetime import datetime, timezone

DB_PATH = os.environ.get("TPT_DB", "/opt/tpt/data/app.db")
LOCK = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id                  TEXT PRIMARY KEY,
    email               TEXT NOT NULL UNIQUE,          -- lowercased
    password_hash       TEXT NOT NULL,
    role                TEXT NOT NULL DEFAULT 'user',  -- owner | user
    status              TEXT NOT NULL DEFAULT 'active',-- active | disabled
    store_name          TEXT NOT NULL DEFAULT '',
    tpt_url             TEXT NOT NULL DEFAULT '',
    daily_limit         INTEGER NOT NULL DEFAULT 2,     -- -1 = unlimited
    plan                TEXT NOT NULL DEFAULT 'custom',
    monthly_limit       INTEGER NOT NULL DEFAULT -1,    -- -1 = unlimited
    bonus_credits       INTEGER NOT NULL DEFAULT 0,
    must_change_password INTEGER NOT NULL DEFAULT 1,
    look_setup_at       TEXT NOT NULL DEFAULT '',      -- '' until the seller finishes the look step
    activity_template   TEXT NOT NULL DEFAULT 'classic-default',
    brand_template      TEXT NOT NULL DEFAULT '',
    notes               TEXT NOT NULL DEFAULT '',
    drive_folder_name   TEXT NOT NULL DEFAULT '',
    drive_email         TEXT NOT NULL DEFAULT '',
    drive_folder_id     TEXT NOT NULL DEFAULT '',
    drive_permission    TEXT NOT NULL DEFAULT 'viewer',
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL,
    last_login          TEXT,
    deleted_at          TEXT
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash  TEXT PRIMARY KEY,   -- sha256 of the cookie value
    user_id     TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    last_seen   TEXT NOT NULL,
    expires_at  TEXT NOT NULL,
    user_agent  TEXT NOT NULL DEFAULT '',
    ip          TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);

CREATE TABLE IF NOT EXISTS brands (
    user_id     TEXT PRIMARY KEY,
    data        TEXT NOT NULL DEFAULT '{}',   -- brand profile JSON
    updated_at  TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS usage (
    user_id   TEXT NOT NULL,
    day       TEXT NOT NULL,           -- YYYY-MM-DD in Africa/Casablanca
    started   INTEGER NOT NULL DEFAULT 0,
    finished  INTEGER NOT NULL DEFAULT 0,
    failed    INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, day)
);

CREATE TABLE IF NOT EXISTS audit_log (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    ts        TEXT NOT NULL,
    actor_id  TEXT,                    -- who did it (NULL for anonymous)
    target    TEXT NOT NULL DEFAULT '',-- email / user id / product slug
    action    TEXT NOT NULL,           -- login_ok, login_failed, user_created, build_started, ...
    detail    TEXT NOT NULL DEFAULT '',
    ip        TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_log(ts);
CREATE INDEX IF NOT EXISTS idx_audit_action_target ON audit_log(action, target);

CREATE TABLE IF NOT EXISTS builds (
    id          TEXT PRIMARY KEY,                 -- order id
    user_id     TEXT NOT NULL,
    kind        TEXT NOT NULL DEFAULT 'build',    -- build | rebuild | thumbs
    order_json  TEXT NOT NULL DEFAULT '{}',
    status      TEXT NOT NULL DEFAULT 'queued',   -- queued | building | done | failed | stopped
    pid         INTEGER,
    log_path    TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL,
    started_at  TEXT,
    paused_at   TEXT,
    ended_at    TEXT,
    error       TEXT NOT NULL DEFAULT '',
    tokens      INTEGER,
    images      INTEGER
);
CREATE INDEX IF NOT EXISTS idx_builds_status ON builds(status);
CREATE INDEX IF NOT EXISTS idx_builds_user ON builds(user_id);

CREATE TABLE IF NOT EXISTS settings (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS upload_queue (
    id           TEXT PRIMARY KEY,
    user_id      TEXT NOT NULL,
    slug         TEXT NOT NULL,
    product_dir  TEXT NOT NULL,
    submit       INTEGER NOT NULL DEFAULT 1,
    status       TEXT NOT NULL DEFAULT 'queued', -- queued | uploading | done | failed | cancelled
    pid          INTEGER,
    attempts     INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 2,
    created_at   TEXT NOT NULL,
    started_at   TEXT,
    ended_at     TEXT,
    error        TEXT NOT NULL DEFAULT '',
    result_json  TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_upload_queue_status ON upload_queue(status, created_at);
CREATE INDEX IF NOT EXISTS idx_upload_queue_slug ON upload_queue(user_id, slug);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# Additive columns only: ALTER TABLE ... ADD COLUMN is safe on an existing DB and
# leaves every row exactly as it was. Keep the declarations in sync with SCHEMA.
MIGRATIONS = (
    ("users", "activity_template", "TEXT NOT NULL DEFAULT 'classic-default'"),
    ("users", "brand_template", "TEXT NOT NULL DEFAULT ''"),
    ("users", "look_setup_at", "TEXT NOT NULL DEFAULT ''"),
    ("users", "plan", "TEXT NOT NULL DEFAULT 'custom'"),
    ("users", "monthly_limit", "INTEGER NOT NULL DEFAULT -1"),
    ("users", "bonus_credits", "INTEGER NOT NULL DEFAULT 0"),
    ("builds", "paused_at", "TEXT"),
)


def _migrate(con: sqlite3.Connection) -> None:
    for table, column, decl in MIGRATIONS:
        cols = {r["name"] for r in con.execute("PRAGMA table_info(%s)" % table).fetchall()}
        if column not in cols:
            con.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, column, decl))


def connect() -> sqlite3.Connection:
    con = sqlite3.connect(DB_PATH, timeout=20)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    return con


def init() -> None:
    """Create anything missing. Safe to call on every boot."""
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    with LOCK:
        con = connect()
        try:
            con.executescript(SCHEMA)
            _migrate(con)
            con.commit()
        finally:
            con.close()
    try:
        os.chmod(DB_PATH, 0o600)
    except OSError:
        pass


def execute(sql: str, args=()) -> int:
    with LOCK:
        con = connect()
        try:
            cur = con.execute(sql, args)
            con.commit()
            return cur.rowcount
        finally:
            con.close()


def rows(sql: str, args=()) -> list[dict]:
    with LOCK:
        con = connect()
        try:
            return [dict(r) for r in con.execute(sql, args).fetchall()]
        finally:
            con.close()


def row(sql: str, args=()) -> dict | None:
    with LOCK:
        con = connect()
        try:
            r = con.execute(sql, args).fetchone()
            return dict(r) if r else None
        finally:
            con.close()


def setting(key: str, default=None):
    r = row("SELECT value FROM settings WHERE key = ?", (key,))
    return r["value"] if r else default


def set_setting(key: str, value) -> None:
    execute("INSERT INTO settings(key, value) VALUES(?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(value)))
