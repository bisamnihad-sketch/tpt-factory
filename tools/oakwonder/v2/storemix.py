"""Cross-store activity-mix and ordering variation for iTPT.

Two stores that ask for the same term and grade must not receive the same activity-type
sequence in the same order. Variation is deterministic per store id:

* at blueprint planning (blueprints.generate) every plan is re-ordered and has one page
  swapped for a coherent page from a sibling plan, before the seller sees the plans, so an
  approved blueprint is exactly what gets built;
* at v2 build time the same variation is applied only when the blueprint was NOT approved by
  the seller (auto-chosen) AND its type sequence equals a sequence another store already
  delivered for the same term and grade. Seller-approved blueprints are never changed.
"""
from __future__ import annotations

import copy
import zlib
from typing import Any, Iterable


def _h(store: Any, *parts: Any) -> int:
    return zlib.crc32("|".join([str(store or "owner")] + [str(p) for p in parts]).encode())


def type_sequence(bp_or_acts: Any) -> tuple[str, ...]:
    acts = bp_or_acts.get("activities") if isinstance(bp_or_acts, dict) else bp_or_acts
    return tuple(str(a.get("type") or "") for a in (acts or []) if isinstance(a, dict))


def _rotate(acts: list, store: Any, salt: str, bump: int = 0) -> list:
    n = len(acts)
    if n < 2:
        return list(acts)
    k = 1 + ((_h(store, salt, "rot") + bump) % (n - 1))
    return list(acts[k:]) + list(acts[:k])


def _swap_in(acts: list, donors: Iterable[dict], store: Any, salt: str) -> tuple[list, bool]:
    have = set(type_sequence(acts))
    cands = [d for d in donors if isinstance(d, dict) and d.get("type") and str(d.get("type")) not in have]
    if not cands or not acts:
        return list(acts), False
    pick = cands[_h(store, salt, "sub") % len(cands)]
    idx = _h(store, salt, "idx") % len(acts)
    out = list(acts)
    out[idx] = copy.deepcopy(pick)
    return out, True


def vary_activities(acts: list, donors: list[dict], store: Any, salt: str,
                    avoid: set[tuple[str, ...]] | None = None, validate=None,
                    allow_swap: bool = True) -> list:
    """Return a store-varied copy of ``acts`` (reorder + one sibling-page swap)."""
    base = [a for a in acts if isinstance(a, dict)]
    if len(base) < 2:
        return copy.deepcopy(base)
    avoid = avoid or set()
    best = None
    for bump in range(max(1, len(base) - 1)):
        rotated = _rotate(base, store, salt, bump)
        swapped, did = _swap_in(rotated, donors, store, salt)
        # Prefer a sibling-page swap (different type mix); fall back to a pure reorder,
        # which keeps the plan's type multiset and every planner rule intact.
        options = [swapped, rotated] if (did and allow_swap) else [rotated]
        cand = None
        for opt in options:
            if validate is not None:
                try:
                    if validate(opt):
                        continue
                except Exception:  # noqa: BLE001 - validation is a guard, never a crash
                    pass
            cand = opt
            break
        if cand is None:
            continue
        if type_sequence(cand) not in avoid and type_sequence(cand) != type_sequence(base):
            return copy.deepcopy(cand)
            if best is None:
                best = cand
    return copy.deepcopy(best if best is not None else base)


def differentiate_blueprints(g: dict, store_id: str | None = None) -> dict:
    """Planning-time variation: vary every blueprint of a generated plan set for this store."""
    from ..common import store_identity

    store = store_identity(store_id or None)
    bps = [b for b in (g.get("blueprints") or []) if isinstance(b, dict)]
    if not bps:
        return g
    term = str(g.get("term") or "").strip().lower()
    grade = str(g.get("grade") or "")
    pages = int(g.get("pages") or 12)
    originals = [copy.deepcopy(b.get("activities") or []) for b in bps]

    try:
        from .. import blueprints as BPL

        def validate_for(bp):
            def _v(acts):
                return BPL.validate(dict(bp, activities=acts), g.get("term") or "", grade, pages)
            return _v
    except Exception:  # noqa: BLE001
        validate_for = None

    for i, bp in enumerate(bps):
        donors = [a for j, acts in enumerate(originals) if j != i for a in acts if isinstance(a, dict)]
        salt = f"{term}|{grade}|{bp.get('key') or i}"
        # Planning keeps the plan's type multiset (reorder only) so every planner rule the
        # seller's plan was checked against still holds; the order differs per store.
        new_acts = vary_activities(originals[i], donors, store, salt,
                                   validate=validate_for(bp) if validate_for else None,
                                   allow_swap=False)
        if new_acts and type_sequence(new_acts) != type_sequence(originals[i]):
            bp["activities"] = new_acts
            bp["types"] = sorted({a.get("type") for a in new_acts if isinstance(a, dict)})
            bp["store_varied"] = True
    return g


def _norm_term(term: str) -> str:
    try:
        from .. import corpus as CRP
        return CRP.norm_term(term)
    except Exception:  # noqa: BLE001
        return " ".join(str(term or "").lower().split())


def other_store_sequences(term: str, grade: Any, store_id: str | None) -> set[tuple[str, ...]]:
    """Activity-type sequences other stores already delivered for this term (same grade band)."""
    out: set[tuple[str, ...]] = set()
    try:
        from .. import corpus as CRP
        from ..common import store_identity
        me = store_identity(store_id or None)
        want = _norm_term(term)
        band = CRP.norm_band(grade)
        for p in CRP.packets():
            if not p.get("shipped"):
                continue
            if p.get("workspace") == me:
                continue
            if _norm_term(p.get("term") or "") != want:
                continue
            pb = p.get("band")
            if band and pb and not (set(band) & set(pb)):
                continue
            seq = tuple(str(x.get("type") or "") for x in p.get("pages") or [])
            if seq:
                out.add(seq)
    except Exception:  # noqa: BLE001 - registry is an optimisation
        pass
    return out


def seller_approved(order: dict) -> bool:
    """True when the seller picked the blueprint by hand (never change those at build time)."""
    src = str((order or {}).get("bp_choice_source") or "").strip().lower()
    if src == "auto":
        return False
    # Seller choice, or unknown provenance (orders planned before this flag existed):
    # keep the approved plan intact.
    return True


def differentiate_build_blueprint(bp: dict, all_blueprints: list[dict], order: dict,
                                 store_id: str | None) -> tuple[dict, bool]:
    """Build-time variation for non seller-approved blueprints whose sequence another store delivered."""
    if seller_approved(order):
        return bp, False
    grades = order.get("grades") or ([order["grade"]] if order.get("grade") else [])
    term = str(order.get("term") or "")
    others = other_store_sequences(term, grades, store_id or order.get("store_id"))
    seq = type_sequence(bp)
    if not seq:
        return bp, False
    # Already varied per store at planning and no other store delivered this exact sequence: keep it.
    if bp.get("store_varied") and seq not in others:
        return bp, False
    from ..common import store_identity
    store = store_identity(store_id or order.get("store_id") or None)
    donors = [a for b in all_blueprints if isinstance(b, dict) and b.get("key") != bp.get("key")
              for a in (b.get("activities") or []) if isinstance(a, dict)]
    grade = str(grades[0] if grades else "")
    new_acts = vary_activities(list(bp.get("activities") or []), donors, store,
                               f"{term.lower()}|{grade}|build", avoid=others)
    if not new_acts or type_sequence(new_acts) == seq:
        return bp, False
    out = copy.deepcopy(bp)
    out["activities"] = new_acts
    out["store_varied"] = True
    return out, True
