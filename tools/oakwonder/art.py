"""Generate every picture with the image model (never draw art in code), then clean it.

art plan JSON: {"slug": "...", "items": [{"name": "turkey", "subject": "a smiling turkey with
big tail feathers", "kind": "object"|"scene"}], "scenes": [{"name": "desk1", "template":
"desk_scene_single", "mat": "mint", "props": "..."}]}

  tools/ow art build/<slug>/art_plan.json            # spends credits
  tools/ow art build/<slug>/art_plan.json --dry-run  # prints prompts only
"""
from __future__ import annotations
import argparse, json, os, time, threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from .common import ROOT
from . import lineart

PROMPTS = ROOT / "shared" / "prompts"
WORKERS = 4          # threads waiting on the pacer; raise with ART_CONCURRENCY
ATTEMPTS = 6         # every attempt goes through the pacer, so retries are cheap
# Each Vertex image model gets its own concurrency slot: a second request to the
# SAME model inside its window returns 429 in 0.2 s. Firing a thread pool at one
# model makes the herd worse, because every rejected call then sleeps in
# exponential backoff and collides with the next dispatch. Measured 2026-11-08:
#   4 parallel, one model   -> 1/4 succeeded
#   ~20 s apart, one model  -> 3/5
#   ~40 s apart, one model  -> 5/6
# So dispatch is paced per model, and two models are driven in parallel: the lanes
# do not share a bucket, which roughly doubles throughput at the same wall clock.
# Quality parity was checked side by side on the same prompt (both give clean
# black/wire line art, solid white fill, no grey, no text).
MIN_INTERVAL = float(os.environ.get("ART_MIN_INTERVAL", "22"))
MODELS = [m for m in os.environ.get("ART_MODELS", "gemini-nano-banana-2.1,gemini-3.1-flash-image").split(",") if m]

_PACE_LOCK = threading.Lock()
_PACE_LAST: dict[str, list[float]] = {}
_LANE_TURN = [0]


def _lane() -> str:
    """Round-robin the model lanes. Each lane has its own bucket, so alternating
    keeps both busy instead of queueing everything behind one model."""
    if not MODELS:
        return ""
    with _PACE_LOCK:
        m = MODELS[_LANE_TURN[0] % len(MODELS)]
        _LANE_TURN[0] += 1
    return m


def _pace(model: str, interval: float) -> None:
    """Sleep until this caller may dispatch on `model`. The lock is held across
    the sleep, so threads leave in order, exactly `interval` apart per lane."""
    with _PACE_LOCK:
        last = _PACE_LAST.setdefault(model, [0.0])
        wait = last[0] + interval - time.time()
        if wait > 0:
            time.sleep(wait)
        last[0] = time.time()


def prompt(template: str, **kw) -> str:
    t = (PROMPTS / f"{template}.txt").read_text(encoding="utf-8")
    t = "\n".join(l for l in t.splitlines() if not l.startswith("#")).strip()
    return t.format(**kw)

HAND_TEMPLATES = {"desk_scene_single": "desk_scene_coral_hand_single", "desk_scene_coral_single": "desk_scene_coral_hand_single",
                  "desk_scene_two_sheet": "desk_scene_coral_hand_two", "desk_scene_coral_two": "desk_scene_coral_hand_two"}

def scene_template(sc: dict, brand: dict | None = None) -> tuple[str, bool]:
    """Brand hand:true (the default, Oak & Wonder and sellers) -> every desk scene uses a hand
    template unless the scene itself says "hand": false. Returns (template, hand)."""
    if brand is None:
        try:
            from . import brand_profile as _BP; brand = _BP.active()
        except Exception: brand = {}
    t = sc.get("template", "desk_scene_single")
    want = (brand or {}).get("hand", True) is not False and sc.get("hand", True) is not False and sc.get("hand_side") != "none"
    if want: t = HAND_TEMPLATES.get(t, t)
    return t, "_hand_" in t

