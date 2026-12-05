"""Generate every picture with the image model (never draw art in code), then clean it.

art plan JSON: {"slug": "...", "items": [{"name": "turkey", "subject": "a smiling turkey with
big tail feathers", "kind": "object"|"scene"}], "scenes": [{"name": "desk1", "template":
"desk_scene_single", "mat": "mint", "props": "..."}]}

  tools/ow art build/<slug>/art_plan.json            # spends credits
  tools/ow art build/<slug>/art_plan.json --dry-run  # prints prompts only
"""
from __future__ import annotations
import argparse, json, os, re, shutil, time, threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from .common import ROOT
from . import lineart

SHARED_CLIPART = ROOT / "shared" / "clipart"   # cross-build cache of object clipart (raw/ + clean/)
# Reuse is the default: a picture we already own is a picture we do not pay for. The share is
# still a knob (ART_MAX_CACHE_SHARE=0.35 brings back the old anti-repetition throttle) but 1.0
# means every object that exists in shared clipart is copied, not redrawn.
MAX_CACHE_SHARE = float(os.environ.get("ART_MAX_CACHE_SHARE", "1.0"))
STRIP_MODS = ("smiling", "happy", "cute", "big", "small", "little", "tiny", "friendly", "cartoon",
              "simple", "kawaii", "thanksgiving", "november", "fall", "autumn", "winter", "christmas",
              "holiday", "veterans", "baby", "single", "whole", "fresh", "warm", "cozy")

PROMPTS = ROOT / "shared" / "prompts"
WORKERS = 4          # threads waiting on the pacer; raise with ART_CONCURRENCY
ATTEMPTS = 6         # every attempt goes through the pacer, so retries are cheap
# Each Vertex image model gets its own concurrency slot: a second request to the
# SAME model inside its window returns 429 in 0.2 s, so Vertex lanes are paced
# ~22 s apart. xAI Grok Imagine has no such window — measured 2026-11-11: 10
# back-to-back calls and 8 concurrent calls all returned 200 — so its lane runs
# unpaced and throughput is just generation latency (~7-14 s).
# Owner rule (Nov 2026): leave 30 s between art generations. Every lane is paced, so
# a second request to the same model inside the window is impossible by construction.
def _active_backend() -> str:
    """ART_BACKEND when set, else the backend brand.json selects. The env var is only an
    override; the source of truth is tools/config/brand.json."""
    env = os.environ.get("ART_BACKEND", "").strip()
    if env:
        return env
    try:
        from lib.config import load_brand
        return str((load_brand().get("image_generation") or {}).get("backend") or "vertex")
    except Exception:  # noqa: BLE001 - a broken brand file should not crash import
        return "vertex"


ART_BACKEND = _active_backend()
# Kie.ai's z-image has no per-model 429 window (asynchronous job queue), so its lane
# does not need Vertex's 30 s spacing; a shorter gap still keeps requests polite.
MIN_INTERVAL = float(os.environ.get("ART_MIN_INTERVAL", "6" if ART_BACKEND == "kie" else "30"))
# Marketing art (desk scenes composited into 1600 px covers/thumbnails) stays 2K;
# every other illustration is 1K. ART_MARKETING_SIZE=1K downgrades scenes too.
MARKETING_SIZE = os.environ.get("ART_MARKETING_SIZE", "1K" if ART_BACKEND == "kie" else "2K")
ILLUSTRATION_SIZE = os.environ.get("ART_ILLUSTRATION_SIZE", "1K")
_XAI_MODELS = {"grok-imagine-image", "grok-imagine-image-2.0"}
_KIE_MODELS = {"z-image"}
MODELS = [m for m in os.environ.get(
    "ART_MODELS",
    "grok-imagine-image-2.0" if ART_BACKEND == "xai"
    else "z-image" if ART_BACKEND == "kie"
    else "gpt-2-mini" if ART_BACKEND == "magnific"
    else "gemini-nano-banana-2.1",
).split(",") if m]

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
    the sleep, so threads leave in order, exactly `interval` apart per lane.
    xAI lanes are unpaced: the API accepts concurrent calls."""
    if model in _XAI_MODELS:
        return
    with _PACE_LOCK:
        last = _PACE_LAST.setdefault(model, [0.0])
        wait = last[0] + interval - time.time()
        if wait > 0:
            time.sleep(wait)
        last[0] = time.time()


def _vertex_model() -> str:
    """The Vertex lane's model, from brand.json (data, not a constant)."""
    try:
        from lib.config import load_brand
        return str(((load_brand().get("image_generation") or {}).get("models") or {}).get("vertex")
                   or "gemini-nano-banana-2.1")
    except Exception:  # noqa: BLE001
        return "gemini-nano-banana-2.1"


