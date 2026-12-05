"""Ask the Grok text model for activity content or the listing, using the same xAI
account/credentials as image generation (the xAI OAuth token). The model id is oak_wonder.text_model in brand.json.

  tools/ow text content  build/<slug>/brief.json  > build/<slug>/content.draft.json
  tools/ow text listing  build/<slug>/brief.json  > build/<slug>/listing.draft.md
  add --dry-run to print the prompt without calling the model.
Always read and fix the output: check every answer by hand.
"""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
from .common import ROOT, ow_cfg

# Varied opening sequences the planner may pick from. The point is that page 1 of a
# packet stops being trace_numbers -> count_and_circle -> count_and_write every time
# (three same-grade packets in the corpus opened with exactly that).
OPENING_MENUS = {
    "math": [
        ["count_and_circle", "ten_frames", "addition_pictures"],
        ["trace_numbers", "compare_quantities", "count_and_write"],
        ["ten_frames", "number_bonds", "number_line_jumps"],
        ["count_and_write", "subtraction_crossout", "missing_numbers"],
        ["pattern_ab", "count_and_circle", "ten_frames"],
    ],
    "ela": [
        ["trace_words", "letter_sound_write", "label_picture"],
        ["label_picture", "trace_and_copy_words", "syllable_clap"],
        ["word_search", "read_and_match", "fill_in_the_blank"],
        ["trace_sentences", "reading_comprehension", "sentence_starter"],
        ["letter_sound_write", "category_sort", "trace_words"],
    ],
    "mixed": [
        ["trace_words", "count_and_circle", "color_by_code"],
        ["count_and_write", "label_picture", "ten_frames"],
        ["trace_numbers", "read_and_match", "compare_quantities"],
        ["sequence_123", "count_and_circle", "trace_and_copy_words"],
        ["category_sort", "ten_frames", "trace_words"],
    ],
}


def _corpus_peers(brief_path: Path) -> list[dict]:
    """Same-band packets already on disk, newest first, with their first three mechanics."""
    from . import variety as VY
    try:
        brief = json.loads(Path(brief_path).read_text(encoding="utf-8"))
    except Exception:
        return []
    band = VY._norm_band(brief.get("grades") or brief.get("grade"))
    root = Path(brief_path).resolve().parent.parent.parent
    out = []
    for parent in ("build", "products"):
        for p in sorted((root / parent).glob("*/content.json")):
            try:
                c = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            other = VY.grades_of(c)
            if band and other and not (band & other):
                continue
            out.append({"slug": c.get("slug") or p.parent.name,
                        "opening": VY.mechanics(c)[:VY.OPENING]})
    return out


def variety_block(brief_path: Path) -> str:
    """The variety rules the planner must satisfy, with this grade band's real openings.

    A rule without the concrete forbidden sequences is not enforceable by a model:
    it cannot see what the last six packets opened with.
    """
    from . import variety as VY
    try:
        brief = json.loads(Path(brief_path).read_text(encoding="utf-8"))
    except Exception:
        brief = {}
    peers = _corpus_peers(Path(brief_path))
    taken = [p for p in peers if len(p["opening"]) >= VY.OPENING]
    subject = "mixed"
    blob = (" ".join(str(brief.get(k) or "") for k in ("term", "theme", "title", "notes"))).lower()
    import re as _re
    if _re.search(r"\b(math|counting|number|addition|subtraction)\b", blob) and not _re.search(
            r"\b(ela|reading|writing|phonics|comprehension|literacy)\b", blob):
        subject = "math"
    elif _re.search(r"\b(ela|reading|writing|phonics|comprehension|literacy)\b", blob):
        subject = "ela"
    forbidden = {tuple(p["opening"]) for p in taken}
    menus = [m for m in OPENING_MENUS[subject] if tuple(m) not in forbidden] or OPENING_MENUS[subject]
    lines = [
        "ACTIVITY VARIETY (hard - `tools/ow variety` fails the build otherwise):",
        f"- Use no activity type more than {VY.MAX_PER_MECHANIC} times in this packet, and at least "
        f"{VY.min_distinct(max(int(brief.get('activity_pages') or 10), 6))} distinct types.",
        f"- At most {VY.MAX_CUSTOM_SVG} pages may use custom_svg; custom pages share one skeleton and count as ONE type.",
        f"- ALREADY USED as the first {VY.OPENING} activities by same-grade packets: "
        + ("; ".join(" -> ".join(p["opening"]) + f" ({p['slug']})" for p in taken[:8]) or "(none yet)"),
        "- Your first three activities must match one of these sequences instead, and must not repeat "
        "any sequence listed above:",
    ]
    for m in menus:
        lines.append("    " + " -> ".join(m))
    lines.append("- Later pages must add mechanics those peers did not use; do not reuse one mechanic for "
                 "filler after page 5.")
    return "\n".join(lines)


def build_prompt(kind: str, brief: dict, brief_path: Path | None = None) -> str:
    t = (ROOT / "shared/prompts" / ("content_writing.txt" if kind == "content" else "listing_writing.txt")).read_text(encoding="utf-8")
    log = (ROOT / "shared/activity_log.json").read_text(encoding="utf-8")
    out = t.replace("{BRIEF}", json.dumps(brief, indent=1, ensure_ascii=False)).replace("{ACTIVITY_LOG}", log)
    block = ""
    if kind == "content" and brief_path is not None:
        try:
            block = variety_block(Path(brief_path))
        except Exception as e:                      # never fail a build on the prompt aid
            block = f"ACTIVITY VARIETY: use varied types; the concrete peer list is unavailable ({e})."
        try:
            from . import curriculum as CU
            cblock = CU.prompt_block(brief)
            if cblock:
                block = (block + "\n\n" + cblock) if block else cblock
        except Exception as e:                      # same: the gate is authoritative, not the prompt
            block = (block + f"\n\nCURRICULUM: use the curriculum map ({e}).").strip()
    return out.replace("{VARIETY_RULES}", block)

def ask(prompt: str) -> str:
    from lib.generate import _xai_ask
    return _xai_ask(prompt, model=ow_cfg().get("text_model", "grok-4.3"))

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("kind", choices=["content", "listing"]); ap.add_argument("brief"); ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(); p = build_prompt(a.kind, json.loads(Path(a.brief).read_text(encoding="utf-8")), brief_path=Path(a.brief))
    print(p if a.dry_run else ask(p))
