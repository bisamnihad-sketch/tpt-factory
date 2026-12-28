"""Self-healing for the build pipeline: diagnose a failed run, apply a targeted fix, rerun.

The owner's rule (Dec 2026): a build must not end in an error the system could have fixed
itself. This module is the decision layer between a failed `run_autobuild` and the next one.

    failure text / exit code  --classify-->  Failure kinds  --fix-->  actions  --> rerun

Rules the layer never breaks:
  * Healing FIXES, it never bypasses. Every quality gate (content gate, grade review, page
    check, vision, marketing QA, final QA) still runs on the rerun and still blocks.
  * Deterministic fixes come before model calls (wrap/shorten text, redraw one picture, retry
    a lane) and model repairs are aimed at the page the validator really named.
  * Bounded: a round budget, a per-failure repeat budget, and the build deadline. A failure
    that repeats unchanged is escalated once (mechanic swap) and then reported, not looped.
  * Only truly unrecoverable causes end a build (every image lane out of money or refused,
    an auth failure no lane survives, the deadline), and they carry a plain reason.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import content_check as CC

# ---- failure kinds -------------------------------------------------------------------
PACKET_TEXT = "packet_text"      # a fixed page (cover/contents/thank-you) has text out of bounds
ART_FILLED = "art_filled"        # a colour-by-number picture is filled, not an outline
ART_MISSING = "art_missing"      # an image could not be produced (lane failure)
ACTIVITY = "activity"            # a page the validator named by activity number
GRADE = "grade"                  # grade reviewer objection (also activity-targeted)
MARKETING = "marketing"          # marketing asset / title rule
LAYOUT = "layout"                # renderer refused a page's params
ASSEMBLY = "assembly"            # PDF assembly / final QA / unknown: one clean retry
TITLE_CLAIM = "title_claim"      # the title promises something the pages do not deliver (mqa.title_rule)
SUBJECT_MIX = "subject_mix"      # off-subject pages in a single-subject packet
UNKNOWN = "unknown"

_TEXT_CHECKS = ("inside margins", "margin", "overflow", "clipped", "off the page", "outside the page", "cropped")


@dataclass
class Failure:
    kind: str
    msg: str
    names: list = field(default_factory=list)      # art names / page numbers the fix should aim at
    swap: bool = False                              # only a different page mechanic can fix it
    page_kind: str = ""                             # cover / front / toc for fixed-page text failures


@dataclass
class HealResult:
    progress: bool = False                          # something changed, a rerun is worthwhile
    actions: list = field(default_factory=list)
    kinds: list = field(default_factory=list)
    give_up: str = ""                               # non-empty: unrecoverable, plain reason


_TITLE_LIMITS = (60, 48, 36)


# ---- deterministic text hygiene -------------------------------------------------------
def shorten_sentence(text: str, limit: int = CC.THANKS_MAX) -> str:
    """One short friendly sentence from a long one: keep whole words, end with punctuation."""
    t = " ".join(str(text or "").split())
    if len(t) <= limit:
        return t
    first = re.split(r"(?<=[.!?])\s+", t)[0]
    if 12 <= len(first) <= limit:
        return first
    cut = t[:limit].rsplit(" ", 1)[0].rstrip(" ,;:-–—")
    # do not end on a dangling connector ("to", "your", "and ...")
    while cut and cut.split(" ")[-1].lower() in {"a", "an", "the", "to", "your", "and", "of", "for", "with", "in", "on", "these", "our"}:
        cut = cut.rsplit(" ", 1)[0] if " " in cut else cut
        if " " not in cut:
            break
    return cut.rstrip(" ,;:-–—") + ("!" if not cut.endswith((".", "!", "?")) else "")


def normalize_content(content: dict, limit: int = CC.THANKS_MAX) -> list[str]:
    """Fix text hygiene in place on EVERY content write. Returns what changed."""
    changed: list[str] = []
    if not isinstance(content, dict):
        return changed
    tl = content.get("thanks_line")
    if isinstance(tl, str):
        new = " ".join(tl.split())
        if len(new) > limit:
            new = shorten_sentence(new, limit)
        if new != tl:
            content["thanks_line"] = new
            changed.append(f"thanks_line shortened to {len(new)} characters" if len(tl) > limit else "thanks_line spacing")
    elif tl is None and "thanks_line" in content:
        content.pop("thanks_line")
    t = content.get("title")
    if isinstance(t, str) and t != " ".join(t.split()):
        content["title"] = " ".join(t.split())
        changed.append("title spacing")
    from . import lineart
    for i, a in enumerate(content.get("activities") or [], 1):
        prm = a.get("params") if isinstance(a, dict) else None
        if isinstance(prm, dict) and isinstance(prm.get("regions"), list):
            fixed = lineart.norm_regions(prm["regions"])
            if fixed != [list(r) if isinstance(r, (list, tuple)) else r for r in prm["regions"]]:
                prm["regions"] = fixed
                changed.append(f"activity #{i} colour regions written as fractions of the picture")
    return changed


def tighten_text(content_path: Path, level: int = 0, page_kinds=()) -> list[str]:
    """Rewrite content.json with shorter free text. `level` raises the pressure each time the
    same page-text failure comes back: 70, then 50, then 36 characters for the thank-you line, and
    60, 48, 36 for a title that overflows the cover / contents page."""
    limit = (70, 50, 36)[min(level, 2)]
    kinds = {str(k) for k in page_kinds}
    c = json.loads(content_path.read_text(encoding="utf-8"))
    ch = normalize_content(c, limit)
    tl = str(c.get("thanks_line") or "")
    if level and len(tl) > limit:               # normalize only shortens above `limit`; force the tighter one
        c["thanks_line"] = shorten_sentence(tl, limit)
        ch.append(f"thanks_line tightened to {len(c['thanks_line'])} characters")
    if kinds & {"cover", "toc"} or (level >= 1 and kinds & {"front"}):
        t = str(c.get("title") or "")
        nt = shorten_title(t, _TITLE_LIMITS[min(level, 2)])
        if nt and nt != t:
            c["title"] = nt
            ch.append(f"title shortened for the {'/'.join(sorted(kinds & {'cover', 'toc', 'front'}))} page: '{t}' -> '{nt}'")
    if ch:
        tmp = content_path.with_name(content_path.name + ".candidate")
        tmp.write_text(json.dumps(c, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(content_path)
    return ch


# ---- title fixers (cover overflow, title-vs-contents rule) ----------------------------------
_NOUNS = ("pages", "activities", "worksheets", "printables", "packet", "centers", "games", "practice",
          "bundle", "sheets", "set", "pack")
_GRADE_TOKEN = re.compile(r"\b(pre-?k|preschool|kindergarten|1st grade|2nd grade|first grade|second grade|k|1st|2nd)\b", re.I)
_CLAIM = re.compile(r"'(?P<text>.+?)' promises (?P<label>.+?), but only (?P<k>\d+) of (?P<n>\d+)", re.S)
_SUBJECT = re.compile(r"packet \(.+?\) contains (?:math|ELA/literacy) activity page\(s\)|contains (?:math|ELA/literacy) activity page\(s\)")


def shorten_title(title: str, limit: int) -> str:
    """Fit a title into `limit` characters: drop trailing subtitle segments first, then words,
    and keep the grade token ("PreK") because the grade-in-title rule needs it."""
    t = " ".join(str(title or "").split())
    if len(t) <= limit:
        return t
    grade = _GRADE_TOKEN.search(t)
    segs = [x for x in re.split(r"\s*[:|\u2013\u2014]\s*|\s+-\s+", t) if x]
    out = segs[0] if segs else t
    for k in range(2, len(segs) + 1):
        cand = ": ".join(segs[:k])
        if len(cand) <= limit:
            out = cand
    if len(out) > limit:
        out = out[:limit].rsplit(" ", 1)[0]
    out = out.rstrip(" ,;:-\u2013\u2014")
    if grade and not _GRADE_TOKEN.search(out):
        g = grade.group(0)
        out = (out[: max(1, limit - len(g) - 1)].rsplit(" ", 1)[0] if len(out) + len(g) + 1 > limit else out) + " " + g
    return out


def _claim_rx(label: str):
    from . import mqa as MQA
    for rx, lab, _f in MQA.CLAIMS:
        if lab == label:
            return rx
    return None


def fix_title_claims(content: dict, errors) -> list[str]:
    """'<title>' promises coloring pages, but only 4 of 12 are: say what the packet really is.
    Removes the unsupported claim from the title (with the "and" that led into it) and keeps the
    title a plain noun phrase. The order's own term is never edited."""
    changed: list[str] = []
    title = str(content.get("title") or "")
    norm = lambda x: " ".join(str(x).lower().split())
    for e in errors or []:
        m = _CLAIM.search(str(e))
        if not m or norm(m.group("text")) != norm(title):
            continue
        rx = _claim_rx(m.group("label"))
        if not rx:
            continue
        new = re.sub(r"(?:\b(?:and|&)\s+|,\s*)?(?:%s)" % rx, "", title, flags=re.I)
        new = " ".join(new.split()).strip(" ,;:-\u2013\u2014&")
        new = re.sub(r"\b(and|&)$", "", new, flags=re.I).strip(" ,;:-")
        if len(new.split()) < 2:
            continue
        if not new.lower().rstrip(".").split(" ")[-1] in _NOUNS:
            new += " Activities" if "activit" not in new.lower() else ""
        if new and new != title:
            content["title"] = new
            changed.append(f"title no longer promises {m.group('label')}: '{title}' -> '{new}'")
            title = new
    return changed


