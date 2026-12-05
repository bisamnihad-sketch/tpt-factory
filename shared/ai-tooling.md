# AI Tooling

Which tool to use at which stage. Layer 3 reference, used everywhere.

## The Core Constraint

This workspace only works as designed if the agent can read files. That single fact
decides which tool fits which stage.

| Tool | Reads files | Writes files | Fit |
|------|-------------|--------------|-----|
| DeepSeek Harness | Yes | Yes | Full. This is the intended driver for the pipeline. |
| Claude Code | Yes | Yes | Full. |
| Codex | Yes | Yes | Full. |
| ChatGPT (web or app) | Only what you paste | No | Partial. You load the context by hand. |
| Nano Banana | No | No | Single-purpose image generation, used inside stage 04. |

## Using ChatGPT With This Workspace

ChatGPT cannot see the folder, so the layer system has to be done manually. The workable
pattern:

1. Create one ChatGPT Project named Oak & Wonder Studio.
2. Put `brand-vault/identity.md`, `visual-system.md`, and `voice-and-tone.md` in the
   Project instructions. These are Layer 3 and they rarely change, so this is a one-time
   paste.
3. For each task, paste the stage `CONTEXT.md` plus the specific input files its Inputs
   table names. Do not paste the whole workspace.
4. Take the output and save it into the stage's `output/` folder yourself.

Step 3 is the friction. It is the job the file-reading agents do for free, which is the
honest argument for running the pipeline in DeepSeek Harness and using ChatGPT for
thinking out loud.

## Per Stage

| Stage | Recommended | Why |
|-------|-------------|-----|
| 01-niche-research | DeepSeek Harness or Claude Code, with web search | Needs to read past research outputs and search the platform |
| 02-product-spec | Any | Mostly reasoning over a short brief. ChatGPT is fine. |
| 03-content-build | DeepSeek Harness or Claude Code | Needs the visual system and voice files loaded as constraints, and writes a long file |
| 04-visual-build | Nano Banana for images, plus a file agent for assembly | Image generation and file assembly are different jobs |
| 05-listing-seo | Any | Short output, but it must read `tpt-standards.md` sections |
| 06-publish-qa | DeepSeek Harness or Claude Code | Has to open files in `products/` and check them |
| 07-marketing | Any | Short copy, written to be skimmed |

## Nano Banana In Stage 04

Rules of use, expanded from `ip-and-licensing.md`:

1. Generate individual assets, not full pages. Compose pages in a layout tool where you
   control margins and type.
2. Ask for transparent backgrounds on anything that will sit on a colored panel.
3. Generate the color version and the line-art version from prompts that describe the
   same subject, so they actually match.
4. Check every generated asset for misspelled letters, extra fingers, and objects that
   quietly changed between the color and line versions.
5. Log model name, date, and prompt in `products/[slug]/manifest.md`.

## Tool Prerequisites

| Tool | Needed by | Status |
|------|-----------|--------|
| A PDF reader | 06-publish-qa | Assume present |
| A browser | 04-visual-build, 06-publish-qa | Chromium, installed by `tools/setup.sh` |
| Nano Banana 2.1 | 04-visual-build | Active, via Vertex or a Gemini API key |
| A PDF assembly tool | 04-visual-build | Not needed. This pipeline renders HTML to PDF directly. |
| An image editor | 04-visual-build | Not needed for layout. Useful only for retouching a generated asset by hand. |

Two of these used to be separate manual steps and no longer are. Pages are laid out in
HTML and CSS and rendered to PDF by `tools/scripts/build_product.py`, so there is no
separate design or assembly application in the loop. Text is vector, so it stays sharp at
any zoom, and the build refuses to ship an image below 300 effective DPI.

If a stage needs software that is not installed, write the setup guide into that stage's
`references/` folder, aimed at someone who has never installed it.