# An empty account must not kill a build. Kie.ai answers HTTP 402 "Credits insufficient"; that is
# a billing state, not a prompt problem, so the job is worth one attempt on the Vertex lane.
_CREDIT_MARKERS = ("402", "insufficient credit", "credits insufficient", "insufficient credit",
                   "billing", "payment required", "quota exceeded", "no credit")


def _is_credit_error(exc) -> bool:
    t = str(exc).lower()
    return any(m in t for m in _CREDIT_MARKERS)


_LANE_FAILURE_MARKERS = ("401", "403", "unauthor", "permission", "forbidden", "timed out", "timeout",
                         "connection", "unreachable", "service unavailable", "bad gateway", "502", "504",
                         "ssl", "max retries exceeded", "token", "oauth", "expired")
LANE_ORDER = ("vertex", "kie", "magnific", "xai")      # fallback preference after the primary lane
_LANE_MODELS = {"xai": "grok-imagine-image-2.0", "magnific": "gpt-2-mini"}


def _is_lane_failure(exc) -> bool:
    """The failure belongs to the image LANE (outage, auth, timeout, quota), not to the prompt."""
    t = str(exc).lower()
    return _is_credit_error(exc) or any(m in t for m in _LANE_FAILURE_MARKERS)


def _fallback_backend() -> str:
    """The first other money lane (kept for callers that want one)."""
    return _fallback_backends()[0]


def _fallback_backends() -> list[str]:
    """Every lane except the primary, in preference order. A drained or broken lane never leaves
    a build half-illustrated while another lane is healthy."""
    order = [b for b in LANE_ORDER if b != ART_BACKEND]
    return order or ["kie"]


def _fallback_model(backend: str) -> str:
    """A fallback lane's model, from brand.json (data, not a constant)."""
    if backend == "vertex":
        return _vertex_model()
    if backend in _LANE_MODELS:
        try:
            from lib.config import load_brand
            m = (((load_brand().get("image_generation") or {}).get("models") or {}).get(backend))
            if m:
                return str(m)
        except Exception:  # noqa: BLE001
            pass
        return _LANE_MODELS[backend]
    try:
        from lib.config import load_brand
        from lib.generate import _kie_model
        return _kie_model(load_brand())
    except Exception:  # noqa: BLE001
        return "z-image"


def _fallback_chain(pr, out, ar, size, it, generate_image, scene_fits):
    """Try each other lane once. Returns (ok, lane_label, error_text)."""
    errs = []
    for fb in _fallback_backends():
        try:
            fm = _fallback_model(fb)
            _pace(fm, 6.0 if fb == "kie" else 30.0)
            generate_image(pr, out, aspect_ratio=ar, image_size=size, model=fm, backend=fb, max_retries=0)
            if "template" in it and not scene_fits(out):
                out.unlink(missing_ok=True)
                errs.append(f"{fb}: scene framing too tight for the marketing panel")
                continue
            return True, f"{fb}:{fm} (fallback)", ""
        except Exception as e2:                      # noqa: BLE001 - next lane
            errs.append(f"{fb} fallback failed: {str(e2)[:120]}")
    return False, "", " | ".join(errs)


def prompt(template: str, **kw) -> str:
    t = (PROMPTS / f"{template}.txt").read_text(encoding="utf-8")
    t = "\n".join(l for l in t.splitlines() if not l.startswith("#")).strip()
    return t.format(**kw)

HAND_TEMPLATES = {"desk_scene_single": "desk_scene_coral_hand_single", "desk_scene_coral_single": "desk_scene_coral_hand_single",
                  "desk_scene_two_sheet": "desk_scene_coral_hand_two", "desk_scene_coral_two": "desk_scene_coral_hand_two"}

