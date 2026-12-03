"""What the top TpT products for a search term actually deliver.

  tools/ow competitors "<search term>" [--grade K] [--refresh]

One request to TpT's search page returns the top ~24 products with title, price, review count,
tags and a ~500 character description snippet ("What's included: ..."). From those this module
reads, for each product, the skills and formats it claims (counting, ten frames, CVC words,
crafts, cut-and-paste, bingo, Google Slides...) and maps them onto our own page types, so a
blueprint can say what the market already sells for this term and where the gap is.

It never fetches individual product pages or previews: one search request per term, cached for
a week in shared/competitors/<term>.json, and paced behind the shared TpT lock by the server.

Output (scan()):
  {"term", "grade", "total", "fetched_at", "products": [{title, url, price, reviews, pages,
   skills[], formats[]}], "summary": {"skills": {skill: n}, "formats": {format: n},
   "median_price", "median_pages", "median_reviews", "crowded": [...], "gaps": [...],
   "not_no_prep": n}}
"""
from __future__ import annotations

import datetime
import json
import re
import statistics as st
import sys
import urllib.parse
from pathlib import Path

from .common import ROOT

import os
CACHE = Path(os.environ.get("TPT_COMPETITOR_CACHE") or (ROOT / "shared" / "competitors"))
TTL_DAYS = 7

# skill label -> (regex over title + snippet, our page types that teach it, subject, grades)
SKILLS = {
    "counting":            (r"\bcount(ing)?\b|how many|one[- ]to[- ]one", ("count_and_circle", "count_and_write"), "math", "prek k"),
    "number tracing":      (r"trac(e|ing) (the )?numb|number (formation|writing|tracing)|numerals?", ("trace_numbers",), "math", "prek k"),
    "ten frames":          (r"ten[- ]frames?", ("ten_frames",), "math", "k 1"),
    "addition":            (r"\badd(ition|ing)?\b|sums?\b", ("addition_pictures", "number_line_jumps"), "math", "k 1 2"),
    "subtraction":         (r"subtract(ion|ing)?|take[- ]away", ("subtraction_crossout",), "math", "k 1 2"),
    "number bonds":        (r"number bonds?|part[- ]part[- ]whole", ("number_bonds",), "math", "k 1"),
    "number order":        (r"number (order|sense)|missing numbers?|before (and|&) after|number line", ("missing_numbers", "number_line_jumps"), "math", "k 1"),
    "comparing":           (r"compar(e|ing)|greater|less than|more or (less|fewer)|bigger|smaller", ("compare_quantities", "bigger_smaller"), "math", "prek k 1"),
    "patterns":            (r"pattern", ("pattern_ab",), "math", "prek k"),
    "shapes":              (r"\bshapes?\b|2d|3d|geometry", ("trace_shapes", "shape_hunt"), "math", "prek k 1"),
    "graphing":            (r"graph(ing|s)?\b|tally|data", ("picture_graph", "read_bar_graph"), "math", "k 1 2"),
    "measurement":         (r"measur(e|ing|ement)|length|taller|longer|non[- ]standard", ("measure_length", "order_by_size"), "math", "prek k 1"),
    "telling time":        (r"telling time|clocks?\b|o'?clock|half[- ]hour", ("clock_time",), "math", "1 2"),
    "place value":         (r"place value|tens and ones|base[- ]ten", ("tens_ones",), "math", "1 2"),
    "money":               (r"\bmoney\b|coins?\b|pennies|nickels|dimes|quarters", ("count_money",), "math", "1 2"),
    "multiplication":      (r"arrays?\b|multiplication|repeated addition|equal groups", ("arrays",), "math", "2"),
    "color by number":     (r"colou?r[- ]by[- ](number|code|letter|sight word)", ("color_by_code",), "math", "prek k 1"),
    "letters":             (r"\bletters?\b|alphabet|abc|upper ?case|lower ?case", ("trace_words", "letter_sound_write"), "literacy", "prek k"),
    "beginning sounds":    (r"beginning sounds?|initial sounds?|first sounds?|phonemic", ("beginning_sound", "letter_sound_write"), "literacy", "prek k"),
    "cvc words":           (r"\bcvc\b|short vowel", ("letter_sound_write", "read_and_match"), "literacy", "k 1"),
    "sight words":         (r"sight words?|high[- ]frequency", ("trace_words", "fill_in_the_blank"), "literacy", "k 1"),
    "rhyming":             (r"rhym", ("match_same",), "literacy", "prek k"),
    "syllables":           (r"syllable", ("syllable_clap",), "literacy", "k 1"),
    "digraphs":            (r"digraphs?|consonant blends?|\b(sh|ch|th|wh)[ ,/]+(sh|ch|th|wh)\b", ("digraph_sort",), "literacy", "1 2"),
    "compound words":      (r"compound words?", ("compound_words",), "literacy", "1 2"),
    "reading":             (r"reading comprehension|read(ing)? passages?|comprehension|decodable|emergent reader|mini[- ]book", ("reading_comprehension", "read_and_match"), "literacy", "k 1 2"),
    "writing":             (r"\bwriting\b|write (a|the) sentence|journal|writing prompts?|sentence (starters?|writing)|thankful", ("sentence_starter", "list_writing", "trace_sentences"), "literacy", "k 1 2"),
    "vocabulary":          (r"vocabulary|word (wall|cards)|picture words", ("label_picture", "trace_and_copy_words"), "literacy", "prek k 1"),
    "word search":         (r"word searche?s?|word find", ("word_search",), "literacy", "1 2"),
    "position words":      (r"positional words?|position words?|above|below|beside", ("position_words",), "literacy", "prek k"),
    "fine motor":          (r"fine motor|tracing lines|cutting practice|scissor skills", ("trace_shapes", "dot_to_dot"), "readiness", "prek k"),
    "sorting":             (r"\bsort(ing)?\b|categor", ("category_sort", "digraph_sort"), "readiness", "prek k 1"),
    "sequencing":          (r"sequenc(e|ing)|first,? next|life cycle|order of events", ("sequence_123", "order_by_size"), "readiness", "prek k 1"),
    "visual discrimination": (r"visual discrimination|find (and|&) colou?r|i spy|matching|match(es)?\b", ("find_and_color", "match_same"), "readiness", "prek k"),
    "dot to dot":          (r"dot[- ]to[- ]dot|connect the dots", ("dot_to_dot",), "readiness", "prek k"),
    "mazes":               (r"\bmazes?\b", ("maze",), "readiness", "prek k"),
}

