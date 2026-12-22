"""Test render (phase 3): before the seller approves a blueprint, every page and answer key of each plan is planned
with msplan and drawn with the multi-section renderer, then put through the build's own checks:

  - msplan.plan(activity, content, i, brand, salt) for salt 0..3, exactly as packet._plan_ms_pages tries it;
  - multisection.validate (maths, words, theme pictures) and the Chromium layout check (multisection.layout_report)
    on the page AND its key;
  - grade.check_bands / grade.check_limits on the plan with params read off the rendered specs, so the 2nd-grade
    2.MD.C.7 "only reads hours/half hours" clock check runs on the real clock times.

A page that fails is swapped for another rulebook type (same subject first) that keeps the plan valid, up to
OW_TEST_RENDER_SWAPS attempts per plan. A plan that still fails is dropped from "blueprints" (so it cannot be chosen or
auto-built), kept under "dropped" with its reasons, and logged to logs/testrender.jsonl. Each page carries a small
JPEG thumbnail (activity["thumb"], a data URI) that the approval view shows.

OW_TEST_RENDER=0 turns the step off. Never draws or generates pictures; it only uses clipart that exists."""
from __future__ import annotations

import base64
import copy
import io
import json
import os
import re
import tempfile
import time
from pathlib import Path

from . import rulebook as RB

SALTS = 4                      # packet._plan_ms_pages tries 4 seeds per page for Oak & Wonder
THUMB_W = 170


def enabled() -> bool:
    return os.environ.get("OW_TEST_RENDER", "1").strip().lower() not in ("0", "off", "false", "no")


def max_swaps() -> int:
    try:
        return max(0, int(os.environ.get("OW_TEST_RENDER_SWAPS", "4")))
    except ValueError:
        return 4


def log_path() -> Path:
    from .common import ROOT
    d = os.environ.get("OW_TEST_RENDER_LOG_DIR")
    d = Path(d) if d else (ROOT.parent / "logs" if (ROOT.parent / "logs").is_dir() else ROOT / "logs")
    return d / "testrender.jsonl"


