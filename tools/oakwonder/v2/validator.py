"""iTPT v2 engine - fast in-process schema + semantic validator (Milestone 1).

validate_packet(content, ...) -> list of {activity_index, mode, field, code, message, severity}
validate_activity(activity, grade, index, ...) -> same

Checks: activity type mapping (unsupported / off-grade, never swapped), required fields and types, grade number
bounds, allowed picture / word enums, answer correctness and answerability, picture-name rules (one-word names for
labeling), multi-word sentence-to-picture matching, non-empty choices, key answers, canonical direction parity.

severity 'error' blocks; severity 'legacy' marks a legacy alias / legacy shape that Milestone 2 normalizes (reported
separately, not a content fault). Read-only: never mutates the content it validates.
"""
from __future__ import annotations

import re

from . import registry as R
from . import schemas as S

PREK_RESPONSES = {"circle", "trace", "color", "match", "connect", "count", "sort", "order", "compare", "circle_or_write",
                  "cross_out", "find", "copy", "guarded"}

# legacy param keys -> canonical key (same meaning). Reported as legacy_alias.
LEGACY_KEYS = {
    "count_and_circle": {"groups": "items"},
    "trace_numbers": {"items": "numbers"},
    "trace_sentences": {"items": "sentences"},
    "dot_to_dot": {"picture": "art"},
    "fill_in_the_blank": {"word_bank": "bank"},
    "label_picture": {"bank": "word_bank", "words": "word_bank"},
    "find_and_color": {"find": "target_art", "distractors": "others"},
    "word_search": {"bank": "word_bank"},
    "read_bar_graph": {"graph_title": "title"},
}

ART_KEYS = {"art", "art_b", "art_a", "left_art", "right_art", "target_art", "start_art", "end_art", "ref_art",
            "cue_art", "small_art", "picture", "find", "scene"}
ART_LIST_KEYS = {"others", "distractors", "grid", "seq"}
WORD_KEYS = {"word", "answer", "label"}

COINS = {"p": 1, "penny": 1, "pennies": 1, "n": 5, "nickel": 5, "nickels": 5, "d": 10, "dime": 10, "dimes": 10,
         "q": 25, "quarter": 25, "quarters": 25, "h": 50, "half": 50, "half-dollar": 50, "dollar": 100, "$1": 100}

SHAPES = {"circle", "square", "triangle", "rectangle", "oval", "heart", "star", "diamond", "rhombus", "pentagon",
          "hexagon", "octagon", "semicircle", "crescent"}
POSITIONS = {"above", "below", "beside", "next to", "behind", "in front of", "in", "on", "under", "inside",
             "outside", "over", "near", "between", "left", "right", "on top of", "in front", "around"}


def _err(idx, mode, field, code, message, severity="error"):
    return {"activity_index": idx, "mode": mode, "field": field, "code": code, "message": message, "severity": severity}


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _as_int(v):
    if _is_int(v):
        return v
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, str) and re.fullmatch(r"\s*-?\d+\s*", v):
        return int(v)
    return None


def _norm_text(s) -> str:
    return " ".join(str(s or "").lower().replace("’", "'").split())


def _word_of(x):
    if isinstance(x, str):
        return x
    if isinstance(x, dict):
        for k in ("word", "text", "label", "answer", "sentence"):
            if isinstance(x.get(k), str):
                return x[k]
    return None


def _items(p, *keys):
    for k in keys:
        v = p.get(k)
        if isinstance(v, list):
            return v
    return []


def _dicts(lst):
    return [x for x in lst if isinstance(x, dict)]


# ---- picture collection ------------------------------------------------------------------------------------
def pictures_in(params, policy) -> list[tuple[str, str]]:
    """(field path, picture key) for picture fields the mode draws."""
    out: list[tuple[str, str]] = []

    def walk(o, path, key=None):
        if isinstance(o, dict):
            for k, v in o.items():
                walk(v, f"{path}.{k}" if path else k, k)
        elif isinstance(o, list):
            for i, v in enumerate(o):
                if isinstance(v, str) and key in ART_LIST_KEYS and policy.get("fields") and any(
                        f.endswith("[]") and key in f for f in policy["fields"]):
                    out.append((f"{path}[{i}]", v))
                elif isinstance(v, str) and key in ("art",) and "art[]" in policy.get("fields", []):
                    out.append((f"{path}[{i}]", v))
                else:
                    walk(v, f"{path}[{i}]", key)
        elif isinstance(o, str) and key in ART_KEYS:
            out.append((path, o))

    if policy.get("uses_pictures"):
        walk(params, "params")
    return out


def picture_name(key: str) -> str | None:
    names = S.picture_names()
    if key in names:
        return names[key]
    return None


# ---- sentence -> picture matching (multi-word aware) ---------------------------------------------------------
_STOP = {"a", "an", "the", "is", "are", "was", "were", "has", "have", "had", "of", "on", "in", "at", "to", "and",
         "with", "it", "its", "this", "that", "my", "his", "her", "their"}


def _tokens(s: str) -> list[str]:
    return re.findall(r"[a-z']+", _norm_text(s))


def _singular(w: str) -> str:
    if len(w) > 3 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 3 and w.endswith("es") and not w.endswith("ses"):
        return w[:-2]
    if len(w) > 2 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def name_candidates(pic: str, label: str | None = None) -> set[str]:
    c = set()
    n = picture_name(pic)
    if n:
        c.add(_norm_text(n))
    if label:
        c.add(_norm_text(label))
    base = re.sub(r"^(cvc_|pic_)", "", str(pic or ""))
    base = re.sub(r"pic$", "", base) if base.startswith("cvc_") else base
    c.add(_norm_text(base.replace("_", " ")))
    return {x for x in c if x}


def sentence_names_picture(sentence: str, pic: str, label: str | None = None) -> bool:
    toks = [_singular(t) for t in _tokens(sentence)]
    joined = " " + " ".join(toks) + " "
    raw = " " + " ".join(_tokens(sentence)) + " "
    for cand in name_candidates(pic, label):
        ct = [_singular(t) for t in _tokens(cand)]
        if not ct:
            continue
        phrase = " " + " ".join(ct) + " "
        if phrase in joined or (" " + cand + " ") in raw:
            return True
        head = ct[-1]
        if head not in _STOP and len(head) > 2 and (" " + head + " ") in joined:
            return True
    return False


# ---- word problems -------------------------------------------------------------------------------------------
def word_problem_expected(story: str):
    """Expected answer for a simple one-step join / separate story, or None when not safely decidable."""
    s = _norm_text(story)
    nums = [int(x) for x in re.findall(r"\b\d+\b", s)]
    if len(nums) != 2:
        return None
    if len(re.findall(r"[.!?]", s.rstrip(".!?"))) > 2:
        return None  # multi-step
    if re.search(r"\b(each|every|times|groups? of|rows? of|share|equally|left over|how many more|fewer|compare|some)\b", s):
        if re.search(r"\bsome\b", s) and re.search(r"in all|altogether", s):
            a, b = nums
            return max(a, b) - min(a, b)
        return None
    a, b = nums
    take = re.search(r"\b(left|gave away|gives away|give away|sold|eats?|ate|loses?|lost|flew away|fly away|flew off|took|used|spent|eaten|gets eaten|get eaten|away)\b", s)
    join = re.search(r"\b(in all|altogether|more|adds?|added|brings?|gets?|buys?|finds?|found|came|together)\b", s)
    if join and join.group(0) == "more" and re.search(r"how many more|more\b[^.?]*\b(needed|need)", s):
        join = None
    if take and not join:
        return a - b if a >= b else None
    if join and not take:
        return a + b
    if re.search(r"\bsome\b", s) and re.search(r"in all|altogether", s):
        return max(a, b) - min(a, b)
    return None