def claim_swap_messages(content: dict, errors) -> list[str]:
    """Pages to rebalance when a claim cannot simply be dropped: pick the pages that do NOT deliver
    the claim, last ones first, as many as the packet is short by."""
    from . import mqa as MQA
    out: list[str] = []
    acts = content.get("activities") or []
    for e in errors or []:
        m = _CLAIM.search(str(e))
        if not m:
            continue
        label = m.group("label")
        f = next((fn for _rx, lab, fn in MQA.CLAIMS if lab == label), None)
        if f is None:
            continue
        n = max(1, len(acts))
        have = sum(1 for a in acts if f(a))
        need = int(-(-n * 0.5 // 1)) - have
        for idx in range(len(acts), 0, -1):
            if need <= 0:
                break
            a = acts[idx - 1]
            if not f(a):
                out.append(f"activity #{idx} '{a.get('title')}': replace it with a page that counts as {label} "
                           f"(the packet's title promises them)")
                need -= 1
    return out


def apply_deterministic(content: dict, errors=()) -> list[str]:
    """Every fix that needs no model: text hygiene, grade coercion, title claims. Mutates content,
    returns what changed. Rebuilds of sold packets are only text-normalised."""
    ch = normalize_content(content)
    if content.get("rebuild_of"):
        return ch
    from . import grade as GR
    from . import gradeband as GB
    try:
        key = GR._grade_key(content)
    except Exception:  # noqa: BLE001
        key = ""
    ch += GB.coerce(content, key)
    ch += fix_title_claims(content, errors)
    return ch


# ---- classification -------------------------------------------------------------------
# Errors only a different page mechanic can answer (a rewrite of the same type cannot cure them).
_SWAP_MARK = ("which the reviewer treats as Kindergarten", "PreK-only work in a K packet", "is not allowed for",
              "requires sentence reading", "needs params.", "not a colouring outline", "distinct mechanic",
              "per packet", "custom_svg", "belongs to Kindergarten", "letter-sound work",
              "replace this page's mechanic", "replace this page's mechanic with")
_PDF_PAGE = re.compile(r"^\s*pdf p(\d+) \(([a-z_]+)\):\s*(.*)$", re.I)
_FILLED = re.compile(r"'([A-Za-z0-9_\-]+)' is a filled picture")
_STAYS = re.compile(r"picture '([A-Za-z0-9_\-]+)' stays filled")


# ---- known-good replacement pages ------------------------------------------------------
# A page that still trips a hard check after one fix is replaced, not argued with. These are plain
# tracing pages that need no picture at all, so they cannot fail on art, and no answer key.
def _simple_candidates(key: str) -> list[dict]:
    nums = {"prek": [1, 2, 3, 4, 5], "k": [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]}.get(key, [1, 2, 3, 4, 5, 6, 7, 8, 9, 10])
    std = {"prek": "PK.CC.3", "k": "K.CC.3", "1": "1.NBT.A.1", "2": "2.NBT.A.1"}.get(key, "K.CC.3")
    cands = [{"type": "trace_numbers", "title": f"Trace the Numbers 1 to {nums[-1]}", "params": {"numbers": nums},
              "instr": "Trace each dotted number.", "skill": f"numeral formation 1-{nums[-1]}", "kind": "math",
              "standard": std, "why_this_level": "Dotted numerals need no reading and no picture, so every child can do the page alone"}]
    if key == "prek":
        cands.append({"type": "trace_shapes", "title": "Trace the Shapes",
                      "params": {"shapes": ["circle", "square", "triangle", "star"]},
                      "instr": "Trace each shape.", "skill": "hand control and shape tracing", "kind": "fine_motor",
                      "standard": "PK.G.1", "why_this_level": "Large dotted shapes build the pencil control PreK needs"})
    else:
        words = ["sun", "hat", "cat", "dog", "map", "red"] if key in ("k", "1") else ["frog", "jump", "plant", "stone", "cloud", "swim"]
        cands.append({"type": "trace_words", "title": "Trace the Words",
                      "params": {"words": [{"word": w} for w in words]},
                      "instr": "Trace each word.", "skill": "tracing and writing words", "kind": "writing",
                      "standard": {"k": "K.L.1", "1": "1.L.1", "2": "2.L.1"}.get(key, "K.L.1"),
                      "why_this_level": "Short dotted words give handwriting practice with no picture to generate"})
    if key == "2":
        # Numeral tracing is a PreK-1 skill (curriculum: number.write_numerals covers prek, k, 1), and so is
        # tracing words, so in 2nd grade the tracing pages trip the curriculum grade check they are meant to
        # cure. Number bonds are numerals only too (no picture to generate, no reading) and are a 2nd grade skill.
        cands = [{"type": "number_bonds", "title": "Number Bonds",
                  "params": {"items": [{"whole": 10, "part1": 6, "part2": 4, "missing": "part2"},
                                       {"whole": 12, "part1": 5, "part2": 7, "missing": "part1"},
                                       {"whole": 15, "part1": 8, "part2": 7, "missing": "whole"},
                                       {"whole": 9, "part1": 3, "part2": 6, "missing": "part2"},
                                       {"whole": 14, "part1": 6, "part2": 8, "missing": "part1"},
                                       {"whole": 11, "part1": 4, "part2": 7, "missing": "whole"}]},
                  "instr": "Fill in the missing number in each number bond.", "skill": "addition and subtraction facts within 20",
                  "kind": "math", "standard": "2.OA.B.2",
                  "why_this_level": "Number bonds use only numerals, so no picture or reading is needed"}]
    from . import curriculum as CU
    return [c for c in cands if CU.type_on_grade(c["type"], key)] or cands


def simple_page(content: dict, idx: int) -> str:
    """Replace activity number `idx` (1-based) with a plain tracing page. Returns what was done, or ''."""
    from . import grade as GR
    acts = content.get("activities") or []
    if not 1 <= idx <= len(acts):
        return ""
    key = GR._grade_key(content)
    used: dict[str, int] = {}
    for j, a in enumerate(acts, 1):
        if j != idx:
            used[a.get("type", "")] = used.get(a.get("type", ""), 0) + 1
    titles = {str(a.get("title") or "").lower() for a in acts}
    pick = sorted(_simple_candidates(key), key=lambda c: used.get(c["type"], 0))[0]
    cand = dict(pick)
    if cand["title"].lower() in titles:
        cand["title"] = f"{cand['title']} {idx}"
    old = acts[idx - 1]
    acts[idx - 1] = cand
    return f"replaced activity #{idx} '{old.get('title')}' ({old.get('type')}) with a plain '{cand['type']}' page"


def classify(errs: list[str], rc: int, step: str = "", b: Path | None = None) -> list[Failure]:
    out: list[Failure] = []
    for e in errs or []:
        e = str(e)
        m = _FILLED.search(e) or _STAYS.search(e)
        if m:
            out.append(Failure(ART_FILLED, e, [m.group(1)]))   # redraw first; the page is repaired only if that fails
            continue
        m = _PDF_PAGE.match(e)
        if m:
            what = m.group(3).lower()
            if m.group(2).lower() in ("cover", "front", "toc", "divider", "keydivider") or not what:
                if any(k in what for k in _TEXT_CHECKS):
                    out.append(Failure(PACKET_TEXT, e, [int(m.group(1))], page_kind=m.group(2).lower()))
                # "page check failed" with no check named = a page only waiting for a look: not a fault
                continue
            out.append(Failure(ACTIVITY, e))
            continue
        body = re.sub(r"^(title_rule|marketing[^:]*):\s*", "", e)
        if _CLAIM.search(body):
            out.append(Failure(TITLE_CLAIM, body)); continue
        if _SUBJECT.search(body):
            nums = re.findall(r"activity #(\d+) \(pdf p\d+\) '([^']*)'", body)
            for n_, t_ in nums or [("0", "")]:
                out.append(Failure(SUBJECT_MIX, f"activity #{n_} '{t_}': off-subject for this packet; replace it with an on-subject page",
                                   swap=True))
            continue
        if e.startswith(("marketing", "title_rule")):
            out.append(Failure(MARKETING, e)); continue
        if "LAYOUT REFUSED" in e or "cannot be drawn" in e or re.search(r"activity #\d+ \"[^\"]*\" \([a-z_]+\):", e):
            out.append(Failure(LAYOUT, e)); continue
        if re.search(r"activity #\d+|\bp\d+ '", e):
            kind = GRADE if re.search(r"\bp\d+ '", e) and "activity #" not in e else ACTIVITY
            out.append(Failure(kind, e, swap=any(mk in e for mk in _SWAP_MARK))); continue
        out.append(Failure(UNKNOWN, e))
    if rc == 4 and not any(f.kind in (ART_MISSING, ART_FILLED) for f in out):
        # exit 4 is "image generation OR PDF assembly". Waiting out a lane outage only helps when a
        # picture is really missing; otherwise it is an assembly hiccup and gets one clean retry.
        if b is None or ((b / "art").is_dir() and missing_art(b)):   # no art/ folder = the art step never started
            out.append(Failure(ART_MISSING, "autobuild exit 4: image generation failed"))
        else:
            out.append(Failure(ASSEMBLY, "autobuild exit 4: PDF assembly failed with all pictures present"))
    if not out and rc not in (0, None):
        out.append(Failure(ASSEMBLY, f"autobuild exit {rc} with no named defect"))
    return out


def resolve_index(content: dict, n: int, msgs) -> int:
    """The number in an error is not always the activity's index (a renderer counts its own pages), but
    the title it quotes is. Trust the title when the two disagree."""
    acts = content.get("activities") or []
    for m in msgs:
        t = re.search(r"(?:activity #|\bp)%d [\"']([^\"']+)[\"']" % n, m)
        if t:
            want = t.group(1).strip().lower()
            if 1 <= n <= len(acts) and str(acts[n - 1].get("title") or "").strip().lower() == want:
                return n
            for j, a in enumerate(acts, 1):
                if str(a.get("title") or "").strip().lower() == want:
                    return j
    return n


def _pages_of(msg: str) -> set[str]:
    return {a or b for a, b in re.findall(r"\bp(\d+) '|activity #(\d+)", msg) if a or b}


def fingerprint(failures: list[Failure]) -> str:
    return "|".join(sorted({f"{f.kind}:{re.sub(r'[0-9]+%', '', f.msg)[:90]}" for f in failures}))


def missing_art(b: Path) -> list[str]:
    """Pictures the plan asks for that have no cleaned file yet."""
    try:
        plan = json.loads((b / "art_plan.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return []
    miss = []
    for it in plan.get("items") or []:
        n = str(it.get("name") or "")
        if n and not (b / "art" / "clean" / f"{n}.png").is_file():
            miss.append(n)
    return miss


# ---- the healer -------------------------------------------------------------------------
class Healer:
    """One per build. `heal()` is called after every failed autobuild and says whether another
    run is worth it. Hooks (all injectable so tests never spend credits):

      repair_fn(errs, allow_swap) -> bool     model repair aimed at the named activities
      art_fn(names)               -> None     redraw/fetch these pictures (art.run only=names)
      sleep(seconds)
    """

    MAX_SAME = 3          # the same failure fingerprint this many times in a row = stop
    ART_BACKOFF = (45, 120, 240)

    def __init__(self, b: Path, repair_fn: Callable, art_fn: Callable | None = None,
                 sleep: Callable = time.sleep, deadline: Callable[[], float] | None = None,
                 log: Callable[[str], None] = print):
        self.b = Path(b)
        self.repair_fn = repair_fn
        self.art_fn = art_fn
        self.sleep = sleep
        self.time_left = deadline or (lambda: 1e9)
        self.log = log
        self.seen: dict[str, int] = {}
        self.page_hits: dict[str, int] = {}   # how often the same page was named, however the reviewer words it
        self.text_level = 0
        self.art_tries = 0
        self.history: list[str] = []          # every action taken, for the done.json / report

    def _say(self, msg: str) -> None:
        self.history.append(msg)
        self.log(f"heal: {msg}")

    def heal(self, rc: int, errs: list[str], step: str = "") -> HealResult:
        res = HealResult()
        fails = classify(errs, rc, step, self.b)
        res.kinds = sorted({f.kind for f in fails})
        fp = fingerprint(fails)
        self.seen[fp] = self.seen.get(fp, 0) + 1
        repeat = self.seen[fp]
        image_only = bool(fails) and all(f.kind == ART_MISSING for f in fails)     # has its own wait budget
        if repeat > self.MAX_SAME and not image_only:
            res.give_up = f"the same defect came back {repeat - 1} times after fixes: {fails[0].msg[:160] if fails else step}"
            return res
        if self.time_left() < 150:
            res.give_up = "not enough build time left to repair and re-check"
            return res
        cpath = self.b / "content.json"
        for f in fails:
            if f.kind in (ACTIVITY, GRADE, LAYOUT, SUBJECT_MIX):
                for key in _pages_of(f.msg):
                    # a page the renderer refused has already had its one repair inside the autobuild
                    self.page_hits[key] = self.page_hits.get(key, 0) + (2 if f.kind == LAYOUT else 1)
        stuck = sorted(k for k, n in self.page_hits.items() if n >= 2)

        # 1. page text out of bounds on a fixed page: shorten the planner's free text
        if any(f.kind == PACKET_TEXT for f in fails) and cpath.is_file():
            kinds = {f.page_kind for f in fails if f.kind == PACKET_TEXT}
            ch = tighten_text(cpath, self.text_level, kinds)
            self.text_level += 1
            if ch:
                self._say("fixed page text: " + "; ".join(ch))
                res.progress = True
                res.actions += ch

        # 2. colour-by-number picture is filled: purge + redraw as an outline
        filled = sorted({n for f in fails if f.kind == ART_FILLED for n in f.names})
        unredrawn: list[str] = []
        if filled:
            if self._redraw(filled):
                res.progress = True
                res.actions.append("redrew as outline: " + ", ".join(filled))
            else:
                unredrawn = [f.msg for f in fails if f.kind == ART_FILLED and "activity #" in f.msg]

        # 3. images that could not be made: wait out the outage / quota window, then resume
        if any(f.kind == ART_MISSING for f in fails):
            miss = missing_art(self.b)
            if self.art_tries < len(self.ART_BACKOFF):
                wait = self.ART_BACKOFF[self.art_tries]
                self.art_tries += 1
                if self.time_left() < wait + 300:
                    res.give_up = f"image generation failed for {miss or 'some pictures'} and no time is left to retry"
                    return res
                self._say(f"image lanes failed for {miss or 'some pictures'}; waiting {wait}s then retrying")
                self.sleep(wait)
                res.progress = True
                res.actions.append(f"retried images after {wait}s")
            else:
                res.give_up = (f"every image lane failed for {miss or 'some pictures'} after {self.art_tries} waits "
                               f"(accounts out of credit or provider outage)")
                return res

        # 4a. fixes that need no model: grade coercion (dot count, standard), title claims, text hygiene
        named_f = [f for f in fails if f.kind in (ACTIVITY, GRADE, LAYOUT, TITLE_CLAIM, SUBJECT_MIX)]
        if named_f and cpath.is_file():
            try:
                c = json.loads(cpath.read_text(encoding="utf-8"))
                det = apply_deterministic(c, [f.msg for f in fails])
            except Exception as exc:  # noqa: BLE001
                det = []
                self._say(f"deterministic fixer raised {type(exc).__name__}: {str(exc)[:100]}")
            if det:
                tmp = cpath.with_name(cpath.name + ".candidate")
                tmp.write_text(json.dumps(c, indent=1, ensure_ascii=False), encoding="utf-8")
                tmp.replace(cpath)
                try:
                    (self.b / "qa" / "grade.json").unlink()            # content changed: the review is stale
                except OSError:
                    pass
                self._say("fixed without a model: " + "; ".join(det))
                res.progress = True
                res.actions += det

        # 4b. a title that promises what the pages do not deliver, and no deterministic edit applied:
        # rebalance by swapping the pages that do not deliver it
        claim_msgs = [f.msg for f in fails if f.kind == TITLE_CLAIM]
        if claim_msgs and not res.progress and cpath.is_file():
            msgs = claim_swap_messages(json.loads(cpath.read_text(encoding="utf-8")), claim_msgs)
            if msgs and self._repair(msgs, True):
                res.progress = True
                res.actions.append("rebalanced pages for the title claim")

        # 4c. activity / grade / layout / subject errors that name a page: model repair at the right page
        named = [f.msg for f in fails if f.kind in (ACTIVITY, GRADE, LAYOUT, SUBJECT_MIX)] + unredrawn
        if named and not res.progress:
            swap_first = any(f.swap for f in fails if f.kind in (ACTIVITY, GRADE, LAYOUT, SUBJECT_MIX))
            if stuck and cpath.is_file():
                # one fix has been tried and the same page still fails: stop arguing, use a known-good page
                try:
                    c = json.loads(cpath.read_text(encoding="utf-8"))
                    allm = [f.msg for f in fails]
                    done = [simple_page(c, resolve_index(c, int(k), allm)) for k in stuck]
                    done = [d for d in done if d]
                    if done:
                        tmp = cpath.with_name(cpath.name + ".candidate")
                        tmp.write_text(json.dumps(c, indent=1, ensure_ascii=False), encoding="utf-8")
                        tmp.replace(cpath)
                        for n_ in ("grade.json",):
                            try:
                                (self.b / "qa" / n_).unlink()
                            except OSError:
                                pass
                        for k in stuck:
                            self.page_hits[k] = 0
                        self._say("; ".join(done))
                        res.progress = True
                        res.actions += done
                        return res
                except Exception as exc:  # noqa: BLE001
                    self._say(f"simple replacement raised {type(exc).__name__}: {str(exc)[:100]}")
            ok = self._repair(named, swap_first)
            if not ok and not swap_first:
                ok = self._repair(named, True)                 # repair returned nothing -> allow a mechanic swap
                if ok:
                    self._say("a repair changed nothing; swapped the page mechanic")
            if ok:
                res.progress = True
                res.actions.append("repaired " + "; ".join(n[:60] for n in named[:3]))

        # 5. everything else (assembly hiccup, marketing flake, unknown): one clean retry, then stop
        rest = [f for f in fails if f.kind in (ASSEMBLY, MARKETING, UNKNOWN)]
        if rest and not res.progress:
            if repeat <= 1:
                self._say("no targeted fix known; retrying once")
                res.progress = True
                res.actions.append("clean retry")
            elif any(f.kind == MARKETING for f in rest) and cpath.is_file():
                if self.repair_fn([f.msg for f in rest], True):
                    res.progress = True
                    res.actions.append("repaired title/marketing")
        if not res.progress and not res.give_up:
            res.give_up = (fails[0].msg[:200] if fails else step or f"autobuild exit {rc}")
        return res

    def _repair(self, msgs: list[str], swap: bool) -> bool:
        try:
            return bool(self.repair_fn(msgs, swap))
        except Exception as exc:  # noqa: BLE001
            self._say(f"repair raised {type(exc).__name__}: {str(exc)[:100]}")
            return False

    def _redraw(self, names: list[str]) -> bool:
        """Delete the filled copies in this build and ask the art step for new ones. The art step
        (art.run) redraws with an outline-only prompt and falls back to a contour conversion."""
        if self.art_fn is None:
            return False
        for n in names:
            for sub in ("raw", "clean"):
                (self.b / "art" / sub / f"{n}.png").unlink(missing_ok=True)
        try:
            self.art_fn(names)
        except SystemExit as exc:
            self._say(f"redraw of {names} stopped (exit {exc.code})")
            return bool(missing_art(self.b) == [])
        except Exception as exc:  # noqa: BLE001
            self._say(f"redraw of {names} raised {type(exc).__name__}: {str(exc)[:100]}")
            return False
        self._say("redrew as outline: " + ", ".join(names))
        return True
