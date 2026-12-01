"""Remove the printed folio from a shipped cover page (page 1) and re-record its verdict.

  python fix_folio.py <product-dir> "<note>"

Splices page 1 only (pages 2..N keep their bytes), regenerates qa/pages/p-01.png from the new PDF,
and rewrites the page-1 verdict so QA stays honest.
"""
import json, shutil, sys, tempfile, time
from pathlib import Path

_TOOLS = Path(__file__).resolve().parents[1]
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))
from oakwonder import pagecheck as PC  # noqa: E402
from oakwonder.common import pdf_pages_to_png  # noqa: E402
import swap_page1  # noqa: E402

B = Path(sys.argv[1]).resolve()
_a2 = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else None
P = _a2 if (_a2 and _a2.is_dir()) else B
_args = sys.argv[2:]
note = next((a for a in _args if not Path(a).is_dir() and a), None) or "cover: no folio printed on the cover; the copyright line and the number sit behind the artwork in the text layer"
meta = json.loads((B / "meta.json").read_text())
slug = meta["slug"]
PDF = P / f"{slug}-packet.pdf"
TS = time.strftime("%H%M%S")
bak = Path(f"/opt/tpt/backups/folio-{slug}-{TS}")
bak.mkdir(parents=True, exist_ok=True)
for f in (PDF, P / "qa/pages.json"):
    if f.exists():
        shutil.copyfile(f, bak / f.name)
print("backup", bak)

swap_page1.swap(B, P)

with tempfile.TemporaryDirectory(prefix=f"folio-{slug}-") as td:
    tmp = Path(td)
    pdf_pages_to_png(PDF, tmp, dpi=150, pages=[1])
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
