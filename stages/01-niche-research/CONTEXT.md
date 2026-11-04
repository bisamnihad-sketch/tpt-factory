# Stage 01: Niche Research

Decide what to make next. Produces a research brief naming one or more product
opportunities, each with a slug and a reason it should exist now.

Research does not write product content. It ends when the opportunity is defined.

## Inputs

| Source | File/Location | Section/Scope | Why |
|--------|--------------|---------------|-----|
| User | (conversation) | The season, skill, or gap being explored | The starting question |
| Brand | `../../brand-vault/identity.md` | "Audience" and "What We Sell" | Constrains ideas to what the store actually sells to |
| Naming | `../../shared/naming-conventions.md` | "The Product Slug" | Ideas must leave this stage with valid slugs |
| Prior work | `output/` | Filenames only, to avoid repeating a covered topic | Prevents duplicate research |
| Platform | `https://www.teacherspayteachers.com` | Search results, supplied by the human | Real demand signals, not guesses |

**TPT blocks automated reading.** Its pages sit behind a bot check that returns
`403` to any agent or script. A stage 01 run therefore cannot browse the marketplace on
its own. Demand evidence has to come in one of two ways:

1. **The human searches and pastes.** Open TPT, run each phrase, and paste the result
   count, the top few titles, and their prices. Fast and reliable, and it keeps a human in
   the loop on what is actually being typed.
2. **The human drives the saved browser session.** `tools/scripts/tpt_upload.py --login`
   stores a real signed-in browser profile. A person can search in that window at human
   pace while the agent reads what they choose to share. This is a person using their own
   account, not a scraper, and it should stay that way.

## Process

1. State the opportunity in one sentence: which buyer, which skill, which season or
   reason-now.
2. List the exact phrases a buyer would type into TPT search. These are the phrases to
   test, not internal or teacher-jargon descriptions.
3. Get the search results for each phrase. Ask the human to run them and paste what they
   see, rather than attempting to fetch TPT directly. See the note in Inputs. Note the
   result count, what the top sellers look like, and what price they hold.
4. Identify the gap. A gap is one of: the phrase is served by weak or off-theme results,
   a strong product exists but not in this store's aesthetic, or demand is seasonal and
   arriving.
5. Draft three to five product ideas. Each gets a slug per the naming conventions, a
   product family, a grade band, and a one-line reason it can win.
6. **[Checkpoint]** Present the ideas with their slugs and the reasoning. The human picks
   which to pursue, or asks for more.
7. Run the audit.
8. Write the brief.

## Checkpoints

| After Step | Agent Presents | Human Decides |
|------------|----------------|---------------|
| 5 | Three to five ideas, each with slug, family, grade band, and why it can win | Which ideas move forward, and which are dropped |

## Audit

| Check | Pass Condition |
|-------|----------------|
| Slug validity | Every slug follows `[theme]-[skill]-[type]-[grade-band]` and contains no spaces or capital letters |
| Buyer is named | Every idea states whether it is for a teacher, a homeschool parent, or a clipart buyer |
| Reason-now is concrete | Every idea gives a season, a trend, or a specific gap, not "it seems popular" |
| Real demand evidence | Every idea is backed by a result count or a named competing listing that the human supplied, not by an assumption |
| Trademark safety | No idea depends on a branded or trademarked character |
| Search terms are buyer language | The phrases tested are what a buyer types, not what the store calls the product internally |
| No duplicate | The idea is not already covered by a product in `products/` |

## Outputs

| Artifact | Location | Format |
|----------|----------|--------|
| Research brief | `output/[opportunity]-research.md` | Markdown with a metadata header: date, phrases tested, results, chosen ideas with slugs, reasoning |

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
- **This stage = playbook Step 1 (research, `tools/ow research`).**