def run(plan_path: Path, dry=False, only=None, workers=None):
    P = json.loads(plan_path.read_text(encoding="utf-8")); base = plan_path.parent
    raw, clean = base / "art/raw", base / "art/clean"; jobs = []
    for it in P.get("items", []):
        tpl = "clipart_scene" if it.get("kind") == "scene" else "clipart_object"
        jobs.append((it["name"], prompt(tpl, subject=it["subject"]), "1:1", raw / f"{it['name']}.png", it))
    for sc in P.get("scenes", []):
        tpl_, hand_ = scene_template(sc); sc = dict(sc, template=tpl_, hand=hand_)
        jobs.append((sc["name"], prompt(tpl_, mat={"mint": "mint green", "blue": "pale blue", "lavender": "soft lavender"}.get(sc.get("mat", "mint"), sc.get("mat")), props=sc.get("props", ""), hand_side=sc.get("hand_side", "bottom-right"), pose=sc.get("pose", "holding a yellow pencil in a natural tripod grip, pencil tip touching the paper as if writing")), "4:3" if sc.get("landscape") else "3:4", base / "scenes" / f"{sc['name']}.png", sc))
    if only: jobs = [j for j in jobs if j[0] in only]
    if dry:
        for n, pr, ar, out, it in jobs:
            tag = f" [template {it['template']}, hand={it['hand']}]" if "template" in it else ""
            print(f"--- {n} ({ar}) -> {out}{tag}\n{pr}\n")
        return
    from lib.generate import generate_image, GenerationLog
    log = GenerationLog(P["slug"], root=base)
    lock = threading.Lock()
    # line art lands in a 140-160 px box, so 1K is already ~600 dpi; only the desk scenes
    # (composited into 1600 px marketing) need 2K. Halving the pixels halves the latency.
    def size_for(it, out):
        return P.get("image_size") or ("2K" if out.parent != raw else "1K")

    def one(job):
        n, pr, ar, out, it = job
        if out.exists(): return ("skip", n, "")
        size = size_for(it, out)
        err = ""
        lane = _lane()                   # which model lane this job rides
        for attempt in range(ATTEMPTS):
            _pace(lane, MIN_INTERVAL)    # rate limit per model, not per thread
            try:
                # max_retries=0: the pacer owns retiming. generate_image's own
                # exponential backoff (base 20 s, doubling) is what made a 429
                # cost minutes and collide with the next dispatch.
                generate_image(pr, out, aspect_ratio=ar, image_size=size,
                               model=lane, max_retries=0)
                err = ""
                break
            except Exception as e:                     # noqa: BLE001 - report, never loop
                err = str(e)[:200]
        if err: return ("fail", n, err)
        with lock:
            log.record(n, pr, image_size=size, aspect_ratio=ar)
        if "template" in it:   # what the desk photo really contains, read by marketing + mqa
            out.with_suffix(".meta.json").write_text(json.dumps({"template": it["template"], "hand": it["hand"]}), encoding="utf-8")
        if out.parent == raw:
            from PIL import Image
            k = Image.open(out).width / 2048                      # 2K art: scenes +2 px, objects +4 px (as tuned); scale for 1K
            lineart.clean(out, clean / f"{n}.png", thicken=max(1, round((2 if it.get("kind") == "scene" else 4) * k)))
        return ("ok", n, "")

    w = workers or int(os.environ.get("ART_CONCURRENCY", str(WORKERS)))
    todo = [j for j in jobs if not j[3].exists()]
    print(f"{len(jobs)} job(s), {len(todo)} to generate, {w} in parallel", flush=True)
    with ThreadPoolExecutor(max_workers=max(1, w)) as ex:
        results = list(ex.map(one, jobs))
    failed = [(n, e) for s, n, e in results if s == "fail"]
    for s, n, _ in results: print(("skip (exists)" if s == "skip" else "ok" if s == "ok" else "FAILED"), n)
    if failed:
        for n, e in failed: print(f"\ncould not generate {n}: {e}\nRegenerating the same prompt again will fail the same way. Change the prompt or accept the gap.")
        raise SystemExit(4)

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("plan"); ap.add_argument("--dry-run", action="store_true"); ap.add_argument("--only", nargs="*"); ap.add_argument("--workers", type=int)
    a = ap.parse_args(); run(Path(a.plan), a.dry_run, a.only, a.workers)
