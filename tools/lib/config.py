"""Load and validate tools/config/brand.json.

Canonical values live in brand.json. Nothing else in this codebase hardcodes a color,
a font, or a page size. That is deliberate: it is the shared-constants pattern, and it
means changing the brand palette is a one-file edit rather than a find and replace.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
from pathlib import Path

# tools/lib/config.py -> tools/lib -> tools -> workspace root
WORKSPACE_ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = WORKSPACE_ROOT / "tools" / "config" / "brand.json"
PRODUCTS_DIR = WORKSPACE_ROOT / "products"
STAGES_DIR = WORKSPACE_ROOT / "stages"
ENV_PATH = WORKSPACE_ROOT / ".env"

_env_loaded = False


class ConfigError(RuntimeError):
    """Raised when the brand config is missing, malformed, or has an unresolved value."""


def load_env(path: Path | str | None = None) -> Path | None:
    """Read KEY=value lines from the workspace .env file into the environment.

    This exists so a key can be pasted into one obvious place instead of being exported
    in every terminal. The file is gitignored and must stay that way.

    A variable already present in the real environment always wins, so exporting a key
    in your shell overrides the file rather than being silently replaced by it. Runs at
    most once per process.
    """
    global _env_loaded
    if _env_loaded:
        return None
    _env_loaded = True

    target = Path(path) if path else ENV_PATH
    if not target.is_file():
        return None

    for line in target.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, value = stripped.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and value and key not in os.environ:
            os.environ[key] = value
    return target


def api_key(name: str = "GEMINI_API_KEY") -> str | None:
    """The value of an API key, loading .env first. None when it is not set at all."""
    load_env()
    return os.environ.get(name) or None


def load_brand(path: Path | str | None = None) -> dict:
    """Read brand.json and fill in derived values."""
    config_path = Path(path) if path else CONFIG_PATH
    if not config_path.is_file():
        raise ConfigError(f"No brand config found at {config_path}")
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{config_path} is not valid JSON: {exc}") from exc

    unresolved = _find_unresolved(data)
    if unresolved:
        raise ConfigError(
            "Unresolved placeholder values in brand.json: "
            + ", ".join(sorted(unresolved))
            + ". Run `setup` or fill them in by hand."
        )

    _fill_derived(data)
    return data


def _find_unresolved(data, prefix: str = "") -> list[str]:
    """Return the dotted paths of any values still written as a double-brace placeholder."""
    found: list[str] = []
    if isinstance(data, dict):
        for key, value in data.items():
            found.extend(_find_unresolved(value, f"{prefix}.{key}" if prefix else str(key)))
    elif isinstance(data, list):
        for index, value in enumerate(data):
            found.extend(_find_unresolved(value, f"{prefix}[{index}]"))
    elif isinstance(data, str) and data.startswith("{{") and data.endswith("}}"):
        found.append(prefix)
    return found


def _fill_derived(data: dict) -> None:
    brand = data.setdefault("brand", {})
    if not brand.get("copyright_year"):
        brand["copyright_year"] = _dt.date.today().year
    if not brand.get("copyright_holder"):
        brand["copyright_holder"] = brand.get("seller_name") or brand.get("name")


# ---------------------------------------------------------------------------
# Accessors. Scripts use these rather than reaching into the dict shape.
# ---------------------------------------------------------------------------


def page_sizes(brand: dict) -> dict:
    """All configured page sizes, keyed by short name ('a4', 'letter')."""
    return brand["page"]["sizes"]


def primary_size_key(brand: dict) -> str:
    return brand["page"]["primary_size"]


def color(brand: dict, role: str) -> str:
    """Hex value for a color role, for example 'primary' or 'neutral_dark'."""
    try:
        return brand["colors"][role]["hex"]
    except KeyError as exc:
        known = ", ".join(brand["colors"])
        raise ConfigError(f"Unknown color role {role!r}. Known roles: {known}") from exc


def resolve_color(brand: dict, value: str) -> str:
    """Accept either a hex string or the name of a color role.

    brand.json stores `clipart.line_color` as the role 'neutral_dark' rather than a hex,
    so that changing the dark neutral updates the line art too.
    """
    if value.startswith("#"):
        return value
    return color(brand, value)


def font(brand: dict, role: str) -> dict:
    try:
        return brand["fonts"][role]
    except KeyError as exc:
        known = ", ".join(brand["fonts"])
        raise ConfigError(f"Unknown font role {role!r}. Known roles: {known}") from exc


def font_stack(brand: dict, role: str) -> str:
    """A CSS font-family value, for example: 'Andika', Verdana, sans-serif"""
    spec = font(brand, role)
    return f"'{spec['family']}', {spec['fallback']}"


def min_effective_dpi(brand: dict) -> int:
    return int(brand["images"]["min_effective_dpi"])


def css_variables(brand: dict) -> str:
    """Render the brand as CSS custom properties.

    Templates include this, so a page never names a hex code directly. Change
    brand.json and every product built afterward picks it up.
    """
    lines: list[str] = []
    for role, spec in brand["colors"].items():
        lines.append(f"  --color-{role.replace('_', '-')}: {spec['hex']};")
    for role in brand["fonts"]:
        lines.append(f"  --font-{role}: {font_stack(brand, role)};")
    for role in brand["fonts"]:
        lines.append(f"  --font-{role}-min: {font(brand, role)['min_pt']}pt;")
    lines.append(f"  --page-margin: {brand['page']['margin_mm']}mm;")
    sizes = page_sizes(brand)
    for key, spec in sizes.items():
        lines.append(f"  --page-{key}-width: {spec['width_mm']}mm;")
        lines.append(f"  --page-{key}-height: {spec['height_mm']}mm;")
    lines.append(f"  --page-primary: {sizes[primary_size_key(brand)]['label']};")
    return ":root {\n" + "\n".join(lines) + "\n}"


def product_dir(slug: str, create: bool = False) -> Path:
    """products/[slug]/"""
    path = PRODUCTS_DIR / slug
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def display(path: Path | str) -> str:
    """A path shown relative to the workspace when it is inside it, otherwise as given.

    Used for report output so that a build writing to an unusual --out-dir still prints
    something useful instead of raising.
    """
    resolved = Path(path).resolve()
    try:
        return str(resolved.relative_to(WORKSPACE_ROOT))
    except ValueError:
        return str(path)


def use_workspace_browsers() -> str | None:
    """Point Playwright at a workspace-local Chromium install when one is present.

    `tools/setup.sh` installs Chromium into Playwright's shared cache by default, at
    ~/Library/Caches/ms-playwright. On a machine where that location is not writable, or
    when the project is kept deliberately self-contained, the browser may live inside
    .venv/ms-playwright instead. This makes the scripts find it without requiring an
    environment variable to be set in every terminal.

    Its own environment variable, if already set, always wins.
    """
    local = WORKSPACE_ROOT / ".venv" / "ms-playwright"
    if local.is_dir():
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(local))
        return os.environ["PLAYWRIGHT_BROWSERS_PATH"]
    return os.environ.get("PLAYWRIGHT_BROWSERS_PATH")


def stage_output(stage: str) -> Path:
    """stages/04-visual-build/output/ and friends."""
    return STAGES_DIR / stage / "output"


def find_stage_artifact(stage: str, slug: str, artifact: str) -> Path:
    """Locate stages/0N-.../output/[slug]-[artifact].md, falling back to a glob."""
    exact = stage_output(stage) / f"{slug}-{artifact}.md"
    if exact.is_file():
        return exact
    matches = sorted(stage_output(stage).glob(f"*{artifact}.md"))
    if not matches:
        raise ConfigError(
            f"No '{artifact}' artifact for {slug!r} in stages/{stage}/output/. "
            "Run the earlier stages first."
        )
    return matches[-1]
