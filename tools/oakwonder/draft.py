"""One-call content drafting: order -> build/<slug>/content.json + art_plan.json.

Why this exists: the build used to be driven by an agent that read the contract, wrote
content.json by diffs, re-read it, patched it and only then ran autobuild. On order
dd6d273b that cost 17 minutes of model round trips for six minutes of real work, plus a
re-plan that invalidated the clipart cache. Nothing about the task needs a conversation:
the approved blueprint is already in the order, the shape of content.json is fixed, and
the deterministic gates (content_check, grade review, page check) decide whether the
result ships.

So: one structured call, validated immediately, one retry carrying the validator's own
errors. Then `tools/ow autobuild` runs the pipeline as before.

    tools/ow draft <order_id> [--force] [--dry-run]

The model returns {"content": {...}, "art": [{"name", "subject"}]}. art_plan.json is
assembled here, not by the model. Marketing uses the approved scene bank, so the draft
never schedules unused desk-photo generations.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

from . import common as CM
from . import content_check as CC

ORDER_DIR = CM.ROOT / "orders"
BUILD_DIR = CM.ROOT / "build"

ART_PLAN_SCHEMA = """art_plan.json is written by the tool. You only supply subjects:
  "art": [{"name": "<short slug>", "subject": "<one sentence describing the object>"}]
