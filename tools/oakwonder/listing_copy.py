"""SEO copy for TpT packet listings, ported from the admin console.
Pricing, form tags, file slots and upload behavior belong to the caller.

Everything is derived from content.json + meta.json (the packet's real activities and page counts), so the
listing can never promise more than the PDF holds. The description is PLAIN TEXT: both uploaders type it into
TpT's editor line by line, so markdown (**bold**) would show up literally on the product page.
"""
from __future__ import annotations

import re

# ------------------------------------------------------------------ grade / theme vocabulary
GRADE_WORD = {"Preschool": "preschool", "Kindergarten": "kindergarten", "1st Grade": "first grade",
              "2nd Grade": "second grade", "3rd Grade": "third grade"}
GRADE_SHORT = {"Preschool": "PREK", "Kindergarten": "K", "1st Grade": "1ST", "2nd Grade": "2ND", "3rd Grade": "3RD"}
GRADE_TOKEN = {"Preschool": "PK", "Kindergarten": "K", "1st Grade": "1", "2nd Grade": "2", "3rd Grade": "3"}

# theme regex -> (display name, month/season word, TpT tag)
THEMES = (
    (r"martin luther king|\bmlk\b", "Martin Luther King Jr.", "January", "Martin Luther King Day"),
    (r"new year", "New Year", "January", "New Year"),
    (r"groundhog", "Groundhog Day", "February", "Groundhog Day"),
    (r"100th day|hundredth day", "100th Day of School", "February", "Activities"),
    (r"black history", "Black History Month", "February", "Black History Month"),
    (r"president", "Presidents' Day", "February", "Presidents' Day"),
    (r"lunar new year|chinese new year", "Lunar New Year", "January", "Lunar New Year"),
    (r"st\.? patrick|leprechaun|shamrock", "St. Patrick's Day", "March", "St. Patrick's Day"),
    (r"earth day", "Earth Day", "April", "Earth Day"),
    (r"easter", "Easter", "Spring", "Easter"),
    (r"mother'?s day", "Mother's Day", "May", "Mother's Day"),
    (r"end of (the )?year", "End of Year", "June", "End of Year"),
    (r"thanksgiving|turkey", "Thanksgiving", "November", "Thanksgiving"),
    (r"veterans", "Veterans Day", "November", "Veterans Day"),
    (r"halloween|trick or treat", "Halloween", "October", "Halloween"),
    (r"christmas|gingerbread|santa|reindeer", "Christmas", "December", "Christmas-Chanukah-Kwanzaa"),
    (r"winter|snow|penguin|arctic|mitten", "Winter", "Winter", "Winter"),
    (r"back to school|first day", "Back to School", "September", "Back to School"),
    (r"\bfall\b|autumn|pumpkin|apple|leaves|acorn", "Fall", "Fall", "Autumn"),
    (r"spring|flower|butterfl|rain", "Spring", "Spring", "Spring"),
    (r"summer|beach|ocean", "Summer", "Summer", "Summer"),
)
MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september",
          "october", "november", "december")

ELA_STRANDS = {"RF", "RL", "RI", "W", "L", "SL"}
MATH_DOMAINS = {"CC", "OA", "NBT", "MD", "G", "NF"}


def theme_info(content: dict, slug: str = "") -> dict:
    hay = " ".join(str(content.get(k) or "") for k in ("theme", "term", "title")) + " " + slug
    hay = hay.lower()
    for rx, name, season, tag in THEMES:
        if re.search(rx, hay):
            return {"name": name, "season": season, "tag": tag}
    m = next((mo for mo in MONTHS if mo in hay), None)
    if m:
        return {"name": m.title(), "season": m.title(), "tag": None}
    raw = (content.get("theme") or content.get("term") or "").strip()
    return {"name": raw.title() if raw else "", "season": "", "tag": None}


# ------------------------------------------------------------------ subjects / skill buckets
BUCKETS = (
    ("Sentence Building & Writing", ("picture_sentence", "trace_sentences", "trace_and_copy_words", "label_picture",
                                     "sentence_starter", "list_writing", "how_to_writing", "opinion_writing",
                                     "fix_sentence", "friendly_letter", "trace_words", "letter_sound_write"), ("writing",)),
    ("Phonics, Sight Words & Reading", ("read_and_match", "syllable_clap", "beginning_sound", "rhyme", "cvc",
                                        "digraph_sort", "blends_cvce", "vowel_teams", "compound_words",
                                        "reading_comprehension", "fill_in_the_blank", "sight_word"), ("literacy", "reading", "ela")),
    ("Math & Number Sense", ("trace_numbers", "count_and_circle", "count_and_write", "ten_frames", "addition_pictures",
                             "subtraction_crossout", "number_line_jumps", "number_bonds", "compare_quantities",
                             "missing_numbers", "pattern_ab", "bigger_smaller", "order_by_size", "picture_graph",
                             "shape_hunt", "clock_time", "tens_ones", "measure_length", "count_money", "arrays",
                             "read_bar_graph", "trace_shapes", "word_problem"), ("math",)),
    ("Word Puzzles & Critical Thinking", ("word_search", "hidden_picture", "secret_code", "category_sort", "maze",
                                          "crossword", "scramble", "position_words"), ("readiness", "puzzle")),
)