# formats a buyer sees; the vulnerable ones are what a no-prep packet beats
FORMATS = {
    "no prep":        r"no[- ]?prep|print (and|&) go",
    "worksheets":     r"worksheets?|printables?",
    "answer keys":    r"answer keys?",
    "craft":          r"\bcrafts?\b|craftivit",
    "cut and paste":  r"cut (and|&) paste|cut,? (and )?glue|scissors|cut out|glue",
    "game":           r"\bgames?\b|bingo|board game|scoot|spin",
    "centers":        r"\bcent(er|re)s?\b|task cards?|stations?",
    "coloring pages": r"colou?ring (pages?|sheets?)",
    "digital":        r"google slides|seesaw|boom cards|digital|powerpoint|easel",
    "bundle":         r"\bbundle\b|growing bundle",
    "differentiated": r"differentiat|two levels|levels? of",
}
VULNERABLE = ("craft", "cut and paste", "game", "digital", "centers")


def _key(term: str, grade: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", "-", f"{term} {grade or ''}".lower()).strip("-")[:80]


def _tags(o: dict, x: dict) -> list[str]:
    out = []
    for t in x.get("taxonomyTags") or []:
        ref = t.get("__ref") if isinstance(t, dict) else None
        if ref and ref.startswith("ResourceTaxonomyTag:"):
            out.append(ref.split(":", 1)[1])
    return out


def classify(slugs) -> dict:
    """Split rival taxonomy slugs into the buckets TpT's own form uses.

    The subject areas a product is filed under are right there in the search cache
    ('basic-operations', 'numbers', 'place-value'), so the blueprint can plan against the
    subjects the winners actually claim instead of guessing from the title.
    """
    from . import tpt_vocab as TV
    subs, grades, tags = [], [], []
    for s in slugs or ():
        if s in TV.SUBJECT_SLUGS and TV.SUBJECT_SLUGS[s] not in subs:
            subs.append(TV.SUBJECT_SLUGS[s])
        elif s in TV.GRADE_SLUGS and TV.GRADE_SLUGS[s] not in grades:
            grades.append(TV.GRADE_SLUGS[s])
        if s in TV.TAG_SLUGS and TV.TAG_SLUGS[s] not in tags:
            tags.append(TV.TAG_SLUGS[s])
    return {"subjects": subs, "grades_claimed": grades, "tag_names": tags}


def _pages(text: str) -> int | None:
    m = re.search(r"\b(\d{1,3})\s*(?:total\s+)?(?:printable\s+)?(?:pages|worksheets|activities|printables)\b", text, re.I)
    if m and 3 <= int(m.group(1)) <= 300:
        return int(m.group(1))
    return None


def analyse(title: str, snippet: str, tags=()) -> dict:
    """Skills and formats one product claims, from its title, snippet and tags."""
    text = " ".join([title or "", snippet or "", " ".join(tags or ())]).lower()
    skills = [k for k, (rx, *_rest) in SKILLS.items() if re.search(rx, text)]
    formats = [k for k, rx in FORMATS.items() if re.search(rx, text)]
    return {"skills": skills, "formats": formats, "pages": _pages(text)}


def parse_search(html: str) -> tuple[int | None, list[dict]]:
    """TpT's /browse page embeds an Apollo cache (ROOT_QUERY); read the result list out of it."""
    i = html.find('"ROOT_QUERY"')
    if i < 0:
        raise ValueError("search page had no result data (layout changed or request blocked)")
    s = html.rfind("{", 0, i)
    o, _ = json.JSONDecoder().raw_decode(html[s:])
    rq = o["ROOT_QUERY"]
    ks = [k for k in rq if k.startswith("searchResources")]
    if not ks:
        raise ValueError("search result block not found")
    r = rq[ks[0]]
    out = []
    for ref in r.get("resources") or []:
        x = o.get(ref.get("__ref"), {})
        price = ((x.get("pricing") or {}).get("nonTransferableLicenses") or {}).get("price")
        snip = re.sub(r"\s+", " ", str(x.get("descriptionSnippet") or "")).strip()
        tags = _tags(o, x)
        a = analyse(x.get("title") or "", snip, tags)
        mx = classify(tags)
        slug = x.get("canonicalSlug") or ""
        out.append({"title": x.get("title") or "", "price": price, "reviews": x.get("totalEvaluations") or 0,
                    "url": ("https://www.teacherspayteachers.com/Product/" + slug) if slug else "",
                    "snippet": snip[:400], "tags": tags,
                    "subjects": mx["subjects"], "tag_names": mx["tag_names"],
                    "grades_claimed": mx["grades_claimed"], **a})
    return r.get("totalCount"), out


def _band(grade: str | None) -> str:
    g = (grade or "").lower().replace("-", "")
    if "pre" in g: return "prek"
    if g.startswith("1") or "first" in g: return "1"
    if g.startswith("2") or "second" in g: return "2"
    return "k"


def summarise(products: list[dict], grade: str | None = None) -> dict:
    """What the top products share, what is crowded, and which on-grade skills nobody sells."""
    top = products[:24]
    n = max(1, len(top))
    sk: dict[str, int] = {}; fm: dict[str, int] = {}
    sj: dict[str, int] = {}; tg: dict[str, int] = {}
    for p in top:
        for s in p["skills"]: sk[s] = sk.get(s, 0) + 1
        for f in p["formats"]: fm[f] = fm.get(f, 0) + 1
        for s in p.get("subjects") or []: sj[s] = sj.get(s, 0) + 1
        for t in p.get("tag_names") or []: tg[t] = tg.get(t, 0) + 1
    band = _band(grade)
    on_grade = [k for k, v in SKILLS.items() if band in v[3].split()]
    prices = [float(p["price"]) for p in top if isinstance(p.get("price"), (int, float)) and p["price"] > 0]
    pages = [p["pages"] for p in top if p.get("pages")]
    revs = [int(p["reviews"]) for p in top if p.get("reviews") is not None]
    crowded = [k for k, v in sorted(sk.items(), key=lambda kv: -kv[1]) if v / n >= 0.25]
    # a gap is an on-grade skill NO top product mentions; ranked so core skills come first
    gaps = [k for k in on_grade if not sk.get(k) and k not in ("mazes", "color by number")][:10]
    return {
        "skills": dict(sorted(sk.items(), key=lambda kv: -kv[1])),
        "formats": dict(sorted(fm.items(), key=lambda kv: -kv[1])),
        "subjects": dict(sorted(sj.items(), key=lambda kv: -kv[1])),
        "subject_areas": [k for k, _ in sorted(sj.items(), key=lambda kv: -kv[1])][:3],
        "tag_names": dict(sorted(tg.items(), key=lambda kv: -kv[1])),
        "median_price": round(st.median(prices), 2) if prices else None,
        "median_pages": round(st.median(pages)) if pages else None,
        "median_reviews": round(st.median(revs)) if revs else None,
        "crowded": crowded,
        "gaps": gaps,
        "not_no_prep": sum(1 for p in top if any(f in p["formats"] for f in VULNERABLE) and "no prep" not in p["formats"]),
        "sample": len(top),
        "page_types": {k: list(SKILLS[k][1]) for k in set(crowded) | set(gaps)},
    }


def planned_subjects(order_id: str | None = None, term: str | None = None, grade: str | None = None,
                     valid=None, skip=()) -> dict:
    """The subject areas the blueprint planning's top TpT competitors file their listings under.

    Source order (the first source that has any competitor subject data wins; sources are never mixed):
      1. the order's blueprint: control-center/data/blueprints/<order_id>.json  market.summary
      2. the shared competitor cache for the same term/grade (also the blueprint's own query)
    Within a source: summary["subject_areas"] (top 3 by count, see summarise()), topped up with the
    next most common entries of summary["subjects"] when some of those are not selectable.
    `valid` limits the result to selectable leaf names; `skip` drops names never to be auto-picked.
    Returns {"subjects": [<= 3 leaves], "source": "blueprint:<id>" | "competitor-cache:<file>" | None,
             "raw": [...]}.  Nothing here is derived from our own activities.
    """
    cands: list[tuple[str, dict]] = []
    bterm, bgrade, bquery = term, grade, None
    if order_id:
        bp_path = ROOT / "control-center" / "data" / "blueprints" / f"{order_id}.json"
        try:
            bp = json.loads(bp_path.read_text(encoding="utf-8"))
            mk = bp.get("market") or {}
            cands.append((f"blueprint:{order_id}", mk.get("summary") or {}))
            bterm, bgrade, bquery = bp.get("term") or term, bp.get("grade") or grade, mk.get("query")
        except Exception:
            pass
    keys = []
    if bterm:
        keys.append(_key(bterm, bgrade))
    if bquery:
        keys.append(_key(bquery, ""))
    for k in dict.fromkeys(keys):
        try:
            d = json.loads((CACHE / f"{k}.json").read_text(encoding="utf-8"))
            cands.append((f"competitor-cache:{k}.json", d.get("summary") or {}))
        except Exception:
            pass
    for src, summ in cands:
        ranked = list(summ.get("subject_areas") or [])
        counts = summ.get("subjects") or {}
        ranked += [k for k, _ in sorted(counts.items(), key=lambda kv: -kv[1]) if k not in ranked]
        if not ranked:
            continue
        out: list[str] = []
        for a in ranked:
            if (valid is None or a in valid) and a not in skip and a not in out:
                out.append(a)
            if len(out) >= 3:
                break
        return {"subjects": out, "source": src, "raw": list(summ.get("subject_areas") or [])}
    return {"subjects": [], "source": None, "raw": []}


def scan(term: str, grade: str | None = None, refresh: bool = False, fetch=None) -> dict:
    """Competitor scan for a term, from the week-old cache unless refresh=True.

    fetch(url) -> html is injectable (the server passes its paced, locked TpT getter; tests pass a
    fixture). Without one, control-center/tpt_check.get is used.
    """
    term = (term or "").strip()
    if not term:
        raise ValueError("no term")
    CACHE.mkdir(parents=True, exist_ok=True)
    cp = CACHE / (_key(term, grade) + ".json")
    if cp.exists() and not refresh:
        try:
            d = json.loads(cp.read_text(encoding="utf-8"))
            age = datetime.datetime.now(datetime.timezone.utc) - datetime.datetime.fromisoformat(d["fetched_at"])
            # older cache entries predate subject/tag extraction: refetch them once
            fresh_schema = "subject_areas" in (d.get("summary") or {})
            if age.days < TTL_DAYS and fresh_schema:
                d["cached"] = True
                return d
        except Exception:
            pass
    if fetch is None:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "control-center"))
        import tpt_check
        fetch = tpt_check.get
    # add the grade unless the term already names it as a WORD ("k" is inside "thanksgiving")
    q = term if not grade or re.search(r"\b%s\b" % re.escape(grade.lower()), term.lower()) else f"{term} {grade}"
    html = fetch("https://www.teacherspayteachers.com/browse?search=" + urllib.parse.quote(q))
    total, products = parse_search(html)
    d = {"term": term, "grade": grade, "query": q, "total": total,
         "fetched_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
         "products": products, "summary": summarise(products, grade), "cached": False}
    tmp = cp.with_suffix(".tmp"); tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(cp)
    return d