# ---- direction parity ----------------------------------------------------------------------------------------
def _direction_problems(activity: dict, mode: str, grade: str) -> list[str]:
    ins = " ".join(str(activity.get("instr") or activity.get("instruction") or "").split())
    canon = R.direction_for(mode, grade, activity.get("params") if isinstance(activity.get("params"), dict) else {})
    if not ins:
        return ["no direction is given"]
    if canon and _norm_text(ins).rstrip(".") == _norm_text(canon).rstrip("."):
        return []
    t = R.MODES[mode]["activity_type"]
    try:
        from oakwonder import task_contract as TC  # type: ignore
    except Exception:
        try:
            from tools.oakwonder import task_contract as TC  # type: ignore
        except Exception:
            TC = None
    if TC is not None and t in getattr(TC, "CONTRACTS", {}):
        probe = dict(activity)
        probe["type"] = t
        probe["instr"] = ins
        probs = list(TC.problems(probe))
        # PreK compare_quantities circles the larger group instead of writing a symbol
        if t == "compare_quantities" and grade == "prek" and re.search(r"\bcircl", ins.lower()):
            probs = [x for x in probs if "symbol" not in x and "circle a group" not in x]
        return probs
    if not canon:
        return []
    # science / puzzles: require the response verb of the canonical direction
    verbs = {"circle": r"circl", "write": r"writ|label", "match": r"line|match", "sort": r"sort|group", "order": r"order|1, 2"}
    low = ins.lower()
    for resp in R.MODES[mode]["response"]:
        rx = verbs.get(resp)
        if rx and not re.search(rx, low):
            return [f"does not state the canonical task: {canon!r}"]
    return []


# ---- semantic checks per activity type -----------------------------------------------------------------------
class Ctx:
    def __init__(self, idx, mode, grade, out, legacy_ok):
        self.idx, self.mode, self.grade, self.out, self.legacy_ok = idx, mode, grade, out, legacy_ok

    def e(self, field, code, msg, severity="error"):
        self.out.append(_err(self.idx, self.mode, field, code, msg, severity))


def _check_answer(c: Ctx, field, given, expected):
    g = _as_int(given)
    if given is None or expected is None:
        return
    if g is None:
        c.e(field, "answer_type", f"answer {given!r} is not a number")
    elif g != expected:
        c.e(field, "wrong_answer", f"answer {given!r} should be {expected}")


def _check_answers_list(c: Ctx, p, expected: list):
    ans = p.get("answers")
    if isinstance(ans, list) and ans and all(_as_int(x) is not None for x in ans) and expected:
        got = [_as_int(x) for x in ans]
        if got != expected[:len(got)] or len(got) != len(expected):
            c.e("params.answers", "wrong_answer", f"answers {got} should be {expected}")


def _grade_numbers(c: Ctx, p, keys, cap=None, legacy_cap=None):
    g = c.grade
    cap = R.NUMBER_CAP[g] if cap is None else cap
    legacy_cap = R.LEGACY_NUMBER_CAP[g] if legacy_cap is None else legacy_cap

    def walk(o, path):
        if isinstance(o, dict):
            for k, v in o.items():
                if k in keys:
                    vals = v if isinstance(v, list) else [v]
                    for j, x in enumerate(vals):
                        n = _as_int(x)
                        if n is None:
                            continue
                        fp = f"{path}.{k}" + (f"[{j}]" if isinstance(v, list) else "")
                        if n < 0:
                            c.e(fp, "grade_bound", f"{n} is negative")
                        elif n > legacy_cap:
                            c.e(fp, "grade_bound", f"{n} is above the {g} limit {legacy_cap}")
                        elif n > cap:
                            c.e(fp, "grade_bound_legacy", f"{n} is above the {g} new-page limit {cap} (within legacy {legacy_cap})",
                                "warning")
                walk(v, f"{path}.{k}")
        elif isinstance(o, list):
            for i, v in enumerate(o):
                walk(v, f"{path}[{i}]")

    walk(p, "params")


def _sem_count_and_circle(c, p):
    items = _items(p, "items", "groups")
    if not items:
        c.e("params.items", "missing", "no count items")
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            c.e(f"params.items[{i}]", "type", "item is not an object")
            continue
        cnt = _as_int(it.get("count"))
        if cnt is None:
            c.e(f"params.items[{i}].count", "missing", "count missing")
            continue
        ch = it.get("choices")
        if not isinstance(ch, list) or not ch:
            c.e(f"params.items[{i}].choices", "missing_choices", "count-and-circle item has no choices")
            continue
        vals = [_as_int(x) for x in ch]
        if cnt not in vals:
            c.e(f"params.items[{i}].choices", "answer_not_in_choices", f"count {cnt} is not among choices {ch}")
        if len(set(vals)) != len(vals):
            c.e(f"params.items[{i}].choices", "duplicate_choices", f"choices {ch} repeat")
        cap = R.CHOICE_CAP[c.grade]
        for v in vals:
            if v is not None and v > R.LEGACY_NUMBER_CAP[c.grade]:
                c.e(f"params.items[{i}].choices", "grade_bound", f"choice {v} above {c.grade} limit")
            elif v is not None and v > cap:
                c.e(f"params.items[{i}].choices", "grade_bound_legacy", f"choice {v} above {c.grade} choice limit {cap}", "warning")
    _grade_numbers(c, {"items": items}, {"count"})


def _sem_count_write(c, p):
    exp = []
    for i, it in enumerate(_dicts(_items(p, "items"))):
        cnt = _as_int(it.get("count"))
        _check_answer(c, f"params.items[{i}].answer", it.get("answer"), cnt)
        exp.append(cnt)
    _check_answers_list(c, p, exp)
    _grade_numbers(c, p, {"count", "answer"})


def _sem_ten_frames(c, p):
    _sem_count_write(c, p)
    for i, it in enumerate(_dicts(_items(p, "items"))):
        cnt = _as_int(it.get("count"))
        if cnt is not None and cnt > 20:
            c.e(f"params.items[{i}].count", "range", f"ten frames hold at most 20, got {cnt}")


def _sem_trace_numbers(c, p):
    nums = p.get("numbers")
    vals = []
    if isinstance(nums, list):
        for x in nums:
            vals.append(_as_int(x if not isinstance(x, dict) else x.get("number")))
    elif isinstance(p.get("items"), list):
        for x in p["items"]:
            vals.append(_as_int(x.get("number") if isinstance(x, dict) else x))
    else:
        c.e("params.numbers", "missing", "no numbers to trace")
        return
    if not vals:
        c.e("params.numbers", "missing", "no numbers to trace")
    for i, v in enumerate(vals):
        if v is None:
            c.e(f"params.numbers[{i}]", "type", "trace number is not a numeral")
    _grade_numbers(c, {"n": [v for v in vals if v is not None]}, {"n"})


def _sem_trace_shapes(c, p):
    for i, s in enumerate(p.get("shapes") or []):
        if isinstance(s, dict):
            s = s.get("shape")
        if not isinstance(s, str) or s.strip().lower().replace(" ", "_") not in SHAPES:
            c.e(f"params.shapes[{i}]", "unknown_shape", f"unknown shape {s!r}")


def _sem_dot_to_dot(c, p):
    dots = p.get("dots")
    cap = R.DOTS_CAP[c.grade]
    if isinstance(dots, list) and dots:
        ns = sorted(n for n in (_as_int(d.get("n")) if isinstance(d, dict) else None for d in dots) if n is not None)
        if ns != list(range(1, len(dots) + 1)):
            c.e("params.dots", "answerability", f"dots are not numbered 1..{len(dots)}: {ns}")
        n = len(dots)
    else:
        n = _as_int(p.get("max_num"))
        if not (p.get("picture") or p.get("art")):
            c.e("params.art", "missing", "dot-to-dot has no picture")
    if n is not None and n > cap:
        c.e("params.max_num", "grade_bound", f"{n} dots is above the {c.grade} dot cap {cap}")


def _sem_words_list(c, p, key="words"):
    ws = p.get(key)
    if not isinstance(ws, list) or not ws:
        c.e(f"params.{key}", "missing", f"no {key}")
        return
    for i, w in enumerate(ws):
        t = _word_of(w)
        if not t or not str(t).strip():
            c.e(f"params.{key}[{i}]", "empty", "empty word")


def _sem_trace_sentences(c, p):
    ss = _items(p, "sentences", "items")
    if not ss:
        c.e("params.sentences", "missing", "no sentences to trace")
    for i, s in enumerate(ss):
        t = s if isinstance(s, str) else (s.get("sentence") or s.get("text") if isinstance(s, dict) else None)
        if not t or not str(t).strip():
            c.e(f"params.sentences[{i}]", "empty", "empty sentence")


