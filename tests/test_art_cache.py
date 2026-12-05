"""The shared art cache must actually be used, not politely consulted.

january-math-activities-kindergarten-k paid for six pictures (penguin, igloo, hot_cocoa,
winter_hat, scarf, sled) whose exact files already sat in shared/clipart, because the cache
share was throttled to 35% of a plan's objects. Reuse is the default now.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

from oakwonder import art  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def _budget(total, share):
    old = os.environ.get("ART_MAX_CACHE_SHARE")
    try:
        if share is None:
            os.environ.pop("ART_MAX_CACHE_SHARE", None)
        else:
            os.environ["ART_MAX_CACHE_SHARE"] = str(share)
        return art.cache_budget(total)
    finally:
        if old is None:
            os.environ.pop("ART_MAX_CACHE_SHARE", None)
        else:
            os.environ["ART_MAX_CACHE_SHARE"] = old


def test_every_cached_picture_is_reused_by_default():
    assert _budget(9, None) == 9
    assert _budget(40, None) == 40
    assert _budget(3, None) == 3


def test_the_old_throttle_is_still_available_as_a_knob():
    assert _budget(9, 0.35) == 3


def test_a_suffix_describes_the_same_drawing():
    assert "penguin" in art._canonical_candidates("penguin_colorbynum")
    assert "sled" in art._canonical_candidates("sled_lineart")
    assert "winter_hat" in art._canonical_candidates("winter_hat_bw")


def test_shared_clipart_is_found_for_a_plain_name():
    if not art.available_clipart():
        pytest.skip("no shared clipart on this machine")
    name = art.available_clipart()[0]
    hit = art._find_cached_clipart(name)
    assert hit is not None, f"{name} is in shared/clipart/clean but the cache lookup missed it"


def test_art_run_takes_a_fully_cached_plan_without_generating(tmp_path):
    """End to end: a plan of existing names must copy, never call a model."""
    names = art.available_clipart()[:3]
    if len(names) < 3:
        pytest.skip("no shared clipart on this machine")
    plan = tmp_path / "art_plan.json"
    plan.write_text(json.dumps({
        "slug": "cache-proof",
        "items": [{"name": n, "subject": n.replace("_", " "), "kind": "object"} for n in names],
    }))
    env = dict(os.environ, ART_MAX_CACHE_SHARE="1")
    proc = subprocess.run([sys.executable, "-m", "oakwonder.art", str(plan)],
                          cwd=ROOT, env=dict(env, PYTHONPATH=str(ROOT / "tools")),
                          capture_output=True, text=True, timeout=300)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out
    assert f"{len(names)} from the shared cache, 0 to draw" in out, out
    rows = [json.loads(line) for line in (tmp_path / "generation-log.jsonl").read_text().splitlines()]
    assert [r["model"] for r in rows] == ["cache"] * len(names), rows
    for n in names:
        assert (tmp_path / "art" / "clean" / f"{n}.png").is_file()
