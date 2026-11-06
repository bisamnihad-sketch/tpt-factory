"""Splice ONLY page 1 of a shipped packet, using the freshly rendered brand cover.

Pages 2..N keep their exact bytes and their recorded page-check verdicts; page 1 is re-rendered
from the new PDF and has to earn its own verdict.

  python swap_page1.py <build-dir> <product-dir>
"""
import json, shutil, sys
from pathlib import Path

sys.path.insert(0, "/opt/tpt/TPT/tools")
from oakwonder import pagecheck as PC
from oakwonder.common import STUDIO, PAGE_W as W, PAGE_H as H, data_uri, font_css, html_to_pdf, pdf_pages_to_png
from pypdf import PdfReader, PdfWriter

B, P = Path(sys.argv[1]), Path(sys.argv[2])
meta = json.loads((B / "meta.json").read_text())
slug = meta["slug"]
PDF = P / f"{slug}-packet.pdf"
TMP = Path("/root/.hermes/cache/scratch") / f"swap1-{slug}"
TMP.mkdir(parents=True, exist_ok=True)

if not (P / "qa/pages.json").exists():
    sys.exit(f"{P}/qa/pages.json missing - run the packet check first")
def _cp(a, b):
    if Path(a).resolve() != Path(b).resolve(): shutil.copyfile(a, b)
_cp(P / "qa/pages.json", B / "qa/pages.json")
for f in (P / "qa/pages").glob("p-*.png"):
    _cp(f, B / "qa/pages" / f.name)
before = json.loads((B / "qa/pages.json").read_text())
print("restored", len(before["pages"]), "page verdicts, status", before["status"])

BRAND = STUDIO
try:                                   # the copyright in the text layer must be the store that owns the artwork
    _c = json.loads((B / 'marketing/_coral.json').read_text())
    _b = _c.get('brand') or {}
    BRAND = (_c.get('copyright') or _b.get('copyright') or _b.get('store') or _b.get('store_name') or STUDIO).strip() or STUDIO
except Exception:
    pass
CPG = (B / 'marketing/cover-page.png')
if not CPG.is_file(): CPG = B / 'cover-page.png'
svg0 = (f"<svg xmlns='http://www.w3.org/2000/svg' width='{W}' height='{H}' viewBox='0 0 {W} {H}'>"
        f"<text x='60' y='1046' font-family='Andika' font-size='13' fill='#fff'>© {BRAND}</text>"
        f"<text x='800' y='1046' font-family='Andika' font-size='13' fill='#fff' text-anchor='end'>1</text>"
        f"<image width='{W}' height='{H}' href='{data_uri(CPG)}'/></svg>")
html = ("<html><head><meta charset='utf-8'><style>" + font_css() +
        "@page{size:8.5in 11in;margin:0}body{margin:0}svg{display:block;width:8.5in;height:11in}</style></head>"
        "<body>" + svg0 + "</body></html>")
(TMP / "cover1.html").write_text(html, encoding="utf-8")
html_to_pdf(TMP / "cover1.html", TMP / "cover1.pdf")

old, new = PdfReader(str(PDF)), PdfReader(str(TMP / "cover1.pdf"))
wr = PdfWriter(); wr.add_page(new.pages[0])
for pg in old.pages[1:]:
    wr.add_page(pg)
out = TMP / "spliced.pdf"
with open(out, "wb") as fh:
    wr.write(fh)
assert len(PdfReader(str(out)).pages) == len(old.pages), "page count changed"
print("spliced", len(old.pages), "pages")

p1 = pdf_pages_to_png(out, TMP / "p1render", PC.DPI, "p")[0]
shutil.copyfile(p1, B / "qa/pages/p-01.png")
content = json.loads((B / "content.json").read_text())
acts_by_page = {p: content["activities"][i] for i, (p, *_) in enumerate(meta["TOC"])}
text1 = PdfReader(str(out)).pages[0].extract_text() or ""
kind, R = PC.auto_checks(1, B / "qa/pages/p-01.png", svg0, text1, meta, acts_by_page,
                         sorted((B / "qa/pages").glob("p-*.png")))
entry = before["pages"][0]
entry.update({"kind": kind, "png": "qa/pages/p-01.png", "sha": PC.sha(B / "qa/pages/p-01.png"),
              "auto": R, "auto_ok": all(r["ok"] for r in R), "look_for": PC.VISION_HINT.get(kind, ""),
              "vision": None, "ok": False})
before["pages"][0] = entry
before["status"] = "awaiting_vision"; before["awaiting_vision"] = [1]
(B / "qa/pages.json").write_text(json.dumps(before, indent=1, ensure_ascii=False), encoding="utf-8")
shutil.copyfile(out, PDF)
print("page 1 auto:", "ok" if entry["auto_ok"] else [r for r in R if not r["ok"]])
print("kind", kind, "| text layer:", text1.replace("\n", " | ").strip())
