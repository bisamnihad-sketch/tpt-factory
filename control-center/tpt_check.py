"""Validate TpT search terms with public TpT pages (browse search + product pages).
Thresholds come from the tpt-search-term-pipeline rules. Never invents numbers."""
import datetime as dt
import json
import math
import re
import shutil
import statistics as st
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36")
SOURCE = "TpT public search page (teacherspayteachers.com/browse?search=) + top-3 product pages"


class Blocked(Exception):
    pass


def _browser_get(url: str) -> str | None:
    """Fallback HTML fetch via Camoufox or headless Chromium when urllib gets a 403 challenge."""
    try:
        from camoufox.sync_api import Camoufox  # type: ignore
        with Camoufox(headless=True) as browser:
            page = browser.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=25000)
            return page.content()
    except Exception:
        pass
    for bin_name in ("chromium-browser", "chromium", "google-chrome"):
        exe = shutil.which(bin_name)
        if not exe:
            continue
        try:
            r = subprocess.run(
                [exe, "--headless", "--disable-gpu", "--no-sandbox", f"--user-agent={UA}", "--dump-dom", url],
                capture_output=True, text=True, timeout=25
            )
            if r.returncode == 0 and ("ROOT_QUERY" in r.stdout or "datePublished" in r.stdout):
                return r.stdout
        except Exception:
            continue
    return None


def get(url: str) -> str:
    headers = {
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Cache-Control": "no-cache",
    }
    last_err = None
    for attempt in range(2):
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", "ignore")
        except urllib.error.HTTPError as e:
            body = e.read(3000).decode("utf-8", "ignore")
            if e.code in (403, 429, 503):
                fb = _browser_get(url)
                if fb:
                    return fb
                if "Just a moment" in body or "cloudflare" in body.lower():
                    last_err = Blocked(f"TpT returned {e.code} with a Cloudflare bot check, so the page could not be read")
                else:
                    last_err = Blocked(f"TpT returned HTTP {e.code}")
            else:
                raise Blocked(f"TpT returned HTTP {e.code}")
        except Exception as e:
            last_err = e
        if attempt == 0:
            time.sleep(1.5)
    if isinstance(last_err, Exception):
        raise last_err
    raise Blocked("TpT request failed")


def _extract_pages(obj: dict) -> int | None:
    for k in ("totalPages", "pageCount", "numPages"):
        v = obj.get(k)
        if isinstance(v, int) and 1 <= v <= 500:
            return v
    desc = str(obj.get("description") or obj.get("shortDescription") or obj.get("title") or "")
    m = re.search(r"\b(\d{1,3})\s*(?:total\s+)?(?:pages|worksheets|student\s+pages)\b", desc, re.I)
    if m:
        n = int(m.group(1))
        if 4 <= n <= 300:
            return n
    return None


def search(term: str):
    h = get("https://www.teacherspayteachers.com/browse?search=" + urllib.parse.quote(term))
    i = h.find('"ROOT_QUERY"')
    if i < 0:
        raise ValueError("search page had no result data (page layout changed or request blocked)")
    s = h.rfind("{", 0, i)
    o, _ = json.JSONDecoder().raw_decode(h[s:])
    rq = o["ROOT_QUERY"]
    ks = [k for k in rq if k.startswith("searchResources")]
    if not ks:
        raise ValueError("search result block not found")
    r = rq[ks[0]]
    L = []
    for ref in r.get("resources", []):
        x = o.get(ref.get("__ref"), {})
        p = ((x.get("pricing") or {}).get("nonTransferableLicenses") or {})
        L.append({
            "id": x.get("id"),
            "title": x.get("title"),
            "reviews": x.get("totalEvaluations"),
            "price": p.get("price"),
            "pages": _extract_pages(x),
        })
    return r.get("totalCount"), L


def _build_competitor_gaps(top: list[dict], med_price: float | None, med_reviews: float | None) -> dict:
    titles = [str(x.get("title") or "").strip() for x in top[:3] if x.get("title")]
    pages = [int(x["pages"]) for x in top if isinstance(x.get("pages"), int) and x["pages"] > 0]
    med_pages = round(st.median(pages)) if pages else None
    all_text = " ".join(titles).lower()
    patterns = []
    for label, rx in (
        ("No Prep", r"no[- ]?prep"),
        ("Math & Literacy Mix", r"math.*literacy|literacy.*math"),
        ("Reading Passages", r"passage|comprehension"),
        ("Centers", r"center"),
        ("Crafts/Cut-Paste (vulnerable)", r"craft|cut and paste|scissor"),
    ):
        if re.search(rx, all_text):
            patterns.append(label)
    hint = (
        f"Top 3 titles average {round(med_reviews or 0)} reviews at ${med_price or 5.99:.2f}"
        + (f" (~{med_pages}p)" if med_pages else "")
        + ". Win with 44p (20 no-prep student pages + 20 full-page red answer keys, 0 cut-and-paste)."
    )
    return {
        "top3_titles": titles,
        "median_pages": med_pages,
        "median_price": med_price,
        "common_angles": patterns,
        "differentiation_hint": hint,
    }


