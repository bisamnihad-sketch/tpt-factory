# Identity

Canonical source for who Oak & Wonder Studio is. Other files point here.

Unresolved values appear as double-brace placeholders. Run `setup` to fill them.

## One-Sentence Identity

Oak & Wonder Studio makes warm, nature-inspired K-2 and homeschool resources that make
early learning feel calm and doable for the adult teaching it.

Store URL: https://www.teacherspayteachers.com/store/oak-wonder-studio
Seller name shown to buyers: {{SELLER_NAME}}

## Audience

| Segment | Who they are | What they want |
|---------|--------------|----------------|
| Primary: K-2 classroom teachers | US elementary teachers, K through 2nd grade, often first or second year in the grade | Materials that are ready to print, visually calm, and do not need prep |
| Secondary: homeschool parents | Teaching one to three children at home, frequently across more than one level | Flexible, low-ink, reusable resources that work with mixed ages |
| Tertiary: decor and clipart buyers | Teachers and small sellers who want a matching look | Consistent illustration style and editable or layered files |

Note: the primary and secondary segments overlap heavily. A resource that works for a
K-2 classroom should not require a classroom to use.

## What We Sell

| Family | Examples | Typical buyer | Typical price band |
|--------|----------|---------------|--------------------|
| Printable worksheets and activities | Phonics, counting, fine motor, seasonal centers | Teachers and homeschool parents | {{PRICE_BAND_WORKSHEETS}} |
| Classroom decor and bulletin boards | Alphabet lines, number posters, banner sets, door decor | Teachers setting up a room | {{PRICE_BAND_DECOR}} |
| Clipart and graphics | Themed clipart sets, borders, frames | Teachers and other sellers | {{PRICE_BAND_CLIPART}} |

## Positioning

The store competes on look and feel and on being genuinely no-prep, not on volume of
pages. A buyer should be able to recognize an Oak & Wonder resource in a search result
before reading the title.

Aesthetic direction: teal and harvest gold on warm cream, with a seasonal feel. Bold
geometric headings, a single decorative script accent used sparingly, and photographic
mockup backdrops for thumbnails.

Observed from the published Fall Pre-K product, this is what that means in practice:

- A strong teal header bar with a large white bold title.
- A wheat-gold subtitle band directly beneath it carrying the secondary line.
- A warm cream content panel, often with a dashed or scalloped border, sitting on a
  photographic mockup backdrop such as a wood desk with crayons and seasonal props.
- A black banner at the bottom carrying the studio name and the page count and grade.
- A decorative script face used sparingly for a single friendly accent phrase.

The palette is teal and harvest gold on warm cream, which is a seasonal autumn look rather
than a neutral woodland one. The colors are in `tools/config/brand.json`.

## What We Are Not

- Not a test-prep store. No standardized-test drilling.
- Not a worksheet mill. Page count is not the selling point; usable pages are.
- Not a licensed-character store. No branded or trademarked characters, ever.
- Not a clipart-only store, though clipart is a real product family.

## Differentiators

1. Consistent nature-inspired visual identity across every product family.
2. Resources that work in a classroom and at a kitchen table.
3. Print-aware design: black and white first. Every activity has to work on a school
   copier and on a home printer, with color as a bonus rather than a requirement.

## Open Questions for Setup

These were assumed when the workspace was scaffolded and should be confirmed or
corrected during `setup`:

- The colors are settled. They were sampled from the published Fall Pre-K product.
- Fonts are still an inference. They were estimated from a rasterized PDF, which is not a
  reliable way to identify a typeface. Confirm them against the real design file.
- Price bands are unknown and left as placeholders.
