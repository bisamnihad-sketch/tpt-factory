"""iTPT v2 engine - strict typed field specs and JSON Schema for the LLM fill call (Milestone 1).

build_schema(mode, grade, allowed_pictures, allowed_words) returns a JSON Schema (draft 2020-12) for ONE activity
of that mode. When allowed_pictures / allowed_words are given they become explicit enums, so the model can only
pick pictures / words that exist for this store. store_allowed_lists() derives those lists from a pool with the
per-store slice (common.store_slice / store_prefer) without touching v1 behaviour.

Also hosts the small structural checker used by validator.py (no jsonschema dependency at validation time).
"""
from __future__ import annotations

import copy

from . import registry as R

_JSON_TYPE = {
    "int": {"type": "integer"},
    "number": {"type": "number"},
    "str": {"type": "string"},
    "bool": {"type": "boolean"},
    "picture": {"type": "string", "minLength": 1},
    "word": {"type": "string", "minLength": 1},
    "any": {},
    "int_or_str": {"type": ["integer", "string"]},
    "int_or_obj": {"type": ["integer", "object"]},
    "word_or_obj": {"type": ["string", "object"]},
    "sentence_or_obj": {"type": ["string", "object"]},
    "row_or_obj": {"type": ["array", "object"]},
    "picture_or_list": {"type": ["string", "array"]},
    "grid_or_int": {"type": ["array", "integer"]},
    "passage": {"type": ["string", "array"]},
    "question": {"type": "object"},
}


def _field_schema(spec: dict, allowed_pictures, allowed_words) -> dict:
    t = spec["type"]
    if t == "list":
        out = {"type": "array", "items": _field_schema(spec["items"], allowed_pictures, allowed_words)}
        if spec.get("min_items"):
            out["minItems"] = spec["min_items"]
        if spec.get("max_items"):
            out["maxItems"] = spec["max_items"]
        return out
    if t == "object" and "fields" in spec:
        return _object_schema(spec["fields"], allowed_pictures, allowed_words)
    out = copy.deepcopy(_JSON_TYPE.get(t, {}))
    if "enum" in spec:
        out["enum"] = list(spec["enum"])
    if "min" in spec:
        out["minimum"] = spec["min"]
    if "max" in spec:
        out["maximum"] = spec["max"]
    if t == "picture" and allowed_pictures:
        out["enum"] = list(allowed_pictures)
    if t == "word" and allowed_words:
        out["enum"] = list(allowed_words)
    return out


def _object_schema(fields: dict, allowed_pictures, allowed_words) -> dict:
    props, req = {}, []
    for name, spec in fields.items():
        props[name] = _field_schema(spec, allowed_pictures, allowed_words)
        if spec.get("required"):
            req.append(name)
    out = {"type": "object", "properties": props, "additionalProperties": True}
    if req:
        out["required"] = req
    return out


def build_schema(mode: str, grade=None, allowed_pictures=None, allowed_words=None, store: str | None = None) -> dict:
    """JSON Schema for one activity: {type, mode, instr, params}. Direction is fixed to the canonical one."""
    if mode not in R.MODES:
        raise KeyError(f"unknown mode {mode!r}")
    rec = R.MODES[mode]
    g = R.norm_grade(grade) if grade is not None else None
    if grade is not None and g is None:
        raise ValueError(f"unknown grade {grade!r}")
    if g is not None and g not in rec["grades"]:
        raise ValueError(f"{mode} is not on grade for {g}")
    pics = list(allowed_pictures) if allowed_pictures else None
    words = list(allowed_words) if allowed_words else None
    if rec["picture_policy"].get("one_word_name") and pics:
        pics = one_word_pictures(pics)
    params = _object_schema(rec["fields"], pics, words)
    direction = R.direction_for(mode, g or rec["grades"][0])
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": f"iTPT v2 activity: {mode}",
        "type": "object",
        "properties": {
            "type": {"const": rec["activity_type"]},
            "mode": {"const": mode},
            "instr": {"type": "string", "const": direction} if direction and "{" not in direction else {"type": "string"},
            "params": params,
        },
        "required": ["type", "params"],
        "additionalProperties": True,
        "x-v2": {
            "template": rec["template"],
            "mode": mode,
            "grade": g,
            "grades": list(rec["grades"]),
            "direction": direction,
            "response": list(rec["response"]),
            "answer_rule": rec["answer_rule"],
            "key_rule": rec["key_rule"],
            "picture_policy": rec["picture_policy"],
            "number_cap": R.NUMBER_CAP.get(g) if g else None,
            "store": store,
            "allowed_pictures": pics,
            "allowed_words": words,
        },
    }
    return schema


def packet_schema(modes_grades: list[tuple[str, str]], allowed_pictures=None, allowed_words=None) -> dict:
    """Schema for a packet: activities in blueprint order, each constrained to its own mode schema."""
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": {
            "grade": {"type": "string"},
            "activities": {
                "type": "array",
                "minItems": len(modes_grades),
                "maxItems": len(modes_grades),
                "prefixItems": [build_schema(m, g, allowed_pictures, allowed_words) for m, g in modes_grades],
            },
        },
        "required": ["grade", "activities"],
    }


