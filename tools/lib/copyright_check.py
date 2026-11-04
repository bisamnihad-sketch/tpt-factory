"""Trademark screening and asset provenance.

Two separate jobs, and it matters that they stay separate:

1. Text screening. Offline, instant, free, and limited. It finds trademarked names in
   titles, tags, and descriptions. It cannot find a lookalike drawing.
2. Image review. Sends a generated asset to a vision model and asks whether it depicts a
   recognizable protected character. This is the check that catches the expensive
   mistakes, and it costs one model call per image.

Neither is legal clearance. Together they are a screen that catches the common cases
before a listing goes live.

A note on the watchlist: it deliberately excludes brand names that are also ordinary
words a K-2 worksheet legitimately needs. Apple, Target, Amazon, Bingo, and Frozen are
all real brands and all plausible words in this store's products. A screen that flags
"apple" on a counting worksheet trains you to ignore the screen, which is worse than
having no screen at all. Those cases are the human's judgment call, not the regex's.

It also excludes platform and seller names: Teachers Pay Teachers, TPT, Canva, and Easel.
Those words appear constantly and legitimately in the store's own planning documents and
listing copy. An earlier version included them and flagged the letters "TPT" in three of
the store's own working notes, which is exactly the noise this paragraph warns about.
Implying platform endorsement is a real risk, but it is a judgment about tone in a listing
rather than a word match, so it does not belong in this list.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from .config import PRODUCTS_DIR, product_dir

DEFAULT_WATCHLIST: tuple[str, ...] = (
    # Preschool and early elementary characters, where this store's risk actually sits
    "bluey", "peppa pig", "paw patrol", "cocomelon", "baby shark", "daniel tiger",
    "curious george", "clifford", "berenstain bears", "my little pony", "thomas the tank engine",
    "sesame street", "elmo", "big bird", "cookie monster", "oscar the grouch",
    "disney", "mickey mouse", "minnie mouse", "donald duck", "goofy", "winnie the pooh",
    "elsa", "olaf", "moana", "encanto", "mirabel", "ariel", "belle", "cinderella",
    "pixar", "toy story", "buzz lightyear", "woody", "cars lightning mcqueen",
    # Older and licensed properties that turn up in clipart prompts
    "pokemon", "pikachu", "marvel", "avengers", "spider-man", "spiderman", "batman",
    "superman", "wonder woman", "justice league", "star wars", "grogu", "mandalorian",
    "harry potter", "hogwarts", "minecraft", "roblox", "among us", "fortnite",
    "sonic the hedgehog", "super mario", "nintendo", "hello kitty", "sanrio",
    "hot wheels", "transformers", "teenage mutant ninja turtles", "power rangers",
    "barbie", "lego", "dr seuss", "dr. seuss", "cat in the hat", "grinch", "lorax",
)

# Prompt phrasing that tends to produce a lookalike even when no name is used.
STYLE_IMITATION_PATTERNS: tuple[str, ...] = (
    "in the style of",
    "pixar style",
    "disney style",
    "anime style",
    "inspired by",
    "looks like",
    "same character as",
)


def scan_text(text: str, watchlist: tuple[str, ...] | list[str] = DEFAULT_WATCHLIST) -> list[dict]:
    """Find watchlist terms in a block of text. Case-insensitive, whole words only."""
    hits: list[dict] = []
    for term in watchlist:
        pattern = re.compile(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", re.IGNORECASE)
        for match in pattern.finditer(text):
            start = max(0, match.start() - 60)
            hits.append({
                "term": term,
                "index": match.start(),
                "context": re.sub(r"\s+", " ", text[start : match.end() + 60]).strip(),
            })
    return hits


def scan_style_prompts(text: str) -> list[dict]:
    """Flag prompt phrasing that invites a lookalike rendering."""
    hits: list[dict] = []
    lowered = text.lower()
    for phrase in STYLE_IMITATION_PATTERNS:
        index = lowered.find(phrase)
        if index != -1:
            hits.append({
                "term": phrase,
                "index": index,
                "context": re.sub(r"\s+", " ", text[max(0, index - 60) : index + 80]).strip(),
            })
    return hits


def scan_paths(paths: list[Path | str]) -> dict:
    """Scan text files for watchlist terms and imitation phrasing."""
    report: dict = {"files_scanned": 0, "files_with_hits": {}, "clean": True}
    for path in paths:
        target = Path(path)
        if not target.is_file():
            continue
        text = target.read_text(encoding="utf-8", errors="ignore")
        hits = scan_text(text) + scan_style_prompts(text)
        report["files_scanned"] += 1
        if hits:
            report["files_with_hits"][str(target)] = hits
            report["clean"] = False
    return report


DEFAULT_VISION_MODEL = "gemini-2.5-flash"
"""Configurable. Verify the current text and vision model ids at
https://ai.google.dev/gemini-api/docs/models before relying on this default."""

