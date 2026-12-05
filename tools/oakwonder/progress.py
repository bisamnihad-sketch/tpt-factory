"""Build progress for the Control Center: orders/<id>.progress.json.

  tools/ow progress <id> init --activities 20 [--slug my-slug]   # once, at the start (step 2)
  tools/ow progress <id> set a7 art   --item "Activity 7: ten frames - art"
  tools/ow progress <id> set a7 done  [--step "5 Layout + PDF"]
  tools/ow progress <id> step "4 Art" --item "generating clipart 3 of 9"
Page ids: a1..aN (activity pages), k1..kN (answer keys), cover, thumb-1..thumb-4, listing,
c1..c(2N+4) (page check of every PDF page, set by `ow packet --order`), mq-cover, mq-thumb-1..4 (marketing check).
Statuses: pending | art | layout | key | done.  (Several ids: `set a1,a2,a3 done`; all keys: `set k* done`.)
"""
from __future__ import annotations
import argparse, fnmatch, json, os, tempfile, datetime
from pathlib import Path
from .common import ROOT

STATUSES = ("pending", "art", "layout", "key", "check", "done")
def path(oid): return ROOT / "orders" / f"{oid}.progress.json"
def now(): return datetime.datetime.now().astimezone().isoformat(timespec="seconds")
def save(oid, d):
    d["done_pages"] = sum(1 for p in d["pages"] if p["status"] == "done"); d["total_pages"] = len(d["pages"]); d["updated_at"] = now()
    p = path(oid); p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=p.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f: json.dump(d, f, indent=1, ensure_ascii=False)
    os.replace(tmp, p)                                   # atomic: the dashboard never reads half a file
def load(oid): return json.loads(path(oid).read_text(encoding="utf-8"))

def heal_note(oid, text):
    """Record a self-healing action on the progress file (dashboard-readable, never raises)."""
    try:
        d = load(oid)
        h = d.setdefault("healed", [])
        if text not in h:
            h.append(str(text)[:240])
        d["healed"] = h[-20:]
        save(oid, d)
    except Exception:  # noqa: BLE001 - visibility must never break a build
        pass


def init(oid, n, slug=""):
    pages = [{"id": f"a{i}", "label": f"Activity {i}", "status": "pending"} for i in range(1, n + 1)]
    pages += [{"id": f"k{i}", "label": f"Answer key {i}", "status": "pending"} for i in range(1, n + 1)]
    pages += [{"id": "cover", "label": "Cover", "status": "pending"}] + [{"id": f"thumb-{i}", "label": f"Thumbnail {i}", "status": "pending"} for i in range(1, 5)]
    pages += [{"id": "listing", "label": "Listing", "status": "pending"}]
    pages += [{"id": f"c{i}", "label": f"Check page {i}", "status": "pending"} for i in range(1, 2 * n + 5)]   # page check: every PDF page
    pages += [{"id": f"mq-{x}", "label": f"Marketing check {x}", "status": "pending"} for x in ("cover", "thumb-1", "thumb-2", "thumb-3", "thumb-4")]
    d = {"order_id": oid, "slug": slug, "started_at": now(), "current_step": "2 Activity plan", "current_item": "", "pages": pages}
    save(oid, d); return d

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("id"); sp = ap.add_subparsers(dest="cmd", required=True)
    a = sp.add_parser("init"); a.add_argument("--activities", type=int, required=True); a.add_argument("--slug", default="")
    s = sp.add_parser("set"); s.add_argument("pages"); s.add_argument("status", choices=STATUSES)
    t = sp.add_parser("step"); t.add_argument("step")
    for x in (s, t): x.add_argument("--item"); x.add_argument("--step", dest="step_opt")
    sp.add_parser("show")
    g = ap.parse_args()
    if g.cmd == "init": d = init(g.id, g.activities, g.slug)
    else:
        d = load(g.id)
        if g.cmd == "set":
            pats = g.pages.split(","); hit = [p for p in d["pages"] if any(fnmatch.fnmatch(p["id"], q) for q in pats)]
            if not hit: raise SystemExit(f"no page matches {g.pages}; ids are " + ", ".join(p["id"] for p in d["pages"]))
            for p in hit: p["status"] = g.status
            d["current_item"] = g.item or f"{hit[0]['label']}{'…' if len(hit) > 1 else ''}: {g.status}"
            if g.step_opt: d["current_step"] = g.step_opt
        elif g.cmd == "step":
            d["current_step"] = g.step
            if g.item is not None: d["current_item"] = g.item
        if g.cmd != "show": save(g.id, d)
    d = load(g.id); print(f"{d['done_pages']}/{d['total_pages']} done · {d['current_step']} · {d['current_item']}")

if __name__ == "__main__": main()
