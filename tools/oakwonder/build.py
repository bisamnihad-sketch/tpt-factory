"""Deterministic direct build orchestrator (`tools/ow build <order_id>`).

Replaces a free-roaming `--yolo` agent with a deterministic Python runner:
- Calls `draft.draft()`, `autobuild.run_autobuild()`, `rebuild_prep.prepare()`,
  and `bundles.build_bundle()` directly in-process.
- Enforces a hard wall-clock timeout and bounded in-place repairs (`--max-repairs`).
- Writes `orders/<id>.done.json` or `orders/<id>.failed.json` atomically.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import autobuild as AB
from . import common as CM
from . import content_check as CC
from . import draft as DR
from . import grade as GR
from . import packet as PK
from . import progress as PRG
from . import rebuild_prep as RP


HEAL_ROUNDS = int(os.environ.get("TPT_HEAL_ROUNDS", "4"))   # bounded: reruns of the autobuild per order


def _rj(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _wj(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".owb.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, indent=2, ensure_ascii=False)
        os.replace(tmp, str(path))
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _write_done(oid: str, output_folder: str, qa_passed: bool, summary: str, **extra) -> None:
    od = CM.ROOT / "orders"
    payload = {
        "order_id": oid,
        "output_folder": str(output_folder),
        "qa_passed": bool(qa_passed),
        "summary": str(summary),
        "runner": "ow-build",
        **extra,
    }
    _wj(od / f"{oid}.done.json", payload)
    try:
        (od / f"{oid}.failed.json").unlink()
    except OSError:
        pass


def _write_failed(oid: str, reason: str, step: str, **extra) -> None:
    od = CM.ROOT / "orders"
    payload = {
        "order_id": oid,
        "reason": str(reason)[:600],
        "step": str(step),
        "runner": "ow-build",
        **extra,
    }
    _wj(od / f"{oid}.failed.json", payload)


def _collect_art_names(obj, out: set[str]) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "art" and isinstance(v, str) and v.strip():
                out.add(v.strip())
            elif k == "decor_art" and isinstance(v, list):
                for item in v:
                    if isinstance(item, str) and item.strip():
                        out.add(item.strip())
            else:
                _collect_art_names(v, out)
    elif isinstance(obj, list):
        for item in obj:
            _collect_art_names(item, out)


def _sync_art_plan(b: Path, content: dict) -> None:
    apath = b / "art_plan.json"
    plan = _rj(apath, {"slug": content.get("slug", b.name), "image_size": None, "items": [], "scenes": []}) or {}
    items = list(plan.get("items") or [])
    known = {str(i.get("name")) for i in items if isinstance(i, dict) and i.get("name")}
    used: set[str] = set()
    _collect_art_names(content, used)
    added = False
    for name in sorted(used):
        if name not in known:
            items.append({"name": name, "subject": name.replace("-", " ").replace("_", " "), "kind": "object"})
            known.add(name)
            added = True
    if added or not apath.is_file():
        plan["items"] = items
        _wj(apath, plan)


def _failure_errors_for_repair(b: Path, exit_code: int) -> tuple[str, list[str]]:
    """Inspect build qa files to summarize what failed and collect activity-targeted errors."""
    errs: list[str] = []
    step = f"autobuild exit {exit_code}"
    cpath = b / "content.json"
    if cpath.is_file():
        cc = CC.check_content(cpath)
        if not cc.get("ok"):
            step = "3 Content & Grade Check"
            errs.extend(str(e) for e in (cc.get("errors") or []))

    grade_doc = _rj(b / "qa" / "grade.json", {}) or {}
    off = GR.offenders(grade_doc)
    if off or (grade_doc and not grade_doc.get("label_ok", True)):
        step = "3 Content & Grade Check"
        for o in off:
            errs.append(f"p{o.get('i')} '{o.get('title')}': {o.get('why')}")
        if not grade_doc.get("label_ok", True):
            errs.append("the packet's grade label does not match its activities")

    for lp in (_rj(b / "qa" / "layout_refused.json", []) or []):
        errs.append(str(lp))
        step = "5 Layout & Page Check"

    meta = _rj(b / "meta.json", {}) or {}
    keymap = {int(v): int(k) for k, v in (meta.get("KEYMAP") or {}).items()}
    page_to_act = {int(p): idx + 1 for idx, (p, *_) in enumerate(meta.get("TOC") or [])}
    pages_doc = _rj(b / "qa" / "pages.json", {}) or {}
    if pages_doc and pages_doc.get("status") != "pass":
        for e in pages_doc.get("pages") or []:
            if e.get("ok"):
                continue
            n = int(e.get("n") or 0)
            act_p = n if n in page_to_act else keymap.get(n, n)
            act_i = page_to_act.get(act_p)
            auto_bad = [c.get("check") for c in (e.get("auto") or []) if not c.get("ok")]
            vnote = (e.get("vision") or {}).get("note") or ""
            # A page that has no failed check and no failed verdict is only WAITING for its look
            # (the vision step did not run because another page failed first). It is not a fault.
            if not auto_bad and not vnote and (e.get("vision") in (None, {}) or (e.get("vision") or {}).get("verdict") in (None, "")):
                continue
            msg = ", ".join(filter(None, auto_bad + ([vnote] if vnote else []))) or "page check failed"
            if act_i:
                errs.append(f"activity #{act_i} (pdf p{n} '{e.get('title')}'): {msg}")
            else:
                errs.append(f"pdf p{n} ({e.get('kind')}): {msg}")
        if errs:
            step = "5b Page Check"

    mkt_doc = _rj(b / "qa" / "marketing.json", {}) or {}
    if mkt_doc and mkt_doc.get("status") != "pass":
        step = "7 Marketing"
        for a in mkt_doc.get("assets") or []:
            if not a.get("ok"):
                vnote = (a.get("vision") or {}).get("note") or ""
                auto_bad = [c.get("check") for c in (a.get("auto") or []) if not c.get("ok")]
                errs.append(f"marketing {a.get('asset')}: {', '.join(filter(None, auto_bad + ([vnote] if vnote else [])))}")
        for tr in mkt_doc.get("title_rule") or []:
            errs.append(f"title_rule: {tr}")

    return step, errs


def _repair_content(b: Path, errs: list[str], allow_swap: bool = False, swaps: list[str] | None = None) -> bool:
    cpath = b / "content.json"
    if not cpath.is_file() or not errs:
        return False
    from .planning import MODEL as _CC_MODEL, ask as _cc_ask

    content_now = json.loads(cpath.read_text(encoding="utf-8"))
    before = json.dumps(content_now, sort_keys=True)
    before_types = [a.get("type") for a in (content_now.get("activities") or [])]
    fixed = DR._repair(content_now, errs, _cc_ask, _CC_MODEL, allow_swap=allow_swap)
    if not fixed:
        return False
    if json.dumps(fixed, sort_keys=True) == before:
        return False
    after_types = [a.get("type") for a in (fixed.get("activities") or [])]
    if swaps is not None:
        for idx, (old_t, new_t) in enumerate(zip(before_types, after_types), 1):
            if old_t != new_t:
                swaps.append(f"p{idx} {old_t}->{new_t}")
    # Same gate as every other writer: the repair is only accepted if content_check passes,
    # so a post-build fix cannot land a catalogue repeat and strand the next attempt.
    from . import contentrepair as CR

    accepted = CR.commit(cpath, fixed, _cc_ask, _CC_MODEL, label="post-build repair",
                         extra_errors=errs)
    if accepted is None:
        return False
    _sync_art_plan(b, accepted)
    # Invalidate cached grade review when content changed
    try:
        (b / "qa" / "grade.json").unlink()
    except OSError:
        pass
    return True


def _run_bundle_order(oid: str, order: dict) -> int:
    from . import bundles as BD

    b = order["bundle"]
    grades = [b["grade"]] if b.get("grade") else None
    price = float(b["price"]) if b.get("price") is not None else None
    BD.build_bundle(
        b["slug"],
        [BD.slugify(s) for s in b["products"]],
        title=b.get("title", ""),
        grades=grades,
        price=price,
        order_id=oid,
    )
    done_path = CM.ROOT / "orders" / f"{oid}.done.json"
    if not done_path.is_file():
        pdir = CM.ROOT / "products" / b["slug"]
        _write_done(oid, str(pdir), True, f"Bundle {b['slug']} built from {len(b['products'])} products.")
    return 0


def _run_blueprint_gate(oid: str, order: dict) -> int:
    from . import art as ART

    slug = DR._slug_for(order)
    b = CM.ROOT / "build" / slug
    n_acts = int(order.get("activity_pages") or 10)
    PRG.init(oid, n_acts, slug)

    rc = DR.draft(oid, force=True)
    _moved = DR._slug_for(_rj(CM.ROOT / "orders" / f"{oid}.json", {}) or order)
    if _moved != slug:
        slug = _moved
        b = CM.ROOT / "build" / slug
        PRG.init(oid, n_acts, slug)
    if rc != 0:
        _write_failed(oid, "draft failed content_check during blueprint gate", "3 Content & Grade Check", slug=slug)
        return rc

    from . import task_contract as TC
    TC.heal_file(b / "content.json")
    g = GR.review(b)
    off = GR.offenders(g)
    if off or not g.get("label_ok", True):
        errs = [f"p{o.get('i')} '{o.get('title')}': {o.get('why')}" for o in off]
        if not g.get("label_ok", True):
            errs.append("packet grade label does not match activities")
        if _repair_content(b, errs):
            cc = CC.check_content(b / "content.json")
            if not cc.get("ok"):
                _write_failed(oid, f"content_check failed after repair: {cc.get('errors')}", "3 Content & Grade Check", slug=slug)
                return 2
            g = GR.review(b)
            off = GR.offenders(g)
    if off or not g.get("label_ok", True):
        _write_failed(oid, f"grade review rejected blueprint sample: {off}", "3 Content & Grade Check", slug=slug)
        return 2

    content = json.loads((b / "content.json").read_text(encoding="utf-8"))
    acts = content.get("activities") or []
    sample_names: set[str] = set()
    if acts:
        _collect_art_names(acts[0], sample_names)
    plan = _rj(b / "art_plan.json", {}) or {}
    sample_plan = {
        "slug": slug,
        "image_size": plan.get("image_size"),
        "items": [i for i in (plan.get("items") or []) if isinstance(i, dict) and i.get("name") in sample_names],
        "scenes": [],
    }
    if sample_plan["items"]:
        sp = b / "_sample_art_plan.json"
        _wj(sp, sample_plan)
        ART.run(sp)

    PK.build(b / "content.json", b, order=oid)
    names_str = ", ".join(a.get("title") or a.get("type") or "" for a in acts[:6])
    _write_done(
        oid,
        f"build/{slug}",
        True,
        f"Blueprint + sample page 4 ready for '{slug}' ({n_acts} activities: {names_str}).",
        blueprint_ready=True,
    )
    return 0


def _build_summary(slug: str, b: Path, repairs_used: int, swaps: list[str] | None = None) -> str:
    content = _rj(b / "content.json", {}) or {}
    meta = _rj(b / "meta.json", {}) or {}
    acts = content.get("activities") or []
    n_acts = len(acts)
    npg = meta.get("NP") or (n_acts * 2 + 4)
    grade = content.get("grade") or ", ".join(content.get("grades") or ["K"])
    types = ", ".join(dict.fromkeys(str(a.get("type") or "") for a in acts[:8]))
    rep_note = f" ({repairs_used} repair pass)" if repairs_used else ""
    swap_note = f" [swapped {', '.join(swaps)}]" if swaps else ""
    return f"AUTOBUILD PASS - {npg}-page {grade} packet ({n_acts} activities: {types}){rep_note}{swap_note} -> products/{slug}."


def _escalate_hermes(oid: str, reason: str, remaining_s: float) -> bool:
    if remaining_s < 600:
        return False
    cfg_path = CM.ROOT / "control-center" / "config.json"
    cfg = _rj(cfg_path, {}) or {}
    hcfg = cfg.get("hermes") or {}
    exe = os.path.expanduser(str(hcfg.get("bin") or "~/.local/bin/hermes"))
    if not (os.path.isfile(exe) and os.access(exe, os.X_OK)):
        return False
    pf = CM.ROOT / "orders" / f"{oid}.escalate.prompt.txt"
    pf.write_text(
        f"Direct build for order {oid} failed after automated repairs with: {reason}\n"
        f"Inspect build state and either finish `tools/ow autobuild build/<slug> --order {oid} --repair` "
        f"and write orders/{oid}.done.json, or write orders/{oid}.failed.json.",
        encoding="utf-8",
    )
    args = [exe] + [
        str(a).replace("{project}", str(CM.ROOT)).replace("{prompt_file}", str(pf)).replace("{id}", oid)
        for a in (hcfg.get("args") or ["chat", "--oneshot", "--yolo", "--in", "{project}", "--query-file", "{prompt_file}"])
    ]
    try:
        subprocess.run(args, cwd=str(CM.ROOT), timeout=min(int(remaining_s), 1200), check=False)
    except Exception:
        return False
    return (CM.ROOT / "orders" / f"{oid}.done.json").is_file()


def run_order(
    order_id: str,
    timeout_min: int = 90,
    max_repairs: int = 2,
    escalate_hermes: bool = False,
    allow_dirty: bool = False,
) -> int:
    AB._refuse_dirty_toolkit(allow=allow_dirty)

    order_path = CM.ROOT / "orders" / f"{order_id}.json"
    if not order_path.is_file():
        raise SystemExit(f"order file not found: {order_path}")
    order = json.loads(order_path.read_text(encoding="utf-8"))

    timeout_s = max(60, int(timeout_min) * 60)
    deadline = time.monotonic() + timeout_s
    timed_out = threading.Event()
    stop_watch = threading.Event()

    def _on_timeout():
        timed_out.set()
        _write_failed(order_id, f"build exceeded hard {timeout_min}-minute timeout", "timeout")
        os._exit(124)

    def _watchdog():
        # Count active execution time only; SIGSTOP freezes the process so wall clock alone would
        # falsely expire a paused build immediately upon SIGCONT.
        active_s = 0.0
        last = time.monotonic()
        while not stop_watch.wait(5.0):
            now_m = time.monotonic()
            active_s += min(10.0, max(0.0, now_m - last))
            last = now_m
            if active_s >= timeout_s:
                _on_timeout()
                return

    watcher = threading.Thread(target=_watchdog, daemon=True)
    watcher.start()

    try:
        if order.get("bundle"):
            return _run_bundle_order(order_id, order)

        if order.get("blueprint_only"):
            return _run_blueprint_gate(order_id, order)

        is_rebuild = bool(order.get("output_slug") and order.get("rebuild_of"))
        if is_rebuild:
            slug = str(order["output_slug"])
            b = CM.ROOT / "build" / slug
            n_acts = int(order.get("activity_pages") or 10)
            PRG.init(order_id, n_acts, slug)
            PRG.save(order_id, dict(PRG.load(order_id), current_step="2 Activity plan", current_item=f"cloning {order['rebuild_of']}"))
            plan = RP.prepare(order["rebuild_of"], slug, order_id=order_id, root=CM.ROOT)
            errs: list[str] = []
            for p in plan.get("corrupted_pdf_pages") or []:
                ai = p.get("activity_index")
                if ai:
                    errs.append(f"activity #{ai} ('{p.get('title')}'): {p.get('vision_note') or p.get('failed_checks')}")
            for g in plan.get("grade_offenders") or []:
                ai = g.get("activity_index")
                if ai:
                    errs.append(f"activity #{ai} ('{g.get('title')}'): {g.get('why')}")
            for nw in plan.get("non_writing_activities") or []:
                ai = nw.get("activity_index")
                if ai:
                    errs.append(f"activity #{ai} ('{nw.get('title')}'): replace with writing activity")
            for rp in order.get("rebuild_pages") or []:
                m = re.search(r"(\d+)", str(rp))
                if m:
                    pnum = int(m.group(1))
                    act_i = pnum - 3 if pnum >= 4 else pnum
                    errs.append(f"activity #{act_i}: requested rebuild — {(order.get('notes') or 'fix page')[:120]}")
            if not errs and (order.get("notes") or "").strip():
                errs.append(f"activity #1: {order['notes']}")
            if errs:
                _repair_content(b, errs)
        else:
            slug = DR._slug_for(order)
            b = CM.ROOT / "build" / slug
            n_acts = int(order.get("activity_pages") or 10)
            PRG.init(order_id, n_acts, slug)

            cpath = b / "content.json"
            apath = b / "art_plan.json"
            existing = _rj(cpath, {}) or {}
            from . import slugs as SLG
            approved_gate = bool(
                cpath.is_file()
                and apath.is_file()
                and existing.get("order_id") == order_id
                and not SLG.conflict(CM.ROOT, slug, order_id, DR._chosen_blueprint(order_id, order))
                and CC.check_content(cpath).get("ok")
            )
            if not approved_gate:
                rc = DR.draft(order_id, force=True)
                _moved = DR._slug_for(_rj(CM.ROOT / "orders" / f"{order_id}.json", {}) or order)
                if _moved != slug:
                    slug = _moved
                    b = CM.ROOT / "build" / slug
                    cpath, apath = b / "content.json", b / "art_plan.json"
                    PRG.init(order_id, n_acts, slug)
                if rc != 0:
                    _write_failed(order_id, "draft failed content_check after retries", "3 Content & Grade Check", slug=slug)
                    return rc

        repairs_used = 0
        swaps: list[str] = []
        last_rc = 1
        last_step = "autobuild"
        last_reason = "autobuild failed"

        from . import art as ART
        from . import heal as HL

        rounds = max(int(max_repairs), HEAL_ROUNDS)
        healer = HL.Healer(
            b,
            repair_fn=lambda e, sw: _repair_content(b, e, allow_swap=sw, swaps=swaps),
            art_fn=lambda names: ART.run(b / "art_plan.json", only=names),
            deadline=lambda: deadline - time.monotonic(),
            log=lambda m: (print(m, flush=True), PRG.heal_note(order_id, m.replace("heal: ", "", 1))),
        )
        for attempt in range(rounds + 1):
            if timed_out.is_set() or time.monotonic() >= deadline:
                _write_failed(order_id, f"build exceeded hard {timeout_min}-minute timeout", last_step, slug=slug)
                return 124

            exc_text = ""
            try:
                last_rc = AB.run_autobuild(b, order_id=order_id, repair=True)
            except SystemExit as exc:
                if isinstance(exc.code, int):
                    last_rc = exc.code
                else:                      # a message, not an exit code (e.g. the reviewer returned bad JSON)
                    last_rc = 1
                    exc_text = f"{exc.code}"[:300]
                    last_reason = exc_text
            except Exception as exc:
                last_rc = 1
                exc_text = f"{type(exc).__name__}: {exc}"[:300]
                last_reason = exc_text

            if last_rc == 0:
                pdir = CM.ROOT / "products" / slug
                if not (pdir / "listing.json").is_file():
                    _write_failed(order_id, f"products/{slug}/listing.json missing after autobuild", "8-9 Listing & QA", slug=slug)
                    return 1
                _write_done(
                    order_id,
                    str(pdir),
                    True,
                    _build_summary(slug, b, repairs_used, swaps),
                    slug=slug,
                    healed=list(healer.history),
                    notes=_rj(b / "qa" / "notes.json", []) or [],
                )
                return 0

            last_step, errs = _failure_errors_for_repair(b, last_rc)
            if exc_text and not errs:
                errs = [exc_text]
            last_reason = "; ".join(errs[:4]) or f"autobuild exited with code {last_rc}"
            if attempt >= rounds:
                break
            # Self-healing: diagnose, apply a targeted fix, rerun. Every gate runs again on the rerun.
            res = healer.heal(last_rc, errs, last_step)
            if res.give_up:
                last_reason = f"{res.give_up} | last error: {last_reason}"[:600]
                break
            if not res.progress:
                break
            repairs_used += 1

        esc_flag = escalate_hermes or os.environ.get("TPT_HERMES_ESCALATE") == "1"
        if esc_flag and _escalate_hermes(order_id, last_reason, deadline - time.monotonic()):
            return 0

        _write_failed(order_id, last_reason, last_step, exit_code=last_rc, slug=slug)
        return last_rc or 1
    finally:
        stop_watch.set()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="tools/ow build", description="Deterministic direct iTpT build runner")
    ap.add_argument("order_id")
    ap.add_argument("--timeout-min", type=int, default=int(os.environ.get("TPT_BUILD_TIMEOUT_MIN", "90")))
    ap.add_argument("--max-repairs", type=int, default=2)
    ap.add_argument("--escalate-hermes", action="store_true")
    ap.add_argument("--allow-dirty", action="store_true")
    args = ap.parse_args(argv)
    return run_order(
        args.order_id,
        timeout_min=args.timeout_min,
        max_repairs=args.max_repairs,
        escalate_hermes=args.escalate_hermes,
        allow_dirty=args.allow_dirty,
    )


if __name__ == "__main__":
    raise SystemExit(main())