_REVIEW_PROMPT = """You are reviewing an illustration for a Teachers Pay Teachers product
aimed at grades PreK to 2. Determine whether it depicts any recognizable character,
mascot, or logo that is protected by trademark or copyright.

Be strict about the spirit of the question, not just the letter: a hand-drawn lookalike
counts as a problem, and so does an obvious imitation of a famous studio's house style.

Answer with JSON only, no prose around it:
{
  "protected_character": true or false,
  "confidence": "low" or "medium" or "high",
  "what_it_looks_like": "short description, or empty string",
  "reason": "one sentence"
}
"""


def review_image(
    image_path: Path | str,
    model: str = DEFAULT_VISION_MODEL,
    api_key: str | None = None,
) -> dict:
    """Ask a vision model whether an image resembles a protected character.

    This is a screen, not clearance. It catches the obvious cases and reduces the number
    of images a human has to inspect. It does not replace looking at the image.
    """
    import base64

    from .config import api_key as _env_api_key

    target = Path(image_path)
    key = api_key or _env_api_key()
    if not key:
        return {
            "asset": str(target),
            "skipped": True,
            "reason": "No GEMINI_API_KEY set, so the visual review could not run.",
        }

    try:
        from google import genai
    except ImportError:
        return {
            "asset": str(target),
            "skipped": True,
            "reason": "google-genai is not installed, so the visual review could not run.",
        }

    client = genai.Client(api_key=key)
    payload = base64.b64encode(target.read_bytes()).decode("utf-8")
    response = client.models.generate_content(
        model=model,
        contents=[
            _REVIEW_PROMPT,
            {"inline_data": {"mime_type": _mime_for(target), "data": payload}},
        ],
    )
    verdict = _parse_json(getattr(response, "text", "") or "")
    return {"asset": str(target), "model": model, **verdict}


def _mime_for(path: Path) -> str:
    return {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
            ".webp": "image/webp"}.get(path.suffix.lower(), "image/png")


def _parse_json(text: str) -> dict:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", cleaned).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        return {"protected_character": None, "confidence": "unknown",
                "reason": f"Could not parse a verdict. Raw reply: {text[:200]!r}"}


def is_composed_thumbnail(name: str) -> bool:
    """True for images this workspace composes rather than generates.

    Thumbnails are assembled from a rendered page by tools/lib/thumbnails.py, so their
    origin is the script, not an image model. They do not need a generation log entry,
    and asking for one produces a false alarm that trains people to ignore the check.
    """
    return name.endswith("-cover.png") or name.endswith("-thumb2.png") \
        or name.endswith("-thumb3.png") or name.endswith("-thumb4.png")


def audit_provenance(slug: str) -> dict:
    """Check that every asset in products/[slug]/ has a recorded generation entry.

    An asset with no entry is an asset whose origin cannot be proven later. That is the
    exact situation the provenance log exists to prevent.
    """
    folder = product_dir(slug)
    if not folder.is_dir():
        return {"slug": slug, "exists": False, "problems": [f"No folder at {folder}"]}

    try:
        from .generate import GenerationLog
    except ImportError:
        GenerationLog = None  # type: ignore[assignment]

    image_suffixes = {".png", ".jpg", ".jpeg", ".webp"}
    every_image = sorted(
        path.name for path in folder.iterdir()
        if path.is_file() and path.suffix.lower() in image_suffixes
    )
    composed = [name for name in every_image if is_composed_thumbnail(name)]
    assets = [name for name in every_image if not is_composed_thumbnail(name)]

    logged: set[str] = set()
    log_path = folder / "generation-log.jsonl"
    if GenerationLog is not None:
        logged = GenerationLog(slug).assets()

    problems: list[str] = []
    unlogged = [name for name in assets if name not in logged]
    if unlogged:
        problems.append(
            "Assets present but not in generation-log.jsonl, so their origin is unproven: "
            + ", ".join(unlogged)
            + ". If these were drawn in-house rather than generated, note that in manifest.md."
        )
    if not (folder / "manifest.md").is_file():
        problems.append("manifest.md is missing. Stage 04 must write one.")

    return {
        "slug": slug,
        "exists": True,
        "asset_count": len(assets),
        "logged_count": len(logged),
        "assets": assets,
        "composed": composed,
        "unlogged": unlogged,
        "problems": problems,
        "clean": not problems,
    }


def scan_products_for_watchlist(watchlist: tuple[str, ...] | list[str] = DEFAULT_WATCHLIST) -> dict:
    """Scan every manifest and generation log in products/ for watchlist terms.

    Catches a bad prompt that already made it into a shipped asset's record.
    """
    results: dict = {}
    if not PRODUCTS_DIR.is_dir():
        return results
    for folder in sorted(path for path in PRODUCTS_DIR.iterdir() if path.is_dir()):
        candidates = [
            path for path in folder.iterdir()
            if path.is_file() and path.suffix.lower() in {".md", ".jsonl", ".json", ".txt"}
        ]
        report = scan_paths(candidates)
        if not report["clean"]:
            results[folder.name] = report["files_with_hits"]
    return results
