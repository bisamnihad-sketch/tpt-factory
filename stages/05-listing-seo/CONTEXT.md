# Stage 05: Listing SEO

Write the listing: title, tags, description, thumbnail plan, and preview plan. This is
where search traffic is won or lost.

The listing describes what actually shipped. If stage 04 delivered fewer pages than stage
02 specified, the listing says what shipped.

## Inputs

| Source | File/Location | Section/Scope | Why |
|--------|--------------|---------------|-----|
| Build record | `../04-visual-build/output/[slug]-build.md` | Full file | What actually shipped, including any deviation from the spec |
| Spec | `../02-product-spec/output/[slug]-spec.md` | "Skills And Standards", "Explicitly Out Of Scope", "Price" | What to claim and what to warn about |
| Brand | `../../brand-vault/voice-and-tone.md` | "Voice Rules", "Examples", "Voice by Stage" | How the listing reads |
| Platform | `../../shared/tpt-standards.md` | "Listing Fields To Verify At Upload Time", "Thumbnails", "Previews" | Field limits and image rules |
| Platform | `https://www.teacherspayteachers.com` | Live search for the target phrases | Confirms the phrases are the ones buyers actually use |

## Process

1. Build the keyword list. Write the phrases a buyer types, ordered by how likely they are
   to type them. Pull the top of this list from stage 01 rather than starting over.
2. Draft the title. Front-load the highest-value phrase, then grade band, then format or
   page count. Check it against the verified truncation limit before going further.
3. Draft the description. Open with the voice example pattern, then what is included, the
   skills covered, print and prep notes, the "please note" line built from the
   out-of-scope list, and the terms of use.
4. Select tags from the keyword list. Prefer specific phrases over broad single words.
   No duplicates, no singular and plural of the same word.
5. Plan the up-to-four thumbnails. Say which images, and what each one proves. The first
   is the cover.
6. Plan the preview: which one to three pages, and what each proves.
7. **[Checkpoint]** Present the title and the description opener. The human approves the
   angle before the rest is written.
8. Run the audit.
9. Write the listing document.

## Checkpoints

| After Step | Agent Presents | Human Decides |
|------------|----------------|---------------|
| 7 | Two or three title options and the description opener | Which title, and whether the positioning is right |

## Audit

| Check | Pass Condition |
|-------|----------------|
| Title front-loads | The highest-value phrase is in the first few words, not buried |
| Title survives truncation | Verified against the current limit in `tpt-standards.md`, with a date recorded |
| Claims match reality | Every number and claim matches the build record, not the spec |
| Page count agrees | The listing page count equals the page count in the shipped file |
| Out-of-scope line present | The description contains the "please note" line |
| Tags are buyer language | Every tag is a phrase a buyer would type, with no duplicates |
| Tag count within limit | Verified against the current limit, with a date recorded |
| Thumbnails planned | No more than four, first is the cover, each one has a stated purpose |
| Preview planned | One to three pages, including the cover and one representative interior page |
| Terms of use present | The copyright and use terms from `ip-and-licensing.md` appear in the description |
| No em dashes | Zero em dashes anywhere in the listing |

## Outputs

| Artifact | Location | Format |
|----------|----------|--------|
| Listing document | `output/[slug]-listing.md` | Markdown with a metadata header: title, tag list, description, thumbnail plan, preview plan, and the date each platform limit was verified |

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
- **This stage = playbook Step 8 (`tools/ow text listing`).**
