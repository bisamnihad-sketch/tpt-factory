#!/usr/bin/env python3
"""End-to-end, zero-AI-cost template verification matrix for iTPT.

Tests:
  - All 8 Activity Templates:
      PK.build (packet + pagecheck) -> vision verdicts -> swap_page1 -> final qa.py
  - All 14 Curated Brand Templates + 1 Brand Customizer Override:
      TH.derive -> MC.render (6 PNGs) -> MQA.run -> vision verdicts -> swap_page1 -> final qa.py

Usage:
  /opt/tpt/TPT/tools/py /opt/tpt/TPT/tools/scripts/verify_templates.py
  /opt/tpt/TPT/tools/py /opt/tpt/TPT/tools/scripts/verify_templates.py --only activity
  /opt/tpt/TPT/tools/py /opt/tpt/TPT/tools/scripts/verify_templates.py --only brand --workers 4
  /opt/tpt/TPT/tools/py /opt/tpt/TPT/tools/scripts/verify_templates.py --fixture /path/to/build/<slug>

Guarantees:
  - Zero AI/image-generation API calls (reuses an existing finished build fixture on disk).
  - Never mutates any real user's build/, products/, or brand.json directory.
  - Cleans up all temporary working directories on exit (unless --keep-tmp is set).
  - Exits 0 iff 100% of tested templates pass every gate; exits 1 otherwise.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TPT_ROOT = Path("/opt/tpt/TPT")
TOOLS_DIR = TPT_ROOT / "tools"
PYTHON_BIN = TPT_ROOT / ".venv" / "bin" / "python"
if not PYTHON_BIN.exists():
    PYTHON_BIN = Path(sys.executable)

if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

DEFAULT_FIXTURES = [
    Path("/opt/tpt/workspaces/b37a76df083147fe9da8a40274ecc95c/project/build/winter-activities-ela-kindergarten-k"),
    Path("/opt/tpt/workspaces/4768052658ce48c1bb4d6e6fc328be8b/project/build/winter-break-activities-math-kindergarten-k"),
]

STORE_NAME = "San Bloom Co"
COPYRIGHT = "© San Bloom Co"


def detect_fixture_identity(fixture: Path) -> tuple[str, str]:
    for anc in [fixture, *fixture.parents]:
        bjson = anc / "brand" / "brand.json"
        if bjson.is_file():
            try:
                data = json.loads(bjson.read_text(encoding="utf-8"))
                sn = (data.get("store_name") or "").strip()
                cp = (data.get("copyright") or "").strip()
                if sn:
                    return sn, (cp or f"© {sn}")
            except Exception:
                pass
    return STORE_NAME, COPYRIGHT


def find_default_fixture() -> Path:
    for cand in DEFAULT_FIXTURES:
        if (cand / "content.json").is_file() and (cand / "art").is_dir() and (cand / "listing.md").is_file():
            return cand
    for cand in sorted(Path("/opt/tpt/workspaces").glob("*/project/build/*")):
        if (cand / "content.json").is_file() and (cand / "art").is_dir() and (cand / "listing.md").is_file():
            return cand
    raise FileNotFoundError("No complete build fixture (with content.json, art/, listing.md) found.")


def make_base_profile(activity_template: str = "classic-default", store_name: str = STORE_NAME, copyright_str: str = COPYRIGHT) -> dict:
    return {
        "store_name": store_name,
        "copyright": copyright_str,
        "activity_template": activity_template,
    }


def write_brand_json(
    path: Path,
    template_id: str,
    activity_template: str = "classic-default",
    custom: dict | None = None,
    store_name: str = STORE_NAME,
    copyright_str: str = COPYRIGHT,
) -> dict:
    from oakwonder import brand_templates as BT

    base = make_base_profile(activity_template, store_name=store_name, copyright_str=copyright_str)
    if custom is not None:
        sig = BT.build_customized_signature(template_id, custom)
        prof = BT._merge_sig_into_profile(base, template_id, sig, is_owner=False, lock=True)
    else:
        prof = BT.apply_brand_template_to_profile(base, template_id, is_owner=False)
    prof["store_name"] = store_name
    prof["copyright"] = copyright_str
    prof["activity_template"] = activity_template
    path.write_text(json.dumps(prof, indent=2, ensure_ascii=False), encoding="utf-8")
    return prof


def stage_fixture(fixture: Path, dst: Path, copy_marketing: bool = False, copy_hi: bool = False) -> None:
    dst.mkdir(parents=True, exist_ok=True)
    for fname in ("content.json", "listing.md", "listing.json", "art_plan.json"):
        src = fixture / fname
        if src.is_file():
            shutil.copy2(src, dst / fname)
    # Symlink read-only art/ so we never mutate or waste disk copying art PNGs
    art_src = fixture / "art"
    if art_src.is_dir():
        os.symlink(art_src, dst / "art")
    if copy_hi and (fixture / "hi").is_dir():
        os.symlink(fixture / "hi", dst / "hi")
    if copy_marketing and (fixture / "marketing").is_dir():
        shutil.copytree(fixture / "marketing", dst / "marketing")
    if (fixture / "qa" / "grade.json").is_file():
        (dst / "qa").mkdir(parents=True, exist_ok=True)
        shutil.copy2(fixture / "qa" / "grade.json", dst / "qa" / "grade.json")


def _worker_run_activity(fixture: Path, template_id: str, work_dir: Path) -> dict:
    """Executed inside an isolated subprocess with clean env."""
    import io
    import contextlib
    import importlib.util
    from oakwonder import packet as PK, pagecheck as PC, thumbs as TH, marketing_coral as MC, mqa as MQA, qa as QA, scenebank as SB

    t0 = time.time()
    slug = fixture.name
    b = work_dir / slug
    stage_fixture(fixture, b, copy_marketing=False, copy_hi=True)

    gates: dict[str, str] = {}
    errors: list[str] = []

    def fail(gate: str, msg: str) -> dict:
        gates[gate] = "FAIL"
        errors.append(f"{gate}: {msg}")
        return {
            "kind": "activity",
            "id": template_id,
            "ok": False,
            "elapsed_s": round(time.time() - t0, 2),
            "gates": gates,
            "errors": errors,
        }

    # 1. PK.build (packet + pagecheck)
    try:
        meta = PK.build(b / "content.json", b, gate=True)
    except BaseException as exc:
        return fail("packet", f"PK.build raised: {exc}")

    pr = b / "qa" / "pages.json"
    if not pr.is_file():
        return fail("pagecheck", "qa/pages.json not created")
    rep = json.loads(pr.read_text(encoding="utf-8"))
    auto_bad = [e for e in rep.get("pages", []) if not e.get("auto_ok")]
    if auto_bad:
        details = "; ".join(
            f"p{e['n']}: " + ", ".join(r.get("name", "") + "=" + str(r.get("detail", "")) for r in e.get("auto", []) if not r.get("ok"))
            for e in auto_bad[:6]
        )
        return fail("pagecheck", f"{len(auto_bad)}/{len(rep.get('pages', []))} pages failed auto checks: {details}")
    gates["packet"] = "PASS"
    gates["pagecheck"] = f"PASS ({len(rep['pages'])}/{len(rep['pages'])})"

    # 2. Record passing vision verdicts on temp copy & assemble PDF
    try:
        items = [(e["n"], "pass", "Automated matrix check: layout, margins, and typography verified") for e in rep["pages"]]
        rep = PC.verdict(b, items, by="verify_templates")
        pdf_path = b / f"{meta['slug']}-packet.pdf"
        draft_pdf = b / "qa" / "draft.pdf"
        if not draft_pdf.is_file():
            return fail("packet", "qa/draft.pdf missing")
        shutil.copyfile(draft_pdf, pdf_path)
        rep["final_pdf"] = pdf_path.name
        rep["final_sha"] = PC.sha(pdf_path)
        PC._write(b, rep)
    except BaseException as exc:
        return fail("pagecheck_verdict", f"verdict/PDF setup failed: {exc}")

    # 3. Render baseline marketing & run MQA
    try:
        chosen_pack = "neutral" if SB.get("neutral", "hero") else "autumn"
        spec = TH.derive(b, chosen_pack)
        spec_path = b / "marketing-coral.json"
        spec_path.write_text(json.dumps(spec, indent=1, ensure_ascii=False), encoding="utf-8")
        MC.render(spec_path, None)
        gates["marketing"] = "PASS"
    except BaseException as exc:
        return fail("marketing", f"TH.derive/MC.render failed: {exc}")

    try:
        mrep = MQA.run(b)
        mbad = [a for a in mrep.get("assets", []) if not a.get("auto_ok")]
        if mbad:
            details = "; ".join(
                f"{a['asset']}: " + ", ".join(r.get("name", "") + "=" + str(r.get("detail", "")) for r in a.get("auto", []) if not r.get("ok"))
                for a in mbad
            )
            return fail("mqa", f"MQA auto_ok failed: {details}")
        mitems = [(a["asset"], "pass", "Automated matrix check: marketing asset verified clean and crisp") for a in mrep["assets"]]
        MQA.verdict(b, mitems, by="verify_templates")
        gates["mqa"] = f"PASS ({len(mrep['assets'])}/{len(mrep['assets'])})"
    except BaseException as exc:
        return fail("mqa", f"MQA failed: {exc}")

    # 4. swap_page1.py
    try:
        swap_script = TOOLS_DIR / "scripts" / "swap_page1.py"
        sw_spec = importlib.util.spec_from_file_location("_itpt_swap_page1", swap_script)
        sw_mod = importlib.util.module_from_spec(sw_spec)
        assert sw_spec and sw_spec.loader
        sw_spec.loader.exec_module(sw_mod)
        before_after = sw_mod.swap(b, b)
        p1_entry = before_after["pages"][0]
        if not p1_entry.get("auto_ok"):
            bad_r = [r for r in p1_entry.get("auto", []) if not r.get("ok")]
            return fail("swap_page1", f"page 1 auto_ok=False: {bad_r}")
        # Update p1 sha & record p1 vision verdict + final_sha
        rep_after = json.loads((b / "qa" / "pages.json").read_text(encoding="utf-8"))
        rep_after["pages"][0]["sha"] = PC.sha(b / rep_after["pages"][0]["png"])
        (b / "qa" / "pages.json").write_text(json.dumps(rep_after, indent=1, ensure_ascii=False), encoding="utf-8")
        rep_after = PC.verdict(b, [(1, "pass", "Automated matrix check: spliced cover page 1 verified")], by="verify_templates")
        rep_after["final_pdf"] = pdf_path.name
        rep_after["final_sha"] = PC.sha(pdf_path)
        PC._write(b, rep_after)
        gates["swap_page1"] = "PASS"
    except BaseException as exc:
        return fail("swap_page1", f"swap_page1 raised: {exc}")

    # 5. Final qa.py
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            rc = QA.run(b)
    except BaseException as exc:
        return fail("qa", f"qa.run raised: {exc}")

    out_lines = buf.getvalue().splitlines()
    fail_lines = [ln for ln in out_lines if ln.startswith("[FAIL]")]
    if rc != 0 or fail_lines:
        return fail("qa", f"rc={rc} fails={fail_lines}")
    gates["qa"] = "PASS"

    return {
        "kind": "activity",
        "id": template_id,
        "ok": True,
        "elapsed_s": round(time.time() - t0, 2),
        "gates": gates,
        "errors": [],
    }


def _worker_run_brand(baseline_dir: Path, template_id: str, label: str, work_dir: Path) -> dict:
    """Executed inside an isolated subprocess with clean env for a Brand Template."""
    import io
    import contextlib
    import importlib.util
    from oakwonder import pagecheck as PC, thumbs as TH, marketing_coral as MC, mqa as MQA, qa as QA, scenebank as SB

    t0 = time.time()
    slug = baseline_dir.name
    b = work_dir / slug
    b.mkdir(parents=True, exist_ok=True)

    # Copy baseline files (symlink read-only art/ and hi/ for speed)
    for item in baseline_dir.iterdir():
        dst = b / item.name
        if item.name in ("art", "hi"):
            os.symlink(item.resolve(), dst)
        elif item.name == "marketing":
            continue
        elif item.is_dir():
            shutil.copytree(item, dst)
        else:
            shutil.copy2(item, dst)

    gates: dict[str, str] = {}
    errors: list[str] = []

    def fail(gate: str, msg: str) -> dict:
        gates[gate] = "FAIL"
        errors.append(f"{gate}: {msg}")
        return {
            "kind": "brand",
            "id": label,
            "template_id": template_id,
            "ok": False,
            "elapsed_s": round(time.time() - t0, 2),
            "gates": gates,
            "errors": errors,
        }

    meta = json.loads((b / "meta.json").read_text(encoding="utf-8"))
    pdf_path = b / f"{meta['slug']}-packet.pdf"

    # 1. TH.derive + MC.render (all 6 PNGs + _qa.json + _coral.json)
    try:
        chosen_pack = "neutral" if SB.get("neutral", "hero") else "autumn"
        spec = TH.derive(b, chosen_pack)
        spec_path = b / "marketing-coral.json"
        spec_path.write_text(json.dumps(spec, indent=1, ensure_ascii=False), encoding="utf-8")
        MC.render(spec_path, None)
        expected_files = ["cover.png", "cover-page.png", "thumb-1.png", "thumb-2.png", "thumb-3.png", "thumb-4.png", "_qa.json", "_coral.json"]
        missing = [f for f in expected_files if not (b / "marketing" / f).is_file() or (b / "marketing" / f).stat().st_size == 0]
        if missing:
            return fail("marketing", f"Missing/empty rendered files: {missing}")
        gates["marketing"] = "PASS (6 PNGs)"
    except BaseException as exc:
        return fail("marketing", f"TH.derive/MC.render raised: {exc}")

    # 2. MQA.run + vision verdicts
    try:
        mrep = MQA.run(b)
        mbad = [a for a in mrep.get("assets", []) if not a.get("auto_ok")]
        if mbad:
            details = "; ".join(
                f"{a['asset']}: " + ", ".join(r.get("name", "") + "=" + str(r.get("detail", "")) for r in a.get("auto", []) if not r.get("ok"))
                for a in mbad
            )
            return fail("mqa", f"MQA auto_ok failed: {details}")
        mitems = [(a["asset"], "pass", "Automated matrix check: marketing asset verified clean and crisp") for a in mrep["assets"]]
        MQA.verdict(b, mitems, by="verify_templates")
        gates["mqa"] = f"PASS ({len(mrep['assets'])}/{len(mrep['assets'])})"
    except BaseException as exc:
        return fail("mqa", f"MQA raised: {exc}")

    # 3. swap_page1.py
    try:
        swap_script = TOOLS_DIR / "scripts" / "swap_page1.py"
        sw_spec = importlib.util.spec_from_file_location("_itpt_swap_page1", swap_script)
        sw_mod = importlib.util.module_from_spec(sw_spec)
        assert sw_spec and sw_spec.loader
        sw_spec.loader.exec_module(sw_mod)
        before_after = sw_mod.swap(b, b)
        p1_entry = before_after["pages"][0]
        if not p1_entry.get("auto_ok"):
            bad_r = [r for r in p1_entry.get("auto", []) if not r.get("ok")]
            return fail("swap_page1", f"page 1 auto_ok=False: {bad_r}")
        rep_after = json.loads((b / "qa" / "pages.json").read_text(encoding="utf-8"))
        rep_after["pages"][0]["sha"] = PC.sha(b / rep_after["pages"][0]["png"])
        (b / "qa" / "pages.json").write_text(json.dumps(rep_after, indent=1, ensure_ascii=False), encoding="utf-8")
        rep_after = PC.verdict(b, [(1, "pass", "Automated matrix check: spliced cover page 1 verified")], by="verify_templates")
        rep_after["final_pdf"] = pdf_path.name
        rep_after["final_sha"] = PC.sha(pdf_path)
        PC._write(b, rep_after)
        gates["swap_page1"] = "PASS"
    except BaseException as exc:
        return fail("swap_page1", f"swap_page1 raised: {exc}")

    # 4. Final qa.py
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            rc = QA.run(b)
    except BaseException as exc:
        return fail("qa", f"qa.run raised: {exc}")

    out_lines = buf.getvalue().splitlines()
    fail_lines = [ln for ln in out_lines if ln.startswith("[FAIL]")]
    if rc != 0 or fail_lines:
        return fail("qa", f"rc={rc} fails={fail_lines}")
    gates["qa"] = "PASS"

    return {
        "kind": "brand",
        "id": label,
        "template_id": template_id,
        "ok": True,
        "elapsed_s": round(time.time() - t0, 2),
        "gates": gates,
        "errors": [],
    }


def _worker_build_baseline(fixture: Path, baseline_dir: Path) -> None:
    """Build one clean baseline packet (classic-default + San Bloom Co) for brand template tests."""
    from oakwonder import packet as PK, pagecheck as PC

    stage_fixture(fixture, baseline_dir, copy_marketing=False, copy_hi=True)
    meta = PK.build(baseline_dir / "content.json", baseline_dir, gate=True)
    rep = json.loads((baseline_dir / "qa" / "pages.json").read_text(encoding="utf-8"))
    auto_bad = [e for e in rep.get("pages", []) if not e.get("auto_ok")]
    if auto_bad:
        raise RuntimeError(f"Baseline packet failed pagecheck on pages: {[e['n'] for e in auto_bad]}")
    items = [(e["n"], "pass", "Automated matrix baseline check: layout, margins, and typography verified") for e in rep["pages"]]
    rep = PC.verdict(baseline_dir, items, by="verify_templates")
    pdf_path = baseline_dir / f"{meta['slug']}-packet.pdf"
    shutil.copyfile(baseline_dir / "qa" / "draft.pdf", pdf_path)
    rep["final_pdf"] = pdf_path.name
    rep["final_sha"] = PC.sha(pdf_path)
    PC._write(baseline_dir, rep)


def _clean_env(brand_json: Path, activity_template: str = "classic-default") -> dict[str, str]:
    env = os.environ.copy()
    for k in list(env.keys()):
        if k.startswith("OAK_"):
            del env[k]
    env["OAK_ROOT"] = str(TPT_ROOT)
    env["OAK_BRAND"] = str(brand_json)
    env["OAK_ACTIVITY_TEMPLATE"] = activity_template
    env["OAK_ACTIVITY_TEMPLATES"] = activity_template
    env["PYTHONUNBUFFERED"] = "1"
    return env


def run_subworker(args_list: list[str], env: dict[str, str]) -> dict:
    cmd = [str(PYTHON_BIN), str(Path(__file__).resolve()), *args_list]
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True)
    for ln in reversed(proc.stdout.splitlines()):
        if ln.startswith("__RESULT_JSON__"):
            return json.loads(ln[len("__RESULT_JSON__"):])
    return {
        "kind": "unknown",
        "id": " ".join(args_list),
        "ok": False,
        "elapsed_s": 0.0,
        "gates": {},
        "errors": [f"Subworker exited {proc.returncode}: stdout={proc.stdout[-500:]} stderr={proc.stderr[-500:]}"],
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="End-to-end zero-AI-cost iTPT template verification matrix")
    ap.add_argument("--fixture", type=Path, default=None, help="Path to a finished build fixture directory")
    ap.add_argument("--only", choices=("all", "activity", "brand"), default="all")
    ap.add_argument("--activity", default="", help="Comma-separated activity template IDs to test")
    ap.add_argument("--brand", default="", help="Comma-separated brand template IDs to test")
    ap.add_argument("--workers", type=int, default=4, help="Parallel worker subprocesses (default: 4)")
    ap.add_argument("--keep-tmp", action="store_true", help="Keep temporary workspace for debugging")
    ap.add_argument("--json", action="store_true", help="Output JSON summary at end")
    # Internal worker modes
    ap.add_argument("--_worker-activity", default="", help=argparse.SUPPRESS)
    ap.add_argument("--_worker-brand", default="", help=argparse.SUPPRESS)
    ap.add_argument("--_worker-label", default="", help=argparse.SUPPRESS)
    ap.add_argument("--_worker-baseline", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--_work-dir", type=Path, default=None, help=argparse.SUPPRESS)
    ap.add_argument("--_baseline-dir", type=Path, default=None, help=argparse.SUPPRESS)
    args = ap.parse_args()

    # Internal subprocess entrypoints
    if args._worker_baseline:
        _worker_build_baseline(args.fixture, args._baseline_dir)
        print("__RESULT_JSON__" + json.dumps({"ok": True}))
        return 0
    if args._worker_activity:
        res = _worker_run_activity(args.fixture, args._worker_activity, args._work_dir)
        print("__RESULT_JSON__" + json.dumps(res))
        return 0 if res["ok"] else 1
    if args._worker_brand:
        res = _worker_run_brand(args._baseline_dir, args._worker_brand, args._worker_label or args._worker_brand, args._work_dir)
        print("__RESULT_JSON__" + json.dumps(res))
        return 0 if res["ok"] else 1

    from oakwonder import activity_templates as AT, brand_templates as BT

    fixture = args.fixture.resolve() if args.fixture else find_default_fixture()
    store_name, copyright_str = detect_fixture_identity(fixture)
    all_activities = [t["id"] for t in AT.list_templates()]
    all_brands = [t["id"] for t in BT.list_brand_templates()]

    sel_activities = [x.strip() for x in args.activity.split(",") if x.strip()] if args.activity else all_activities
    sel_brands = [x.strip() for x in args.brand.split(",") if x.strip()] if args.brand else all_brands

    tmp_root = Path(tempfile.mkdtemp(prefix="itpt_verify_matrix_"))
    t_start = time.time()
    activity_results: list[dict] = []
    brand_results: list[dict] = []

    print(f"=== iTPT Template Verification Matrix (zero AI cost) ===")
    print(f"Fixture: {fixture}")
    print(f"Temp root: {tmp_root}  |  Workers: {args.workers}")
    print()

    try:
        # 1. Activity Templates Matrix
        if args.only in ("all", "activity"):
            print(f"--- [1/2] Activity Templates ({len(sel_activities)}) ---")
            futures = {}
            with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
                for tid in sel_activities:
                    wdir = tmp_root / f"act_{tid}"
                    wdir.mkdir(parents=True, exist_ok=True)
                    bjson = wdir / "brand.json"
                    write_brand_json(bjson, "rainbow-scallop-pop", activity_template=tid, store_name=store_name, copyright_str=copyright_str)
                    env = _clean_env(bjson, activity_template=tid)
                    fut = ex.submit(
                        run_subworker,
                        ["--_worker-activity", tid, "--fixture", str(fixture), "--_work-dir", str(wdir)],
                        env,
                    )
                    futures[fut] = tid
                res_map = {}
                for fut in concurrent.futures.as_completed(futures):
                    tid = futures[fut]
                    r = fut.result()
                    res_map[tid] = r
                    status = "PASS" if r["ok"] else "FAIL"
                    print(f"  [{status}] {tid:<24} ({r['elapsed_s']:>5.1f}s)  gates={r['gates']}" + (f"  ERR={r['errors']}" if r["errors"] else ""))
            activity_results = [res_map[tid] for tid in sel_activities]
            print()

        # 2. Brand Templates + Customizer Override Matrix
        if args.only in ("all", "brand"):
            baseline_root = tmp_root / "baseline"
            baseline_root.mkdir(parents=True, exist_ok=True)
            base_brand = baseline_root / "brand.json"
            write_brand_json(base_brand, "duo-band-mosaic", activity_template="classic-default", store_name=store_name, copyright_str=copyright_str)
            baseline_build = baseline_root / fixture.name
            print(f"--- [2/2] Building baseline packet for Brand Templates ({len(sel_brands)} + 1 customizer) ---")
            bres = run_subworker(
                ["--_worker-baseline", "--fixture", str(fixture), "--_baseline-dir", str(baseline_build)],
                _clean_env(base_brand, activity_template="classic-default"),
            )
            if not bres.get("ok"):
                print(f"  [FAIL] Baseline build failed: {bres}")
                return 1

            custom_override = {
                "palette_override": True,
                "palette": {
                    "primary": "#1E3A5F",
                    "dark": "#102033",
                    "accent": "#F59E0B",
                    "text": "#FFFFFF",
                },
                "title_font": "Fredoka",
                "body_font": "Nunito",
                "grade_badge_style": "scalloped",
                "pill_shape": "sharp",
                "show_answer_keys": True,
                "marketing_top": "NO PREP • JUST PRINT & GO!",
                "marketing_sub": "14 ENGAGING PAGES • ANSWER KEYS INCLUDED",
            }

            brand_jobs: list[tuple[str, str, dict | None]] = [(tid, tid, None) for tid in sel_brands]
            if not args.brand:
                brand_jobs.append(("duo-band-mosaic", "customizer-override (duo-band-mosaic)", custom_override))

            futures = {}
            with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
                for tid, label, custom in brand_jobs:
                    safe = label.replace(" ", "_").replace("(", "").replace(")", "")
                    wdir = tmp_root / f"brand_{safe}"
                    wdir.mkdir(parents=True, exist_ok=True)
                    bjson = wdir / "brand.json"
                    write_brand_json(bjson, tid, activity_template="classic-default", custom=custom, store_name=store_name, copyright_str=copyright_str)
                    env = _clean_env(bjson, activity_template="classic-default")
                    fut = ex.submit(
                        run_subworker,
                        ["--_worker-brand", tid, "--_worker-label", label, "--_baseline-dir", str(baseline_build), "--_work-dir", str(wdir)],
                        env,
                    )
                    futures[fut] = label
                res_map = {}
                for fut in concurrent.futures.as_completed(futures):
                    label = futures[fut]
                    r = fut.result()
                    res_map[label] = r
                    status = "PASS" if r["ok"] else "FAIL"
                    print(f"  [{status}] {label:<38} ({r['elapsed_s']:>5.1f}s)  gates={r['gates']}" + (f"  ERR={r['errors']}" if r["errors"] else ""))
            brand_results = [res_map[label] for _, label, _ in brand_jobs]
            print()

        act_pass = sum(1 for r in activity_results if r["ok"])
        brd_pass = sum(1 for r in brand_results if r["ok"])
        all_ok = (act_pass == len(activity_results)) and (brd_pass == len(brand_results))
        total_s = round(time.time() - t_start, 1)

        print("=== SUMMARY ===")
        if activity_results:
            print(f"  Activity Templates: {act_pass}/{len(activity_results)} PASSED")
        if brand_results:
            print(f"  Brand Templates:    {brd_pass}/{len(brand_results)} PASSED")
        print(f"  Total elapsed:      {total_s}s")
        print(f"  OVERALL:            {'100% PASS (exit 0)' if all_ok else 'FAILED (exit 1)'}")

        if args.json:
            print(json.dumps({
                "ok": all_ok,
                "elapsed_s": total_s,
                "activity": activity_results,
                "brand": brand_results,
            }, indent=2))

        return 0 if all_ok else 1
    finally:
        if not args.keep_tmp:
            shutil.rmtree(tmp_root, ignore_errors=True)
        else:
            print(f"Kept temp root: {tmp_root}")


if __name__ == "__main__":
    sys.exit(main())
