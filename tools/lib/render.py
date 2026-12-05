"""Render HTML to PDF at any configured page size, using Playwright's Chromium.

Why HTML instead of a PDF drawing library: worksheets are grids, rules, boxes, and
images. CSS lays those out in a few lines, previews instantly in a browser, and swaps
between A4 and US Letter by changing one argument. Drawing the same page with reportlab
coordinates is slower to write and far slower to change.

Important: the page size is set here from the millimetre values in brand.json, and the
page's CSS must not set `@page { size: ... }`. A rule there fights this setting and can
silently win.

Why explicit width and height rather than Playwright's `format` argument: `format` only
accepts Chromium's built-in names, so a custom size such as a square 8 x 8 in product
would be impossible. Measured against true A4, `format="A4"` also came out wrong in both
dimensions (595.92 x 842.88 pt against a true 595.28 x 841.89).

The width and height come from `width_css` and `height_css` in brand.json, kept in the
unit the paper is actually defined in. Chromium rounds differently per unit: `8.5in`
exports US Letter exactly, while `215.9mm` comes out about 0.34 mm wide. A4 measures about
0.23 mm wide either way, which `brand-vault/visual-system.md` documents as harmless.
"""

from __future__ import annotations

from pathlib import Path

from .config import load_brand, page_sizes, primary_size_key, use_workspace_browsers

# How long to wait for a page to finish loading before giving up.
DEFAULT_TIMEOUT_MS = 30_000


def render_pdf(
    html_path: Path | str,
    out_path: Path | str,
    size_key: str,
    brand: dict | None = None,
    timeout_ms: int = DEFAULT_TIMEOUT_MS,
) -> Path:
    """Render one HTML file to one PDF at one page size."""
    brand = brand or load_brand()
    sizes = page_sizes(brand)
    if size_key not in sizes:
        raise ValueError(f"Unknown page size {size_key!r}. Known sizes: {sorted(sizes)}")

    spec = sizes[size_key]
    source = Path(html_path).resolve()
    if not source.is_file():
        raise FileNotFoundError(f"No HTML to render at {source}")

    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    margin = f"{brand['page']['margin_mm']}mm"

    # Imported here so that importing this module does not require Playwright to be
    # installed, which keeps the other lib modules usable on their own.
    from playwright.sync_api import sync_playwright

    use_workspace_browsers()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            page = browser.new_page()
            page.goto(source.as_uri(), wait_until="load", timeout=timeout_ms)
            page.emulate_media(media="print")
            # Wait for webfonts, otherwise text can rasterise in a fallback face.
            page.evaluate("() => document.fonts.ready")
            page.pdf(
                path=str(target),
                width=spec.get("width_css") or f"{spec['width_mm']}mm",
                height=spec.get("height_css") or f"{spec['height_mm']}mm",
                print_background=True,
                margin={"top": margin, "bottom": margin, "left": margin, "right": margin},
            )
        finally:
            browser.close()

    return target


def render_all_sizes(
    html_path: Path | str,
    out_dir: Path | str,
    slug: str,
    brand: dict | None = None,
) -> list[Path]:
    """Render the same HTML once per configured page size.

    Produces products/[slug]/[slug]-a4.pdf and [slug]-letter.pdf. Both files come from
    one template, so they can never drift apart.
    """
    brand = brand or load_brand()
    out_dir = Path(out_dir)
    written: list[Path] = []
    for key, spec in page_sizes(brand).items():
        target = out_dir / f"{slug}-{spec['suffix']}.pdf"
        written.append(render_pdf(html_path, target, key, brand=brand))
    return written


def render_preview(html_path: Path | str, out_path: Path | str, brand: dict | None = None) -> Path:
    """Render the preview file at the primary page size.

    TPT takes a separate preview file, typically 1 to 3 pages, as PDF or image.
    """
    brand = brand or load_brand()
    return render_pdf(html_path, out_path, primary_size_key(brand), brand=brand)
