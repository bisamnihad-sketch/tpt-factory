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
UNKNOWN = "unknown"

_TEXT_CHECKS = ("inside margins", "margin", "overflow", "clipped", "off the page", "outside the page", "cropped")


@dataclass
class Failure:
    kind: str
    msg: str
    names: list = field(default_factory=list)      # art names / page numbers the fix should aim at


@dataclass
class HealResult:
    progress: bool = False                          # something changed, a rerun is worthwhile
    actions: list = field(default_factory=list)
    kinds: list = field(default_factory=list)
    give_up: str = ""                               # non-empty: unrecoverable, plain reason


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
    return changed


def tighten_text(content_path: Path, level: int = 0) -> list[str]:
    """Rewrite content.json with shorter free text. `level` raises the pressure each time the
    same page-text failure comes back: 70, then 50, then 36 characters."""
    limit = (70, 50, 36)[min(level, 2)]
    c = json.loads(content_path.read_text(encoding="utf-8"))
    ch = normalize_content(c, limit)
    tl = str(c.get("thanks_line") or "")
    if level and len(tl) > limit:               # normalize only shortens above `limit`; force the tighter one
        c["thanks_line"] = shorten_sentence(tl, limit)
        ch.append(f"thanks_line tightened to {len(c['thanks_line'])} characters")
    if ch:
        tmp = content_path.with_name(content_path.name + ".candidate")
        tmp.write_text(json.dumps(c, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(content_path)
    return ch


# ---- classification -------------------------------------------------------------------
_PDF_PAGE = re.compile(r"^\s*pdf p(\d+) \(([a-z_]+)\):\s*(.*)$", re.I)
_FILLED = re.compile(r"'([A-Za-z0-9_\-]+)' is a filled picture")
_STAYS = re.compile(r"picture '([A-Za-z0-9_\-]+)' stays filled")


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
                    out.append(Failure(PACKET_TEXT, e, [int(m.group(1))]))
                # "page check failed" with no check named = a page only waiting for a look: not a fault
                continue
            out.append(Failure(ACTIVITY, e))
            continue
        if e.startswith(("marketing", "title_rule")):
            out.append(Failure(MARKETING, e)); continue
        if "LAYOUT REFUSED" in e or "cannot be drawn" in e:
            out.append(Failure(LAYOUT, e)); continue
        if re.search(r"activity #\d+|\bp\d+ '", e):
            kind = GRADE if re.search(r"\bp\d+ '", e) and "activity #" not in e else ACTIVITY
            out.append(Failure(kind, e)); continue
        out.append(Failure(UNKNOWN, e))
    if rc == 4 and not any(f.kind in (ART_MISSING, ART_FILLED) for f in out):
        # exit 4 is "image generation OR PDF assembly". Waiting out a lane outage only helps when a
        # picture is really missing; otherwise it is an assembly hiccup and gets one clean retry.
        if b is None or missing_art(b):
            out.append(Failure(ART_MISSING, "autobuild exit 4: image generation failed"))
        else:
            out.append(Failure(ASSEMBLY, "autobuild exit 4: PDF assembly failed with all pictures present"))
    if not out and rc not in (0, None):
        out.append(Failure(ASSEMBLY, f"autobuild exit {rc} with no named defect"))
    return out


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

        # 1. page text out of bounds on a fixed page: shorten the planner's free text
        if any(f.kind == PACKET_TEXT for f in fails) and cpath.is_file():
            ch = tighten_text(cpath, self.text_level)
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

        # 4. activity / grade / layout / marketing errors that name a page: model repair at the right page
        named = [f.msg for f in fails if f.kind in (ACTIVITY, GRADE, LAYOUT)] + unredrawn
        if named:
            ok = False
            try:
                ok = bool(self.repair_fn(named, False))
                if not ok:
                    ok = bool(self.repair_fn(named, True))      # repair returned nothing -> allow a mechanic swap
                    if ok:
                        self._say("a repair changed nothing; swapped the page mechanic")
                if ok:
                    res.progress = True
                    res.actions.append("repaired " + "; ".join(n[:60] for n in named[:3]))
            except Exception as exc:  # noqa: BLE001
                self._say(f"repair raised {type(exc).__name__}: {str(exc)[:100]}")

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
