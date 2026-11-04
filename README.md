# Oak & Wonder Studio - Workspace Guide

This is the human-facing guide. Agents start at `CLAUDE.md` instead.

This workspace is built on the Interpretable Context Methodology (ICM) by Jake Van
Clief: a folder structure that acts as the architecture, with markdown files carrying
the instructions at each step. One agent reading the right files at the right moment
replaces a multi-agent framework. The original spec is at
https://github.com/RinDig/Interpretable-Context-Methodology

## The idea in one paragraph

Instead of pasting a giant prompt into a chat every time, the workspace holds the
instructions permanently. Each stage of your product pipeline is a numbered folder with
a `CONTEXT.md` that says what to read, what to do, and what to write. The stage writes
its result into its own `output/` folder. The next stage reads that file. You can open
any of those files, edit them, and the next stage picks up your edit. Nothing is hidden
in a chat log, so you can always see why something came out the way it did.

## First run

1. Open this folder in an agent that can read files (see "Which tool" below).
2. Type `setup`. Answer the questionnaire in one pass.
3. Type `status` to confirm every stage is pending.
4. Type `new product` when you are ready to make something.

`setup` fills in the placeholders in `brand-vault/`. Until you run it, the
identity and visual system files are only partly filled in. Agents are instructed to
stop rather than guess when they hit a placeholder.

## Which tool to use

| Tool | How it fits |
|------|-------------|
| DeepSeek Harness, Claude Code, Codex | Best fit. These read files directly, so the whole system works as designed. |
| ChatGPT (web or app) | Cannot read this folder on its own. Use a Project and paste the stage `CONTEXT.md` plus the input files it names. Or paste the files into the chat. Workable, but you are doing the file loading by hand. |
| Nano Banana | Image generation only. Use it inside stage 04 for clipart and decorative elements. Its output goes into `products/[slug]/`. |

Details and per-stage guidance: `shared/ai-tooling.md`.

## What happened to my old folders

The six original folders were empty and have been retired. They map to the new
structure like this:

| Old folder | New home |
|------------|----------|
| `TPT Niche Reasearch/` | `stages/01-niche-research/` |
| `TPT Product Pipeline/` | `stages/02-product-spec/` and `stages/03-content-build/` |
| `TPT Seo Listings/` | `stages/05-listing-seo/` |
| `TPT Upload /` | `stages/06-publish-qa/` |
| `TPT Marketing/` | `stages/07-marketing/` |
| `TPT Copyrights/` | `brand-vault/ip-and-licensing.md` |

Two things to note about the old names, since naming discipline is the point of this
system: `TPT Niche Reasearch` was misspelled, and `TPT Upload ` had a trailing space in
the folder name. Both would have broken path references later. The new names are
lowercase, hyphenated, and free of spaces on purpose.

## The seven stages

| Stage | Job | Writes |
|-------|-----|--------|
| 01-niche-research | Decide what to make | Research briefs |
| 02-product-spec | Define the product | Product spec |
| 03-content-build | Write the words | Content doc with answer keys |
| 04-visual-build | Produce the files | Print-ready files in `products/` |
| 05-listing-seo | Write the listing | Title, tags, description, thumbnail plan |
| 06-publish-qa | Verify and upload | QA record with live URL |
| 07-marketing | Promote it | Pin and post copy |

Stages run in order, but you can skip 07 for a product you do not plan to promote, and
you can run 01 repeatedly to build a backlog before you build anything.

## House rules worth knowing

- No em dashes anywhere in this workspace. It is a house style rule inherited from ICM.
- Folder and file names are lowercase-with-hyphens. No spaces, ever.
- Every stage `CONTEXT.md` stays under 80 lines. Reference files stay under 200.
- Empty folders that should persist get a `.gitkeep`.
