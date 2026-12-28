"""One reading of every choice question: what the child can pick and which pick the key marks.

The renderer, the content gate (packet.preflight), the page check and final QA all read questions
through this module, so a question the renderer cannot draw choices for is refused before art is
paid for, and a page that still ships without choices or without a marked answer fails QA.

Build 0cd7fc57: the draft prompt asks for a false statement {"q": ..., "yes": false} on reading
pages, but the classic renderer only drew "choices", so the question printed with an empty box
and the key marked nothing.
"""
from __future__ import annotations

import html
import re

YES_NO = ("Yes", "No")
_TRUE = {"yes", "y", "true", "t", "1"}
_FALSE = {"no", "n", "false", "f", "0"}


def _norm(s) -> str:
    return " ".join(str(s if s is not None else "").split()).strip().lower().rstrip(".!?")


def _bool(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, int) and v in (0, 1):
        return bool(v)
    if isinstance(v, str):
        k = _norm(v)
        if k in _TRUE:
            return True
        if k in _FALSE:
            return False
    return None


def _params(a: dict) -> dict:
    p = (a or {}).get("params")
    if isinstance(p, list):
        return {"items": p}
    if not isinstance(p, dict):
        return {}
    if not p.get("items"):
        for alt in ("groups", "cards", "pictures", "objects"):
            if p.get(alt):
                return dict(p, items=p[alt])
    return p


_STOP = {"a", "an", "the", "of", "in", "on", "to", "and", "is", "was", "he", "she", "it", "they", "at", "for", "with"}


def _stems(s: str) -> set[str]:
    return {w[:5] for w in re.findall(r"[a-z0-9']+", s.lower()) if w not in _STOP}


def reading_question(q) -> dict:
    """Normalise one reading_comprehension question.

    Returns {"q", "kind": "yes_no"|"choice", "choices": [str], "answer": index|None}.
    """
    if not isinstance(q, dict):
        return {"q": " ".join(str(q or "").split()), "kind": "choice", "choices": [], "answer": None}
    text = " ".join(str(q.get("q") or q.get("question") or q.get("text") or q.get("statement") or "").split())
    raw = q.get("choices") if q.get("choices") is not None else q.get("options")
    choices = [" ".join(str(c).split()) for c in (raw if isinstance(raw, list) else []) if str(c if c is not None else "").strip()]
    ans = q.get("answer")
    yn_choices = len(choices) == 2 and {_norm(c) for c in choices} == {"yes", "no"}
    has_yes = "yes" in q and _bool(q.get("yes")) is not None
    if (not choices and (has_yes or isinstance(ans, bool) or _norm(ans) in ("yes", "no"))) or yn_choices:
        val = _bool(q.get("yes")) if has_yes else None
        if val is None:
            if isinstance(ans, int) and not isinstance(ans, bool) and yn_choices and 0 <= ans < 2:
                val = _norm(choices[ans]) == "yes"
            else:
                val = _bool(ans)
        return {"q": text, "kind": "yes_no", "choices": list(YES_NO),
                "answer": None if val is None else (0 if val else 1)}
    choices = choices[:3]
    idx = None
    if isinstance(ans, int) and not isinstance(ans, bool):
        idx = ans if 0 <= ans < len(choices) else None
    elif ans is not None and not isinstance(ans, bool):
        keys = [_norm(c) for c in choices]
        k = _norm(ans)
        if k in keys:
            idx = keys.index(k)
        elif k:
            hits = [i for i, c in enumerate(keys) if c and re.search(r"(?<!\w)" + re.escape(c) + r"(?!\w)", k)]
            if len(hits) == 1:
                idx = hits[0]
            elif not hits:
                # a paraphrased answer: accept it only when exactly one choice shares its words
                aw = _stems(k)
                scores = [len(_stems(c) & aw) for c in keys]
                top = max(scores, default=0)
                if top and scores.count(top) == 1:
                    idx = scores.index(top)
    return {"q": text, "kind": "choice", "choices": choices, "answer": idx}


