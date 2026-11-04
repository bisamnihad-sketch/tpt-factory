#!/usr/bin/env python3
"""Build the buyer-facing PDFs for one product, at every configured page size.

Usage, from the workspace root:

    python tools/scripts/build_product.py --slug woodland-alphabet-tracing-k \\
        --html build/woodland-alphabet-tracing-k/pages.html

    # include a preview file and an image resolution check
    python tools/scripts/build_product.py --slug my-slug --html build/my-slug/pages.html \\
        --preview build/my-slug/preview.html \\
        --placements build/my-slug/placements.json

Output goes to products/[slug]/[slug]-a4.pdf and [slug]-letter.pdf, plus the preview if
one was requested.

The placements file is optional but recommended. It is a JSON list of the raster images
used and how wide they are placed, which is the only way to know whether they are big
enough to print:

    [{"image": "products/my-slug/acorn-color.png", "placed_width_mm": 60}]
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.config import (  # noqa: E402
    WORKSPACE_ROOT,
    ConfigError,
    css_variables,
    display,
    load_brand,
    min_effective_dpi,
    page_sizes,
    product_dir,
)


def pdf_page_count(path: Path) -> int | None:
    try:
        from pypdf import PdfReader
    except ImportError:
        return None
    try:
        return len(PdfReader(str(path)).pages)
    except Exception:
        return None


def install_fonts(html_path: Path) -> tuple[str, int, bool]:
    """Copy the brand fonts beside the page and return their @font-face CSS.

    Without this, brand.css names Poppins, Andika and the rest, but nothing provides them,
    so Chromium silently substitutes a system font. Nothing errors and the PDF just looks
    wrong, which is the worst kind of failure.

    Returns (css_text, files_copied, available).
    """
    fonts_src = WORKSPACE_ROOT / "tools" / "fonts"
    fonts_css = fonts_src / "fonts.css"
    if not fonts_css.is_file():
        return "", 0, False

    target_dir = html_path.parent / "fonts"
    target_dir.mkdir(parents=True, exist_ok=True)
    copied = 0
    for woff in sorted(fonts_src.glob("*.woff2")):
        dest = target_dir / woff.name
        if not dest.exists() or dest.stat().st_size != woff.stat().st_size:
            shutil.copy2(woff, dest)
            copied += 1

    return fonts_css.read_text(encoding="utf-8"), copied, True


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Render product PDFs at A4 and US Letter.")
    parser.add_argument("--slug", required=True, help="Product slug, for example woodland-alphabet-tracing-k")
    parser.add_argument("--html", required=True, help="Path to the page HTML to render")
    parser.add_argument("--preview", help="Optional path to a separate preview HTML")
    parser.add_argument("--placements", help="Optional JSON list of image placements to check")
    parser.add_argument("--out-dir", help="Defaults to products/[slug]/")
    parser.add_argument("--quiet", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    try:
        brand = load_brand()
    except ConfigError as exc:
        print(f"CONFIG ERROR: {exc}", file=sys.stderr)
        return 2

    html_path = Path(args.html)
    if not html_path.is_absolute():
        html_path = WORKSPACE_ROOT / html_path
    if not html_path.is_file():
        print(f"ERROR: no HTML at {html_path}", file=sys.stderr)
        return 2

    out_dir = Path(args.out_dir) if args.out_dir else product_dir(args.slug, create=True)
    if not out_dir.is_absolute():
        out_dir = WORKSPACE_ROOT / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    from lib.render import render_preview, render_pdf

    # Fonts first: a font-family name with no file behind it falls back silently.
    font_css, fonts_copied, fonts_available = install_fonts(html_path)
    if not fonts_available:
        print(
            "WARNING: tools/fonts/fonts.css not found, so the brand fonts are not "
            "available and Chromium will substitute system fonts.\n"
            "         Run: tools/py tools/scripts/fetch_fonts.py",
            file=sys.stderr,
        )

    # Write the brand out as CSS next to the page template. Templates link brand.css and
    # never name a hex code or font, so changing brand.json changes every future build.
    brand_css_path = html_path.parent / "brand.css"
    brand_css_path.write_text(
        (font_css + "\n" if font_css else "") + css_variables(brand) + "\n",
        encoding="utf-8",
    )
    if not args.quiet:
        font_note = f", {fonts_copied} font file(s) copied" if fonts_copied else ""
        print(f"wrote {display(brand_css_path)}{font_note}")

    sizes = page_sizes(brand)
    written: list[tuple[str, Path]] = []
    failures: list[str] = []

    for key, spec in sizes.items():
        target = out_dir / f"{args.slug}-{spec['suffix']}.pdf"
        if target.exists() and not args.quiet:
            print(f"replacing existing {target.name}")
        try:
            render_pdf(html_path, target, key, brand=brand)
        except Exception as exc:  # noqa: BLE001
            failures.append(f"{spec['label']}: {exc}")
            continue
        written.append((spec["label"], target))

    if args.preview:
        preview_source = Path(args.preview)
        if not preview_source.is_absolute():
            preview_source = WORKSPACE_ROOT / args.preview
        preview_target = out_dir / f"{args.slug}-preview.pdf"
        try:
            render_preview(preview_source, preview_target, brand=brand)
            written.append(("Preview", preview_target))
        except Exception as exc:  # noqa: BLE001
            failures.append(f"Preview: {exc}")

    print()
    print("BUILD REPORT")
    print("=" * 62)
    for label, path in written:
        pages = pdf_page_count(path)
        size_mb = path.stat().st_size / (1024 * 1024)
        page_text = f"{pages} pages" if pages is not None else "page count unknown"
        print(f"  {label:<12} {display(path)}  ({page_text}, {size_mb:.2f} MB)")

    # Both page sizes must have the same number of pages, or the listing is a lie.
    counts = {label: pdf_page_count(path) for label, path in written if label != "Preview"}
    known = {label: count for label, count in counts.items() if count is not None}
    if len(set(known.values())) > 1:
        failures.append(f"Page counts differ between page sizes: {known}")

    if args.placements:
        placements_path = Path(args.placements)
        if not placements_path.is_absolute():
            placements_path = WORKSPACE_ROOT / args.placements
        if placements_path.is_file():
            from lib.images import check_all  # imported here so --help works without Pillow

            raw = json.loads(placements_path.read_text(encoding="utf-8"))
            pairs = [
                (WORKSPACE_ROOT / item["image"], float(item["placed_width_mm"]))
                for item in raw
            ]
            print()
            print(f"IMAGE RESOLUTION (floor: {min_effective_dpi(brand)} DPI at placed size)")
            print("-" * 62)
            for record in check_all(pairs, min_dpi=min_effective_dpi(brand)):
                mark = "ok  " if record["ok"] else "FAIL"
                print(
                    f"  {mark} {record['effective_dpi']:>6} DPI  "
                    f"{Path(record['image']).name}  "
                    f"({record['placed_width_mm']} mm, needs {record['required_px']} px)"
                )
                if not record["ok"]:
                    failures.append(
                        f"{Path(record['image']).name} is {record['effective_dpi']} DPI at "
                        f"{record['placed_width_mm']} mm, below {record['min_dpi']}. "
                        "Generate a larger source or place it smaller."
                    )
        else:
            failures.append(f"No placements file at {placements_path}")

    print()
    if failures:
        print("FAILURES")
        for failure in failures:
            print(f"  - {failure}")
        return 1

    print("All checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
