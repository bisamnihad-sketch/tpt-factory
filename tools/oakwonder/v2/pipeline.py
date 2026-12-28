"""iTPT v2 plain-Python 3-step build pipeline (Milestone 3).

No Hermes agent loop. Launched as a subprocess by control-center/server.py when an order
explicitly opts into engine="v2":

    python -m oakwonder.v2.pipeline --order <id> --project <project_dir> [--timeout-min 90]

Steps:
  1. Slug resolution (non-colliding via slugs.py) -> filler.fill_and_validate() ->
     write build/<slug>/content_v2.json, content.json, art_plan.json.
  2. Generate missing art via tools/oakwonder/art.py (tools/lib/generate.py) ->
     render interior HTML + PDF via v2/renderer.py -> render cover & 4 thumbnails via
     existing brand-template marketing renderer + swap_page1 -> compile listing.
  3. Run v2/checks.py (DOM/direction/answerability/answer-keys/What's Included/badges +
     real Playwright Chromium layout check) + automated marketing QA -> deliver to
     products/<slug>/, register in corpus/activity_log, write orders/<id>.done.json.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Callable


AUTUMN_RX = re.compile(r"\b(autumn|fall|november|thanksgiving|pumpkin|harvest|acorn|turkey)\b", re.I)
_GRADE_DISPLAY = {
    "prek": "Preschool & Pre-K",
    "k": "Kindergarten",
    "1st": "1st Grade",
    "2nd": "2nd Grade",
}
_TITLE_STOP = {
    "and", "the", "a", "an", "of", "for", "to", "in", "on", "with", "no", "prep",
    "preschool", "prek", "pre-k", "kindergarten", "1st", "2nd", "grade",
    "worksheets", "worksheet", "activities", "activity", "printable", "printables",
    "packet", "pack", "set", "bundle", "practice",
}


def _rj(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _wj(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".v2.", suffix=".tmp")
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


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_all_blueprints(project_dir: Path, oid: str) -> list[dict[str, Any]]:
    repo_root = Path(__file__).resolve().parents[min(3, len(Path(__file__).resolve().parents) - 1)]
    for cand in (
        project_dir.parent / "data" / "blueprints" / f"{oid}.json",
        project_dir / "data" / "blueprints" / f"{oid}.json",
        project_dir / "control-center" / "data" / "blueprints" / f"{oid}.json",
        repo_root / "control-center" / "data" / "blueprints" / f"{oid}.json",
    ):
        if cand.is_file():
            d = _rj(cand, {}) or {}
            return [x for x in (d.get("blueprints") or []) if isinstance(x, dict)]
    return []


def _load_blueprint(project_dir: Path, oid: str, order: dict[str, Any]) -> dict[str, Any] | None:
    if isinstance(order.get("blueprint"), dict) and order["blueprint"].get("activities"):
        return order["blueprint"]
    repo_root = Path(__file__).resolve().parents[min(3, len(Path(__file__).resolve().parents) - 1)]
    candidates = [
        project_dir.parent / "data" / "blueprints" / f"{oid}.json",
        project_dir / "data" / "blueprints" / f"{oid}.json",
        project_dir / "control-center" / "data" / "blueprints" / f"{oid}.json",
        repo_root / "control-center" / "data" / "blueprints" / f"{oid}.json",
    ]
    for cand in candidates:
        if cand.is_file():
            d = _rj(cand, {}) or {}
            bps = d.get("blueprints") or []
            key = order.get("chosen_blueprint") or d.get("chosen")
            if key:
                bp = next((x for x in bps if isinstance(x, dict) and x.get("key") == key), None)
                if bp:
                    return bp
            if bps and isinstance(bps[0], dict):
                return bps[0]
    return None


def _progress_init(orders_dir: Path, oid: str, n_acts: int, slug: str) -> None:
    from .. import progress as PRG

    pages = [{"id": f"a{i}", "label": f"Activity {i}", "status": "pending"} for i in range(1, n_acts + 1)]
    pages += [{"id": f"k{i}", "label": f"Answer key {i}", "status": "pending"} for i in range(1, n_acts + 1)]
    pages += [{"id": "cover", "label": "Cover", "status": "pending"}]
    pages += [{"id": f"thumb-{i}", "label": f"Thumbnail {i}", "status": "pending"} for i in range(1, 5)]
    pages += [{"id": "listing", "label": "Listing", "status": "pending"}]
    pages += [{"id": f"c{i}", "label": f"Check page {i}", "status": "pending"} for i in range(1, 2 * n_acts + 5)]
    pages += [{"id": f"mq-{x}", "label": f"Marketing check {x}", "status": "pending"} for x in ("cover", "thumb-1", "thumb-2", "thumb-3", "thumb-4")]
    d = {
        "order_id": oid,
        "engine": "v2",
        "slug": slug,
        "started_at": PRG.now(),
        "current_step": "2 Activity plan",
        "current_item": "v2 deterministic fill",
        "done_pages": 0,
        "total_pages": len(pages),
        "updated_at": PRG.now(),
        "pages": pages,
    }
    _wj(orders_dir / f"{oid}.progress.json", d)


def _progress_step(orders_dir: Path, oid: str, step: str, item: str = "") -> None:
    from .. import progress as PRG

    p = orders_dir / f"{oid}.progress.json"
    d = _rj(p)
    if not isinstance(d, dict):
        return
    d["current_step"] = step
    d["current_item"] = item
    d["done_pages"] = sum(1 for x in d.get("pages") or [] if x.get("status") == "done")
    d["total_pages"] = len(d.get("pages") or [])
    d["updated_at"] = PRG.now()
    _wj(p, d)


def _progress_mark(orders_dir: Path, oid: str, pattern: str, status: str) -> None:
    from .. import progress as PRG

    p = orders_dir / f"{oid}.progress.json"
    d = _rj(p)
    if not isinstance(d, dict):
        return
    for pg in d.get("pages") or []:
        if fnmatch.fnmatch(str(pg.get("id") or ""), pattern):
            pg["status"] = status
    d["done_pages"] = sum(1 for x in d.get("pages") or [] if x.get("status") == "done")
    d["total_pages"] = len(d.get("pages") or [])
    d["updated_at"] = PRG.now()
    _wj(p, d)


def _write_done(orders_dir: Path, oid: str, output_folder: Path, summary: str, **extra: Any) -> None:
    payload = {
        "order_id": oid,
        "engine": "v2",
        "runner": "v2-pipeline",
        "output_folder": str(output_folder),
        "qa_passed": True,
        "summary": str(summary),
        **extra,
    }
    _wj(orders_dir / f"{oid}.done.json", payload)
    try:
        (orders_dir / f"{oid}.failed.json").unlink()
    except OSError:
        pass


def _write_failed(orders_dir: Path, oid: str, reason: str, step: str, **extra: Any) -> None:
    payload = {
        "order_id": oid,
        "engine": "v2",
        "runner": "v2-pipeline",
        "reason": str(reason)[:800],
        "step": str(step),
        **extra,
    }
    _wj(orders_dir / f"{oid}.failed.json", payload)



LISTING_GRADE_LABEL = {
    "prek": "Preschool",
    "k": "Kindergarten",
    "1st": "1st Grade",
    "2nd": "2nd Grade",
}
_GRADE_WORDS = {
    "prek": ("preschool", "pre-k", "prek", "pre k"),
    "k": ("kindergarten",),
    "1st": ("1st grade", "first grade", "grade 1", "1st"),
    "2nd": ("2nd grade", "second grade", "grade 2", "2nd"),
}


def _listing_grade_key(grade: Any) -> str:
    from . import registry as R
    g = R.norm_grade(grade)
    return {"prek": "prek", "k": "k", "1": "1st", "2": "2nd"}.get(g or "", "k")


def listing_title_problems(title: str, grade: Any) -> list[str]:
    """Syntax problems of a TpT listing title: dangling separator, cut grade, missing full grade, > 80 chars."""
    t = " ".join(str(title or "").split())
    key = _listing_grade_key(grade)
    label = LISTING_GRADE_LABEL[key]
    probs: list[str] = []
    if not t:
        return ["listing title is empty"]
    if len(t) > 80:
        probs.append(f"listing title is {len(t)} characters (max 80)")
    if t[-1] in "|•-&+:," or re.search(r"\s(?:&|and|\+)\s*$", t, flags=re.I):
        probs.append(f"listing title '{t}' ends with a dangling separator")
    if "|" in t:
        tail = t.rsplit("|", 1)[1].strip().lower()
        if not tail:
            probs.append(f"listing title '{t}' has an empty segment after '|'")
        elif re.fullmatch(r"(1st|2nd|k|prek|pre-k|first|second|grade|kindergarten grade)", tail):
            probs.append(f"listing title '{t}' ends with an abbreviated grade '{tail}'")
    if label.lower() not in t.lower():
        probs.append(f"listing title '{t}' is missing the full grade label '{label}'")
    return probs


def normalize_listing_title(title: str, grade: Any, term: str = "") -> str:
    """A clean listing title <= 80 chars with the full grade label and no dangling separator."""
    key = _listing_grade_key(grade)
    label = LISTING_GRADE_LABEL[key]
    t = " ".join(str(title or "").split())
    if not listing_title_problems(t, grade):
        return t
    if "|" in t:
        head, _, tail = t.rpartition("|")
    else:
        head, tail = t, ""
    head = head.strip(" |•-&")
    tail = tail.strip(" |•-&")
    # drop an abbreviated / partial grade from the tail; the full label is written instead
    tail_wo = tail
    for w in sorted(_GRADE_WORDS[key] + ("grade", "no prep"), key=len, reverse=True):
        tail_wo = re.sub(r"\b" + re.escape(w) + r"\b", " ", tail_wo, flags=re.I)
    tail_wo = " ".join(tail_wo.split()).strip(" |•-&")
    if tail and tail.lower() in ("1st", "2nd", "k", "prek", "pre-k", "first", "second", "grade"):
        tail_wo = ""
    new_tail = f"{label} {tail_wo}".strip() if tail_wo else label
    if not head:
        words = [w for w in re.findall(r"[A-Za-z0-9]+", term or "")]
        head = " ".join(w.title() for w in words[:5]) or "Worksheets"

    def build(h: str) -> str:
        return f"{h} | {new_tail}" if h else new_tail

    cand = build(head)
    if len(cand) > 80:
        # free room by dropping a repeated grade phrase from the head first
        h2 = head
        for w in sorted(_GRADE_WORDS[key], key=len, reverse=True):
            h2 = re.sub(r"\b" + re.escape(w) + r"\b", " ", h2, flags=re.I)
        h2 = " ".join(h2.split()).strip(" |•-&")
        if h2:
            head = h2
        cand = build(head)
    words = head.split()
    while len(cand) > 80 and len(words) > 1:
        words.pop()
        cand = build(" ".join(words).strip(" |•-&"))
    if len(cand) > 80:
        cand = new_tail[:80]
    return cand.strip(" |•-&")


def _apply_listing_title(folder: Path, new_title: str) -> None:
    md_path = folder / "listing.md"
    if md_path.is_file():
        raw = md_path.read_text(encoding="utf-8")
        raw = re.sub(r"^#\s+.*$", lambda m: f"# {new_title}", raw, count=1, flags=re.M)
        raw = re.sub(r"(\*\*Title\*\*\s*\n)[^\n]+", lambda m: m.group(1) + new_title, raw, count=1)
        md_path.write_text(raw, encoding="utf-8")
    lj = folder / "listing.json"
    if lj.is_file():
        try:
            obj = json.loads(lj.read_text(encoding="utf-8"))
            if isinstance(obj, dict):
                obj["title"] = new_title
                lj.write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass


def _current_listing_title(folder: Path) -> str:
    from .. import listing as LST
    md_path = folder / "listing.md"
    if md_path.is_file():
        t = str(LST._parse_md(md_path.read_text(encoding="utf-8")).get("title") or "").strip()
        if t:
            return t
    lj = folder / "listing.json"
    if lj.is_file():
        try:
            return str(json.loads(lj.read_text(encoding="utf-8")).get("title") or "").strip()
        except Exception:  # noqa: BLE001
            return ""
    return ""


def enforce_listing_title(folder: Path, content_v2: dict[str, Any]) -> str:
    """Normalize the listing title in listing.md/listing.json of ``folder`` and return it."""
    grade = content_v2.get("grade") or (content_v2.get("grades") or ["k"])[0]
    cur = _current_listing_title(folder)
    new = normalize_listing_title(cur, grade, str(content_v2.get("term") or ""))
    if new != cur:
        _apply_listing_title(folder, new)
        print(f"[v2] listing title normalized '{cur}' -> '{new}'", flush=True)
    return new


def _ensure_listing_title(b: Path, content_v2: dict[str, Any], meta: dict[str, Any]) -> str:
    """Ensure listing.md title clearly contains the order's core topic/subject and grade."""
    from .. import listing as LST

    md_path = b / "listing.md"
    if not md_path.is_file():
        return ""
    raw = md_path.read_text(encoding="utf-8")
    parsed = LST._parse_md(raw)
    cur_title = str(parsed.get("title") or "").strip()
    term = str(content_v2.get("term") or "").strip()
    grade = str(content_v2.get("grade") or "k").strip().lower()
    grade_lbl = _GRADE_DISPLAY.get(grade, grade.upper())

    core_words = [w for w in re.findall(r"[A-Za-z0-9]+", term) if w.lower() not in _TITLE_STOP]
    cur_lower = cur_title.lower()
    missing_core = [w for w in core_words[:3] if w.lower() not in cur_lower]
    has_grade = any(tok in cur_lower for tok in (grade, grade_lbl.lower(), "preschool", "pre-k", "kindergarten", "1st", "2nd"))

    if (missing_core or not has_grade) and core_words:
        topic_phrase = " ".join(w.upper() if len(w) <= 3 and w.isalpha() and w.lower() == "cvc" else w.title() for w in core_words[:4])
        new_title = f"{topic_phrase} Worksheets & Activities | {grade_lbl} No Prep"
        if len(new_title) > 80:
            new_title = f"{topic_phrase} Activities | {grade_lbl} No Prep"
        if len(new_title) > 80:
            new_title = new_title[:80].rstrip(" |-")
        raw = re.sub(r"^#\s+.*$", f"# {new_title}", raw, count=1, flags=re.M)
        raw = re.sub(r"(\*\*Title\*\*\s*\n)[^\n]+", lambda m: m.group(1) + new_title, raw, count=1)
        md_path.write_text(raw, encoding="utf-8")
        return new_title
    return cur_title


