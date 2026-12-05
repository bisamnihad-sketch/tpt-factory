# Stage 07: Marketing

Drive traffic to a product that is already live. This stage does not create products and
does not create claims. It reuses the approved listing and points at it.

## Inputs

| Source | File/Location | Section/Scope | Why |
|--------|--------------|---------------|-----|
| QA record | `../06-publish-qa/output/[slug]-qa.md` | Live URL, product ID, upload block | The only links that are allowed to appear |
| Listing | `../05-listing-seo/output/[slug]-listing.md` | "Skills And Standards", "Explicitly Out Of Scope" | The approved claims. Do not invent new ones |
| Brand | `../../brand-vault/voice-and-tone.md` | "Voice by Stage" | Marketing register is looser than the listing |
| Brand | `../../brand-vault/visual-system.md` | "Color Palette", "Typography" | Pin and post visuals stay on brand |

## Process

1. Choose the channels that are actually worth doing for this product. Not every product
   needs every channel. State the ones being skipped and why.
2. Write the Pinterest pins: two or three options, each with a pin title, a description,
   alt text, and the image to use. Use the cover image rather than a screenshot.
3. Write three short social captions for the chosen platforms. Each should work as a
   standalone post and be readable on a phone without tapping "more".
4. Write the cross-promotion note: which existing product pairs with this one, and why a
   buyer of one would want the other.
5. Write the seasonal trigger, if there is one: when to re-post this, and what date.
6. **[Checkpoint]** Present the pins and captions. The human picks which to actually use.
7. Run the audit.
8. Write the marketing document.

## Checkpoints

| After Step | Agent Presents | Human Decides |
|------------|----------------|---------------|
| 6 | Pin options and captions | Which to use, and whether the angle matches how the product actually sells |

## Audit

| Check | Pass Condition |
|-------|----------------|
| Links resolve | Every link points at the live URL recorded in stage 06, and was opened to confirm |
| No new claims | Nothing here asserts a fact that is not in the approved listing |
| Visuals on brand | All imagery comes from the product files or the visual system, with no off-brand stock |
| Alt text present | Every image has alt text that describes it, not a keyword list |
| Phone readable | Each caption works above the fold on a phone |
| Trademark safe | No branded character, and no platform is named in a way that implies endorsement |
| No em dashes | Zero em dashes |
| Skipped channels stated | Any channel not used is named with a reason |

## Outputs

| Artifact | Location | Format |
|----------|----------|--------|
| Marketing document | `output/[slug]-marketing.md` | Markdown: channel plan, pins with alt text, social captions, cross-promotion note, seasonal re-post dates |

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
- **This stage = playbook Step 7 (`tools/ow marketing`).**
