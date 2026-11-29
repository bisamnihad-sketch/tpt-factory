"""Dedicated educational planning lane; independent grade/vision QA stays separate."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import tempfile

MODEL = "glm-5.3-flash"
PROVIDER = "opencode-go"
REASONING = "medium"


def ask(prompt: str, model: str | None = None) -> str:
    # Keep the legacy ask(prompt, model=...) interface used by the bounded repair tool.
    if model not in (None, MODEL):
        raise ValueError(f"planning is pinned to {MODEL}, not {model}")
    kit = Path(__file__).resolve().parents[2]
    config = json.loads((kit / "control-center/config.json").read_text())
    binary = os.path.expanduser(config["hermes"]["bin"])
    scratch = Path(os.environ.get("TMPDIR") or Path.home() / ".hermes/cache/scratch")
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="itpt-planning-", dir=scratch) as td:
        source = Path(td) / "prompt.txt"
        source.write_text("Return only the requested JSON. Do not use tools.\n\n" + prompt, encoding="utf-8")
        args = [binary, "chat", "--oneshot", "-Q", "--ignore-user-config", "--ignore-rules",
                "--provider", PROVIDER, "-m", MODEL, "--reasoning", REASONING,
                "--max-turns", "1", "-t", "", "--query-file", str(source)]
        result: subprocess.CompletedProcess | None = None
        for attempt in range(2):  # one bounded retry: glm tail latency sometimes exceeds the cap
            try:
                result = subprocess.run(args, cwd=td, capture_output=True, text=True, timeout=600)
                break
            except subprocess.TimeoutExpired:
                if attempt == 1:
                    raise RuntimeError("planning request timed out twice (2x600s); no fallback model was used")
        assert result is not None  # attempt 2 either returns a result or raises
    if result.returncode:
        raise RuntimeError(f"planning request failed ({MODEL}/{REASONING}): "
                           + (result.stderr or result.stdout)[-1600:])
    # Quiet Hermes still adds session identifiers; parse only its JSON answer.
    from .grade import _json
    try:
        return json.dumps(_json(result.stdout), ensure_ascii=False)
    except SystemExit as exc:
        raise RuntimeError(f"planner {MODEL} did not return valid JSON") from exc