Every art name used inside activities.params must appear exactly once in "art"."""


def _slug_for(order: dict) -> str:
    from . import slugs as SLG
    if order.get("output_slug"):
        return order["output_slug"]
    return SLG.default_slug(order)


def _chosen_blueprint(order_id: str, order: dict) -> dict | None:
    for cand in (CM.ROOT.parent / "data" / "blueprints" / f"{order_id}.json",
                 CM.ROOT / "control-center" / "data" / "blueprints" / f"{order_id}.json"):
        if cand.is_file():
            try:
                d = json.loads(cand.read_text(encoding="utf-8"))
                key = order.get("chosen_blueprint") or d.get("chosen")
                bp = next((x for x in d.get("blueprints") or [] if x.get("key") == key), None) if key else None
                if bp:
                    return bp
            except Exception:
                pass
    return None


def _blueprint(order_id: str, order: dict) -> str:
    """The approved blueprint the seller picked, if the order carries one."""
    from . import blueprints as BPL

    for cand in (
        CM.ROOT.parent / "data" / "blueprints" / f"{order_id}.json",
        CM.ROOT / "control-center" / "data" / "blueprints" / f"{order_id}.json",
    ):
        if cand.is_file():
            try:
                d = json.loads(cand.read_text(encoding="utf-8"))
                key = order.get("chosen_blueprint") or d.get("chosen")
                bps = d.get("blueprints") or []
                bp = next((x for x in bps if x.get("key") == key), None) if key else None
                if bp:
                    return BPL.as_brief(bp, d)
            except Exception:
                pass

    p = ORDER_DIR / f"{order_id}.prompt.txt"
    if p.is_file():
        txt = p.read_text(encoding="utf-8")
        marker = "APPROVED PLAN:"
        idx = txt.find(marker)
        if idx >= 0:
            tail = txt[idx:]
            for stop in ("BLUEPRINT + 1 SAMPLE PAGE GATE:", "If build/", "SECURITY:"):
                si = tail.find(stop)
                if si > 0:
                    tail = tail[:si]
            return re.sub(r"(?m)^\s*sections:[^\n]*\n?", "", tail).strip()
        return txt
    notes = (order.get("notes") or "").strip()
    return f"No approved blueprint supplied. Use the order fields.\nNotes: {notes}"


def _param_examples(limit: int = 22) -> dict[str, dict]:
    """One real params object per page type, harvested from packets that already shipped.

    The renderers each read their own keys, and a model guessing them costs a rejected
    attempt. Teaching by example beats maintaining a second hand-written schema."""
    out: dict[str, dict] = {}
    for d in sorted((CM.ROOT / "products").glob("*/content.json"),
                    key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            c = json.loads(d.read_text(encoding="utf-8"))
        except Exception:
            continue
        for a in c.get("activities") or []:
            t = a.get("type")
            if t and t not in out and isinstance(a.get("params"), dict):
                out[t] = a["params"]
        if len(out) >= limit:
            break
    return out


def _example() -> dict | None:
    """A real packet that passed every gate, used as the shape reference."""
    for d in sorted((CM.ROOT / "products").glob("*/content.json"),
                    key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            c = json.loads(d.read_text(encoding="utf-8"))
        except Exception:
            continue
        if c.get("activities"):
            return c
    return None


def _structure_rules(n: int, gkey: str) -> str:
    """The page-mix rules the validators enforce, computed from the same constants they use.

    These are hard numbers (max pages per mechanic, minimum distinct mechanics, the fewest
    items that fills each page type). Telling the model once is far cheaper than a rejected
    round trip that returns the same packet with a different rule broken."""
    from . import grade as GR
    from . import packet as PK
    from . import variety as VA

    distinct = 0
    for pages, need in VA.MIN_DISTINCT:
        if n >= pages:
            distinct = need
            break
    lines = [f"- at most {VA.MAX_PER_MECHANIC} pages may share the same \"type\";",
             f"- {n} pages need at least {distinct or 'several'} distinct types."]
    mins = []
    for t, (nominal, per) in sorted(GR.REPS.items()):
        need = PK.min_rows(nominal) * per
        if t == "trace_numbers" and gkey == "prek":
            need = min(need, 4)
        mins.append(f"{t}>={need}")
    lines.append("- minimum items per page or the sheet prints half blank: " + ", ".join(mins))
    return "\n".join(lines)


def _type_schemas(type_names: list[str]) -> str:
    """Exact params docstring from packet.TYPES for each named renderer type."""
    from . import packet as PK

    lines = []
    seen = set()
    for t in type_names:
        if not t or t in seen or t not in PK.TYPES:
            continue
        seen.add(t)
        doc = " ".join((PK.TYPES[t].__doc__ or "").split())
        if doc:
            lines.append(f"- {t}: {doc}")
    return "\n".join(lines)


def _prompt(order: dict, blueprint: str, example: dict | None) -> str:
    from . import activities_extra as AE
    from . import grade as GR
    from . import packet as PK

    grades = order.get("grades") or ["K"]
    n = int(order.get("activity_pages") or 10)
    from . import blueprints as BPL
    gkey = GR._grade_key({"grades": grades})
    types = ", ".join(sorted(BPL.allowed_types(gkey)))
    band = ""
    if gkey in ("prek", "pre-k", "preschool"):
        bad = ", ".join(sorted(GR.PREK_NOT_ON_GRADE))
        band = (f"- This is PreK: NEVER use these types, they are Kindergarten work: {bad}.\n"
                "  PreK answers are circled, traced, coloured or matched; the tracing, copying, labeling and\n"
                "  1-2-3 ordering pages below keep their own task. Never rewrite a page's task to fit this.")
    elif gkey in ("k", "kindergarten"):
        bad = ", ".join(sorted(GR.K_NOT_ON_GRADE))
        band = (f"- This is Kindergarten: numbers stay within 1-{GR.K_MAX}, and every write task "
                "needs a model or a word bank.\n"
                f"- NEVER use these PreK-only mechanics in a K packet: {bad}. "
                f"Use on-grade K mechanics instead: {GR.K_POOL}.")
    band += "\n- Match the same grade expectations the cold reviewer uses:\n" + GR.ANCHORS[gkey]
    band += "\n" + _structure_rules(n, gkey)
    from . import gradeband as GB
    gl = GB.prompt_lines(gkey)
    if gl:
        band += "\nGRADE LIMITS (one table, enforced by the gate):\n" + "\n".join(gl)
    shape = ""
    if example:
        first = example["activities"][0]
        params = _param_examples()
        shape = (
            "SHAPE REFERENCE (a packet that passed every gate - copy the STRUCTURE, "
            "never the words, and never its theme):\n"
            + json.dumps({
                "content_top": {k: example.get(k) for k in
                                ("title", "term", "theme", "grade", "grades", "subject",
                                 "activity_pages", "thanks_line", "decor_art")},
                "activity_example": first,
                "params_by_type": params,
            }, indent=1, ensure_ascii=False)[:4500]
        )
    bp_types = [t for t in sorted(PK.TYPES) if re.search(rf"\b{re.escape(t)}\b", blueprint)]
    all_band = BPL.allowed_types(gkey, order.get("term") or "")
    schema_block = _type_schemas(bp_types + [t for t in all_band if t not in bp_types])
    from . import task_contract as TC
    directions = TC.prompt_block(bp_types or all_band)
    return f"""You are writing the content for one {grades[0]} printable packet. Return ONE JSON object and nothing else.