def _sem_compare(c, p):
    for i, it in enumerate(_dicts(_items(p, "items"))):
        l, r = _as_int(it.get("left_count")), _as_int(it.get("right_count"))
        if l is None or r is None:
            c.e(f"params.items[{i}]", "missing", "left_count / right_count missing")
            continue
        sym = "<" if l < r else ">" if l > r else "="
        a = it.get("answer")
        if isinstance(a, str) and a.strip():
            aa = a.strip().lower()
            ok = {sym}
            if sym == ">":
                ok |= {"left", "more left"}
            if sym == "<":
                ok |= {"right", "more right"}
            if aa not in ok:
                c.e(f"params.items[{i}].answer", "wrong_answer", f"answer {a!r} should be {sym!r}")
    _grade_numbers(c, p, {"left_count", "right_count"})


def _sem_bigger(c, p):
    for i, it in enumerate(_dicts(_items(p, "items"))):
        bs = str(it.get("bigger_side") or "").lower()
        if bs not in ("left", "right"):
            c.e(f"params.items[{i}].bigger_side", "answerability", f"bigger_side {it.get('bigger_side')!r} is not left/right")


def _sem_order_by_size(c, p):
    for i, it in enumerate(_dicts(_items(p, "items"))):
        o = it.get("order")
        if isinstance(o, list) and o:
            vals = [_as_int(x) for x in o]
            if sorted(v for v in vals if v is not None) != list(range(len(o))) and \
                    sorted(v for v in vals if v is not None) != list(range(1, len(o) + 1)):
                c.e(f"params.items[{i}].order", "answerability", f"order {o} is not a permutation of the sizes")