# one distinct line per activity type: no repeated boilerplate across bullets
TYPE_BLURB = {
    "picture_sentence": "look at a picture and write one complete sentence about it",
    "trace_sentences": "trace and write short theme sentences with capitals and periods",
    "trace_and_copy_words": "trace, then copy theme sight words on their own",
    "label_picture": "label a theme scene with words from a picture word bank",
    "read_and_match": "read short sentences and match each one to its picture",
    "category_sort": "sort pictures into two categories",
    "syllable_clap": "clap and count the syllables in theme words",
    "word_search": "find short theme words hidden in a grid",
    "hidden_picture": "spot and circle the hidden pictures (visual discrimination)",
    "secret_code": "crack a number code to reveal letters and words",
    "beginning_sound": "match pictures to their beginning sounds",
}


# second activity of the same type: a different line, never the same boilerplate twice
TYPE_BLURB_2 = {
    "picture_sentence": "a second picture scene for more independent sentence writing",
    "trace_sentences": "more sentence tracing with new theme sentences",
    "trace_and_copy_words": "a fresh set of theme words to trace and copy",
    "label_picture": "label a second scene for extra vocabulary practice",
    "read_and_match": "more read-and-match practice with new sentences",
    "category_sort": "a second picture sort with new categories",
    "word_search": "a second word hunt with new theme words",
}


def _bucket(a: dict) -> str:
    t = str(a.get("type") or "").lower(); k = str(a.get("kind") or "").lower()
    for name, types, kinds in BUCKETS:
        if t in types:
            return name
    for name, types, kinds in BUCKETS:
        if k in kinds:
            return name
    return "Skill Practice"


SCIENCE_TYPES = ("living_nonliving", "weather_seasons", "five_senses", "animal_habitats", "plant_parts",
                 "sink_float", "plant_life_cycle")


def subject_word(acts: list[dict], hay: str = "") -> str:
    if acts and sum(1 for a in acts if str(a.get("type") or "") in SCIENCE_TYPES or str(a.get("kind") or "").lower() == "science") * 2 >= len(acts):
        return "Science"
    b = [_bucket(a) for a in acts]
    if not b or all(x == "Skill Practice" for x in b):
        h = (hay or "").lower()
        if re.search(r"\bmath|count|number|addition|subtraction", h):
            return "Math & Literacy" if re.search(r"literacy|reading|writing|phonics", h) else "Math"
        if "writing" in h:
            return "Writing"
        return "Literacy"
    w = sum(x == BUCKETS[0][0] for x in b); r = sum(x == BUCKETS[1][0] for x in b); m = sum(x == BUCKETS[2][0] for x in b)
    if m and (w or r):
        return "Math & Literacy"
    if m:
        return "Math"
    if w and r:
        # Marketing QA treats "writing" and "literacy" as one ELA family, so a title that
        # says Writing must have writing on at least half the activities. A mixed literacy
        # packet with only a few writing pages is Literacy, not "Writing & Literacy".
        from . import mqa as MQA
        n = max(1, len(acts))
        writing = sum(1 for a in acts if MQA._is_writing(a))
        if writing / n < 0.5:
            return "Literacy"
        return "Writing & Literacy"
    if w:
        return "Writing"
    return "Literacy"


def has_math(acts):
    return any(_bucket(a) == BUCKETS[2][0] for a in acts)


def has_ela(acts):
    return any(_bucket(a) in (BUCKETS[0][0], BUCKETS[1][0], BUCKETS[3][0]) for a in acts)