TASK
Produce {{"content": {{...}}, "art": [{{"name": "...", "subject": "..."}}]}}

HARD REQUIREMENTS (the build rejects the packet if any fail)
- The reply MUST contain "content.activities" with exactly {n} activity objects. A partial
  or metadata-only object is invalid and is thrown away.
- activity_pages = {n}. One activity object per page, in the blueprint's order.
- For kindergarten reading_comprehension and story_retell, give each page a DIFFERENT
  params.passage of 3-4 short, ordered sentences (max 10 words each) with distinct concrete nouns.
  Include two params.questions (q, three short choices, answer exactly equal to the one choice
  that is copied from the passage).
  Add a false statement about the story as a third question with q and yes=false.
  For story_retell use a clear first, next and last event. Never reuse the same story.
- "type" MUST be one of these exact renderer names - anything else is rejected:
  {types}
- For a subject-specific math or ELA/literacy term, every activity stays in that subject.
  For general/seasonal terms, preserve the approved blueprint's subject mix; a mixed
  math/literacy blueprint is valid. Never replace approved pages just to change the mix.
{band}
- Every activity has: type, title, instr, skill, kind, standard, why_this_level, params.
  * standard: a real early-childhood standard code in the blueprint's subject.
  * why_this_level: one sentence saying why this exact demand sits at {grades[0]} and not one grade up.
  * kind: one of literacy, math, readiness, fine_motor, writing.
  * params: whatever the page type renders (words[], items[], pairs[], dots, sizes[]...).
- Titles must be honest about the page and must not repeat. No craft, cutting, gluing or
  cut-and-paste activities anywhere: this brand ships no-prep pencil pages only.
- Art: every picture referenced in params must appear once in "art" with a concrete subject
  ("a plump sitting turkey with a fanned tail", not "turkey"). No picture drawn in code.
- thanks_line: ONE short friendly sentence, at most 90 characters (it is printed on the Thank You page). decor_art: 2-3 art names already in "art".
- grade: {grades[0]}. grades: {json.dumps(grades)}. term: {order.get('term')!r}.
- title: <= 80 characters, names the packet and its grade band, no invented claims.

{ART_PLAN_SCHEMA}
{("RENDERER PARAMS CONTRACTS (exact keys required by the renderers for this blueprint):\n" + schema_block + "\n") if schema_block else ""}
{directions}

APPROVED BLUEPRINT (follow it exactly; you may only fix a title or picture if a gate rejects it)
{blueprint[:12000]}

{shape}

