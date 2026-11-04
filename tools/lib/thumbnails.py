"""Compose TPT thumbnails from rendered pages.

TPT facts this file is built around: at least 750 x 750 px, under 4 MB each, up to 4
thumbnails per product. Source:
https://help.teacherspayteachers.com/hc/en-us/articles/360042865791

A thumbnail is not the product file and not the preview. The first thumbnail decides
whether a buyer clicks, so it is composed deliberately rather than auto-generated.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

from .config import color, load_brand
from .images import file_mb, hex_to_rgb

DEFAULT_CANVAS_PX = 1200  # comfortably above the 750 px floor, still small as a PNG


def render_pdf_page(pdf_path: Path | str, page_index: int = 0, scale: float = 3.0) -> Image.Image:
    """Rasterise one page of a PDF to a Pillow image.

    scale is relative to the PDF's own point size. 3.0 on an A4 page yields roughly
    2480 px wide, which is more than enough for a 1200 px thumbnail canvas.
    """
    try:
        import pypdfium2 as pdfium
    except ImportError as exc:
        raise RuntimeError(
            "pypdfium2 is not installed. Run: python -m pip install -r tools/requirements.txt"
        ) from exc

    document = pdfium.PdfDocument(str(pdf_path))
    try:
        page = document[page_index]
        return page.render(scale=scale).to_pil()
    finally:
        document.close()


def compose_cover(
    page_image: Image.Image,
    out_path: Path | str,
    background: str | None = None,
    canvas_px: int = DEFAULT_CANVAS_PX,
    margin_px: int = 80,
    brand: dict | None = None,
    shadow: bool = True,
) -> Path:
    """Place one page onto a square branded canvas.

    The page is centred on the store's neutral light color with a soft shadow, which
    reads better in TPT search results than a bare page against pure white.
    """
    brand = brand or load_brand()
    background = background or color(brand, "neutral_light")
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    canvas = Image.new("RGB", (canvas_px, canvas_px), hex_to_rgb(background))

    available = canvas_px - (2 * margin_px)
    width, height = page_image.size
    factor = min(available / width, available / height)
    resized = page_image.resize(
        (max(1, int(width * factor)), max(1, int(height * factor))),
        Image.LANCZOS,
    )

    x = (canvas_px - resized.width) // 2
    y = (canvas_px - resized.height) // 2

    if shadow:
        _draw_shadow(canvas, x, y, resized.size)

    if resized.mode == "RGBA":
        canvas.paste(resized, (x, y), resized)
    else:
        canvas.paste(resized, (x, y))

    canvas.save(target, "PNG", optimize=True)
    return target


def _draw_shadow(canvas: Image.Image, x: int, y: int, size: tuple[int, int], offset: int = 10) -> None:
    """A cheap soft shadow: two translucent rounded rectangles under the page."""
    width, height = size
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    for spread, alpha in ((offset + 6, 18), (offset + 3, 28), (offset, 40)):
        draw.rectangle(
            [x - 2 + spread // 2, y - 2 + spread, x + width + spread // 2, y + height + spread],
            fill=(0, 0, 0, alpha),
        )
    canvas.paste(Image.alpha_composite(canvas.convert("RGBA"), layer).convert("RGB"), (0, 0))


def compose_grid(
    page_images: list[Image.Image],
    out_path: Path | str,
    background: str | None = None,
    canvas_px: int = DEFAULT_CANVAS_PX,
    margin_px: int = 60,
    gap_px: int = 24,
    brand: dict | None = None,
) -> Path:
    """Compose two or more pages into one thumbnail.

    Use this for the second or third thumbnail, where showing the range of pages in the
    product is more persuasive than a single interior page.
    """
    if not page_images:
        raise ValueError("compose_grid needs at least one page image")

    brand = brand or load_brand()
    background = background or color(brand, "neutral_light")
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    canvas = Image.new("RGB", (canvas_px, canvas_px), hex_to_rgb(background))
    count = len(page_images)
    columns = 2 if count > 1 else 1
    rows = (count + columns - 1) // columns

    cell_w = (canvas_px - 2 * margin_px - (columns - 1) * gap_px) // columns
    cell_h = (canvas_px - 2 * margin_px - (rows - 1) * gap_px) // rows

    for index, page_image in enumerate(page_images):
        row, column = divmod(index, columns)
        factor = min(cell_w / page_image.width, cell_h / page_image.height)
        resized = page_image.resize(
            (max(1, int(page_image.width * factor)), max(1, int(page_image.height * factor))),
            Image.LANCZOS,
        )
        cell_x = margin_px + column * (cell_w + gap_px)
        cell_y = margin_px + row * (cell_h + gap_px)
        x = cell_x + (cell_w - resized.width) // 2
        y = cell_y + (cell_h - resized.height) // 2
        if resized.mode == "RGBA":
            canvas.paste(resized, (x, y), resized)
        else:
            canvas.paste(resized, (x, y))

    canvas.save(target, "PNG", optimize=True)
    return target


def check_thumbnail(path: Path | str, min_px: int = 750, max_mb: float = 4.0) -> dict:
    """Verify a thumbnail against TPT's stated limits."""
    target = Path(path)
    with Image.open(target) as image:
        width, height = image.size
    size_mb = file_mb(target)
    return {
        "file": str(target),
        "size_px": (width, height),
        "mb": round(size_mb, 2),
        "ok": min(width, height) >= min_px and size_mb < max_mb,
        "problems": [
            problem
            for problem in (
                None if min(width, height) >= min_px else f"smaller than {min_px} px",
                None if size_mb < max_mb else f"larger than {max_mb} MB",
            )
            if problem
        ],
    }
