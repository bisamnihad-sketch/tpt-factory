# Stage Template

Copy this file to `stages/0N-name/CONTEXT.md` when adding a stage. Delete nothing, fill
everything. Keep the result under 80 lines.

The three sections Inputs, Process, and Outputs are mandatory. Checkpoints and Audit are
required for any stage where the agent makes a creative decision, and should be removed
for purely mechanical stages.

---

# Stage 0N: Stage Name

One sentence. What this stage does and what it produces.

## Inputs

| Source | File/Location | Section/Scope | Why |
|--------|--------------|---------------|-----|
| Previous stage | `../0N-1-name/output/` | Named file only | Source material |
| Brand | `../../brand-vault/file.md` | Named section only | Constraint to apply |
| Convention | `../../shared/file.md` | Named section only | Rule to follow |

Name the section, not just the file. If the whole file is genuinely needed, write
`Full file` and be sure that is true.

## Process

1. Step one, starting with a verb.
2. Step two.
3. **[Checkpoint]** Present options. Wait for the human. (Optional, creative stages only)
4. Step four.
5. Run the audit.
6. Write the output.

## Checkpoints

Creative stages only. Delete this section otherwise.

| After Step | Agent Presents | Human Decides |
|------------|----------------|---------------|
| 3 | Two or three concrete options, not a question | Which direction to take |

## Audit

| Check | Pass Condition |
|-------|----------------|
| Check name | What passing looks like, unambiguously |

If a check fails, fix it before writing output. Do not write output and note the problem.

## Outputs

| Artifact | Location | Format |
|----------|----------|--------|
| Artifact name | `output/[slug]-[artifact].md` | Markdown with a metadata header |
