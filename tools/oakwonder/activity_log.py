"""shared/activity_log.json: what every past product already contains, so new packets do not
repeat the same activities for the same grade band.

  tools/ow activity_log check build/<slug>/content.json   # flags repeats
  tools/ow activity_log record build/<slug>/content.json  # after Yassine approves
"""
from __future__ import annotations
import json, os, re, sys, datetime
from pathlib import Path
from .common import ROOT
LOG = ROOT / "shared" / "activity_log.json"
def norm(s): return re.sub(r"[^a-z0-9 ]", "", s.lower()).strip()

def _log_path() -> Path:
    root = Path(os.environ.get("OAK_ROOT") or ROOT)
    p = root / "shared" / "activity_log.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.is_file():
        p.write_text(json.dumps({"_readme": "Recorded activities per product.", "products": []}, indent=1), encoding="utf-8")
    return p

def check(content: Path) -> int:
    """Flag every activity whose skill+type (or title) another packet in the same grade
    band already ships. Returns 1 when any repeat exists.

    This is a REPORT, not the gate: the blocking variety gate is
    `variety.check()` via `content_check` (mechanic counts, distinct types, opening
    pages, custom_svg cap). This function only compares against the JSON log, which
    stops at the last recorded product, so a packet built but not yet recorded is
    invisible here. Match on skill+type first (robust to a renamed title) and fall
    back to an exact title match, which survives a reworded skill.
    """
    lp = _log_path()
    L = json.loads(lp.read_text(encoding="utf-8")); C = json.loads(Path(content).read_text(encoding="utf-8"))
    band = set(C.get("grades") or ([C["grade"]] if C.get("grade") else [])); bad = 0
    cur_slug = C.get("slug", "")
    base_slug = re.sub(r"-v\d+$", "", cur_slug)
    for a in C.get("activities", []):
        for p in L.get("products", []):
            if re.sub(r"-v\d+$", "", p.get("slug", "")) == base_slug:
                continue
            if band and p.get("grades") and not (band & set(p["grades"])): continue
            for old in p.get("activities", []):
                if (norm(old.get("skill", "")) == norm(a.get("skill", "")) and old.get("type") == a.get("type")) or norm(old.get("title", "")) == norm(a.get("title", "")):
                    print(f"REPEAT? '{a.get('title')}' ({a.get('type')}/{a.get('skill')}) ~ {p.get('slug')}: '{old.get('title')}'"); bad += 1
    print(f"{bad} possible repeats"); return 1 if bad else 0

def record(content: Path):
    lp = _log_path()
    L = json.loads(lp.read_text(encoding="utf-8")); C = json.loads(Path(content).read_text(encoding="utf-8"))
    grades = C.get("grades") or ([C["grade"]] if C.get("grade") else [])
    L["products"] = [p for p in L.get("products", []) if p.get("slug") != C.get("slug")]
    L["products"].append({"slug": C["slug"], "theme": C.get("theme", C.get("term", "")), "grades": grades, "date": datetime.date.today().isoformat(),
                          "activities": [{"title": a.get("title", ""), "skill": a.get("skill", ""), "type": a.get("type", "")} for a in C.get("activities", [])]})
    lp.write_text(json.dumps(L, indent=1, ensure_ascii=False), encoding="utf-8"); print("recorded", C["slug"])

if __name__ == "__main__":
    cmd, f = sys.argv[1], Path(sys.argv[2]); sys.exit(check(f) if cmd == "check" else record(f) or 0)
