# iTPT v2 Milestone 4 — 20-build verification matrix

Date: 2026-12-28 (Africa/Casablanca / UTC+0)
Repo: `/opt/tpt/TPT` only. `v1` remains the default for live SaaS users. Not pushed to GitHub.

## Scorecard

- **20/20 passed** (`status: done`, `qa_passed: true`)
- Build time (`elapsed_s`): **median 82.4s**, **max 118.2s**
- Chromium pages checked: **530**, with **0** overflow, clipping, badge clipping, or broken-image issues
- DOM checks: **0** issues
- Canonical directions: present verbatim on all activity pages
- Answer keys: present on every keyed page; automated key-mark checks passed
- What's Included: **0** `...` / `…` truncation; legend matches v2 numbering (cover 1, What's Included 2, activities 3–14, divider 15, keys 16–25 or 16–27)
- v2 tests: **732 passed**

Pass 1 was 8/20. Pass 2, after `a06e472`, was 13/20. The remaining failures were fixed in `d91b0c1` and `ca9bd41`, then rerun.

## Builds

| ID | Grade | Subject | Store | Activity template | Time (s) | Pages | Verdict |
|---|---|---|---|---|---:|---:|---|
| m4-01 | PreK | Math | Miss Little Learners | multi-section-branded | 67.1 | 25 | done, QA pass |
| m4-02 | PreK | Literacy/Phonics | Simply Wonder Studio | classic-default | 75.2 | 25 | done, QA pass |
| m4-03 | PreK | Science | AraCraft Co | dashed-grid | 79.2 | 27 | done, QA pass |
| m4-04 | PreK | Seasonal | Miss Little Learners | multi-section-branded | 73.7 | 25 | done, QA pass |
| m4-05 | PreK | Mixed | Oak & Wonder Studio | classic-default (live CC) | 113.2 | 25 | done, QA pass |
| m4-06 | K | Math (pair 1A) | Simply Wonder Studio | classic-default | 98.1 | 27 | done, QA pass |
| m4-07 | K | Math (pair 1B) | Miss Little Learners | multi-section-branded | 82.0 | 27 | done, QA pass |
| m4-08 | K | Literacy/Phonics | AraCraft Co | dashed-grid | 93.2 | 25 | done, QA pass |
| m4-09 | K | Reading/Writing | Simply Wonder Studio | classic-default | 78.9 | 27 | done, QA pass |
| m4-10 | K | Math (repeat -2) | Oak & Wonder Studio | classic-default (live CC) | 113.0 | 27 | done, QA pass |
| m4-11 | 1st | Literacy/Phonics (pair 2A) | AraCraft Co | dashed-grid | 87.9 | 27 | done, QA pass |
| m4-12 | 1st | Literacy/Phonics (pair 2B) | Simply Wonder Studio | classic-default | 73.0 | 27 | done, QA pass |
| m4-13 | 1st | Math | Miss Little Learners | multi-section-branded | 82.8 | 27 | done, QA pass |
| m4-14 | 1st | Science | AraCraft Co | dashed-grid | 67.3 | 27 | done, QA pass |
| m4-15 | 1st | Reading | Simply Wonder Studio | classic-default | 109.2 | 27 | done, QA pass |
| m4-16 | 2nd | Math | Miss Little Learners | multi-section-branded | 118.2 | 27 | done, QA pass |
| m4-17 | 2nd | Writing | AraCraft Co | dashed-grid | 73.4 | 27 | done, QA pass |
| m4-18 | 2nd | Science | Simply Wonder Studio | classic-default | 72.3 | 27 | done, QA pass |
| m4-19 | 2nd | Seasonal | Miss Little Learners | multi-section-branded | 111.7 | 27 | done, QA pass |
| m4-20 | 2nd | Mixed | AraCraft Co | dashed-grid | 101.7 | 27 | done, QA pass |

## Fixes after pass 2

- `d91b0c1`: keep dict-shaped `sequence_123` rows instead of dropping them; keep the approved blueprint skill so marketing subject checks stay aligned with the approved plan; route classic reading pages that would drop questions or passage lines, and classic fill-in pages whose text after the blank runs off the page, to the hosted multi-section layout; stop regenerating marketing titles after a title heal; strip a generated listing subject word when it makes a mixed packet fail exclusivity; allow story-choice pills to wrap.
- `ca9bd41`: accept `question` as well as `q` on bar-graph questions so Step 1 renderability does not refuse the page.

## Cross-store uniqueness

Both pairs used the same chosen blueprint A, so activity **types** match 12/12 in the same order.

**Pair 1 — K Math, `m4-06` Simply Wonder Studio vs `m4-07` Miss Little Learners** (`farm animals addition within 10 kindergarten`)
- Activity types: 12/12 identical sequence
- Activity titles: 0/12 identical
- Pictures: 9 vs 5, overlap **4** (`duck`, `fish`, `hen`, `pumpkin`), Jaccard 0.40
- Extracted word/answer tokens: 7 vs 7, overlap **7** (comparison symbols and shape names: `<`, `=`, `>`, `circle`, `rectangle`, `square`, `triangle`), Jaccard 1.00. These are task tokens, not a separate vocabulary list.

**Pair 2 — 1st Phonics, `m4-11` AraCraft Co vs `m4-12` Simply Wonder Studio** (`long vowels phonics first grade`)
- Activity types: 12/12 identical sequence
- Activity titles: 1/12 identical (`Duck Mail: Write a Five-Part Friendly Letter`)
- Pictures: 15 vs 17, overlap **7** (`boat`, `cupcake`, `globe`, `pine_tree`, `snowman`, `toy_train`, `wave`), Jaccard 0.28
- Words: 59 vs 46, overlap **28**, Jaccard 0.36
- Overlapping words include `ai`, `ee`, `oa`, `rain`, `train`, `green`, `sleep`, `boat`, `coat`, and several blends

## Repeat slug

`m4-10` delivered `zoo-animals-counting-kindergarten-k-2`. The original `products/zoo-animals-counting-kindergarten-k` packet PDF is dated 2026-12-28 18:00:27 UTC+0, before the repeat build at 18:41:52 UTC+0. The original folder was not rewritten by the `-2` build.

## Listing titles

Most listing titles are readable and include the topic and grade. Two are not clean:
- m4-09: `Simple Sentences Reading And Writing Kindergarten Writing & Literacy |` (dangling separator, grade missing)
- m4-17: `Opinion And Narrative Writing Prompts Second Grade Writing & Literacy | 2nd` (grade cut to `2nd`)

## Readiness

The 20 builds passed every automated gate, but live SaaS users should **stay on v1**. Two listing titles are still malformed, and same-topic store pairs reuse the same activity-type sequence, with partial picture and word overlap. Do not flip the default until those are reviewed.
