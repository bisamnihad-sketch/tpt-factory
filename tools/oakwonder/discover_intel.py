"""Discover intelligence for iTPT: Weak Top-5 gaps and the evergreen Skill x Grade heatmap.

Every competitor number returned here is read from a real cached TpT snapshot
(shared/competitors, blueprint market.top, seen_terms checks) or from a live
paced TpT search. Nothing is invented. A heatmap cell with no cached scan is
returned as scanned=False ("Not scanned yet") together with its real build
capacity.
"""
from __future__ import annotations

import datetime
import fcntl
import json
import os
import re
import statistics as st
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path

from . import blueprints as BPL
from . import competitors as COMP
from . import themestore as THEMES

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "control-center" / "data"
GAPS_CACHE = DATA / "discover_gaps_cache.json"
SEEN = DATA / "seen_terms.json"
COMP_DIR = Path(os.environ.get("TPT_COMPETITOR_CACHE") or (ROOT / "shared" / "competitors"))
BP_DIR = DATA / "blueprints"
WS_BASE = Path("/opt/tpt/workspaces")
OWNER_ROOT = ROOT
LOCK_PATH = DATA / ".tpt-check.lock"

GRADES = ("PreK", "K", "1st", "2nd")
GRADE_WORD = {"PreK": "preschool", "K": "kindergarten", "1st": "1st grade", "2nd": "2nd grade"}

_ANSWER = re.compile(r"answer\s*keys?", re.I)
_NOPREP = re.compile(r"no[\s-]?prep|print\s*(?:and|&)\s*go", re.I)
_PREP = re.compile(
    r"\bcrafts?\b|craftivit|cut\s*(?:and|&)\s*paste|cut,?\s*(?:and\s+)?glue|scissors|cut\s*out|"
    r"task\s*cards?|google\s*slides|seesaw|boom\s*cards|powerpoint|\beasel\b|digital",
    re.I,
)

_CAP: dict[tuple, dict] = {}


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _read(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _write(path, obj) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".gaps.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, indent=1, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def norm_grade(grade) -> str:
    g = str(grade or "").strip().lower().replace("-", "").replace(" ", "")
    if g in ("prek", "pk", "preschool", "prekindergarten"):
        return "PreK"
    if g in ("k", "kindergarten", "kinder"):
        return "K"
    if g in ("1", "1st", "first", "firstgrade", "1stgrade"):
        return "1st"
    if g in ("2", "2nd", "second", "secondgrade", "2ndgrade"):
        return "2nd"
    if g in ("3", "3rd", "third"):
        return "3rd"
    return str(grade or "").strip() or "K"


def grade_in_text(text: str) -> str | None:
    t = str(text or "").lower()
    if re.search(r"\bpre[\s-]?k\b|\bprek\b|\bpreschool|\bpre[\s-]?kindergarten", t):
        return "PreK"
    if re.search(r"\bkindergarten|\bkinder\b", t):
        return "K"
    if re.search(r"\b1st\b|\bfirst grade\b", t):
        return "1st"
    if re.search(r"\b2nd\b|\bsecond grade\b", t):
        return "2nd"
    return None


_GRADE_DROP = {
    "prek", "pre", "preschool", "pk", "kindergarten", "kinder", "k",
    "1st", "first", "2nd", "second", "grade", "grades",
}


def tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", str(text or "").lower())
    out = []
    for w in words:
        if w in _GRADE_DROP or w in out:
            continue
        out.append(w)
    return out


def cache_key(term: str, grade: str | None) -> str:
    g = norm_grade(grade) if grade else (grade_in_text(term) or "")
    return " ".join(tokens(term)) + "|" + g


def _blob(p: dict) -> str:
    bits = [p.get("title") or "", p.get("snippet") or ""]
    for k in ("skills", "formats", "tags", "tag_names"):
        v = p.get(k) or []
        if isinstance(v, list):
            bits.append(" ".join(str(x) for x in v))
        elif v:
            bits.append(str(v))
    return " ".join(bits)


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace("$", "").replace(",", "").strip())
    except Exception:
        return None


def capacity_of(term: str, grade: str) -> dict:
    g = norm_grade(grade) if grade else "K"
    key = (str(term or "").strip().lower(), g)
    if key not in _CAP:
        try:
            cap = BPL.capacity_for(term, [g], 16) or {}
        except Exception as e:
            cap = {"max_pages": 0, "ok": False, "warning": str(e)}
        blocked = THEMES.blocked(term, "")
        max_pages = int(cap.get("max_pages") or 0)
        _CAP[key] = {
            "max_pages": max_pages,
            "capacity_ok": bool(cap.get("ok")),
            "blocked": blocked,
            "buildable": (not blocked) and max_pages > 0,
        }
    return dict(_CAP[key])


def _median(vals):
    vals = [v for v in vals if v is not None]
    if not vals:
        return None
    m = st.median(vals)
    return int(m) if float(m).is_integer() else round(float(m), 2)


def verdict_for(score: int) -> str:
    if score >= 70:
        return "Easy Beat"
    if score >= 50:
        return "Strong Gap"
    if score >= 35:
        return "Moderate"
    return "Competitive"


