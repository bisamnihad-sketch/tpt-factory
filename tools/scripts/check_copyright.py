#!/usr/bin/env python3
"""Run the copyrights check for one product.

Usage, from the workspace root:

    # offline text screen over the listing and the product's text artifacts
    python tools/scripts/check_copyright.py --slug woodland-alphabet-tracing-k

    # also ask a vision model to look at every generated image (costs one call each)
    python tools/scripts/check_copyright.py --slug woodland-alphabet-tracing-k --images

    # extra files to screen
    python tools/scripts/check_copyright.py --slug my-slug --text notes.md --text listing.md

What this checks:

1. Trademarked names in the title, description, tags, and any text artifact.
2. Prompt phrasing that invites a lookalike, such as "in the style of".
3. Provenance: every asset has a generation log entry or an in-house note.
4. With --images, an actual look at the generated artwork.

It is a screen, not legal clearance. It reliably catches names. It catches lookalikes only
with --images, and even then only when a model notices. A human still looks at the art.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.config import WORKSPACE_ROOT, product_dir, stage_output  # noqa: E402
from lib.copyright_check import (  # noqa: E402
    DEFAULT_VISION_MODEL,
    audit_provenance,
    is_composed_thumbnail,
    review_image,
    scan_paths,
)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Screen a product for trademark and provenance problems.")
    parser.add_argument("--slug", required=True)
    parser.add_argument("--text", action="append", default=[], help="Extra file to screen. Repeatable.")
    parser.add_argument("--images", action="store_true", help="Also review generated images with a vision model")
    parser.add_argument("--model", default=DEFAULT_VISION_MODEL)
    parser.add_argument("--json", action="store_true", help="Emit machine readable output")
    return parser.parse_args(argv)


def default_targets(slug: str) -> list[Path]:
    """The files most likely to carry a bad name: the listing, the product copy, and the notes."""
    targets: list[Path] = []
    folder = product_dir(slug)
    for name in ("listing.json", "manifest.md"):
        candidate = folder / name
        if candidate.is_file():
            targets.append(candidate)

    # The page HTML is the product copy a buyer actually reads, so it belongs in the screen.
    build_folder = WORKSPACE_ROOT / "build" / slug
    if build_folder.is_dir():
        targets.extend(sorted(build_folder.glob("*.html")))

    for stage in ("05-listing-seo", "03-content-build", "02-product-spec", "01-niche-research"):
        output = stage_output(stage)
        if output.is_dir():
            targets.extend(sorted(output.glob(f"{slug}*.md")) + sorted(output.glob("*research*.md")))
    return targets


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    slug = args.slug

    targets = default_targets(slug)
    targets.extend(
        Path(item) if Path(item).is_absolute() else WORKSPACE_ROOT / item for item in args.text
    )
    targets = [path for path in dict.fromkeys(targets) if path.is_file()]

    text_report = scan_paths(targets)
    provenance = audit_provenance(slug)

    image_reviews: list[dict] = []
    if args.images:
        folder = product_dir(slug)
        for image in sorted(folder.glob("*.png")) + sorted(folder.glob("*.jpg")):
            if is_composed_thumbnail(image.name):
                continue
            image_reviews.append(review_image(image, model=args.model))

    flagged = [row for row in image_reviews if row.get("protected_character") is True]

    if args.json:
        print(json.dumps({
            "slug": slug,
            "text": text_report,
            "provenance": provenance,
            "image_reviews": image_reviews,
        }, indent=2))
    else:
        print()
        print(f"COPYRIGHTS CHECK: {slug}")
        print("=" * 66)

        print(f"\nTEXT SCREEN  ({text_report['files_scanned']} files)")
        if text_report["clean"]:
            print("  clean: no watchlist terms and no imitation phrasing")
        else:
            for path, hits in text_report["files_with_hits"].items():
                print(f"  {Path(path).name}")
                for hit in hits:
                    print(f"    - '{hit['term']}': ...{hit['context']}...")

        print("\nPROVENANCE")
        if not provenance.get("exists"):
            print(f"  no product folder for {slug}")
        else:
            print(f"  {provenance['asset_count']} images, {provenance['logged_count']} with a generation log entry")
            for problem in provenance["problems"]:
                print(f"  - {problem}")
            if provenance["clean"]:
                print("  clean")

        if args.images:
            print(f"\nIMAGE REVIEW  ({len(image_reviews)} images, model {args.model})")
            if not image_reviews:
                print("  no images to review")
            for row in image_reviews:
                if row.get("skipped"):
                    print(f"  skipped {Path(row['asset']).name}: {row['reason']}")
                    continue
                mark = "FLAG" if row.get("protected_character") else "ok  "
                print(f"  {mark} {Path(row['asset']).name}: {row.get('reason', '')}")
        else:
            print("\nIMAGE REVIEW  not run. Add --images to look at the artwork itself.")

        print()

    problems = (not text_report["clean"]) or (not provenance.get("clean", False)) or bool(flagged)
    if problems:
        print("RESULT: review needed before this goes live.")
        return 1
    print("RESULT: no problems found by this screen.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
