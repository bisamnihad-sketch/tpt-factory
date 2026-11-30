"""Dedicated educational planning lane; independent grade/vision QA stays separate.

The lane is pinned: MODEL/PROVIDER/REASONING are the contract (tests/test_planning_model.py).
A refused call is reported, never hidden by silently switching model. What this module does
retry is unusable output from the same lane: a provider that spends the answer budget on
reasoning tokens returns rc=0 with no JSON at all, so the next attempt asks the same model
for less reasoning before the lane is called dead. One dead term used to be the cost of that.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import tempfile

MODEL = "glm-5.3-flash"
PROVIDER = "opencode-go"
REASONING = "medium"

# same model, same provider, less thinking: only for a truncated or garbled answer.
# Never another model - the pin is the point, and a refused call is not retried at all.
RETRY_REASONING = ("low", "none")


def _args(binary: str, reasoning: str, source: Path) -> list[str]:
    return [binary, "chat", "--oneshot", "-Q", "--ignore-user-config", "--ignore-rules",
            "--provider", PROVIDER, "-m", MODEL, "--reasoning", reasoning,
            "--max-turns", "1", "-t", "", "--query-file", str(source)]


def _why(result: subprocess.CompletedProcess) -> str:
    """The provider's own words, one line, so a failure names its cause."""
    for line in (result.stderr or result.stdout or "").strip().splitlines():
        line = line.strip()
        if line and not line.startswith("Session:"):
            return line[:300]
    return "no output"


def ask(prompt: str, model: str | None = None) -> str:
    # Keep the legacy ask(prompt, model=...) interface used by the bounded repair tool.
    if model not in (None, MODEL):
        raise ValueError(f"planning is pinned to {MODEL}, not {model}")
    kit = Path(__file__).resolve().parents[2]
    config = json.loads((kit / "control-center/config.json").read_text())
    binary = os.path.expanduser(config["hermes"]["bin"])
    scratch = Path(os.environ.get("TMPDIR") or Path.home() / ".hermes/cache/scratch")
    scratch.mkdir(parents=True, exist_ok=True)
    from .grade import _json

    problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="itpt-planning-", dir=scratch) as td:
        source = Path(td) / "prompt.txt"
        source.write_text("Return only the requested JSON. Do not use tools.\n\n" + prompt, encoding="utf-8")
        for reasoning in (REASONING,) + RETRY_REASONING:
            try:
                result = subprocess.run(_args(binary, reasoning, source), cwd=td,
                                        capture_output=True, text=True, timeout=600)
            except subprocess.TimeoutExpired:
                problems.append(f"{MODEL}/{reasoning}: timed out after 600s")
                continue
            if result.returncode:
                # A refused call (quota, 402, auth) is not a bad answer: retrying the same pin
                # cannot fix it, and switching models would hide which lane is actually down.
                raise RuntimeError(f"planning request failed ({MODEL}/{reasoning}): "
                                   + (result.stderr or result.stdout)[-1600:])
            # Quiet Hermes still adds session identifiers; parse only its JSON answer.
            try:
                return json.dumps(_json(result.stdout), ensure_ascii=False)
            except SystemExit:
                problems.append(f"{MODEL}/{reasoning}: no usable JSON ({_why(result)})")
    raise RuntimeError("planner returned no usable JSON on the pinned lane: " + "; ".join(problems))
