"""Validate one TpT search term with public TpT pages (browse search + product pages).
Thresholds come from the tpt-search-term-pipeline rules. Never invents numbers."""
import json, re, time, statistics as st, datetime as dt, urllib.request, urllib.error, urllib.parse

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"
SOURCE = "TpT public search page (teacherspayteachers.com/browse?search=) + top-3 product pages"

class Blocked(Exception): pass

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html", "Accept-Language": "en-US"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        body = e.read(3000).decode("utf-8", "ignore")
        if e.code in (403, 429, 503) and ("Just a moment" in body or "cloudflare" in body.lower()):
            raise Blocked(f"TpT returned {e.code} with a Cloudflare bot check, so the page could not be read")
        raise Blocked(f"TpT returned HTTP {e.code}")

def search(term):
    h = get("https://www.teacherspayteachers.com/browse?search=" + urllib.parse.quote(term))
    i = h.find('"ROOT_QUERY"')
    if i < 0: raise ValueError("search page had no result data (page layout changed or request blocked)")
    s = h.rfind("{", 0, i); o, _ = json.JSONDecoder().raw_decode(h[s:])
    rq = o["ROOT_QUERY"]; ks = [k for k in rq if k.startswith("searchResources")]
    if not ks: raise ValueError("search result block not found")
    r = rq[ks[0]]; L = []
    for ref in r.get("resources", []):
        x = o.get(ref.get("__ref"), {}); p = ((x.get("pricing") or {}).get("nonTransferableLicenses") or {})
        L.append({"id": x.get("id"), "title": x.get("title"), "reviews": x.get("totalEvaluations"), "price": p.get("price")})
    return r.get("totalCount"), L

def check(term, today=None):
    today = today or dt.datetime.now()
    total, L = search(term)
    top = L[:10]
    if total is None or not top: raise ValueError("no results returned for this term")
    rv = [i["reviews"] for i in top if isinstance(i["reviews"], (int, float))]
    pr = [i["price"] for i in top if isinstance(i["price"], (int, float)) and i["price"] > 0]
    rel, r60, rn, perr = [], 0, 0, []
    for it in top[:3]:
        time.sleep(1.0)
        try:
            ph = get(f"https://www.teacherspayteachers.com/Product/x-{it['id']}")
        except Exception as e:
            perr.append(f"product {it['id']}: {e}"); rel.append(None); continue
        m = re.search(r'"releaseDate":"([^"]+)"', ph); rel.append(m.group(1)[:10] if m else None)
        ds = re.findall(r'"datePublished":"([^"]+)"', ph); rn += len(ds)
        r60 += sum(dt.datetime.fromisoformat(d[:19]) >= today - dt.timedelta(days=60) for d in ds)
    rec = {"total": total,
           "med_reviews": st.median(rv) if len(rv) == len(top) else None,
           "max_reviews": max(rv) if len(rv) == len(top) else None,
           "med_price": round(st.median(pr), 3) if pr else None,
           "top3_release": rel,
           "top3_reviews_60d": f"{r60}/{rn}" if not perr and rn else None,
           "top_title": top[0]["title"], "top_reviews": top[0]["reviews"],
           "sample": len(top)}
    missing = [k for k in ("total", "med_reviews", "max_reviews", "top3_reviews_60d") if rec[k] is None]
    if missing:
        rec["check_failed"] = "could not fetch: " + ", ".join(missing) + ("; " + "; ".join(perr) if perr else "")
        return rec
    lvl = []
    lvl.append("GO" if r60 >= 4 else "WATCH" if r60 >= 2 else "NO-GO")
    m = rec["med_reviews"]; lvl.append("GO" if m <= 60 else "WATCH" if m <= 150 else "NO-GO")
    lvl.append("GO" if rec["max_reviews"] <= 800 else "WATCH")
    lvl.append("GO" if total <= 15000 else "WATCH")
    rec["checks"] = {"recent_reviews": lvl[0], "median_reviews": lvl[1], "max_reviews": lvl[2], "total_results": lvl[3]}
    rec["verdict"] = "NO-GO" if "NO-GO" in lvl else "GO" if all(x == "GO" for x in lvl) else "WATCH"
    return rec