def _write_pages_qa(b: Path, rp: Any, pdf_path: Path, *, status: str = "pass") -> dict[str, Any]:
    """Write build/<slug>/qa/pages.json + qa/pages/p-XX.png so swap_page1 and dashboard work seamlessly."""
    qa_dir = b / "qa"
    pages_dir = qa_dir / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    hi_dir = b / "hi"
    entries = []
    for pg in rp.pages:
        n = int(pg["page"])
        src_hi = hi_dir / f"p-{n:02d}.png"
        dst_qa = pages_dir / f"p-{n:02d}.png"
        if src_hi.is_file():
            shutil.copyfile(src_hi, dst_qa)
        sha = _sha256(dst_qa) if dst_qa.is_file() else ""
        entries.append({
            "n": n,
            "kind": pg.get("role") or "activity",
            "png": f"qa/pages/p-{n:02d}.png",
            "sha": sha,
            "auto_ok": True,
            "ok": True,
            "vision": {"verdict": "pass", "note": "v2 deterministic DOM + Chromium layout gate passed", "by": "v2-checks"},
        })
    rep = {
        "engine": "v2",
        "status": status,
        "auto_failed": [],
        "vision_failed": [],
        "awaiting_vision": [],
        "final_pdf": pdf_path.name,
        "final_sha": _sha256(pdf_path) if pdf_path.is_file() else "",
        "pages": entries,
    }
    _wj(qa_dir / "pages.json", rep)
    return rep


