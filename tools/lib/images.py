"""Image checks and conversions.

Everything here is offline and Pillow-only. The single most useful function is
`check_placement`, which answers the question that actually matters for print: is this
image big enough for the size it is being placed at?
"""

from __future__ import annotations

import math
import shutil
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter

MM_PER_INCH = 25.4


def placed_width_inches(placed_width_mm: float) -> float:
    return placed_width_mm / MM_PER_INCH


def effective_dpi(image_path: Path | str, placed_width_mm: float) -> float:
    """The DPI of an image as it will actually appear on the page.

    A 1024 px image stretched across the full width of A4 is about 124 DPI and prints
    visibly soft, even if the file is tagged 300 DPI in its metadata. What matters is
    pixels divided by placed inches.
    """
    if placed_width_mm <= 0:
        raise ValueError("placed_width_mm must be greater than zero")
    with Image.open(image_path) as image:
        pixels_wide = image.width
    return pixels_wide / placed_width_inches(placed_width_mm)


def required_pixels(placed_width_mm: float, min_dpi: int = 300) -> int:
    """How many pixels wide a source image must be to survive this placement."""
    return math.ceil(placed_width_inches(placed_width_mm) * min_dpi)


def check_placement(
    image_path: Path | str,
    placed_width_mm: float,
    min_dpi: int = 300,
) -> dict:
    """Return a pass or fail record for one image at one placement size."""
    dpi = effective_dpi(image_path, placed_width_mm)
    return {
        "image": str(image_path),
        "placed_width_mm": placed_width_mm,
        "effective_dpi": round(dpi, 1),
        "min_dpi": min_dpi,
        "required_px": required_pixels(placed_width_mm, min_dpi),
        "ok": dpi >= min_dpi,
    }


def check_all(placements: list[tuple[Path | str, float]], min_dpi: int = 300) -> list[dict]:
    """Check a list of (image_path, placed_width_mm) pairs."""
    return [check_placement(path, width, min_dpi) for path, width in placements]


def full_page_width_mm(brand: dict, size_key: str | None = None) -> float:
    """Usable width of a page, meaning page width minus both margins.

    Use this when an image spans the content area, which is the common case for a cover
    illustration.
    """
    from .config import page_sizes, primary_size_key

    key = size_key or primary_size_key(brand)
    spec = page_sizes(brand)[key]
    return spec["width_mm"] - (2 * brand["page"]["margin_mm"])


def to_line_art(
    src: Path | str,
    dst: Path | str,
    line_color: str = "#2B2B28",
    threshold: int = 55,
) -> Path:
    """Approximate a black-and-white line-art version of a color illustration.

    This is an edge-detect approximation, honest about its limits: it finds outlines
    and drops fills, which is usually what a copier-friendly version needs, but it will
    not reconstruct detail that the color art conveyed through fill alone.

    For best results, generate the line-art version from the model with a matching
    prompt instead, and keep this as the fallback.
    """
    source = Path(src)
    target = Path(dst)
    target.parent.mkdir(parents=True, exist_ok=True)

    with Image.open(source) as image:
        rgba = image.convert("RGBA")
        original_alpha = rgba.getchannel("A")
        edges = rgba.convert("L").filter(ImageFilter.FIND_EDGES)
        ink = edges.point(lambda value: 255 if value > threshold else 0)
        # Keep only edges that fall inside the original artwork.
        mask = ImageChops.multiply(ink, original_alpha)

    red, green, blue = hex_to_rgb(line_color)
    solid = Image.new("RGBA", rgba.size, (red, green, blue, 255))
    result = Image.merge("RGBA", (solid.getchannel("R"), solid.getchannel("G"),
                                  solid.getchannel("B"), mask))
    result.save(target)
    return target


def ensure_transparent_png(src: Path | str, dst: Path | str | None = None) -> Path:
    """Re-save an image as a PNG with a transparent background.

    Fully white pixels become transparent, which is the common failure mode for artwork
    that was generated on a white canvas.
    """
    source = Path(src)
    target = Path(dst) if dst else source.with_suffix(".png")
    with Image.open(source) as image:
        rgba = image.convert("RGBA")
        pixels = rgba.get_flattened_data() if hasattr(rgba, "get_flattened_data") else rgba.getdata()
        cleaned = [
            (r, g, b, 0) if (r, g, b) == (255, 255, 255) else (r, g, b, a)
            for r, g, b, a in pixels
        ]
        rgba.putdata(cleaned)
        rgba.save(target)
    return target


def file_mb(path: Path | str) -> float:
    return Path(path).stat().st_size / (1024 * 1024)


def prepare_line_art(
    src: Path | str,
    dst: Path | str | None = None,
    white_threshold: int = 245,
    pad_px: int = 10,
    source_dir: Path | str | None = None,
) -> dict:
    """Trim a generated line-art canvas and force near-white to pure white.

    Generated line art arrives on a square canvas with a lot of empty margin. A 2048 px
    acorn image turned out to occupy only about 1068 px of width, so a layout that asked
    for a 34 mm image would have produced a 17 mm acorn. Cropping to the ink makes the
    stated width match the artwork, and it makes the effective DPI figure meaningful
    instead of flattering.

    Near-white pixels are snapped to pure white in the same pass. Values like 253 print as
    white on most printers but not all, and a faint grey box behind every clipart image is
    an ugly way to find that out.

    Output is saved as 8-bit greyscale. Line art has no colour, so this is visually
    identical and roughly a third of the file size of RGB, which matters when a dozen
    assets are embedded in one PDF.

    Returns a record of what changed. When source_dir is given, the untouched original is
    copied there first, so preprocessing is never destructive.
    """
    source = Path(src)
    target = Path(dst) if dst else source

    if source_dir:
        backup_dir = Path(source_dir)
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup = backup_dir / source.name
        if not backup.exists():
            shutil.copy2(source, backup)

    with Image.open(source) as image:
        original_size = image.size
        rgb = image.convert("RGB")

        # Snap near-white to true white.
        gray = rgb.convert("L")
        cleaned = gray.point(lambda value: 255 if value >= white_threshold else value)

        # Find the ink and crop to it, with a little breathing room.
        ink_mask = cleaned.point(lambda value: 255 if value < white_threshold else 0)
        box = ink_mask.getbbox()
        if box:
            left = max(0, box[0] - pad_px)
            top = max(0, box[1] - pad_px)
            right = min(cleaned.width, box[2] + pad_px)
            bottom = min(cleaned.height, box[3] + pad_px)
            cleaned = cleaned.crop((left, top, right, bottom))

        target.parent.mkdir(parents=True, exist_ok=True)
        cleaned.save(target, "PNG", optimize=True)

    return {
        "file": str(target),
        "original_size": original_size,
        "prepared_size": cleaned.size,
        "original_mb": round(source.stat().st_size / (1024 * 1024), 2) if source != target else None,
        "prepared_mb": round(target.stat().st_size / (1024 * 1024), 2),
        "cropped": box is not None,
    }


def hex_to_rgb(value: str) -> tuple[int, int, int]:
    """'#2F4A3C' to (47, 74, 60)."""
    text = value.lstrip("#")
    if len(text) != 6:
        raise ValueError(f"Expected a 6 digit hex color, got {value!r}")
    return tuple(int(text[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
