# Naming Conventions

Canonical source for how things in this workspace are named. Every stage uses these.

## The Rules

1. `lowercase-with-hyphens` for every folder and file.
2. No spaces. No trailing spaces. No exceptions. A trailing space in a folder name
   creates paths that look identical and match differently.
3. No em dashes, no accents, no parentheses, no ampersands in file names.
4. Placeholders use double curly braces around a `SCREAMING_SNAKE_CASE` name. The syntax
   is defined once, in `conventions.md`.
5. Stage folders are zero-padded: `01-`, `02-`, up to `07-`.

## The Product Slug

Every product gets one slug at stage 02 and keeps it for life. Every file about that
product carries it. This is what makes `continue [slug]` work.

Pattern:

```
[theme]-[skill-or-topic]-[type]-[grade-band]
```

| Part | Values | Notes |
|------|--------|-------|
| theme | `woodland`, `autumn`, `neutral`, or `none` | The visual theme, not the season it sells in |
| skill-or-topic | `alphabet`, `counting-to-20`, `fine-motor` | The actual learning content, hyphenated |
| type | `tracing`, `center`, `poster`, `bundle`, `clipart` | The product form |
| grade-band | `prek`, `k`, `k-2`, `1-2` | Drop it only for clipart |

Examples:

```
woodland-alphabet-tracing-k
autumn-counting-to-20-center-prek
neutral-fine-motor-clipart
```

Do not put the year, the price, or the word `final` in a slug. A slug is permanent. The
listing title is where seasonal or marketing wording lives, and it can change any time.

## Output Artifacts

Stage outputs are named `[slug]-[artifact].md`.

| Stage | Artifact | Example |
|-------|----------|---------|
| 01 | `-research.md` | `woodland-alphabet-research.md` |
| 02 | `-spec.md` | `woodland-alphabet-tracing-k-spec.md` |
| 03 | `-content.md` | `woodland-alphabet-tracing-k-content.md` |
| 04 | `-build.md` | `woodland-alphabet-tracing-k-build.md` |
| 05 | `-listing.md` | `woodland-alphabet-tracing-k-listing.md` |
| 06 | `-qa.md` | `woodland-alphabet-tracing-k-qa.md` |
| 07 | `-marketing.md` | `woodland-alphabet-tracing-k-marketing.md` |

Stage 01 is the exception: a research brief may cover an opportunity that becomes
several products, so it is named for the opportunity, not the slug.

## Product Files

Inside `products/[slug]/`:

| File | Name |
|------|------|
| A4 buyer download | `[slug]-a4.pdf` |
| US Letter buyer download | `[slug]-letter.pdf` |
| Preview file | `[slug]-preview.pdf` |
| Individual clipart | `[slug]-[item]-[variant].png` |
| Build record | `manifest.md` |

The slug never contains a page size. One product is one slug with two PDF files, because
it is one listing. The page size lives in the file name only.

`[variant]` is `color` or `bw`. Clipart sets ship both.

## Versioning

Never name a file `final`, `final2`, `v2`, or `latest`. These names are how work gets
lost. The rules:

1. While working, overwrite in place. Use undo history, not file names.
2. When a product ships, its slug in `products/[slug]/` is the record. If it is revised
   later, add a `-rev2` suffix to the PDF and note the change in `manifest.md`.
3. If you must keep an old version, move it to `products/[slug]/_archive/` rather than
   leaving two near-identical files side by side.
