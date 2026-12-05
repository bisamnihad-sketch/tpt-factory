#!/usr/bin/env python3
"""Prove the build system works, end to end, in one command.

Usage, from the workspace root:

    tools/py tools/scripts/verify_system.py

    # also generate one real image, which costs about $0.034
    tools/py tools/scripts/verify_system.py --live

Everything except --live is free and offline. Nothing outside a temporary folder inside
the workspace is written, and that folder is removed at the end.

The point of this script is to give a definite yes or no. A check that cannot be verified
reports SKIP with the reason, never PASS.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.config import (  # noqa: E402
    ENV_PATH,
    WORKSPACE_ROOT,
    ConfigError,
    css_variables,
    load_brand,
    page_sizes,
)

VERIFY_DIR = WORKSPACE_ROOT / ".verify-system"

TEST_HTML = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Verification</title>
<link rel="stylesheet" href="brand.css"><link rel="stylesheet" href="page.css"></head>
<body>
<section class="page cover">
  <p class="eyebrow">Oak &amp; Wonder Studio</p>
  <h1 class="cover-title">System Check</h1>
  <p class="cover-sub">Preview and answer key below</p>
</section>
<section class="page">
  <header class="page-head"><h2 class="page-title">Trace the Letters</h2>
  <p class="name-line">Name <span class="rule"></span></p></header>
  <p class="direction">Trace each letter. Say the sound as you trace.</p>
  <div class="grid" data-columns="2">
    <div class="item"><span class="trace-letter">Aa</span><span class="trace-rule"></span></div>
    <div class="item"><span class="trace-letter">Bb</span><span class="trace-rule"></span></div>
  </div>
</section>
<section class="page">
  <h2 class="page-title">Answer Key</h2>
  <ol class="answers"><li>a</li><li>b</li></ol>
</section>
</body></html>
"""


class Report:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str, str]] = []

    def add(self, name: str, status: str, detail: str = "", fix: str = "") -> None:
        self.rows.append((name, status, detail, fix))

    @property
    def failed(self) -> list[tuple[str, str, str, str]]:
        return [row for row in self.rows if row[1] == "FAIL"]

    def render(self) -> None:
        print()
        print("SYSTEM VERIFICATION")
        print("=" * 74)
        for name, status, detail, _fix in self.rows:
            mark = {"PASS": "pass", "FAIL": "FAIL", "SKIP": "skip"}[status]
            print(f"  [{mark}] {name:<34} {detail}")
        print()
        if self.failed:
            print("WHAT TO DO")
            print("-" * 74)
            for name, _status, _detail, fix in self.failed:
                print(f"  {name}:")
                print(f"    {fix}")
            print()
        passed = sum(1 for row in self.rows if row[1] == "PASS")
        skipped = sum(1 for row in self.rows if row[1] == "SKIP")
        print(f"  {passed} passed, {len(self.failed)} failed, {skipped} skipped")
        print()


def check_structure(report: Report) -> None:
    required = [
        "CLAUDE.md", "CONTEXT.md", "brand-vault", "shared", "setup",
        "stages", "tools", "products", "build",
    ]
    missing = [name for name in required if not (WORKSPACE_ROOT / name).exists()]
    if missing:
        report.add("Workspace structure", "FAIL", f"missing {missing}",
                   "The workspace is incomplete. Re-scaffold it.")
    else:
        stages = sorted(p.name for p in (WORKSPACE_ROOT / "stages").iterdir() if p.is_dir())
        report.add("Workspace structure", "PASS", f"{len(stages)} stages, all folders present")


def check_dependencies(report: Report) -> None:
    needed = {"PIL": "Pillow", "playwright": "playwright", "pypdfium2": "pypdfium2",
              "pypdf": "pypdf", "google.genai": "google-genai"}
    missing = []
    for module, package in needed.items():
        try:
            __import__(module)
        except ImportError:
            missing.append(package)
    if missing:
        report.add("Python dependencies", "FAIL", f"missing {', '.join(missing)}",
                   "Run:  bash tools/setup.sh")
    else:
        report.add("Python dependencies", "PASS", "all 5 packages import")


