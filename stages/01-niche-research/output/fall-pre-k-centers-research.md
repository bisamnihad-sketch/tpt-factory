# Research Brief: Fall Pre-K Centers

```yaml
date: 2026-10-10
slug: fall-pre-k-centers
opportunity-type: improve an existing product, not a new one
chosen: yes
```

## Why This Brief Is Different

Stage 01 normally searches the marketplace for a gap. It did not here, for two reasons.

First, **TPT blocks automated reading.** Its pages sit behind a bot check that returns
`403` to an agent. No search was run, and none is claimed. See the note in
`../CONTEXT.md`.

Second, none was needed. The owner supplied a product that is already published and
already selling:

- `fall_prek_final_product.pdf`, 12 pages
- Three thumbnails, all 1024 x 1024 px

The question is not whether this product should exist. It exists. The question is whether
the file being sold is good enough, and the measurements say it is not.

## Demand Evidence

The evidence for this rebuild is the product itself rather than a search result, which is
the strongest evidence available for a decision to improve something:

| Signal | Reading |
|--------|---------|
| The product is published and live | An earlier decision to sell it was already made |
| It has a designed cover, a contents page, and 9 named activities | It was built with intent, not thrown together |
| The thumbnails follow a consistent studio template | The store treats it as a flagship, not a one-off |

This is not a claim about sales volume. No sales data was supplied. The claim is narrower
and sufficient: this product is worth making better, because the cost of the rebuild is
low and the defects below affect every copy ever sold.

## Defect 1: Every Page Is 150 DPI

Measured from the delivered file:

```
page   image px      effective DPI   verdict
   1   1240x1754          150        below the 300 floor
   ...
  12   1240x1754          150        below the 300 floor
```

1240 x 1754 px is exactly A4 at 150 DPI, which is the default export from several popular
design tools. The print standard is 300 DPI. On paper, letterforms for Pre-K tracing
activities will look soft at the edges.

This matters more for this store than for most, because the primary use is a child tracing
a letter. A fuzzy letter is a worse teaching tool than a sharp one.

## Defect 2: The PDF Contains No Text

```
embedded fonts: 0
images per page: 1 on all 12 pages
```

The file is 12 flat pictures. Consequences:

- Text cannot be selected, copied, or searched.
- Nothing scales cleanly. Zooming in magnifies pixels, not letters.
- Editing a typo means re-exporting the whole page as a new image.
- Buyers who need a larger print cannot get one without quality loss.

## The Chosen Idea

**Rebuild Fall Pre-K Centers as a vector PDF at enforced 300 DPI or better.**

| Field | Value |
|-------|-------|
| Slug | `fall-pre-k-centers` |
| Product family | Printable worksheets and activities |
| Grade band | Pre-K, with Kindergarten as a stretch use |
| Page count | 12, matching the current file |
| Contents | The same 9 activities, same order, so the listing stays honest |

The rebuild keeps the content and improves the file. That is deliberate: changing the
content and the format at the same time makes it impossible to tell which change caused
any difference in how it sells.

Slug note: this product is a multi-activity set rather than a single skill, so the slug
follows the recognizable product name instead of the strict
`[theme]-[skill]-[type]-[grade]` pattern. Recorded here so it does not look like an error.

## Adjacent Opportunities, Not Chosen

Noted so they are not lost, and explicitly not part of this build:

1. **Fall Pre-K Centers, Kindergarten version.** Same activities, counting and letter work
   extended past 5. Same template, roughly 60 percent reused assets.
2. **Autumn clipart set.** The leaf, acorn, pumpkin, and scarecrow art in the anchor chart
   is consistent enough to ship as a standalone clipart set, with a line-art variant.
3. **Fall Fine Motor Bundle.** Bundle this set with a tracing or cutting set, which is the
   usual way this store's buyers raise their order value.

## Audit

| Check | Result |
|-------|--------|
| Slug validity | Pass. Lowercase, hyphenated, no spaces. Documented as an intentional deviation from the strict pattern. |
| Buyer is named | Pass. Pre-K teachers and homeschool parents of 4 and 5 year olds. |
| Reason-now is concrete | Pass. Two measured defects, both fixable, on a product that is already live. |
| Trademark safety | Pass. Seasonal nature imagery only. No branded characters. |
| Buyer language | Not applicable. No search was run, and the brief says so rather than inventing terms. |
| No duplicate | Pass. This is the same product, improved. It does not create a competing listing. |
| Demand evidence | Pass. The evidence is the live product, and the brief is explicit that no sales figures were supplied. |
