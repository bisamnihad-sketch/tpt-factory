"""Subprocess sandboxing and untrusted input sanitization for seller builds.

When ``TPT_WORKER_USER`` is configured (e.g. ``tpt-worker`` via
``tools/scripts/setup_worker_sandbox.sh``), non-owner Hermes builds drop root
privileges, use a per-workspace HOME, and receive only an explicit allowlist of
environment variables so platform credentials (Google Drive OAuth, Telegram bot
token, SQLite DB) are never exposed to tenant agent processes.
"""
from __future__ import annotations

import os
import re

WORKER_USER_ENV = "TPT_WORKER_USER"

# Only variables genuinely required by Hermes / Python / rendering / LLM & art
# lanes are forwarded to sandboxed seller subprocesses.
ALLOWED_ENV_KEYS = (
    "PATH",
    "LANG",
    "LC_ALL",
    "TZ",
    "TERM",
    "TMPDIR",
    "TEMP",
    "TMP",
    "SSL_CERT_FILE",
    "REQUESTS_CA_BUNDLE",
    "CURL_CA_BUNDLE",
    "OAK_ROOT",
    "OAK_BRAND",
    "OAK_ACTIVITY_TEMPLATES",
    "OAK_ACTIVITY_TEMPLATE",
    "TERMINAL_TIMEOUT",
    "TERMINAL_MAX_FOREGROUND_TIMEOUT",
    "OW_ALLOW_DIRTY",
    "OAK_ARBITRATION",
    "ART_BACKEND",
    "PLAYWRIGHT_BROWSERS_PATH",
    # Provider / API keys needed by generation backends when present in env
    "OPENAI_API_KEY",
    "OPENCODE_API_KEY",
    "OPENCODE_GO_API_KEY",
    "XAI_API_KEY",
    "KIE_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "GOOGLE_APPLICATION_CREDENTIALS",
    "VERTEX_PROJECT",
    "VERTEX_LOCATION",
)

_CTRL_RX = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]+")
_WS_RX = re.compile(r"[\r\n\t]+")


def sanitize_text(val: object, max_len: int = 500) -> str:
    """Strip control characters, collapse newlines/tabs, and cap length."""
    s = str(val or "")
    s = _CTRL_RX.sub("", s)
    s = _WS_RX.sub(" ", s).strip()
    if max_len > 0:
        s = s[:max_len]
    return s.strip()


def worker_user() -> str:
    return (os.environ.get(WORKER_USER_ENV) or "").strip()


def build_safe_env(base_env: dict[str, str], proj: str) -> dict[str, str]:
    """Return a minimal allowlisted environment with a tenant-scoped HOME."""
    safe = {k: base_env[k] for k in ALLOWED_ENV_KEYS if k in base_env and base_env[k] != ""}
    ws_root = os.path.dirname(os.path.abspath(proj))
    home = os.path.join(ws_root, ".hermes-home")
    os.makedirs(home, exist_ok=True)
    safe["HOME"] = home
    return safe


def popen_options(user: dict | None, proj: str, base_env: dict[str, str]) -> dict:
    """Keyword arguments for ``subprocess.Popen`` (env + optional uid/gid drop)."""
    is_owner = bool(user) and user.get("role") == "owner"
    wu = worker_user()
    if is_owner or not wu:
        return {"env": dict(base_env)}
    import pwd
    pw = pwd.getpwnam(wu)
    safe_env = build_safe_env(base_env, proj)
    try:
        os.chown(safe_env["HOME"], pw.pw_uid, pw.pw_gid)
    except OSError:
        pass
    return {
        "env": safe_env,
        "user": pw.pw_uid,
        "group": pw.pw_gid,
        "extra_groups": [],
    }
