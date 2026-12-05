# Build brief — per-tenant "look" onboarding

You are implementing a feature in a working copy. Read this whole file before touching anything.

## Where you are

- Work root: `/opt/tpt/TPT-work` (a copy of the live app). **This is the only tree you may write to.**
- Python: `/opt/tpt/TPT-work/.venv/bin/python` (venv symlinked from the live tree; Pillow is installed).
- The app: plain `http.server` (no framework) in `control-center/server.py`, static JS/CSS in
  `control-center/static/`, the build kit in `tools/oakwonder/` (packet renderer, marketing renderer, QA),
  SQLite helpers in `tools/saas/`.
- `git` is initialised here with one baseline commit. Make one small commit per stage.

## Hard constraints (violating any of these fails the task)

1. **Never touch `/opt/tpt` (the live tree), `/opt/tpt/workspaces`, or any running service.** No `systemctl`.
   No writes outside `/opt/tpt/TPT-work`.
2. **Default-off, additive only.** If a brand profile has no `look` block, every rendered page, cover,
   thumbnail and API response must be byte-identical to today. No behaviour changes for existing accounts.
3. **No new dependencies.** Pillow + Python stdlib only. No network calls at runtime.
4. **No destructive DB migration.** New columns are added with an idempotent `ALTER TABLE ... ADD COLUMN`
   guarded by `PRAGMA table_info`. Existing rows keep working.
5. Match the existing code style: no classes where functions fit, terse helpers, no comments narrating
   obvious code, no renames of existing functions.
6. Do not fix unrelated bugs. Stay in scope.

## The feature

Today every tenant's products are rendered by one template with their name/palette. We are adding: each
account, right after its first forced password change, can upload marketing reference images (screenshots of
covers/thumbnails whose *composition* it likes). We extract composition traits from those uploads and store
them on the account's brand. Later (not in this brief) the renderer consumes those traits.

**In this brief you build stages 0–4. Stage 5 (the renderer consuming the traits) is deliberately out of scope.**

### Stage 0 — regression net (build this first)

- `tests/` with stdlib `unittest`, runnable as `.venv/bin/python -m unittest discover -s tests -v`.
- A fixture content JSON (small: 3 activities + 3 keys) under `tests/fixtures/`.
- `tests/test_render_baseline.py`: renders the packet from the fixture into a temp dir with a brand that has
  **no** `look` block, and asserts the produced `packet.html` and `meta.json` match committed baselines
  (`tests/golden/`) after normalising volatile values (timestamps, absolute paths, page counts if needed).
  Generate the goldens on first run, commit them, and make the test compare on subsequent runs.
- A second test asserting `brand_profile.normalise({})` output is unchanged from a committed snapshot.

### Stage 1 — server-side forced-password gate

Today the forced password change is client-only (`static/app.js` opens a modal); the API never enforces it.
A session whose user has `must_change_password = 1` must only reach:

- `POST /api/auth/password`, `POST /api/auth/logout`, `GET /api/auth/me`, `GET /login`, `/static/*`.

Every other `/api/*` request returns `403 {"error": "password_change_required"}`.
Implement in `authweb.py` (one helper) and call it from `do_GET` / `do_POST` / `do_PUT` / `do_DELETE`.
Tests: allowed paths pass, blocked path returns 403, and a user with the flag cleared is unaffected.

### Stage 2 — onboarding shell (client)

- After the forced password modal succeeds (`changePassword(true)` in `static/app.js`), open a one-time
  "Your look" step **only if** `GET /api/onboarding` reports `needed: true`.
- The step: store name (prefilled), 3–5 upload slots, a "Use our look" skip button, and a Save button.
  Skipping marks onboarding done and changes nothing else.
- New file `static/onboarding.js`, wired from `index.html`. No framework, same vanilla style, reuses `OW.api`.
- If the upload or save fails, nothing is persisted and the app behaves exactly as today.
- Mobile-friendly (the audience is on phones): single column, large tap targets, `<input type="file" accept="image/*">`.

### Stage 3 — storage + schema

- New endpoints (session-scoped, rate-light, validated):
  - `POST /api/brand/reference` — body `{"name": "cover.png", "data": "<base64, no data: prefix>"}`.
    Accept PNG/JPEG/WebP only, max 8 MB decoded, max 4000 px per side, min 300 px per side.
    Re-encode to PNG, strip metadata, store at `<workspace>/brand/reference/<sha256[:16]>.png`.
    Cap at 5 references per account (replace-oldest or reject with a clear error — your call, be consistent).
    Returns `{"ok": true, "ref": {"sha": "...", "file": "....png", "w": 0, "h": 0}}`.
  - `GET /api/brand/reference/<sha>` — streams the stored PNG (same-account only).
  - `DELETE /api/brand/reference/<sha>` — removes it and its entry in `brand.json`.
- `brand_profile.py`: allow two new optional keys, `references` (list of hashes) and `look` (dict).
  `normalise()` must keep them out of `DEFAULTS` (so absence means "no look"), validate their shape, and
  never let a malformed value through.
- `users` table: add `look_setup_at TEXT DEFAULT ''` via the idempotent migrator in `tools/saas/db.py`.
- `GET /api/onboarding` → `{"needed": bool, "store_name": "...", "references": [...]}`; `needed` is true only
  when `must_change_password` is false, `look_setup_at` is empty, and the account has no references.
- `POST /api/onboarding/done` → stamps `look_setup_at` (with or without references).
- Tests: upload validation matrix (too big, too small, wrong type, bad base64, 6th reference), path safety
  (a reference hash can never escape `brand/reference/`), tenant isolation (account A cannot read B's file).

### Stage 4 — shadow trait extraction

- `tools/oakwonder/look.py`, pure Pillow + stdlib, deterministic (no randomness, no model calls):
  `extract(paths) -> dict` returning:
  `{"style_guess": "band|collage|photo_led|type_led", "palette": ["#RRGGBB", ...up to 5], "title_zone":
  "top|middle|bottom", "band_ratio": 0.0-1.0, "frame": bool, "text_density": 0.0-1.0, "confidence": 0.0-1.0}`.
  Heuristics are fine, but they must be explainable in one line each and must not crash on odd images.
- `POST /api/look/extract` → runs extraction over the account's references, writes the result into
  `brand.json` as `look: {..., "applied": false, "source": "extracted"}` and returns it.
  **Nothing may consume it yet.**
- Unit tests build synthetic images with known traits (a solid top band, a framed flat page, a noisy photo)
  and assert the extractor reports the expected `title_zone` / `frame` / `style_guess`.

## Deliverable

- `BUILD_REPORT.md` at the work root: stage-by-stage what you changed (file:line), how to run the tests, the
  test output, and anything you deliberately left out.
- Working tree committed.
- `git log --oneline` should show one commit per stage.
- Prove the regression net: run the test suite twice and paste both results (the baseline test must pass on
  the second run against committed goldens).
