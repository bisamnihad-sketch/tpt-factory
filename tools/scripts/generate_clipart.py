#!/usr/bin/env python3
"""Generate a line-art clipart set for a product, with provenance logging.

Usage, from the workspace root:

    tools/py tools/scripts/generate_clipart.py --slug fall-pre-k-centers \\
        --subjects "acorn,oak leaf,pumpkin,scarecrow"

    # colour versions too, for a clipart product rather than a worksheet
    tools/py tools/scripts/generate_clipart.py --slug my-clipart-set \\
        --subjects "acorn,oak leaf" --color

    # see what it would do and what it would cost, without spending anything
    tools/py tools/scripts/generate_clipart.py --slug x --subjects "acorn" --dry-run

Line art only by default. Every page of a black-and-white worksheet is outline art with no
fill, so colour variants would be generated and never used. Pass --color only when the
product actually ships colour.

Writes to products/[slug]/ and appends to products/[slug]/generation-log.jsonl, which is
what stage 06 reads to prove where each asset came from.
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.config import ConfigError, load_brand, product_dir  # noqa: E402

# The house style for line art, appended to every subject.
LINE_ART_STYLE = (
    "simple black and white line art, clean bold black outlines, no fill, no shading, "
    "no gray, plain white background, coloring book style, centred, single object"
)

COLOR_STYLE = (
    "simple flat illustration, warm muted autumn colours, no outline, "
    "plain white background, centred, single object"
)


def slugify(text: str) -> str:
    text = text.strip().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return re.sub(r"^-+|-+$", "", text)


def summarise_error(text: str) -> str:
    """Pull the useful line out of a GenerationError.

    The full message lists every API attempt plus boilerplate. What matters when deciding
    what to do next is the Google error code, so surface that and drop the rest.
    """
    for line in text.splitlines():
        stripped = line.strip().lstrip("- ").strip()
        if any(marker in stripped for marker in ("ClientError", "BadRequest", "PermissionDenied", "NotFound")):
            return stripped[:220]
    return text.strip().splitlines()[0][:220]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate a clipart set with provenance logging.")
    parser.add_argument("--slug", required=True, help="Product slug, the folder under products/")
    parser.add_argument("--subjects", required=True, help="Comma separated list, for example 'acorn,oak leaf'")
    parser.add_argument("--color", action="store_true", help="Also generate colour versions")
    parser.add_argument("--size", default=None, help="1K, 2K or 4K. Defaults to brand.json.")
    parser.add_argument("--style", default=None, help="Override the house line-art style prompt")
    parser.add_argument("--aspect", default="1:1", help="Aspect ratio, default 1:1")
    parser.add_argument("--dry-run", action="store_true", help="Report the plan and cost, generate nothing")
    parser.add_argument("--skip-existing", action="store_true", help="Do not regenerate a file that exists")
    parser.add_argument(
        "--delay", type=float, default=0.0,
        help="Seconds to wait between assets. Use a few seconds on a long set to stay under the quota.",
    )
    parser.add_argument("--retries", type=int, default=5, help="Retries per asset on a rate limit")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    try:
        brand = load_brand()
    except ConfigError as exc:
        print(f"CONFIG ERROR: {exc}", file=sys.stderr)
        return 2

    generation = brand.get("image_generation", {})
    image_size = args.size or generation.get("default_image_size", "1K")
    prices = generation.get("_cost_usd_per_image", {})
    unit_cost = float(prices.get(image_size, 0.0))

    subjects = [item.strip() for item in args.subjects.split(",") if item.strip()]
    if not subjects:
        print("No subjects given.", file=sys.stderr)
        return 2

    folder = product_dir(args.slug, create=True)
    variants = ["bw"] + (["color"] if args.color else [])
    style = args.style or LINE_ART_STYLE

    print()
    print(f"CLIPART PLAN: {args.slug}")
    print("=" * 66)
    print(f"  output folder : {folder}")
    print(f"  image size    : {image_size}")
    print(f"  variants      : {', '.join(variants)}")
    print(f"  assets        : {len(subjects) * len(variants)}")
    print(f"  estimated cost: ${unit_cost * len(subjects) * len(variants):.2f}")
    print()

    for subject in subjects:
        print(f"  {subject}")
    print()

    if args.dry_run:
        print("Dry run. Nothing generated, nothing spent.")
        return 0

    from lib.generate import GenerationError, generate_image, GenerationLog

    log = GenerationLog(args.slug)
    made: list[Path] = []
    failed: list[tuple[str, str]] = []
    first = True

    for index, subject in enumerate(subjects, start=1):
        stem = slugify(subject)
        for variant in variants:
            target = folder / f"{stem}-{variant}.png"
            if args.skip_existing and target.is_file():
                print(f"  [{index}/{len(subjects)}] {target.name} exists, skipped")
                continue

            if not first and args.delay > 0:
                time.sleep(args.delay)
            first = False

            prompt = f"{subject}, {COLOR_STYLE if variant == 'color' else style}"
            label = f"{stem}-{variant}"
            print(f"  [{index}/{len(subjects)}] {label} ...", end=" ", flush=True)
            try:
                generate_image(
                    prompt, target, aspect_ratio=args.aspect, image_size=image_size,
                    brand=brand, max_retries=args.retries,
                )
            except GenerationError as exc:
                print("FAILED")
                failed.append((label, summarise_error(str(exc))))
                continue
            except Exception as exc:  # noqa: BLE001
                print("FAILED")
                failed.append((label, f"{type(exc).__name__}: {exc}"))
                continue

            log.record(
                target.name, prompt, model=generation.get("models", {}).get("vertex", ""),
                image_size=image_size, aspect_ratio=args.aspect,
                extra={"variant": variant, "subject": subject},
            )
            made.append(target)
            print(f"ok ({target.stat().st_size // 1024} KB)")

    print()
    print(f"  generated {len(made)} of {len(subjects) * len(variants)}")
    print(f"  spent approximately ${unit_cost * len(made):.2f}")
    if failed:
        print()
        print("  FAILURES")
        for label, reason in failed:
            print(f"    {label}")
            print(f"      {reason}")
        print()
        print("  If these say RESOURCE_EXHAUSTED or 429, that is a quota limit, not a bad")
        print("  prompt. Re-run with the same command and --skip-existing to continue where")
        print("  this stopped, adding --delay 5 to pace the requests.")
        return 1

    print()
    print("  Next: check them. Open the folder and look at the art before laying out pages.")
    print("  A generated asset that is wrong is cheap to replace now and expensive later.")
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
