# Stage 04: Visual Build

Produce the actual thing the buyer downloads. Generate clipart, lay out pages, export the
PDF and the cover image, and write the manifest.

This is the only stage permitted to write into `products/`.

## Inputs

| Source | File/Location | Section/Scope | Why |
|--------|--------------|---------------|-----|
| Spec | `../02-product-spec/output/[slug]-spec.md` | Format and specs, contents, page list | What the file must be |
| Content | `../03-content-build/output/[slug]-content.md` | Full file | The text that goes on the pages |
| Brand | `../../brand-vault/visual-system.md` | Full file | Colors, fonts, layout, print rules |
| Brand | `../../brand-vault/ip-and-licensing.md` | "Clipart Sourcing" and "AI-Generated Content" | Every asset needs a recorded, permitted source |
| Platform | `../../shared/tpt-standards.md` | "File Format Rules For This Store" | Export targets |
| Template | `../../shared/templates/manifest.template.md` | Full file | The record this stage must produce |
| Tooling | `../../shared/ai-tooling.md` | "Nano Banana In Stage 04" | Rules for image generation |
| Code layer | `../../tools/CONTEXT.md` | "Folder Map" | Which script does which job |
| Values | `../../tools/config/brand.json` | Full file | Canonical colors, fonts, page sizes. Never restate these. |
| Page template | `../../tools/templates/page.html` and `page.css` | Full file | The starting point copied into `build/[slug]/` |

## Process

1. Build the asset list from the spec: which clipart, which decorative elements, which
   need a black-and-white variant.
2. Generate or create each asset. Record model, date, and prompt as you go. Do not try to
   reconstruct this later.
3. Check each asset for the failure modes listed in `ai-tooling.md` before using it.
   Regenerate rather than repair.
4. **[Checkpoint]** Show the finished assets and one fully laid out sample page. The human
   approves the visual direction before the remaining pages are assembled.
5. Lay out every page in `build/[slug]/pages.html` using only the CSS variables that
   `brand.css` defines. Never hardcode a color, a font, or a page size.
6. Build every page size:
   `python3 tools/scripts/build_product.py --slug [slug] --html build/[slug]/pages.html --placements build/[slug]/placements.json`
   The build fails loudly if any image is under 300 effective DPI. Do not lower the floor.
7. Make the thumbnails:
   `python3 tools/scripts/make_thumbnails.py --slug [slug] --grid 1,2,3`
8. Export the preview file if the product is paid.
9. Write the manifest into `products/[slug]/`.
10. Run the audit. Fix failures and rebuild. The audit runs against the exported files,
    not against the working document.

## Checkpoints

| After Step | Agent Presents | Human Decides |
|------------|----------------|---------------|
| 4 | Finished assets plus one complete sample page | Visual direction. Approve or redirect before full assembly |

## Audit

| Check | Pass Condition |
|-------|----------------|
| Resolution | Every embedded raster image is at least 300 DPI at the size it is placed. Computed per image, not assumed. |
| Page geometry | A4 (210 x 297 mm) and US Letter (8.5 x 11 in), both exported from the same template, correct orientation, margins within the visual system |
| Both sizes shipped | `[slug]-a4.pdf` and `[slug]-letter.pdf` both exist and both open |
| Layout is size-agnostic | Nothing breaks at either page size. A layout that only works at one size fails this check. |
| Fonts | Embedded in the PDF, or shipped alongside it with a commercial license on file |
| Palette discipline | No color appears in the product that is not in `visual-system.md`, and no page uses more than three palette colors plus neutrals |
| Text size | Student-facing text is at or above the size floor |
| Line-art variant | Every clipart asset has a black-and-white counterpart |
| Answer keys | Present, correctly ordered, and clearly labeled |
| Copyright page | Final page carries the notice from `ip-and-licensing.md` |
| Cover image | 750 x 750 px or larger, under 4 MB |
| Manifest complete | Every asset has a recorded source, and every generated asset has model, date, and prompt |
| Page count | Matches the spec |

## Outputs

| Artifact | Location | Format |
|----------|----------|--------|
| Product file, A4 | `products/[slug]/[slug]-a4.pdf` | PDF, vector, fonts embedded, images at 300 DPI effective |
| Product file, Letter | `products/[slug]/[slug]-letter.pdf` | Same content, US Letter page size |
| Preview file | `products/[slug]/[slug]-preview.pdf` | PDF, 1 to 3 pages |
| Cover image | `products/[slug]/[slug]-cover.png` | PNG, 750 x 750 px or larger |
| Clipart assets | `products/[slug]/[slug]-[item]-[variant].png` | PNG, transparent background |
| Manifest | `products/[slug]/manifest.md` | Markdown, from the manifest template |
| Build record | `output/[slug]-build.md` | Markdown: what was built, software used, export settings, anything unresolved |

---

## Hermes playbook alignment (added 2026-11-01)

`HERMES_PLAYBOOK.md` (project root) is now the source of truth for building products and
**overrides anything above that conflicts with it**. In particular:
- US Letter only (no A4 file), black and white, Andika, `© <store_name from the active brand profile>` + page number on every page.
- 20 activity pages by default; every activity page has its own answer-key page (coloring keys colored).
- All art from `gemini-nano-banana-2.1` via `tools/ow art`; nothing drawn in code.
- Marketing: teal #14878C / yellow #F8D878 / Anton / split bottom bar desk-photo style, no grid thumbnails.
- Banned: religious, alcohol, adult, weapons, LGBTQ/pride, trademarks/characters, crafts and cut-and-paste, digital-only. Never mention AI. Never invent demand numbers. Never publish.
- Tools for this stage: see the matching step in `HERMES_PLAYBOOK.md` (`tools/ow …`).
- **This stage = playbook Steps 4-6 (`tools/ow art`, `tools/ow packet`). The A4 + Letter, `build_product.py` and `make_thumbnails.py --grid` instructions above are retired..**