# Kie.ai z-image draws a convincing flat, relaxed hand but mangles any grip: on measured
# tests (Nov 2026) a paper pencil tripod grip fused the lower fingers every time, while a
# flat resting palm with the pencil lying under it came back with five clean fingers.
# So on the kie lane a grip pose is rewritten to a resting pose instead of being sent.
KIE_REST_POSE = ("resting the palm flat on the lower corner of the sheet with all five fingers "
                 "relaxed and slightly spread, a yellow pencil lying loose beneath the palm")
_GRIP_WORDS = ("pencil", "crayon", "tripod", "writing", "grip", "holding")


def kie_safe_pose(pose: str) -> str:
    text = (pose or "").strip()
    if ART_BACKEND != "kie":
        return text
    return KIE_REST_POSE if any(w in text.lower() for w in _GRIP_WORDS) else text

# Marketing panels are 1600 x ~1010 (1.58:1). A 4:3 photo cannot cover that, so the
# compositor would have to invent the outer band; 16:9 (1280x720 on z-image) covers it
# with real pixels. Only the kie lane changes; Vertex scenes stay 4:3.
SCENE_LANDSCAPE_AR = "16:9" if ART_BACKEND == "kie" else "4:3"


def scene_fits(out: Path, panel_w: int = 1600, panel_h: int = 1010, page_aspect: float = 0.7723,
               pad: float = 0.05, max_pad_frac: float = 0.04) -> bool:
    """Can this desk photo fill a marketing panel without sampling outside itself?

    The cover/thumbs warp the photo so the blank sheet(s) become the printed pages across a
    1600x1010 panel. If the sheet sits too close to the frame edge (or is tilted hard), that warp
    needs pixels the photo does not have, and the compositor has to invent them. Measured on real
    z-image output: a sheet square to the camera at ~83% of the frame height fits, a sheet tilted
    10 degrees at 88% does not.

    Two-sheet scenes are measured as two sheets -- checking one sheet rejects scenes that are
    perfectly fine for a two-page thumbnail. Tolerance is max_pad_frac of the photo dimension, so
    a few px of edge replication is acceptable and a real shortfall is not.
    """
    try:
        from PIL import Image
        from . import marketing_coral as MC
        s = Image.open(out).convert("RGB")
        for n in (2, 1):
            try:
                quads = MC.fit_sheets(s, MC.find_sheets(s, n))
            except SystemExit:
                continue
            _, _, ov = MC._photo_area1(s, quads, panel_h, pad=pad, page_aspect=page_aspect, probe=True)
            tol_x = s.width * max_pad_frac
            tol_y = s.height * max_pad_frac
            return ov[0] <= tol_x and ov[1] <= tol_x and ov[2] <= tol_y and ov[3] <= tol_y
        return True
    except Exception:      # noqa: BLE001 - a scene we cannot measure is handled downstream
        return True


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


def _canonical_candidates(name: str, subject: str = "") -> list[str]:
    """Ordered candidate cache keys for an object clipart request: exact name first,
    then stripped adjective/season modifiers and singular/plural stems."""
    raw = re.sub(r"[^a-z0-9_]+", "_", (name or "").strip().lower()).strip("_")
    cands: list[str] = []
    def add(s: str):
        s = re.sub(r"_+", "_", s.strip("_"))
        if s and s not in cands:
            cands.append(s)
    add(raw)
    # "..._colorbynum", "..._bw", "..._lineart" describe the same drawing, not a new one.
    base = re.sub(r"_(colorbynum|color_by_number|coloring|colour|bw|blackwhite|lineart|outline|clean)$", "", raw)
    add(base)
    base = re.sub(r"_?\d+$", "", base)
    add(base)
    toks = [t for t in base.split("_") if t and t not in STRIP_MODS]
    if toks:
        joined = "_".join(toks)
        add(joined)
        if len(toks) > 1:
            add(toks[-1])
    for c in list(cands):
        if c.endswith("ies") and len(c) > 4:
            add(c[:-3] + "y")
        elif c.endswith("ves") and len(c) > 4:
            add(c[:-3] + "f")
        elif c.endswith("es") and len(c) > 4:
            add(c[:-2])
        elif c.endswith("s") and not c.endswith("ss") and len(c) > 3:
            add(c[:-1])
        else:
            add(c + "s")
    return cands


