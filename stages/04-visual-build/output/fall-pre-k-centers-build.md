# Build Record: Fall Pre-K Centers

```yaml
slug: fall-pre-k-centers
built: 2026-10-10
spec: ../../02-product-spec/output/fall-pre-k-centers-spec.md
content: ../../03-content-build/output/fall-pre-k-centers-content.md
status: built, awaiting stage 05 listing work
```

## What Was Built

| Artifact | Location | Detail |
|----------|----------|--------|
| A4 PDF | `products/fall-pre-k-centers/fall-pre-k-centers-a4.pdf` | 12 pages, 3.64 MB |
| US Letter PDF | `products/fall-pre-k-centers/fall-pre-k-centers-letter.pdf` | 12 pages, 3.65 MB |
| Thumbnail 1 | `products/fall-pre-k-centers/fall-pre-k-centers-cover.png` | 1200 x 1200 px |
| Thumbnail 2 | `products/fall-pre-k-centers/fall-pre-k-centers-thumb2.png` | 1200 x 1200 px |
| Manifest | `products/fall-pre-k-centers/manifest.md` | Provenance and resolution record |
| Sources | `build/fall-pre-k-centers/pages.html`, `page.css` | The editable layout |

Both page sizes come from one HTML template, so they cannot drift apart. Page counts match
at 12 and 12, which the build checks automatically.

## Software And Settings

| Item | Value |
|------|-------|
| Renderer | Chromium via Playwright `page.pdf()` |
| Page size | A4 at 210mm x 297mm. Letter at 8.5in x 11in. Explicit dimensions, not a format name. |
| Margins | 12 mm, from `brand.page.margin_mm` |
| Media | `print`, with `print_background` enabled |
| Fonts | Embedded, loaded from `tools/fonts/` via generated `brand.css` |
| Images | PNG, 8-bit greyscale, cropped and background-cleaned |
| Image generation | `gemini-nano-banana-2.1` on Vertex AI, service account auth, `location: global` |

## Checks That Ran And Passed

| Check | Result |
|-------|--------|
| Both page sizes produced | Pass, 12 pages each |
| Page counts match between sizes | Pass |
| PDF geometry measured against true A4 and Letter | Pass. Letter exact, A4 about 0.23 mm wide, documented as harmless. |
| Every image at 300 DPI or better at placed size | Pass. Lowest is the acorn at 325 DPI. |
| Thumbnails within TPT limits of 750 px and 4 MB | Pass, 1200 px and 0.21 MB |
| Fonts actually resolve rather than falling back | Pass. Verified in the rendered pages, not just in the CSS. |

## Problems Hit And How They Were Resolved

| Problem | Resolution |
|---------|-----------|
| Fonts named in CSS but never provided, so Chromium silently substituted system fonts | Built `tools/scripts/fetch_fonts.py`. 16 OFL faces downloaded and copied next to each build. |
| Generated art occupied only about half its canvas, so stated widths would have placed undersized art | Built `tools/scripts/prepare_assets.py`. Crops to ink, snaps near-white to pure white, converts to greyscale. 18 MB to 1.9 MB. |
| Six of eleven assets failed with `429 RESOURCE_EXHAUSTED` | Added exponential backoff with jitter to `lib/generate.py`. Re-ran with `--skip-existing` and it finished unattended. |
| Cover art overflowed onto a blank second page | Two causes: a print rule setting sheet height to `auto`, and `1fr` grid tracks refusing to shrink below content. Fixed with a definite viewport height and `minmax(0, 1fr)`. |
| A maple leaf was needed and had not been generated in the first batch | Added it. One extra asset, about five cents. |
| Basket letters sat on the basket rim and were illegible against the weave | Repositioned onto the basket face with a white circular knockout behind the letter. |

## Unresolved

1. **The copyright year is hardcoded** in `pages.html` rather than derived from
   `brand.json`. Rebuilding in a later year would ship a stale year. Needs
   `{{YEAR}}` substitution in `build_product.py`.
2. **No preview file.** TPT shows a preview, and the spec calls for one. It is a separate
   1 to 3 page PDF, so it needs its own small HTML source and a `--preview` build. Not
   blocking, but required before listing.
3. **The legal page is sparse.** Studio name and copyright, anchored to the bottom of an
   otherwise empty framed page. Aesthetic judgement, not a defect. Worth a second opinion
   from the owner.
4. **Content fidelity was transcribed by eye** from a rasterised PDF. Punctuation in two
   or three places may differ from the source. Recorded in the content document.

## Note On The Two Content Corrections

Stage 04 is a build stage and does not normally change content. Two exceptions were made,
both approved at the stage 02 and stage 03 checkpoints and both recorded in the content
document:

- Page 8: the apple group became 4 apples, because the source made the page unsolvable.
- Page 10: the cut-out pictures were reordered, because the source let a child skip the
  phonics entirely.

Everything else is the source content, rebuilt.
