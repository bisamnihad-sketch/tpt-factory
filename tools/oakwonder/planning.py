"""Dedicated educational planning lane; independent grade/vision QA stays separate.

The lane is pinned: MODEL/PROVIDER/REASONING are the contract (tests/test_planning_model.py).
A refused call is reported, never hidden by silently switching model. What this module does
retry is unusable output from the same lane: a provider that spends the answer budget on
reasoning tokens returns no usable JSON, so the next attempt asks the same model for less
reasoning before the lane is called dead.

Since 2026-12-27 the lane runs through the Hermes CLI on the ChatGPT/Codex subscription
(openai-codex, gpt-6.2-sol, low reasoning) instead of OpenCode Go HTTP, because the
OpenCode Go credential is rejected (HTTP 401).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile

from . import common as CM

MODEL = "gpt-6.2-sol"
PROVIDER = "openai-codex"
REASONING = "low"

# same model, same provider, less thinking: only for a truncated or garbled answer.
# Never another model - the pin is the point, and a refused call is not retried at all.
RETRY_REASONING = ("none",)

HERMES_BIN = os.environ.get("TPT_HERMES_BIN", "").strip() or "/usr/local/lib/hermes-agent/.hermes/bin/hermes"
TIMEOUT_S = 240

_ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*(?:\x07|\x1b\\)|\x1b[@-Z\\-_]")
_SESSION_RE = re.compile(r"^\s*session_id:\s*\S+\s*$")
_REFUSAL_RE = re.compile(
    r"rejected the request|HTTP 4\d\d|HTTP 5\d\d|unauthorized|invalid credential|"
    r"couldn't start the model connection|could not start the model connection|"
    r"not supported when using|refresh token|not logged in|no credentials|quota",
    re.IGNORECASE,
)


class _RefusedCall(RuntimeError):
    """Non-retryable provider/HTTP refusal (quota, 401/402/403, missing key, connection error)."""


def _api_key() -> str:
    """Legacy helper kept for compatibility. The Hermes lane needs no API key from this module."""
    tools_dir = str(CM.TOOLS)
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    from lib import generate as G  # type: ignore

    try:
        return G._cc_key()
    except Exception as exc:
        raise _RefusedCall(str(exc)) from exc


def clean_hermes_output(text: str) -> str:
    """Strip ANSI codes and Hermes session footer lines, leaving only the model's reply."""
    t = _ANSI_RE.sub("", text or "").replace("\r", "")
    lines = [ln for ln in t.split("\n") if not _SESSION_RE.match(ln)]
    return "\n".join(lines).strip()


def _hermes_ask(prompt: str, reasoning: str = REASONING, timeout: int = TIMEOUT_S,
                images: list[str] | None = None) -> str:
    """One Hermes oneshot turn on the pinned lane. Returns the model's reply text only.

    Raises TimeoutError on timeout and _RefusedCall on a provider/CLI refusal.
    """
    fd, qpath = tempfile.mkstemp(prefix="hermes-lane-", suffix=".txt")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(prompt)
        cmd = [HERMES_BIN, "chat", "-m", MODEL, "--provider", PROVIDER,
               "--reasoning", reasoning or REASONING, "--oneshot", "-Q", "-t", "",
               "--source", "tool"]
        for img in images or []:
            cmd += ["--image", img]
        cmd += ["--query-file", qpath]
        try:
            proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True,
                                  timeout=timeout, cwd=tempfile.gettempdir())
        except subprocess.TimeoutExpired as exc:
            raise TimeoutError(f"Hermes {PROVIDER}/{MODEL} timed out after {timeout}s") from exc
        except OSError as exc:
            raise _RefusedCall(f"could not start Hermes CLI: {exc}") from exc
        out = clean_hermes_output(proc.stdout.decode("utf-8", "replace"))
        err = clean_hermes_output(proc.stderr.decode("utf-8", "replace"))
        if proc.returncode != 0:
            detail = (out or err or "no output")[:500]
            raise _RefusedCall(f"Hermes exited {proc.returncode}: {detail}")
        if not out and err and _REFUSAL_RE.search(err):
            raise _RefusedCall(err[:500])
        return out
    finally:
        try:
            os.unlink(qpath)
        except OSError:
            pass


def ask(prompt: str, model: str | None = None) -> str:
    # Keep the legacy ask(prompt, model=...) interface used by the bounded repair tool.
    if model not in (None, MODEL):
        raise ValueError(f"planning is pinned to {MODEL}, not {model}")

    from .grade import _json

    problems: list[str] = []
    for reasoning in (REASONING,) + RETRY_REASONING:
        full_prompt = "Return only the requested JSON. Do not use tools.\n\n" + prompt
        try:
            text = _hermes_ask(full_prompt, reasoning=reasoning, timeout=TIMEOUT_S)
        except TimeoutError:
            problems.append(f"{MODEL}/{reasoning}: timed out after {TIMEOUT_S}s")
            continue
        except _RefusedCall as exc:
            # A refused call (quota, 402, auth) is not a bad answer: retrying the same pin
            # cannot fix it, and switching models would hide which lane is actually down.
            raise RuntimeError(f"planning request failed ({MODEL}/{reasoning}): {exc}") from exc

        text = (text or "").strip()
        if not text:
            problems.append(f"{MODEL}/{reasoning}: no usable JSON (empty content)")
            continue
        try:
            return json.dumps(_json(text), ensure_ascii=False)
        except SystemExit:
            problems.append(f"{MODEL}/{reasoning}: no usable JSON ({text[:200]})")
    raise RuntimeError("planner returned no usable JSON on the pinned lane: " + "; ".join(problems))
