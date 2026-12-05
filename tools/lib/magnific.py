"""Magnific image lane (GPT-2.5 / GPT-2.6) over the Magnific MCP endpoint.

Magnific exposes image generation only through its MCP server (`https://mcp.magnific.com`),
authenticated with the OAuth token Hermes already stores for the `magnific` MCP server.
This module speaks that protocol directly with the standard library — no `mcp` package —
so a build venv needs no new dependency.

Wire shape (verified 2026-12-02): plain JSON-RPC over POST, `Accept: application/json,
text/event-stream`, a `mcp-session-id` response header that every later call must echo.
`images_generate` queues a creation and returns an identifier; `creations_wait` blocks
until it finishes and returns a signed CDN URL for the PNG.

Auth: `~/.hermes/mcp-tokens/magnific.json` (`access_token`, `refresh_token`, `expires_at`).
The access token lives one hour, so it is refreshed here under a file lock — the refresh
token is single use, and a second concurrent refresh would invalidate the first.

Model slugs are not marketing names: GPT 2.5 is `gpt-2-mini` with variants `flare` /
`sunburst`; GPT 2.6 is `gpt-2-6`; GPT 2 is `gpt-2`.
"""

from __future__ import annotations

import json
import math
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

MAGNIFIC_URL = os.environ.get("MAGNIFIC_MCP_URL", "https://mcp.magnific.com").rstrip("/")
DEFAULT_MODEL = "gpt-2-mini"
CLIENT_ID = "https://nousresearch.github.io/hermes-agent/docs/oauth/client-metadata.json"
TOKEN_ENDPOINT = (
    "https://auth.magnific.com/realms/mcp/protocol/openid-connect/token"
)
TOKEN_PATH = (
    Path(os.environ.get("HERMES_HOME", str(Path.home() / ".hermes")))
    / "mcp-tokens"
    / "magnific.json"
)
REFRESH_SKEW_S = 300
DEFAULT_TIMEOUT_S = float(os.environ.get("MAGNIFIC_TIMEOUT_SECONDS", "300"))

# Exactly what images_generate accepts; a rejected ratio is a hard client error.
RATIOS = (
    "1:1", "21:9", "16:9", "9:16", "2:3", "3:4", "1:2", "2:1", "5:4", "4:5",
    "3:2", "4:3", "4:1", "1:4", "8:1", "1:8", "3:1", "1:3", "9:21",
)


class MagnificError(RuntimeError):
    """An image could not be produced by the Magnific lane."""


def _ratio(aspect_ratio: str) -> str:
    """Nearest accepted ratio by log-distance, so 2.35:1 still lands somewhere sane."""
    text = (aspect_ratio or "1:1").strip()
    if text in RATIOS:
        return text
    w, _, h = text.partition(":")
    try:
        wf, hf = float(w), float(h)
    except ValueError:
        return "1:1"
    if not wf or not hf:
        return "1:1"
    target = math.log(wf / hf)
    return min(RATIOS, key=lambda r: abs(
        math.log(float(r.split(":")[0]) / float(r.split(":")[1])) - target))


def _read_token() -> dict:
    try:
        return json.loads(TOKEN_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MagnificError(
            f"No usable Magnific token at {TOKEN_PATH} ({exc}). "
            "Run `hermes mcp login magnific` once to authenticate this host."
        ) from exc


def _refresh(token: dict) -> dict:
    """Exchange the refresh token for a new pair and persist it atomically."""
    import urllib.parse

    refresh_token = str(token.get("refresh_token") or "")
    if not refresh_token:
        raise MagnificError(
            "Magnific token has no refresh_token; run `hermes mcp login magnific` again."
        )
    body = urllib.parse.urlencode({
        "grant_type": "refresh_token",
        "client_id": CLIENT_ID,
        "refresh_token": refresh_token,
    }).encode()
    req = urllib.request.Request(
        TOKEN_ENDPOINT, data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        raise MagnificError(
            f"Magnific token refresh failed: HTTP {exc.code}: {exc.read().decode()[:200]}. "
            "Re-run `hermes mcp login magnific`."
        ) from exc
    except Exception as exc:  # noqa: BLE001
        raise MagnificError(f"Magnific token refresh failed: {exc}") from exc
    if not payload.get("access_token"):
        raise MagnificError("Magnific token refresh returned no access_token.")

    out = {
        "access_token": payload["access_token"],
        "token_type": payload.get("token_type", "Bearer"),
        "expires_in": int(payload.get("expires_in", 3600)),
        "scope": payload.get("scope", token.get("scope")),
        "refresh_token": payload.get("refresh_token", refresh_token),
    }
    out["expires_at"] = time.time() + out["expires_in"]
    if token.get("hermes_issuer"):
        out["hermes_issuer"] = token["hermes_issuer"]
    tmp = TOKEN_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(out, indent=2), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, TOKEN_PATH)
    return out


def bearer() -> str:
    """A live access token, refreshing under a file lock when it is close to expiry."""
    import fcntl

    TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    lock_path = TOKEN_PATH.with_suffix(".lock")
    with open(lock_path, "a+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            token = _read_token()
            if float(token.get("expires_at") or 0) - REFRESH_SKEW_S > time.time():
                return str(token["access_token"])
            return str(_refresh(token)["access_token"])
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def _post(payload: dict | None, session_id: str | None, timeout: float,
          token: str) -> tuple[dict | None, str | None]:
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        MAGNIFIC_URL, data=data, method="POST",
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            **({"mcp-session-id": session_id} if session_id else {}),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            return (json.loads(raw) if raw.strip() else None,
                    resp.headers.get("mcp-session-id") or session_id)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode()[:300]
        raise MagnificError(f"Magnific MCP HTTP {exc.code}: {detail}") from exc
    except Exception as exc:  # noqa: BLE001
        raise MagnificError(f"Magnific MCP call failed: {exc}") from exc


def _rpc(method: str, params: dict | None, session_id: str | None, timeout: float,
         token: str, rpc_id: int = 1) -> tuple[dict, str | None]:
    reply, sid = _post({"jsonrpc": "2.0", "id": rpc_id, "method": method,
                        "params": params or {}}, session_id, timeout, token)
    if not reply:
        raise MagnificError(f"Magnific MCP returned an empty reply to {method}")
    if reply.get("error"):
        err = reply["error"]
        raise MagnificError(
            f"Magnific {method} error {err.get('code')}: {err.get('message')}")
    return reply.get("result") or {}, sid


def _session(timeout: float) -> tuple[str, str]:
    """Initialize a session; returns (session_id, access_token)."""
    token = bearer()
    _result, sid = _rpc("initialize", {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "oak-wonder-kit", "version": "1.0"},
    }, None, timeout, token)
    if not sid:
        raise MagnificError("Magnific MCP did not return a session id")
    _post({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}},
          sid, timeout, token)
    return sid, token


