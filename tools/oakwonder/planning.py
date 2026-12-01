"""Dedicated educational planning lane; independent grade/vision QA stays separate.

The lane is pinned: MODEL/PROVIDER/REASONING are the contract (tests/test_planning_model.py).
A refused call is reported, never hidden by silently switching model. What this module does
retry is unusable output from the same lane: a provider that spends the answer budget on
reasoning tokens returns no usable JSON, so the next attempt asks the same model for less
reasoning before the lane is called dead. Calls go directly over OpenCode Go HTTP rather than
spawning a nested Hermes CLI subprocess per request.
"""
from __future__ import annotations

import json
import os
import socket
import sys
import urllib.error
import urllib.request
import uuid

from . import common as CM

MODEL = "glm-5.3-flash"
PROVIDER = "opencode-go"
REASONING = "medium"

# same model, same provider, less thinking: only for a truncated or garbled answer.
# Never another model - the pin is the point, and a refused call is not retried at all.
RETRY_REASONING = ("low", "none")

URL = os.environ.get("TPT_PLANNING_URL", "").strip() or "https://opencode.ai/zen/go/v1/chat/completions"
MAX_TOKENS = 16384
TIMEOUT_S = 240


class _RefusedCall(RuntimeError):
    """Non-retryable provider/HTTP refusal (quota, 401/402/403, missing key, connection error)."""


def _api_key() -> str:
    tools_dir = str(CM.TOOLS)
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    from lib import generate as G  # type: ignore

    try:
        key = G._cc_key()
    except Exception as exc:
        raise _RefusedCall(str(exc)) from exc
    if not key:
        raise _RefusedCall("OPENCODE_GO_API_KEY is not set.")
    return key


def _build_payload(prompt: str, reasoning: str) -> dict:
    return {
        "model": MODEL,
        "messages": [
            {
                "role": "user",
                "content": "Return only the requested JSON. Do not use tools.\n\n" + prompt,
            }
        ],
        "max_tokens": MAX_TOKENS,
        "reasoning_effort": reasoning,
    }


def _post_chat(payload: dict, api_key: str, timeout: int = TIMEOUT_S) -> dict:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        URL,
        data=body,
        headers={
            "Authorization": "Bearer " + api_key,
            "Content-Type": "application/json",
            "User-Agent": "hermes-agent",
            # OpenCode Go rejects session-less calls: 400 MissingSessionID.
            "x-opencode-session": str(uuid.uuid4()),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")[:500]
        except Exception:
            detail = str(exc)
        raise _RefusedCall(f"HTTP {exc.code}: {detail}") from exc
    except (TimeoutError, socket.timeout) as exc:
        raise TimeoutError(str(exc)) from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, (TimeoutError, socket.timeout)):
            raise TimeoutError(str(exc.reason)) from exc
        raise _RefusedCall(str(exc.reason or exc)) from exc


def ask(prompt: str, model: str | None = None) -> str:
    # Keep the legacy ask(prompt, model=...) interface used by the bounded repair tool.
    if model not in (None, MODEL):
        raise ValueError(f"planning is pinned to {MODEL}, not {model}")
    try:
        api_key = _api_key()
    except _RefusedCall as exc:
        raise RuntimeError(f"planning request failed ({MODEL}/{REASONING}): {exc}") from exc

    from .grade import _json

    problems: list[str] = []
    for reasoning in (REASONING,) + RETRY_REASONING:
        payload = _build_payload(prompt, reasoning)
        try:
            resp = _post_chat(payload, api_key, timeout=TIMEOUT_S)
        except TimeoutError:
            problems.append(f"{MODEL}/{reasoning}: timed out after {TIMEOUT_S}s")
            continue
        except _RefusedCall as exc:
            # A refused call (quota, 402, auth) is not a bad answer: retrying the same pin
            # cannot fix it, and switching models would hide which lane is actually down.
            raise RuntimeError(f"planning request failed ({MODEL}/{reasoning}): {exc}") from exc

        choice = (resp.get("choices") or [{}])[0]
        text = ((choice.get("message") or {}).get("content") or "").strip()
        finish = str(choice.get("finish_reason") or "").lower()
        if not text:
            problems.append(f"{MODEL}/{reasoning}: no usable JSON (empty content, finish_reason={finish or 'unknown'})")
            continue
        try:
            return json.dumps(_json(text), ensure_ascii=False)
        except SystemExit:
            problems.append(f"{MODEL}/{reasoning}: no usable JSON ({text[:200]})")
    raise RuntimeError("planner returned no usable JSON on the pinned lane: " + "; ".join(problems))
