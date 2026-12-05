# Oak & Wonder Studio

## HARD RULE (owner, 2026-11-04): live-system safety
- NEVER restart, stop or reload the tpt-control-center service (it kills running builds). Only the owner does that.
- NEVER edit tools/, control-center/, shared/, stages/, brand-vault/ or HERMES_PLAYBOOK.md during a build, or at any time without the owner's explicit approval. Code changes go through git in /opt/tpt/TPT and are committed.
- A build writes ONLY inside its own build/product folder (and its orders/ files). If a tool is broken, stop and report it in failed.json; do not patch it.


A Teachers Pay Teachers store workspace. Products are K-2 and homeschool resources in
three families: printable worksheets and activities, classroom decor and bulletin
boards, and clipart and graphics.

This is Layer 0. It is always loaded. It answers one question: where am I?

## Folder Map

```
TPT/                          (workspace root, you are here)
├── CLAUDE.md                 (you are here, always loaded)
├── AGENTS.md                 (pointer to this file for other CLI agents)
├── CONTEXT.md                (Layer 1: task routing, read on entry)
├── README.md                 (human guide, agents do not need it)
├── brand-vault/              (Layer 3: identity, visual system, voice, IP rules)
├── shared/                   (Layer 3: conventions, naming, platform standards, templates)
├── tools/                    (the code layer: renders PDFs, thumbnails, screens, uploads)
│   ├── config/brand.json     (canonical values: colors, fonts, page sizes)
│   ├── lib/                  (config, render, images, generate, thumbnails, copyright)
│   └── scripts/              (build_product, make_thumbnails, check_copyright, tpt_upload)
├── build/                    (per-product working files: page HTML, CSS, placements)
├── setup/
│   └── questionnaire.md      (one-time onboarding, run with `setup`)
├── stages/                   (the pipeline, numbered in execution order)
│   ├── 01-niche-research/    (decide what to make next)
│   ├── 02-product-spec/      (define the product before building it)
│   ├── 03-content-build/     (write the words: problems, prompts, answer keys)
│   ├── 04-visual-build/      (produce the print-ready files)
│   ├── 05-listing-seo/       (title, tags, description, thumbnails, preview)
│   ├── 06-publish-qa/        (verify everything, then upload)
│   └── 07-marketing/         (drive traffic to what is now live)
└── products/                 (finished, upload-ready product files)
```

## Triggers

| Keyword | Action |
|---------|--------|
| `setup` | Run onboarding. Read `setup/questionnaire.md`, ask every question in one pass, replace placeholders across the workspace. |
| `status` | Render pipeline completion. Scan `stages/*/output/`, list files other than `.gitkeep`. |
| `verify` | Run `tools/py tools/scripts/verify_system.py --live` and report the result. Use when something seems broken. |
| `new product` | Begin at `stages/01-niche-research/CONTEXT.md`. |
| `continue [slug]` | Find the furthest stage that already has output for `[slug]`, then resume at the next stage. |

### How `status` works

For each stage, if `output/` contains files other than `.gitkeep`, the stage is
COMPLETE and the filenames are listed. Otherwise it is PENDING. Render:

```
Pipeline Status: Oak & Wonder Studio

  [01-niche-research] --> [02-product-spec] --> [03-content-build] --> [04-visual-build]
      COMPLETE              PENDING               PENDING              PENDING
   (fall-fine-motor.md)     (empty)               (empty)              (empty)

  [05-listing-seo] --> [06-publish-qa] --> [07-marketing]
      PENDING            PENDING            PENDING
      (empty)            (empty)            (empty)
```

## Routing

| Task | Go To |
|------|-------|
| Decide what product to make next | `stages/01-niche-research/CONTEXT.md` |
| Define a product's contents, price, and scope | `stages/02-product-spec/CONTEXT.md` |
| Write worksheet text, directions, answer keys | `stages/03-content-build/CONTEXT.md` |
| Generate clipart, lay out pages, export PDFs | `stages/04-visual-build/CONTEXT.md` then `tools/CONTEXT.md` |
| Write the TPT title, tags, and description | `stages/05-listing-seo/CONTEXT.md` |
| Make product thumbnails | `tools/scripts/make_thumbnails.py` |
| Diagnose image generation | `tools/scripts/check_api.py` |
| Check the whole system works | `tools/scripts/verify_system.py` |
| Check copyright and provenance | `tools/scripts/check_copyright.py` |
| Upload workflow | `stages/06-publish-qa/CONTEXT.md` then `tools/scripts/tpt_upload.py` |
| Check a product before uploading it | `stages/06-publish-qa/CONTEXT.md` |
| Promote a live product | `stages/07-marketing/CONTEXT.md` |
| Learn the workspace rules | `shared/conventions.md` |
| Check a platform spec or a rule that changes | `shared/tpt-standards.md` |
| Check brand colors, fonts, or tone | `brand-vault/CONTEXT.md` |
| Check copyright or clipart licensing | `brand-vault/ip-and-licensing.md` |

## Laws

1. **One stage, one job.** A stage that researches does not write. A stage that writes
   does not assemble files. If a stage needs to do two things, it is two stages.
2. **Plain text is the interface.** Stages hand off through markdown files in their
   `output/` folder. Human edits there are picked up by the next stage.
3. **Layer 2 is the control point.** Each stage `CONTEXT.md` has an Inputs table. Load
   what the table says and nothing more. More context makes output worse, not better.
4. **Docs over outputs.** House style lives in `brand-vault/` and `shared/`. Never read
   an old `output/` file to learn how to do the job.
5. **One fact, one home.** If the same information appears in two files, one of them
   becomes a pointer. Search before you duplicate.
6. **`products/` is the only binary folder.** Stage 04 writes finished product files
   there. No other stage writes to it. Working files belong in `build/[slug]/`.
7. **Never overwrite an output.** New run, new `[slug]-[artifact].md` filename.
8. **Stop on placeholders.** If a file you need still contains an unresolved double-brace
   placeholder, stop and tell the user to run `setup`. Do not invent a value.

## What to Load

| Task | Load These | Do NOT Load |
|------|-----------|-------------|
| Any task | This file, then `CONTEXT.md` | Everything else |
| Any stage | That stage's `CONTEXT.md`, then only its Inputs table | Sibling stages, other `output/` folders |
| Writing or design work | The `brand-vault/` files named in the Inputs table | `brand-vault/` files not named there |
| Platform or file rules | The named section of `shared/tpt-standards.md` | The whole file, unless the table says full file |