def _run_swap_page1(b: Path) -> None:
    swap_script = Path(__file__).resolve().parents[min(2, len(Path(__file__).resolve().parents) - 1)] / "scripts" / "swap_page1.py"
    if not swap_script.is_file():
        swap_script = Path("/opt/tpt/TPT/tools/scripts/swap_page1.py")
    spec = importlib.util.spec_from_file_location("_itpt_v2_swap_page1", swap_script)
    if not spec or not spec.loader:
        raise RuntimeError(f"swap_page1.py not found at {swap_script}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.swap(b, b)


def _render_existing_marketing(b: Path) -> None:
    """Render the marketing spec already on disk, without regenerating its titles."""
    from .. import marketing_coral as MC
    from .. import marketing_v10 as MV
    spec_path = b / "marketing-coral.json"
    if not spec_path.is_file():
        raise FileNotFoundError(f"marketing spec missing: {spec_path}")
    (MV.render if MV.use_v10() else MC.render)(spec_path, None)


def _repair_generated_subject_titles(b: Path, content_v2: dict[str, Any]) -> bool:
    """Drop a generated subject word that makes a mixed packet fail exclusivity.

    The seller term is never edited. Only the generated listing title and printed
    marketing titles are rewritten, and only when that clears mqa.title_rule.
    """
    from .. import mqa as MQA
    from .. import preflight as PF

    content_path = b / "content.json"
    content = json.loads(content_path.read_text(encoding="utf-8")) if content_path.is_file() else dict(content_v2)
    changed = False

    def problems() -> list[str]:
        md = (b / "listing.md").read_text(encoding="utf-8") if (b / "listing.md").is_file() else ""
        lt = MQA.listing_title(md) if md else ""
        texts = [content.get("title", ""), lt, content.get("term", "")]
        spec_path = b / "marketing-coral.json"
        if spec_path.is_file():
            try:
                spec = json.loads(spec_path.read_text(encoding="utf-8"))
            except Exception:
                spec = {}
            for a in spec.get("assets") or []:
                if isinstance(a, dict):
                    texts += [a.get("title"), a.get("sub")]
            for key in ("cover", "thumbs"):
                v = spec.get(key)
                for item in (v if isinstance(v, list) else [v] if isinstance(v, dict) else []):
                    if isinstance(item, dict):
                        texts += [item.get("title"), item.get("strip"), item.get("sub")]
        return MQA.title_rule(content, texts)

    before = problems()
    if not before:
        return False
    exclusivity = [x for x in before if "contains" in str(x) and "page(s)" in str(x)]
    claims = [x for x in before if "promises" in str(x)]
    if not exclusivity and not claims:
        return False

    md_path = b / "listing.md"
    if md_path.is_file() and exclusivity:
        raw = md_path.read_text(encoding="utf-8")
        lt = MQA.listing_title(raw)
        stripped = PF.strip_subject_words(lt) if lt else ""
        if stripped and stripped != lt:
            raw2 = raw.replace(lt, stripped)
            md_path.write_text(raw2, encoding="utf-8")
            lj = b / "listing.json"
            if lj.is_file():
                try:
                    obj = json.loads(lj.read_text(encoding="utf-8"))
                    if str(obj.get("title") or "") == lt:
                        obj["title"] = stripped
                        lj.write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")
                except Exception:
                    pass
            if problems():
                md_path.write_text(raw, encoding="utf-8")
            else:
                changed = True
                print(f"[v2] listing title subject repair '{lt}' -> '{stripped}'", flush=True)

    spec_path = b / "marketing-coral.json"
    if spec_path.is_file() and problems():
        try:
            spec = json.loads(spec_path.read_text(encoding="utf-8"))
        except Exception:
            spec = None
        if isinstance(spec, dict):
            original = json.dumps(spec, ensure_ascii=False)
            slots = []
            for a in spec.get("assets") or []:
                if isinstance(a, dict):
                    slots.append((a, "title"))
            for key in ("cover", "thumbs"):
                v = spec.get(key)
                for item in (v if isinstance(v, list) else [v] if isinstance(v, dict) else []):
                    if isinstance(item, dict):
                        slots += [(item, "title"), (item, "strip")]
            for obj, key in slots:
                t = obj.get(key)
                if not isinstance(t, str) or not t.strip():
                    continue
                plain = t.replace("|", " ")
                if not MQA.title_rule(content, [plain]):
                    continue
                new, _ = PF.repair_title(content, plain, limit=max(len(plain), 20))
                if "|" in t and " " in new:
                    head, _, tail = new.rpartition(" ")
                    new = f"{head}|{tail}"
                if t.isupper():
                    new = new.upper()
                if new and new != t:
                    obj[key] = new
            if json.dumps(spec, ensure_ascii=False) != original:
                spec_path.write_text(json.dumps(spec, indent=1, ensure_ascii=False), encoding="utf-8")
                if problems() and not exclusivity:
                    # keep claim repairs even if exclusivity remains; caller rechecks
                    changed = True
                elif not problems():
                    changed = True
                else:
                    # If repair did not clear the rule, keep it only when it reduced problems.
                    if len(problems()) < len(before):
                        changed = True
                    else:
                        spec_path.write_text(original, encoding="utf-8")
    return changed


def _default_marketing(b: Path, content_v2: dict[str, Any], meta: dict[str, Any]) -> None:
    from .. import marketing_coral as MC
    from .. import marketing_v10 as MV
    from .. import scenebank as SB
    from .. import thumbs as TH

    slug = meta["slug"]
    chosen_pack = content_v2.get("scene_pack") or (
        "autumn" if AUTUMN_RX.search(slug + " " + str(content_v2.get("term") or "")) else "neutral"
    )
    if not SB.get(chosen_pack, "hero"):
        chosen_pack = "neutral"
    spec = TH.derive(b, chosen_pack)
    # Guard: if a mixed packet (<50% math) got a cover title promising pure MATH ACTIVITIES, broaden it to match contents.
    acts_list = content_v2.get("activities") or []
    if acts_list and isinstance(spec.get("title"), str):
        n_math = sum(1 for a in acts_list if str(a.get("kind") or "").lower() == "math")
        t_up = spec["title"].upper()
        if "MATH" in t_up and "READING" not in t_up and "LITERACY" not in t_up and (n_math * 2 < len(acts_list)):
            spec["title"] = re.sub(r"\bMATH\b", "MATH & READING", spec["title"], count=1, flags=re.I)
    spec_path = b / "marketing-coral.json"
    _wj(spec_path, spec)
    (MV.render if MV.use_v10() else MC.render)(spec_path, None)


def run_pipeline(
    order_id: str,
    project_dir: Path | str,
    *,
    timeout_min: int = 90,
    ask_fn: Callable[..., str] | None = None,
    model: str | None = None,
    art_fn: Callable[[Path], None] | None = None,
    marketing_fn: Callable[[Path, dict[str, Any], dict[str, Any]], None] | None = None,
    swap_page1_fn: Callable[[Path], None] | None = None,
    layout_check_fn: Callable[[Path], dict[str, Any]] | None = None,
    mqa_fn: Callable[[Path], dict[str, Any]] | None = None,
    picture_pool: list[str] | None = None,
    word_pool: list[str] | None = None,
    other_used_art: set[tuple[str, str]] | None = None,
) -> dict[str, Any]:
    """Execute the complete 3-step v2 deterministic build pipeline for one order."""
    proj = Path(project_dir).resolve()
    os.environ["OAK_ROOT"] = str(proj)

    from .. import activity_log as AL
    from .. import activity_templates as AT
    from .. import art as ART
    from .. import autobuild as AB
    from .. import brand_profile as BP
    from .. import common as CM
    from .. import corpus as CRP
    from .. import listing as LST
    from .. import mqa as MQA
    from .. import slugs as SLG
    from . import checks as CHK
    from . import filler as FL
    from . import renderer as RND

    # Ensure common.ROOT matches project_dir even when called in-process in tests
    CM.ROOT = proj
    orders_dir = proj / "orders"
    build_root = proj / "build"
    products_root = proj / "products"
    t_start = time.perf_counter()
    step_name = "step-1-plan"

    try:
        # ---------------- STEP 1: Order, Blueprint, Slug, Fill & Validate ----------------
        order_path = orders_dir / f"{order_id}.json"
        if not order_path.is_file():
            raise FileNotFoundError(f"order file not found: {order_path}")
        order = _rj(order_path, {}) or {}
        if order.get("bundle"):
            raise RuntimeError("Bundles are not supported on iTPT v2.")

        bp = _load_blueprint(proj, order_id, order)
        if not bp:
            raise RuntimeError(f"approved blueprint not found for order {order_id}")
        try:
            from . import storemix as SMX
            _all_bps = _load_all_blueprints(proj, order_id)
            bp, _varied = SMX.differentiate_build_blueprint(bp, _all_bps, order, order.get("store_id"))
            if _varied:
                print(f"[v2] store activity-mix variation applied for store {order.get('store_id')}", flush=True)
        except Exception as _smx_exc:  # noqa: BLE001
            print(f"[v2] store activity-mix variation skipped: {_smx_exc!r}", flush=True)

        # Non-colliding slug resolution via slugs.py
        if order.get("output_slug") and order.get("slug_allocated"):
            slug = str(order["output_slug"])
        else:
            al = SLG.allocate(proj, {k: v for k, v in order.items() if k not in ("output_slug", "slug_allocated")}, order_id, bp)
            slug = str(al["slug"])
            order["output_slug"] = slug
            order["slug_allocated"] = True
            _wj(order_path, order)

        n_acts = len(bp.get("activities") or [])
        _progress_init(orders_dir, order_id, n_acts, slug)
        _progress_step(orders_dir, order_id, "2 Activity plan", f"v2 filling {n_acts} activities")
        print(f"[v2] order={order_id} slug={slug} activities={n_acts}", flush=True)

        brand = BP.active()
        store_id = CM.store_identity(order.get("store_id") or None)
        template_id = os.environ.get("OAK_ACTIVITY_TEMPLATE") or AT.DEFAULT_TEMPLATE_ID
        if not AT.is_valid_template(template_id):
            template_id = AT.DEFAULT_TEMPLATE_ID

        content_v2, art_plan, fill_stats = FL.fill_and_validate(
            order,
            bp,
            slug=slug,
            store_id=store_id,
            brand=brand,
            ask_fn=ask_fn,
            model=model,
            picture_pool=picture_pool,
            word_pool=word_pool,
            other_used_art=other_used_art,
            template_id=template_id,
        )
        print(f"[v2] step 1 fill+validate PASS: {json.dumps(fill_stats)}", flush=True)

        b = build_root / slug
        b.mkdir(parents=True, exist_ok=True)
        _wj(b / "content_v2.json", content_v2)
        _wj(b / "content.json", content_v2)
        _wj(b / "art_plan.json", art_plan)

        # ---------------- STEP 2: Art, Deterministic Render, Marketing, Listing ----------------
        step_name = "step-2-art-and-render"
        if art_plan.get("items"):
            _progress_step(orders_dir, order_id, "4 Art", f"generating {len(art_plan['items'])} missing clipart")
            if art_fn is not None:
                art_fn(b / "art_plan.json")
            else:
                ART.run(
                    b / "art_plan.json",
                    on_progress=lambda d, tot, name, _st: _progress_step(orders_dir, order_id, "4 Art", f"{d}/{tot} clipart ({name})"),
                )
        _progress_mark(orders_dir, order_id, "a*", "art")

        _progress_step(orders_dir, order_id, "5 Layout & Page Check", f"rendering v2 packet ({template_id})")
        art_loader = RND.V2Art(b / "art" / "clean")
        rp = RND.render_packet(
            content_v2,
            template_id=template_id,
            brand=brand,
            art=art_loader,
            work_dir=b,
            validate=True,
            include_cover_placeholder=True,
        )
        html_path = b / "packet_v2.html"
        html_path.write_text(rp.html, encoding="utf-8")

        pdf_path = b / f"{slug}-packet.pdf"
        CM.html_to_pdf(html_path, pdf_path)

        meta: dict[str, Any] = {
            "slug": slug,
            "engine": "v2",
            "NP": len(rp.pages),
            "activities": len(content_v2["activities"]),
            "TOC": [list(t) for t in rp.toc],
            "KEYMAP": {str(k): v for k, v in rp.keymap.items()},
            "DIV": rp.divider_page,
            "activity_template": template_id,
            "task_parity": True,
            "order_id": order_id,
        }
        _wj(b / "meta.json", meta)

        CM.pdf_pages_to_png(pdf_path, b / "hi", 150)
        _write_pages_qa(b, rp, pdf_path, status="pass")
        _progress_mark(orders_dir, order_id, "a*", "done")
        _progress_mark(orders_dir, order_id, "k*", "done")

        # Marketing cover + 4 thumbnails + swap_page1
        step_name = "step-2-marketing"
        _progress_step(orders_dir, order_id, "7 Marketing", "rendering cover & 4 thumbnails")
        if marketing_fn is not None:
            marketing_fn(b, content_v2, meta)
        else:
            _default_marketing(b, content_v2, meta)

        if swap_page1_fn is not None:
            swap_page1_fn(b)
        else:
            _run_swap_page1(b)
            CM.pdf_pages_to_png(pdf_path, b / "hi", 150, pages=[1])

        # Listing
        step_name = "step-2-listing"
        _progress_step(orders_dir, order_id, "8-9 Listing & QA", "compiling listing")
        AB.write_default_listing_md(b, content_v2, meta)
        listing_title = _ensure_listing_title(b, content_v2, meta)
        LST.compile_listing(b)
        _progress_mark(orders_dir, order_id, "listing", "done")

        # ---------------- STEP 3: Automated Checks, Marketing QA & Deliver ----------------
        step_name = "step-3-checks"
        _progress_step(orders_dir, order_id, "8-9 Listing & QA", "running v2 DOM, Chromium & marketing QA")

        dom_issues = CHK.check_rendered_packet(rp, content_v2)
        layout_res = layout_check_fn(html_path) if layout_check_fn is not None else CHK.chromium_layout_check(html_path)

        if mqa_fn is not None:
            mrep = mqa_fn(b)
        else:
            mrep = MQA.run(b)
            if any(not a.get("auto_ok") for a in mrep.get("assets") or []) and mrep.get("title_rule"):
                try:
                    from .. import preflight as PF
                    _heal = PF.heal_marketing_titles(b)
                    if _heal.get("healed"):
                        if _heal.get("rerender"):
                            # Do not regenerate the spec: derive() would restore the
                            # title that heal just corrected.
                            _render_existing_marketing(b)
                            _run_swap_page1(b)
                            CM.pdf_pages_to_png(pdf_path, b / "hi", 150, pages=[1])
                        LST.compile_listing(b)
                        mrep = MQA.run(b)
                    if any(not a.get("auto_ok") for a in mrep.get("assets") or []) and mrep.get("title_rule"):
                        if _repair_generated_subject_titles(b, content_v2):
                            _render_existing_marketing(b)
                            _run_swap_page1(b)
                            CM.pdf_pages_to_png(pdf_path, b / "hi", 150, pages=[1])
                            LST.compile_listing(b)
                            mrep = MQA.run(b)
                except (Exception, SystemExit) as exc:
                    print(f"[v2] marketing title self-heal skipped: {exc}", flush=True)

        mqa_failed = [a for a in (mrep.get("assets") or []) if not a.get("auto_ok")]

        from pypdf import PdfReader
        pdf_pages = len(PdfReader(str(pdf_path)).pages)

        listing_title = enforce_listing_title(b, content_v2)
        if _current_listing_title(b) != listing_title:
            LST.compile_listing(b)
            listing_title = enforce_listing_title(b, content_v2)

        gate_errors: list[str] = []
        for _tp in listing_title_problems(listing_title, content_v2.get("grade") or (content_v2.get("grades") or ["k"])[0]):
            gate_errors.append(f"listing_title: {_tp}")
        if dom_issues:
            gate_errors.extend(f"dom[{x.code}] p{x.page}: {x.message}" for x in dom_issues[:10])
        if not layout_res.get("ok"):
            gate_errors.extend(
                f"chromium[{x.get('code')}] p{x.get('page')}: {x.get('message')}"
                for x in (layout_res.get("issues") or [])[:10]
            )
        if mqa_failed:
            gate_errors.extend(
                f"marketing[{a.get('asset')}]: " + "; ".join(str(r.get("detail") or r.get("check") or "fail") for r in (a.get("auto") or []) if not r.get("ok"))
                for a in mqa_failed
            )
        if pdf_pages != int(meta["NP"]):
            gate_errors.append(f"pdf page count mismatch: {pdf_pages} != {meta['NP']}")
        if not (b / "listing.json").is_file():
            gate_errors.append("listing.json missing")

        v2_report = {
            "engine": "v2",
            "ok": len(gate_errors) == 0,
            "dom_issues": [x.__dict__ for x in dom_issues],
            "chromium_pages_checked": layout_res.get("pages_checked", 0),
            "chromium_issues": layout_res.get("issues") or [],
            "marketing_auto_ok": len(mqa_failed) == 0,
            "pdf_pages": pdf_pages,
            "fill_stats": fill_stats,
            "errors": gate_errors,
        }
        _wj(b / "qa" / "v2_checks.json", v2_report)

        if gate_errors:
            raise RuntimeError("v2 QA gate failed: " + "; ".join(gate_errors[:6]))

        # Mark marketing QA & page QA done
        _write_pages_qa(b, rp, pdf_path, status="pass")
        if isinstance(mrep, dict):
            mrep["status"] = "pass"
            _wj(b / "qa" / "marketing.json", mrep)
        for m_id in ("cover", "thumb-1", "thumb-2", "thumb-3", "thumb-4", "mq-*", "c*"):
            _progress_mark(orders_dir, order_id, m_id, "done")

        # Deliver to products/<slug>/
        step_name = "step-3-deliver"
        clash = SLG.delivery_conflict(proj, slug, content_v2)
        if clash:
            raise RuntimeError(f"delivery refused: {clash}")

        pdir = products_root / slug
        pdir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(pdf_path, pdir / pdf_path.name)
        for fn in ("listing.md", "listing.json", "meta.json", "content.json", "content_v2.json", "art_plan.json"):
            if (b / fn).is_file():
                shutil.copy2(b / fn, pdir / fn)
        for mfn in ("cover.png", "cover-page.png", "thumb-1.png", "thumb-2.png", "thumb-3.png", "thumb-4.png", "_coral.json", "_qa.json"):
            src = b / "marketing" / mfn
            if src.is_file():
                shutil.copy2(src, pdir / mfn)
                (pdir / "marketing").mkdir(exist_ok=True)
                shutil.copy2(src, pdir / "marketing" / mfn)
        if (b / "qa").is_dir():
            shutil.copytree(b / "qa", pdir / "qa", dirs_exist_ok=True)

        LST.compile_listing(pdir)
        listing_title = enforce_listing_title(pdir, content_v2)
        _lt_probs = listing_title_problems(listing_title, content_v2.get("grade") or (content_v2.get("grades") or ["k"])[0])
        if _lt_probs:
            raise RuntimeError("v2 QA gate failed: listing_title: " + "; ".join(_lt_probs))
        try:
            AL.record(pdir / "content.json")
        except Exception:
            pass
        try:
            CRP._REGISTRY_CACHE.clear()
            CRP.delivered_registry()
        except Exception:
            pass

        elapsed_s = round(time.perf_counter() - t_start, 1)
        n_keys = len(rp.keymap)
        summary = (
            f"V2 PASS ({elapsed_s}s): {listing_title or content_v2['title']} — "
            f"{pdf_pages} PDF pages ({n_acts} activities, {n_keys} answer keys), "
            f"{layout_res.get('pages_checked', 0)} Chromium pages checked with 0 issues."
        )
        _write_done(
            orders_dir,
            order_id,
            pdir,
            summary,
            slug=slug,
            pages=pdf_pages,
            activities=n_acts,
            answer_keys=n_keys,
            listing_title=listing_title,
            elapsed_s=elapsed_s,
            fill_stats=fill_stats,
        )
        print(f"[v2] DONE: {summary}", flush=True)
        return {
            "ok": True,
            "order_id": order_id,
            "slug": slug,
            "output_folder": str(pdir),
            "qa_passed": True,
            "pages": pdf_pages,
            "listing_title": listing_title,
            "elapsed_s": elapsed_s,
            "summary": summary,
        }
    except Exception as exc:
        reason = f"{type(exc).__name__}: {exc}"
        print(f"[v2] FAILED at {step_name}: {reason}", file=sys.stderr, flush=True)
        _write_failed(orders_dir, order_id, reason, step_name)
        return {"ok": False, "order_id": order_id, "step": step_name, "reason": reason}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="iTPT v2 deterministic 3-step build pipeline")
    ap.add_argument("--order", required=True, help="Order ID")
    ap.add_argument("--project", required=True, help="Tenant project directory (contains orders/, build/, products/)")
    ap.add_argument("--timeout-min", type=int, default=90, help="Build timeout in minutes")
    args = ap.parse_args(argv)
    os.environ["OAK_ROOT"] = str(Path(args.project).resolve())
    res = run_pipeline(args.order, Path(args.project).resolve(), timeout_min=args.timeout_min)
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
