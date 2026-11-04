# Workspace Conventions

Canonical source for how this workspace is built. Adapted from the Interpretable
Context Methodology (ICM) by Jake Van Clief.

Original: https://github.com/RinDig/Interpretable-Context-Methodology

## The Five Layers

Agents read down the layers and stop as soon as they have what they need.

```
Layer 0: CLAUDE.md            "Where am I?"             Always loaded
Layer 1: CONTEXT.md           "Where do I go?"          Read on entry
Layer 2: Stage CONTEXT.md     "What do I do?"           Read per task
Layer 3: Reference material   "What rules apply?"       Loaded selectively
Layer 4: Working artifacts    "What am I working with?" Loaded selectively
```

Layer 3 is the factory: brand, visual system, voice, conventions, platform standards.
It is configured once and stays stable. Layer 4 is the product: this specific run's
input and output. The distinction matters because Layer 3 must be internalized as
constraints and Layer 4 must be processed as input.

## Architecture Patterns

**Stage contracts.** Every stage `CONTEXT.md` has exactly three sections: Inputs,
Process, Outputs. Simple enough for a person to read, structured enough for an agent to
follow. No exceptions.

**Stage handoffs.** Stage N writes to `stages/0N-name/output/`. Stage N+1 reads from
there. The file on disk is the message. A human can edit it in between and the next
stage picks up the edit.

**One-way references.** If A references B, B does not reference A. Before pointing at
something, check whether it already points back.

**Selective section routing.** Inputs tables name the section to load, not just the
file. "The Voice Rules section of `voice-and-tone.md`", not the whole file. This is the
single highest-leverage rule in the system.

**Canonical sources.** Every fact has one home. Other files point at it. If the same
rule appears twice and both look authoritative, one becomes a pointer.

**Routing, not content.** `CONTEXT.md` files answer three questions: what is this
folder, what do I load, what is the process. They never contain the reference material
itself. That is what keeps them short and keeps them from going stale.

**Tool prerequisites.** If a stage needs external software, the setup guide lives in
that stage's `references/` folder, written for someone who has never installed it.

**Bundled skills.** Domain knowledge an agent needs at runtime can live in a `skills/`
folder so the workspace is self-contained. Not used yet in this workspace.

**Specs are contracts.** The spec stage defines WHAT and WHEN. It does not prescribe
HOW. The build stage has creative room inside the quality floor set by the visual
system.

**Checkpoints.** Creative stages pause so the human can steer. The agent finishes a unit
of work, presents options, and waits.

**Stage audits.** Creative and build stages run a checklist after the process and before
writing output. Each check has an unambiguous pass condition.

**Value validation.** Content stages name the value types the output must deliver, and
agree on them before drafting.

**Docs over outputs.** Reference docs are the authority on how to build. Old outputs are
artifacts, not templates. Early outputs are the worst outputs.

**Shared constants.** Values used in more than one output live in one file. In this
workspace that means color, type, and page rules live in `brand-vault/visual-system.md`.

## Triggers

| Keyword | Action |
|---------|--------|
| `setup` | Read `setup/questionnaire.md`, ask everything in one pass, fill placeholders |
| `status` | Scan `stages/*/output/` and render pipeline completion |
| `new product` | Begin at stage 01 |
| `continue [slug]` | Resume at the stage after the furthest completed one for that slug |

## Naming

- Folders and files: `lowercase-with-hyphens`
- Stage folders: zero-padded, `01-`, `02-`
- Placeholders: double curly braces around a `SCREAMING_SNAKE_CASE` name, for example
  `{{SOME_VALUE}}`. This is the one file that documents the syntax. Everywhere else
  refers to it in prose so that a workspace-wide search for unresolved placeholders
  returns only real ones.
- Output artifacts: `[slug]-[artifact].md`
- No spaces in any file or folder name, ever

## Quality Guardrails

| Guardrail | Limit |
|-----------|-------|
| Stage `CONTEXT.md` | under 80 lines |
| Layer 3 reference file | under 200 lines, split it if longer |
| Stage output in `output/` | no fixed limit. It scales with the product: a 40 page product needs a longer content document than a 4 page one. |
| Code file | no hard limit, but split past roughly 300 lines or when a file does two jobs |
| Prose | plain English, no jargon that needs a glossary |
| Em dashes | none, anywhere |
| Hardcoded brand values in code | none. Import from `tools/config/brand.json`. |
| Empty folders that should persist | contain a `.gitkeep` |

The 200 line rule is about reference documents, where length is a sign that routing has
broken down. It is not a target for source code, and it does not apply to stage outputs,
because those are supposed to grow with the size of the product being built. What a stage
output should stay is *routable*: clear headings, one section per page or per unit, so a
later stage can read only the part it needs.

## The One Deliberate Deviation

ICM says plain text is the interface and stage outputs are markdown. A Teachers Pay
Teachers store produces PDFs and PNGs, which are binary and are the actual thing being
sold. So:

- `products/[slug]/` holds finished binary product files.
- Only stage 04 writes there.
- Every other stage still hands off in markdown.

This is the single exception. If it grows into a second exception, restructure instead.

## Where This Does Not Work

Worth knowing so the system is not stretched past its shape:

- Real-time back-and-forth between agents. File handoffs are too slow.
- High-concurrency work. This is a local-first, one-person system.
- Automated branching mid-pipeline. A human decides between stages. Branching in code
  would turn this into a framework, which is what it exists to avoid.