def check_brand(report: Report) -> dict | None:
    try:
        brand = load_brand()
    except ConfigError as exc:
        report.add("Brand config", "FAIL", "will not load",
                   f"{exc}\n    Run `setup`, or fix tools/config/brand.json by hand.")
        return None

    unconfirmed = brand.get("_unconfirmed", [])
    note = f"{len(brand['colors'])} colors, {len(brand['fonts'])} fonts"
    if unconfirmed:
        report.add("Brand config", "PASS", note + f"  ({len(unconfirmed)} unconfirmed, run setup)")
    else:
        report.add("Brand config", "PASS", note + "  (all confirmed)")

    sizes = ", ".join(spec["label"] for spec in page_sizes(brand).values())
    report.add("Page sizes configured", "PASS", sizes)
    return brand


def check_brand_css(report: Report, brand: dict) -> None:
    css = css_variables(brand)
    missing = [
        token for token in ("--color-primary", "--font-student", "--page-margin")
        if token not in css
    ]
    if missing:
        report.add("Brand CSS generation", "FAIL", f"missing {missing}",
                   "tools/lib/config.py css_variables is not producing expected tokens.")
    else:
        report.add("Brand CSS generation", "PASS", f"{css.count(':')} variables emitted")


def check_render(report: Report, brand: dict) -> Path | None:
    VERIFY_DIR.mkdir(parents=True, exist_ok=True)
    (VERIFY_DIR / "page.html").write_text(TEST_HTML, encoding="utf-8")
    shutil.copy(WORKSPACE_ROOT / "tools" / "templates" / "page.css", VERIFY_DIR / "page.css")
    (VERIFY_DIR / "brand.css").write_text(css_variables(brand) + "\n", encoding="utf-8")

    try:
        from lib.render import render_pdf
    except ImportError as exc:
        report.add("PDF rendering", "SKIP", f"cannot import render: {exc}", "Run: bash tools/setup.sh")
        return None

    expected = {"a4": (595.276, 841.890), "letter": (612.0, 792.0)}
    rendered: dict[str, Path] = {}
    for key, spec in page_sizes(brand).items():
        target = VERIFY_DIR / f"check-{spec['suffix']}.pdf"
        try:
            render_pdf(VERIFY_DIR / "page.html", target, key, brand=brand)
            rendered[key] = target
        except Exception as exc:  # noqa: BLE001
            report.add(f"PDF rendering ({spec['label']})", "FAIL", type(exc).__name__,
                       f"{exc}\n    Chromium may not be installed. Run: bash tools/setup.sh")
            return None

    try:
        from pypdf import PdfReader
    except ImportError:
        report.add("PDF rendering", "SKIP", "rendered, but pypdf missing to verify", "")
        return rendered.get(brand["page"]["primary_size"])

    problems = []
    for key, path in rendered.items():
        reader = PdfReader(str(path))
        box = reader.pages[0].mediabox
        width, height = float(box.width), float(box.height)
        want_w, want_h = expected[key]
        off_w = abs(width - want_w) * 25.4 / 72
        off_h = abs(height - want_h) * 25.4 / 72
        spec = page_sizes(brand)[key]
        # A4 lands about 0.23 mm wide because Chromium snaps to whole CSS pixels.
        if off_w > 0.4 or off_h > 0.4 or len(reader.pages) != 3:
            problems.append(
                f"{spec['label']} is {width:.2f}x{height:.2f} pt with {len(reader.pages)} pages"
            )

    if problems:
        report.add("PDF geometry", "FAIL", "; ".join(problems),
                   "Page size or page breaking is wrong. Check that no CSS sets @page size.")
    else:
        labels = " and ".join(spec["label"] for spec in page_sizes(brand).values())
        report.add("PDF geometry", "PASS", f"{labels}, 3 pages each, both from one template")

    return rendered.get(brand["page"]["primary_size"])


def check_thumbnails(report: Report, pdf_path: Path | None) -> None:
    if not pdf_path:
        report.add("Thumbnail composition", "SKIP", "no rendered PDF to work from", "")
        return
    try:
        from lib.thumbnails import check_thumbnail, compose_cover, render_pdf_page
    except ImportError as exc:
        report.add("Thumbnail composition", "SKIP", f"cannot import: {exc}", "")
        return
    try:
        page = render_pdf_page(pdf_path, 0, scale=2.0)
        out = compose_cover(page, VERIFY_DIR / "cover.png", canvas_px=1200)
        record = check_thumbnail(out)
    except Exception as exc:  # noqa: BLE001
        report.add("Thumbnail composition", "FAIL", type(exc).__name__,
                   f"{exc}\n    Pillow or pypdfium2 problem. Run: bash tools/setup.sh")
        return

    if record["ok"]:
        w, h = record["size_px"]
        report.add("Thumbnail composition", "PASS", f"{w}x{h} px, {record['mb']} MB, within TPT limits")
    else:
        report.add("Thumbnail composition", "FAIL", "; ".join(record["problems"]),
                   "A thumbnail came out below 750 px or above 4 MB.")


