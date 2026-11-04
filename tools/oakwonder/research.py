"""Stage 01 research helpers: TpT search-bar autocomplete, hard rules, GO/WATCH/NO-GO.

  tools/ow research pull "thanksgiving" "december"      # autocomplete terms
  tools/ow research verdict "fall math prek" --recent 4 --median 40 --max 600 --total 9000
Numbers for `verdict` must be READ from TpT search results (top 10 + newest reviews of the top
3). Never estimate or invent them; leave a term unrated if you cannot read them.
"""
from __future__ import annotations
import argparse, json, re, urllib.request, datetime
from pathlib import Path
from .common import ROOT

ALGOLIA = "https://sbekgjsj8m-dsn.algolia.net/1/indexes/Resource%20Suggestions/query"
HEADERS = {"x-algolia-application-id": "SBEKGJSJ8M", "x-algolia-api-key": "ce17b545c6ba0432cf638e0c29ee64ef",
           "Referer": "https://www.teacherspayteachers.com/", "Content-Type": "application/json"}
RULES = {"religious": r"religious|bible|jesus|church|christian|gospel|scripture|prayer|easter|christmas nativity",
         "alcohol": r"alcohol|wine|beer|cocktail", "adult": r"adult|sexy", "weapons/violence": r"weapon|\bgun|violence|shooting|knife",
         "lgbtq/pride": r"lgbtq|pride",
         "trademark/character": r"disney|pixar|marvel|pok[eé]mon|minecraft|lego|barbie|bluey|paw patrol|peppa|harry potter|star wars|mario|nintendo|grinch|elf on the shelf|pete the cat",
         "craft/cut-and-paste": r"cut and paste|cut & paste|craft|scissor|glue|cut out|foldable",
         "digital-only": r"editable|template|canva|slides|powerpoint|boom cards|easel|self-checking|digital"}
SEEN = ROOT / "shared" / "seen_terms.json"

def blocked(term: str):
    return [k for k, rx in RULES.items() if re.search(rx, term, re.I)]

def pull(seed: str, pages=2):
    out = []
    for p in range(pages):
        body = json.dumps({"query": seed, "hitsPerPage": 10, "page": p}).encode()
        r = urllib.request.Request(ALGOLIA, data=body, headers=HEADERS, method="POST")
        hits = json.load(urllib.request.urlopen(r, timeout=20)).get("hits", [])
        out += [h["query"] for h in hits if h.get("query")]
        if len(hits) < 10: break
    return list(dict.fromkeys(out))

def verdict(recent: int, median: float, mx: float, total: int, term: str = ""):
    if blocked(term): return "NO-GO", "hard rule: " + ", ".join(blocked(term))
    checks = [("GO" if recent >= 4 else "WATCH" if recent >= 2 else "NO-GO"), ("GO" if median <= 60 else "WATCH" if median <= 150 else "NO-GO"),
              ("GO" if mx <= 800 else "WATCH"), ("GO" if total <= 15000 else "WATCH")]
    v = "NO-GO" if "NO-GO" in checks else "GO" if all(c == "GO" for c in checks) else "WATCH"
    return v, f"recent60d={recent} median={median} max={mx} total={total}"

def main():
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest="cmd", required=True)
    a1 = sp.add_parser("pull"); a1.add_argument("seeds", nargs="+")
    a2 = sp.add_parser("verdict"); a2.add_argument("term"); [a2.add_argument(f"--{k}", type=float, required=True) for k in ("recent", "median", "max", "total")]
    a = ap.parse_args(); seen = json.loads(SEEN.read_text()) if SEEN.exists() else {}
    if a.cmd == "pull":
        for s in a.seeds:
            for t in pull(s):
                b = blocked(t); prev = seen.get(t, {}).get("verdict")
                print(f"{t:50s} {'BLOCKED: ' + ','.join(b) if b else ''}{' (seen: ' + prev + ')' if prev else ''}")
    else:
        v, why = verdict(int(a.recent), a.median, a.max, int(a.total), a.term)
        seen[a.term] = {"verdict": v, "recent60d": int(a.recent), "median_reviews": a.median, "max_reviews": a.max, "total": int(a.total), "date": datetime.date.today().isoformat()}
        SEEN.write_text(json.dumps(seen, indent=1, ensure_ascii=False)); print(v, "-", why)

if __name__ == "__main__": main()