def one_word_pictures(pictures) -> list:
    names = picture_names()
    out = []
    for p in pictures:
        n = names.get(p)
        if n and " " not in n.strip():
            out.append(p)
    return out


_NAMES_CACHE: dict | None = None


def picture_names() -> dict:
    """mstheme.NAMES (read-only). Empty when the v1 toolkit is not importable."""
    global _NAMES_CACHE
    if _NAMES_CACHE is None:
        try:
            from oakwonder.mstheme import NAMES  # type: ignore
            _NAMES_CACHE = dict(NAMES)
        except Exception:
            try:
                from tools.oakwonder.mstheme import NAMES  # type: ignore
                _NAMES_CACHE = dict(NAMES)
            except Exception:
                _NAMES_CACHE = {}
    return _NAMES_CACHE


def store_allowed_lists(picture_pool=None, word_pool=None, store: str | None = None,
                        picture_salt: str = "pictures", word_salt: str = "words",
                        include_rest: bool = False) -> tuple[list, list]:
    """Per-store allowed picture / word lists via common.store_slice (primary slice), or store_prefer when
    include_rest is True (primary slice first, then the rest). Read-only use of v1 helpers."""
    try:
        from oakwonder import common as C  # type: ignore
    except Exception:
        from tools.oakwonder import common as C  # type: ignore

    def pick(pool, salt):
        pool = list(pool or [])
        if not pool:
            return []
        if include_rest:
            return list(C.store_prefer(pool, salt, store))
        primary, _rest = C.store_slice(pool, salt, store)
        return list(primary)

    return pick(picture_pool, picture_salt), pick(word_pool, word_salt)


# ---- structural checking -------------------------------------------------------------------------------------
def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def check_value(spec: dict, value, path: str, out: list) -> None:
    """Append (path, code, message) for structural violations of a field spec."""
    t = spec["type"]
    if t == "int":
        if not _is_int(value):
            out.append((path, "type", f"expected integer, got {type(value).__name__}"))
            return
    elif t == "number":
        if not _is_num(value):
            out.append((path, "type", f"expected number, got {type(value).__name__}"))
            return
    elif t in ("str", "picture", "word"):
        if not isinstance(value, str):
            out.append((path, "type", f"expected string, got {type(value).__name__}"))
            return
        if t != "str" and not value.strip():
            out.append((path, "empty", f"{t} is empty"))
            return
    elif t == "bool":
        if not isinstance(value, bool):
            out.append((path, "type", f"expected boolean, got {type(value).__name__}"))
    elif t == "list":
        if not isinstance(value, list):
            out.append((path, "type", f"expected list, got {type(value).__name__}"))
            return
        if spec.get("min_items") and len(value) < spec["min_items"]:
            out.append((path, "too_few", f"needs at least {spec['min_items']} item(s), has {len(value)}"))
        if spec.get("max_items") and len(value) > spec["max_items"]:
            out.append((path, "too_many", f"allows at most {spec['max_items']} item(s), has {len(value)}"))
        for i, v in enumerate(value):
            check_value(spec["items"], v, f"{path}[{i}]", out)
        return
    elif t == "object" and "fields" in spec:
        check_object(spec["fields"], value, path, out)
        return
    elif t == "int_or_str":
        if not (_is_int(value) or isinstance(value, str)):
            out.append((path, "type", "expected integer or string"))
    elif t == "int_or_obj":
        if not (_is_int(value) or isinstance(value, dict)):
            out.append((path, "type", "expected integer or object"))
    elif t in ("word_or_obj", "sentence_or_obj"):
        if not (isinstance(value, (str, dict))):
            out.append((path, "type", "expected string or object"))
        elif isinstance(value, str) and not value.strip():
            out.append((path, "empty", "empty text"))
    elif t == "row_or_obj":
        if not isinstance(value, (list, dict)):
            out.append((path, "type", "expected list or object"))
    elif t == "picture_or_list":
        if not isinstance(value, (str, list)):
            out.append((path, "type", "expected picture or list of pictures"))
    elif t == "grid_or_int":
        if not isinstance(value, (list, int)) or isinstance(value, bool):
            out.append((path, "type", "expected grid or integer"))
    elif t == "passage":
        if not isinstance(value, (str, list)):
            out.append((path, "type", "expected passage text or list of sentences"))
    elif t == "question":
        if not isinstance(value, dict):
            out.append((path, "type", "expected question object"))
    if "enum" in spec and value not in spec["enum"]:
        out.append((path, "enum", f"{value!r} is not one of {spec['enum']}"))
    if _is_num(value):
        if "min" in spec and value < spec["min"]:
            out.append((path, "range", f"{value} is below minimum {spec['min']}"))
        if "max" in spec and value > spec["max"]:
            out.append((path, "range", f"{value} is above maximum {spec['max']}"))


def check_object(fields: dict, value, path: str, out: list) -> None:
    if not isinstance(value, dict):
        out.append((path, "type", f"expected object, got {type(value).__name__}"))
        return
    for name, spec in fields.items():
        if name not in value or value[name] is None:
            if spec.get("required"):
                out.append((f"{path}.{name}" if path else name, "missing", f"required field {name!r} is missing"))
            continue
        check_value(spec, value[name], f"{path}.{name}" if path else name, out)
