# Oak & Wonder Term Check — install

1. Make sure the Control Center is running: http://127.0.0.1:8766
2. In Chrome open `chrome://extensions`.
3. Turn on **Developer mode** (top right).
4. Click **Load unpacked** and pick this folder: `MY Business/TPT/oak-wonder-extension`.
5. In the Control Center open **⚙ Connection → Term Check extension**, click **Copy token**.
6. In Chrome click the extension's puzzle-piece icon → **Oak & Wonder Term Check** (or Details → Extension options), paste the token, click **Save & test**. It should say "✓ Connected".
7. Reload the Control Center tab.

## Using it
- **Manual:** open any TpT search (`teacherspayteachers.com/browse?search=…`). A green note in the corner says the term was recorded. The dashboard shows it after a refresh.
- **Check all:** on the Terms tab pick the pace (20–60 s, default 25) and click **Check all**. Chrome opens one extra window and loads each unchecked or stale term there, one page at a time. Keep the dashboard tab open. Use **Pause / Resume / Stop** at any time.
- If TpT shows a "verify you are human" page, Check all pauses. Click the check yourself in that tab, then press **Resume**. The extension never clicks it for you.

## What it does and doesn't do
- Reads only the TpT search page your Chrome already loaded (result count and page-1 review counts). It makes no requests to TpT itself, reads no cookies, and talks to nothing except `127.0.0.1:8766`.
- Results are kept 3 days for seasonal terms, 7 days for others, then show as "stale".
- Offline tests: `node test/run-tests.js`

## After an update / if it says "no connection"
1. `chrome://extensions` → Oak & Wonder Term Check → click the ↻ reload icon (version should read 1.0.1 or later).
2. Open the extension Options, click **Save & test** again — it should say "✓ Connected to Control Center".
3. Reload the Control Center tab. Connection → Term Check extension should say **Extension connected**.

## TpT Top Searches (v1.0.2)
- After updating: `chrome://extensions` → ↻ reload Oak & Wonder Term Check (shows 1.0.2), then reload any open TpT tabs.
- On teacherspayteachers.com, click into the **empty** search box. When TpT's dropdown appears, the extension saves its list in order (green note: "saved N TpT top searches"). "Recent searches" (your own history) are skipped.
- Or click the extension icon → **Capture TpT top searches** while a TpT tab is active.
- Dashboard → Search terms → **TpT Top Searches**: "Seen in TpT" = what your browser captured; "Popular (pulled)" = the same empty-box list asked from TpT's suggestion service ("Pull popular now"). Items are marked new / seen, banned topics are struck through as filtered, and **Check new ones** queues the new ones for Check all.
- If the dashboard shows "Extension couldn't read TpT's dropdown", TpT changed its page; use "Pull popular now" and tell me so I can update the selectors.
- DOM tests (offline): `python3 test/run-dom-tests.py` (needs Playwright).
