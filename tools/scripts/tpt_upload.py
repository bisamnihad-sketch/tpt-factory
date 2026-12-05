#!/usr/bin/env python3
"""Prepare and assist the TPT upload. A human still clicks Publish.

Read this before using the automated modes.

PLEASE READ: I could not verify TPT's current Terms of Service when this was written,
because the page sits behind a bot check that blocked automated retrieval. Automation
against a marketplace account is exactly the kind of thing a ToS restricts. Before you
run --fill or --codegen, open https://www.teacherspayteachers.com/Terms-of-Service and
read the section on automated access yourself. If it prohibits it, use --prepare only.

How this is built, and why:

* It never stores your password. It uses a persistent Chromium profile, so you log in
  once by hand in a real browser window and the session cookie persists on your machine.
* It does not run headless. You watch every action.
* It stops before publishing. Filling a form and clicking Publish are different levels of
  risk, and only one of them is worth automating.
* The field selectors live in tools/config/tpt_selectors.json, which starts empty. I do
  not know TPT's current page structure and will not guess at it. Use --codegen to record
  the real flow, then paste the selectors in.

Modes:

    --prepare      No browser. Writes the listing to a paste-ready text block and copies
                   it to the clipboard. Always safe.

    --login        Opens the browser so you can sign in once. The session is saved.

    --codegen      Opens Playwright's recorder on the TPT page so you can record the
                   upload steps and read the selectors out of the generated script.

    --fill         Opens the browser with the saved session, fills the fields it has
                   selectors for, prints what it could not fill, and waits for you.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.config import WORKSPACE_ROOT, product_dir, use_workspace_browsers  # noqa: E402

PROFILE_DIR = Path.home() / ".oak-and-wonder" / "tpt-profile"
SELECTORS_PATH = WORKSPACE_ROOT / "tools" / "config" / "tpt_selectors.json"

DEFAULT_START_URL = "https://www.teacherspayteachers.com/My-Account"


def load_listing(slug: str, explicit: str | None = None) -> dict:
    path = Path(explicit) if explicit else product_dir(slug) / "listing.json"
    if not path.is_absolute():
        path = WORKSPACE_ROOT / path
    if not path.is_file():
        raise FileNotFoundError(
            f"No listing file at {path}. Stage 05 should write products/[slug]/listing.json. "
            "See tools/templates/listing.example.json for the shape."
        )
    return json.loads(path.read_text(encoding="utf-8"))


def load_selectors() -> dict:
    if SELECTORS_PATH.is_file():
        try:
            return json.loads(SELECTORS_PATH.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


def paste_block(listing: dict) -> str:
    tags = listing.get("tags", [])
    lines = [
        "TITLE",
        listing.get("title", ""),
        "",
        "DESCRIPTION",
        listing.get("description", ""),
        "",
        "TAGS",
        ", ".join(tags) if isinstance(tags, list) else str(tags),
        "",
        f"TAG COUNT: {len(tags) if isinstance(tags, list) else '?'}",
        "",
        "PRICE",
        str(listing.get("price", "")),
        "",
        "GRADE LEVELS",
        ", ".join(listing.get("grade_levels", [])),
        "",
        "RESOURCE TYPES",
        ", ".join(listing.get("resource_types", [])),
    ]
    return "\n".join(lines)


def copy_to_clipboard(text: str) -> bool:
    if sys.platform == "darwin" and shutil.which("pbcopy"):
        subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=False)
        return True
    return False


def cmd_prepare(args: argparse.Namespace) -> int:
    listing = load_listing(args.slug, args.listing)
    block = paste_block(listing)
    if args.out:
        out_path = Path(args.out)
        out_path.write_text(block, encoding="utf-8")
        print(f"Wrote {out_path}")
    else:
        print(block)
    if copy_to_clipboard(block):
        print("\n(copied to the clipboard)")
    return 0


def _require_playwright():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print(
            "Playwright is not installed. Run:\n"
            "  python -m pip install -r tools/requirements.txt\n"
            "  python -m playwright install chromium",
            file=sys.stderr,
        )
        raise SystemExit(2)
    return sync_playwright


def cmd_login(args: argparse.Namespace) -> int:
    sync_playwright = _require_playwright()
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            str(PROFILE_DIR), headless=False, viewport={"width": 1440, "height": 900}
        )
        page = context.pages[0] if context.pages else context.new_page()
        page.goto(args.url, wait_until="domcontentloaded")
        print("Sign in to TPT in the window that just opened.")
        print("When you can see your seller dashboard, come back here and press Enter.")
        input()
        context.close()
    print(f"Session saved to {PROFILE_DIR}")
    print("The next run of --fill will reuse it, with no password stored by this script.")
    return 0


def cmd_codegen(args: argparse.Namespace) -> int:
    """Hand off to Playwright's recorder so the real selectors can be captured."""
    try:
        result = subprocess.run(
            [sys.executable, "-m", "playwright", "codegen",
             "--target", "python", "--browser", "chromium",
             "--save-storage", str(PROFILE_DIR / "state.json"), args.url],
            check=False,
        )
    except FileNotFoundError:
        print("Could not launch codegen. Install Playwright first.", file=sys.stderr)
        return 2
    if result.returncode != 0:
        print("codegen exited without recording.", file=sys.stderr)
        return result.returncode
    print(
        "\nNow copy the selectors out of the generated script into "
        f"{SELECTORS_PATH.relative_to(WORKSPACE_ROOT)}.\n"
        "Keys used by --fill: title, description, tags, price, upload_file, "
        "upload_thumbnail, upload_preview."
    )
    return 0


