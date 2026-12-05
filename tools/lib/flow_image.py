"""Flow image lane: Google Flow through gflow-cli, billed to the owner's own account.

Why: the Vertex lanes are the fast, cheap path but they answer 403 "requires an eligible
paid billing account" whenever the billing account is not in good standing, and that takes
the whole build down. Flow runs on the same Google account's Flow entitlement instead - no
API key, no Vertex billing, images spend no credits (they only count against a daily quota).

This module is a thin, honest wrapper: it shells out to `gflow image t2i`, writes one file,
and reports what happened. It deliberately does not re-implement Flow's UI automation.

Requires, once per host:
    uv tool install gflow-cli
    uv tool run --from gflow-cli playwright install chromium
    gflow auth login --browser chrome      # interactive, one time

Availability is decided by "a gflow binary AND a saved profile exist", so the fallback never
fires on a host that was never signed in.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

# Flow's own model aliases; nano21 is the same model the Vertex lane uses.
MODEL_ALIAS = {"gemini-nano-banana-2.1": "nano21", "nano-banana-2.1": "nano21",
               "gemini-3.1-flash-image": "nano21", "gemini-nano-banana-pro": "nano-pro"}

_TIMEOUT = int(os.environ.get("GFLOW_TIMEOUT_S", "240"))


class FlowUnavailable(RuntimeError):
    """No binary, or no signed-in profile. Not a transient error."""


def binary() -> str | None:
    for cand in (os.environ.get("GFLOW_BIN"), shutil.which("gflow"),
                 str(Path.home() / ".local" / "bin" / "gflow")):
        if cand and Path(cand).is_file() and os.access(cand, os.X_OK):
            return str(cand)
    return None


def home() -> Path:
    return Path(os.environ.get("GFLOW_CLI_HOME") or (Path.home() / ".gflow"))


def profiles() -> list[Path]:
    """Saved browser profiles. gflow keeps one directory per `auth login`."""
    root = home()
    if not root.exists():
        return []
    found = [p for p in root.rglob("*") if p.is_dir() and (p / "Default").is_dir()]
    return found or [p for p in root.iterdir() if p.is_dir() and p.name.startswith("profile")]


def signed_in() -> bool:
    """Ask gflow itself, because a profile directory on disk is not a signed-in session.

    The CLI is the only authority here: it also knows when a saved session has expired."""
    exe = binary()
    if not exe:
        return False
    try:
        proc = subprocess.run([exe, "auth", "status"], capture_output=True, text=True,
                              timeout=45, env={**os.environ, "GFLOW_CLI_HOME": str(home())},
                              stdin=subprocess.DEVNULL)
    except (subprocess.TimeoutExpired, OSError):
        return False
    blob = f"{proc.stdout}\n{proc.stderr}".lower()
    if "no profiles" in blob or "not signed in" in blob or "expired" in blob:
        return False
    return proc.returncode == 0


def available() -> bool:
    return bool(binary()) and signed_in()


def status() -> str:
    if not binary():
        return "gflow binary not installed"
    if not signed_in():
        return "no signed-in Flow profile (run: gflow auth login --browser chrome)"
    return "ready"


def generate(prompt: str, out_path: Path | str, aspect_ratio: str = "1:1",
             model: str | None = None, timeout: int | None = None) -> bytes:
    """Generate one image through Flow and return its bytes."""
    exe = binary()
    if not exe:
        raise FlowUnavailable("gflow is not installed")
    if not profiles():
        raise FlowUnavailable(
            "no signed-in Flow profile. Run once: gflow auth login --browser chrome"
        )

    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()
    if not signed_in():
        raise FlowUnavailable("no signed-in Flow profile. Run once: gflow auth login --browser chrome")

    alias = MODEL_ALIAS.get((model or "").strip(), os.environ.get("GFLOW_MODEL", "nano21"))
    env = dict(os.environ)
    env.setdefault("GFLOW_CLI_HOME", str(home()))
    cmd = [exe, "image", "t2i", prompt, "--model", alias, "--aspect", aspect_ratio,
           "--out", str(out.parent), "--out-file", str(out)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout or _TIMEOUT,
                              env=env, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"gflow image t2i timed out after {timeout or _TIMEOUT}s") from exc

    if not out.is_file():
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()
        tail = " / ".join(detail[-4:])[:400] if detail else f"exit {proc.returncode}"
        raise RuntimeError(f"gflow produced no file: {tail}")
    return out.read_bytes()