if __name__ == "__main__":
    import sys; print(json.dumps(check(sys.argv[1]), indent=1))


# ---------------------------------------------------------------- browser-extension signals
# Numbers below come only from the Oak & Wonder Term Check extension, which reads the
# TpT browse page the user's own Chrome loaded normally. Nothing here fetches TpT.
import math
SIGNAL_SOURCE = "TpT browse page read in your Chrome by the Oak & Wonder Term Check extension (page-1 sample)"
SEASONAL_TTL, NORMAL_TTL = 3 * 86400, 7 * 86400
SEASON_WORDS = r"thanksgiving|november|fall|autumn|december|christmas|winter|halloween|october|valentine|february|st\.? patrick|march|easter|spring|april|may|summer|back to school|september|hanukkah|kwanzaa|new year|earth day|groundhog|snow"
WEIGHTS = {"demand": .30, "competition_weakness": .30, "entrenchment_weakness": .20, "specificity": .15, "season": .05}

def is_seasonal(term, grade=None):
    return grade == "Seasonal" or bool(re.search(SEASON_WORDS, term or "", re.I))

def ttl_for(term, grade=None):
    return SEASONAL_TTL if is_seasonal(term, grade) else NORMAL_TTL

def _clip(x): return max(0.0, min(100.0, float(x)))

def score_parts(row):
    """0-100 opportunity score, same weights/formulas as the VPS pipeline.
    A missing input scores a neutral 50; nothing is invented."""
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
    season = 100.0 if is_seasonal(row.get("term"), row.get("grade")) else 50.0
    parts = {"demand": demand, "competition_weakness": comp, "entrenchment_weakness": ent, "specificity": spec, "season": season}
    return round(sum(parts[k] * w for k, w in WEIGHTS.items()), 1), {k: round(v, 1) for k, v in parts.items()}

def verdict_from_signal(sig):
    """Pipeline thresholds that a page-1 browse read can support (median + max reviews, total results).
    Recent-review dating needs product pages, so it is not part of this verdict."""
    total, med, mx = sig.get("totalCount"), sig.get("median_evals"), sig.get("max_evals")
    if total is None or med is None: return None, {}
    c = {"median_reviews": "GO" if med <= 60 else "WATCH" if med <= 150 else "NO-GO",
         "total_results": "GO" if total <= 15000 else "WATCH"}
    if mx is not None: c["max_reviews"] = "GO" if mx <= 800 else "WATCH"
    v = "NO-GO" if "NO-GO" in c.values() else "GO" if all(x == "GO" for x in c.values()) else "WATCH"
    return v, c

def validate_signal(d):
    """Return (clean_dict, error). Strict: wrong types are rejected, not coerced into guesses."""
    if not isinstance(d, dict): return None, "body must be a JSON object"
    term = str(d.get("term") or "").strip().lower()
    if not term or len(term) > 200: return None, "term required (max 200 chars)"
    def nint(k, required=False):
        v = d.get(k)
        if v is None and not required: return None
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0 or v > 10_000_000: raise ValueError(k)
        return int(v) if float(v).is_integer() else float(v)
    try:
        out = {"term": term, "totalCount": nint("totalCount", True), "median_evals": nint("median_evals"),
               "max_evals": nint("max_evals"), "sample_size": nint("sample_size", True), "rated_count": nint("rated_count")}
    except ValueError as e:
        return None, f"{e} must be a non-negative number"
    url = str(d.get("url") or "")
    if not url.startswith("https://www.teacherspayteachers.com/browse"): return None, "url must be a TpT browse page"
    out["url"] = url[:500]
    fa = str(d.get("fetched_at") or "")
    if not re.match(r"^\d{4}-\d\d-\d\dT\d\d:\d\d", fa): return None, "fetched_at must be an ISO timestamp"
    out["fetched_at"] = fa[:40]
    return out, None
