# Setup — Oak & Wonder build kit (Hermes + Google Vertex / Gemini)

Everything runs on this Mac from the project folder with the project venv (Python 3.15).

## 1. Python + browser (one time)
```bash
cd "/Users/mugeutsu/Documents/MY Business/TPT"
.venv/bin/python -m pip install -r requirements.txt     # Pillow, playwright, pypdfium2, pypdf, google-genai
PLAYWRIGHT_BROWSERS_PATH=.venv/ms-playwright .venv/bin/python -m playwright install chromium   # already done on this Mac
chmod +x tools/py tools/ow
tools/ow selftest        # offline test, no credits; writes _test_output/
```
No numpy / scipy / OpenCV needed: the kit is pure Pillow so it works on Python 3.15.

## 2. Fonts
Already in place: Andika + Caveat in `tools/fonts/`, Anton in `brand-vault/fonts/`.
See `brand-vault/fonts/README.md` if one goes missing.

## 3. Google account (images + text)
The kit reuses `tools/lib/generate.py`. Settings live in `tools/config/brand.json`:
- `image_generation.backend`: `auto` (Vertex if the service-account file exists, else Gemini API key from `.env`).
- `image_generation.vertex.credentials_path`: the service-account JSON (currently
  `/Users/mugeutsu/Downloads/google_service_account.json`). Better: move it to
  `~/.config/oakwonder/google_service_account.json`, `chmod 600` it, and update the path.
  Never commit it, never paste it into chat.
- `image_generation.models.vertex` / `gemini_api`: `gemini-nano-banana-2.1`.
- `oak_wonder.text_model`: the Gemini text model id Hermes should use (set to your
  "3.8-Flash"/"Argon" model id exactly as Vertex names it).

Google Cloud console checklist (only if a call fails):
1. Vertex AI API enabled on the project in the service-account file.
2. Service account has role **Vertex AI User** (`roles/aiplatform.user`).
3. Billing enabled; set a budget alert (Billing → Budgets & alerts) so a loop cannot run up costs.
4. Region: `image_generation.vertex.location` = `global` (some preview models are only on `global`).

Check without spending: `tools/py tools/scripts/check_api.py` (see `tools/API-SETUP.md`).
One test image (costs 1 image): see `HERMES_PLAYBOOK.md` → step 4, or
`tools/ow art shared/templates/art_plan.example.json --only turkey` (writes into shared/templates/art/ — delete after).

## 4. Hermes Agent
Point Hermes at this folder and give it this standing instruction:
> Read HERMES_PLAYBOOK.md and follow it step by step. Never publish or upload. Stop at step 10.

Hermes needs: shell access to run `tools/ow …`, file read/write in this folder, and a browser
for reading TpT search results in step 1 (or Yassine reads the numbers and pastes them).
