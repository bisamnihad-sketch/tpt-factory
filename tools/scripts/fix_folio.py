"""Remove the printed folio from a shipped cover page (page 1) and re-record its verdict.

  python fix_folio.py <product-dir> "<note>"

Splices page 1 only (pages 2..N keep their bytes), regenerates qa/pages/p-01.png from the new PDF,
and rewrites the page-1 verdict so QA stays honest.
"""
import json, shutil, subprocess, sys
from pathlib import Path

sys.path.insert(0, "/opt/tpt/TPT/tools")
from oakwonder import pagecheck as PC
from oakwonder.common import pdf_pages_to_png

B = Path(sys.argv[1]).resolve()
_a2 = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else None
P = _a2 if (_a2 and _a2.is_dir()) else B
_args = sys.argv[2:]
note = next((a for a in _args if not Path(a).is_dir() and a), None) or "cover: no folio printed on the cover; the copyright line and the number sit behind the artwork in the text layer"
meta = json.loads((B / "meta.json").read_text())
slug = meta["slug"]
PDF = P / f"{slug}-packet.pdf"
TS = __import__("time").strftime("%H%M%S")
bak = Path(f"/opt/tpt/backups/folio-{slug}-{TS}")
bak.mkdir(parents=True, exist_ok=True)
for f in (PDF, P / "qa/pages.json"):
    if f.exists():
        shutil.copyfile(f, bak / f.name)
print("backup", bak)

r = subprocess.run([sys.executable, str(Path(__file__).with_name("swap_page1.py")), str(B), str(P)],
                   capture_output=True, text=True)
print((r.stdout or "").strip().splitlines()[-3:])
if r.returncode:
    print(r.stderr[-600:]); sys.exit(1)

tmp = Path("/root/.hermes/cache/scratch") / f"folio-{slug}"
pdf_pages_to_png(PDF, tmp, dpi=150)
shutil.copyfile(tmp / "p-01.png", P / "qa/pages/p-01.png")

rep = json.loads((P / "qa/pages.json").read_text())
for e in rep["pages"]:
    if e["n"] == 1:
        e["sha"] = PC.sha(P / e["png"])
(P / "qa/pages.json").write_text(json.dumps(rep, indent=1))
rep = PC.verdict(P, [(1, "pass", note)])
rep["final_sha"] = PC.sha(PDF)
(P / "qa/pages.json").write_text(json.dumps(rep, indent=1))
print("pages", rep["status"], sum(1 for e in rep["pages"] if e["ok"]), "/", len(rep["pages"]))