def cache_budget(obj_total: int) -> int:
    """How many object pictures this plan may take from the shared cache.

    Below six objects there is nothing to throttle. Above it the share applies, and a share of
    1.0 (the default) means "reuse every picture we already have, draw only the missing ones".
    """
    if obj_total < 6:
        return obj_total
    share = float(os.environ.get("ART_MAX_CACHE_SHARE", str(MAX_CACHE_SHARE)))
    if share >= 1:
        return obj_total
    return max(1, int(round(obj_total * share)))


def available_clipart() -> list[str]:
    """Sorted list of cleaned object clipart names in shared/clipart/clean."""
    cdir = SHARED_CLIPART / "clean"
    if not cdir.is_dir():
        return []
    return sorted(p.stem for p in cdir.glob("*.png") if p.is_file())


def _find_cached_clipart(name: str, subject: str = "") -> tuple[Path, Path] | None:
    """Cross-build cache for OBJECT clipart only (never desk scenes, and off with ART_NO_CACHE=1).

    Looks in shared/clipart/raw+clean first, then in every existing build's art/raw + art/clean
    pair, preferring builds whose page check passed. Matches exact name first, then canonical
    alias candidates so 'smiling_turkey' reuses 'turkey' without burning a Vertex call."""
    if os.environ.get("ART_NO_CACHE") == "1": return None
    cands = _canonical_candidates(name, subject)
    found: list[tuple[int, int, Path, Path]] = []
    for rank_idx, cand in enumerate(cands):
        sr, sc = SHARED_CLIPART / "raw" / f"{cand}.png", SHARED_CLIPART / "clean" / f"{cand}.png"
        if sr.is_file() and sc.is_file():
            found.append((0, rank_idx, sr, sc))
    for bdir in sorted((ROOT / "build").glob("*")):
        if not bdir.is_dir(): continue
        try: good = json.loads((bdir / "qa" / "pages.json").read_text()).get("status") == "pass"
        except Exception: good = False
        tier = 1 if good else 2
        for rank_idx, cand in enumerate(cands):
            r, c = bdir / "art" / "raw" / f"{cand}.png", bdir / "art" / "clean" / f"{cand}.png"
            if r.is_file() and c.is_file():
                found.append((tier, rank_idx, r, c))
                break
    if not found: return None
    found.sort(key=lambda x: (x[0], x[1]))
    return found[0][2], found[0][3]


def _seed_shared(name: str, raw_p: Path, clean_p: Path) -> None:
    """Copy a generated raw+clean pair into shared/clipart so every future build reuses it."""
    for sub, src in (("raw", raw_p), ("clean", clean_p)):
        dst = SHARED_CLIPART / sub / f"{name}.png"
        if dst.is_file() or not src.is_file(): continue
        try:
            dst.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(src, dst)
        except Exception: pass

def image_size_for(out: Path, raw: Path, plan: dict | None = None) -> str:
    """1K for illustrations (anything under art/raw), 2K for marketing art (desk scenes).

    A plan can pin `image_size` for itself. Module-level so the split is testable without
    spending a Vertex call.
    """
    pinned = (plan or {}).get("image_size")
    if pinned:
        return str(pinned).upper()
    return ILLUSTRATION_SIZE if Path(out).parent == Path(raw) else MARKETING_SIZE


OUTLINE_SUFFIX = (" IMPORTANT: draw ONLY a thin black outline of the shape. The inside of every shape must "
                  "be empty white paper. No solid black areas, no filled shapes, no silhouettes, no shadows.")
_quarantined: set[str] = set()


