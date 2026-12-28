"""One gate for content.json: repair until it passes, or never write it.

Why this exists: `content_check` is a hard gate (page fill, page mix, grade fit, and the
catalogue rule that at most two pages may reuse a page-type + picture pair that any packet
in the catalogue already ships). Builds used to write `content.json` at several places and
check it at a different one, so a repair could hand back a blocked file, burn the last
retry on the entry gate, and fail the order with a duplicate error nobody had a chance to
fix. Every writer now goes through `commit()`, which:

1. writes the candidate to a sibling file,
2. gates it with `content_check` (same rules, same catalogue),
3. on failure asks for a page-level repair that is told exactly which type+picture pairs
   are forbidden (the model cannot see the catalogue on its own),
4. repeats for `rounds` and only then moves the candidate over `content.json`.

A rejected candidate never replaces the real file, so the caller's next step always reads
gate-clean content, and no attempt is spent repairing a file nobody validated.

`enforce()` is the same loop for a file that is already on disk — used at the autobuild
entry gate so content written by an agent, a rebuild or an older draft gets repaired
instead of killing the build.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from . import content_check as CC
from . import corpus as COR
from . import draft as DR

ROUNDS = int(os.environ.get("TPT_CONTENT_REPAIR_ROUNDS", "3"))

# Errors that can only be answered by changing a page's type: allow the swap immediately.
VARIETY_HINTS = ("per packet", "distinct mechanic", "custom_svg", "PreK-only", "needs params.",
                 "not a colouring outline", "maze needs params.path", "same swatch", "land on")


def _write(path: Path, content: dict) -> None:
    # A repair may hand back the packet wrapped in "content_top" (it copies the shape reference
    # it is shown), which silently drops title/term/grade to the root and kills the build later
    # with KeyError: 'title'. Flatten it here, keeping whatever the root already has.
    top = content.pop("content_top", None)
    if isinstance(top, dict):
        for k, v in top.items():
            if content.get(k) in (None, "", [], {}):
                content[k] = v
    if not content.get("title") and content.get("term"):
        content["title"] = str(content["term"]).title()
    from . import heal as HL
    HL.normalize_content(content)      # deterministic text hygiene on every write (thanks_line length, spacing)
    from . import task_contract as TC
    TC.heal(content)                   # every direction states the task its page draws
    tmp = path.with_name(path.name + ".candidate")
    tmp.write_text(json.dumps(content, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def forbidden_pairs(content: dict, folder: Path | None) -> list[str]:
    """Explicit 'do not reuse' instructions for the catalogue rule, for the repair prompt."""
    try:
        repeats = COR.repeats(content, folder)
    except Exception:  # noqa: BLE001 — the hint must never break a repair
        return []
    pairs: dict[tuple[str, str], list[str]] = {}
    for r in repeats:
        if r.get("why") != "type+art":
            continue
        pairs.setdefault((r.get("type", ""), r.get("art", "")), []).append(str(r.get("i")))
    if not pairs:
        return []
    need = max(1, len(pairs) - COR.MAX_TYPE_ART_REPEATS)
    out = [f"CATALOGUE RULE: at most {COR.MAX_TYPE_ART_REPEATS} pages of this packet may reuse a "
           f"page type + picture pair that another packet already ships; {len(pairs)} do. "
           f"Change at least {need} of them (a different picture, or a different page type, or both):"]
    for (t, a), pages in sorted(pairs.items()):
        out.append(f"- page(s) {', '.join(pages)}: do not use '{t}' with picture '{a}'")
    return out


def commit(cpath: Path, content: dict, ask, model: str, rounds: int | None = None,
           label: str = "content", extra_errors: list[str] | None = None) -> dict | None:
    """Gate + repair `content`; return the accepted dict, or None if it never passes.

    `cpath` is only replaced by a candidate that passed `content_check`. `extra_errors`
    are non-gate instructions to fix first (e.g. the grade reviewer's objections).
    """
    cpath = Path(cpath)
    rounds = ROUNDS if rounds is None else rounds
    candidate = json.loads(json.dumps(content))
    extra = [str(e) for e in (extra_errors or [])]
    tmp = cpath.with_name(cpath.name + ".candidate")
    try:
        for round_no in range(rounds + 1):
            _write(tmp, candidate)
            res = CC.check_content(tmp)
            if res.get("ok"):
                tmp.replace(cpath)
                if round_no:
                    print(f"  {label} gate: PASS after {round_no} repair(s)")
                return candidate
            errors = [str(e) for e in res.get("errors") or []]
            print(f"  {label} gate: FAIL ({len(errors)} error(s))"
                  + ("" if round_no else " -> repairing"))
            for e in errors[:4]:
                print("    -", e[:180])
            if round_no >= rounds:
                break
            # Deterministic fixes first (no model call, no lost round): a dot count the band cannot
            # use, a standard the renderer cannot honour, a title that promises what the pages do not.
            from . import heal as HL
            det = HL.apply_deterministic(candidate, errors)
            if det:
                print(f"  {label} gate: fixed without a model: " + "; ".join(det)[:200])
                continue
            hints = forbidden_pairs(candidate, cpath.parent)
            ask_errors = (extra + errors + hints) if round_no == 0 else (errors + hints)
            # A mechanic-count error can only be fixed by changing a page's type, so the
            # repair is allowed to swap one from the first round instead of failing with
            # "repair returned nothing" and taking the build down with it.
            swap = round_no > 0 or any(h in e for e in ask_errors for h in VARIETY_HINTS)
            fixed = DR._repair(candidate, ask_errors, ask, model, allow_swap=swap)
            if not fixed:
                print(f"  {label} gate: repair returned nothing; keeping the last valid file")
                break
            if fixed == candidate:
                # Four identical rounds used to burn the build's whole repair budget before the
                # order died on the same error (b266cd89). A no-op repair is a stop, not progress.
                print(f"  {label} gate: repair changed nothing; keeping the last valid file")
                break
            candidate = fixed
        return None
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def enforce(cpath: Path, ask, model: str, rounds: int | None = None,
            label: str = "content", extra_errors: list[str] | None = None) -> dict | None:
    """Repair an existing content.json in place until it passes the gate."""
    cpath = Path(cpath)
    try:
        current = json.loads(cpath.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not extra_errors:
        res = CC.check_content(cpath)
        if res.get("ok"):
            return current
    return commit(cpath, current, ask, model, rounds=rounds, label=label,
                  extra_errors=extra_errors)


def gate_ok(cpath: Path) -> bool:
    """True when content.json passes the gate unchanged (no model call)."""
    try:
        return bool(CC.check_content(Path(cpath)).get("ok"))
    except Exception:  # noqa: BLE001
        return False


def _collect_art(obj, out: set[str]) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in ("art", "picture") and isinstance(v, str) and v.strip():
                out.add(v.strip())
            elif k == "decor_art" and isinstance(v, list):
                out.update(x.strip() for x in v if isinstance(x, str) and x.strip())
            else:
                _collect_art(v, out)
    elif isinstance(obj, list):
        for item in obj:
            _collect_art(item, out)


def sync_art_plan(folder: Path, content: dict) -> bool:
    """Add any picture a repair introduced to art_plan.json, so art generation sees it.

    A repaired page can name a picture the earlier plan never listed; without this the
    page renders with a gap and the packet fails page check for a reason nobody asked for.
    """
    apath = Path(folder) / "art_plan.json"
    try:
        plan = json.loads(apath.read_text(encoding="utf-8")) if apath.is_file() else {}
    except json.JSONDecodeError:
        plan = {}
    plan.setdefault("slug", content.get("slug", Path(folder).name))
    plan.setdefault("items", [])
    plan.setdefault("scenes", [])
    known = {str(i.get("name")) for i in plan["items"] if isinstance(i, dict) and i.get("name")}
    used: set[str] = set()
    _collect_art(content, used)
    added = False
    for name in sorted(used):
        if name not in known:
            plan["items"].append({"name": name,
                                  "subject": name.replace("-", " ").replace("_", " "),
                                  "kind": "object"})
            known.add(name)
            added = True
    if added or not apath.is_file():
        tmp = apath.with_name(apath.name + ".candidate")
        tmp.write_text(json.dumps(plan, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(apath)
    return added
