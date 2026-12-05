# Stage 03: Content Build

Write the words. Student-facing problems, directions, activity steps, teacher notes, and
answer keys. This stage produces text only. It never lays out a page or exports a file.

## Inputs

| Source | File/Location | Section/Scope | Why |
|--------|--------------|---------------|-----|
| Previous stage | `../02-product-spec/output/[slug]-spec.md` | Page list, skills, contents | What to write, page by page |
| Brand | `../../brand-vault/voice-and-tone.md` | "Voice Rules", "Examples", "Voice by Stage" | How the text should read |
| Brand | `../../brand-vault/visual-system.md` | "Typography" | Student text has a size and legibility floor that constrains length |
| Brand | `../../brand-vault/ip-and-licensing.md` | "Never Use" | Rules out copyrighted text or characters |

## Process

1. Read the spec page list. Work page by page in order. Do not skip ahead.
2. For each page, write: the student-facing text, any teacher-facing direction, and a
   note about what the page must achieve.
3. Write answer keys as you go, not afterward. An answer key written later is an answer
   key with errors in it.
4. **[Checkpoint]** After the first three content pages, present them. The human approves
   the reading level, the tone, and the amount of text per page before the rest is
   written. Fixing the pattern here is cheap. Fixing it across 20 pages is not.
5. Draft the remaining pages using the approved pattern.
6. Run the audit. Fix any failure before writing output.
7. Write the content document.

## Checkpoints

| After Step | Agent Presents | Human Decides |
|------------|----------------|---------------|
| 4 | The first three completed pages | Reading level, tone, and text density. Approve the pattern or change it |

## Audit

| Check | Pass Condition |
|-------|----------------|
| Spec coverage | Every page in the spec has content, and no page exists that is not in the spec |
| Answer key accuracy | Every answer key entry was independently checked against its page |
| Reading level | Student-facing text is readable by the stated grade band, and instructions are one or two short sentences |
| Grade fit | Every activity carries `skill`, `standard` and `why_this_level`, and `tools/ow grade <build>` reports keep on every page and `label_ok: true`. Difficulty is the planner's judgement, recorded and reviewed - not a numbers table |
| Text density | No page carries more text than the typography size floor allows at the stated margin |
| Voice match | The text matches the examples in `voice-and-tone.md` and avoids every item on the "What the Voice Is NOT" list |
| Trademark and copyright | No character, lyric, or passage that is not ours |
| No em dashes | Zero em dashes in the document |
| Teacher notes are practical | Every note tells the teacher something actionable about printing, prep, or grouping |

## Outputs

| Artifact | Location | Format |
|----------|----------|--------|
| Content document | `output/[slug]-content.md` | Markdown, one section per page, with a metadata header. Answer keys in their own final section |

---

## Hermes playbook alignment (added 2026-11-01)

`HERMES_PLAYBOOK.md` (project root) is now the source of truth for building products and
**overrides anything above that conflicts with it**. In particular:
- US Letter only (no A4 file), black and white, Andika, `© <store_name from the active brand profile>` + page number on every page.
- 20 activity pages by default; every activity page has its own answer-key page (coloring keys colored).
- All art from `gemini-nano-banana-2.1` via `tools/ow art`; nothing drawn in code.
- Marketing: teal #14878C / yellow #F8D878 / Anton / split bottom bar desk-photo style, no grid thumbnails.
- Banned: religious, alcohol, adult, weapons, LGBTQ/pride, trademarks/characters, crafts and cut-and-paste, digital-only. Never mention AI. Never invent demand numbers. Never publish.
- Tools for this stage: see the matching step in `HERMES_PLAYBOOK.md` (`tools/ow …`).
- **This stage = playbook Step 3 (`tools/ow text content`, check every answer).**
