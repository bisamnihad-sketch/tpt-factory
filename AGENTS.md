# Agents

## HARD RULE (owner, 2026-11-04): live-system safety
- NEVER restart, stop or reload the tpt-control-center service (it kills running builds). Only the owner does that.
- NEVER edit tools/, control-center/, shared/, stages/, brand-vault/ or HERMES_PLAYBOOK.md during a build, or at any time without the owner's explicit approval. Code changes go through git in /opt/tpt/TPT and are committed.
- A build writes ONLY inside its own build/product folder (and its orders/ files). If a tool is broken, stop and report it in failed.json; do not patch it.


The canonical workspace entry point is `CLAUDE.md` in this folder.

Read `CLAUDE.md` now, then follow it. Do not treat this file as a second copy of it.
If the two ever disagree, `CLAUDE.md` wins.

Reason for this split: `CLAUDE.md` is auto-loaded by Claude Code. Other agents
(Codex, DeepSeek Harness, and anything else that looks for `AGENTS.md`) read this
file instead, so it exists only to point them at the same single source of truth.
