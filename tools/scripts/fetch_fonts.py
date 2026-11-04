#!/usr/bin/env python3
"""Download the brand fonts into the workspace so builds are self-contained.

Usage, from the workspace root:

    tools/py tools/scripts/fetch_fonts.py

Why this exists: brand.css can name Poppins, Andika, Caveat, and Nunito Sans all it likes,
but a name is not a font. Without the files, Chromium silently falls back to whatever the
system has, and the rendered PDF looks nothing like the brand. Silent fallback is the
dangerous part: nothing errors, the output is just wrong.

This reads the font families from tools/config/brand.json, downloads the Latin subset of
each from Google Fonts, and writes tools/fonts/fonts.css with local @font-face rules.

All four families in the default palette are SIL Open Font License, which permits
commercial embedding. If you swap in a font, check its licence before shipping anything
that uses it. A font without a commercial embedding licence must not ship.
"""

from __future__ import annotations

import argparse
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.config import WORKSPACE_ROOT, ConfigError, load_brand  # noqa: E402

FONTS_DIR = WORKSPACE_ROOT / "tools" / "fonts"

# Weights worth having locally. Missing weights are skipped rather than treated as errors,
# because not every family offers all of them.
WANTED_WEIGHTS = (400, 500, 600, 700, 800)

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
)

FACE_BLOCK = re.compile(r"@font-face\s*\{(.*?)\}", re.S)
LATIN_COMMENT = re.compile(r"/\*\s*latin\s*\*/", re.I)


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.strip().lower()).strip("-")


def fetch(url: str, binary: bool = False):
    request = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(request, timeout=30) as response:
        payload = response.read()
    return payload if binary else payload.decode("utf-8", errors="replace")


def google_css(family: str, weights: list[int]) -> str:
    axis = ";".join(str(w) for w in weights)
    query = family.replace(" ", "+")
    url = f"https://fonts.googleapis.com/css2?family={query}:wght@{axis}&display=swap"
    return fetch(url)


def parse_latin_faces(css: str) -> list[dict]:
    """Keep only the Latin subset blocks. The others are dead weight for this store."""
    faces: list[dict] = []
    # Split on the /* latin */ style comments so each block knows which subset it is.
    for match in re.finditer(r"/\*\s*([a-z\-]+)\s*\*/\s*(@font-face\s*\{.*?\})", css, re.S):
        subset, block = match.group(1), match.group(2)
        if subset.lower() not in {"latin"}:
            continue
        body = FACE_BLOCK.search(block)
        if not body:
            continue
        text = body.group(1)
        family = re.search(r"font-family:\s*'([^']+)'", text)
        weight = re.search(r"font-weight:\s*(\d+)", text)
        style = re.search(r"font-style:\s*(\w+)", text)
        src = re.search(r"url\((https://[^)]+\.woff2)\)", text)
        if family and weight and src:
            faces.append({
                "family": family.group(1),
                "weight": int(weight.group(1)),
                "style": style.group(1) if style else "normal",
                "url": src.group(1),
            })
    return faces


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Download the brand fonts locally.")
    parser.add_argument("--force", action="store_true", help="Re-download files that exist")
    args = parser.parse_args(argv)

    try:
        brand = load_brand()
    except ConfigError as exc:
        print(f"CONFIG ERROR: {exc}", file=sys.stderr)
        return 2

    FONTS_DIR.mkdir(parents=True, exist_ok=True)

    families = []
    for role, spec in brand.get("fonts", {}).items():
        family = spec.get("family")
        if family and family not in [f["family"] for f in families]:
            families.append({"family": family, "license": spec.get("license", "unknown"), "roles": [role]})
        elif family:
            for entry in families:
                if entry["family"] == family:
                    entry["roles"].append(role)

    print()
    print("BRAND FONTS")
    print("=" * 70)
    for entry in families:
        print(f"  {entry['family']:<14} {entry['license']:<10} used for {', '.join(entry['roles'])}")
    print()

    written: list[Path] = []
    css_rules: list[str] = []
    problems: list[str] = []

    for entry in families:
        family = entry["family"]
        try:
            css = google_css(family, list(WANTED_WEIGHTS))
        except urllib.error.URLError as exc:
            problems.append(f"{family}: could not reach Google Fonts ({exc})")
            continue

        faces = parse_latin_faces(css)
        if not faces:
            problems.append(f"{family}: no Latin faces found. Is the family name spelled correctly?")
            continue

        print(f"  {family}")
        for face in faces:
            stem = slugify(family)
            filename = f"{stem}-{face['weight']}.woff2"
            target = FONTS_DIR / filename
            if target.exists() and not args.force:
                print(f"    {face['weight']:<4} {filename} exists")
            else:
                try:
                    target.write_bytes(fetch(face["url"], binary=True))
                except urllib.error.URLError as exc:
                    problems.append(f"{family} {face['weight']}: download failed ({exc})")
                    continue
                print(f"    {face['weight']:<4} {filename}  {target.stat().st_size // 1024} KB")
                written.append(target)

            css_rules.append(
                "@font-face {\n"
                f"  font-family: '{face['family']}';\n"
                f"  font-style: {face['style']};\n"
                f"  font-weight: {face['weight']};\n"
                "  font-display: block;\n"
                f"  src: url('fonts/{filename}') format('woff2');\n"
                "}"
            )
        print()

    css_path = FONTS_DIR / "fonts.css"
    header = (
        "/* Generated by tools/scripts/fetch_fonts.py. Do not edit by hand.\n"
        "   Paths are relative to a build folder, where build_product.py copies the fonts. */\n\n"
    )
    css_path.write_text(header + "\n\n".join(css_rules) + "\n", encoding="utf-8")
    print(f"  wrote {css_path.relative_to(WORKSPACE_ROOT)}  ({len(css_rules)} faces)")

    if problems:
        print()
        print("  PROBLEMS")
        for problem in problems:
            print(f"    {problem}")
        return 1

    print()
    print("  Next: build_product.py copies these into build/[slug]/fonts/ automatically,")
    print("  and brand.css picks them up. Nothing else to do.")
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
