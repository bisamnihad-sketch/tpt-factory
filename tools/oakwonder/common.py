"""Shared paths, brand values, fonts and rendering helpers."""
from __future__ import annotations
import base64, io, json, os, sys
from pathlib import Path

ROOT = Path(os.environ.get("OAK_ROOT") or Path(__file__).resolve().parents[2]).resolve()
# OAK_ROOT lets a build run inside a tenant workspace: tools/ and shared/ are
# symlinked there, but products/, orders/ and build/ must resolve to that
# workspace, never back to the owner's tree through the tools symlink.
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path: sys.path.insert(0, str(TOOLS))

from . import brand_profile

# Brand values come from the active profile (OAK_BRAND → workspaces/<id>/brand/
# brand.json, else the Oak & Wonder defaults). Read once at import so every
# module that imports these names gets the same build identity.
BRAND = brand_profile.active()

STUDIO = BRAND["store_name"]
TEAL, YELLOW, INK, WHITE = BRAND["header_color"], BRAND["strip_color"], BRAND["ink_color"], "#FFFFFF"
STRIP_TEXT = BRAND["strip_text_color"]
MATS = {"blue": (184, 206, 232), "lavender": (205, 196, 232), "mint": (190, 222, 214)}
ANSWER = "#D62828"                                    # answer marks on key pages
PAGE_W, PAGE_H = 816, 1056                            # US Letter at 96 px/in (8.5 x 11 in)

def brand() -> dict:
    p = TOOLS / "config" / "brand.json"
    try: return json.loads(p.read_text(encoding="utf-8"))
    except Exception: return {}

def ow_cfg() -> dict:
    return brand().get("oak_wonder", {})

def font_path(name: str) -> Path:
    cands = {"anton": [ROOT / "brand-vault/fonts/Anton-Regular.ttf"],
             "andika": [TOOLS / "fonts/andika-400.woff2", ROOT / "brand-vault/fonts/Andika-Regular.ttf"],
             "andika-bold": [TOOLS / "fonts/andika-700.woff2", ROOT / "brand-vault/fonts/Andika-Bold.ttf"],
             "caveat": [TOOLS / "fonts/caveat-700.woff2"],
             "trace-dotted": [ROOT / "brand-vault/fonts/TeachingPrintDotted.otf"],
             "trace-lined": [ROOT / "brand-vault/fonts/TeachingPrintDottedLined.otf"]}[name]
    for c in cands:
        if c.is_file(): return c
    raise FileNotFoundError(f"Font {name} missing. See brand-vault/fonts/README.md")

def font_css() -> str:
    out = []
    for fam, key, wt in (("Andika", "andika", 400), ("Andika", "andika-bold", 700),
                         ("Caveat", "caveat", 700), ("Anton", "anton", 400),
                         ("TeachingPrintDotted", "trace-dotted", 400),
                         ("TeachingPrintDottedLined", "trace-lined", 400)):
        try: out.append(f"@font-face{{font-family:'{fam}';font-weight:{wt};src:url('{font_path(key).as_uri()}')}}")
        except FileNotFoundError: pass
    return "\n".join(out)

def esc(s: str) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def data_uri(path_or_img, fmt="PNG", q=90) -> str:
    from PIL import Image
    if isinstance(path_or_img, (str, Path)):
        p = Path(path_or_img); mime = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
        return f"data:{mime};base64," + base64.b64encode(p.read_bytes()).decode()
    b = io.BytesIO(); im = path_or_img
    if fmt == "JPEG": im.convert("RGB").save(b, "JPEG", quality=q); mime = "image/jpeg"
    else: im.save(b, "PNG"); mime = "image/png"
    return f"data:{mime};base64," + base64.b64encode(b.getvalue()).decode()

def _browsers():
    local = ROOT / ".venv" / "ms-playwright"
    if local.is_dir(): os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(local))

def html_to_pdf(html: Path, pdf: Path) -> Path:
    """US Letter, zero margins; each page is one 8.5x11in SVG."""
    from playwright.sync_api import sync_playwright
    _browsers(); pdf.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch()
        try:
            pg = b.new_page(); pg.goto(Path(html).resolve().as_uri(), wait_until="load", timeout=180000)
            pg.evaluate("() => document.fonts.ready")
            pg.pdf(path=str(pdf), width="8.5in", height="11in", print_background=True,
                   margin={"top": "0", "bottom": "0", "left": "0", "right": "0"}, prefer_css_page_size=True)
        finally: b.close()
    return pdf

def html_to_png(html_text: str, png: Path, w: int, h: int) -> Path:
    from playwright.sync_api import sync_playwright
    _browsers(); png.parent.mkdir(parents=True, exist_ok=True)
    tmp = png.with_suffix(".render.html"); tmp.write_text(html_text, encoding="utf-8")
    with sync_playwright() as p:
        b = p.chromium.launch()
        try:
            pg = b.new_page(viewport={"width": w, "height": h}); pg.goto(tmp.resolve().as_uri(), wait_until="load")
            pg.evaluate("() => document.fonts.ready"); pg.screenshot(path=str(png), clip={"x": 0, "y": 0, "width": w, "height": h})
        finally: b.close()
    tmp.unlink(missing_ok=True)
    return png

def pdf_pages_to_png(pdf: Path, out_dir: Path, dpi: int = 150, prefix: str = "p") -> list[Path]:
    import pypdfium2 as pdfium
    out_dir.mkdir(parents=True, exist_ok=True); doc = pdfium.PdfDocument(str(pdf)); res = []
    for i in range(len(doc)):
        im = doc[i].render(scale=dpi / 72).to_pil(); f = out_dir / f"{prefix}-{i+1:02d}.png"; im.save(f); res.append(f)
    return res

def noise_l(image_w, image_h, sigma=10, seed=1):
    """Gaussian noise as an "L" image, deterministic.

    Image.effect_noise() draws from a process-global C RNG that random.seed() cannot reach, so two
    renders of the same asset differed by up to 4/255 wherever the grain was blended in. Builds
    could not be reproduced or hash-compared. This produces the same visual grain from a seeded
    numpy generator, so the same inputs always give the same pixels.

    sigma is the Gaussian standard deviation, matching effect_noise's second argument.
    """
    import numpy as np
    from PIL import Image
    rng = np.random.default_rng(seed)
    px = rng.normal(128.0, float(sigma), (int(image_h), int(image_w)))
    return Image.fromarray(np.clip(px, 0, 255).astype("uint8"), "L")


def test_stamp(im, text="TEST PLACEHOLDER - NOT FOR SALE"):
    """Mark an image as a test placeholder (diagonal red text)."""
    from PIL import Image, ImageDraw, ImageFont
    im = im.convert("RGBA"); lay = Image.new("RGBA", im.size, (0, 0, 0, 0)); d = ImageDraw.Draw(lay)
    try: f = ImageFont.truetype(str(font_path("anton")), max(14, im.width // 14))
    except Exception: f = ImageFont.load_default()
    d.text((im.width * 0.06, im.height * 0.44), text, fill=(214, 40, 40, 200), font=f)
    return Image.alpha_composite(im, lay.rotate(25, center=(im.width / 2, im.height / 2)))