def _pattern_next(seq):
    n = len(seq)
    for u in range(1, n // 2 + 1):
        unit = seq[:u]
        if all(seq[i] == unit[i % u] for i in range(n)) and len(set(unit)) > 1:
            return unit[n % u]
    return None


def _sem_pattern(c, p):
    for i, row in enumerate(_dicts(_items(p, "rows"))):
        seq = row.get("seq") or []
        ch = row.get("choices")
        ans = row.get("answer")
        if not isinstance(ch, list) or len(ch) < 2:
            c.e(f"params.rows[{i}].choices", "missing_choices", "pattern row has fewer than two choices")
        elif len(set(map(str, ch))) != len(ch):
            c.e(f"params.rows[{i}].choices", "duplicate_choices", f"choices {ch} repeat")
        if ans is None:
            c.e(f"params.rows[{i}].answer", "missing", "pattern answer missing")
            continue
        if isinstance(ch, list) and ch and ans not in ch:
            c.e(f"params.rows[{i}].answer", "answer_not_in_choices", f"answer {ans!r} not in choices {ch}")
        nxt = _pattern_next(list(seq)) if isinstance(seq, list) else None
        if nxt is None and isinstance(seq, list) and len(seq) >= 2:
            # the answer may already be drawn as the last element ("what comes next" shown solved) -> skip
            nxt2 = _pattern_next(list(seq[:-1]))
            if nxt2 is not None and seq[-1] == ans:
                nxt = ans
        if nxt is not None and nxt != ans:
            c.e(f"params.rows[{i}].answer", "wrong_answer", f"pattern continues with {nxt!r}, answer says {ans!r}")
        elif nxt is None and isinstance(seq, list) and seq:
            c.e(f"params.rows[{i}].seq", "answerability", f"sequence {seq} is not a repeating pattern", "warning")


def _sem_category_sort(c, p):
    cats = [str(x) for x in (p.get("categories") or [])]
    used = set()
    for i, it in enumerate(_dicts(_items(p, "items"))):
        cat = it.get("category")
        if cat is None and it.get("answer") is not None and str(it.get("answer")) in cats:
            cat = it.get("answer")
            c.e(f"params.items[{i}].answer", "legacy_alias", "legacy key 'answer' for 'category'", "legacy")
        if cat is None:
            c.e(f"params.items[{i}].category", "missing", "item has no category")
        elif str(cat) not in cats:
            c.e(f"params.items[{i}].category", "wrong_answer", f"category {cat!r} is not one of {cats}")
        else:
            used.add(str(cat))
    for cat in cats:
        if cat not in used:
            c.e("params.categories", "answerability", f"category {cat!r} has no items", "warning")


def _sem_match_same(c, p):
    art = p.get("art")
    if isinstance(art, list):
        if len(set(map(str, art))) != len(art):
            c.e("params.art", "answerability", "matching pictures repeat, so a match is ambiguous")
        o = p.get("order")
        if isinstance(o, list) and o and sorted(_as_int(x) for x in o if _as_int(x) is not None) not in (
                list(range(len(art))), list(range(1, len(art) + 1))):
            c.e("params.order", "answerability", f"order {o} is not a permutation")
    else:
        c.e("params.art", "missing", "match_same needs a list of pictures")


def _sem_find_and_color(c, p):
    target = p.get("target_art") or p.get("find")
    if not target:
        c.e("params.target_art", "missing", "no target picture")
    others = p.get("others") or p.get("distractors") or []
    if target and isinstance(others, list) and target in others:
        c.e("params.others", "answerability", f"target {target!r} is also a distractor")
    cnt = _as_int(p.get("count"))
    grid = p.get("grid")
    if isinstance(grid, list) and grid and target:
        n = sum(1 for x in grid if x == target)
        if cnt is not None and n != cnt:
            c.e("params.count", "wrong_answer", f"grid holds {n} targets, count says {cnt}")
    if cnt is None:
        c.e("params.count", "missing", "count missing")
    _check_answer(c, "params.answer", p.get("answer"), cnt)
    for key in ("choices", "answer_choices"):
        ch = p.get(key)
        if isinstance(ch, list):
            if not ch:
                c.e(f"params.{key}", "missing_choices", "empty choices")
            elif cnt is not None and cnt not in [_as_int(x) for x in ch]:
                c.e(f"params.{key}", "answer_not_in_choices", f"count {cnt} not in choices {ch}")


def _sem_addition(c, p):
    exp = []
    for i, it in enumerate(_dicts(_items(p, "items"))):
        a, b = _as_int(it.get("a")), _as_int(it.get("b"))
        if a is None or b is None:
            c.e(f"params.items[{i}]", "missing", "a / b missing")
            exp.append(None)
            continue
        _check_answer(c, f"params.items[{i}].answer", it.get("answer"), a + b)
        exp.append(a + b)
        s = a + b
        if s > R.LEGACY_NUMBER_CAP[c.grade]:
            c.e(f"params.items[{i}]", "grade_bound", f"sum {s} above {c.grade} limit")
        elif s > R.NUMBER_CAP[c.grade]:
            c.e(f"params.items[{i}]", "grade_bound_legacy", f"sum {s} above {c.grade} new-page limit", "warning")
    if all(x is not None for x in exp):
        _check_answers_list(c, p, exp)
    _grade_numbers(c, p, {"a", "b"})


def _sem_subtraction(c, p):
    exp = []
    for i, it in enumerate(_dicts(_items(p, "items"))):
        t, k = _as_int(it.get("total")), _as_int(it.get("take_away", it.get("crossout", it.get("crossed_out"))))
        if "take_away" not in it and ("crossout" in it or "crossed_out" in it):
            c.e(f"params.items[{i}].crossout", "legacy_alias", "legacy key 'crossout' for 'take_away'", "legacy")
        if t is None or k is None:
            c.e(f"params.items[{i}]", "missing", "total / take_away missing")
            exp.append(None)
            continue
        if k > t:
            c.e(f"params.items[{i}]", "answerability", f"take_away {k} is more than total {t}")
        _check_answer(c, f"params.items[{i}].answer", it.get("answer"), t - k)
        exp.append(t - k)
    if all(x is not None for x in exp):
        _check_answers_list(c, p, exp)
    _grade_numbers(c, p, {"total", "take_away"})


def _sem_bonds(c, p):
    for i, it in enumerate(_dicts(_items(p, "items"))):
        if "part" in it and "part1" not in it and "part2" not in it:
            w, a = _as_int(it.get("whole")), _as_int(it.get("part"))
            c.e(f"params.items[{i}].part", "legacy_alias", "legacy key 'part' (one known part)", "legacy")
            if w is None or a is None:
                c.e(f"params.items[{i}]", "missing", "whole / part missing")
                continue
            if a > w:
                c.e(f"params.items[{i}]", "answerability", f"part {a} is larger than whole {w}")
            _check_answer(c, f"params.items[{i}].answer", it.get("answer"), w - a)
            continue
        w, a, b = _as_int(it.get("whole")), _as_int(it.get("part1")), _as_int(it.get("part2"))
        blanks = [k for k, v in (("whole", w), ("part1", a), ("part2", b)) if v is None]
        if len(blanks) == 1 and all(k in it for k in ("whole", "part1", "part2")):
            # the blank is the missing value the child writes
            miss = it.get("missing") or blanks[0]
            if miss != blanks[0]:
                c.e(f"params.items[{i}].missing", "wrong_answer", f"blank is {blanks[0]} but missing says {miss}")
            if blanks[0] == "whole":
                w = a + b
            elif blanks[0] == "part1":
                a = w - b
            else:
                b = w - a
            if min(w, a, b) < 0:
                c.e(f"params.items[{i}]", "answerability", "bond has a negative part")
            if it.get("answer") is not None:
                _check_answer(c, f"params.items[{i}].answer", it.get("answer"), {"whole": w, "part1": a, "part2": b}[blanks[0]])
            _grade_numbers(c, {"w": w}, {"w"})
            continue
        if None in (w, a, b):
            c.e(f"params.items[{i}]", "missing", "whole / part1 / part2 missing")
            continue
        if a + b != w:
            c.e(f"params.items[{i}]", "wrong_answer", f"part1 {a} + part2 {b} != whole {w}")
        miss = it.get("missing")
        if it.get("answer") is not None and miss in ("whole", "part1", "part2"):
            _check_answer(c, f"params.items[{i}].answer", it.get("answer"), {"whole": w, "part1": a, "part2": b}[miss])
    _grade_numbers(c, p, {"whole"})


def _sem_number_line(c, p):
    mx = _as_int(p.get("max_num"))
    exp = []
    for i, it in enumerate(_dicts(_items(p, "items"))):
        a, b = _as_int(it.get("a")), _as_int(it.get("b"))
        op = str(it.get("op") or "+").lower()
        if a is None or b is None:
            c.e(f"params.items[{i}]", "missing", "a / b missing")
            exp.append(None)
            continue
        res = a - b if op in ("-", "subtract") else a + b
        if res < 0:
            c.e(f"params.items[{i}]", "answerability", f"{a} - {b} is negative")
        if mx is not None and max(a, b, res) > mx:
            c.e(f"params.items[{i}]", "answerability", f"{max(a, b, res)} is beyond the number line max {mx}")
        _check_answer(c, f"params.items[{i}].answer", it.get("answer"), res)
        exp.append(res)
    if all(x is not None for x in exp):
        _check_answers_list(c, p, exp)


def _sem_missing_numbers(c, p):
    rows = p.get("rows") or []
    answers = p.get("answers") if isinstance(p.get("answers"), list) else []
    for i, row in enumerate(rows):
        nums = row.get("numbers") if isinstance(row, dict) else row
        if not isinstance(nums, list) or len(nums) < 3:
            c.e(f"params.rows[{i}]", "type", "row is not a list of numbers")
            continue
        known = [(j, _as_int(x)) for j, x in enumerate(nums) if x is not None]
        if len(known) < 2:
            c.e(f"params.rows[{i}]", "answerability", "row has fewer than two given numbers")
            continue
        (j0, v0), (j1, v1) = known[0], known[1]
        if (v1 - v0) % (j1 - j0):
            c.e(f"params.rows[{i}]", "answerability", f"row {nums} is not an arithmetic sequence")
            continue
        step = (v1 - v0) // (j1 - j0)
        filled = [v0 + (j - j0) * step for j in range(len(nums))]
        bad = [(j, v) for j, v in known if filled[j] != v]
        if bad:
            c.e(f"params.rows[{i}]", "answerability", f"row {nums} is not an arithmetic sequence")
            continue
        gaps = [filled[j] for j, x in enumerate(nums) if x is None]
        if not gaps:
            c.e(f"params.rows[{i}]", "answerability", "row has no missing number", "warning")
        if i < len(answers):
            a = answers[i]
            given = a.get("missing") if isinstance(a, dict) else a
            if isinstance(given, list) and [_as_int(x) for x in given] != gaps:
                c.e(f"params.answers[{i}]", "wrong_answer", f"answers {given} should be {gaps}")
        for v in filled:
            if v > R.LEGACY_NUMBER_CAP[c.grade]:
                c.e(f"params.rows[{i}]", "grade_bound", f"{v} above {c.grade} limit")
                break


def _sem_sequence_123(c, p):
    rows = p.get("rows") or []
    if not rows:
        c.e("params.rows", "missing", "no sequence rows")
    for i, row in enumerate(rows):
        cells = row.get("pictures") if isinstance(row, dict) else row
        if not isinstance(cells, list) or len(cells) != 3:
            c.e(f"params.rows[{i}]", "answerability", "sequence row does not have three pictures")
            continue
        orders = []
        for cell in cells:
            if isinstance(cell, (list, tuple)) and len(cell) >= 2:
                orders.append(_as_int(cell[1]))
            elif isinstance(cell, dict):
                orders.append(_as_int(cell.get("order", cell.get("n"))))
        if orders and sorted(o for o in orders if o is not None) != [1, 2, 3]:
            c.e(f"params.rows[{i}]", "answerability", f"picture order numbers {orders} are not 1, 2, 3")


def _sem_tens_ones(c, p):
    for i, it in enumerate(_dicts(_items(p, "items"))):
        t, o = _as_int(it.get("tens")), _as_int(it.get("ones"))
        if (t is None or o is None) and _as_int(it.get("number")) is not None:
            n0 = _as_int(it.get("number"))
            c.e(f"params.items[{i}]", "legacy_shape", "tens/ones derived from number", "legacy")
            t, o = divmod(n0, 10)
        if t is None or o is None:
            c.e(f"params.items[{i}]", "missing", "tens / ones missing")
            continue
        if not (0 <= o <= 9):
            c.e(f"params.items[{i}].ones", "range", f"ones {o} is not 0-9")
        n = 10 * t + o
        if it.get("number") is not None and _as_int(it.get("number")) != n:
            c.e(f"params.items[{i}].number", "wrong_answer", f"number {it.get('number')} should be {n}")
        if it.get("add_tens") is not None or it.get("addend") is not None:
            at, ao = _as_int(it.get("add_tens")) or 0, _as_int(it.get("add_ones")) or 0
            addend = _as_int(it.get("addend"))
            if addend is None:
                addend = 10 * at + ao
            elif addend != 10 * at + ao and (it.get("add_tens") is not None):
                c.e(f"params.items[{i}].addend", "wrong_answer", f"addend {addend} should be {10 * at + ao}")
            if it.get("answer") is not None:
                _check_answer(c, f"params.items[{i}].answer", it.get("answer"), n + addend)
        elif it.get("answer") is not None:
            _check_answer(c, f"params.items[{i}].answer", it.get("answer"), n)


def _time_str(h, m):
    return f"{h}:{m:02d}"


def _sem_clock(c, p):
    for i, it in enumerate(_dicts(_items(p, "items"))):
        h, m = _as_int(it.get("hour")), _as_int(it.get("minute"))
        if h is None or m is None:
            c.e(f"params.items[{i}]", "missing", "hour / minute missing")
            continue
        allowed = {0, 30} if c.grade in ("k", "1") else {0, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55}
        if m not in allowed:
            c.e(f"params.items[{i}].minute", "grade_bound", f"minute {m} is not on grade for {c.grade}")
        a = it.get("answer")
        if isinstance(a, str) and a.strip():
            aa = a.strip().lower().replace(" ", "")
            ok = {_time_str(h, m)}
            if m == 0:
                ok |= {f"{h}o'clock", f"{h}:00"}
            if aa not in ok:
                c.e(f"params.items[{i}].answer", "wrong_answer", f"answer {a!r} should be {_time_str(h, m)!r}")


def _sem_money(c, p):
    exp = []
    for i, it in enumerate(_dicts(_items(p, "items"))):
        coins = it.get("coins")
        if not isinstance(coins, list) or not coins:
            c.e(f"params.items[{i}].coins", "missing", "no coins")
            exp.append(None)
            continue
        tot = 0
        for cn in coins:
            v = COINS.get(str(cn).lower()) if not _is_int(cn) else cn
            if v is None:
                c.e(f"params.items[{i}].coins", "unknown_coin", f"unknown coin {cn!r}")
                v = 0
            tot += v
        given = it.get("total", it.get("answer"))
        _check_answer(c, f"params.items[{i}].total", given, tot)
        exp.append(tot)
    if all(x is not None for x in exp):
        _check_answers_list(c, p, exp)


def _sem_length(c, p):
    exp = []
    for i, it in enumerate(_dicts(_items(p, "items"))):
        L = _as_int(it.get("length"))
        _check_answer(c, f"params.items[{i}].answer", it.get("answer"), L)
        exp.append(L)
    if all(x is not None for x in exp):
        _check_answers_list(c, p, exp)


def _sem_arrays(c, p):
    exp = []
    for i, it in enumerate(_dicts(_items(p, "items"))):
        r, k = _as_int(it.get("rows")), _as_int(it.get("cols"))
        if r is None or k is None:
            c.e(f"params.items[{i}]", "missing", "rows / cols missing")
            exp.append(None)
            continue
        tot = r * k
        _check_answer(c, f"params.items[{i}].total", it.get("total"), tot)
        rep = it.get("repeated")
        if isinstance(rep, str) and rep.strip():
            parts = [int(x) for x in re.findall(r"\d+", rep)]
            if parts and not ((set(parts) == {k} and len(parts) == r) or (set(parts) == {r} and len(parts) == k)):
                c.e(f"params.items[{i}].repeated", "wrong_answer", f"repeated addition {rep!r} does not match {r} x {k}")
        exp.append(tot)
    if all(x is not None for x in exp):
        _check_answers_list(c, p, exp)


def _sem_picture_graph(c, p):
    cats = _dicts(p.get("categories") or [])
    if len(cats) < 2:
        c.e("params.categories", "missing", "picture graph needs at least two categories")
        return
    counts = {str(x.get("label") or x.get("art")): _as_int(x.get("count")) for x in cats}
    for x in cats:
        if x.get("count") is None:
            c.e("params.categories", "missing", "graph category has no count")
    vals = [v for v in counts.values() if v is not None]
    if not vals:
        return
    for key, fn, pick in (("most", max, "largest"), ("least", min, "smallest")):
        want = p.get(key)
        if isinstance(p.get("answers"), dict) and want is None:
            want = p["answers"].get(key)
        if isinstance(want, str) and want:
            target = fn(vals)
            winners = [k for k, v in counts.items() if v == target]
            if len(winners) > 1:
                c.e(f"params.{key}", "answerability", f"{key} is tied between {winners}")
            elif _norm_text(want) not in {_norm_text(w) for w in winners} and _norm_text(want) not in {
                    _norm_text(x.get("art")) for x in cats if str(x.get("label")) in winners}:
                c.e(f"params.{key}", "wrong_answer", f"{key} {want!r} should be {winners}")


def _sem_bar_graph(c, p):
    cats = _dicts(p.get("categories") or [])
    vals = {str(x.get("label")).lower(): _as_int(x.get("value")) for x in cats}
    nums = [v for v in vals.values() if v is not None]
    for i, q in enumerate(p.get("questions") or []):
        if not isinstance(q, dict):
            c.e(f"params.questions[{i}]", "type", "question is not an object")
            continue
        if q.get("answer") in (None, ""):
            c.e(f"params.questions[{i}].answer", "missing_answer", "graph question has no answer")
            continue
        qt = _norm_text(q.get("q") or q.get("question"))
        ans = q.get("answer")
        if not nums:
            continue
        if "most" in qt:
            top = max(nums)
            winners = [k for k, v in vals.items() if v == top]
            if _norm_text(ans) not in winners and _as_int(ans) != top and not any(
                    re.search(r"\b" + re.escape(w) + r"\b", _norm_text(ans)) for w in winners):
                c.e(f"params.questions[{i}].answer", "wrong_answer", f"most should be {winners}, answer {ans!r}")
        elif "fewest" in qt or "least" in qt:
            bot = min(nums)
            winners = [k for k, v in vals.items() if v == bot]
            if _norm_text(ans) not in winners and _as_int(ans) != bot and not any(
                    re.search(r"\b" + re.escape(w) + r"\b", _norm_text(ans)) for w in winners):
                c.e(f"params.questions[{i}].answer", "wrong_answer", f"fewest should be {winners}, answer {ans!r}")
        elif "in all" in qt or "altogether" in qt or "total" in qt:
            named = [k for k in vals if re.search(r"\b" + re.escape(k.rstrip("s")) + r"s?\b", qt)]
            if len(named) >= 2 and not re.search(r"\b(every|each|all the)", qt):
                sub = sum(vals[k] for k in named)
                if _as_int(ans) is not None and _as_int(ans) != sub:
                    c.e(f"params.questions[{i}].answer", "wrong_answer", f"{' + '.join(named)} = {sub}, answer {ans!r}")
            elif _as_int(ans) is not None and _as_int(ans) != sum(nums):
                c.e(f"params.questions[{i}].answer", "wrong_answer", f"total should be {sum(nums)}, answer {ans!r}")
        elif "how many more" in qt or "how many fewer" in qt:
            named = [k for k in vals if re.search(r"\b" + re.escape(k.rstrip("s")) + r"s?\b", qt)]
            if len(named) == 2 and _as_int(ans) is not None:
                diff = abs(vals[named[0]] - vals[named[1]])
                if _as_int(ans) != diff:
                    c.e(f"params.questions[{i}].answer", "wrong_answer", f"difference should be {diff}, answer {ans!r}")
        elif qt.startswith("how many"):
            named = [k for k in vals if re.search(r"\b" + re.escape(k.rstrip("s")) + r"s?\b", qt)]
            if len(named) == 1 and _as_int(ans) is not None and _as_int(ans) != vals[named[0]]:
                c.e(f"params.questions[{i}].answer", "wrong_answer", f"{named[0]} has {vals[named[0]]}, answer {ans!r}")


def _sem_word_problem(c, p):
    for i, it in enumerate(_dicts(_items(p, "items"))):
        if it.get("answer") is None:
            c.e(f"params.items[{i}].answer", "missing_answer", "word problem has no answer")
            continue
        if _as_int(it.get("answer")) is None:
            m = re.match(r"\s*(\d+)", str(it.get("answer")))
            if not m:
                c.e(f"params.items[{i}].answer", "answer_type", f"answer {it.get('answer')!r} has no number")
                continue
        exp = word_problem_expected(str(it.get("story") or ""))
        got = _as_int(it.get("answer"))
        if got is None:
            got = int(re.match(r"\s*(\d+)", str(it.get("answer"))).group(1))
        if exp is not None and got != exp:
            c.e(f"params.items[{i}].answer", "wrong_answer", f"story gives {exp}, answer says {it.get('answer')}")
        _grade_numbers(c, {"a": got}, {"a"})


def _sem_shape_hunt(c, p):
    for i, row in enumerate(_dicts(_items(p, "rows"))):
        tgt = str(row.get("target") or "").lower()
        shapes = [str(s).lower() for s in (row.get("shapes") or [])]
        if tgt and tgt not in SHAPES:
            c.e(f"params.rows[{i}].target", "unknown_shape", f"unknown shape {tgt!r}")
        if tgt and shapes and tgt not in shapes:
            c.e(f"params.rows[{i}]", "answerability", f"target {tgt!r} does not appear in the row")


def _sem_position(c, p):
    for i, it in enumerate(_dicts(_items(p, "items"))):
        pos = _norm_text(it.get("position"))
        if pos and pos not in POSITIONS:
            c.e(f"params.items[{i}].position", "unknown_position", f"unknown position {pos!r}", "warning")
        ch = it.get("choices")
        if isinstance(ch, list):
            if not ch:
                c.e(f"params.items[{i}].choices", "missing_choices", "empty choices")
            else:
                hits = [x for x in ch if _norm_text(x.get("position") if isinstance(x, dict) else x) == pos]
                if len(hits) != 1:
                    c.e(f"params.items[{i}].choices", "answerability", f"position {pos!r} appears {len(hits)} times in choices")


def _sem_beginning_sound(c, p):
    for i, row in enumerate(_dicts(_items(p, "rows"))):
        letter = str(row.get("letter") or row.get("sound") or p.get("sound") or "").strip().lower()[:1]
        items = row.get("items") or []
        if not letter:
            c.e(f"params.rows[{i}].letter", "missing", "row has no letter")
            continue
        hits = 0
        for j, it in enumerate(items):
            w = _word_of(it) if not isinstance(it, str) else it
            if isinstance(it, dict) and not w:
                w = str(it.get("art") or "").replace("_", " ")
            starts = bool(w) and _norm_text(w)[:1] == letter
            hits += starts
            if isinstance(it, dict) and "answer" in it:
                flag = str(it.get("answer")).lower() in ("yes", "true", "1")
                if flag != starts:
                    c.e(f"params.rows[{i}].items[{j}].answer", "wrong_answer",
                        f"{w!r} {'starts' if starts else 'does not start'} with {letter!r}, answer says {it.get('answer')!r}")
        if items and not hits:
            c.e(f"params.rows[{i}]", "answerability", f"no picture in the row starts with {letter!r}")


def _sem_letter_sound(c, p):
    mode = c.mode
    for i, it in enumerate(_dicts(_items(p, "items"))):
        w = _norm_text(it.get("word") or "")
        a = it.get("answer")
        if not w:
            c.e(f"params.items[{i}].word", "missing", "item has no word")
            continue
        if a is None or str(a).strip() == "":
            continue
        aa = str(a).strip().lower()
        if "_" in w:
            frame = w
            if aa and aa not in frame.replace("_", "") + aa:
                pass
            continue
        if mode == "letter_sound_write_first" and len(aa) == 1 and aa != w[:1]:
            c.e(f"params.items[{i}].answer", "wrong_answer", f"first letter of {w!r} is {w[:1]!r}, answer {a!r}")
        if mode == "letter_sound_write_last" and len(aa) == 1 and aa != w[-1:]:
            c.e(f"params.items[{i}].answer", "wrong_answer", f"last letter of {w!r} is {w[-1:]!r}, answer {a!r}")
        ch = it.get("choices")
        if isinstance(ch, list):
            if not ch:
                c.e(f"params.items[{i}].choices", "missing_choices", "empty choices")
            elif str(a).strip().lower() not in [str(x).strip().lower() for x in ch]:
                c.e(f"params.items[{i}].choices", "answer_not_in_choices", f"answer {a!r} not in choices {ch}")


def _sem_syllables(c, p):
    exp = []
    for i, it in enumerate(_dicts(_items(p, "items"))):
        syl = _as_int(it.get("syllables"))
        if syl is None and _as_int(it.get("answer")) is not None:
            syl = _as_int(it.get("answer"))
            c.e(f"params.items[{i}].answer", "legacy_alias", "legacy key 'answer' for 'syllables'", "legacy")
        if syl is None:
            c.e(f"params.items[{i}].syllables", "missing", "syllable count missing")
        elif not (1 <= syl <= 6):
            c.e(f"params.items[{i}].syllables", "range", f"syllables {syl} out of 1-6")
        exp.append(syl)
    if exp and all(x is not None for x in exp):
        _check_answers_list(c, p, exp)


def _sem_rhyme(c, p):
    for i, row in enumerate(_dicts(_items(p, "rows"))):
        ch = row.get("choices")
        if not isinstance(ch, list) or len(ch) < 2:
            c.e(f"params.rows[{i}].choices", "missing_choices", "rhyme row has fewer than two choices")
            continue
        flagged = [x for x in ch if isinstance(x, dict) and x.get("rhyme") is True]
        if any(isinstance(x, dict) and "rhyme" in x for x in ch) and len(flagged) != 1:
            c.e(f"params.rows[{i}].choices", "answerability", f"{len(flagged)} choices flagged as rhyming (need exactly 1)")
        ans = row.get("answer")
        if ans is not None and flagged:
            fw = _norm_text(_word_of(flagged[0]))
            if _norm_text(ans) != fw and _norm_text(ans) != _norm_text(flagged[0].get("art")):
                c.e(f"params.rows[{i}].answer", "wrong_answer", f"answer {ans!r} is not the rhyming choice {fw!r}")
        words = [_norm_text(_word_of(x)) for x in ch]
        if ans is not None and _norm_text(ans) not in words and _norm_text(ans) not in [
                _norm_text(x.get("art")) for x in ch if isinstance(x, dict)]:
            c.e(f"params.rows[{i}].answer", "answer_not_in_choices", f"answer {ans!r} not among choices {words}")


def _sem_digraph(c, p):
    dgs = [str(d).lower() for d in (p.get("digraphs") or [])]
    for i, w in enumerate(p.get("words") or []):
        t = _norm_text(_word_of(w))
        hits = [d for d in dgs if d in t]
        if len(hits) != 1:
            c.e(f"params.words[{i}]", "answerability", f"{t!r} contains {len(hits)} of the digraphs {dgs}")
        if isinstance(w, dict) and w.get("answer") and str(w.get("answer")).lower() not in hits:
            c.e(f"params.words[{i}].answer", "wrong_answer", f"answer {w.get('answer')!r} not in {hits}")


def _sem_blends(c, p):
    bank = [str(b).lower() for b in (p.get("bank") or [])]
    for i, it in enumerate(_dicts(_items(p, "items"))):
        w = _norm_text(it.get("word"))
        a = _norm_text(it.get("answer"))
        if c.mode == "blends_cvce_blend":
            if a and a not in w:
                c.e(f"params.items[{i}].answer", "wrong_answer", f"blend {a!r} is not in {w!r}")
        else:
            if w and not w.endswith("e"):
                c.e(f"params.items[{i}].word", "answerability", f"{w!r} does not end in silent e")
        if bank and a and a not in bank:
            c.e(f"params.items[{i}].answer", "answer_not_in_choices", f"answer {a!r} not in bank {bank}")


def _sem_compound(c, p):
    for i, it in enumerate(_dicts(_items(p, "items"))):
        a, b = _norm_text(it.get("a")), _norm_text(it.get("b"))
        w = it.get("word", it.get("answer"))
        if w is not None and _norm_text(w).replace(" ", "") != (a + b).replace(" ", ""):
            c.e(f"params.items[{i}].word", "wrong_answer", f"compound of {a!r}+{b!r} is {a + b!r}, got {w!r}")


def _sem_vowel_teams(c, p):
    for i, it in enumerate(_dicts(_items(p, "items"))):
        w, m = _norm_text(it.get("word")), _norm_text(it.get("misspell"))
        if m and m == w:
            c.e(f"params.items[{i}].misspell", "answerability", "misspelling equals the word")
        ch = it.get("choices")
        if isinstance(ch, list) and (not ch or [_norm_text(x) for x in ch].count(w) != 1):
            c.e(f"params.items[{i}].choices", "answerability", f"choices {ch} do not contain {w!r} exactly once")


def _grid_has(grid, word):
    rows = ["".join(str(x) for x in r).upper() for r in grid if isinstance(r, list)]
    if not rows:
        return True
    w = re.sub(r"[^A-Z]", "", word.upper())
    if not w:
        return False
    H, W = len(rows), max(len(r) for r in rows)
    dirs = [(0, 1), (1, 0), (1, 1), (0, -1), (-1, 0), (-1, -1), (1, -1), (-1, 1)]
    for r0 in range(H):
        for c0 in range(len(rows[r0])):
            for dr, dc in dirs:
                ok = True
                for k, ch in enumerate(w):
                    rr, cc = r0 + dr * k, c0 + dc * k
                    if not (0 <= rr < H and 0 <= cc < len(rows[rr])) or rows[rr][cc] != ch:
                        ok = False
                        break
                if ok:
                    return True
    return False


def _sem_word_search(c, p):
    words = [_word_of(w) for w in (p.get("words") or p.get("word_bank") or p.get("bank") or [])]
    if not words:
        c.e("params.words", "missing", "word search has no words")
    grid = p.get("grid")
    if isinstance(grid, list) and grid and isinstance(grid[0], list):
        for i, w in enumerate(words):
            if w and not _grid_has(grid, str(w)):
                c.e(f"params.words[{i}]", "answerability", f"{w!r} is not in the grid")


def _sem_label_picture(c, p):
    bank_raw = p.get("word_bank") or p.get("bank") or p.get("words") or p.get("picture_word_bank") or []
    bank = [_norm_text(_word_of(b)) for b in bank_raw] if isinstance(bank_raw, list) else []
    names = S.picture_names()
    for i, it in enumerate(_dicts(_items(p, "items"))):
        art = it.get("art")
        if not art:
            c.e(f"params.items[{i}].art", "missing", "label item has no picture")
            continue
        nm = names.get(art)
        ans = it.get("answer", it.get("word", it.get("label")))
        if names and nm is None:
            if isinstance(ans, str) and ans.strip() and " " not in ans.strip():
                c.e(f"params.items[{i}].art", "picture_name_from_answer",
                    f"{art!r} has no mstheme.NAMES entry; label {ans!r} comes from the drafted answer", "legacy")
            else:
                c.e(f"params.items[{i}].art", "picture_no_name", f"{art!r} has no one-word name")
        elif nm and " " in nm.strip():
            c.e(f"params.items[{i}].art", "picture_multiword_name", f"{art!r} is named {nm!r}, not one word")
        if isinstance(ans, str) and ans.strip() and nm and _norm_text(ans) != _norm_text(nm):
            if " " not in ans.strip() and (not bank or _norm_text(ans) in bank):
                c.e(f"params.items[{i}].answer", "label_differs_from_picture_name",
                    f"label {ans!r} differs from the picture name {nm!r} (one-word bank label)", "warning")
            else:
                c.e(f"params.items[{i}].answer", "wrong_answer", f"answer {ans!r} is not the picture name {nm!r}")
        want = _norm_text(ans if isinstance(ans, str) and ans.strip() else (nm or ""))
        if bank and want and want not in bank:
            c.e("params.word_bank", "answer_not_in_choices", f"{want!r} is not in the word bank {bank}")


def _sem_cloze(c, p):
    bank_raw = p.get("bank") or p.get("word_bank") or []
    bank = [_norm_text(_word_of(b)) for b in bank_raw] if isinstance(bank_raw, list) else []
    for i, it in enumerate(_dicts(_items(p, "items"))):
        a = _norm_text(it.get("answer"))
        if not a:
            c.e(f"params.items[{i}].answer", "missing_answer", "cloze item has no answer")
            continue
        ch = it.get("choices")
        pool = [_norm_text(x) for x in ch] if isinstance(ch, list) else bank
        if isinstance(ch, list) and not ch:
            c.e(f"params.items[{i}].choices", "missing_choices", "empty choices")
        elif pool and a not in pool:
            c.e(f"params.items[{i}].answer", "answer_not_in_choices", f"answer {a!r} not in {pool}")
        if it.get("text") and not it.get("sentence"):
            c.e(f"params.items[{i}].text", "legacy_alias", "legacy key 'text' for 'sentence'", "legacy")
        if not (it.get("sentence") or it.get("text") or it.get("before") is not None or it.get("after") is not None
                or it.get("art")):
            c.e(f"params.items[{i}]", "missing", "cloze item has no sentence")


def _sem_read_and_match(c, p):
    entries = []
    for key in ("items", "pairs", "sentences"):
        if isinstance(p.get(key), list) and p.get(key):
            entries = [(key, j, x) for j, x in enumerate(p[key]) if isinstance(x, dict)]
            break
    if not entries:
        c.e("params.items", "missing", "read-and-match has no sentence/picture pairs")
        return
    pics = []
    for key, j, x in entries:
        pic = x.get("art") or x.get("picture")
        sent = x.get("sentence") or x.get("text")
        if not pic or not sent:
            c.e(f"params.{key}[{j}]", "missing", "pair lacks a sentence or a picture")
            continue
        pics.append((key, j, pic, sent, x.get("label") or x.get("word")))
    for key, j, pic, sent, label in pics:
        if not sentence_names_picture(sent, pic, label):
            c.e(f"params.{key}[{j}]", "sentence_picture_mismatch",
                f"sentence {sent!r} does not name its picture {pic!r} ({picture_name(pic) or pic})", "warning")
    o = p.get("order")
    if isinstance(o, list) and o and sorted(_as_int(x) for x in o if _as_int(x) is not None) not in (
            list(range(len(entries))), list(range(1, len(entries) + 1))):
        c.e("params.order", "answerability", f"order {o} is not a permutation")


def _check_questions(c, qs, passage_text):
    for i, q in enumerate(qs or []):
        if isinstance(q, str):
            continue
        if not isinstance(q, dict):
            c.e(f"params.questions[{i}]", "type", "question is not an object")
            continue
        if not str(q.get("q") or q.get("question") or "").strip():
            c.e(f"params.questions[{i}].q", "missing", "question text missing")
        ch = q.get("choices")
        if "yes" in q and not isinstance(ch, list):
            if not isinstance(q.get("yes"), bool):
                c.e(f"params.questions[{i}].yes", "answerability", "yes/no answer is not boolean")
            continue
        if isinstance(ch, list):
            if len([x for x in ch if str(x).strip()]) < 2:
                c.e(f"params.questions[{i}].choices", "missing_choices", "choice question has fewer than two choices")
                continue
            a = q.get("answer")
            if a is None:
                c.e(f"params.questions[{i}].answer", "missing_answer", "question has no answer")
            elif _is_int(a):
                if not (0 <= a < len(ch)):
                    c.e(f"params.questions[{i}].answer", "answer_not_in_choices", f"answer index {a} out of range")
            elif _norm_text(a) not in [_norm_text(x) for x in ch]:
                c.e(f"params.questions[{i}].answer", "answer_not_in_choices", f"answer {a!r} not in choices {ch}")
        elif q.get("answer") in (None, ""):
            c.e(f"params.questions[{i}].answer", "missing_answer", "open question has no key answer")


def _passage_text(p):
    ps = p.get("passage")
    if isinstance(ps, list):
        return " ".join(str(x) for x in ps)
    return str(ps or "")


def _sem_reading(c, p):
    if not _passage_text(p).strip():
        c.e("params.passage", "missing", "no passage")
    if not p.get("questions"):
        c.e("params.questions", "missing", "no questions")
    _check_questions(c, p.get("questions"), _passage_text(p))


def _sem_retell(c, p):
    if not _passage_text(p).strip():
        c.e("params.passage", "missing", "no passage")
    ev = p.get("events") or []
    if len(ev) < 3:
        c.e("params.events", "too_few", "story retell needs at least three events")
    o = p.get("order")
    if isinstance(o, list) and o and len(o) == len(ev):
        vals = sorted(_as_int(x) for x in o if _as_int(x) is not None)
        if vals not in (list(range(len(ev))), list(range(1, len(ev) + 1))) and sorted(map(str, o)) != sorted(
                str(_word_of(e)) for e in ev):
            c.e("params.order", "answerability", f"order {o} is not a permutation of the events")
    _check_questions(c, p.get("questions"), _passage_text(p))


def _sem_opinion(c, p):
    ch = p.get("choices") or []
    if len(set(map(_norm_text, ch))) != len(ch):
        c.e("params.choices", "duplicate_choices", "opinion choices repeat")
    smp = p.get("sample")
    if isinstance(smp, dict) and _is_int(smp.get("choice_index")) and not (0 <= smp["choice_index"] < len(ch)):
        c.e("params.sample.choice_index", "answer_not_in_choices", "sample choice_index out of range")


def _sem_fix(c, p):
    for i, it in enumerate(_dicts(_items(p, "items"))):
        w = it.get("wrong", it.get("sentence"))
        r = it.get("right", it.get("answer"))
        if not w or not r:
            c.e(f"params.items[{i}]", "missing", "fix item lacks wrong/right sentence")
            continue
        if _norm_text(w) == _norm_text(r):
            c.e(f"params.items[{i}]", "answerability", "sentence has nothing to fix")
        rs = str(r).strip()
        if rs and (not (rs[0].isupper() or rs[0].isdigit()) or rs[-1] not in ".?!"):
            c.e(f"params.items[{i}].right", "wrong_answer", f"corrected sentence {rs!r} lacks a capital or end mark")


def _sem_letter(c, p):
    smp = p.get("sample")
    if isinstance(smp, dict):
        for k in ("date", "greeting", "body", "closing", "signature"):
            if not smp.get(k):
                c.e(f"params.sample.{k}", "missing_answer", f"sample letter lacks {k}", "warning")


def _sem_maze(c, p):
    pass


def _sem_color_code(c, p):
    code = p.get("code")
    if not isinstance(code, dict) or not code:
        c.e("params.code", "missing", "color-by-code has no code")
        return
    for i, r in enumerate(p.get("regions") or []):
        key = r[2] if isinstance(r, (list, tuple)) and len(r) >= 3 else (r.get("key") if isinstance(r, dict) else r)
        if key is not None and str(key) not in {str(k) for k in code}:
            c.e(f"params.regions[{i}]", "answerability", f"region key {key!r} is not in the code")
            break


def _sem_custom(c, p):
    for k in ("base_svg", "answer_svg"):
        v = p.get(k)
        if not isinstance(v, str) or not v.strip():
            c.e(f"params.{k}", "missing", f"custom_svg needs {k}")


def _sem_generic(c, p):
    pass


SEMANTICS = {
    "count_and_circle": _sem_count_and_circle,
    "count_and_write": _sem_count_write,
    "ten_frames": _sem_ten_frames,
    "trace_numbers": _sem_trace_numbers,
    "trace_shapes": _sem_trace_shapes,
    "dot_to_dot": _sem_dot_to_dot,
    "trace_words": _sem_words_list,
    "trace_and_copy_words": _sem_words_list,
    "trace_sentences": _sem_trace_sentences,
    "compare_quantities": _sem_compare,
    "bigger_smaller": _sem_bigger,
    "order_by_size": _sem_order_by_size,
    "pattern_ab": _sem_pattern,
    "category_sort": _sem_category_sort,
    "match_same": _sem_match_same,
    "find_and_color": _sem_find_and_color,
    "addition_pictures": _sem_addition,
    "subtraction_crossout": _sem_subtraction,
    "number_bonds": _sem_bonds,
    "number_line_jumps": _sem_number_line,
    "missing_numbers": _sem_missing_numbers,
    "sequence_123": _sem_sequence_123,
    "tens_ones": _sem_tens_ones,
    "clock_time": _sem_clock,
    "count_money": _sem_money,
    "measure_length": _sem_length,
    "arrays": _sem_arrays,
    "picture_graph": _sem_picture_graph,
    "read_bar_graph": _sem_bar_graph,
    "word_problem": _sem_word_problem,
    "shape_hunt": _sem_shape_hunt,
    "position_words": _sem_position,
    "beginning_sound": _sem_beginning_sound,
    "letter_sound_write": _sem_letter_sound,
    "syllable_clap": _sem_syllables,
    "rhyme": _sem_rhyme,
    "digraph_sort": _sem_digraph,
    "blends_cvce": _sem_blends,
    "compound_words": _sem_compound,
    "vowel_teams": _sem_vowel_teams,
    "word_search": _sem_word_search,
    "label_picture": _sem_label_picture,
    "fill_in_the_blank": _sem_cloze,
    "read_and_match": _sem_read_and_match,
    "reading_comprehension": _sem_reading,
    "story_retell": _sem_retell,
    "opinion_writing": _sem_opinion,
    "fix_sentence": _sem_fix,
    "friendly_letter": _sem_letter,
    "maze": _sem_maze,
    "color_by_code": _sem_color_code,
    "custom_svg": _sem_custom,
}


def _normalize_legacy(t, p, c: Ctx):
    """Return params with legacy alias keys copied to canonical keys; record legacy notes."""
    if not isinstance(p, dict):
        return p
    q = p
    for legacy, canon in LEGACY_KEYS.get(t, {}).items():
        if legacy in p and (canon not in p or p.get(canon) in (None, [], "")):
            if q is p:
                q = dict(p)
            q[canon] = p[legacy]
            c.e(f"params.{legacy}", "legacy_alias", f"legacy key {legacy!r} used for {canon!r}", "legacy")
    return q


def _required_groups(t, p, c: Ctx):
    """Types whose required content can live under one of several keys."""
    groups = {
        "count_and_circle": ("items", "groups"),
        "trace_numbers": ("numbers", "items"),
        "trace_sentences": ("sentences", "items"),
        "read_and_match": ("items", "pairs", "sentences"),
        "word_search": ("words", "word_bank", "bank"),
        "dot_to_dot": ("art", "picture", "dots"),
    }
    if t in groups and not any(p.get(k) for k in groups[t]):
        c.e("params." + groups[t][0], "missing", f"required field {groups[t][0]!r} is missing")


def validate_activity(activity, grade, index: int = 0, allowed_pictures=None, allowed_words=None,
                      check_direction: bool = True, known_pictures=None) -> list[dict]:
    out: list[dict] = []
    if not isinstance(activity, dict):
        return [_err(index, None, "", "type", "activity is not an object")]
    g = R.norm_grade(grade)
    t_raw = activity.get("type")
    try:
        template, mode = R.map_blueprint_type(t_raw, g if g else grade, activity.get("params"))
    except R.MappingError as ex:
        return [_err(index, None, "type", ex.code, str(ex))]
    t = R.canonical_type(t_raw)
    if str(t_raw or "").strip().lower() != t:
        out.append(_err(index, mode, "type", "legacy_alias", f"alias {t_raw!r} for {t!r}", "legacy"))
    c = Ctx(index, mode, g, out, True)
    p = activity.get("params")
    if not isinstance(p, dict):
        c.e("params", "type", "params missing or not an object")
        return out
    p = _normalize_legacy(t, p, c)
    rec = R.MODES[mode]
    struct: list = []
    S.check_object(rec["fields"], p, "params", struct)
    alt = {"count_and_circle", "trace_numbers", "trace_sentences", "read_and_match", "word_search", "dot_to_dot"}
    for path, code, msg in struct:
        if code == "missing" and (t in alt or "[" in path):
            if "[" in path and t not in alt:
                c.e(path, "legacy_shape", msg + " (checked semantically)", "legacy")
            continue
        c.e(path, code, msg)
    if t in alt:
        _required_groups(t, p, c)
    # PreK response rule
    if g == "prek" and "prek" not in rec["grades"]:
        c.e("type", "prek_response", f"{mode} asks for {list(rec['response'])}, not a PreK response")
    # semantic
    try:
        SEMANTICS.get(t, _sem_generic)(c, p)
    except Exception as ex:  # a validator bug must surface as an error, never crash a build
        c.e("params", "validator_exception", f"{type(ex).__name__}: {ex}")
    # pictures
    pol = rec["picture_policy"]
    pics = pictures_in(p, pol)
    allowed = set(allowed_pictures) if allowed_pictures else None
    for path, key in pics:
        if not key.strip():
            continue
        if allowed is not None and key not in allowed:
            c.e(path, "picture_not_allowed", f"picture {key!r} is not in this store's allowed pictures")
        if known_pictures is not None and key not in known_pictures and key not in SHAPES:
            c.e(path, "unmapped_clipart", f"picture {key!r} is not a known clipart key")
    if allowed_words:
        aw = {str(w).lower() for w in allowed_words}

        def walk_words(o, path, key=None):
            if isinstance(o, dict):
                for k, v in o.items():
                    walk_words(v, f"{path}.{k}", k)
            elif isinstance(o, list):
                for i, v in enumerate(o):
                    if isinstance(v, str) and key in ("words", "bank", "word_bank"):
                        if v.lower() not in aw:
                            c.e(f"{path}[{i}]", "word_not_allowed", f"word {v!r} is not in this store's allowed words")
                    else:
                        walk_words(v, f"{path}[{i}]", key)
            elif isinstance(o, str) and key == "word" and o.lower() not in aw:
                c.e(path, "word_not_allowed", f"word {o!r} is not in this store's allowed words")
        walk_words(p, "params")
    # direction parity
    if check_direction and not (t == "custom_svg" and not str(activity.get("instr") or "").strip()):
        for msg in _direction_problems(activity, mode, g):
            c.e("instr", "direction_mismatch", msg)
    return out


def validate_packet(content, allowed_pictures=None, allowed_words=None, check_direction: bool = True,
                    known_pictures=None) -> list[dict]:
    if not isinstance(content, dict):
        return [_err(-1, None, "", "type", "content is not an object")]
    grade = content.get("grade") or content.get("grades")
    acts = content.get("activities")
    if not isinstance(acts, list):
        return [_err(-1, None, "activities", "missing", "content has no activities list")]
    out: list[dict] = []
    for i, a in enumerate(acts):
        out.extend(validate_activity(a, grade, i, allowed_pictures, allowed_words, check_direction, known_pictures))
    return out


def errors_only(results):
    return [r for r in results if r.get("severity") == "error"]