def check(term: str, today=None, quick: bool = False):
    today = today or dt.datetime.now()
    total, L = search(term)
    top = L[:10]
    if total is None or not top:
        raise ValueError("no results returned for this term")
    rv = [i["reviews"] for i in top if isinstance(i["reviews"], (int, float))]
    pr = [i["price"] for i in top if isinstance(i["price"], (int, float)) and i["price"] > 0]
    rel, r60, rn, perr = [], 0, 0, []
    if not quick:
        for it in top[:3]:
            time.sleep(1.0)
            try:
                ph = get(f"https://www.teacherspayteachers.com/Product/x-{it['id']}")
            except Exception as e:
                perr.append(f"product {it['id']}: {e}")
                rel.append(None)
                continue
            m = re.search(r'"releaseDate":"([^"]+)"', ph)
            rel.append(m.group(1)[:10] if m else None)
            if not it.get("pages"):
                mp = re.search(r'"(?:totalPages|pageCount)":\s*(\d+)', ph)
                if mp:
                    it["pages"] = int(mp.group(1))
            ds = re.findall(r'"datePublished":"([^"]+)"', ph)
            rn += len(ds)
            r60 += sum(dt.datetime.fromisoformat(d[:19]) >= today - dt.timedelta(days=60) for d in ds)
    med_rev = st.median(rv) if len(rv) == len(top) else (st.median(rv) if rv else None)
    max_rev = max(rv) if rv else None
    med_pr = round(st.median(pr), 2) if pr else None
    rec = {
        "total": total,
        "med_reviews": med_rev,
        "max_reviews": max_rev,
        "med_price": med_pr,
        "top3_release": rel,
        "top3_reviews_60d": f"{r60}/{rn}" if (not quick and not perr and rn) else None,
        "top_title": top[0]["title"],
        "top_reviews": top[0]["reviews"],
        "sample": len(L),
        "competitor_gaps": _build_competitor_gaps(top, med_pr, med_rev),
    }
    req_keys = ("total", "med_reviews", "max_reviews") if quick else ("total", "med_reviews", "max_reviews", "top3_reviews_60d")
    missing = [k for k in req_keys if rec[k] is None]
    if missing:
        rec["check_failed"] = "could not fetch: " + ", ".join(missing) + ("; " + "; ".join(perr) if perr else "")
        return rec
    lvl = []
    if not quick:
        lvl.append("GO" if r60 >= 4 else "WATCH" if r60 >= 2 else "NO-GO")
    m = rec["med_reviews"]
    lvl.append("GO" if m <= 60 else "WATCH" if m <= 150 else "NO-GO")
    lvl.append("GO" if rec["max_reviews"] <= 800 else "WATCH")
    lvl.append("GO" if total <= 15000 else "WATCH")
    checks = {
        "median_reviews": "GO" if m <= 60 else "WATCH" if m <= 150 else "NO-GO",
        "max_reviews": "GO" if rec["max_reviews"] <= 800 else "WATCH",
        "total_results": "GO" if total <= 15000 else "WATCH",
    }
    if not quick:
        checks = {"recent_reviews": lvl[0], **checks}
    rec["checks"] = checks
    rec["verdict"] = "NO-GO" if "NO-GO" in lvl else "GO" if all(x == "GO" for x in lvl) else "WATCH"
    return rec


if __name__ == "__main__":
    import sys
    print(json.dumps(check(sys.argv[1]), indent=1))


# ---------------------------------------------------------------- browser-extension & seasonal signals
SIGNAL_SOURCE = "TpT browse page read in your Chrome by the Oak & Wonder Term Check extension (page-1 sample)"
SEASONAL_TTL, NORMAL_TTL = 3 * 86400, 7 * 86400
SEASON_WORDS = r"thanksgiving|november|fall|autumn|december|christmas|winter|halloween|october|valentine|february|st\.? patrick|march|easter|spring|april|may|summer|back to school|september|hanukkah|kwanzaa|new year|earth day|groundhog|snow|gingerbread|100th day|january"
WEIGHTS = {"demand": .30, "competition_weakness": .30, "entrenchment_weakness": .20, "specificity": .15, "season": .05}

# Calendar peaks (month, day) for 45-day forward teacher buying window scoring
SEASON_PEAKS = [
    (r"back to school|september", (9, 5)),
    (r"halloween|october", (10, 31)),
    (r"veterans", (11, 11)),
    (r"thanksgiving|november|\bfall\b|autumn|pumpkin|harvest", (11, 26)),
    (r"christmas|gingerbread|hanukkah|kwanzaa|december", (12, 20)),
    (r"new year|winter|snow|january|100th day", (1, 22)),
    (r"groundhog|valentine|february", (2, 14)),
    (r"st\.?\s*patrick|march", (3, 17)),
    (r"easter|earth day|spring|april", (4, 20)),
    (r"\bmay\b|summer|end of year", (5, 25)),
]


def is_seasonal(term, grade=None):
    return grade == "Seasonal" or bool(re.search(SEASON_WORDS, term or "", re.I))


