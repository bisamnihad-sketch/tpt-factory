#!/usr/bin/env python3
"""Prepare generated clipart for layout: crop the empty canvas and clean the background.

Usage, from the workspace root:

    tools/py tools/scripts/prepare_assets.py --slug fall-pre-k-centers

    # see what would change without writing anything
    tools/py tools/scripts/prepare_assets.py --slug fall-pre-k-centers --dry-run

Why this exists: generated line art arrives on a square canvas with a lot of empty margin.
A 2048 px asset can occupy only about half its own width, so a layout asking for a 34 mm
image would place a 17 mm drawing. Cropping to the ink makes a stated width mean something.

It also snaps near-white pixels to pure white. Values like 253 usually print as white, but
not on every printer, and a faint grey rectangle behind every clipart is a bad way to learn
that.

Originals are copied to products/[slug]/source/ before anything is written, so this step is
never destructive. The generation log in products/[slug]/generation-log.jsonl still
describes the originals, which is what stage 06 checks.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.config import WORKSPACE_ROOT, product_dir  # noqa: E402
from lib.images import prepare_line_art  # noqa: E402

SKIP_SUFFIXES = ("-cover.png", "-thumb2.png", "-thumb3.png", "-thumb4.png")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Crop and clean generated clipart.")
    parser.add_argument("--slug", required=True)
    parser.add_argument("--white-threshold", type=int, default=245,
                        help="Grey level at or above which a pixel counts as white. Default 245.")
    parser.add_argument("--pad", type=int, default=10, help="Pixels of padding around the ink")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-backup", action="store_true", help="Do not copy originals to source/")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    folder = product_dir(args.slug)
    if not folder.is_dir():
        print(f"No product folder at {folder}", file=sys.stderr)
        return 2

    targets = sorted(
        path for path in folder.glob("*.png")
        if not path.name.endswith(SKIP_SUFFIXES)
    )
    if not targets:
        print(f"No clipart PNGs in {folder}. Generate some first.", file=sys.stderr)
        return 2

    print()
    print(f"PREPARE ASSETS: {args.slug}")
    print("=" * 70)
    print(f"  {len(targets)} files, white threshold {args.white_threshold}, padding {args.pad}px")
    if args.dry_run:
        print("  dry run, nothing will be written")
    print()

    total_before = 0.0
    total_after = 0.0
    rows = []

    for path in targets:
        if args.dry_run:
            from PIL import Image
            with Image.open(path) as image:
                rgb = image.convert("RGB")
                gray = rgb.convert("L")
                ink = gray.point(lambda v: 255 if v < args.white_threshold else 0)
                box = ink.getbbox()
                before = image.size
            after = (box[2] - box[0] + 2 * args.pad, box[3] - box[1] + 2 * args.pad) if box else before
            rows.append((path.name, before, after, path.stat().st_size, None))
            total_before += path.stat().st_size
            continue

        source_dir = None if args.no_backup else folder / "source"
        size_before_bytes = path.stat().st_size
        record = prepare_line_art(
            path, path,
            white_threshold=args.white_threshold,
            pad_px=args.pad,
            source_dir=source_dir,
        )
        total_before += size_before_bytes
        total_after += path.stat().st_size
        rows.append((
            path.name,
            record["original_size"],
            record["prepared_size"],
            None,
            record["prepared_mb"],
        ))

    print(f"  {'file':<26} {'before':>12} {'after':>12}  {'size after':>11}")
    print("  " + "-" * 66)
    for name, before, after, size_before, size_after in rows:
        b = f"{before[0]}x{before[1]}"
        a = f"{after[0]}x{after[1]}"
        if args.dry_run:
            sa = "would shrink"
            if size_before:
                sa = f"{size_before / 1024:.0f} KB"
        else:
            sa = f"{size_after:.2f} MB"
        print(f"  {name:<26} {b:>12} {a:>12}  {sa:>11}")

    print()
    if args.dry_run:
        print("  Dry run. Nothing written.")
        return 0

    before_mb = total_before / (1024 * 1024)
    print(f"  total before: {before_mb:.1f} MB")
    print(f"  total after : {total_after / (1024 * 1024):.1f} MB")
    print()
    print("  Originals are in products/[slug]/source/." if not args.no_backup
          else "  Originals were not backed up (--no-backup).")
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
