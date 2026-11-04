#!/usr/bin/env python3
"""Compose TPT thumbnails from a finished product PDF.

Usage, from the workspace root:

    # thumbnail 1: the cover page on a branded square canvas
    python tools/scripts/make_thumbnails.py --slug woodland-alphabet-tracing-k

    # thumbnail 2: a grid of three interior pages
    python tools/scripts/make_thumbnails.py --slug woodland-alphabet-tracing-k --grid 1,2,3

TPT allows up to 4 thumbnails per product. Each must be at least 750 x 750 px and under
4 MB. This script writes [slug]-cover.png, and [slug]-thumb2.png and upward for grids,
then verifies each one against those limits.

The first thumbnail is the one that decides the click, so it defaults to the A4 cover
page rather than an auto-generated interior page.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.config import WORKSPACE_ROOT, ConfigError, load_brand, product_dir  # noqa: E402


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Compose TPT thumbnails from a product PDF.")
    parser.add_argument("--slug", required=True)
    parser.add_argument("--pdf", help="Defaults to products/[slug]/[slug]-a4.pdf")
    parser.add_argument("--canvas", type=int, default=1200, help="Canvas size in pixels")
    parser.add_argument("--grid", help="Comma separated page indexes for an extra grid thumbnail, for example 1,2,3")
    parser.add_argument("--scale", type=float, default=3.0, help="PDF raster scale")
    parser.add_argument("--no-shadow", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    # Imported here rather than at module level so that --help works before the
    # dependencies are installed, which makes setup problems easier to diagnose.
    try:
        from lib.thumbnails import (  # noqa: F401
            check_thumbnail,
            compose_cover,
            compose_grid,
            render_pdf_page,
        )
    except ImportError as exc:
        print(
            f"Missing dependency: {exc}\n"
            "Run: python3 -m pip install -r tools/requirements.txt",
            file=sys.stderr,
        )
        return 2

    try:
        brand = load_brand()
    except ConfigError as exc:
        print(f"CONFIG ERROR: {exc}", file=sys.stderr)
        return 2

    folder = product_dir(args.slug)
    pdf_path = Path(args.pdf) if args.pdf else folder / f"{args.slug}-a4.pdf"
    if not pdf_path.is_absolute():
        pdf_path = WORKSPACE_ROOT / pdf_path
    if not pdf_path.is_file():
        print(f"ERROR: no PDF at {pdf_path}. Run build_product.py first.", file=sys.stderr)
        return 2

    written: list[Path] = []

    cover_page = render_pdf_page(pdf_path, 0, scale=args.scale)
    written.append(compose_cover(
        cover_page,
        folder / f"{args.slug}-cover.png",
        canvas_px=args.canvas,
        brand=brand,
        shadow=not args.no_shadow,
    ))

    if args.grid:
        indexes = [int(part.strip()) for part in args.grid.split(",") if part.strip()]
        pages = [render_pdf_page(pdf_path, index, scale=args.scale) for index in indexes]
        written.append(compose_grid(
            pages,
            folder / f"{args.slug}-thumb2.png",
            canvas_px=args.canvas,
            brand=brand,
        ))

    print()
    print("THUMBNAILS")
    print("=" * 62)
    failures: list[str] = []
    for path in written:
        record = check_thumbnail(path)
        mark = "ok  " if record["ok"] else "FAIL"
        print(f"  {mark} {path.name}  {record['size_px'][0]}x{record['size_px'][1]} px, {record['mb']} MB")
        if not record["ok"]:
            failures.append(f"{path.name}: {', '.join(record['problems'])}")

    print()
    if failures:
        print("FAILURES")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("All thumbnails meet the TPT limits of 750 px minimum and 4 MB maximum.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
