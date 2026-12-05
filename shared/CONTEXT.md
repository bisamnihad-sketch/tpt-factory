# Shared

Layer 3 material used across more than one stage.

## What Is Here

| File | Contains | Used By |
|------|----------|---------|
| `conventions.md` | The rules for building and maintaining this workspace | Anyone editing the workspace |
| `naming-conventions.md` | Product slugs, file names, output artifact names | Every stage |
| `tpt-standards.md` | Platform facts: thumbnails, previews, file formats, listing fields | 04, 05, 06 |
| `ai-tooling.md` | Which tool or model to use at which stage | Every stage |
| `templates/` | Blank shapes to copy when creating a new file | Setup and new stages |

## Rules

1. `conventions.md` is the canonical source for how this workspace is structured. If a
   stage `CONTEXT.md` seems to conflict with it, `conventions.md` wins and the stage
   file should be fixed.
2. `tpt-standards.md` records platform facts. Platform facts change without warning. It
   carries a verification date for that reason.
3. Templates are starting points, not authorities. Copy one, then delete what does not
   apply. A template that has been copied is no longer linked to the original.