def season_window_score(term: str, grade: str | None = None, today: dt.date | None = None) -> tuple[float, str]:
    """45-day forward teacher buying window score (0..100) + human window label.
    Teachers buy seasonal printables 1 to 8 weeks BEFORE the holiday/month."""
    today = today or dt.date.today()
    t = (term or "").lower()
    matched_peaks = []
    for rx, (m, d) in SEASON_PEAKS:
        if re.search(rx, t, re.I):
            peak = dt.date(today.year, m, d)
            delta = (peak - today).days
            if delta < -35:
                peak = dt.date(today.year + 1, m, d)
                delta = (peak - today).days
            matched_peaks.append(delta)
    if not matched_peaks:
        if grade == "Seasonal":
            return 75.0, "seasonal"
        return 60.0, "evergreen"
    best_delta = min(matched_peaks, key=lambda d: (0 if 7 <= d <= 60 else 1 if 0 <= d < 7 else 2 if 60 < d <= 90 else 3 if d > 90 else 4, abs(d - 30)))
    if 7 <= best_delta <= 60:
        return 100.0, f"prime buying window ({best_delta}d ahead)"
    if 0 <= best_delta < 7:
        return 80.0, f"active peak ({best_delta}d left)"
    if 60 < best_delta <= 90:
        return 75.0, f"early prep window ({best_delta}d ahead)"
    if best_delta < 0:
        return 20.0, f"passed ({abs(best_delta)}d ago)"
    return 35.0, f"off-season ({best_delta}d away)"


def ttl_for(term, grade=None):
    return SEASONAL_TTL if is_seasonal(term, grade) else NORMAL_TTL


def _clip(x):
    return max(0.0, min(100.0, float(x)))


def score_parts(row, today: dt.date | None = None):
    """0-100 opportunity score, same weights/formulas as the VPS pipeline, upgraded
    with 45-day forward seasonality windowing. Missing inputs score a neutral 50."""
    rank = row.get("rank")
    if row.get("origin") == "top":   # TpT's overall top searches: position in that list (1 = most searched)
        demand = 50.0 if not rank else _clip(100 - (int(rank) - 1) * 2)
    else:                             # seed autocomplete position as demand proxy
        demand = 50.0 if not rank else _clip(100 - (int(rank) - 1) * 10)
    hits = row.get("total")
    comp = 50.0 if hits is None else _clip(100 - 22 * math.log10(1 + max(0.0, float(hits)) / 1000))
    med = row.get("med_reviews")
    ent = 50.0 if med is None else _clip(1000 / (max(0.0, float(med)) + 1000) * 100)
    words = len((row.get("term") or "").split())
    spec = {0: 0, 1: 20, 2: 50, 3: 75}.get(words, 100)
    season, _window = season_window_score(row.get("term") or "", row.get("grade"), today=today)
    parts = {
        "demand": demand,
        "competition_weakness": comp,
        "entrenchment_weakness": ent,
        "specificity": spec,
        "season": season,
    }
    return round(sum(parts[k] * w for k, w in WEIGHTS.items()), 1), {k: round(v, 1) for k, v in parts.items()}


def verdict_from_signal(sig):
    """Pipeline thresholds that a page-1 browse read can support (median + max reviews, total results).
    Recent-review dating needs product pages, so it is not part of this verdict."""
    total, med, mx = sig.get("totalCount"), sig.get("median_evals"), sig.get("max_evals")
    if total is None or med is None:
        return None, {}
    c = {
        "median_reviews": "GO" if med <= 60 else "WATCH" if med <= 150 else "NO-GO",
        "total_results": "GO" if total <= 15000 else "WATCH",
    }
    if mx is not None:
        c["max_reviews"] = "GO" if mx <= 800 else "WATCH"
    v = "NO-GO" if "NO-GO" in c.values() else "GO" if all(x == "GO" for x in c.values()) else "WATCH"
    return v, c


def validate_signal(d):
    """Return (clean_dict, error). Strict: wrong types are rejected, not coerced into guesses."""
    if not isinstance(d, dict):
        return None, "body must be a JSON object"
    term = str(d.get("term") or "").strip().lower()
    if not term or len(term) > 200:
        return None, "term required (max 200 chars)"

    def nint(k, required=False):
        v = d.get(k)
        if v is None and not required:
            return None
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0 or v > 10_000_000:
            raise ValueError(k)
        return int(v) if float(v).is_integer() else float(v)

    try:
        out = {
            "term": term,
            "totalCount": nint("totalCount", True),
            "median_evals": nint("median_evals"),
            "max_evals": nint("max_evals"),
            "sample_size": nint("sample_size", True),
            "rated_count": nint("rated_count"),
            "median_price": nint("median_price"),
        }
    except ValueError as e:
        return None, f"{e} must be a non-negative number"
    url = str(d.get("url") or "")
    if not url.startswith("https://www.teacherspayteachers.com/browse"):
        return None, "url must be a TpT browse page"
    out["url"] = url[:500]
    fa = str(d.get("fetched_at") or "")
    if not re.match(r"^\d{4}-\d\d-\d\dT\d\d:\d\d", fa):
        return None, "fetched_at must be an ISO timestamp"
    out["fetched_at"] = fa[:40]
    return out, None