def reading_questions(params: dict) -> list[dict]:
    qs = (params or {}).get("questions") if isinstance(params, dict) else None
    return [reading_question(q) for q in (qs if isinstance(qs, list) else [])[:3]]


def activity_problems(a: dict) -> list[str]:
    """Why a classic-layout choice activity cannot be answered or keyed."""
    t = (a or {}).get("type")
    p = _params(a)
    out: list[str] = []
    if t == "reading_comprehension":
        qs = reading_questions(p)
        if not qs:
            return ["reading_comprehension needs params.questions (q, three choices and answer, or q and yes=true|false)"]
        for i, q in enumerate(qs, 1):
            if not q["q"]:
                out.append(f"question {i} has no question text (q)")
            if len(q["choices"]) < 2:
                out.append(f"question {i} '{q['q'][:60]}' has {len(q['choices'])} answer choice(s); give 2-3 choices "
                           "and an answer, or make it a yes/no statement with yes=true|false")
                continue
            if len({_norm(c) for c in q["choices"]}) != len(q["choices"]):
                out.append(f"question {i} repeats an answer choice")
            if q["answer"] is None:
                out.append(f"question {i} '{q['q'][:60]}' has no answer that matches one of its choices, "
                           "so the key cannot mark it")
    elif t == "count_and_circle":
        items = p.get("items")
        for i, it in enumerate((items if isinstance(items, list) else [])[:4], 1):
            if not isinstance(it, dict):
                continue
            ch = it.get("choices") if isinstance(it.get("choices"), list) else []
            if len(ch) < 2:
                out.append(f"row {i} needs at least 2 number choices")
            elif it.get("count") not in ch:
                out.append(f"row {i}: count {it.get('count')} is not one of its choices, so the key cannot mark it")
    return out


CHOICE_TYPES = ("reading_comprehension", "count_and_circle")


def drafted(a: dict) -> bool:
    """False for a plan-stage activity whose params have not been written yet."""
    p = _params(a)
    if (a or {}).get("type") == "reading_comprehension":
        return any(p.get(k) for k in ("questions", "passage", "lines"))
    items = p.get("items") if isinstance(p.get("items"), list) else []
    return any(isinstance(it, dict) and ("count" in it or "choices" in it) for it in items)


def content_problems(C: dict, drafted_only: bool = False) -> list[str]:
    out = []
    for i, a in enumerate((C or {}).get("activities") or [], 1):
        if isinstance(a, dict) and a.get("type") in CHOICE_TYPES and (not drafted_only or drafted(a)):
            for msg in activity_problems(a):
                out.append(f'activity #{i} "{a.get("title") or a.get("type")}": {msg}')
    return out


_TEXT = re.compile(r"<text\b([^>]*)>(.*?)</text>", re.S)
_ELLIPSE = re.compile(r"<ellipse\b([^>]*)/?>")


def _attr(attrs: str, name: str, default=None):
    m = re.search(r"(?<![\w-])" + re.escape(name) + r"=['\"]([^'\"]*)['\"]", attrs)
    return m.group(1) if m else default


def svg_texts(svg: str) -> list[dict]:
    out = []
    for m in _TEXT.finditer(svg or ""):
        a = m.group(1)
        s = html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()
        try:
            x, y = float(_attr(a, "x", 0)), float(_attr(a, "y", 0))
        except ValueError:
            continue
        out.append({"s": s, "x": x, "y": y, "fill": (_attr(a, "fill", "#000") or "").lower()})
    return out


