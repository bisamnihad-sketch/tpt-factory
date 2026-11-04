# Onboarding Questionnaire: Oak & Wonder Studio

Read this file when the user types `setup`. Ask every question below in one single
conversational pass. The user should be able to answer everything in one message.

These answers configure the factory, not a product. Once answered they are written into
the workspace permanently and never asked again.

Some answers are already filled in from the initial scaffold and are marked as
assumptions. Those questions are confirmation, not open questions.

Placeholders inside `shared/templates/` and `tools/templates/` are per-product and are NOT
resolved by setup. Leave them alone.

**Where answers go.** Two destinations, and it matters which:

| Kind of answer | Destination |
|----------------|-------------|
| Values the build code reads (colors, fonts, page sizes, clipart style) | `tools/config/brand.json` |
| Prose the agents read (identity, voice, positioning) | `brand-vault/*.md` |

Never write a brand value into both places. `brand.json` is canonical for values.

---

### Q1: Store name and URL
- Default: Oak & Wonder Studio
- Also needed: the store URL
- Fills: `brand.store_url` in `tools/config/brand.json`, and `{{STORE_URL}}` in `brand-vault/identity.md`

### Q2: Who is the seller of record?
- Needed: the name shown to buyers, and the copyright holder name
- Note: these are often the same. If so, say so once.
- Fills: `brand.seller_name` and `brand.copyright_holder` in `brand.json`, plus `{{SELLER_NAME}}` and `{{COPYRIGHT_HOLDER}}` in the markdown

### Q3: Confirm the audience
- Assumption: K-2 classroom teachers primary, homeschool parents secondary, decor and
  clipart buyers tertiary
- Needed: correct it, or confirm it
- Fills: the Audience table in `brand-vault/identity.md`

### Q4: Confirm the product families and set a price band for each
- Assumption: printable worksheets and activities, classroom decor and bulletin boards,
  clipart and graphics
- Needed: for each family, the price range actually charged
- Derive: if the user gives one general range, split it by family and confirm the split
- Fills: `{{PRICE_BAND_WORKSHEETS}}`, `{{PRICE_BAND_DECOR}}`, `{{PRICE_BAND_CLIPART}}`

### Q5: Describe the aesthetic in a few words
- Assumption: nature-inspired and woodland, inferred from the store name
- Needed: confirm or correct, then name what the aesthetic is NOT
- Example answer: "warm, muted, natural, uncluttered. Not bright primary colors, not
  cartoon, not busy."
- Fills: `{{AESTHETIC_DIRECTION}}` in `identity.md`, `{{AESTHETIC}}` in `voice-and-tone.md`

### Q6: Color palette
- Needed: for each of the five roles (primary, secondary, accent, neutral_dark,
  neutral_light), a name and a hex code
- Current defaults in `brand.json` are deep forest green, warm oak, soft moss, warm
  charcoal, and paper cream. Confirm or replace.
- Fills: the `colors` block in `tools/config/brand.json`

### Q7: Fonts
- Needed: a heading font, a body font, and a student-facing font, each with a fallback
- Also needed: confirmation that a commercial embedding license is held for each
- Current defaults are Fraunces, Nunito Sans, and Andika. All three are SIL Open Font
  License, which permits commercial embedding.
- Note: student-facing type needs a single-story `a` and an open `g`. If the user names a
  decorative face for student text, flag it and explain why it fails.
- Fills: the `fonts` block in `brand.json`

### Q8: Clipart style
- Needed: line weight, line color, fill style, shading, and level of detail
- Example answer: "medium line weight, dark warm brown lines, flat fills, no shading,
  medium detail"
- Fills: the `clipart` block in `brand.json`

### Q9: Layout and print rules
- Needed: margin in millimetres, and a maximum PDF size in megabytes
- Confirmed already: A4 is primary, US Letter is generated from the same template, and
  both ship for every product
- Defaults: 12 mm margin, 20 MB maximum
- Fills: `page.margin_mm` and `page.max_pdf_mb` in `brand.json`, plus
  `{{INK_COVERAGE_RULE}}` in `visual-system.md`

### Q10: Voice, by example
- Needed: three words that describe the voice
- Needed, and far more important: three real listings that performed well, three that did
  not, and what the difference was
- A described voice is nearly useless. An example of it is not. Push for the examples.
- Fills: `{{VOICE_WORD_1}}`, `{{VOICE_WORD_2}}`, `{{VOICE_WORD_3}}` in `voice-and-tone.md`

### Q11: What does the store refuse to do?
- Needed: the never list, beyond trademarks and licensed characters
- Example answer: "no test prep, no religious holiday content, no worksheet with more
  than 12 problems per page"
- Fills: the "What We Are Not" section in `identity.md`

### Q12: Copyright year and holder
- Derive: the year is the current year, the holder comes from Q2. Do not ask separately.
- Fills: `{{COPYRIGHT_YEAR}}` in `ip-and-licensing.md`

### Q13: Confirm the code stack
- Already decided during the build: Python, HTML and CSS for layout, Playwright for PDF
  rendering and the upload browser, Pillow for image work, and `google-genai` for image
  generation. One template renders both A4 and Letter.
- Needed: confirm the user has Python 3.10 or newer, and check off
  `tools/README.md` steps 1 through 3
- Fills: `{{IMAGE_EDITOR_STATUS}}` and `{{PDF_TOOL_STATUS}}` in `shared/ai-tooling.md`

### Q14: Verify the platform limits
- This is a task, not a question. Open the TPT listing editor and record the real values
  for title length, tag count, description cap, grade levels, resource types, upload file
  size cap, and price limits.
- Fills: the unverified rows in `shared/tpt-standards.md`, plus
  `{{STANDARDS_VERIFIED_DATE}}`

### Q15: Upload automation, and the terms of service
- What was built: `tools/scripts/tpt_upload.py`, which uses a saved browser session, never
  stores a password, never runs headless, and always stops before publishing
- What was NOT verified: TPT's Terms of Service could not be read during the build,
  because the page is behind a bot check. Automation against a marketplace account is
  exactly the kind of thing terms restrict.
- Needed: the user reads https://www.teacherspayteachers.com/Terms-of-Service and decides
  between assisted filling (`--fill`) and paste-only (`--prepare`)
- Record the decision in `shared/ai-tooling.md`

---

## After Onboarding

1. Write every answer to the file named under the question. Do not leave a resolved
   placeholder behind.
2. Open `tools/config/brand.json` and delete from `_unconfirmed` every key the user has
   now confirmed. If `_unconfirmed` ends up empty, delete the key entirely.
3. Confirm no unresolved value is left in `brand.json`. It fails loudly at build time if
   one is, which is correct behaviour, but better to catch it here.
4. Run a search across the workspace for a double opening curly brace. Every remaining
   result should be in one of five places: inside `shared/templates/` or `tools/templates/`,
   where placeholders are per-product; inside an `output/` folder; in
   `shared/conventions.md`, which documents the syntax; in `tools/lib/config.py`, which is
   the detector itself; or in this questionnaire, which names targets rather than holding
   unresolved values. Anything else is still open. Resolve it or say so.
5. Tell the user: "Setup is done. Every stage is pending. Type `new product` to start at
   stage 01, or `status` to see the pipeline."
6. Point them at `stages/01-niche-research/CONTEXT.md`.
