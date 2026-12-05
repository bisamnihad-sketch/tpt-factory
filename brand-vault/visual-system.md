# Visual System

Canonical source for the visual **rules**. The visual **values** live in
`tools/config/brand.json`, which is the single place a hex code or font name exists.

This split is deliberate. `brand.json` is what the build code reads, and
`build_product.py` turns it into `brand.css`, which every page template links. A page
never names a color. Change one hex in `brand.json` and every product built afterward
picks it up.

Roles describe intent. Values describe what the role currently is.

## Color Roles

| Role | Intent | Where it is used |
|------|--------|------------------|
| primary | The store's signature color. Calm, natural, never loud. | Headings, cover titles, brand marks |
| secondary | Warms the palette without competing with primary. | Supporting fills, borders, dividers |
| accent | A small pop that draws the eye to one thing. | Callouts, highlights, decorative detail |
| neutral_dark | Maximum legibility for text and line art. | Body text, clipart outlines |
| neutral_light | Restful background that saves ink. | Backgrounds, panel fills |

Current values: see the `colors` block in `tools/config/brand.json`.

### Color Rules

1. No more than three palette colors plus neutrals on a single page.
2. Body text is always `neutral_dark`, never a palette color.
3. A new color is added to `brand.json` first, then used. Never the other way round.
4. `neutral_light` rather than pure white for large filled areas. Pure white next to a
   printed edge reads as a printing error.

## Typography

| Role | Intent | Size floor |
|------|--------|------------|
| heading | Sets the tone on covers and page titles. May be characterful. | 24 pt |
| body | Teacher-facing text. Quiet and highly legible. | 14 pt |
| student | Anything a child reads or traces. | 18 pt |

Current values: see the `fonts` block in `tools/config/brand.json`.

### Typography Rules

1. Student-facing text never goes below its size floor.
2. Student-facing type needs a single-story lowercase `a` and an open `g`. Decorative and
   cursive faces are disqualified for student text, however well they suit a cover. This
   is why the default student font is Andika, which was designed for beginning readers.
3. Directions addressed to the teacher use `body`. Directions addressed to a student use
   `student`.
4. Every font must carry a license permitting commercial embedding. Record the license in
   this folder before shipping anything that uses it.

## Illustration and Clipart

Style values (line weight, line color, fill, shading, detail) live in the `clipart` block
of `tools/config/brand.json`.

Rules that are not values:

1. **Every clipart set ships a black-and-white line-art version.** Teachers print in
   black and white far more often than sellers expect. A set without line art cannot be
   used for a coloring or fine-motor activity, which is where this store's buyers live.
2. Line color is `neutral_dark` rather than pure black. Pure black reads harsh against
   `neutral_light`.
3. Flat fills, no gradients. Gradients band badly on school copiers.
4. No drop shadows on clipart. Shadows are for decor products only.

## Page Layout

| Rule | Value |
|------|-------|
| Page size (primary) | A4, 210 x 297 mm |
| Page size (variant) | US Letter, 8.5 x 11 in |
| Both shipped | Yes. One product, one listing, two PDF files. |
| Orientation | Portrait, unless the product is a banner, poster, or wide chart |
| Margin | Set in `brand.json` as `page.margin_mm` |
| Page numbers | Bottom center, only on multi-page products |

A4 is the design target. Letter is generated from the same template by changing the page
size at render time, so the two files must never be edited separately. If a layout only
works at one size, the layout is wrong, not the page size.

## Print and Export

| Rule | Value |
|------|-------|
| Resolution | The page is vector, so page DPI does not apply. Every embedded raster image must be at least 300 DPI at the size it is placed. |
| Color mode | Set in `brand.json` under `page` |
| Product file format | PDF, pages in reading order, exported once per page size |
| Product file names | `[slug]-a4.pdf` and `[slug]-letter.pdf` |
| Clipart file format | PNG, transparent background |
| Fonts | Embedded in the PDF |
| File size | Set in `brand.json` as `page.max_pdf_mb` |

### Why the DPI rule is written that way

Chromium prints text as vectors, so a text-heavy worksheet has no DPI at all and stays
crisp at any zoom. Only photographs and generated clipart are raster. A 1024 px wide
image placed across the full width of A4 is about 124 DPI and prints visibly soft, even
though the file may be tagged 300.

The check is per image:

```
effective_dpi = image_pixels_wide / placed_width_inches
```

`tools/lib/images.py` computes this, and `build_product.py --placements` fails the build
below 300, reporting the number it actually got and the pixel width it needed. Generate at
2K or 4K whenever an asset will be placed large.

### A known, harmless deviation in A4

Chromium snaps the page width to whole CSS pixels. US Letter happens to divide evenly
(8.5 in = 816 px, 11 in = 1056 px), so Letter exports exactly. A4 does not divide evenly
(210 mm = 793.7 px), so the exported A4 page measures about 0.23 mm wider than true A4:
595.92 pt against a true 595.28 pt.

This does not matter, and here is why: the margin is 12 mm, so no content sits within
0.23 mm of the edge. A printer set to "fit to page" shrinks by about 0.1 percent, which is
invisible. A printer set to "actual size" centres the page and trims 0.12 mm from each
side. Neither touches anything a teacher can see.

It is written down here so that nobody spends an afternoon trying to fix it. The available
fix is to use a page width that divides evenly into CSS pixels, such as 8.27 in, which is
not A4 and would be wrong.

## Adding to This System

When a product needs a visual decision this file does not cover:

1. If it is a value, add it to `brand.json` and use it from there.
2. If it is a rule, add it here.
3. Never solve it locally inside one product, because the next product will solve it
   differently and the store stops looking like one store.