# ------------------------------------------------------------------ title
def seo_title(content: dict, grades: list[str], acts: list[dict], slug: str = "") -> str:
    """Topic + Format + Grade + Month/Season + No Prep, <= 80 chars, no repeated words."""
    th = theme_info(content, slug)
    topic = th["name"] or (content.get("title") or slug.replace("-", " ")).split(" for ")[0].strip()
    subj = subject_word(acts, f"{content.get('title', '')} {content.get('term', '')} {slug}")
    if subj == "Science":
        # "1st grade science" -> "Science": the grade is already in the title, and "Science" is the format word
        topic = re.sub(r"\b(prek|pre-k|preschool|kindergarten|k|1st|2nd|first|second|grade|science|activities|activity)\b", " ", topic, flags=re.I)
        topic = " ".join(w[:1].upper() + w[1:] for w in topic.split())
        if not topic:
            topic = "Science"
    g = grades[0] if grades else "Kindergarten"
    season = th["season"]
    if season and season.lower() in topic.lower():
        season = ""
    fmt = f"{subj} Activities" if "Math" not in subj or "Literacy" in subj else f"{subj} Worksheets"
    if subj == "Science" and topic == "Science":
        fmt = "Activities"
    variants = [
        f"{topic} {fmt} | {g} {season} No Prep",
        f"{topic} {fmt} | {g} {season}",
        f"{topic} {fmt} | {g} No Prep",
        f"{topic} {subj} | {g} No Prep",
        f"{topic} {subj} | {g}",
    ]
    for v in variants:
        v = re.sub(r"\s+", " ", v).strip()
        if len(v) <= 80:
            return v
    # Never ship a dangling separator or a grade cut in half ("|" / "| 2nd"): drop whole
    # trailing words, then any separator or connector left at the end.
    tail = variants[-1][:80]
    if len(variants[-1]) > 80:
        tail = tail.rsplit(" ", 1)[0]
    tail = re.sub(r"[\s|•\-]+", " ", tail) if tail.rstrip().endswith(("|", "•", "-")) else tail
    tail = tail.strip()
    while tail and (tail[-1] in "|•-&+" or tail.split()[-1].lower() in ("and", "or")):
        tail = tail[:-1].strip() if tail[-1] in "|•-&+" else tail.rsplit(" ", 1)[0]
    if "|" in tail:
        head, _, rest = tail.rpartition("|")
        if rest.strip().lower() in ("1st", "2nd", "k", "prek", "pre-k", "first", "second", "grade"):
            tail = head.strip()
    return tail.strip(" |•-")


# ------------------------------------------------------------------ standards
def _std_parts(std: str):
    """(grade_token, domain) for CCSS codes: CCSS.ELA-LITERACY.RF.K.3.A, CCSS.MATH.CONTENT.K.CC.A.1, K.CC.1, PK.CC.1."""
    s = str(std or "").strip().upper()
    s = re.sub(r"^CCSS\.(ELA-LITERACY|MATH\.CONTENT|MATH)\.", "", s)
    parts = [p for p in s.split(".") if p]
    if len(parts) < 2:
        return None, None
    if parts[0] in ELA_STRANDS:
        return parts[1], parts[0]
    return parts[0], parts[1]


def filter_standards(stds: list[str], grades: list[str], acts: list[dict]) -> list[str]:
    want = {GRADE_TOKEN.get(g) for g in grades if GRADE_TOKEN.get(g)} or {"K"}
    ela, math = has_ela(acts) or not has_math(acts), has_math(acts)
    out = []
    for st in stds:
        g, dom = _std_parts(st)
        if g not in want:
            continue
        if dom in ELA_STRANDS and not ela:
            continue
        if dom in MATH_DOMAINS and not math:
            continue
        if dom not in ELA_STRANDS and dom not in MATH_DOMAINS:
            continue
        if st not in out:
            out.append(st)
    return out


# ------------------------------------------------------------------ keywords
def clean_keywords(content: dict, grades: list[str], acts: list[dict], slug: str = "", *, n_keys: int = 0) -> list[str]:
    th = theme_info(content, slug)
    gw = GRADE_WORD.get(grades[0], "kindergarten") if grades else "kindergarten"
    topic = th["name"].lower().replace(".", "").replace("jr", "").strip() or (content.get("term") or "").lower()
    topic = re.sub(r"\s+", " ", topic).strip()
    subj = subject_word(acts, f"{content.get('title', '')} {content.get('term', '')} {slug}").lower().replace(" & ", " and ")
    season = th["season"].lower()
    kws = []
    if "martin luther king" in topic:
        kws += ["mlk day activities", f"mlk day {gw}", "martin luther king jr activities"]
    kws += [f"{topic} activities", f"{topic} {gw}"]
    if season:
        kws += [f"{season} {subj.split(' and ')[0]} {gw}", f"{season} morning work", f"{season} no prep {gw}"]
    kws += [f"{gw} {subj} worksheets", f"{gw} {subj} centers"]
    types = {str(a.get("type") or "") for a in acts}
    if types & {"picture_sentence", "trace_sentences", "fix_sentence"}:
        kws.append("sentence writing")
    if "picture_sentence" in types:
        kws.append("picture sentences")
    if "sight_word" in types:
        kws += ["sight words practice"]
    if types & {"beginning_sound", "syllable_clap"}:
        kws += ["phonemic awareness", "beginning sounds"]
    if types & {"word_search", "secret_code", "hidden_picture"}:
        kws += ["word work puzzles"]
    if has_math(acts):
        kws += [f"{gw} math centers", "number sense"]
    kws += [f"{gw} morning work", "early finishers", "sub plans", "no prep printables"]
    if n_keys:
        kws.append("answer keys included")
    out = []
    for k in kws:
        k = re.sub(r"\s+", " ", k.replace("'", "")).strip().lower()
        if k and len(k) <= 50 and k not in out and not re.search(r"\s(k|pk|1|2)$", k):
            out.append(k)
    return out[:20]