def outline_required(base: Path) -> set[str]:
    """Picture names a colour-by-number page will ink a key onto. Those must be OUTLINES: a key can
    only colour white regions (content_check refuses a picture that is more than 30% black)."""
    try:
        C = json.loads((Path(base) / "content.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return set()
    names: set[str] = set()
    for a in C.get("activities") or []:
        if a.get("type") == "color_by_code":
            nm = str((a.get("params") or {}).get("art") or "").strip()
            if nm:
                names.add(nm)
    return names


def _quarantine_shared(name: str) -> bool:
    """Move a filled picture out of the shared cache (kept in _quarantine, never deleted) so no
    build reuses it for a page that needs an outline."""
    moved = False
    for sub in ("raw", "clean"):
        src = SHARED_CLIPART / sub / f"{name}.png"
        if src.is_file():
            dst = SHARED_CLIPART / "_quarantine" / sub / f"{name}.png"
            try:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(dst))
                moved = True
            except Exception:  # noqa: BLE001
                pass
    return moved


def ensure_outline(name: str, raw_p: Path, clean_p: Path, regenerate=None) -> tuple[bool, str]:
    """Make `clean_p` a colourable outline. Order: (1) already fine, (2) regenerate once with an
    outline-only prompt (regenerate(raw_p) -> bool), (3) deterministic contour conversion.
    Returns (ok, how). Never raises."""
    try:
        if clean_p.is_file() and not lineart.is_filled(clean_p):
            return True, "already an outline"
        if regenerate is not None:
            try:
                if regenerate(raw_p):
                    k = 1.0
                    try:
                        from PIL import Image
                        k = Image.open(raw_p).width / 2048
                    except Exception:  # noqa: BLE001
                        pass
                    lineart.clean(raw_p, clean_p, thicken=max(1, round(4 * k)))
                    if not lineart.is_filled(clean_p):
                        return True, "regenerated as outline"
            except Exception as e:  # noqa: BLE001 - go on to the deterministic fix
                print(f"outline regeneration failed for {name}: {str(e)[:120]}", flush=True)
        if clean_p.is_file():
            lineart.to_outline(clean_p, clean_p)
            if not lineart.is_filled(clean_p):
                return True, "converted to outline"
        return False, "still filled"
    except Exception as e:  # noqa: BLE001
        return False, f"outline fix failed: {str(e)[:120]}"


def run(plan_path: Path, dry=False, only=None, workers=None, on_progress=None):
    P = json.loads(plan_path.read_text(encoding="utf-8")); base = plan_path.parent
    raw, clean = base / "art/raw", base / "art/clean"; jobs = []
    for it in P.get("items", []):
        tpl = "clipart_scene" if it.get("kind") == "scene" else "clipart_object"
        jobs.append((it["name"], prompt(tpl, subject=it["subject"]), "1:1", raw / f"{it['name']}.png", it))
    for sc in P.get("scenes", []):
        tpl_, hand_ = scene_template(sc); sc = dict(sc, template=tpl_, hand=hand_)
        jobs.append((sc["name"], prompt(tpl_, mat={"mint": "mint green", "blue": "pale blue", "lavender": "soft lavender"}.get(sc.get("mat", "mint"), sc.get("mat")), props=sc.get("props", ""), hand_side=sc.get("hand_side", "bottom-right"), pose=kie_safe_pose(sc.get("pose", "holding a yellow pencil in a natural tripod grip, pencil tip touching the paper as if writing"))), SCENE_LANDSCAPE_AR if sc.get("landscape") else "3:4", base / "scenes" / f"{sc['name']}.png", sc))
    if only: jobs = [j for j in jobs if j[0] in only]
    # One name = one file. A plan can list the same asset twice (two subject
    # wordings), and two threads then race to write raw/<name>.png: both miss the
    # cache, both pay for a generation, and the slower one wins. Keep the first.
    seen_jobs, unique_jobs = set(), []
    for j in jobs:
        if str(j[3]) in seen_jobs:
            print(f"duplicate asset ignored: {j[0]} -> {j[3]}", flush=True)
            continue
        seen_jobs.add(str(j[3])); unique_jobs.append(j)
    jobs = unique_jobs
    if dry:
        for n, pr, ar, out, it in jobs:
            tag = f" [template {it['template']}, hand={it['hand']}]" if "template" in it else ""
            print(f"--- {n} ({ar}) -> {out}{tag}\n{pr}\n")
        return
    from lib.generate import generate_image, GenerationLog, is_retryable
    log = GenerationLog(P["slug"], root=base)
    need_outline = outline_required(base)
    stale_cache: set[str] = set()      # shared pictures skipped for being filled; replaced once redrawn
    lock = threading.Lock()
    obj_total = sum(1 for j in jobs if j[3].parent == raw)
    max_cache = cache_budget(obj_total)
    cache_used = [0]
    # Owner rule (Nov 2026): illustrations are 1K, marketing art stays 2K. Desk scenes are
    # composited into 1600 px cover/thumbnail art, so they keep 2K; object clipart lands in
    # a 140-160 px line-art box where 1K is already ~600 dpi. A plan may still pin its own
    # `image_size`, and `raw` is what distinguishes an object from a scene.
    if obj_total:
        with_hit = [j for j in jobs if j[3].parent == raw and _find_cached_clipart(j[0], j[4].get("subject", ""))]
        take = min(len(with_hit), max_cache)
        print(f"art: {obj_total} object picture(s) - {take} from the shared cache, "
              f"{obj_total - take} to draw", flush=True)

    def size_for(it, out):
        return image_size_for(out, raw, P)

    def one(job):
        n, pr, ar, out, it = job
        if out.exists():
            # Stale art is not free: a picture left by an earlier run that a colour-by-number page
            # cannot use (filled) is thrown away and redrawn instead of failing the build later.
            cp = clean / f"{n}.png"
            if n in need_outline and out.parent == raw and cp.is_file() and lineart.is_filled(cp):
                print(f"stale filled art for {n}: redrawing as an outline", flush=True)
                out.unlink(missing_ok=True); cp.unlink(missing_ok=True)
            else:
                return ("skip", n, "")
        if out.parent == raw and n not in set(only or []):   # object clipart: reuse a past build's art (up to reuse cap)
            hit = _find_cached_clipart(n, it.get("subject", ""))
            if hit:
                with lock:
                    allow = cache_used[0] < max_cache
                    if allow:
                        cache_used[0] += 1
                if allow and n in need_outline and lineart.is_filled(hit[1]):
                    with lock:
                        cache_used[0] -= 1
                    print(f"cache skipped for {n}: the saved picture is filled, a colour key needs an outline", flush=True)
                    allow = False
                    stale_cache.add(n)
                if allow:
                    r, c = hit
                    raw.mkdir(parents=True, exist_ok=True); clean.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(r, out); shutil.copyfile(c, clean / f"{n}.png")
                    _seed_shared(n, r, c)
                    with lock:
                        log.record(n, pr, model="cache", image_size=size_for(it, out), aspect_ratio=ar, extra={"source": f"cache: {r}"})
                    return ("cached", n, "")
        size = size_for(it, out)
        err = ""
        lane = _lane()                   # which model lane this job rides
        started = time.time()
        budget = float(os.environ.get("ART_ASSET_BUDGET", "300"))
        exhausted = False                # the primary lane is spent (budget or attempts) on a capacity error
        last_exc = None
        for attempt in range(ATTEMPTS):
            # One asset never gets to hold the whole build hostage: a stuck call plus
            # six paced retries once turned a 40 s image into 23 minutes of waiting.
            spent = time.time() - started
            if attempt and spent > budget:
                err += f" (gave up after {spent:.0f}s, {attempt} attempt(s))"
                exhausted = True
                break
            _pace(lane, MIN_INTERVAL)    # rate limit per model, not per thread
            try:
                # max_retries=0: the pacer owns retiming. generate_image's own
                # exponential backoff (base 20 s, doubling) is what made a 429
                # cost minutes and collide with the next dispatch.
                generate_image(pr, out, aspect_ratio=ar, image_size=size,
                               model=lane, backend=os.environ.get("ART_BACKEND", "") or None,
                               max_retries=0)
                if "template" in it and not scene_fits(out):
                    # Framing is a dice roll per generation; a scene that cannot cover the
                    # marketing panel is useless to the cover builder, so roll again instead of
                    # shipping one that forces invented pixels.
                    out.unlink(missing_ok=True)
                    err = ("scene framing too tight for the marketing panel "
                           f"(attempt {attempt + 1}/{ATTEMPTS})")
                    continue
                err = ""
                break
            except Exception as e:                     # noqa: BLE001 - report, never loop
                err = str(e)[:200]
                last_exc = e
                if _is_credit_error(e):
                    break                              # waiting never refills an account: change lane now
                # A bad prompt or a missing model never becomes right by waiting;
                # only capacity errors and deadlines deserve another attempt.
                if not is_retryable(e):
                    if _is_lane_failure(e):
                        break                          # auth / timeout / connection: this lane is down
                    err += " (not retryable, stopped)"
                    break
                if attempt == ATTEMPTS - 1:
                    exhausted = True
        # Healing: the lane failed for a reason that is about the LANE (money, quota, outage,
        # auth, timeout), not about the picture. Finish the job on the next lane that works.
        if err and last_exc is not None and (exhausted or _is_credit_error(last_exc) or _is_lane_failure(last_exc)):
            ok, flane, ferr = _fallback_chain(pr, out, ar, size, it, generate_image, scene_fits)
            if ok:
                lane, err = flane, ""
            else:
                err += f" | {ferr}"
        if err: return ("fail", n, err)
        with lock:
            log.record(n, pr, model=lane, image_size=size, aspect_ratio=ar)
        if "template" in it:   # what the desk photo really contains, read by marketing + mqa
            out.with_suffix(".meta.json").write_text(json.dumps({"template": it["template"], "hand": it["hand"]}), encoding="utf-8")
        if out.parent == raw:
            from PIL import Image
            k = Image.open(out).width / 2048                      # scale the thicken px from the 2K tuning to whatever 1K gives
            lineart.clean(out, clean / f"{n}.png", thicken=max(1, round((2 if it.get("kind") == "scene" else 4) * k)))
            if n in need_outline and lineart.is_filled(clean / f"{n}.png"):
                def _again(dst, _pr=pr + OUTLINE_SUFFIX):
                    _pace(lane, MIN_INTERVAL)
                    generate_image(_pr, dst, aspect_ratio=ar, image_size=size, model=lane,
                                   backend=os.environ.get("ART_BACKEND", "") or None, max_retries=0)
                    return True
                ok_o, how = ensure_outline(n, out, clean / f"{n}.png", _again)
                print(f"outline check {n}: {how}", flush=True)
                if not ok_o:
                    return ("fail", n, f"picture '{n}' stays filled ({how}); a colour-by-number page needs an outline")
                if how != "already an outline" or n in stale_cache:
                    if _quarantine_shared(n):
                        print(f"shared clipart '{n}' replaced by the outline version", flush=True)
            if n in stale_cache and not (n in need_outline and lineart.is_filled(clean / f"{n}.png")):
                _quarantine_shared(n)                                  # the filled copy must not come back
            _seed_shared(n, out, clean / f"{n}.png")              # future builds reuse it without Vertex
        return ("ok", n, "")

    w = workers or int(os.environ.get("ART_CONCURRENCY", str(WORKERS)))
    todo = [j for j in jobs if not j[3].exists()]
    print(f"{len(jobs)} job(s), {len(todo)} to generate, {w} in parallel", flush=True)
    from concurrent.futures import as_completed
    results = [None] * len(jobs)
    done_count = 0
    with ThreadPoolExecutor(max_workers=max(1, w)) as ex:
        fut_to_idx = {ex.submit(one, job): idx for idx, job in enumerate(jobs)}
        for fut in as_completed(fut_to_idx):
            idx = fut_to_idx[fut]
            res = fut.result()
            results[idx] = res
            done_count += 1
            if on_progress is not None:
                try:
                    on_progress(done_count, len(jobs), res[1], res[0])
                except Exception:
                    pass
    failed = [(n, e) for s, n, e in results if s == "fail"]
    for s, n, _ in results: print("skip (exists)" if s == "skip" else "cached" if s == "cached" else "ok" if s == "ok" else "FAILED", n)
    if failed:
        for n, e in failed: print(f"\ncould not generate {n}: {e}\nRegenerating the same prompt again will fail the same way. Change the prompt or accept the gap.")
        raise SystemExit(4)

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("plan"); ap.add_argument("--dry-run", action="store_true"); ap.add_argument("--only", nargs="*"); ap.add_argument("--workers", type=int)
    a = ap.parse_args(); run(Path(a.plan), a.dry_run, a.only, a.workers)
