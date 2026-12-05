# IP and Licensing

Canonical source for copyright, trademark, clipart licensing, and AI-generated content
rules. Used by stages 02, 04, 06, and 07.

This file records the store's working rules. It is not legal advice. Where a decision
has real money or account risk attached, check the current policy on the platform itself
and, for anything genuinely unclear, ask a lawyer.

## Platform Policy Pointers

| Topic | Where the real answer lives |
|-------|-----------------------------|
| Copyright and DMCA | https://www.teacherspayteachers.com/Copyright-Policy |
| Trademark and copyright overview | https://www.teacherspayteachers.com/Trademark-Copyright |
| Seller help center | https://help.teacherspayteachers.com |

Policies change. When a stage depends on a platform rule, verify it at the link rather
than trusting a summary here.

## Never Use

1. Trademarked characters or brands. No Disney, no Bluey, no Pokemon, no sports team
   logos, no brand mascots. This includes hand-drawn lookalikes, which are the most
   common way sellers get a takedown.
2. Copyrighted text: song lyrics, passages from published books, textbook questions.
3. Other sellers' clipart, fonts, or layouts, even when reworded or recolored.
4. Photographs of real children.
5. Fonts whose license does not permit commercial embedding or redistribution.

## Clipart Sourcing

Every clipart asset that goes into a product came from exactly one of these sources.
Record which one in the product manifest during stage 04.

| Source | What is required |
|--------|------------------|
| Made in-house for Oak & Wonder Studio | Nothing beyond the manifest entry |
| Generated with an image model | The model name and date, plus the AI disclosure rule below |
| Purchased or free from another creator | The license file, the creator name, and the attribution text if the license requires it |

If a license cannot be produced on request, the asset does not ship. Delete it rather
than risk the listing.

## AI-Generated Content

Rules for this store:

1. Image models may be used for clipart, decorative elements, borders, and backgrounds.
2. Do not generate images that imitate a living artist's name or a trademarked
   character, and do not prompt with a brand name as a style.
3. Check each generated image before use: hands, letterforms, and repeated objects are
   where image models fail most visibly. A worksheet with a misspelled letter is a
   refund.
4. Disclose AI involvement where the platform or the buyer would reasonably expect it.
   Educational content that a child reads should be human-reviewed line by line.
5. Keep a record: model, date, and prompt. This lives in the product manifest.
6. Text content for student-facing material is written and verified by a human. Never
   ship generated text to a student unreviewed.

## Copyright Notice

The year and holder are not written here. They are derived at build time from
`tools/config/brand.json` (`brand.copyright_year` and `brand.copyright_holder`), which is
the single source. The notice reads:

```
Copyright (c) [year] Oak & Wonder Studio. All rights reserved.
This resource is for single classroom or single family use. Redistribution,
resale, or posting online in whole or in part is not permitted.
```

Adjust the single-use sentence per product when a license allows more, for example a
clipart product that grants commercial use to the buyer. When in doubt, the stricter
wording is the default.

## Records To Keep

| Record | Where |
|--------|-------|
| Clipart source and license per product | `products/[slug]/manifest.md` |
| AI generation log per product | `products/[slug]/manifest.md` |
| Purchased font licenses | `brand-vault/` alongside this file |

## Open Items for Setup

- Confirm the seller name shown to buyers, and whether products are listed as an
  individual or a business entity. Both feed the derived copyright line above.