def check_copyright_screen(report: Report) -> None:
    try:
        from lib.copyright_check import scan_text
    except ImportError as exc:
        report.add("Copyright screen", "SKIP", f"cannot import: {exc}", "")
        return

    bad = {hit["term"] for hit in scan_text("Bluey and Peppa Pig Alphabet Tracing")}
    good = scan_text("Apple Counting Worksheet for PreK | Fall Math Center")

    if "bluey" in bad and not good:
        report.add("Copyright screen", "PASS", "catches protected names, ignores plain words")
    else:
        report.add("Copyright screen", "FAIL",
                   f"caught={sorted(bad)} false_positive={bool(good)}",
                   "The watchlist logic changed behaviour. Check lib/copyright_check.py.")


def check_image_auth(report: Report, brand: dict, live: bool) -> None:
    from lib.generate import _build_client, resolve_backend

    backend = resolve_backend(brand)
    try:
        _client, model, backend_used = _build_client(brand, None, backend)
    except Exception as exc:  # noqa: BLE001
        report.add("Image generation auth", "FAIL", f"{backend} backend",
                   f"{exc}\n    Run `tools/py tools/scripts/check_api.py` for detail.")
        return

    report.add("Image generation auth", "PASS", f"{backend_used} backend, model {model}")

    if not live:
        report.add("Image generation (live)", "SKIP",
                   "not requested", "Add --live to generate one real image, about $0.034.")
        return

    from lib.generate import GenerationError, generate_image

    target = VERIFY_DIR / "live.png"
    try:
        generate_image(
            "A simple flat illustration of a single oak leaf, warm muted colors, "
            "plain white background",
            target, image_size="1K", aspect_ratio="1:1",
        )
    except GenerationError as exc:
        report.add("Image generation (live)", "FAIL", "generation failed",
                   str(exc).replace("\n", "\n    "))
        return

    from PIL import Image

    with Image.open(target) as image:
        width, height = image.size
        fmt = image.format
    report.add("Image generation (live)", "PASS",
               f"{fmt} {width}x{height}, {target.stat().st_size // 1024} KB")


def check_secrets(report: Report) -> None:
    gitignore = WORKSPACE_ROOT / ".gitignore"
    if not gitignore.is_file():
        report.add("Secrets ignored", "FAIL", "no .gitignore",
                   "Create a .gitignore covering .env and service account JSON files.")
        return
    text = gitignore.read_text(encoding="utf-8")
    needed = {
        ".env": ".env",
        "service account keys": "service-account",
        "virtualenv": ".venv",
    }
    absent = [label for label, token in needed.items() if token not in text]
    if absent:
        report.add("Secrets ignored", "FAIL", f"not covered: {', '.join(absent)}",
                   "A credential could be committed. Add the missing patterns to .gitignore.")
    else:
        key_state = "present" if ENV_PATH.is_file() else "not created"
        report.add("Secrets ignored", "PASS", f".env, service accounts, .venv  (.env {key_state})")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify the build system end to end.")
    parser.add_argument("--live", action="store_true",
                        help="Also generate one real image, about $0.034")
    parser.add_argument("--keep", action="store_true", help="Keep the temporary folder")
    args = parser.parse_args(argv)

    report = Report()
    try:
        check_dependencies(report)
        check_structure(report)
        brand = check_brand(report)
        check_secrets(report)
        check_copyright_screen(report)
        if brand:
            check_brand_css(report, brand)
            pdf_path = check_render(report, brand)
            check_thumbnails(report, pdf_path)
            check_image_auth(report, brand, args.live)
    finally:
        report.render()
        if VERIFY_DIR.exists() and not args.keep:
            shutil.rmtree(VERIFY_DIR, ignore_errors=True)

    return 1 if report.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
