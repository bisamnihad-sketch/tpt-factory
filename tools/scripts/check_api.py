#!/usr/bin/env python3
"""Report which image generation backend is configured and whether it works.

Usage, from the workspace root:

    tools/py tools/scripts/check_api.py
    tools/py tools/scripts/check_api.py --backend vertex
    tools/py tools/scripts/check_api.py --list-models

This answers four questions in order:

1. Which backend will be used, and why.
2. Are the credentials for it present and the right kind.
3. Does authentication actually succeed.
4. Which image models the project can reach.

It never prints a key or a private key. Only metadata, and never the secret material.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lib.config import WORKSPACE_ROOT, ConfigError, api_key, load_brand  # noqa: E402
from lib.generate import (  # noqa: E402
    _gemini_model,
    _generation_config,
    _vertex_settings,
    read_service_account,
    resolve_backend,
)


def mask(value: str | None) -> str:
    if not value:
        return "not set"
    if len(value) < 12:
        return "set (too short to mask safely)"
    return f"{value[:6]}...{value[-4:]}  (length {len(value)})"


def line(label: str, value: str) -> None:
    print(f"  {label:<26} {value}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Diagnose the image generation setup.")
    parser.add_argument("--backend", choices=["auto", "gemini_api", "vertex", "xai"], default=None)
    parser.add_argument("--list-models", action="store_true", help="List models the project can reach")
    args = parser.parse_args(argv)

    try:
        brand = load_brand()
    except ConfigError as exc:
        print(f"CONFIG ERROR: {exc}", file=sys.stderr)
        return 2

    gen = _generation_config(brand)
    print()
    print("IMAGE GENERATION SETUP")
    print("=" * 66)

    print("\nCONFIGURATION")
    line("configured backend", gen.get("backend", "auto"))
    line("gemini_api model", _gemini_model(brand))

    vertex = _vertex_settings(brand)
    line("vertex model", vertex.get("model"))
    line("vertex location", vertex.get("location") or "global")
    line("vertex project", vertex.get("project") or "inferred from the JSON")
    line("credentials_path", vertex.get("credentials_path") or "not set")

    chosen = resolve_backend(brand, args.backend)
    line("WILL USE", chosen.upper())

    print("\nCREDENTIALS")
    if chosen == "vertex":
        try:
            path, project, info = read_service_account(vertex)
            line("service account file", path)
            line("file type", info.get("type"))
            line("project_id", project)
            line("client_email", info.get("client_email", "missing"))
            line("private_key_id", (info.get("private_key_id") or "missing")[:12] + "...")
            line("private_key present", "yes" if info.get("private_key") else "NO, file is incomplete")
        except Exception as exc:  # noqa: BLE001
            print(f"  PROBLEM: {exc}")
            return 2
    else:
        key = api_key()
        line("GEMINI_API_KEY", mask(key))
        if key and key.startswith("AQ."):
            print("  PROBLEM: this key starts with 'AQ.', which is a Vertex AI Express key.")
            print("           Those do not work against the Gemini API. Either create a key at")
            print("           https://aistudio.google.com/apikey (starts with 'AIza'), or set")
            print("           image_generation.backend to 'vertex' and use a service account.")
        elif not key:
            print("  PROBLEM: no key found in .env or the environment.")
            return 2

    print("\nAUTHENTICATION")
    from lib.generate import _build_client

    try:
        client, model_id, backend_used = _build_client(brand, None, chosen)
        line("client built", f"yes, backend {backend_used}, model {model_id}")
    except Exception as exc:  # noqa: BLE001
        print(f"  PROBLEM: {exc}")
        return 2

    try:
        models = list(client.models.list())
        names = sorted(getattr(m, "name", "") for m in models)
        line("models reachable", str(len(names)))
    except Exception as exc:  # noqa: BLE001
        print(f"  could not list models: {type(exc).__name__}: {str(exc)[:200]}")
        print("  Not necessarily fatal. Listing is often restricted while generation still works.")
        names = []

    if names:
        interesting = [
            n for n in names
            if any(word in n.lower() for word in ("image", "banana", "imagen"))
        ]
        print("\nIMAGE CAPABLE MODELS")
        if interesting:
            for name in interesting:
                print(f"  {name}")
            print("\n  If your configured model is not listed, set one of the above in")
            print("  tools/config/brand.json under image_generation.models.")
        else:
            print("  none found. Showing the first 15 models instead:")
            for name in names[:15]:
                print(f"  {name}")

    if args.list_models:
        print("\nALL MODELS")
        for name in names:
            print(f"  {name}")

    print()
    print("Next: confirm a real image with")
    print("  tools/py -c \"from lib.generate import generate_image; "
          "generate_image('a single acorn', '.tmp-acorn.png', image_size='1K')\"")
    print("That costs about $0.034 and takes a few seconds.")
    print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
