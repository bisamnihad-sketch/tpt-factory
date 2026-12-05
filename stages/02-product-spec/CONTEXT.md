# Stage 02: Product Spec

Turn a chosen idea into a contract for what the product is. Defines WHAT and WHEN. It
never defines HOW: page layout belongs to stage 04, and wording belongs to stage 03.

## Inputs

| Source | File/Location | Section/Scope | Why |
|--------|--------------|---------------|-----|
| Previous stage | `../01-niche-research/output/` | The chosen idea and its slug | What is being built |
| Brand | `../../brand-vault/identity.md` | "Audience" and "Positioning" | Who it is for and how it should feel |
| Brand | `../../brand-vault/voice-and-tone.md` | "Voice Rules" and "What the Voice Is NOT" | The description paragraph must sound like the store |
| Brand | `../../brand-vault/ip-and-licensing.md` | "Never Use" | Rules out ideas that cannot legally ship |
| Platform | `../../shared/tpt-standards.md` | "File Format Rules For This Store" | Locks the format before building starts |
| Template | `../../shared/templates/product-spec.template.md` | Full file | The required shape of the output |

## Process

1. Confirm the slug. It is permanent from here. Check it against `products/` so nothing
   collides.
2. Write "What The Buyer Gets" in one paragraph, in the store voice. If it is vague, stop
   and sharpen it. Everything downstream inherits this paragraph.
3. List every page with a one-line description. Cover first, copyright page last, answer
   keys before the copyright page.
4. State the skills and standards claimed, and check each one is actually true of the
   pages listed.
5. Write the out-of-scope list. This is what a buyer might reasonably expect and will not
   get. It becomes the "please note" line in the listing.
6. Run value validation. At least two value types must apply.
7. Set the price, with two or three comparable listings and their prices as evidence.
8. **[Checkpoint]** Present the spec. The human approves, cuts pages, or changes price.
9. Run the audit.
10. Write the spec.

## Checkpoints

| After Step | Agent Presents | Human Decides |
|------------|----------------|---------------|
| 7 | Page list, value validation table, price with comparables | Approve, cut scope, or reprice |

## Audit

| Check | Pass Condition |
|-------|----------------|
| Slug is final | Slug follows the naming convention and does not collide with an existing product |
| Buyer paragraph is specific | It names the audience, the skill, and the format without vague adjectives |
| Page list is complete | Every page is listed with a description, and the count matches the claimed count |
| Skills are honest | Every claimed skill appears on at least one listed page |
| Out-of-scope is written | At least two items, chosen because a buyer would plausibly expect them |
| Value validation passes | At least two value types apply, each with evidence |
| Price has evidence | At least two comparable listings are cited |
| No HOW | Contains no font sizes, no pixel positions, no layout instructions |

## Outputs

| Artifact | Location | Format |
|----------|----------|--------|
| Product spec | `output/[slug]-spec.md` | Markdown, following the product spec template, with a metadata header |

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
- **This stage = playbook Step 0 + 2 (inputs, activity plan, `shared/activity_log.json`).**