def brief(d: dict, n: int = 8) -> str:
    """The scan as a short text block for the blueprint prompt."""
    s = d["summary"]
    lines = [f"TpT search '{d.get('query') or d['term']}': {d.get('total') or '?'} results; top {s['sample']} read.",
             f"Median price ${s['median_price']}, median pages {s['median_pages']}, median reviews {s['median_reviews']}.",
             "Skills the top products cover (count of products): " + ", ".join(f"{k} {v}" for k, v in list(s["skills"].items())[:12]),
             "Formats: " + ", ".join(f"{k} {v}" for k, v in s["formats"].items()),
             "Subject areas the top products file under: " +
             (", ".join(f"{k} {v}" for k, v in list(s.get("subjects", {}).items())[:8]) or "none recorded"),
             "Tag vocabulary they use: " +
             (", ".join(f"{k} {v}" for k, v in list(s.get("tag_names", {}).items())[:10]) or "none recorded"),
             f"{s['not_no_prep']} of {s['sample']} are crafts, games, centers or digital without a no-prep claim.",
             "Crowded (sold by 25%+ of the top products): " + (", ".join(s["crowded"]) or "none"),
             "On-grade skills almost nobody in the top results sells: " + (", ".join(s["gaps"]) or "none"),
             "Top products:"]
    for p in d["products"][:n]:
        lines.append(f"- {p['title'][:90]} | ${p.get('price')} | {p.get('reviews')} reviews | "
                     f"subjects: {', '.join(p.get('subjects') or []) or '-'} | "
                     f"skills: {', '.join(p['skills'][:6]) or '-'} | formats: {', '.join(p['formats'][:4]) or '-'}")
    return "\n".join(lines)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="tools/ow competitors")
    ap.add_argument("term"); ap.add_argument("--grade"); ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    d = scan(a.term, a.grade, a.refresh)
    print(json.dumps(d, indent=1, ensure_ascii=False) if a.json else brief(d))
    return 0


if __name__ == "__main__":
    sys.exit(main())