Return only the JSON object. No prose, no markdown fence."""


def _extract_json(text: str) -> dict:
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.S)
    start, end = t.find("{"), t.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON object in the model reply")
    return json.loads(t[start:end + 1])


def _assemble(order: dict, order_id: str, slug: str, payload: dict) -> tuple[dict, dict]:
    content = dict(payload.get("content") or {})
    art = payload.get("art") or []
    content["slug"] = slug
    content["order_id"] = order_id
    from . import slugs as SLG
    _sig = SLG.plan_signature(_chosen_blueprint(order_id, order))
    if _sig:
        content["blueprint_sig"] = _sig
    content["term"] = order.get("term") or content.get("term")
    content["grades"] = order.get("grades") or ["K"]
    content["grade"] = content["grades"][0]
    # The order owns these numbers; a model that returns a list or a string here must not
    # be able to shift the page count the graders compare against.
    content["activity_pages"] = int(order.get("activity_pages") or len(content.get("activities") or []))
    # Blueprint page plans ("sections": ["match_pairs", ...]) are preview labels for the seller. A draft that copies
    # them into content.json must not turn them into a section override for the multi-section planner.
    for a in content.get("activities") or []:
        if isinstance(a, dict) and isinstance(a.get("sections"), list) and not any(isinstance(x, dict) for x in a["sections"]):
            a.pop("sections", None)
    content["page_style"] = "legacy"

    names = [a.get("name") for a in art if a.get("name")]
    seen, items = set(), []
    for a in art:
        n = str(a.get("name") or "").strip()
        if not n or n in seen:
            continue
        seen.add(n)
        items.append({"name": n, "subject": str(a.get("subject") or n).strip(), "kind": "object"})
    # thumbs derives marketing from the approved scene bank, so generating desk1/desk2
    # here spends credits on photos the full-packet runner never uses.
    from . import curriculum as CU
    CU.fix_skill_codes(content)
    from . import task_contract as TC
    for a in content.get("activities") or []:
        if isinstance(a, dict) and a.get("type") in TC.CONTRACTS and "instr" not in a:
            a["instr"] = TC.canonical(a)
    TC.heal(content)
    plan = {"slug": slug, "image_size": None, "items": items, "scenes": []}
    return content, plan


def _eligible_swap_types(content: dict, failing_nums: list[int]) -> list[str]:
    """On-grade, on-subject replacement renderers below the per-mechanic variety cap."""
    from . import blueprints as BPL
    from . import grade as GR
    from . import mqa as MQA
    from . import packet as PK
    from . import variety as VA

    gkey = GR._grade_key(content)
    term = str(content.get("term") or "")
    pool = [t for t in BPL.allowed_types(gkey, term) if t in PK.TYPES and t != "custom_svg"]
    acts = content.get("activities") or []
    fail_set = set(failing_nums)
    counts: dict[str, int] = {}
    failing_types: set[str] = set()
    failing_writing = False
    for idx, a in enumerate(acts, 1):
        t = str(a.get("type") or "")
        if idx in fail_set:
            failing_types.add(t)
            if MQA._is_writing(a):
                failing_writing = True
        elif t:
            counts[t] = counts.get(t, 0) + 1

    under_cap = [t for t in pool if counts.get(t, 0) < VA.MAX_PER_MECHANIC]
    if not under_cap:
        under_cap = list(pool)

    # Keep writing share healthy when repairing a writing packet
    if re.search(r"\bwrit\w*", term, re.I) and failing_writing:
        w_pref = [t for t in under_cap if t in MQA.WRITING_TYPES and t not in failing_types]
        if w_pref:
            return sorted(w_pref)

    no_repeat_fail = [t for t in under_cap if t not in failing_types]
    return sorted(no_repeat_fail or under_cap)


def _sync_art_plan_file(apath: Path, content: dict, slug: str) -> None:
    """Append any new art names referenced in repaired activities into art_plan.json."""
    try:
        plan = json.loads(apath.read_text(encoding="utf-8")) if apath.is_file() else {}
    except Exception:
        plan = {}
    if not isinstance(plan, dict):
        plan = {}
    items = list(plan.get("items") or [])
    known = {str(i.get("name")) for i in items if isinstance(i, dict) and i.get("name")}
    used: set[str] = set()

    def _walk(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k == "art" and isinstance(v, str) and v.strip():
                    used.add(v.strip())
                elif k == "decor_art" and isinstance(v, list):
                    for d in v:
                        if isinstance(d, str) and d.strip():
                            used.add(d.strip())
                else:
                    _walk(v)
        elif isinstance(obj, list):
            for item in obj:
                _walk(item)

    _walk(content)
    added = False
    for n in sorted(used):
        if n not in known:
            items.append({"name": n, "subject": n.replace("-", " ").replace("_", " "), "kind": "object"})
            known.add(n)
            added = True
    if added or not apath.is_file():
        plan.setdefault("slug", slug)
        plan.setdefault("image_size", None)
        plan.setdefault("scenes", [])
        plan["items"] = items
        apath.write_text(json.dumps(plan, indent=1, ensure_ascii=False), encoding="utf-8")


def _named_pages(errors: list[str], n_acts: int) -> list[int]:
    """Which activities the validator named. Orders d512aee6/46812f64 died because an error
    that says "pages [1, 2, 10]" was handed to a repair that only understood "activity #N",
    so it found no pages, returned nothing, and the build stopped with a fixable defect."""
    found: set[int] = set()
    for e in errors:
        # "pdf p3 (front): ..." names a PDF page, not activity 3; the cover, the contents and
        # the thank-you page are not activities. Never aim an activity repair at them.
        if re.match(r"\s*(pdf p\d+|packet:|marketing|title_rule|art:)", e) and "activity #" not in e:
            continue
        act_nums = [int(m) for m in re.findall(r"activity #(\d+)\b", e)]
        if act_nums:
            found.update(act_nums)
            continue
        br = re.findall(r"pages\s*\[([0-9,\s]+)\]", e)
        if br:
            found.update(int(x) for x in re.findall(r"\d+", br[0]))
            continue
        found.update(int(m) for m in re.findall(r"\bp(\d+)\b", e))
    return sorted(n for n in found if 1 <= n <= n_acts)


def _repair(content: dict, errors: list[str], ask_fn, model: str, allow_swap: bool = False) -> dict | None:
    """Ask for corrected versions of only the pages the validator named."""
    from . import packet as PK

    acts = content.get("activities") or []
    nums = _named_pages(errors, len(acts))
    if not nums:
        return None
    try:
        rules = _structure_rules(len(acts), str(content.get("grade") or "").strip().lower().replace("-", ""))
    except Exception:
        rules = ""
    current = {str(n): acts[n - 1] for n in nums}
    cur_types = [str(acts[n - 1].get("type") or "") for n in nums]
    elig = _eligible_swap_types(content, nums) if allow_swap else []
    schemas = _type_schemas(elig if allow_swap else cur_types)
    from . import task_contract as TC
    directions = TC.prompt_block(list(cur_types) + list(elig))
    swap_note = (
        "AUTONOMOUS TYPE SWAP ALLOWED: If a page's current mechanic keeps failing or cannot cleanly satisfy "
        "the rules, replace its `type` with one of these eligible on-grade, on-subject renderers: "
        + ", ".join(elig)
        + ". Update its title, skill, instr, standard, why_this_level, and params to match the chosen renderer. "
        "Prefer existing art names from the packet; only introduce a simple lowercase art slug if needed.\n"
        if allow_swap and elig
        else "Use existing art names; do not invent assets or change unlisted activities.\n"
    )
    prompt = (
        "A generated packet failed validation. Return ONLY the corrected pages as JSON:\n"
        '{"activities": {"<page number>": {<full activity object>}}}\n\n'
        "Grade: " + str(content.get("grade") or content.get("grades") or "K") + "\n" +
        swap_note +
        "Rules that failed:\n" + "\n".join(f"- {e}" for e in errors[:10]) +
        ("\n\nRenderer params contracts:\n" + schemas if schemas else "") +
        ("\n\n" + directions if directions else "") +
        ("\n\nRules the whole packet must still satisfy:\n" + rules if rules else "") +
        "\n\nCurrent JSON for those pages:\n" + json.dumps(current, indent=1, ensure_ascii=False)[:6000] +
        "\n\nReturn only JSON. Keep every key of the activity object."
    )
    try:
        payload = _extract_json(ask_fn(prompt, model=model))
        patch = payload.get("activities") or payload
    except Exception:
        return None
    fixed = json.loads(json.dumps(content))
    changed = False
    for k, v in (patch or {}).items():
        try:
            i = int(str(k).lstrip("p")) - 1
        except ValueError:
            continue
        t = str((v or {}).get("type") or "") if isinstance(v, dict) else ""
        if i + 1 in nums and isinstance(v, dict) and t in PK.TYPES and t != "custom_svg":
            if isinstance(v.get("params"), list):
                # A repair sometimes returns the items list itself; the gates and renderers need an object.
                v = dict(v, params={"items": v["params"]})
            fixed["activities"][i] = v
            changed = True
    return fixed if changed else None


def draft(order_id: str, force: bool = False, dry: bool = False) -> int:
    from .planning import ask as _cc_ask, MODEL as _CC_MODEL

    order_path = ORDER_DIR / f"{order_id}.json"
    order = json.loads(order_path.read_text(encoding="utf-8"))
    slug = _slug_for(order)
    from . import slugs as SLG
    if not SLG.is_rebuild(order) and not order.get("bundle"):
        _root = BUILD_DIR.parent
        _bp = _chosen_blueprint(order_id, order)
        _why = SLG.conflict(_root, slug, order_id, _bp)
        if _why and not dry:
            _al = SLG.allocate(_root, {k: v for k, v in order.items() if k not in ("output_slug", "slug_allocated")}, order_id, _bp)
            if _al["slug"] == slug:
                print(f"refusing to draft into build/{slug}: {_why}")
                return 2
            print(f"build/{slug}: {_why}; using build/{_al['slug']}")
            slug = _al["slug"]
            order["output_slug"], order["slug_allocated"] = slug, True
            order_path.write_text(json.dumps(order, indent=1, ensure_ascii=False), encoding="utf-8")
    b = BUILD_DIR / slug
    cpath, apath = b / "content.json", b / "art_plan.json"
    if cpath.exists() and not force:
        print(f"{cpath} already exists (use --force to overwrite)")
        return 0

    prompt = _prompt(order, _blueprint(order_id, order), _example()) + _store_voice_block(order)
    if dry:
        print(prompt)
        return 0

    b.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    for attempt in range(3):
        t0 = time.time()
        ask = prompt if not errors else (
            prompt + "\n\nYOUR PREVIOUS ANSWER WAS REJECTED. Return the SAME COMPLETE object again - "
            "all activities, not a fragment - with exactly these problems fixed:\n"
            + "\n".join(f"- {e}" for e in errors[:10])
        )
        reply = _cc_ask(ask, model=_CC_MODEL)
        took = time.time() - t0
        try:
            content, plan = _assemble(order, order_id, slug, _extract_json(reply))
        except Exception as exc:
            errors = [f"invalid JSON: {exc}"]
            (b / "_draft_reply.txt").write_text(reply[:20000], encoding="utf-8")
            print(f"attempt {attempt + 1}: {errors[0]} ({took:.1f}s)")
            continue
        if not (content.get("activities") or []):
            (b / "_draft_reply.txt").write_text(reply[:20000], encoding="utf-8")
            errors = [f"content.activities was empty. The object must contain content.activities "
                      f"with exactly {content['activity_pages']} activity objects, each with "
                      f"type/title/instr/skill/kind/standard/why_this_level/params."]
            print(f"attempt {attempt + 1}: no activities returned ({took:.1f}s)")
            continue
        cpath.write_text(json.dumps(content, indent=1, ensure_ascii=False), encoding="utf-8")
        apath.write_text(json.dumps(plan, indent=1, ensure_ascii=False), encoding="utf-8")
        res = CC.check_content(cpath)
        print(f"attempt {attempt + 1}: wrote {cpath.name} + {apath.name} in {took:.1f}s, "
              f"{len(content.get('activities') or [])} activities, content_check "
              f"{'PASS' if res.get('ok') else 'FAIL'}")
        if res.get("ok"):
            from . import preflight as PF
            PF.sanitize_build(b, label="draft preflight")
            return 0
        errors = [str(e) for e in res.get("errors") or []]
        for e in errors[:8]:
            print("  -", e)

        # One gate for every writer: repair the pages the validator named (with the catalogue
        # rules spelled out) and only accept content that passes. A rejected candidate never
        # replaces content.json, so the next attempt starts from a file the gate can read.
        from . import contentrepair as CR

        if CR.enforce(cpath, _cc_ask, _CC_MODEL, label=f"attempt {attempt + 1}"):
            _sync_art_plan_file(apath, json.loads(cpath.read_text(encoding="utf-8")), slug)
            from . import preflight as PF
            PF.sanitize_build(b, label="draft preflight")
            return 0
        res = CC.check_content(cpath)
        errors = [str(e) for e in res.get("errors") or []]

    print("draft failed: content_check still rejects the content")
    return 2



def _store_voice_block(order: dict) -> str:
    """Step 2: a deterministic story angle, character names and settings for THIS store, so reading passages and
    story prompts written for two stores building the same niche naturally diverge. The approved blueprint's page
    types, skills and titles still win; this only steers the words inside passages."""
    try:
        from .common import store_voice
        v = store_voice(order.get("store_id") or None)
    except Exception:  # noqa: BLE001
        return ""
    nl = chr(10)
    return (nl + nl + "STORE STORY VOICE (use for reading passages, story prompts and sentence examples; keep the approved "
            "blueprint's page types, skills and titles):" + nl
            + f"- Story angle for this store: {v['angle']}." + nl
            + f"- Prefer these character names: {', '.join(v['names'])}." + nl
            + f"- Prefer these settings: {', '.join(v['settings'])}." + nl
            + "- Other stores build the same niche: do not fall back on the most generic story for the theme." + nl)


def main() -> int:
    ap = argparse.ArgumentParser(description="Write content.json + art_plan.json in one model call")
    ap.add_argument("order_id")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    return draft(a.order_id, a.force, a.dry_run)


if __name__ == "__main__":
    sys.exit(main())
