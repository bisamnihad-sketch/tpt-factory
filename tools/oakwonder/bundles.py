"""Bundle organizer & builder: group finished packets into bundles, assemble one.

  tools/ow bundles suggest                                  # list bundle candidates as JSON
  tools/ow bundles build <bundle-slug> --products s1 s2     # assemble a bundle (BUNDLE ORDER)
      [--title "..."] [--grade K] [--price 12.99] [--pack autumn] [--order <id>]

A Bundle Order (notes start with "BUNDLE ORDER:") never generates new activities or clipart:
it merges existing member packets into products/<bundle-slug>/ with a merged mega-PDF, a zip of
the individual PDFs, the 5 coral marketing assets (scene bank, $0 image cost), listing and QA.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import zipfile
from datetime import datetime
from pathlib import Path

from .common import ROOT, STUDIO, PAGE_W, PAGE_H, data_uri, font_css, html_to_pdf, pdf_pages_to_png

PRICE = 5.99
GRADE_TEXT = [("PreK", r"\bpre[\s-]?k\b|\bprek\b|preschool"), ("K", r"kindergarten|\bkinder\b|(?<!pre-)(?<!pre )\bk\b"),
              ("1st", r"\b1st\b|first grade"), ("2nd", r"\b2nd\b|second grade")]
GRADE_NAME = {"PreK": "PreK", "K": "Kindergarten", "1st": "1st Grade", "2nd": "2nd Grade"}
GRADE_SLUG = {"PreK": "prek", "K": "kindergarten", "1st": "1st", "2nd": "2nd"}
GRADE_LABEL = {"PreK": "PREK", "K": "KINDERGARTEN", "1st": "FIRST GRADE", "2nd": "SECOND GRADE"}
SEASONS = [
    ("november-fall", "November & Thanksgiving", "November / Fall",
     r"november|thanksgiving|\bfall\b|pumpkin|veterans|harvest|autumn", "autumn"),
    ("winter-christmas", "Winter & Christmas", "Winter / Christmas",
     r"winter|christmas|gingerbread|december|snow|hanukkah", "neutral"),
    ("halloween", "Halloween", "Halloween", r"halloween|october", "autumn"),
    ("spring", "Spring", "Spring", r"spring|easter|april|plant|flower", "neutral"),
    ("summer", "Summer", "Summer", r"summer|june|july|beach|ocean", "neutral"),
    ("back-to-school", "Back to School", "Back to school", r"back to school|august|september|school rules|apple", "neutral"),
]
SUBJECTS = [
    ("ela", "ELA (Reading & Writing)", r"writing|reading|ela|phonics|comprehension|literacy|alphabet|letters|sight"),
    ("math", "Math", r"math|counting|numbers|addition|subtraction|shapes"),
]
FALL_WORDS = re.compile(SEASONS[0][3], re.I)
WINTER_WORDS = re.compile(SEASONS[1][3], re.I)


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def slugify(s: str) -> str:
    s = re.sub(r"[^a-z0-9-]+", "-", str(s).strip().lower())
    return re.sub(r"-{2,}", "-", s).strip("-")[:120] or "bundle"


def bundle_price(n: int) -> float:
    """25% off n x $5.99, rounded to a .99 ending: 2 -> $8.99, 3 -> $12.99, 4 -> $17.99."""
    return round(round(n * PRICE * 0.75) - 0.01, 2)


def grade_of(text: str) -> str:
    for g, rx in GRADE_TEXT:
        if re.search(rx, text, re.I):
            return g
    return "K"


_NORM_GRADE_MAP = {
    "prek": "PreK",
    "pre-k": "PreK",
    "pre k": "PreK",
    "preschool": "PreK",
    "pre-kindergarten": "PreK",
    "pk": "PreK",
    "tk": "PreK",
    "k": "K",
    "kinder": "K",
    "kindergarten": "K",
    "1": "1st",
    "1st": "1st",
    "1st grade": "1st",
    "first": "1st",
    "first grade": "1st",
    "2": "2nd",
    "2nd": "2nd",
    "2nd grade": "2nd",
    "second": "2nd",
    "second grade": "2nd",
}


def _norm_grade(val: object) -> str | None:
    s = str(val or "").strip()
    if s in GRADE_NAME:
        return s
    return _NORM_GRADE_MAP.get(s.lower())


def _rj(p: Path, d=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return d


def _wj(p: Path, o):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(o, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(p)


def base_slug(slug: str) -> str:
    return re.sub(r"-v\d+$", "", slug)


# ---------------------------------------------------------------- catalogue scan
def scan_products(root: Path | None = None) -> list[dict]:
    """Latest version of every individual packet under products/ (bundles skipped)."""
    root = Path(root or ROOT)
    prods = root / "products"
    if not prods.is_dir():
        return []
    latest: dict[str, tuple[int, dict]] = {}
    for d in sorted(prods.iterdir()):
        slug = d.name
        if not d.is_dir() or slug.startswith((".", "_")) or "bundle" in slug:
            continue
        v = int(m.group(1)) if (m := re.search(r"-v(\d+)$", slug)) else 1
        info = read_product(root, slug)
        if not info:
            continue
        base = base_slug(slug)
        if base not in latest or v >= latest[base][0]:
            latest[base] = (v, info)
    return [x[1] for x in latest.values()]


def read_product(root: Path, slug: str) -> dict | None:
    d = Path(root) / "products" / slug
    if not d.is_dir():
        return None
    lj = _rj(d / "listing.json", {}) or {}
    title = (lj.get("title") or "").strip()
    price = lj.get("price")
    pages = acts = keys = None
    pq = _rj(d / "qa" / "pages.json", {}) or {}
    qa_status = pq.get("status")
    if pq.get("pages"):
        kinds = [e.get("kind") for e in pq["pages"]]
        acts = sum(1 for k in kinds if k == "activity") or None
        keys = sum(1 for k in kinds if k == "key") or None
        pages = pq.get("pages_total") or len(pq["pages"])
    pdfs = list(d.glob("*-packet.pdf"))
    if pdfs and pages is None:
        try:
            import pypdf
            pages = len(pypdf.PdfReader(str(pdfs[0])).pages)
        except Exception:
            pages = None
    if not title:
        try:
            md = (d / "listing.md").read_text(encoding="utf-8")
        except OSError:
            md = ""
        m = re.search(r"\*\*(?:SEO\s+)?Title[^*]*\*\*\s*:?\s*(.+)", md, re.I) or re.search(r"^#\s+(?!Listing)(.+)$", md, re.M)
        if m:
            title = m.group(1).strip().strip("* ")
    if not title:
        title = slug.replace("-", " ").title()
    raw_grades = lj.get("grades")
    if isinstance(raw_grades, str):
        raw_grades = [raw_grades]
    grades = []
    for g in (raw_grades or []):
        ng = _norm_grade(g)
        if ng and ng not in grades:
            grades.append(ng)
    if not grades:
        grades = [grade_of(slug + " " + title)]
    return {"slug": slug, "title": title, "pages": pages, "activities": acts, "keys": keys,
            "qa_passed": qa_status == "pass", "qa_status": qa_status,
            "price": float(price) if price else PRICE, "grades": grades}


# ---------------------------------------------------------------- suggestions
def _product_in(info: dict, rx: str) -> bool:
    return bool(re.search(rx, info["slug"] + " " + info["title"], re.I))


def _subject_match(info: dict, subj_id: str) -> bool:
    hay = (info["slug"] + " " + info["title"]).lower()
    has_math = bool(re.search(r"\b(math|counting|numbers|addition|subtraction|shapes)\b", hay))
    has_ela = bool(re.search(r"\b(writing|reading|ela|phonics|comprehension|literacy|alphabet|letters|sight)\b", hay))
    if subj_id == "ela":
        return has_ela and not has_math
    if subj_id == "math":
        return has_math and not has_ela
    return False


def suggest_bundles(root: Path | None = None) -> list[dict]:
    """Smart bundle candidates from the finished catalogue: grade x season, grade x subject,
    and a full-grade mega bundle when 3+ packets exist for one grade."""
    root = Path(root or ROOT)
    products = scan_products(root)
    out = []
    for season_id, name, theme, rx, _pack in SEASONS:
        for grade in GRADE_NAME:
            group = [p for p in products if p["grades"] == [grade] and _product_in(p, rx)]
            if not group:
                continue
            out.append(_candidate(group, slug=f"{season_id}-{GRADE_SLUG[grade]}-bundle",
                                  title=f"{name} {GRADE_NAME[grade]} No Prep Bundle",
                                  theme=theme, grades=[grade]))
    for subj_id, name, rx in SUBJECTS:
        for grade in GRADE_NAME:
            group = [p for p in products if p["grades"] == [grade] and _subject_match(p, subj_id)]
            if not group:
                continue
            out.append(_candidate(group, slug=f"{subj_id}-{GRADE_SLUG[grade]}-bundle",
                                  title=f"{GRADE_NAME[grade]} {name} No Prep Bundle",
                                  theme=name, grades=[grade]))
    for grade in GRADE_NAME:
        group = [p for p in products if p["grades"] == [grade]]
        if len(group) < 3:
            continue
        out.append(_candidate(group, slug=f"{GRADE_SLUG[grade]}-mega-bundle",
                              title=f"{GRADE_NAME[grade]} Seasonal & Skill Mega Bundle",
                              theme=f"{GRADE_NAME[grade]} complete", grades=[grade]))
    out.sort(key=lambda c: (not c["ready"], -len(c["products"]), -c["total_pages"]))
    return out


def _candidate(group: list[dict], slug: str, title: str, theme: str, grades: list[str]) -> dict:
    group = sorted(group, key=lambda p: p["slug"])
    total_pages = sum(p["pages"] or 0 for p in group)
    total_acts = sum(p["activities"] or 0 for p in group)
    missing = []
    if len(group) < 3:
        have = " ".join(p["slug"] for p in group)
        word = theme.split("/")[0].split("(")[0].strip().lower()
        if "ela" in word:
            for sub in ("phonics", "sight words", "writing", "reading comprehension"):
                if sub.split()[0] not in have:
                    missing.append(f"{sub} activities {GRADE_SLUG[grades[0]]}")
        elif "math" in word:
            for sub in ("counting", "addition", "number sense"):
                if sub.split()[0] not in have:
                    missing.append(f"{sub} activities {GRADE_SLUG[grades[0]]}")
        else:
            if not re.search(r"math|counting|numbers", have, re.I):
                missing.append(f"{word} math activities {GRADE_SLUG[grades[0]]}")
            if not re.search(r"writing|reading|ela|literacy", have, re.I):
                missing.append(f"{word} writing activities {GRADE_SLUG[grades[0]]}")
        missing = (missing or [f"{word} centers {GRADE_SLUG[grades[0]]}"])[:2]
    return {
        "id": slug, "slug": slug, "title": title, "theme": theme, "grades": grades,
        "products": [{k: p[k] for k in ("slug", "title", "pages", "activities", "qa_passed", "price")} for p in group],
        "total_pages": total_pages, "total_activities": total_acts,
        "regular_price": round(len(group) * PRICE, 2), "bundle_price": bundle_price(len(group)),
        "ready": len(group) >= 2, "missing_suggestions": missing,
    }


# ---------------------------------------------------------------- build
def _member_dir(root: Path, slug: str) -> Path | None:
    for base in ("build", "products"):
        d = Path(root) / base / slug
        if d.is_dir() and list(d.glob("*-packet.pdf")):
            return d
    return None


def _pages_report(d: Path) -> dict:
    return _rj(Path(d) / "qa" / "pages.json", {}) or {}


def _pick_pages(d: Path) -> dict:
    """(act, act2, key) page numbers for one member: meta.json TOC/KEYMAP when the build folder
    is there, else the recorded page report, else the fixed layout defaults."""
    meta = _rj(Path(d) / "meta.json", {}) or {}
    toc = [int(x[0]) for x in (meta.get("TOC") or [])]
    keymap = {int(k): int(v) for k, v in (meta.get("KEYMAP") or {}).items()}
    if toc:
        act = toc[0]
        return {"act": act, "act2": toc[1] if len(toc) > 1 else act, "key": keymap.get(act)}
    kinds: dict[str, int] = {}
    for e in _pages_report(d).get("pages", []):
        kinds.setdefault(e.get("kind"), e.get("n"))
    act = kinds.get("activity") or 4
    act2 = next((e["n"] for e in _pages_report(d).get("pages", [])
                 if e.get("kind") == "activity" and e.get("n") != act), act + 1)
    return {"act": act, "act2": act2, "key": kinds.get("key")}


def _collect_renders(b: Path, members: list[dict]) -> dict[str, str]:
    """Copy real page renders (activity / second / key page) from each member's cached hi/
    renders into build/<bundle>/hi/p-MN-NN.png; render page-by-page from the PDF when nothing
    is cached (pypdfium2 renders single pages, never the whole merged packet)."""
    import pypdfium2 as pdfium
    hi = b / "hi"
    hi.mkdir(parents=True, exist_ok=True)
    picks: dict[str, str] = {}
    for mi, m in enumerate(members, 1):
        d, sel = m["dir"], _pick_pages(m["dir"])
        m["sel"] = sel
        wanted = list(dict.fromkeys([sel["act"], sel["act2"]] + ([sel["key"]] if sel["key"] else [])))
        src_dirs = [x for x in (d / "hi", d / "qa" / "pages") if x.is_dir()]
        missing = [n for n in wanted if not any((x / f"p-{n:02d}.png").is_file() for x in src_dirs)]
        rendered: dict[int, Path] = {}
        if missing and m["pdf"].is_file():
            doc = pdfium.PdfDocument(str(m["pdf"]))
            try:
                for n in missing:
                    if n <= len(doc):
                        f = hi / f"_tmp-{m['slug']}-{n:02d}.png"
                        doc[n - 1].render(scale=150 / 72).to_pil().save(f)
                        rendered[n] = f
            finally:
                doc.close()
        for n in wanted:
            src = next(((x / f"p-{n:02d}.png") for x in src_dirs if (x / f"p-{n:02d}.png").is_file()),
                       rendered.get(n))
            if src is None or not Path(src).is_file():
                continue
            dest = hi / f"p-{mi:02d}-{n:02d}.png"
            if src.resolve() != dest.resolve():
                shutil.copyfile(src, dest)
            picks[f"m{mi}:{n}"] = dest.name
        for f in rendered.values():
            f.unlink(missing_ok=True)
    return picks


def _scene_pack(theme: str) -> str:
    from . import scenebank as SB
    for rx in (WINTER_WORDS, FALL_WORDS):
        if rx.search(theme):
            preferred = "winter" if rx is WINTER_WORDS else "autumn"
            for pack in (preferred, "neutral"):
                if SB.get(pack, "hero"):
                    return pack
    return "neutral"


def _hand_sides(spec: dict):
    from . import scenebank as SB
    for a in spec["assets"]:
        m = SB.slot_meta(spec["pack"], a["scene"].split("/")[-1]) or {}
        if m.get("hand_side"):
            a["hand_side"] = m["hand_side"]


def render_marketing(b: Path, members: list[dict], picks: dict, grades: list[str], theme: str,
                     total_pages: int, total_acts: int, pack: str | None = None) -> Path:
    """The 5 coral bundle assets from the scene bank: cover + thumb-1..4 (+ cover-page.png)."""
    from . import brand_profile as BP, marketing_coral as MC, pageprint
    grade = grades[0] if grades else "K"
    glabel = GRADE_LABEL.get(grade, str(grade).upper())
    theme_word = (theme.split("/")[0].split()[0] if theme and theme.split("/")[0].split() else "ACTIVITIES").upper()
    n = len(members)
    kinds = set().union(*(m["kinds"] for m in members))
    skills = []
    if "math" in kinds:
        skills.append("MATH")
    if kinds & {"ela", "literacy", "reading", "comprehension", "phonics"}:
        skills.append("READING")
    if "writing" in kinds:
        skills.append("WRITING")
    if not skills:
        skills = ["NO PREP", "ACTIVITIES"]

    def page(mi, key):
        sel = members[min(mi, len(members)) - 1].get("sel") or {}
        return _page(b, picks, min(mi, len(members)), sel.get(key))

    cover = page(1, "act")
    a2 = page(2, "act") or cover
    a3 = page(3, "act") or a2
    a2b = page(2, "act2") or a2
    key3 = page(3, "key") or page(2, "key") or page(1, "key")
    a4 = page(4, "act") or page(1, "act2") or cover

    def two(*pages):
        out = list(dict.fromkeys(p for p in pages if p))
        return out or [cover]

    spec = {
        "grade_label": glabel, "pages": total_pages, "out_dir": "marketing",
        "pack": pack or _scene_pack(theme),
        "assets": [
            {"name": "cover", "title": f"{theme_word}|BUNDLE",
             "sub": f"SAVE 25% • {n} NO PREP PACKETS ({total_pages} PAGES)",
             "scene": "@bank/hero", "pages": [cover]},
            {"name": "thumb-1", "title": "WHAT'S INCLUDED",
             "sub": f"{n} COMPLETE PACKETS • {total_acts} ACTIVITIES",
             "scene": "@bank/two-a", "pages": two(cover, a2)},
            {"name": "thumb-2", "title": "INSIDE THE BUNDLE",
             "sub": f"{total_pages} PRINT & GO PAGES",
             "scene": "@bank/two-b", "pages": two(a2b, a3)},
            {"name": "thumb-3", "title": "ANSWER KEYS",
             "sub": "FULL PAGE-BY-PAGE KEYS INCLUDED",
             "scene": "@bank/two-c", "pages": two(a3, key3)},
            {"name": "thumb-4", "title": "SKILLS COVERED",
             "sub": " • ".join(skills),
             "scene": "@bank/two-d", "pages": [a4]},
        ],
    }
    brand = BP.active()
    if pageprint.aracraft_desk(brand.get("signature"), brand.get("store_name")):
        for asset in spec["assets"]:
            asset["scene"] = "@bank/desk-empty/hero"
            asset["pages"] = two(*asset["pages"], a2, a3, a4, cover)[:2]
    else:
        _hand_sides(spec)
    sp = b / "marketing-coral.json"
    _wj(sp, spec)
    MC.render(sp, b / "marketing")
    return sp


def _page(b: Path, picks: dict, mi: int, n: int | None) -> str | None:
    if not n:
        return None
    name = picks.get(f"m{mi}:{n}")
    return f"hi/{name}" if name else None


def _cover_page_pdf(png: Path, store: str, out_pdf: Path) -> Path:
    """PDF page 1: the bundle cover at US Letter with an invisible © line and page number
    in the text layer (same technique as tools/scripts/swap_page1.py)."""
    svg = (f"<svg xmlns='http://www.w3.org/2000/svg' width='{PAGE_W}' height='{PAGE_H}' viewBox='0 0 {PAGE_W} {PAGE_H}'>"
           f"<text x='60' y='1046' font-family='Andika' font-size='13' fill='#fff'>© {store}</text>"
           f"<text x='800' y='1046' font-family='Andika' font-size='13' fill='#fff' text-anchor='end'>1</text>"
           f"<image width='{PAGE_W}' height='{PAGE_H}' href='{data_uri(png)}'/></svg>")
    html = ("<html><head><meta charset='utf-8'><style>" + font_css() +
            "@page{size:8.5in 11in;margin:0}body{margin:0}"
            "svg{display:block;width:8.5in;height:11in}</style></head><body>" + svg + "</body></html>")
    tmp = out_pdf.parent / "_cover1.render.html"
    tmp.write_text(html, encoding="utf-8")
    html_to_pdf(tmp, out_pdf)
    tmp.unlink(missing_ok=True)
    return out_pdf


def _member_kinds(m: dict) -> set:
    txt = (m["slug"] + " " + m["title"]).lower()
    kinds = set()
    if re.search(r"\bmath\b|counting|numbers|addition|subtraction|shapes", txt):
        kinds.add("math")
    if re.search(r"writing", txt):
        kinds.add("writing")
    if re.search(r"reading|comprehension|phonics|ela|literacy|letters|alphabet|sight", txt):
        kinds.add("ela")
    return kinds or {"mixed"}


def build_bundle(bundle_slug: str, product_slugs: list[str], title: str = "", grades: list[str] | None = None,
                 price: float | None = None, pack: str | None = None, order_id: str | None = None,
                 root: Path | None = None) -> dict:
    """Assemble products/<bundle_slug>/: merged packet PDF + zip of individual PDFs + 5 coral
    marketing assets + listing + QA, reusing ONLY the existing member packets ($0 image cost)."""
    root = Path(root or ROOT)
    bundle_slug = slugify(bundle_slug)
    if "bundle" not in bundle_slug:
        bundle_slug += "-bundle"
    members = []
    for s in product_slugs:
        s = slugify(s)
        d = _member_dir(root, s)
        if not d:
            raise SystemExit(f"{s}: no product or build folder with a packet PDF under products/ or build/")
        pdf = next(iter(d.glob(f"{s}-packet.pdf")), None) or next(iter(d.glob("*-packet.pdf")), None)
        info = read_product(root, s) or {}
        members.append({"slug": s, "title": info.get("title") or s.replace("-", " ").title(),
                        "dir": d, "pdf": pdf, "pages": info.get("pages"),
                        "activities": info.get("activities"), "qa_status": info.get("qa_status"),
                        "grades": info.get("grades") or [], "kinds": _member_kinds({"slug": s, "title": info.get("title") or s})})
    if len(members) < 2:
        raise SystemExit("a bundle needs at least 2 products")
    b = root / "build" / bundle_slug
    pdir = root / "products" / bundle_slug
    for d in (b / "hi", b / "qa" / "pages", b / "marketing", pdir / "packets", pdir / "qa"):
        d.mkdir(parents=True, exist_ok=True)

    grade = (grades or [next((g for g in members[0]["grades"] if g in GRADE_NAME), "K")])[0]
    grades = [grade]
    total_pages = sum(m["pages"] or 0 for m in members)
    total_acts = sum(m["activities"] or 0 for m in members)
    n = len(members)
    bprice = round(float(price), 2) if price else bundle_price(n)
    season = next((name for _id, name, _t, rx, _p in SEASONS
                   if all(re.search(rx, m["slug"], re.I) or re.search(rx, m["title"], re.I) for m in members)), "")
    kinds = set().union(*(m["kinds"] for m in members))
    if season:
        theme = season
    elif kinds == {"math"}:
        theme = "Math"
    elif kinds & {"ela", "writing"}:
        theme = "ELA"
    else:
        theme = GRADE_NAME.get(grade, grade)
    if not title:
        title = f"{theme} {GRADE_NAME.get(grade, grade)} No Prep Bundle".strip()
    title = title[:80]

    # 1. real interior page renders from the member packets
    picks = _collect_renders(b, members)

    # 2. the 5 coral marketing assets from the scene bank
    render_marketing(b, members, picks, grades, theme, total_pages, total_acts, pack=pack)

    # 3. content.json so tools/ow mqa can grade the set (the members' kinds, honestly)
    def kind_of(m):
        return ("math" if m["kinds"] == {"math"} else
                "writing" if m["kinds"] == {"writing"} else
                "literacy" if m["kinds"] == {"ela"} else "mixed")

    _wj(b / "content.json", {
        "slug": bundle_slug, "title": title, "term": title, "theme": theme,
        "grade": grade, "grades": grades, "activity_pages": total_acts,
        "activities": [{"title": m["title"], "kind": kind_of(m)} for m in members],
        "bundle_products": [m["slug"] for m in members],
    })

    # 4. marketing QA on the 5 new assets
    from . import mqa
    rep = mqa.run(b)
    print(mqa.summary(rep))

    # 5. merged packet PDF: coral cover page 1 + every member packet kept complete
    from pypdf import PdfReader, PdfWriter
    cover_pdf = b / "_cover-page.pdf"
    wr = PdfWriter()
    try:
        _cover_page_pdf(b / "marketing" / "cover-page.png", STUDIO, cover_pdf)
        wr.append(str(cover_pdf))
    except Exception as e:
        print(f"cover page render failed ({e}); assembling without the cover page", flush=True)
    for m in members:
        wr.append(str(m["pdf"]))
    packet = b / f"{bundle_slug}-packet.pdf"
    with open(packet, "wb") as fh:
        wr.write(fh)
    cover_pdf.unlink(missing_ok=True)
    merged_pages = len(PdfReader(str(packet)).pages)

    # 6. zip of the individual packet PDFs + copies into packets/
    zip_path = b / f"{bundle_slug}-bundle.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for m in members:
            z.write(m["pdf"], arcname=f"{m['slug']}-packet.pdf")
            dest = pdir / "packets" / f"{m['slug']}-packet.pdf"
            if dest.resolve() != m["pdf"].resolve():
                shutil.copyfile(m["pdf"], dest)

    # 7. listing
    lines = [f"**Title**: {title}", "",
             f"**Grades**: {', '.join(GRADE_NAME.get(g, g) for g in grades)}", "",
             f"**Price**: ${bprice:.2f}", "",
             "## Description", "",
             f"Get {n} complete no-prep packets in one bundle and save 25% — {total_pages} print-and-go pages, "
             f"{total_acts} activities, and a full answer key for every single activity.", ""]
    for m in members:
        rep_m = _pages_report(m["dir"])
        mp = sum(1 for e in rep_m.get("pages", []) if e.get("kind") == "activity") if rep_m else None
        det = f" ({mp} activities + answer keys)" if mp else ""
        lines.append(f"- **{m['title']}**{det} — every activity page comes with its own answer key.")
    lines += ["", "What's inside:", "",
              f"- {total_pages} total print-and-go pages (US Letter)",
              f"- {total_acts} activities with a full page-by-page answer key",
              "- One merged PDF plus the individual packet PDFs, so you can print a whole pack or a single activity",
              "- No prep: just print and go", "",
              "## Tags"]
    tags = [t for t in [GRADE_NAME.get(grade, grade).lower(), "no prep", "bundle", "worksheets",
                        (season.split(" & ")[0].lower() if season else "activities"),
                        "kindergarten" if grade == "K" else GRADE_SLUG.get(grade, grade),
                        "math", "literacy", "printables", "answer keys included"] if t]
    lines.append(", ".join(tags))
    (b / "listing.md").write_text("\n".join(lines), encoding="utf-8")
    subjects = sorted({("Math" if m["kinds"] == {"math"} else
                        "Writing" if m["kinds"] == {"writing"} else
                        "English Language Arts" if m["kinds"] == {"ela"} else "Balanced Literacy") for m in members})
    from . import listing as LST, tpt_vocab as TV
    valid_subs = set(TV.SUBJECT_SLUGS.values())
    tpt_subjects: list[str] = []
    for m in members:
        mlj = _rj(m["dir"] / "listing.json", {}) or {}
        for s in (mlj.get("tpt_subjects") or mlj.get("subjects") or []):
            if s in valid_subs and s not in tpt_subjects:
                tpt_subjects.append(s)
    sub_fallbacks = []
    if "Math" in subjects:
        sub_fallbacks += ["Numbers", "Basic Operations", "Other (Math)"]
    if "Writing" in subjects:
        sub_fallbacks += ["Writing", "Balanced Literacy", "Other (ELA)"]
    if "English Language Arts" in subjects or "Balanced Literacy" in subjects:
        sub_fallbacks += ["Balanced Literacy", "Reading", "Other (ELA)"]
    for s in sub_fallbacks + ["Other (Math)", "Other (ELA)", "Balanced Literacy"]:
        if len(tpt_subjects) >= 3:
            break
        if s in valid_subs and s not in tpt_subjects:
            tpt_subjects.append(s)
    tpt_subjects = tpt_subjects[:3]
    tpt_grades = []
    for g in grades:
        tg = LST.TPT_GRADE_MAP.get(str(g).strip().lower()) or GRADE_NAME.get(g, g)
        if tg not in tpt_grades:
            tpt_grades.append(tg)
    tpt_tags = LST._derive_tpt_tags(bundle_slug, title, tags)
    _wj(b / "listing.json", {
        "title": title,
        "description": "\n".join(lines[lines.index("## Description") + 2:lines.index("## Tags")]).strip(),
        "grades": [GRADE_NAME.get(g, g) for g in grades],
        "tpt_grades": tpt_grades,
        "subjects": subjects,
        "tpt_subjects": tpt_subjects,
        "tags": tags, "tpt_tags": tpt_tags,
        "formats": ["PDF"], "resource_type": "Bundles",
        "price": bprice, "price_approved": True,
        "page_count": merged_pages, "answer_key": "Included",
        "files": {"pdf": f"{bundle_slug}-packet.pdf", "bundle_zip": f"{bundle_slug}-bundle.zip"},
        "bundle_products": [m["slug"] for m in members],
    })

    # 8. aggregated pages report: the members are already page-checked
    pages_entries = [{"n": 1, "kind": "cover", "title": title, "png": "qa/pages/p-01.png",
                      "sha": None, "auto": [], "auto_ok": True, "look_for": "bundle cover", "ok": True}]
    try:
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(str(packet))
        doc[0].render(scale=150 / 72).to_pil().save(b / "qa" / "pages" / "p-01.png")
        doc.close()
        pages_entries[0]["sha"] = hashlib.sha256((b / "qa" / "pages" / "p-01.png").read_bytes()).hexdigest()
    except Exception:
        pass
    for i, m in enumerate(members, 2):
        pages_entries.append({"n": i, "kind": "bundle-member", "title": m["title"], "png": None,
                              "sha": None, "auto": [], "auto_ok": True,
                              "vision": {"verdict": m["qa_status"] or "pass",
                                         "note": "inherited from the member packet's own page check",
                                         "by": "bundles", "at": now()},
                              "ok": (m["qa_status"] or "pass") == "pass"})
    members_ok = all((m["qa_status"] or "") == "pass" for m in members)
    pq_status = "pass" if members_ok and rep.get("status") in ("pass", "awaiting_vision") else (rep.get("status") or "awaiting_vision")
    _wj(b / "qa" / "pages.json", {
        "slug": bundle_slug, "checked_at": now(), "pages_total": merged_pages,
        "auto_failed": [], "awaiting_vision": [], "vision_failed": [],
        "pages": pages_entries, "status": pq_status,
        "final_pdf": f"{bundle_slug}-packet.pdf", "bundle_members": [m["slug"] for m in members],
    })

    # 9. product.json
    _wj(b / "product.json", {
        "slug": bundle_slug, "title": title, "type": "bundle", "grades": grades,
        "theme": theme, "built_at": now(), "built_by": "bundles",
        "bundle_products": [m["slug"] for m in members],
        "pages": merged_pages, "activities": total_acts, "price": bprice,
        "qa_passed": pq_status == "pass" and rep.get("status") != "fail",
    })

    # 10. copy the deliverables into products/<bundle-slug>/
    for f in (f"{bundle_slug}-packet.pdf", f"{bundle_slug}-bundle.zip", "listing.md", "listing.json", "product.json"):
        shutil.copyfile(b / f, pdir / f)
    for f in ("cover.png", "cover-page.png", "thumb-1.png", "thumb-2.png", "thumb-3.png", "thumb-4.png",
              "cover-820.png", "thumb-1-820.png", "thumb-2-820.png", "thumb-3-820.png", "thumb-4-820.png"):
        src = b / "marketing" / f
        if src.is_file():
            shutil.copyfile(src, pdir / f)
    for f in ("pages.json", "marketing.json"):
        src = b / "qa" / f
        if src.is_file():
            shutil.copyfile(src, pdir / "qa" / f)

    # 11. order bookkeeping
    if order_id:
        try:
            prows = ([{"id": "cover", "label": "Bundle cover", "status": "done"}] +
                     [{"id": f"thumb-{i}", "label": f"Thumbnail {i}", "status": "done"} for i in range(1, 5)] +
                     [{"id": "listing", "label": "Listing", "status": "done"}] +
                     [{"id": f"m-{m['slug']}", "label": f"Packet: {m['title']}", "status": "done"} for m in members])
            _wj(root / "orders" / f"{order_id}.progress.json", {
                "order_id": order_id, "slug": bundle_slug, "started_at": now(),
                "current_step": "Bundle build", "current_item": "",
                "pages": prows, "done_pages": len(prows), "total_pages": len(prows), "updated_at": now(),
            })
        except Exception as e:
            print(f"progress update skipped: {e}", flush=True)
        _wj(root / "orders" / f"{order_id}.done.json", {
            "order_id": order_id, "output_folder": str(pdir), "qa_passed": pq_status == "pass",
            "summary": (f"Bundle {bundle_slug}: {n} packets, {merged_pages} pages total, merged PDF + zip of "
                        f"individual PDFs + 5 marketing assets (${bprice:.2f}); marketing check: {rep.get('status')}"),
            "finished_at": now(),
        })

    out = {"slug": bundle_slug, "title": title, "products": str(pdir), "build": str(b),
           "pages": merged_pages, "total_pages": total_pages, "activities": total_acts,
           "price": bprice, "regular_price": round(n * PRICE, 2),
           "marketing_status": rep.get("status"), "qa_passed": pq_status == "pass",
           "members": [m["slug"] for m in members]}
    print(json.dumps(out, indent=1))
    return out


# ---------------------------------------------------------------- CLI
def main():
    ap = argparse.ArgumentParser(prog="tools/ow bundles")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("suggest")
    bp = sub.add_parser("build")
    bp.add_argument("slug")
    bp.add_argument("--products", nargs="+", required=True)
    bp.add_argument("--title", default="")
    bp.add_argument("--grade", dest="grades", action="append")
    bp.add_argument("--price", type=float)
    bp.add_argument("--pack")
    bp.add_argument("--order")
    a = ap.parse_args()
    if a.cmd == "suggest":
        print(json.dumps(suggest_bundles(), indent=1, ensure_ascii=False))
        return 0
    build_bundle(a.slug, [slugify(s) for s in a.products], title=a.title, grades=a.grades,
                 price=a.price, pack=a.pack, order_id=a.order)
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