def _text(result: dict) -> str:
    parts = [c.get("text", "") for c in result.get("content") or []
             if isinstance(c, dict) and c.get("type") == "text"]
    return "\n".join(p for p in parts if p).strip()


def _json_text(result: dict) -> dict:
    """First JSON object in the tool reply's text parts."""
    for chunk in [c.get("text", "") for c in result.get("content") or []
                  if isinstance(c, dict) and c.get("type") == "text"]:
        chunk = (chunk or "").strip()
        if chunk.startswith("{"):
            try:
                return json.loads(chunk)
            except json.JSONDecodeError:
                continue
    return {}


def generate(prompt: str, model: str = DEFAULT_MODEL, aspect_ratio: str = "1:1",
             image_size: str = "1K", quality: str = "low", variant: str = "flare",
             timeout: float = DEFAULT_TIMEOUT_S) -> bytes:
    """One PNG from Magnific's text-to-image lane, returned as raw bytes."""
    sid, token = _session(timeout)
    args: dict = {
        "prompt": prompt,
        "mode": model or DEFAULT_MODEL,
        "resolution": (image_size or "1K").lower(),
        "aspectRatio": _ratio(aspect_ratio),
        "count": 1,
    }
    extra = {k: v for k, v in (("quality", quality), ("variant", variant)) if v}
    if extra:
        args["extraSettings"] = extra

    result, sid = _rpc("tools/call", {"name": "images_generate", "arguments": args},
                       sid, timeout, token, rpc_id=2)
    text = _text(result)
    if result.get("isError"):
        raise MagnificError(f"Magnific images_generate failed: {text[:300]}")
    created = _json_text(result)
    creations = created.get("creations") or []
    identifier = str((creations[0] if creations else {}).get("identifier") or "")
    if not identifier:
        raise MagnificError(f"Magnific images_generate returned no creation id: {text[:300]}")

    deadline = time.time() + timeout
    url = ""
    while time.time() < deadline:
        wait, sid = _rpc("tools/call",
                         {"name": "creations_wait", "arguments": {"identifiers": [identifier]}},
                         sid, timeout, token, rpc_id=3)
        wait_text = _text(wait)
        data = _json_text(wait)
        row = (data.get("results") or [{}])[0] if data else {}
        status = str(row.get("status") or "").lower()
        if status == "completed":
            url = str(((row.get("results") or {}).get("url")) or "")
            break
        if status in {"failed", "error", "cancelled"}:
            raise MagnificError(
                f"Magnific creation {identifier} ended '{status}': {wait_text[:300]}")
        if "credit" in wait_text.lower() and "insufficient" in wait_text.lower():
            raise MagnificError(f"Magnific credits insufficient: {wait_text[:200]}")
        time.sleep(2.0)
    if not url:
        raise MagnificError(
            f"Magnific creation {identifier} did not finish within {timeout:.0f}s")

    req = urllib.request.Request(url, headers={"User-Agent": "oak-wonder-kit"})
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            return resp.read()
    except Exception as exc:  # noqa: BLE001
        raise MagnificError(f"Magnific image download failed: {exc}") from exc


def available() -> bool:
    """Cheap readiness check: a token file exists."""
    return TOKEN_PATH.is_file()
