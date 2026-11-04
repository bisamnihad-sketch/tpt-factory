"""shared/activity_log.json: what every past product already contains, so new packets do not
repeat the same activities for the same grade band.

  tools/ow activity_log check build/<slug>/content.json   # flags repeats
  tools/ow activity_log record build/<slug>/content.json  # after Yassine approves
"""
from __future__ import annotations
import json, re, sys, datetime
from pathlib import Path
from .common import ROOT
LOG = ROOT / "shared" / "activity_log.json"
def norm(s): return re.sub(r"[^a-z0-9 ]", "", s.lower()).strip()

def check(content: Path) -> int:
    L = json.loads(LOG.read_text()); C = json.loads(content.read_text())
    band = set(C.get("grades", [])); bad = 0
    for a in C["activities"]:
        for p in L["products"]:
            if band and not band & set(p["grades"]): continue
            for old in p["activities"]:
                if norm(old["skill"]) == norm(a["skill"]) and old.get("type") == a["type"] or norm(old["title"]) == norm(a["title"]):
                    print(f"REPEAT? '{a['title']}' ({a['type']}/{a['skill']}) ~ {p['slug']}: '{old['title']}'"); bad += 1
    print(f"{bad} possible repeats"); return 1 if bad else 0

def record(content: Path):
    L = json.loads(LOG.read_text()); C = json.loads(content.read_text())
    L["products"] = [p for p in L["products"] if p["slug"] != C["slug"]]
    L["products"].append({"slug": C["slug"], "theme": C.get("theme", ""), "grades": C.get("grades", []), "date": datetime.date.today().isoformat(),
                          "activities": [{"title": a["title"], "skill": a["skill"], "type": a["type"]} for a in C["activities"]]})
    LOG.write_text(json.dumps(L, indent=1, ensure_ascii=False)); print("recorded", C["slug"])

if __name__ == "__main__":
    cmd, f = sys.argv[1], Path(sys.argv[2]); sys.exit(check(f) if cmd == "check" else record(f) or 0)