def analyze_top5(term, grade, listings, result_count=None, *, median_reviews=None,
                 median_price=None, evidence="top5") -> dict:
    """Score how beatable the current top listings are, using only supplied real fields."""
    rows = [p for p in (listings or []) if isinstance(p, dict)][:5]
    n = len(rows)
    summaries = []
    no_key = prep = missing_np = unrated = 0
    reviews = []
    prices = []
    rating_seen = False
    review_seen = False
    for p in rows:
        text = _blob(p)
        has_key = bool(_ANSWER.search(text)) or "answer keys" in [str(x).lower() for x in (p.get("formats") or [])]
        is_prep = bool(_PREP.search(text)) or any(
            str(f).lower() in ("craft", "cut and paste", "digital") for f in (p.get("formats") or [])
        )
        has_np = bool(_NOPREP.search(text)) or any(str(f).lower() == "no prep" for f in (p.get("formats") or []))
        rev = p.get("reviews")
        rev_n = None if rev is None else int(_num(rev) or 0)
        if rev is not None:
            review_seen = True
            reviews.append(rev_n or 0)
        price = _num(p.get("price"))
        if price is not None:
            prices.append(price)
        rating = _num(p.get("rating") if p.get("rating") is not None else p.get("averageRating"))
        if rating is not None:
            rating_seen = True
        low = (rev_n == 0) or (rating is not None and rating < 4.5)
        if not has_key:
            no_key += 1
        if is_prep:
            prep += 1
        if not has_np:
            missing_np += 1
        if low and rev is not None:
            unrated += 1
        summaries.append({
            "title": p.get("title") or "",
            "seller": p.get("seller") or p.get("author") or p.get("store") or None,
            "reviews": rev_n,
            "price": price,
            "rating": rating,
            "url": p.get("url") or "",
            "answer_key": has_key,
            "no_prep": has_np,
            "prep_heavy": is_prep,
            "formats": list(p.get("formats") or [])[:6],
        })

    med_reviews = _median(reviews) if review_seen else _num(median_reviews)
    med_price = _median(prices) if prices else _num(median_price)
    if med_reviews is not None and float(med_reviews).is_integer():
        med_reviews = int(med_reviews)
    if med_price is not None:
        med_price = round(float(med_price), 2)

    parts = {}
    missing = []
    if n:
        parts["answer_key_gap"] = round(25 * no_key / n, 1)
        parts["prep_heavy"] = round(15 * prep / n, 1)
        parts["missing_no_prep"] = round(15 * missing_np / n, 1)
    else:
        missing += ["answer_key_gap", "prep_heavy", "missing_no_prep"]
        parts["answer_key_gap"] = 0
        parts["prep_heavy"] = 0
        parts["missing_no_prep"] = 0

    if med_reviews is None:
        parts["review_moat"] = 0
        missing.append("review_moat")
    elif med_reviews < 25:
        parts["review_moat"] = 25
    elif med_reviews < 75:
        parts["review_moat"] = 14
    elif med_reviews < 200:
        parts["review_moat"] = 6
    else:
        parts["review_moat"] = 0

    if review_seen and n:
        parts["unrated"] = round(10 * unrated / n, 1)
    else:
        parts["unrated"] = 0
        missing.append("unrated")

    if med_price is None:
        parts["price_headroom"] = 0
        missing.append("price_headroom")
    elif med_price >= 5:
        parts["price_headroom"] = 10
    elif med_price >= 3:
        parts["price_headroom"] = 7
    elif med_price >= 2:
        parts["price_headroom"] = 4
    else:
        parts["price_headroom"] = 0

    score = int(round(sum(parts.values())))
    score = max(0, min(100, score))

    chips = []
    if n and no_key:
        if no_key >= max(3, n - 1):
            chips.append(f"No answer keys in {no_key} of the top {n} listings — easy win")
        else:
            chips.append(f"No answer keys in {no_key} of the top {n} listings")
    if med_reviews is not None and med_reviews < 25:
        chips.append(f"Small review lead (median {med_reviews} reviews) — new stores can rank")
    elif med_reviews is not None and med_reviews < 75:
        chips.append(f"Moderate review lead (median {med_reviews} reviews) — a clearer pack can still compete")
    if n and prep:
        chips.append(f"{prep} of the top {n} competitors require cutting or prep — Print & Go wins")
    if n and missing_np >= max(1, (n + 1) // 2):
        chips.append(f"{missing_np} of the top {n} listings do not promise print-and-go — a No Prep pack stands out")
    if review_seen and unrated:
        chips.append(f"{unrated} of the top {n} listings have no reviews yet — room for a new store")
    if med_price is not None and med_price >= 3:
        chips.append("Teachers already pay about $" + format(med_price, "g") + " for these")

    g = norm_grade(grade) if grade else (grade_in_text(term) or "")
    cap = capacity_of(term, g or "K")
    return {
        "term": str(term or "").strip(),
        "grade": g,
        "scanned": True,
        "evidence": evidence,
        "sample": n,
        "result_count": result_count,
        "beatable_score": score,
        "verdict": verdict_for(score),
        "score_parts": parts,
        "missing_evidence": missing,
        "gaps": {
            "no_answer_key": no_key if n else None,
            "low_review_moat": med_reviews,
            "prep_heavy": prep if n else None,
            "missing_no_prep": missing_np if n else None,
            "low_rating_or_unrated": unrated if review_seen else None,
            "price_headroom": med_price,
            "rating_available": rating_seen,
        },
        "gap_count": len(chips),
        "chips": chips,
        "median_reviews": med_reviews,
        "median_price": med_price,
        "top5": summaries,
        "buildable": cap["buildable"],
        "max_pages": cap["max_pages"],
        "blocked": cap["blocked"],
    }


def _load_gaps() -> dict:
    d = _read(GAPS_CACHE, {}) or {}
    if not isinstance(d, dict):
        d = {}
    d.setdefault("items", {})
    return d


def _save_gap(item: dict) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    lock = open(DATA / ".discover-gaps.lock", "a+")
    try:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        d = _load_gaps()
        key = cache_key(item.get("term"), item.get("grade"))
        d["items"][key] = item
        d["updated_at"] = _now()
        _write(GAPS_CACHE, d)
    finally:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        lock.close()


def _snapshot_item(term, grade, listings, result_count, fetched_at, source, evidence="top5"):
    if not listings:
        return None
    item = analyze_top5(term, grade, listings, result_count, evidence=evidence)
    item["fetched_at"] = fetched_at
    item["source"] = source
    item["scanned_at"] = fetched_at
    return item


def collect_snapshots() -> list[dict]:
    """All real cached competitor reads, fullest kept per term+grade."""
    found: dict[str, dict] = {}
    rank = {"live": 4, "gaps_cache": 4, "competitors": 3, "blueprint": 2, "checked_term": 1}

    def put(item):
        if not item:
            return
        key = cache_key(item.get("term"), item.get("grade"))
        prev = found.get(key)
        if prev is None:
            found[key] = item
            return
        pr = rank.get(prev.get("source"), 0)
        nr = rank.get(item.get("source"), 0)
        if nr > pr:
            found[key] = item
        elif nr == pr and str(item.get("fetched_at") or "") > str(prev.get("fetched_at") or ""):
            found[key] = item

    gaps = _load_gaps()
    for item in (gaps.get("items") or {}).values():
        if isinstance(item, dict) and item.get("scanned"):
            item = dict(item)
            item.setdefault("source", "gaps_cache")
            put(item)

    if COMP_DIR.is_dir():
        for p in sorted(COMP_DIR.glob("*.json")):
            d = _read(p, None)
            if not isinstance(d, dict):
                continue
            products = d.get("products") or []
            grade = d.get("grade") or grade_in_text(d.get("query") or "") or grade_in_text(d.get("term") or "")
            put(_snapshot_item(d.get("term") or "", grade, products, d.get("total"), d.get("fetched_at"), "competitors"))

    bps = []
    if BP_DIR.is_dir():
        bps += list(BP_DIR.glob("*.json"))
    if WS_BASE.is_dir():
        bps += list(WS_BASE.glob("*/data/blueprints/*.json"))
    for p in bps:
        d = _read(p, None)
        if not isinstance(d, dict):
            continue
        m = d.get("market") or {}
        top = m.get("top") or []
        if not top:
            continue
        grade = d.get("grade") or grade_in_text(m.get("query") or "") or grade_in_text(d.get("term") or "")
        put(_snapshot_item(d.get("term") or "", grade, top, m.get("total"), m.get("fetched_at") or d.get("generated_at"), "blueprint"))

    seen = _read(SEEN, {}) or {}
    if isinstance(seen, dict):
        for term, rec in seen.items():
            if not isinstance(rec, dict):
                continue
            gaps_rec = rec.get("competitor_gaps") if isinstance(rec.get("competitor_gaps"), dict) else {}
            titles = [t for t in (gaps_rec.get("top3_titles") or []) if t]
            listings = [{"title": t} for t in titles]
            if rec.get("top_title") and not listings:
                listings = [{"title": rec.get("top_title"), "reviews": rec.get("top_reviews")}]
            if not listings and rec.get("med_reviews") is None:
                continue
            grade = grade_in_text(term) or ""
            item = analyze_top5(
                term, grade,
                listings,
                rec.get("total"),
                median_reviews=rec.get("med_reviews"),
                median_price=rec.get("med_price") if rec.get("med_price") is not None else gaps_rec.get("median_price"),
                evidence="checked_term_titles" if listings else "checked_term",
            )
            item["fetched_at"] = rec.get("date")
            item["scanned_at"] = rec.get("date")
            item["source"] = "checked_term"
            item["checked_verdict"] = rec.get("verdict")
            if listings and all(x.get("reviews") is None for x in listings):
                item["note"] = "From a saved term check: answer-key, prep and No Prep chips come from the saved top titles; review and price figures are the saved medians."
            put(item)

    return list(found.values())


def _user_paths(user):
    if not user or user.get("role") == "owner":
        return str(OWNER_ROOT / "products"), str(DATA / "orders.json")
    uid = user.get("id")
    if not uid:
        return None, None
    root = WS_BASE / str(uid)
    return str(root / "products"), str(root / "data" / "orders.json")


def built_index(user) -> list[tuple[str, str]]:
    products, orders_p = _user_paths(user)
    out = []
    if products and os.path.isdir(products):
        for name in os.listdir(products):
            if name.startswith(".") or name.startswith("_") or name == "README.md":
                continue
            g = grade_in_text(name.replace("-", " ")) or ""
            m = re.search(r"-(prek|k|1st|2nd)$", name.lower())
            if m:
                g = norm_grade(m.group(1))
            out.append((" ".join(tokens(name.replace("-", " "))), g))
    orders = _read(orders_p, []) if orders_p else []
    if isinstance(orders, dict):
        orders = orders.get("orders") or []
    if isinstance(orders, list):
        for o in orders:
            if not isinstance(o, dict):
                continue
            term = o.get("term") or ""
            grades = o.get("grades") or ([o.get("grade")] if o.get("grade") else [])
            if not grades:
                grades = [grade_in_text(term) or ""]
            for g in grades:
                out.append((" ".join(tokens(term)), norm_grade(g) if g else (grade_in_text(term) or "")))
    return out


def already_built(term, grade, index) -> bool:
    want = tokens(term)
    if not want:
        return False
    g = norm_grade(grade) if grade else (grade_in_text(term) or "")
    for have, hg in index:
        if g and hg and g != hg:
            continue
        have_toks = have.split()
        if all(w in have_toks for w in want):
            return True
    return False


def blue_ocean_feed(user=None) -> dict:
    items = collect_snapshots()
    index = built_index(user)
    today = datetime.date.today()
    ev_index = _calendar_window_index(today, year=2027)
    create_now_count = sum(1 for e in ev_index if e["window"] == "create_now")
    rows = []
    for it in items:
        row = dict(it)
        row["already_built"] = already_built(row.get("term"), row.get("grade"), index)
        sev = _match_seasonal_event(row.get("term") or "", ev_index)
        beatable = float(row.get("beatable_score") or 0)
        seasonal_boost = 0
        if sev:
            row["seasonal_event"] = sev["name"]
            row["seasonal_window"] = sev["window"]
            row["seasonal_window_label"] = sev["window_label"]
            row["seasonal_days_until"] = sev["days_until"]
            if sev["window"] == "create_now":
                seasonal_boost = 28
            elif sev["window"] == "live_now":
                seasonal_boost = 18
            elif sev["window"] == "opening_soon":
                seasonal_boost = 14
        else:
            row["seasonal_event"] = None
            row["seasonal_window"] = None
            row["seasonal_window_label"] = None
            row["seasonal_days_until"] = None
        row["is_seasonal_hot"] = row["seasonal_window"] in ("create_now", "live_now")
        demand_sig = _demand_signal(row.get("median_reviews"), row.get("result_count"))
        hot = int(round(max(0.0, min(100.0, beatable * 0.72 + seasonal_boost + demand_sig))))
        row["hot_now_score"] = hot
        rows.append(row)
    rows.sort(key=lambda r: (0 if r.get("buildable") else 1, -(r.get("hot_now_score") or 0), -(r.get("beatable_score") or 0), str(r.get("term") or "")))
    gaps = _load_gaps()
    return {
        "items": rows,
        "total": len(rows),
        "create_now_count": create_now_count,
        "cached_at": gaps.get("updated_at"),
    }

def _paced_fetch(url: str) -> str:
    sys.path.insert(0, str(ROOT / "control-center"))
    import tpt_check  # noqa: E402
    DATA.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(LOCK_PATH), os.O_CREAT | os.O_RDWR, 0o600)
    try:
        deadline = time.monotonic() + 120
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise TimeoutError("another TpT check is still running")
                time.sleep(0.05)
        stamp = DATA / ".discover-last-check"
        try:
            last = float(stamp.read_text().strip() or 0)
        except Exception:
            last = 0.0
        wait = 3.0 - (time.time() - last)
        if wait > 0:
            time.sleep(wait)
        try:
            return tpt_check.get(url)
        finally:
            try:
                stamp.write_text(str(time.time()))
            except Exception:
                pass
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def scan_term_gaps(term, grade="K") -> dict:
    term = re.sub(r"\s+", " ", str(term or "")).strip()
    if not term:
        raise ValueError("term required")
    if len(term) > 120:
        raise ValueError("term is too long")
    grade = norm_grade(grade or grade_in_text(term) or "K")
    q = term if grade_in_text(term) else f"{term} {GRADE_WORD.get(grade, grade)}"
    url = "https://www.teacherspayteachers.com/browse?search=" + urllib.parse.quote(q)
    html = _paced_fetch(url)
    total, products = COMP.parse_search(html)
    if not products:
        raise ValueError("TpT search returned no listings to analyze")
    item = analyze_top5(term, grade, products, total, evidence="top5")
    item["query"] = q
    item["fetched_at"] = _now()
    item["scanned_at"] = item["fetched_at"]
    item["source"] = "live"
    item["live"] = True
    try:
        COMP.CACHE.mkdir(parents=True, exist_ok=True)
        cp = COMP.CACHE / (COMP._key(term, grade) + ".json")
        snap = {
            "term": term, "grade": grade, "query": q, "total": total,
            "fetched_at": item["fetched_at"], "products": products,
            "summary": COMP.summarise(products, grade), "cached": False,
        }
        tmp = cp.with_suffix(".tmp")
        tmp.write_text(json.dumps(snap, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(cp)
    except Exception:
        pass
    _save_gap(item)
    return item


MATH_SKILLS = [
    ("Counting & Number Sense", "counting number sense", GRADES),
    ("Ten Frames", "ten frames math", GRADES),
    ("Addition Within 10/20", "addition within 10 20", ("K", "1st", "2nd")),
    ("Subtraction Practice", "subtraction practice", ("K", "1st", "2nd")),
    ("Word Problems", "word problems math", ("K", "1st", "2nd")),
    ("Place Value", "place value", ("K", "1st", "2nd")),
    ("Missing Addends", "missing addends", ("K", "1st", "2nd")),
    ("Number Bonds", "number bonds", GRADES),
    ("Shapes & Geometry", "shapes geometry", GRADES),
    ("Patterns & Measurement", "patterns measurement", GRADES),
]
ELA_SKILLS = [
    ("Letter Recognition", "letter recognition", GRADES),
    ("Phonics & CVC Words", "cvc words phonics", ("K", "1st", "2nd")),
    ("Sight Words", "sight words", GRADES),
    ("Rhyming & Syllables", "rhyming syllables", GRADES),
    ("Reading Comprehension", "reading comprehension", ("K", "1st", "2nd")),
    ("Story Retell & Sequencing", "story retell sequencing", GRADES),
    ("Sentence Building", "sentence building", ("K", "1st", "2nd")),
    ("Digraphs & Blends", "digraphs blends", ("K", "1st", "2nd")),
    ("CVCe Long Vowels", "cvce long vowels", ("1st", "2nd")),
    ("Grammar & Vocabulary", "grammar vocabulary", ("K", "1st", "2nd")),
]

SKILL_NEEDLES = {
    "Counting & Number Sense": [["counting"], ["number", "sense"]],
    "Ten Frames": [["ten", "frames"], ["ten", "frame"]],
    "Addition Within 10/20": [["addition"], ["adding"]],
    "Subtraction Practice": [["subtraction"], ["subtracting"]],
    "Word Problems": [["word", "problems"], ["word", "problem"]],
    "Place Value": [["place", "value"]],
    "Missing Addends": [["missing", "addends"], ["missing", "addend"]],
    "Number Bonds": [["number", "bonds"], ["number", "bond"]],
    "Shapes & Geometry": [["shapes"], ["shape"], ["geometry"]],
    "Patterns & Measurement": [["patterns"], ["pattern"], ["measurement"], ["measuring"]],
    "Letter Recognition": [["letter", "recognition"], ["letters"], ["alphabet"]],
    "Phonics & CVC Words": [["cvc"], ["phonics"]],
    "Sight Words": [["sight", "words"], ["sight", "word"]],
    "Rhyming & Syllables": [["rhyming"], ["rhymes"], ["syllables"], ["syllable"]],
    "Reading Comprehension": [["reading", "comprehension"], ["comprehension"]],
    "Story Retell & Sequencing": [["retell"], ["sequencing"], ["sequence"]],
    "Sentence Building": [["sentence", "building"], ["sentences"], ["sentence"]],
    "Digraphs & Blends": [["digraphs"], ["digraph"], ["blends"], ["blend"]],
    "CVCe Long Vowels": [["cvce"], ["long", "vowels"], ["long", "vowel"]],
    "Grammar & Vocabulary": [["grammar"], ["vocabulary"]],
}


def search_term_for(phrase: str, grade: str) -> str:
    return f"{phrase} {GRADE_WORD[grade]}".strip()


def _matches_skill(skill: str, term: str) -> bool:
    toks = set(re.findall(r"[a-z0-9]+", str(term or "").lower()))
    for need in SKILL_NEEDLES.get(skill, []):
        if all(n in toks for n in need):
            return True
    return False


def _candidate_grade(item: dict) -> str | None:
    g = item.get("grade")
    if g:
        ng = norm_grade(g)
        if ng in GRADES:
            return ng
    return grade_in_text(item.get("term") or "") or grade_in_text(item.get("query") or "")


def _best_match(skill: str, grade: str, query: str, snapshots: list[dict]):
    qtoks = set(tokens(query))
    best = None
    best_score = -1.0
    for it in snapshots:
        term = str(it.get("term") or "")
        if not _matches_skill(skill, term + " " + str(it.get("query") or "")):
            continue
        if _candidate_grade(it) != grade:
            continue
        overlap = len(qtoks & set(tokens(term)))
        fullness = 2 if it.get("evidence") == "top5" and (it.get("sample") or 0) >= 3 else 1
        score = fullness * 100 + overlap * 10
        if score > best_score or (score == best_score and str(it.get("fetched_at") or "") > str((best or {}).get("fetched_at") or "")):
            best = it
            best_score = score
    return best


def evergreen_heatmap(user=None) -> dict:
    snapshots = collect_snapshots()
    index = built_index(user)
    subjects = {}
    total_cells = scanned = easy = built = 0
    for subj, skills in (("math", MATH_SKILLS), ("ela", ELA_SKILLS)):
        rows = []
        for skill, phrase, grades in skills:
            cells = {}
            for grade in GRADES:
                if grade not in grades:
                    cells[grade] = {"grade": grade, "na": True, "status": "n/a"}
                    continue
                total_cells += 1
                query = search_term_for(phrase, grade)
                cap = capacity_of(query, grade)
                cell = {
                    "skill": skill,
                    "grade": grade,
                    "na": False,
                    "term": query,
                    "buildable": cap["buildable"],
                    "max_pages": cap["max_pages"],
                    "blocked": cap["blocked"],
                    "already_built": already_built(query, grade, index),
                    "scanned": False,
                    "status": "Not scanned yet",
                }
                if cell["already_built"]:
                    built += 1
                hit = _best_match(skill, grade, query, snapshots)
                if hit:
                    scanned += 1
                    cell.update({
                        "scanned": True,
                        "status": hit.get("verdict"),
                        "beatable_score": hit.get("beatable_score"),
                        "verdict": hit.get("verdict"),
                        "chips": hit.get("chips") or [],
                        "gap_count": hit.get("gap_count") or 0,
                        "median_reviews": hit.get("median_reviews"),
                        "median_price": hit.get("median_price"),
                        "sample": hit.get("sample"),
                        "evidence": hit.get("evidence"),
                        "source": hit.get("source"),
                        "matched_term": hit.get("term"),
                        "fetched_at": hit.get("fetched_at") or hit.get("scanned_at"),
                        "top5": hit.get("top5") or [],
                        "note": hit.get("note"),
                        "result_count": hit.get("result_count"),
                    })
                    if (hit.get("beatable_score") or 0) >= 70:
                        easy += 1
                cells[grade] = cell
            rows.append({"skill": skill, "cells": cells})
        subjects[subj] = {"grades": list(GRADES), "rows": rows}
    gaps = _load_gaps()
    return {
        "subjects": subjects,
        "summary": {
            "total_cells": total_cells,
            "scanned": scanned,
            "not_scanned": total_cells - scanned,
            "easy_beat": easy,
            "built": built,
        },
        "cached_at": gaps.get("updated_at"),
    }


# ============================================================================
# Store Builder: Per-Grade Roadmap + Full-Year 2027 Events Calendar + Hot Now
# ============================================================================

GRADE_LABELS = {
    "PreK": "PreK",
    "K": "Kindergarten",
    "1st": "1st Grade",
    "2nd": "2nd Grade",
}

ROADMAP_CATEGORIES = (
    ("math", "Math"),
    ("ela", "ELA & Literacy"),
    ("science", "Science & Social Studies"),
    ("essentials", "Classroom Essentials"),
)

# (category, title, search_phrase, grades, needles, foundational_priority)
ROADMAP_CATALOG = [
    # Math
    ("math", "Counting & Number Sense", "counting number sense", ("PreK", "K"), [["counting"], ["number", "sense"]], 95),
    ("math", "Ten Frames", "ten frames math", ("PreK", "K", "1st"), [["ten", "frames"], ["ten", "frame"]], 92),
    ("math", "Addition Within 10", "addition within 10", ("K",), [["addition", "10"], ["addition", "within"]], 90),
    ("math", "Addition Within 20", "addition within 20", ("1st",), [["addition", "20"], ["addition", "within"]], 90),
    ("math", "Addition & Subtraction Within 100", "addition subtraction", ("2nd",), [["addition", "subtraction"], ["two", "digit"]], 90),
    ("math", "Subtraction Practice", "subtraction practice", ("K", "1st"), [["subtraction"]], 82),
    ("math", "Number Bonds", "number bonds", ("PreK", "K", "1st"), [["number", "bonds"], ["number", "bond"]], 80),
    ("math", "Word Problems", "word problems math", ("K", "1st", "2nd"), [["word", "problems"], ["word", "problem"]], 88),
    ("math", "Place Value", "place value", ("1st", "2nd"), [["place", "value"]], 92),
    ("math", "Missing Addends", "missing addends", ("1st", "2nd"), [["missing", "addends"], ["missing", "addend"]], 78),
    ("math", "Shapes & Geometry", "shapes geometry", ("PreK", "K", "1st", "2nd"), [["shapes"], ["shape"], ["geometry"]], 76),
    ("math", "Patterns & Measurement", "patterns measurement", ("PreK", "K", "2nd"), [["patterns"], ["pattern"], ["measurement"], ["measuring"]], 74),

    # ELA & Literacy
    ("ela", "Letter Recognition & Tracing", "letter recognition tracing", ("PreK", "K"), [["letter", "recognition"], ["alphabet"], ["letter", "tracing"], ["letters"]], 94),
    ("ela", "Phonics & CVC Words", "cvc words phonics", ("PreK", "K", "1st"), [["cvc"], ["phonics"]], 96),
    ("ela", "Sight Words", "sight words", ("PreK", "K", "1st"), [["sight", "words"], ["sight", "word"]], 91),
    ("ela", "Rhyming & Syllables", "rhyming syllables", ("PreK", "K"), [["rhyming"], ["rhymes"], ["syllables"], ["syllable"]], 80),
    ("ela", "Reading Comprehension", "reading comprehension", ("K", "1st", "2nd"), [["reading", "comprehension"], ["comprehension"]], 94),
    ("ela", "Story Retell & Sequencing", "story retell sequencing", ("1st", "2nd"), [["retell"], ["sequencing"], ["sequence"]], 82),
    ("ela", "Sentence Building", "sentence building", ("K", "1st", "2nd"), [["sentence", "building"], ["sentences"], ["sentence"]], 85),
    ("ela", "Digraphs & Blends", "digraphs blends", ("1st", "2nd"), [["digraphs"], ["digraph"], ["blends"], ["blend"]], 84),
    ("ela", "CVCe Long Vowels", "cvce long vowels", ("1st", "2nd"), [["cvce"], ["long", "vowels"], ["long", "vowel"]], 83),
    ("ela", "Grammar & Vocabulary", "grammar vocabulary", ("2nd",), [["grammar"], ["vocabulary"]], 86),

    # Science & Social Studies
    ("science", "Five Senses", "five senses", ("PreK", "K"), [["five", "senses"], ["senses"]], 84),
    ("science", "Seasons & Weather", "seasons weather", ("PreK", "K", "1st"), [["seasons"], ["weather"]], 86),
    ("science", "Animals & Habitats", "animals habitats", ("PreK", "K", "1st", "2nd"), [["habitats"], ["habitat"], ["animals"]], 85),
    ("science", "Plants & Life Cycles", "plants life cycles", ("K", "1st", "2nd"), [["life", "cycles"], ["life", "cycle"], ["plants"]], 88),
    ("science", "Community Helpers", "community helpers", ("PreK", "K", "1st", "2nd"), [["community", "helpers"], ["community", "helper"]], 82),
    ("science", "Earth & Space", "earth space", ("1st", "2nd"), [["solar", "system"], ["earth", "space"], ["space"], ["planets"]], 80),
    ("science", "Matter & Simple Science", "states of matter science", ("1st", "2nd"), [["states", "matter"], ["matter"], ["simple", "science"]], 78),

    # Classroom Essentials
    ("essentials", "All About Me", "all about me", ("PreK", "K", "1st", "2nd"), [["all", "about", "me"]], 98),
    ("essentials", "First Week of School", "first week of school", ("PreK", "K", "1st", "2nd"), [["first", "week"], ["first", "day"]], 90),
    ("essentials", "Morning Work", "morning work", ("PreK", "K", "1st", "2nd"), [["morning", "work"]], 95),
    ("essentials", "Early Finishers", "early finishers", ("K", "1st", "2nd"), [["early", "finishers"], ["early", "finisher"], ["fast", "finishers"]], 89),
    ("essentials", "Sub Plans", "sub plans", ("K", "1st", "2nd"), [["sub", "plans"], ["substitute", "plans"], ["emergency", "sub"]], 87),
    ("essentials", "Back to School Packet", "back to school packet", ("PreK", "K", "1st", "2nd"), [["back", "to", "school"]], 91),
    ("essentials", "End of Year Memory Packet", "end of year memory", ("PreK", "K", "1st", "2nd"), [["end", "of", "year"], ["memory", "book"]], 83),
]

MONTH_NAMES = [
    "", "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]
MONTH_SHORT = [
    "", "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
]

# Full-year 2027 TpT events & holidays calendar:
# (id, name, month, day, note, match_keywords, pack_templates)
# pack_templates: list of (label, phrase_stem)
EVENTS_2027 = [
    ("new-year", "New Year Goals & Resolutions", 1, 4, "Fresh-start classroom goals, reflection, and January review.",
     ["new year", "january"], [("Math Pack", "new year math"), ("ELA Pack", "new year literacy"), ("Activities", "new year activities")]),
    ("winter", "Winter Math & Literacy", 1, 12, "High-volume evergreen winter theme all January and February.",
     ["winter", "snowman", "arctic", "snowflake"], [("Math Pack", "winter math"), ("ELA Pack", "winter literacy"), ("Activities", "winter worksheets")]),
    ("mlk-day", "MLK Day", 1, 18, "Kindness, biography, reading comprehension, and writing packs.",
     ["mlk", "martin luther king"], [("Reading Pack", "mlk day reading"), ("Activities", "mlk day activities")]),
    ("100th-day", "100th Day of School", 1, 28, "Massive PreK–2nd celebration for counting to 100 and writing.",
     ["100th day", "hundredth day", "100 day"], [("Math Pack", "100th day of school math"), ("ELA Pack", "100th day of school writing"), ("Activities", "100th day of school activities")]),

    ("groundhog-day", "Groundhog Day", 2, 2, "Quick print-and-go math, graphing, and prediction packs.",
     ["groundhog"], [("Math Pack", "groundhog day math"), ("Activities", "groundhog day activities")]),
    ("black-history", "Black History Month", 2, 8, "Reading passages, biographies, and comprehension packs.",
     ["black history"], [("Reading Pack", "black history month reading"), ("Activities", "black history month activities")]),
    ("valentines-day", "Valentine's Day", 2, 14, "One of the biggest Q1 TpT spikes for math & literacy centers.",
     ["valentine", "valentines"], [("Math Pack", "valentines day math"), ("ELA Pack", "valentines day literacy"), ("Activities", "valentines day worksheets")]),
    ("presidents-day", "Presidents' Day", 2, 15, "Social studies reading, coin math, and print-and-go packets.",
     ["presidents day", "president"], [("Reading Pack", "presidents day reading"), ("Activities", "presidents day activities")]),

    ("read-across-america", "Read Across America", 3, 2, "Reading logs, phonics, rhyming, and literacy week fun.",
     ["read across america", "reading week"], [("ELA Pack", "read across america reading"), ("Activities", "read across america activities")]),
    ("st-patricks-day", "St. Patrick's Day", 3, 17, "High-converting March math, phonics, and morning work.",
     ["st patrick", "patrick", "leprechaun", "shamrock"], [("Math Pack", "st patricks day math"), ("ELA Pack", "st patricks day literacy"), ("Activities", "st patricks day worksheets")]),
    ("spring", "Spring Math & Literacy", 3, 20, "Multi-month seasonal seller from March through May.",
     ["spring", "flowers", "rain"], [("Math Pack", "spring math"), ("ELA Pack", "spring literacy"), ("Activities", "spring worksheets")]),
    ("easter", "Easter Activities", 3, 28, "Easter falls early in 2027 (Mar 28) — publish by mid-February.",
     ["easter", "bunny"], [("Math Pack", "easter math"), ("ELA Pack", "easter literacy"), ("Activities", "easter worksheets")]),

    ("april-centers", "April Morning Work & Centers", 4, 6, "Steady spring review packets, phonics, and math spirals.",
     ["april", "spring review"], [("Math Pack", "april math"), ("ELA Pack", "april morning work")]),
    ("earth-day", "Earth Day", 4, 22, "Science, recycling, reading comprehension, and writing.",
     ["earth day", "recycling"], [("Science Pack", "earth day science"), ("Reading Pack", "earth day reading"), ("Activities", "earth day activities")]),

    ("cinco-de-mayo", "Cinco de Mayo", 5, 5, "Cultural reading, math practice, and classroom activities.",
     ["cinco de mayo"], [("Reading Pack", "cinco de mayo reading"), ("Activities", "cinco de mayo activities")]),
    ("mothers-day", "Mother's Day", 5, 9, "All About My Mom writing pages and printable keepsakes.",
     ["mothers day", "mother"], [("Writing Pack", "mothers day writing"), ("Activities", "mothers day activities")]),
    ("end-of-year", "End of Year Memory & Review", 5, 24, "Huge May bestseller: memory packets, countdowns, and review.",
     ["end of year", "end of the year", "memory book"], [("Memory Pack", "end of year memory"), ("Math Review", "end of year math review"), ("ELA Review", "end of year literacy review")]),

    ("summer-review", "Summer Review Packet", 6, 7, "Parents and teachers buy summer bridge packets all June–July.",
     ["summer review", "summer packet", "summer"], [("Math Pack", "summer math review"), ("ELA Pack", "summer reading packet"), ("Full Packet", "summer review packet")]),
    ("fathers-day", "Father's Day", 6, 20, "All About My Dad writing and printable activity pages.",
     ["fathers day", "father"], [("Writing Pack", "fathers day writing"), ("Activities", "fathers day activities")]),

    ("bts-prep", "Back to School Prep", 7, 20, "Early-bird teachers start buying classroom essentials mid-July.",
     ["back to school prep", "summer bridge", "july"], [("Math Pack", "back to school math"), ("Morning Work", "august morning work")]),

    ("back-to-school", "Back to School", 8, 12, "Peak TpT buying season of the entire year — build every grade.",
     ["back to school", "august"], [("Math Pack", "back to school math"), ("ELA Pack", "back to school literacy"), ("Full Packet", "back to school packet")]),
    ("all-about-me-bts", "All About Me", 8, 18, "Top-converting first-week classroom essential across PreK–2nd.",
     ["all about me"], [("All About Me", "all about me"), ("Activities", "all about me worksheets")]),
    ("first-week", "First Week of School", 8, 24, "No-prep icebreakers, routines, and baseline math/ELA checks.",
     ["first week of school", "first day of school"], [("Essentials", "first week of school"), ("Math & ELA", "first week of school worksheets")]),

    ("apples", "Apples & Fall Kickoff", 9, 14, "Classic September PreK–2nd theme for math, science, and ELA.",
     ["apples", "apple"], [("Math Pack", "apple math"), ("Science Pack", "apple life cycle science"), ("Activities", "apple activities")]),
    ("hispanic-heritage", "Hispanic Heritage Month", 9, 15, "Reading comprehension and biography printables (Sep 15–Oct 15).",
     ["hispanic heritage"], [("Reading Pack", "hispanic heritage month reading"), ("Activities", "hispanic heritage month activities")]),
    ("fall", "Fall Math & Literacy", 9, 23, "Long-tail autumn evergreen seller from September to November.",
     ["fall", "autumn", "leaves"], [("Math Pack", "fall math"), ("ELA Pack", "fall literacy"), ("Activities", "fall worksheets")]),

    ("fire-safety", "Fire Safety Week", 10, 5, "Community helpers, reading, and classroom safety packs.",
     ["fire safety", "firefighter"], [("Reading Pack", "fire safety reading"), ("Activities", "fire safety activities")]),
    ("pumpkins", "Pumpkins & Harvest", 10, 15, "Huge October seller for schools that avoid Halloween themes.",
     ["pumpkin", "pumpkins", "harvest"], [("Math Pack", "pumpkin math"), ("Science Pack", "pumpkin life cycle"), ("Activities", "pumpkin activities")]),
    ("halloween", "Halloween", 10, 31, "Massive Q4 spike for print-and-go math, phonics, and games.",
     ["halloween", "spooky", "ghost"], [("Math Pack", "halloween math"), ("ELA Pack", "halloween literacy"), ("Activities", "halloween worksheets")]),

    ("veterans-day", "Veterans Day", 11, 11, "Reading passages, thank-you writing, and social studies.",
     ["veterans day", "veteran"], [("Reading Pack", "veterans day reading"), ("Activities", "veterans day activities")]),
    ("thanksgiving", "Thanksgiving", 11, 25, "High-converting November math, turkey phonics, and gratitude.",
     ["thanksgiving", "turkey", "grateful"], [("Math Pack", "thanksgiving math"), ("ELA Pack", "thanksgiving literacy"), ("Activities", "thanksgiving worksheets")]),

    ("christmas-holiday", "Christmas & Holiday", 12, 18, "Biggest December spike — math, phonics, gingerbread, and centers.",
     ["christmas", "holiday", "gingerbread", "reindeer", "santa"], [("Math Pack", "christmas math"), ("ELA Pack", "christmas literacy"), ("Activities", "christmas worksheets")]),
    ("winter-break", "Winter Break Packet", 12, 22, "Take-home math & reading review packs for winter break.",
     ["winter break", "december"], [("Review Pack", "winter break packet"), ("Math Pack", "december math")]),
]


def _window_for_days(days_until: int) -> tuple[str, str]:
    if 10 <= days_until <= 65:
        return "create_now", "Create Now"
    if 66 <= days_until <= 105:
        return "opening_soon", "Opening Soon"
    if 0 <= days_until < 10:
        return "live_now", "Live Peak"
    if days_until > 105:
        return "upcoming", "Upcoming"
    return "passed", "Passed"


def _calendar_window_index(today: datetime.date, year: int = 2027) -> list[dict]:
    out = []
    for eid, name, month, day, note, kws, packs in EVENTS_2027:
        ev_date = datetime.date(year, month, day)
        days_until = (ev_date - today).days
        win, win_label = _window_for_days(days_until)
        out.append({
            "id": eid,
            "name": name,
            "month": month,
            "day": day,
            "date": ev_date.isoformat(),
            "date_label": f"{MONTH_SHORT[month]} {day}, {year}",
            "days_until": days_until,
            "window": win,
            "window_label": win_label,
            "note": note,
            "keywords": kws,
            "packs": packs,
        })
    return out


def _match_seasonal_event(term: str, ev_index: list[dict]) -> dict | None:
    t = " " + re.sub(r"[^a-z0-9]+", " ", str(term or "").lower()).strip() + " "
    if len(t) <= 2:
        return None
    priority = {"create_now": 4, "live_now": 3, "opening_soon": 2, "upcoming": 1, "passed": 0}
    best = None
    best_rank = -1
    for ev in ev_index:
        for kw in ev["keywords"]:
            needle = " " + re.sub(r"[^a-z0-9]+", " ", kw.lower()).strip() + " "
            if needle in t:
                rank = priority.get(ev["window"], 0)
                if rank > best_rank:
                    best = ev
                    best_rank = rank
                break
    return best


def _demand_signal(median_reviews, result_count) -> float:
    sig = 0.0
    if median_reviews is not None:
        r = float(median_reviews)
        if 5 <= r <= 120:
            sig += 12.0
        elif 1 <= r < 5:
            sig += 7.0
        elif 120 < r <= 400:
            sig += 8.0
        elif r > 400:
            sig += 4.0
    if result_count is not None:
        rc = float(result_count)
        if rc >= 500:
            sig += 3.0
        elif rc >= 100:
            sig += 2.0
    return sig


def _matches_needles(needles: list[list[str]], text: str) -> bool:
    toks = set(re.findall(r"[a-z0-9]+", str(text or "").lower()))
    for need in needles:
        if all(n in toks for n in need):
            return True
    return False


def _best_roadmap_match(needles: list[list[str]], grade: str, query: str, snapshots: list[dict]):
    qtoks = set(tokens(query))
    best = None
    best_score = -1.0
    for it in snapshots:
        blob = str(it.get("term") or "") + " " + str(it.get("query") or "")
        if not _matches_needles(needles, blob):
            continue
        if _candidate_grade(it) != grade:
            continue
        overlap = len(qtoks & set(tokens(str(it.get("term") or ""))))
        fullness = 2 if it.get("evidence") == "top5" and (it.get("sample") or 0) >= 3 else 1
        score = fullness * 100 + overlap * 10
        if score > best_score or (score == best_score and str(it.get("fetched_at") or "") > str((best or {}).get("fetched_at") or "")):
            best = it
            best_score = score
    return best


def _built_match_roadmap(term: str, phrase: str, needles: list[list[str]], grade: str, index: list[tuple[str, str]]) -> bool:
    if already_built(term, grade, index) or already_built(phrase, grade, index):
        return True
    g = norm_grade(grade)
    for have, hg in index:
        if g and hg and g != hg:
            continue
        if _matches_needles(needles, have):
            return True
    return False


BUNDLE_SPECS = (
    ("math", "Math Essentials Bundle", "$12–$15", 4, ()),
    ("ela", "ELA & Phonics Bundle", "$12–$15", 4, ()),
    ("science", "Science & Discovery Bundle", "$10–$14", 4, ()),
    ("essentials", "Classroom Essentials Mega Bundle", "$14–$18", 5, (
        "All About Me", "Morning Work", "Early Finishers", "Sub Plans", "First Week of School",
    )),
)


def _rank_roadmap_pack(p: dict):
    sc = float(p.get("beatable_score") or 0) if p.get("scanned") else 0.0
    return (1 if sc >= 60 else 0, sc, p.get("priority", 0), p.get("max_pages", 0))


def _seasonal_sprint_pick(grade: str, ev_index: list[dict], index: list[tuple[str, str]], snapshots: list[dict]):
    for target_win in ("create_now", "opening_soon"):
        for ev in ev_index:
            if ev["window"] != target_win:
                continue
            for label, stem in ev["packs"]:
                query = search_term_for(stem, grade)
                if already_built(query, grade, index):
                    continue
                cap = capacity_of(query, grade)
                if not cap["buildable"]:
                    continue
                max_p = cap["max_pages"]
                rec_p = min(20, max_p) if max_p >= 12 else max_p
                hit = _best_roadmap_match([tokens(stem)], grade, query, snapshots)
                return {
                    "role": "Seasonal · Create Now" if target_win == "create_now" else "Seasonal · Opening Soon",
                    "title": f"{ev['name']} — {label}",
                    "term": query,
                    "grade": grade,
                    "pages": rec_p,
                    "category": "seasonal",
                    "score": hit.get("beatable_score") if hit else None,
                    "verdict": hit.get("verdict") if hit else None,
                    "buildable": True,
                }
    return None


def _build_grade_bundles(grade: str, cats_map: dict) -> list[dict]:
    bundles = []
    for cid, bname, price_range, max_n, preferred_titles in BUNDLE_SPECS:
        cat_packs = list(cats_map.get(cid, {}).get("packs") or [])
        if not cat_packs:
            continue
        chosen = []
        seen_ids = set()
        if preferred_titles:
            by_title = {p["title"]: p for p in cat_packs}
            for t in preferred_titles:
                p = by_title.get(t)
                if p and p["id"] not in seen_ids and len(chosen) < max_n:
                    chosen.append(p)
                    seen_ids.add(p["id"])
        for p in sorted(cat_packs, key=lambda x: x.get("priority", 0), reverse=True):
            if p["id"] not in seen_ids and len(chosen) < max_n:
                chosen.append(p)
                seen_ids.add(p["id"])
        built_cnt = sum(1 for p in chosen if p["already_built"])
        rem_cnt = len(chosen) - built_cnt
        next_missing = None
        for p in chosen:
            if not p["already_built"] and p["buildable"]:
                next_missing = {
                    "title": p["title"],
                    "term": p["term"],
                    "grade": grade,
                    "pages": p["recommended_pages"],
                    "buildable": p["buildable"],
                }
                break
        if next_missing is None:
            for p in chosen:
                if not p["already_built"]:
                    next_missing = {
                        "title": p["title"],
                        "term": p["term"],
                        "grade": grade,
                        "pages": p["recommended_pages"],
                        "buildable": p["buildable"],
                    }
                    break
        bundles.append({
            "id": f"{grade.lower()}-bundle-{cid}",
            "name": bname,
            "category": cid,
            "price_range": price_range,
            "total": len(chosen),
            "built": built_cnt,
            "remaining": rem_cnt,
            "unlocked": rem_cnt == 0 and len(chosen) > 0,
            "packs": [
                {
                    "title": p["title"],
                    "term": p["term"],
                    "built": p["already_built"],
                    "pages": p["recommended_pages"],
                    "buildable": p["buildable"],
                }
                for p in chosen
            ],
            "next_missing": next_missing,
        })
    return bundles


def store_roadmap(user=None) -> dict:
    snapshots = collect_snapshots()
    index = built_index(user)
    today = datetime.date.today()
    ev_index = _calendar_window_index(today, year=2027)
    create_now_count = sum(1 for e in ev_index if e["window"] == "create_now")

    # Precompute per-catalog-item grade series so every pack knows its multi-grade peers
    catalog_meta = {}
    series_by_title = {}
    for cid, title, phrase, g_list, needles, prio in ROADMAP_CATALOG:
        s_list = []
        for g in GRADES:
            if g not in g_list:
                continue
            query = search_term_for(phrase, g)
            cap = capacity_of(query, g)
            max_p = cap["max_pages"]
            rec_p = min(20, max_p) if max_p >= 12 else max_p
            is_built = _built_match_roadmap(query, phrase, needles, g, index)
            catalog_meta[(title, g)] = (query, cap, max_p, rec_p, is_built)
            s_list.append({
                "grade": g,
                "term": query,
                "pages": rec_p,
                "built": is_built,
                "buildable": cap["buildable"],
            })
        series_by_title[title] = s_list

    grades_out = []
    overall_total = overall_built = overall_scanned = 0

    for grade in GRADES:
        cats_map = {cid: {"id": cid, "label": clabel, "built": 0, "total": 0, "packs": []} for cid, clabel in ROADMAP_CATEGORIES}
        grade_total = grade_built = 0
        candidates = []

        for cid, title, phrase, g_list, needles, prio in ROADMAP_CATALOG:
            if grade not in g_list:
                continue
            query, cap, max_p, rec_p, is_built = catalog_meta[(title, grade)]
            pack = {
                "id": f"{grade.lower()}-{cid}-" + re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-"),
                "category": cid,
                "category_label": cats_map[cid]["label"],
                "title": title,
                "phrase": phrase,
                "term": query,
                "grade": grade,
                "buildable": cap["buildable"],
                "max_pages": max_p,
                "recommended_pages": rec_p,
                "blocked": cap["blocked"],
                "already_built": is_built,
                "scanned": False,
                "priority": prio,
                "series": series_by_title[title],
            }
            hit = _best_roadmap_match(needles, grade, query, snapshots)
            if hit:
                overall_scanned += 1
                pack.update({
                    "scanned": True,
                    "beatable_score": hit.get("beatable_score"),
                    "verdict": hit.get("verdict"),
                    "chips": hit.get("chips") or [],
                    "median_reviews": hit.get("median_reviews"),
                    "median_price": hit.get("median_price"),
                    "sample": hit.get("sample"),
                    "matched_term": hit.get("term"),
                    "fetched_at": hit.get("fetched_at") or hit.get("scanned_at"),
                    "source": hit.get("source"),
                })

            cats_map[cid]["packs"].append(pack)
            cats_map[cid]["total"] += 1
            grade_total += 1
            overall_total += 1
            if is_built:
                cats_map[cid]["built"] += 1
                grade_built += 1
                overall_built += 1
            elif cap["buildable"]:
                candidates.append(pack)

        # Pick smartest Recommended Next Pack for this grade
        rec_next = None
        if candidates:
            candidates.sort(key=_rank_roadmap_pack, reverse=True)
            top = candidates[0]
            if top.get("scanned") and top.get("beatable_score") is not None:
                chip_txt = (" · " + top["chips"][0]) if top.get("chips") else ""
                why = f"Scanned {int(round(top['beatable_score']))}/100 ({top.get('verdict', 'Gap')}){chip_txt} · up to {top['max_pages']} pages."
            else:
                why = f"Core {GRADE_LABELS[grade]} evergreen bestseller teachers buy all year · buildable up to {top['max_pages']} pages."
            rec_next = {
                "title": top["title"],
                "term": top["term"],
                "grade": grade,
                "category": top["category"],
                "category_label": top["category_label"],
                "max_pages": top["max_pages"],
                "recommended_pages": top["recommended_pages"],
                "scanned": top["scanned"],
                "beatable_score": top.get("beatable_score"),
                "verdict": top.get("verdict"),
                "why": why,
            }

        # Weekly "Build Your Next 3 Packs" Sprint (1 Seasonal + 1 Core Academic + 1 Classroom Essential)
        weekly_sprint = []
        seasonal_pick = _seasonal_sprint_pick(grade, ev_index, index, snapshots)
        if seasonal_pick:
            weekly_sprint.append(seasonal_pick)

        core_cands = [p for p in candidates if p["category"] in ("math", "ela")]
        if core_cands:
            core_cands.sort(key=_rank_roadmap_pack, reverse=True)
            cp = core_cands[0]
            weekly_sprint.append({
                "role": "Core Academic",
                "title": cp["title"],
                "term": cp["term"],
                "grade": grade,
                "pages": cp["recommended_pages"],
                "category": cp["category"],
                "score": cp.get("beatable_score") if cp.get("scanned") else None,
                "verdict": cp.get("verdict") if cp.get("scanned") else None,
                "buildable": cp["buildable"],
            })

        ess_cands = [p for p in candidates if p["category"] == "essentials"]
        if not ess_cands:
            ess_cands = [p for p in candidates if p["category"] == "science"]
        if ess_cands:
            ess_cands.sort(key=_rank_roadmap_pack, reverse=True)
            ep = ess_cands[0]
            weekly_sprint.append({
                "role": "Classroom Essential" if ep["category"] == "essentials" else "Science & Discovery",
                "title": ep["title"],
                "term": ep["term"],
                "grade": grade,
                "pages": ep["recommended_pages"],
                "category": ep["category"],
                "score": ep.get("beatable_score") if ep.get("scanned") else None,
                "verdict": ep.get("verdict") if ep.get("scanned") else None,
                "buildable": ep["buildable"],
            })

        bundles = _build_grade_bundles(grade, cats_map)

        pct = int(round((grade_built / grade_total) * 100)) if grade_total else 0
        grades_out.append({
            "grade": grade,
            "label": GRADE_LABELS[grade],
            "total_packs": grade_total,
            "built_packs": grade_built,
            "pct": pct,
            "recommended_next": rec_next,
            "weekly_sprint": weekly_sprint,
            "bundles": bundles,
            "categories": [cats_map[cid] for cid, _ in ROADMAP_CATEGORIES],
        })

    return {
        "grades": grades_out,
        "overall": {
            "total_packs": overall_total,
            "built_packs": overall_built,
            "scanned_packs": overall_scanned,
        },
        "create_now_count": create_now_count,
    }


def events_calendar(user=None, year: int = 2027) -> dict:
    year = int(year or 2027)
    if year < 2025 or year > 2030:
        year = 2027
    today = datetime.date.today()
    index = built_index(user)
    ev_index = _calendar_window_index(today, year=year)

    months = {
        m: {
            "month": m,
            "name": MONTH_NAMES[m],
            "short": MONTH_SHORT[m],
            "year": year,
            "create_now_count": 0,
            "events": [],
        }
        for m in range(1, 13)
    }
    create_now_list = []
    opening_soon_count = 0

    for ev in ev_index:
        packs_by_grade = {}
        for grade in GRADES:
            g_packs = []
            for label, stem in ev["packs"]:
                query = search_term_for(stem, grade)
                cap = capacity_of(query, grade)
                max_p = cap["max_pages"]
                rec_p = min(20, max_p) if max_p >= 12 else max_p
                g_packs.append({
                    "label": label,
                    "term": query,
                    "grade": grade,
                    "buildable": cap["buildable"],
                    "max_pages": max_p,
                    "recommended_pages": rec_p,
                    "blocked": cap["blocked"],
                    "already_built": already_built(query, grade, index),
                })
            packs_by_grade[grade] = g_packs

        ev_out = {
            "id": ev["id"],
            "name": ev["name"],
            "month": ev["month"],
            "day": ev["day"],
            "date": ev["date"],
            "date_label": ev["date_label"],
            "days_until": ev["days_until"],
            "window": ev["window"],
            "window_label": ev["window_label"],
            "note": ev["note"],
            "packs_by_grade": packs_by_grade,
        }
        months[ev["month"]]["events"].append(ev_out)
        if ev["window"] == "create_now":
            months[ev["month"]]["create_now_count"] += 1
            create_now_list.append({
                "id": ev["id"],
                "name": ev["name"],
                "month": ev["month"],
                "month_short": MONTH_SHORT[ev["month"]],
                "date_label": ev["date_label"],
                "days_until": ev["days_until"],
                "packs_by_grade": packs_by_grade,
            })
        elif ev["window"] == "opening_soon":
            opening_soon_count += 1

    return {
        "year": year,
        "today": today.isoformat(),
        "total_events": len(ev_index),
        "create_now_count": len(create_now_list),
        "opening_soon_count": opening_soon_count,
        "create_now": create_now_list,
        "months": [months[m] for m in range(1, 13)],
    }

def _parse_iso_dt(raw) -> datetime.datetime | None:
    if not raw:
        return None
    s = str(raw).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt
    except Exception:
        return None


def scan_roadmap_batch(
    batch_size: int = 18,
    delay: float = 5.5,
    max_errors: int = 2,
    stale_days: int = 30,
) -> dict:
    """Polite nightly scanner for unscanned or stale (>stale_days) roadmap packs."""
    import random

    snapshots = collect_snapshots()
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    cutoff = now_utc - datetime.timedelta(days=max(1, int(stale_days)))
    grade_order = {"K": 0, "1st": 1, "2nd": 2, "PreK": 3}

    unscanned = []
    stale = []
    fresh_count = 0

    for cid, title, phrase, g_list, needles, prio in ROADMAP_CATALOG:
        for grade in g_list:
            query = search_term_for(phrase, grade)
            hit = _best_roadmap_match(needles, grade, query, snapshots)
            if not hit:
                unscanned.append((-prio, grade_order.get(grade, 9), query, grade, title))
            else:
                dt = _parse_iso_dt(hit.get("fetched_at") or hit.get("scanned_at"))
                if dt is None or dt < cutoff:
                    ts = dt.timestamp() if dt else 0.0
                    stale.append((ts, -prio, query, grade, title))
                else:
                    fresh_count += 1

    unscanned.sort()
    stale.sort()
    queue = [(q, g, t) for _, _, q, g, t in unscanned] + [(q, g, t) for _, _, q, g, t in stale]
    targets = queue[: max(0, int(batch_size))]

    scanned = []
    errors = []
    stopped_early = False

    for idx, (query, grade, title) in enumerate(targets):
        try:
            item = scan_term_gaps(query, grade)
            sc = item.get("beatable_score")
            verdict = item.get("verdict") or ""
            scanned.append({"term": query, "grade": grade, "title": title, "score": sc, "verdict": verdict})
            print(f"[scan {idx + 1}/{len(targets)}] OK  {grade:4s} | {query} -> {sc}/100 ({verdict})", flush=True)
        except Exception as e:
            msg = str(e)[:200]
            errors.append({"term": query, "grade": grade, "error": msg})
            print(f"[scan {idx + 1}/{len(targets)}] ERR {grade:4s} | {query} -> {msg}", flush=True)
            if len(errors) >= max(1, int(max_errors)):
                stopped_early = True
                print(f"[scan] Stopping early after {len(errors)} error(s) to stay polite to TpT.", flush=True)
                break
        if idx + 1 < len(targets):
            time.sleep(max(1.0, float(delay)) + random.uniform(0.4, 1.8))

    summary = {
        "total_catalog": len(unscanned) + len(stale) + fresh_count,
        "fresh_before": fresh_count,
        "unscanned_before": len(unscanned),
        "stale_before": len(stale),
        "attempted": len(scanned) + len(errors),
        "scanned": len(scanned),
        "errors": len(errors),
        "stopped_early": stopped_early,
    }
    print(
        f"[scan] Summary: scanned={summary['scanned']} errors={summary['errors']} "
        f"fresh={summary['fresh_before']} remaining_unscanned={max(0, summary['unscanned_before'] - summary['scanned'])}",
        flush=True,
    )
    return summary


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Nightly polite roadmap auto-scanner for Store Builder")
    parser.add_argument("--scan-batch", type=int, default=18, help="Max roadmap packs to scan in this run")
    parser.add_argument("--delay", type=float, default=5.5, help="Base delay in seconds between TpT requests")
    parser.add_argument("--max-errors", type=int, default=2, help="Stop immediately after this many errors")
    parser.add_argument("--stale-days", type=int, default=30, help="Re-scan cached items older than N days")
    args = parser.parse_args()
    res = scan_roadmap_batch(
        batch_size=args.scan_batch,
        delay=args.delay,
        max_errors=args.max_errors,
        stale_days=args.stale_days,
    )
    sys.exit(0 if res["scanned"] > 0 or res["attempted"] == 0 else 1)
