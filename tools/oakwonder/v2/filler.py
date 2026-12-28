"""iTPT v2 deterministic content filler (Milestone 3).

Takes an order, approved blueprint, and store profile, maps every blueprint activity
deterministically via v2.registry.map_blueprint_type (zero silent type swaps; fails fast
if off-grade or unsupported), applies per-store uniqueness (store_slice / store_prefer /
store_voice + corpus.delivered_registry collision avoidance) BEFORE constructing per-activity
allowed picture/word enums, calls the pinned text model (gpt-6.2-sol low) to fill ONLY
content fields, validates immediately with v2.validator (<50ms), and performs bounded
field-level retries on ONLY failing activities (max 2 retries, 0 type swaps).
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .. import common as CM
from .. import corpus as CRP
from .. import multisection as MS
from . import registry as R
from . import renderer as RND
from . import schemas as S
from . import validator as V


class FillError(RuntimeError):
    """Base error for deterministic v2 content filling."""


class BlueprintMappingError(FillError):
    """Raised immediately when a blueprint activity is unsupported or off-grade."""

    def __init__(self, errors: list[dict[str, Any]]):
        self.errors = list(errors)
        summary = "; ".join(
            f"activity #{e['index'] + 1} ({e.get('type')}): {e.get('message')}"
            for e in self.errors[:6]
        )
        super().__init__(f"blueprint mapping failed (no silent swaps): {summary}")


class FillValidationError(FillError):
    """Raised when field-level retries are exhausted and validator errors remain."""

    def __init__(self, errors: list[dict[str, Any]], attempts: int):
        self.errors = list(errors)
        self.attempts = attempts
        summary = "; ".join(
            f"activity #{int(e.get('index', -1)) + 1} [{e.get('path') or e.get('code')}]: {e.get('message')}"
            for e in self.errors[:8]
        )
        super().__init__(
            f"v2 validation failed after {attempts} attempt(s) ({len(self.errors)} error(s)): {summary}"
        )


@dataclass
class ActivitySlot:
    index: int
    blueprint_type: str
    template: str
    mode: str
    activity_type: str
    title: str
    skill: str
    kind: str
    standard: str
    why_this_level: str
    bp_art: str
    direction_template: str
    allowed_pictures: list[str] = field(default_factory=list)
    allowed_words: list[str] = field(default_factory=list)
    schema: dict[str, Any] = field(default_factory=dict)


def _clean_clipart_keys(extra_dirs: tuple[Path, ...] = ()) -> set[str]:
    keys: set[str] = set()
    for d in list(extra_dirs) + [Path(x) for x in MS.CLIP_DIRS]:
        if d.is_dir():
            for f in d.glob("*.png"):
                keys.add(f.stem)
    return keys


def _base_picture_pool(extra_dirs: tuple[Path, ...] = ()) -> tuple[list[str], set[str]]:
    """Return (ordered named clean clipart pool, full set of known clipart keys)."""
    names = S.picture_names()
    clean = _clean_clipart_keys(extra_dirs)
    overlap = sorted(set(names) & clean)
    if overlap:
        pool = overlap
    else:
        pool = sorted(names) if names else sorted(clean)
    return pool, (clean | set(names))


def _other_store_used_art(order: dict) -> set[tuple[str, str]]:
    """Pairs of (activity_type, lead_art) already delivered by OTHER stores."""
    try:
        _ = CRP.delivered_registry()
        content_hint = {
            "store_id": order.get("store_id") or "",
            "slug": order.get("output_slug") or order.get("build_slug") or "",
        }
        return CRP.other_store_type_art(content_hint)
    except Exception:
        return set()


def _other_store_titles(order: dict) -> set[str]:
    try:
        content_hint = {
            "store_id": order.get("store_id") or "",
            "slug": order.get("output_slug") or order.get("build_slug") or "",
        }
        return CRP.other_store_titles(content_hint)
    except Exception:
        return set()


def _extract_json(text: str) -> dict[str, Any]:
    s = (text or "").strip()
    fence = chr(96) * 3
    if s.startswith(fence):
        s = re.sub(r"^" + fence + r"(?:json)?\s*", "", s)
        s = re.sub(r"\s*" + fence + r"$", "", s)
    try:
        obj = json.loads(s)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{.*\}", s, re.S)
    if m:
        obj = json.loads(m.group(0))
        if isinstance(obj, dict):
            return obj
    raise ValueError(f"LLM reply did not contain a JSON object: {s[:200]}")


def _compact_field_hint(spec: dict[str, Any], depth: int = 0) -> Any:
    t = spec.get("type", "any")
    if t == "list":
        item = _compact_field_hint(spec.get("items", {}), depth + 1)
        mn = spec.get("min_items")
        mx = spec.get("max_items")
        tag = f"array[{mn or 1}..{mx or 'N'}]" if (mn or mx) else "array"
        return [item, f"... ({tag})"] if depth < 2 else [item]
    if t == "object" and "fields" in spec:
        return {
            (f"{k}*" if v.get("required") else k): _compact_field_hint(v, depth + 1)
            for k, v in spec["fields"].items()
        }
    if "enum" in spec:
        return "|".join(str(x) for x in spec["enum"])
    if t == "picture":
        return "<allowed_picture_key>"
    if t == "word":
        return "<word>"
    if t == "int":
        lo, hi = spec.get("min"), spec.get("max")
        if lo is not None or hi is not None:
            return f"int({lo if lo is not None else ''}..{hi if hi is not None else ''})"
        return "int"
    return t


def _slot_brief(slot: ActivitySlot, grade: str) -> dict[str, Any]:
    rec = R.MODES[slot.mode]
    brief: dict[str, Any] = {
        "index": slot.index + 1,
        "type": slot.activity_type,
        "mode": slot.mode,
        "blueprint_title": slot.title,
        "blueprint_skill": slot.skill,
        "direction_fixed": slot.direction_template,
        "answer_rule": rec["answer_rule"],
        "key_rule": rec["key_rule"],
        "number_cap": R.NUMBER_CAP.get(grade),
        "params_shape": {
            (f"{k}*" if v.get("required") else k): _compact_field_hint(v)
            for k, v in rec["fields"].items()
        },
    }
    if slot.allowed_pictures:
        brief["allowed_pictures"] = slot.allowed_pictures
        if rec["picture_policy"].get("one_word_name"):
            brief["picture_note"] = "Every picture MUST be from allowed_pictures (one-word English names only)."
    if slot.allowed_words:
        brief["allowed_words"] = slot.allowed_words
    return brief


def plan_slots(
    order: dict[str, Any],
    blueprint: dict[str, Any],
    *,
    store_id: str | None = None,
    picture_pool: list[str] | None = None,
    word_pool: list[str] | None = None,
    other_used_art: set[tuple[str, str]] | None = None,
    extra_art_dirs: tuple[Path, ...] = (),
) -> tuple[str, list[ActivitySlot], set[str]]:
    """Deterministically map blueprint activities to v2 ActivitySlots with per-store allowed lists.

    Fails fast with BlueprintMappingError if any activity is off-grade or unsupported.
    """
    grades_raw = order.get("grades") or ([order["grade"]] if order.get("grade") else [])
    if not grades_raw:
        raise FillError("order has no grade")
    grade = R.norm_grade(grades_raw[0])
    if not grade:
        raise FillError(f"unsupported grade: {grades_raw[0]!r}")

    bp_acts = list((blueprint or {}).get("activities") or [])
    if not bp_acts:
        raise FillError("blueprint has no activities")

    base_pool, known_pics = _base_picture_pool(extra_art_dirs)
    if picture_pool is not None:
        base_pool = list(picture_pool)
        known_pics = known_pics | set(base_pool)

    sid = CM.store_identity(store_id or order.get("store_id") or None)
    term = str(order.get("term") or blueprint.get("name") or "practice").strip()
    used_other = other_used_art if other_used_art is not None else _other_store_used_art(order)

    # Apply per-store uniqueness slice BEFORE constructing per-activity enums
    store_pics, store_words = S.store_allowed_lists(
        picture_pool=base_pool,
        word_pool=word_pool or [],
        store=sid,
        picture_salt=f"v2:{term.lower()}:{grade}",
        word_salt=f"v2w:{term.lower()}:{grade}",
        include_rest=False,
    )
    if len(store_pics) < 16 and base_pool:
        store_pics = list(CM.store_prefer(base_pool, f"v2:{term.lower()}:{grade}", sid))[: max(24, len(store_pics))]

    mapping_errors: list[dict[str, Any]] = []
    slots: list[ActivitySlot] = []

    for i, raw in enumerate(bp_acts):
        if not isinstance(raw, dict):
            mapping_errors.append({"index": i, "type": None, "code": "invalid_activity", "message": "blueprint activity is not an object"})
            continue
        t_raw = str(raw.get("type") or "").strip()
        try:
            template, mode = R.map_blueprint_type(t_raw, grade, raw.get("params"))
        except R.MappingError as exc:
            mapping_errors.append({"index": i, "type": t_raw, "code": exc.code, "message": str(exc)})
            continue

        rec = R.MODES[mode]
        atype = rec["activity_type"]
        act_pics = list(CM.store_prefer(store_pics, f"v2:{term.lower()}:{grade}:a{i + 1}:{mode}", sid))
        filtered = [p for p in act_pics if (atype, p) not in used_other]
        if len(filtered) >= 8:
            act_pics = filtered
        if rec["picture_policy"].get("one_word_name"):
            one_w = S.one_word_pictures(act_pics)
            if len(one_w) < 8:
                one_w = S.one_word_pictures(CM.store_prefer(base_pool, f"v2ow:{term.lower()}:{grade}:a{i + 1}", sid))
            act_pics = one_w

        bp_art = str(raw.get("art") or "").strip()
        if bp_art and bp_art in known_pics:
            if not rec["picture_policy"].get("one_word_name") or bp_art in set(S.one_word_pictures([bp_art])):
                if (atype, bp_art) not in used_other:
                    act_pics = [bp_art] + [p for p in act_pics if p != bp_art]

        act_pics = act_pics[:36]
        act_words = list(CM.store_prefer(store_words, f"v2w:{term.lower()}:{grade}:a{i + 1}", sid))[:40] if store_words else []

        direction = R.direction_for(mode, grade)
        schema = S.build_schema(
            mode,
            grade,
            allowed_pictures=act_pics if act_pics else None,
            allowed_words=act_words if act_words else None,
            store=sid,
        )
        slots.append(
            ActivitySlot(
                index=i,
                blueprint_type=t_raw,
                template=template,
                mode=mode,
                activity_type=atype,
                title=str(raw.get("title") or f"Activity {i + 1}").strip(),
                skill=str(raw.get("skill") or "").strip(),
                kind=str(raw.get("kind") or "math").strip(),
                standard=str(raw.get("standard") or "").strip(),
                why_this_level=str(raw.get("why_this_level") or "").strip(),
                bp_art=bp_art,
                direction_template=direction,
                allowed_pictures=act_pics,
                allowed_words=act_words,
                schema=schema,
            )
        )

    if mapping_errors:
        raise BlueprintMappingError(mapping_errors)

    return grade, slots, known_pics


def _build_initial_prompt(
    order: dict[str, Any],
    grade: str,
    slots: list[ActivitySlot],
    voice: dict[str, Any],
    avoid_titles: set[str],
) -> str:
    term = str(order.get("term") or "").strip()
    notes = str(order.get("notes") or "").strip()
    briefs = [_slot_brief(s, grade) for s in slots]
    voice_line = ""
    if voice:
        names = ", ".join((voice.get("characters") or [])[:6])
        settings = ", ".join((voice.get("settings") or [])[:4])
        voice_line = f"Store voice (use for any story names/settings): characters=[{names}], settings=[{settings}].\n"
    avoid_line = ""
    if avoid_titles:
        avoid_line = "Avoid exact packet titles already used by other stores: " + ", ".join(sorted(avoid_titles)[:8]) + "\n"

    return (
        "You are filling content fields for an iTPT v2 deterministic worksheet packet.\n"
        f"Topic / Search Term: {term}\n"
        f"Grade: {grade.upper()} (number cap: {R.NUMBER_CAP.get(grade)})\n"
        + (f"Seller Notes: {notes}\n" if notes else "")
        + voice_line
        + avoid_line
        + "\nSTRICT RULES:\n"
        "1. Return ONLY a JSON object with shape:\n"
        '   {"title": "<short packet title including topic>", "subtitle": "<short subtitle>", '
        '"activities": [{"index": 1, "title": "<concise activity title>", "skill": "<short skill label>", "params": {...}}, ...]}\n'
        f"2. You MUST return ALL {len(slots)} activities in exact order (index 1..{len(slots)}).\n"
        "3. DO NOT change activity type, mode, or student directions (the engine stamps canonical directions automatically).\n"
        "4. Fill ONLY the params object according to each activity's params_shape, answer_rule, and number_cap.\n"
        "   Keys marked with * in params_shape are REQUIRED.\n"
        "5. Every picture key MUST be chosen verbatim from that activity's allowed_pictures list (never invent filenames, paths, or emojis).\n"
        "6. Every question MUST be 100% answerable, mathematically/linguistically exact, grade-appropriate, and have complete choices/answers.\n"
        "7. For label_picture: use ONLY pictures from allowed_pictures (one-word English names) and provide matching word bank.\n"
        "8. For read_and_match: every sentence MUST explicitly contain the pictured object's name.\n"
        "9. For count_and_circle / count_and_write / count_and_graph: counts must be >= 1 and <= number_cap, and every choice list must include the exact answer. For compare_quantities: keep left_count and right_count <= 8. For picture_graph / tally_graph: include 3 or 4 categories.\n"
        "10. Never mention AI, prompts, crafts, cutting, or glue.\n\n"
        "ACTIVITIES TO FILL:\n"
        + json.dumps(briefs, indent=1, ensure_ascii=False)
    )


def _build_retry_prompt(
    grade: str,
    failing_slots: list[ActivitySlot],
    current_activities: dict[int, dict[str, Any]],
    errors_by_index: dict[int, list[dict[str, Any]]],
) -> str:
    items = []
    for slot in failing_slots:
        errs = [
            {"path": e.get("path"), "code": e.get("code"), "message": e.get("message")}
            for e in errors_by_index.get(slot.index, [])
        ]
        items.append(
            {
                "index": slot.index + 1,
                "brief": _slot_brief(slot, grade),
                "previous_params": (current_activities.get(slot.index) or {}).get("params") or {},
                "validation_errors": errs,
            }
        )
    return (
        "The following iTPT v2 activities failed deterministic validation.\n"
        "Fix ONLY the listed field-level errors. DO NOT change activity type, mode, or directions.\n"
        "Every picture key MUST come verbatim from that activity's allowed_pictures list.\n"
        'Return ONLY JSON: {"activities": [{"index": <1-based>, "title": "...", "skill": "...", "params": {...}}, ...]}\n\n'
        + json.dumps(items, indent=1, ensure_ascii=False)
    )


def _stamp_activity(slot: ActivitySlot, raw: dict[str, Any], grade: str) -> dict[str, Any]:
    """Deterministically stamp canonical type, mode, direction, and metadata onto an LLM-filled activity."""
    params = raw.get("params")
    if not isinstance(params, dict):
        params = {}
    else:
        params = dict(params)
    # Normalize sequence_123 rows without dropping dict-shaped rows.
    if slot.activity_type == "sequence_123":
        params = RND.normalize_sequence_params(params)
    # Pin blends_cvce discriminator to match the chosen slot.mode so direction and params never disagree
    if slot.mode == "blends_cvce_blend":
        params["mode"] = "blend"
    elif slot.mode == "blends_cvce_silent_e":
        params["mode"] = "silent_e"
    title = str(raw.get("title") or slot.title).strip() or slot.title
    # Keep the approved blueprint skill so marketing checks see the same task
    # wording the blueprint was approved with. The model may shorten the skill
    # and drop words (write / sentence / letter) that the title rule counts.
    skill = str(slot.skill or "").strip() or str(raw.get("skill") or "").strip()
    # The blueprint skill can name the blueprint's example picture ("Count teddy bears...") even when this
    # page is filled with different pictures (goats, hens). Replace such a stale label with the mode's
    # picture-agnostic label so the header ribbon / badge never names a picture that is not on the page.
    skill = RND.skill_for_page({"type": slot.activity_type, "mode": slot.mode, "params": params}, skill)
    act: dict[str, Any] = {
        "type": slot.activity_type,
        "mode": slot.mode,
        "title": title,
        "skill": skill,
        "kind": slot.kind,
        "standard": slot.standard,
        "why_this_level": slot.why_this_level,
        "params": params,
    }
    act["instr"] = RND.canonical_direction(act, slot.mode, grade)
    return act


def _validate_slots(
    activities: list[dict[str, Any]],
    slots: list[ActivitySlot],
    grade: str,
    known_pics: set[str],
    *,
    template_id: str = "classic-default",
    check_render: bool = True,
    extra_art_dirs: tuple[Path, ...] = (),
) -> list[dict[str, Any]]:
    all_errs: list[dict[str, Any]] = []
    art_loader = RND.V2Art(extra_dirs=extra_art_dirs) if check_render else None
    for slot, act in zip(slots, activities):
        res = V.validate_activity(
            act,
            grade,
            index=slot.index,
            allowed_pictures=slot.allowed_pictures if slot.allowed_pictures else None,
            allowed_words=slot.allowed_words if slot.allowed_words else None,
            check_direction=True,
            known_pictures=known_pics,
        )
        slot_errs = [dict(err, index=slot.index) for err in V.errors_only(res)]
        all_errs.extend(slot_errs)
        if check_render and not slot_errs:
            try:
                RND.render_activity(
                    act,
                    grade=grade,
                    template_id=template_id,
                    folio=3 + slot.index,
                    key_folio=3 + slot.index,
                    art=art_loader,
                    validate=False,
                )
            except FileNotFoundError:
                # Art not generated yet (will be generated in Step 2); not a schema/layout refusal
                pass
            except (Exception, SystemExit) as exc:
                all_errs.append({
                    "index": slot.index,
                    "mode": slot.mode,
                    "path": "params",
                    "code": "render_refused",
                    "message": f"renderer refused params: {exc}",
                    "severity": "error",
                })
    return all_errs


def build_art_plan(
    content_v2: dict[str, Any],
    slug: str,
    *,
    art_dir: Path | None = None,
    extra_dirs: tuple[Path, ...] = (),
) -> dict[str, Any]:
    """Collect every picture key referenced in validated v2 content and list any missing ones for art generation."""
    existing = _clean_clipart_keys((art_dir,) + extra_dirs if art_dir else extra_dirs)
    names = S.picture_names()
    used: list[str] = []
    seen: set[str] = set()
    for act in content_v2.get("activities") or []:
        mode = act.get("mode")
        pol = (R.MODES.get(mode) or {}).get("picture_policy") or {}
        for _path, key in V.pictures_in(act.get("params") or {}, pol):
            k = str(key or "").strip()
            if k and k not in seen:
                seen.add(k)
                used.append(k)
    items = []
    for k in used:
        if k in existing or k in V.SHAPES:
            continue
        subj = names.get(k) or k.replace("_", " ").replace("-", " ")
        items.append({"name": k, "subject": subj, "kind": "object"})
    return {
        "slug": slug,
        "engine": "v2",
        "image_size": None,
        "used_pictures": used,
        "items": items,
        "scenes": [],
    }


def _default_ask(prompt: str, model: str | None = None) -> str:
    from ..planning import MODEL as _PLAN_MODEL
    from ..planning import ask as _plan_ask

    return _plan_ask(prompt, model=model or _PLAN_MODEL)


def fill_and_validate(
    order: dict[str, Any],
    blueprint: dict[str, Any],
    *,
    slug: str,
    store_id: str | None = None,
    brand: dict[str, Any] | None = None,
    ask_fn: Callable[..., str] | None = None,
    model: str | None = None,
    max_retries: int = 2,
    picture_pool: list[str] | None = None,
    word_pool: list[str] | None = None,
    other_used_art: set[tuple[str, str]] | None = None,
    extra_art_dirs: tuple[Path, ...] = (),
    template_id: str = "classic-default",
    check_render: bool = True,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Fill and validate a complete v2 packet from an order + approved blueprint.

    Returns (content_v2, art_plan, stats).
    """
    t0 = time.perf_counter()
    sid = CM.store_identity(store_id or order.get("store_id") or None)
    grade, slots, known_pics = plan_slots(
        order,
        blueprint,
        store_id=sid,
        picture_pool=picture_pool,
        word_pool=word_pool,
        other_used_art=other_used_art,
        extra_art_dirs=extra_art_dirs,
    )
    voice = CM.store_voice(sid)
    avoid_titles = _other_store_titles(order) if other_used_art is None else set()
    caller = ask_fn or _default_ask

    prompt = _build_initial_prompt(order, grade, slots, voice, avoid_titles)
    reply_text = caller(prompt, model=model) if model is not None else caller(prompt)
    payload = _extract_json(reply_text)

    raw_acts = payload.get("activities") or []
    by_idx: dict[int, dict[str, Any]] = {}
    for pos, item in enumerate(raw_acts):
        if not isinstance(item, dict):
            continue
        idx_val = item.get("index")
        if isinstance(idx_val, int) and 1 <= idx_val <= len(slots):
            by_idx[idx_val - 1] = item
        elif pos < len(slots) and pos not in by_idx:
            by_idx[pos] = item

    activities = [_stamp_activity(s, by_idx.get(s.index, {}), grade) for s in slots]

    t_val0 = time.perf_counter()
    errs = _validate_slots(activities, slots, grade, known_pics, template_id=template_id, check_render=check_render, extra_art_dirs=extra_art_dirs)
    val_ms = (time.perf_counter() - t_val0) * 1000.0

    attempts = 1
    retried_indices: list[list[int]] = []

    while errs and attempts <= max_retries:
        errors_by_index: dict[int, list[dict[str, Any]]] = {}
        for e in errs:
            idx = int(e.get("index", -1))
            if 0 <= idx < len(slots):
                errors_by_index.setdefault(idx, []).append(e)
        bad_indices = sorted(errors_by_index.keys())
        if not bad_indices:
            break
        retried_indices.append(bad_indices)
        failing_slots = [slots[i] for i in bad_indices]
        cur_map = {i: activities[i] for i in bad_indices}
        r_prompt = _build_retry_prompt(grade, failing_slots, cur_map, errors_by_index)
        r_reply = caller(r_prompt, model=model) if model is not None else caller(r_prompt)
        r_payload = _extract_json(r_reply)
        r_acts = r_payload.get("activities") or []

        patch_map: dict[int, dict[str, Any]] = {}
        if isinstance(r_acts, dict):
            for k, v in r_acts.items():
                try:
                    idx = int(str(k).lstrip("p")) - 1
                    if idx in bad_indices and isinstance(v, dict):
                        patch_map[idx] = v
                except ValueError:
                    pass
        elif isinstance(r_acts, list):
            for pos, item in enumerate(r_acts):
                if not isinstance(item, dict):
                    continue
                idx_val = item.get("index")
                if isinstance(idx_val, int) and (idx_val - 1) in bad_indices:
                    patch_map[idx_val - 1] = item
                elif pos < len(bad_indices) and bad_indices[pos] not in patch_map:
                    patch_map[bad_indices[pos]] = item

        for idx in bad_indices:
            if idx in patch_map:
                activities[idx] = _stamp_activity(slots[idx], patch_map[idx], grade)

        attempts += 1
        t_val0 = time.perf_counter()
        errs = _validate_slots(activities, slots, grade, known_pics, template_id=template_id, check_render=check_render, extra_art_dirs=extra_art_dirs)
        val_ms += (time.perf_counter() - t_val0) * 1000.0

    if errs:
        raise FillValidationError(errs, attempts=attempts)

    term = str(order.get("term") or blueprint.get("name") or slug).strip()
    pkt_title = str(payload.get("title") or blueprint.get("name") or term.title()).strip()
    subtitle = str(payload.get("subtitle") or f"{grade.upper()} Practice Packet").strip()
    grades_list = list(order.get("grades") or [grade.upper()])

    content_v2: dict[str, Any] = {
        "engine": "v2",
        "order_id": str(order.get("order_id") or order.get("id") or ""),
        "slug": slug,
        "term": term,
        "grade": grade,
        "grades": grades_list,
        "title": pkt_title,
        "subtitle": subtitle,
        "store_id": sid,
        "activity_pages": len(activities),
        "activities": activities,
    }
    if brand:
        content_v2["brand"] = {
            "store_name": brand.get("store_name") or CM.STUDIO,
            "copyright": brand.get("copyright") or brand.get("store_name") or CM.STUDIO,
        }

    art_plan = build_art_plan(content_v2, slug, extra_dirs=extra_art_dirs)
    stats = {
        "attempts": attempts,
        "retried_indices": retried_indices,
        "validation_ms": round(val_ms, 2),
        "elapsed_s": round(time.perf_counter() - t0, 2),
        "activities": len(activities),
        "missing_art": len(art_plan["items"]),
        "type_swaps": 0,
    }
    return content_v2, art_plan, stats