# ------------------------------------------------------------------ description
def _dedupe_skill(a: dict, seen: set) -> str:
    t = str(a.get("type") or "")
    s = TYPE_BLURB.get(t) or str(a.get("skill") or "skill practice").strip().rstrip(".")
    s = s[0].lower() + s[1:] if s else s
    if s in seen:
        s = TYPE_BLURB_2.get(t) or f"extra practice: {s}"
    if s in seen:
        s = f"{s} (new theme words)"
    seen.add(s)
    return s


def build_description(content: dict, meta: dict, acts: list[dict], grades: list[str], page_count: int,
                      n_keys: int, store: str,
                      slug: str = "") -> str:
    th = theme_info(content, slug)
    n = int(meta.get("activities") or 0) or len(acts)
    g = grades[0] if grades else "Kindergarten"
    gw = GRADE_WORD.get(g, "kindergarten")
    subj = subject_word(acts, f"{content.get('title', '')} {content.get('term', '')} {slug}")
    topic = th["name"] or (content.get("title") or "").split(" for ")[0]
    season = th["season"]
    when = f"{season} " if season and season.lower() not in topic.lower() else ""
    sp = f"{n} student activity {'page' if n == 1 else 'pages'}"
    keys_line = (f"{sp} + {n_keys} matching full-page answer {'key' if n_keys == 1 else 'keys'}" if n_keys == n and n_keys else
                 (f"{sp} + {n_keys} full-page answer {'key' if n_keys == 1 else 'keys'}" if n_keys else sp))
    L = []
    L.append(f"Make {when}{subj.lower()} lessons effortless with this {topic} {subj} packet for {g}! "
             f"You get {keys_line}, all themed around {topic} and ready to print.")
    L.append("")
    L.append("The student activities are no prep: print the pages you need and hand out pencils and crayons.")
    L.append("")
    L.append("WHAT'S INCLUDED")
    groups: dict[str, list[dict]] = {}
    for a in acts:
        groups.setdefault(_bucket(a), []).append(a)
    seen: set = set()
    for name, items in groups.items():
        L.append(f"{name} ({len(items)} {'page' if len(items) == 1 else 'pages'})")
        for a in items:
            L.append(f"• {str(a.get('title') or '').strip()}: {_dedupe_skill(a, seen)}")
        L.append("")
    if n_keys:
        L.append(f"Answer Keys: {n_keys} full-page keys for checking student work.")
        L.append("")
    L.append(f"File details: one {page_count}-page PDF ({keys_line}; total includes front matter).")
    L.append("")
    L.append("THESE ACTIVITIES ARE PERFECT FOR:")
    perfect = [f"{g} {season + ' ' if season else ''}{subj.lower()} practice".replace("  ", " "),
               "Morning work and bell ringers", "Literacy centers and small groups" if "Math" not in subj else "Math centers and small groups",
               "Early finishers", "Sub plans and sub tubs", "Homework and take-home practice",
               "Homeschool families"]
    if "martin luther king" in topic.lower():
        perfect.insert(1, "MLK Day and Black History lessons")
    L += [f"• {p}" for p in perfect]
    L.append("")
    L.append(f"Your {gw} students get meaningful, theme-based practice while you get a stress-free plan for the week. "
             f"Download, print and teach - and check the preview to see the pages up close!")
    L.append("")
    L.append(f"© {store}. Single classroom license - please purchase additional licenses for colleagues.")
    return "\n".join(L).strip()


def is_legacy_description(desc: str) -> bool:
    """The old file-manifest description (or any markdown-bold copy the editor would show literally)."""
    d = desc or ""
    return ("Page 1: Cover" in d or "Terms of Use:" in d or "What's Inside (" in d
            or "WHAT'S INCLUDED (" in d or "**" in d or "ACTIVITIES INSIDE:" in d)
