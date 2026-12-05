# Stage 06: Publish QA

Verify that what is about to be uploaded is correct, complete, and legal. Then record
what went live.

An agent cannot upload to TPT. This stage prepares and verifies; the human performs the
upload. The stage is not complete until the live URL is recorded.

## Inputs

| Source | File/Location | Section/Scope | Why |
|--------|--------------|---------------|-----|
| Listing | `../05-listing-seo/output/[slug]-listing.md` | Full file | The claims to verify against the files |
| Build record | `../04-visual-build/output/[slug]-build.md` | Full file | Known deviations and unresolved items |
| Product files | `../../products/[slug]/` | Every file | The artifacts being shipped |
| Brand | `../../brand-vault/ip-and-licensing.md` | "Never Use" and "Copyright Notice" | Legal checks |
| Platform | `../../shared/tpt-standards.md` | "File Format Rules For This Store", "Thumbnails", "Previews" | Format and size checks |
| Code layer | `../../tools/CONTEXT.md` | "Folder Map" | Which script runs which check |

## Process

1. Run the automated screens first, because they catch things reading cannot:
   `python3 tools/scripts/check_copyright.py --slug [slug] --images`
   Then open every file in `products/[slug]/` yourself. Do not verify from the manifest.
   Verify from the file and report what you actually observe.
2. Re-read the listing and check each claim against the files. Correct the listing, do not
   soften the check.
3. Walk the pre-flight table below. Record each result as pass or fail with the observed
   value. "Looks fine" is not a result.
4. If anything fails, stop. Report the failure and the fix. Do not upload a product with a
   known failure.
5. Hand off to the human to upload, with the title, tags, description, and file list in
   one place for copy-paste.
6. Record the live URL, the date, and the product ID.
7. Update `products/[slug]/manifest.md` with the live URL.
8. Run the audit.

## Audit

| Check | Pass Condition |
|-------|----------------|
| PDF opens | The product PDF opens without an error in a standard reader |
| Page count | Matches the listing exactly |
| Resolution | Every embedded raster image is 300 DPI or better at placed size, computed per image |
| Both page sizes | `[slug]-a4.pdf` and `[slug]-letter.pdf` both exist, both open, both have the same page count |
| Fonts | Embedded, confirmed in the PDF properties |
| Copyright page | Present as the final page with the current year |
| Trademark scan | No branded or trademarked character anywhere in the file, checked page by page |
| Cover image | 750 x 750 px or larger, under 4 MB |
| Preview file | Within the accepted format list, one to three pages, and not the full product |
| Asset provenance | Every asset in the manifest has a recorded source, and every generated asset has a model, date, and prompt |
| Font licensing | Every font has a commercial license on file or is embedded under a license that permits it |
| Listing limits | Title and tags verified against the current platform limits with a date |
| Live URL recorded | Present in this stage's output and in the manifest |

## Outputs

| Artifact | Location | Format |
|----------|----------|--------|
| QA record | `output/[slug]-qa.md` | Markdown: pre-flight table with observed values, failures and fixes, the copy-paste upload block, live URL, product ID, date |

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
- **This stage = playbook Step 9 (`tools/ow qa`). The 'both page sizes' check above is retired: Letter only. Publishing stays with Yassine..**