def page_problems(svg: str, a: dict, is_key: bool) -> list[str]:
    """Check the drawn page itself: every question shows its choices, and on the key each one is marked."""
    t = (a or {}).get("type")
    if t not in CHOICE_TYPES or not svg:
        return []
    out = list(activity_problems(a))
    body = re.search(r"<g transform='translate\([-\d.]+,[-\d.]+\) scale\([\d.]+\)'>", svg)
    if body:
        svg = svg[body.end():]
    texts = svg_texts(svg)
    marks = []
    for m in _ELLIPSE.finditer(svg):
        at = m.group(1)
        try:
            cx, cy, rx = float(_attr(at, "cx")), float(_attr(at, "cy")), float(_attr(at, "rx"))
            ry = float(_attr(at, "ry", rx))
        except (TypeError, ValueError):
            continue
        marks.append((cx, cy, rx, ry))

    def marked(tx) -> bool:
        return any(abs(tx["x"] - cx) <= rx and abs(tx["y"] - cy) <= ry + 6 for cx, cy, rx, ry in marks)

    p = _params(a)
    if t == "reading_comprehension":
        qs = reading_questions(p)
        heads = []
        for i, q in enumerate(qs):
            pre = f"{i + 1}. "
            h = next((x for x in texts if x["s"].startswith(pre) and x["s"][len(pre):][:8] == q["q"][:8]), None)
            heads.append(h)
        for i, q in enumerate(qs):
            h = heads[i]
            if h is None:
                out.append(f"question {i + 1} is not drawn on the page")
                continue
            nxt = next((x["y"] for x in heads[i + 1:] if x is not None), h["y"] + 172)
            band = [x for x in texts if h["y"] + 10 < x["y"] < nxt - 10]
            for ci, c in enumerate(q["choices"]):
                hit = next((x for x in band if x["s"] == c), None)
                if hit is None:
                    out.append(f"question {i + 1}: choice '{c}' is not drawn")
                elif is_key and ci == q["answer"] and not marked(hit):
                    out.append(f"question {i + 1}: the key does not mark the answer '{c}'")
                elif is_key and ci != q["answer"] and q["answer"] is not None and marked(hit):
                    out.append(f"question {i + 1}: the key marks the wrong choice '{c}'")
    elif t == "count_and_circle":
        items = [it for it in (p.get("items") if isinstance(p.get("items"), list) else [])[:4] if isinstance(it, dict)]
        want = sum(len(it.get("choices") or []) for it in items if isinstance(it.get("choices"), list))
        nums = [x for x in texts if 540 <= x["x"] and 180 < x["y"] < 1000 and re.fullmatch(r"\d+", x["s"])]
        if len(nums) < want:
            out.append(f"only {len(nums)} of {want} number choices are drawn")
        if is_key and len(marks) < len(items):
            out.append(f"the key marks {len(marks)} of {len(items)} answers")
    seen = set()
    return [x for x in out if not (x in seen or seen.add(x))]


def pdf_text_problems(text: str, a: dict) -> list[str]:
    """Final-PDF check: every choice of every reading question is in the page's text layer."""
    if (a or {}).get("type") != "reading_comprehension":
        return []
    flat = re.sub(r"\s+", "", text or "").lower()
    out = list(activity_problems(a))
    need: dict[str, int] = {}
    for q in reading_questions(_params(a)):
        for c in q["choices"]:
            need[c] = need.get(c, 0) + 1
    for c, n in need.items():
        if flat.count(re.sub(r"\s+", "", c).lower()) < n:
            out.append(f"choice '{c}' is missing from the printed page")
    return out


_UNANSWERABLE = re.compile(
    r"no (?:answer )?(?:choices|options)|without (?:any )?(?:answer )?(?:choices|options)|"
    r"missing (?:answer )?(?:choices|options)|(?:choices|options) (?:are |is )?missing|"
    r"unanswerable|cannot be answered|can't be answered|no way to answer|"
    r"(?:no|missing) (?:marked )?answer (?:is )?(?:marked|shown|circled)|answer (?:is )?not (?:marked|circled)",
    re.I)


def unanswerable_note(note: str) -> bool:
    """A visual reviewer's complaint that a question cannot be answered or is not keyed."""
    return bool(_UNANSWERABLE.search(str(note or "")))
