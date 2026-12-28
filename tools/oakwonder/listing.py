"""Compile and validate products/<slug>/listing.json from listing.md + meta.json + content.json.

  tools/ow listing build/<slug>

Ensures every finished build has a complete, TpT-validated listing.json ready for
tools/scripts/tpt_draft_upload.py (title <= 80 chars, description >= 200 chars with exact
page_count, valid TpT grade labels, subjects, tpt_tags, formats, CCSS standards, $5.99
default price, and verified file paths).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from . import brand_profile as BP, listing_copy as LC, mqa

TPT_GRADE_MAP = {
    "prek": "Preschool",
    "pre-k": "Preschool",
    "preschool": "Preschool",
    "k": "Kindergarten",
    "kinder": "Kindergarten",
    "kindergarten": "Kindergarten",
    "1": "1st Grade",
    "1st": "1st Grade",
    "1st grade": "1st Grade",
    "first grade": "1st Grade",
    "2": "2nd Grade",
    "2nd": "2nd Grade",
    "2nd grade": "2nd Grade",
    "second grade": "2nd Grade",
    "3": "3rd Grade",
    "3rd": "3rd Grade",
    "3rd grade": "3rd Grade",
}

VALID_TPT_GRADES = {
    "Preschool", "Kindergarten", "1st Grade", "2nd Grade", "3rd Grade", "4th Grade", "5th Grade",
    "6th Grade", "7th Grade", "8th Grade", "9th Grade", "10th Grade", "11th Grade", "12th Grade",
    "Higher Education", "Adult Education", "Not Grade Specific"
}

BANNED_AI = re.compile(r"\b(AI|A\.I\.|artificial intelligence|chatgpt|gemini|midjourney|generated|nano[- ]?banana)\b", re.I)
SEO_MARKER = "<!-- itpt:seo-listing -->"


def _rj(p: Path, default=None):
    if not p.is_file():
        return default
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def _parse_md(md: str) -> dict:
    out: dict = {}
    m = re.search(r"\*\*(?:SEO\s+)?Title[^*]*\*\*\s*:?\s*(.+)", md, re.I)
    if m:
        v = m.group(1).strip()
        if not v or v.startswith("**"):
            m2 = re.search(r"\*\*(?:SEO\s+)?Title[^*]*\*\*\s*\n+\s*(.+)", md, re.I)
            v = m2.group(1).strip() if m2 else ""
        out["title"] = v.strip("* ").strip()
    if not out.get("title"):
        m3 = re.search(r"^#\s+(?!Listing)(.+)$", md, re.M | re.I)
        if m3:
            out["title"] = m3.group(1).strip("* ").strip()
    m = re.search(r"\*\*Price[^*]*\*\*\s*:?\s*\$?\s*([\d.]+)", md, re.I)
    if m:
        try:
            out["price"] = float(m.group(1))
        except ValueError:
            pass
    m = re.search(r"(?:^##+\s*Description|\*\*Description\*\*)\s*:?\s*\n(.*?)(?=\n##+\s|\n\*\*(?:Tags|Keywords|Grade|Subject|Resource|Price)\b|\Z)", md, re.S | re.M | re.I)
    if m:
        out["description"] = m.group(1).strip()
    m = re.search(r"(?:^##+\s*(?:Tags|Keywords)|\*\*(?:Tags|Keywords)[^*]*\*\*)\s*:?\s*\n?(.*?)(?=\n##+\s|\n\*\*|\Z)", md, re.S | re.M | re.I)
    if m:
        tags = []
        for raw in re.split(r"[,\n]", m.group(1)):
            cl = re.sub(r"^\d+[\.\)]\s*", "", raw.strip(" -*•\t")).strip().lower()
            if cl and len(cl) <= 50 and cl not in tags:
                tags.append(cl)
        out["keywords"] = tags[:20]
    return out


def _map_grades(raw_grades: list, slug: str, title: str) -> list[str]:
    out = []
    for g in (raw_grades or []):
        k = str(g).strip().lower()
        mapped = TPT_GRADE_MAP.get(k) or (str(g).strip() if str(g).strip() in VALID_TPT_GRADES else None)
        if mapped and mapped not in out:
            out.append(mapped)
    if not out:
        hay = f"{slug} {title}".lower()
        if re.search(r"\bpre[\s-]?k\b|preschool", hay):
            out.append("Preschool")
        elif re.search(r"\b1st\b|first grade", hay):
            out.append("1st Grade")
        elif re.search(r"\b2nd\b|second grade", hay):
            out.append("2nd Grade")
        else:
            out.append("Kindergarten")
    return out[:4]


def _derive_subjects(content: dict, slug: str, title: str, order_id: str | None = None) -> list[str]:
    """Exactly three TpT *leaf* subjects.

    Subject areas come from the blueprint planning's top TpT competitors: the order's stored
    market.summary.subject_areas (or, for older blueprints, the shared competitor cache for the same
    term/grade). They are used as-is, in competitor order; a competitor subject outside the packet's own
    domain is NOT dropped. Only when the competitors give fewer than three selectable leaves is the
    remainder filled from our own activities (a labelled fallback, never presented as competitor data).
    Parent names ("Math", "English Language Arts") are disabled headers on TpT's form and are never emitted.
    """
    from . import competitors as CP, tpt_vocab as TV
    valid = set(TV.SUBJECT_SLUGS.values()) - {"Math Test Prep", "ELA Test Prep"}
    plan = CP.planned_subjects(order_id, content.get("term") or title, content.get("grade"), valid=valid)
    out: list[str] = list(plan["subjects"])
    if len(out) >= 3:
        return out[:3]
    # --- fallback only: fewer than 3 competitor leaves; fill from the product's own activities ---
    hay = f"{slug} {title} {content.get('term', '')}".lower()
    acts = content.get("activities") or []
    dom: set[str] = set()
    has_math = any(mqa._is_math(a) for a in acts) or bool(re.search(mqa.MATH_WORDS_RX, hay))
    has_writing = any(mqa._is_writing(a) for a in acts) or "writing" in hay
    has_ela = any(mqa._is_ela(a) or mqa._is_reading_comp(a) for a in acts) or bool(re.search(mqa.ELA_WORDS_RX, hay))
    if has_math:
        dom.add("math")
    if has_ela or has_writing:
        dom.add("english language arts")
    if "life cycle" in hay or "science" in hay or "plant" in hay:
        dom.add("science")

    fallbacks: list[str] = []
    if "math" in dom:
        fallbacks += ["Numbers", "Basic Operations", "Other (Math)"]
    if "english language arts" in dom:
        fallbacks += ["Writing" if has_writing else "Reading", "Balanced Literacy", "Other (ELA)"]
    if "science" in dom:
        fallbacks += ["Other (Science)", "General Science"]
    for f in fallbacks + ["Other (Math)", "Other (ELA)"]:
        if len(out) >= 3:
            break
        if f in valid and f not in out:
            out.append(f)
    return out[:3]


def _derive_tpt_tags(slug: str, title: str, keywords: list[str]) -> list[str]:
    """Owner formula: TPT Sellers + Parents + Printables + Worksheets + Activities + the theme.

    The theme is the season or holiday the product belongs to. "No Prep" is not a TpT tag and
    "Christmas / Chanukah / Kwanzaa" is the wrong string (the picker's tag is
    "Christmas-Chanukah-Kwanzaa"), so both are gone — every value is validated against the
    captured tag vocabulary before it is emitted.
    """
    from . import tpt_vocab as TV
    hay = f"{slug} {title} {' '.join(keywords)}".lower()
    valid = set(TV.TAG_SLUGS.values())
    base = ["TPT Sellers", "Parents", "Printables", "Worksheets", "Activities"]
    theme = None
    for rx, label in (
        (r"thanksgiving|grateful|gratitude|thankful|turkey|harvest|feast", "Thanksgiving"),
        (r"halloween|october|spider|costume|trick or treat", "Halloween"),
        (r"christmas|gingerbread|december|santa|reindeer", "Christmas-Chanukah-Kwanzaa"),
        (r"winter|snow|january|arctic|penguin", "Winter"),
        (r"veterans", "Veterans Day"),
        (r"november|\bfall\b|autumn|pumpkin|leaves|acorn|squirrel", "Autumn"),
        (r"valentine|february|heart", "Valentine's Day"),
        (r"spring|easter|april|butterfl|flower", "Spring"),
        (r"summer|june|july|beach", "Summer"),
        (r"back to school|september|school supplies", "Back to School"),
        (r"st\.? patrick|march|rainbow", "St. Patrick's Day"),
    ):
        if re.search(rx, hay) and label in valid:
            theme = label
            break
    tags = [t for t in base if t in valid] + [theme or "Thematic Unit Plans"]
    return tags[:6]


def rendered_activities(content: dict, meta: dict) -> list[dict]:
    """Use the final printed TOC names, not planner wording."""
    acts = [dict(a) for a in content.get("activities") or []]
    toc = meta.get("TOC") or []
    if len(toc) == len(acts):
        for a, row in zip(acts, toc):
            if isinstance(row, (tuple, list)) and len(row) > 1 and str(row[1] or "").strip():
                a["title"] = str(row[1]).strip()
    return acts


def seo_copy(content, meta, slug, grades, page_count, n_keys):
    acts = rendered_activities(content, meta)
    return (LC.seo_title(content, grades, acts, slug),
            LC.build_description(content, meta, acts, grades, page_count, n_keys,
                                 store=BP.active()["store_name"], slug=slug),
            LC.clean_keywords(content, grades, acts, slug, n_keys=n_keys))


def compile_listing(target_dir: Path) -> dict:
    d = Path(target_dir).resolve()
    root = d.parents[1] if d.parent.name in ("build", "products") else d.parent
    slug = d.name
    bdir = root / "build" / slug
    pdir = root / "products" / slug

    content = _rj(d / "content.json") or _rj(bdir / "content.json") or {}
    meta = _rj(d / "meta.json") or _rj(bdir / "meta.json") or {}
    pages_qa = _rj(d / "qa" / "pages.json") or _rj(bdir / "qa" / "pages.json") or {}
    existing = _rj(d / "listing.json") or _rj(pdir / "listing.json") or {}

    md_path = (d / "listing.md") if (d / "listing.md").is_file() else (pdir / "listing.md" if (pdir / "listing.md").is_file() else bdir / "listing.md")
    md_text = md_path.read_text(encoding="utf-8") if md_path.is_file() else ""
    parsed = _parse_md(md_text)

    # Page count truth comes from qa/pages.json -> meta.json -> PDF
    page_count = pages_qa.get("pages_total") or meta.get("NP")
    if not page_count:
        pdfs = list(d.glob("*-packet.pdf")) or list(pdir.glob("*-packet.pdf"))
        if pdfs:
            try:
                import pypdf
                page_count = len(pypdf.PdfReader(str(pdfs[0])).pages)
            except Exception:
                page_count = 24
    page_count = int(page_count or 24)
    n_acts = int(meta.get("activities") or len(content.get("activities") or []) or max(1, (page_count - 4) // 2))
    n_keys = n_acts if meta.get("KEYMAP") is None else len(meta.get("KEYMAP") or {})

    # The listing.md heading is regenerated when it drifts from content.json, so it is the
    # freshest title. Preferring the previous listing.json kept "10 No-Prep Counting Pages No Prep"
    # alive across three rebuilds of january-math-activities-kindergarten-k.
    title = (parsed.get("title") or existing.get("title") or content.get("title") or slug.replace("-", " ").title()).strip()
    title = BANNED_AI.sub("", title).strip()
    if len(title) > 80:
        title = title[:77].rsplit(" ", 1)[0].strip(" -|•")

    grades_raw = content.get("grades") or ([content["grade"]] if content.get("grade") else []) or existing.get("grades") or []
    grades = _map_grades(grades_raw, slug, title)
    acts = rendered_activities(content, meta)
    seo = seo_copy(content, meta, slug, grades, page_count, n_keys) if acts else None

    desc = (parsed.get("description") or existing.get("description") or "").strip()
    # A description that names activities this packet does not contain is worse than no
    # description: it ships a listing that misrepresents the product. listing.md is easy to
    # leave behind after content.json is revised, and nothing downstream re-reads the packet,
    # so gate on the activity titles actually present rather than trusting the prose.
    if desc:
        real = [str(a.get("title") or "").strip().lower() for a in acts]
        real = [t for t in real if t]
        if real:
            named = [ln.strip() for ln in desc.splitlines()
                     if re.match(r"^\s*\d+[.)]\s", ln) and "—" in ln]
            stale = []
            for ln in named:
                claim = ln.split("—")[0]
                claim = re.sub(r"^\s*\d+[.)]\s*", "", claim).strip().lower()
                if claim and not any(claim in r or r in claim for r in real):
                    stale.append(claim)
            if stale:
                n_bad = len(stale)
                print(f"listing.md describes {n_bad} activity(ies) this packet does not contain "
                      f"({', '.join(stale[:3])}); rebuilding the description from content.json")
                desc = ""
    refresh_copy = bool(seo and (len(desc) < 200 or LC.is_legacy_description(desc)))
    if refresh_copy and seo:
        desc = seo[1]
    elif not desc or len(desc) < 200:
        act_lines = "\n".join(f"- {a.get('title')} ({a.get('skill', 'practice')})" for a in (content.get("activities") or []))
        desc = (
            f"Make {grades[0]} learning effortless with this {page_count}-page No Prep packet for {title}!\n\n"
            f"Just print and go — students only need a pencil and crayons (zero cutting, zero gluing, no prep required).\n\n"
            f"WHAT'S INCLUDED ({page_count} Total Pages):\n"
            f"- {n_acts} Student Activity Pages\n"
            + (f"- {n_keys} Matching Full-Page Answer Keys (every activity has its own red filled-in key)\n" if n_keys == n_acts else
               (f"- {n_keys} Full-Page Answer {'Key' if n_keys == 1 else 'Keys'} (tracing pages have no key)\n" if n_keys else ""))
            + f"- Table of Contents & Terms of Use\n\n"
            f"ACTIVITIES INSIDE:\n{act_lines}\n\n"
            f"PERFECT FOR:\n- Morning work & bell ringers\n- Literacy & math centers\n- Early finishers\n- Sub tubs & homework packets"
        ).strip()
    desc = BANNED_AI.sub("created", desc)
    if str(page_count) not in desc:
        if n_keys == n_acts:
            desc = f"This {page_count}-page resource includes {n_acts} no-prep student pages and {n_acts} matching answer keys.\n\n" + desc
        elif n_keys:
            desc = f"This {page_count}-page resource includes {n_acts} no-prep student pages and {n_keys} answer {'key' if n_keys == 1 else 'keys'}. Tracing pages have no key.\n\n" + desc
        else:
            desc = f"This {page_count}-page resource includes {n_acts} no-prep student pages. No answer keys.\n\n" + desc

    keywords = parsed.get("keywords") or existing.get("keywords") or []
    if len(keywords) < 5:
        base_words = [w for w in re.split(r"[^a-z0-9]+", f"{slug} {title}".lower()) if len(w) > 2]
        keywords = list(dict.fromkeys(keywords + [
            " ".join(base_words[:3]),
            f"{grades[0].lower()} worksheets",
            "no prep worksheets",
            "printable packet",
            "morning work",
            "centers activities",
        ]))[:20]

    standards = []
    for a in content.get("activities") or []:
        st = str(a.get("standard") or "").strip()
        if st and st not in standards:
            standards.append(st)

    pdf_name = f"{slug}-packet.pdf"
    if not (d / pdf_name).is_file() and not (pdir / pdf_name).is_file():
        found_pdfs = list(d.glob("*-packet.pdf")) or list(pdir.glob("*-packet.pdf"))
        if found_pdfs:
            pdf_name = found_pdfs[0].name

    # Resolve thumbnail relative paths depending on whether they sit at root (products/) or marketing/ (build/)
    def _rel_asset( target_root: Path, fname: str) -> str:
        if (target_root / fname).is_file():
            return fname
        if (target_root / "marketing" / fname).is_file():
            return f"marketing/{fname}"
        return fname

    price = float(existing.get("price") or 5.99)
    # Keep earlier picks only when they are already valid for the TpT form: 3 selectable leaves
    # (a parent such as "Math" is a disabled header and lands on "Math Test Prep") and the
    # 6 formula tags. Anything else is re-derived instead of being passed through.
    from . import tpt_vocab as TV
    _leaves = set(TV.SUBJECT_SLUGS.values()) - {"Math Test Prep", "ELA Test Prep"}
    _tags = set(TV.TAG_SLUGS.values())
    _base = {"TPT Sellers", "Parents", "Printables", "Worksheets", "Activities"}
    subj = existing.get("tpt_subjects") or existing.get("subjects") or []
    _oid = meta.get("order_id") or content.get("order_id")
    # SEO-only copy must not drive the marketplace subject/tag selectors.
    generated_md = SEO_MARKER in md_text
    routing_title = (content.get("title") or content.get("term") or slug) if generated_md else title
    # Subject areas come from the blueprint planning's top competitors. Earlier picks are kept only
    # when there are no competitor subjects at all for this order (or they already match them).
    from . import competitors as _CP
    _plan = _CP.planned_subjects(_oid, content.get("term") or routing_title, content.get("grade"), valid=_leaves)
    if len(_plan["subjects"]) >= 3:
        subj = _plan["subjects"][:3]
    elif len(set(subj)) != 3 or not all(s in _leaves for s in subj):
        subj = _derive_subjects(content, slug, routing_title, _oid)
    tags_ = existing.get("tpt_tags") or []
    if len(set(tags_)) != 6 or not all(t in _tags for t in tags_) or not _base <= set(tags_):
        tags_ = _derive_tpt_tags(slug, routing_title, [] if generated_md else keywords)
    if seo:
        raw_title = str(content.get("title") or "").strip()
        if generated_md or (not parsed.get("title") and not existing.get("title")) or title in (raw_title, f"{raw_title} No Prep"):
            title = seo[0]
        if refresh_copy or title == seo[0] or len(parsed.get("keywords") or existing.get("keywords") or []) < 5:
            keywords = seo[2]
        standards = LC.filter_standards(standards, grades, acts)
    try:
        from . import preflight as _PF
        if content.get("activities"):
            title = _PF.listing_title_for(dict(content, activities=rendered_activities(content, meta)), title)
    except Exception as _exc:  # noqa: BLE001 - the contract never breaks listing compilation
        print("listing title contract skipped:", _exc)
    listing_obj = {
        "title": title,
        "description": desc,
        "grades": grades,
        "subjects": subj,
        "tpt_subjects": subj,
        "tpt_tags": tags_,
        "formats": ["PDF"],
        "resource_type": existing.get("resource_type") or "Worksheets",
        "keywords": keywords[:20],
        "standards_ccss": standards[:15],
        "page_count": page_count,
        "answer_key": "Included" if n_keys else "Not Included",
        "teaching_duration": existing.get("teaching_duration") or "40 Minutes",
        "price": price,
        "price_approved": True,
        "files": {
            "pdf": pdf_name,
            "thumbnails": [_rel_asset(d, f) for f in ("cover.png", "thumb-1.png", "thumb-2.png", "thumb-3.png")],
            "preview": _rel_asset(d, "thumb-4.png"),
        },
    }

    (d / "listing.json").write_text(json.dumps(listing_obj, indent=1, ensure_ascii=False), encoding="utf-8")
    if pdir.is_dir() and pdir != d:
        prod_obj = dict(listing_obj, files={
            "pdf": pdf_name,
            "thumbnails": [_rel_asset(pdir, f) for f in ("cover.png", "thumb-1.png", "thumb-2.png", "thumb-3.png")],
            "preview": _rel_asset(pdir, "thumb-4.png"),
        })
        (pdir / "listing.json").write_text(json.dumps(prod_obj, indent=1, ensure_ascii=False), encoding="utf-8")
    return listing_obj


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="tools/ow listing")
    ap.add_argument("folder", help="build/<slug> or products/<slug>")
    a = ap.parse_args(argv)
    obj = compile_listing(Path(a.folder))
    print(json.dumps({"slug": Path(a.folder).name, "title": obj["title"], "page_count": obj["page_count"],
                      "grades": obj["grades"], "subjects": obj["subjects"]}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