def log(event: str, **kw) -> None:
    try:
        p = log_path(); p.parent.mkdir(parents=True, exist_ok=True)
        import datetime
        rec = {"at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "event": event, **kw}
        with p.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:  # noqa: BLE001 - logging never breaks planning
        pass


def context(bp: dict, term: str, grade: str) -> dict:
    """The content.json shape msplan reads (title, slug, grade, term), the way the build hands it over."""
    slug = re.sub(r"[^a-z0-9]+", "-", f"{bp.get('name', '')} {term} {grade}".lower()).strip("-")
    return {"title": f"{bp.get('name', '')} {term}".strip(), "term": term, "slug": slug,
            "grade": [grade], "grades": [grade], "activities": bp.get("activities") or []}


def _thumb(png: Path) -> str:
    from PIL import Image
    im = Image.open(png).convert("RGB")
    im.thumbnail((THUMB_W, int(THUMB_W * 11 / 8.5)))
    buf = io.BytesIO(); im.save(buf, "JPEG", quality=62, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


class Renderer:
    """The real thing: msplan + multisection + Chromium. Tests swap in a fake with the same two methods."""

    def __init__(self, tmp: Path, store=None):
        from . import msplan as MSP, multisection as MS
        from .common import STUDIO
        self.MSP, self.MS, self.brand, self.tmp = MSP, MS, store or STUDIO, tmp
        self.renders = 0

    def page(self, a: dict, ctx: dict, i: int, thumb: bool = True) -> tuple[dict | None, list[str], str]:
        """(spec, problems, thumbnail data URI) for one activity, trying the build's seeds."""
        why: list[str] = []
        # the stored plan's "sections" are block NAMES for the seller; msplan reads "sections" as section overrides
        a = {k: v for k, v in a.items() if k not in ("sections", "thumb")}
        for salt in range(SALTS):
            try:
                spec = self.MSP.plan(a, ctx, i, brand=self.brand, salt=salt)
            except Exception as e:  # noqa: BLE001
                why = [f"no valid multi-section plan ({str(e)[:160]})"]; continue
            if spec is None:
                return None, [f"no skill preset for type '{a.get('type')}'"], ""
            probs = [f"content: {p}" for p in self.MS.validate(spec)]
            for key in (False, True):
                h = self.tmp / f"p{i + 1:02d}-s{salt}{'-key' if key else ''}.html"
                h.write_text(self.MS.render_page(spec, key, 0), encoding="utf-8")
                self.renders += 1
                try:
                    probs += [f"{'key' if key else 'page'} layout: {p}" for p in self.MS.layout_report(h).get("problems") or []]
                except Exception as e:  # noqa: BLE001
                    probs.append(f"layout check could not run: {str(e)[:120]}")
            if probs:
                why = probs; continue
            uri = ""
            if thumb:
                try:
                    from .common import html_to_png, PAGE_W, PAGE_H
                    png = self.tmp / f"p{i + 1:02d}.png"
                    html_to_png(self.MS.render_page(spec, False, 0), png, PAGE_W, PAGE_H)
                    uri = _thumb(png)
                except Exception as e:  # noqa: BLE001 - a missing thumbnail is not a failed page
                    uri = ""; why = [f"thumbnail failed: {str(e)[:80]}"]
            return spec, [], uri
        return None, why, ""


def spec_params(a: dict, spec: dict | None) -> dict:
    """Params the grade checks read, taken from the rendered page (clock items -> minutes)."""
    items = [{"art": a.get("art") or ""}]
    if spec:
        clocks = [it for r in spec.get("rows") or [] for s in r.get("sections") or []
                  if str(s.get("type", "")).startswith("clock") for it in s.get("items") or [] if isinstance(it, dict)]
        if clocks:
            items = [{"hour": it.get("h"), "minute": it.get("m", 0)} for it in clocks]
    return {"items": items}


def grade_problems(bp: dict, specs: dict, term: str, grade: str, pages: int) -> dict[int, list[str]]:
    """{activity index: grade-check messages} from grade.check_bands / check_limits on the rendered plan."""
    from . import blueprints as BPL, grade as GR
    c = BPL._content(bp, term, grade, pages)
    for i, (a, ca) in enumerate(zip(bp.get("activities") or [], c["activities"])):
        ca["params"] = spec_params(a, specs.get(i)) | {k: v for k, v in ca["params"].items() if k != "items"}
    out: dict[int, list[str]] = {}
    for e in GR.check_bands(c) + GR.check_limits(c):
        m = re.search(r"\bp(\d+)\b", e)
        i = int(m.group(1)) - 1 if m else -1
        if "only reads hours/half hours" in e and i not in specs:
            continue                    # no rendered page, so no clock times to judge (the page fails on its own)
        out.setdefault(i if 0 <= i < len(c["activities"]) else -1, []).append(f"grade: {e}")
    return out


def candidates(bp: dict, i: int, term: str, grade: str, tried: set[str]) -> list[str]:
    """Other rulebook types for page i: allowed for the grade and term, not tried here, under the per-type cap,
    same subject first."""
    from . import blueprints as BPL
    band = BPL.band_of(grade)
    acts = bp.get("activities") or []
    old = acts[i].get("type") or ""
    used = [a.get("type") for a in acts]
    mode = BPL._primary_mode(bp, term)
    out = []
    for t in RB.allowed_types(band, term):
        if t in tried or t == old or used.count(t) >= RB.MAX_PER_TYPE:
            continue
        if BPL._off_subject(BPL._probe(t, acts[i].get("art") or ""), mode):
            continue
        out.append(t)
    k = BPL.kind_of(old)
    return sorted(out, key=lambda t: (BPL.kind_of(t) != k, used.count(t)))


def _swap(bp: dict, i: int, t: str, term: str, grade: str, pages: int, before: list[str]) -> dict | None:
    """A copy of bp with page i retyped to t, or None when that breaks a plan check the plan passed."""
    from . import blueprints as BPL
    b2 = copy.deepcopy(bp)
    acts = b2["activities"]
    BPL._fresh(acts[i], t, acts)
    acts[i]["standard"] = acts[i].get("standard") or RB.standard_for(t, BPL.band_of(grade))
    new = [p for p in BPL.validate(b2, term, grade, pages) if p not in set(before)]
    return None if new else b2


def test_plan(bp: dict, term: str, grade: str, pages: int, renderer, swaps: int | None = None) -> dict:
    """Render and check one plan in place. Returns its render record (also stored as bp["render"])."""
    from . import blueprints as BPL
    t0 = time.time()
    swaps = max_swaps() if swaps is None else swaps
    before = BPL.validate(bp, term, grade, pages)      # fresh: the catalogue may have grown since the plan was made
    ctx = context(bp, term, grade)
    specs: dict[int, dict] = {}; thumbs: dict[int, str] = {}; bad: dict[int, list[str]] = {}
    for i, a in enumerate(bp.get("activities") or []):
        spec, probs, uri = renderer.page(a, ctx, i)
        if spec is not None:
            specs[i] = spec; thumbs[i] = uri
        else:
            bad[i] = probs
    for i, msgs in grade_problems(bp, specs, term, grade, pages).items():
        if i >= 0:
            bad.setdefault(i, []).extend(msgs)
            specs.pop(i, None)
        else:
            bad.setdefault(-1, []).extend(msgs)
    done: list[dict] = []
    tried: dict[int, set[str]] = {}
    attempts = 0
    for i in sorted(k for k in bad if k >= 0):
        while i in bad and attempts < swaps:
            tried.setdefault(i, {bp["activities"][i].get("type") or ""})
            nxt = None
            for t in candidates(bp, i, term, grade, tried[i]):
                tried[i].add(t)
                nxt = _swap(bp, i, t, term, grade, pages, before)
                if nxt is not None:
                    break
            if nxt is None:
                break
            attempts += 1
            old = bp["activities"][i].get("type")
            a2 = nxt["activities"][i]
            spec, probs, uri = renderer.page(a2, context(nxt, term, grade), i)
            if spec is not None:
                trial = dict(specs); trial[i] = spec
                g = grade_problems(nxt, trial, term, grade, pages).get(i, [])
                probs = g
            rec = {"page": i + 1, "from": old, "to": a2.get("type"), "why": (bad[i] or [""])[0][:200], "ok": spec is not None and not probs}
            done.append(rec)
            if rec["ok"]:
                bp["activities"] = nxt["activities"]
                specs[i] = spec; thumbs[i] = uri; bad.pop(i)
                bp.setdefault("retyped", []).append(f"page {i + 1} {old} -> {a2.get('type')} (test render: {rec['why'][:120]})")
            else:
                bad[i] = probs or bad[i]
    for i, a in enumerate(bp.get("activities") or []):
        a.pop("thumb", None)
        if thumbs.get(i):
            a["thumb"] = thumbs[i]
        if i in specs:
            a["sections"] = [s["type"] for r in specs[i]["rows"] for s in r["sections"] if "num" in s]
    failed = [f"page {i + 1} ({bp['activities'][i].get('type')}): {'; '.join(m[:160] for m in ms[:2])}" if i >= 0 else
              f"plan: {'; '.join(m[:160] for m in ms[:2])}" for i, ms in sorted(bad.items())]
    if bad:
        bp["types"] = sorted({a.get("type") for a in bp.get("activities") or []})
    else:
        bp["types"] = sorted({a.get("type") for a in bp.get("activities") or []})
        bp["problems"] = BPL.validate(bp, term, grade, pages)
        bp["ok"] = not bp["problems"]
    rec = {"state": "failed" if bad else "passed", "pages": len(bp.get("activities") or []),
           "rendered": len(specs), "swaps": done, "problems": failed, "seconds": round(time.time() - t0, 1)}
    bp["render"] = rec
    return rec


def run(g: dict, renderer=None, store=None) -> dict:
    """Test-render every blueprint in a generate() result, in place. Passing plans keep their order and are re-keyed
    A, B, C; failing ones move to g["dropped"]. Returns the summary stored as g["render"]."""
    t0 = time.time()
    term, grade, pages = g.get("term") or "", g.get("grade") or "K", int(g.get("pages") or 12)
    own_tmp = None
    if renderer is None:
        own_tmp = tempfile.TemporaryDirectory(prefix="testrender-")
        renderer = Renderer(Path(own_tmp.name), store=store)
    try:
        kept, dropped = [], []
        for b in g.get("blueprints") or []:
            try:
                rec = test_plan(b, term, grade, pages, renderer)
            except Exception as e:  # noqa: BLE001 - a crash in one plan drops that plan, not the order
                rec = b["render"] = {"state": "failed", "problems": [f"test render crashed: {str(e)[:200]}"], "swaps": []}
            if rec["state"] == "passed":
                kept.append(b)
            else:
                for a in b.get("activities") or []:
                    a.pop("thumb", None)          # a dropped plan keeps its reasons, not its pictures
                b["dropped_key"] = b.get("key")
                dropped.append(b)
                log("dropped", term=term, grade=grade, pages=pages, plan=b.get("key"), name=b.get("name"),
                    problems=rec.get("problems"), swaps=rec.get("swaps"))
        for i, b in enumerate(kept):
            b["key"] = "ABC"[i]
        g["blueprints"] = kept
        g["dropped"] = dropped
        swaps = sum(len((b.get("render") or {}).get("swaps") or []) for b in kept + dropped)
        summ = {"state": "passed" if kept else "failed", "passed": len(kept), "dropped": len(dropped),
                "swaps": swaps, "renders": getattr(renderer, "renders", None), "seconds": round(time.time() - t0, 1)}
        g["render"] = summ
        log("run", term=term, grade=grade, pages=pages, **summ)
        return summ
    finally:
        if own_tmp is not None:
            try:
                from .common import _close_thread_browser
                _close_thread_browser()
            except Exception:  # noqa: BLE001
                pass
            own_tmp.cleanup()


def contact_sheet(g: dict, out: Path, cols: int = 8) -> Path:
    """One PNG of every kept plan's page thumbnails, a labelled row block per plan (for review outside the UI)."""
    from PIL import Image, ImageDraw
    blocks = []
    for b in g.get("blueprints") or []:
        ims = []
        for a in b.get("activities") or []:
            u = a.get("thumb") or ""
            if u.startswith("data:image"):
                ims.append(Image.open(io.BytesIO(base64.b64decode(u.split(",", 1)[1]))).convert("RGB"))
        if ims:
            blocks.append((f"{b.get('key')} - {b.get('name')} ({len(ims)} pages)", ims))
    tw = THUMB_W; th = int(THUMB_W * 11 / 8.5); pad = 8; head = 26
    h = sum(head + ((len(ims) + cols - 1) // cols) * (th + pad) for _, ims in blocks) + pad
    sheet = Image.new("RGB", (cols * (tw + pad) + pad, max(h, 40)), "white")
    d = ImageDraw.Draw(sheet); y = pad
    for label, ims in blocks:
        d.text((pad, y + 6), label, fill="black"); y += head
        for k, im in enumerate(ims):
            x = pad + (k % cols) * (tw + pad)
            sheet.paste(im, (x, y + (k // cols) * (th + pad)))
        y += ((len(ims) + cols - 1) // cols) * (th + pad)
    out.parent.mkdir(parents=True, exist_ok=True); sheet.save(out)
    return out


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="python -m oakwonder.testrender")
    ap.add_argument("blueprints_json", help="a stored blueprint file (control-center/data/blueprints/<id>.json)")
    ap.add_argument("--sheet", help="write a contact sheet PNG of the kept plans")
    ap.add_argument("--render", action="store_true", help="(re)run the test render on the file's plans first")
    ap.add_argument("--out", help="write the result JSON here (never overwrites the input)")
    a = ap.parse_args(argv)
    g = json.loads(Path(a.blueprints_json).read_text(encoding="utf-8"))
    if a.render:
        print(json.dumps(run(g)))
    if a.out:
        Path(a.out).write_text(json.dumps(g, ensure_ascii=False), encoding="utf-8")
    if a.sheet:
        print(contact_sheet(g, Path(a.sheet)))


if __name__ == "__main__":
    main()
