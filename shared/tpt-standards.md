# TPT Platform Standards

Canonical source for platform facts. Stages 04, 05, and 06 read the sections they need.

Platform rules change without notice. Last verified: {{STANDARDS_VERIFIED_DATE}}.

## Thumbnails

A thumbnail is the small image shown in search results and on the product page. It is
not the product file and it is not the preview.

| Fact | Value |
|------|-------|
| How many per product | Up to 4 |
| Recommended dimensions | At least 750 x 750 px |
| Maximum file size | Under 4 MB each |
| How to produce them | TPT can auto-generate from the product file, or you upload your own |

Auto-generated thumbnails are fast but they pick the pages for you. For the first
thumbnail, which is the one that decides the click, upload a deliberate cover image.

Source: https://help.teacherspayteachers.com/hc/en-us/articles/360042865791

## Previews

A preview is a separate demo-length file the buyer can download before buying.

| Fact | Value |
|------|-------|
| Typical length | 1 to 3 pages, most sellers land here |
| File types accepted | .bmp, .jpeg, .jpg, .pdf, .png, .tif, .tiff |
| Free resources | No preview option. The whole file is already free. |

A preview should be long enough to prove the product is real and short enough that it is
not a substitute for buying it. Include the cover, one representative interior page, and
one page that shows the answer-key or teacher-note quality.

Source: https://help.teacherspayteachers.com/hc/en-us/articles/360059200311

## Thumbnail Versus Preview

These get confused constantly. Keep them straight:

| | Thumbnail | Preview |
|---|-----------|---------|
| Purpose | Get the click | Prove the product before purchase |
| Shown | Inline, always visible | Downloaded on request |
| Count | Up to 4 | 1 file |
| Format | Image | Image or PDF |

Source: https://help.teacherspayteachers.com/hc/en-us/articles/360042865851

## Listing Fields To Verify At Upload Time

**Status: deferred by decision.** The owner chose to focus on product creation first. These
values are only needed by stage 05 (listing) and stage 06 (upload). **Stages 01 through 04
do not depend on any of them**, so product creation proceeds normally. Everything else in
this file, including the thumbnail and preview rules above, is already verified.

Verify these in the listing editor when listing work begins. Check the value, then replace
`not yet` with the value and the date.

| Field | What to check | Verified |
|-------|---------------|----------|
| Title length | How many characters show before truncation in search results | not yet |
| Tag count | How many tags the editor accepts | not yet |
| Description length | Whether there is a cap | not yet |
| Grade level selector | Which grade values exist | not yet |
| Resource types | Which categories exist for filtering | not yet |
| File size cap on the product upload | The maximum size for the main file | not yet |
| Pricing | Minimum and maximum price for a paid resource | not yet |

A title that truncates mid-word loses the search term that would have matched, which is
why this matters when listing work starts. It does not matter while building.

## File Format Rules For This Store

These are our decisions, not platform requirements. They live here so every product
matches.

| Rule | Value |
|------|-------|
| Product file | PDF, pages in reading order. One file per page size. |
| Page size (primary) | A4, 210 x 297 mm |
| Page size (variant) | US Letter, 8.5 x 11 in |
| Resolution | Page is vector. Embedded raster images must be 300 DPI or better at placed size. |
| Clipart | PNG with transparent background, color and black-and-white |
| Cover page | First page of the PDF, and also exported as the first thumbnail |
| Answer keys | Last pages of the PDF, clearly labeled |
| Copyright notice | Final page of every paid PDF |

## Where The Real Answers Live

- Seller help center: https://help.teacherspayteachers.com
- Copyright policy: https://www.teacherspayteachers.com/Copyright-Policy
- Seller blog: https://sellerblog.teacherspayteachers.com

When a stage depends on a platform rule and this file says `not yet`, verify it at the
source and record it here rather than guessing.