def cmd_fill(args: argparse.Namespace) -> int:
    sync_playwright = _require_playwright()
    listing = load_listing(args.slug, args.listing)
    selectors = load_selectors()

    if not PROFILE_DIR.exists():
        print("No saved session. Run --login first.", file=sys.stderr)
        return 2

    print(paste_block(listing))
    if copy_to_clipboard(paste_block(listing)):
        print("\n(copied to the clipboard)")

    with sync_playwright() as playwright:
        context = playwright.chromium.launch_persistent_context(
            str(PROFILE_DIR), headless=False, viewport={"width": 1440, "height": 900}
        )
        page = context.pages[0] if context.pages else context.new_page()
        page.goto(args.url, wait_until="domcontentloaded")

        if not selectors:
            print(
                f"\nNo selectors configured at {SELECTORS_PATH.relative_to(WORKSPACE_ROOT)}, "
                "so nothing will be filled automatically. Use the clipboard block above.\n"
                "To enable assisted filling, run --codegen and record the form."
            )
        else:
            filled, failed = [], []
            field_map = [
                ("title", listing.get("title", "")),
                ("description", listing.get("description", "")),
                ("tags", ", ".join(listing.get("tags", [])) if isinstance(listing.get("tags"), list) else listing.get("tags", "")),
                ("price", str(listing.get("price", ""))),
            ]
            for key, value in field_map:
                selector = selectors.get(key)
                if not selector or not value:
                    continue
                try:
                    page.fill(selector, value)
                    filled.append(key)
                except Exception as exc:  # noqa: BLE001
                    failed.append(f"{key}: {exc}")
            for key, path_key in (("upload_file", "files"), ("upload_thumbnail", "thumbnail"), ("upload_preview", "preview")):
                selector = selectors.get(key)
                if not selector:
                    continue
                target = _resolve_upload(listing, path_key, args.slug)
                if not target:
                    continue
                try:
                    page.set_input_files(selector, str(target))
                    filled.append(key)
                except Exception as exc:  # noqa: BLE001
                    failed.append(f"{key}: {exc}")

            print(f"\nFilled: {', '.join(filled) if filled else 'nothing'}")
            if failed:
                print("Could not fill:")
                for item in failed:
                    print(f"  - {item}")

        print(
            "\nReview everything in the browser window, then publish it yourself.\n"
            "This script deliberately stops here.\n"
            "Press Enter when you are finished to close the browser."
        )
        input()
        context.close()
    return 0


def _resolve_upload(listing: dict, key: str, slug: str) -> Path | None:
    folder = product_dir(slug)
    value = listing.get(key)
    if isinstance(value, dict):
        value = value.get("a4") or next(iter(value.values()), None)
    if not value:
        return None
    candidate = Path(value)
    if not candidate.is_absolute():
        candidate = folder / value
    return candidate if candidate.is_file() else None


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Prepare and assist the TPT upload.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare", action="store_true", help="Write the paste-ready block. No browser.")
    mode.add_argument("--login", action="store_true", help="Sign in once and save the session.")
    mode.add_argument("--codegen", action="store_true", help="Record the upload form to capture selectors.")
    mode.add_argument("--fill", action="store_true", help="Open the form with the saved session and fill it.")
    parser.add_argument("--slug", help="Product slug, needed for everything except --login and --codegen")
    parser.add_argument("--listing", help="Path to listing.json, defaults to products/[slug]/listing.json")
    parser.add_argument("--out", help="With --prepare, write the block to this file instead of stdout")
    parser.add_argument("--url", default=DEFAULT_START_URL, help="Page to open")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    # Find a workspace-local Chromium if setup installed one there.
    use_workspace_browsers()
    if args.prepare:
        return cmd_prepare(args)
    if args.login:
        return cmd_login(args)
    if args.codegen:
        return cmd_codegen(args)
    if not args.slug:
        print("--fill needs --slug", file=sys.stderr)
        return 2
    return cmd_fill(args)


if __name__ == "__main__":
    raise SystemExit(main())
