---
name: tpt-draft-upload
description: "Use when Yassine asks to upload an Oak & Wonder product to TpT. Fills the TpT form in his Chrome and saves a private inactive draft (Submit only after Make Listing Active is verified unticked)."
version: 0.1.0
author: Yassine, Hermes Agent
license: MIT
platforms: [macos]
metadata:
  hermes:
    tags: [TpT, Teachers Pay Teachers, browser automation, drafts]
    related_skills: [amazon-merch-draft-upload]
---

# TpT Draft Upload (Oak & Wonder Studio)

Same mechanism as `amazon-merch-draft-upload`: the `browser-harness` CLI attached over CDP to
Yassine's everyday signed-in Chrome (ws://127.0.0.1:9222, allowed at chrome://inspect/#remote-debugging).
Never port 9223, never `browser_exec`, never a Playwright profile, cookies, stealth or CAPTCHA tools.

Project root: `/Users/mugeutsu/Documents/MY Business/TPT`. Full procedure: `HERMES_PLAYBOOK.md` section 11.

## HARD RULE
Only save a PRIVATE DRAFT: verify the real state of "Make Listing Active" is unticked, then click Submit once.
If it can't be verified unticked, stop without submitting. Never submit an active listing, never click
Publish/Post; activation is Yassine's job. Never tick the copyright attestation. Tax Code is ALWAYS 'Digital Images - Streaming / Electronic Download' (matched by visible text; the script does it). If a sign-in, captcha or verification appears, stop and ask Yassine.

## Steps
1. Make sure `products/<slug>/listing.json` exists and is truthful (playbook 11.1).
2. `cd "/Users/mugeutsu/Documents/MY Business/TPT" && python3 tools/scripts/tpt_draft_upload.py --slug <slug> --dry-run`
3. `python3 tools/scripts/tpt_draft_upload.py --slug <slug>` — opens a new tab on
   `/My-Products/New/Digital-Next`, uploads PDF + Main Cover + 3 thumbnails + preview, fills text, grades,
   pickers, pages, answer key, Tax Code ('Digital Images - Streaming / Electronic Download'), unchecks "Make Listing Active", re-verifies it is unticked, then clicks Submit once (private draft).
4. Report the printed filled / skipped / untested lists. Price is $5.99 by default (approved). Report the submit result and draft URL. Yassine revises the draft
   himself (copyright choice, Multiple Licenses price, standards) and makes it active when ready.
5. If fields are missed because TpT changed the page, run with `--probe` (reads labels, types nothing)
   and fix the selectors in the script.

## Pitfalls (learned the hard way)
- The fill step takes 6-8 min (PDF processing + 4 thumbnails with busy-waits). A foreground shell call
  that times out (~7 min) kills the script mid-fill. Launch it detached with output to a log file
  (`... > "$HOME/.hermes/cache/scratch/tpt_upload.log" 2>&1`, background) and poll the log instead.
- `upload-status.json` is only written AFTER the Submit click returns, so a missing/old status file does
  NOT prove nothing was submitted. Before ever rerunning, list page targets over CDP and read the form
  tab state (`location.href`, `#ItemName`, thumb inputs, `#makeProductActive`): still on `/New/` with
  `aria-checked` untouched and thumbnails partially set = died during fill, safe to rerun once. Tab already
  moved to `/My-Products` = it submitted; never rerun.
- A killed run leaves a half-filled form tab. Rerun with `--tab <id>` to reuse it instead of opening a
  second populated form (avoids duplicate fills; the script re-sets every field).
