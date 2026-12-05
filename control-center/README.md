# Oak & Wonder Studio · Control Center

Local app, Python 3 standard library only (no installs).

**Start:** double-click `start.command` (or run `python3 server.py`), then open http://localhost:8765. Stop with Ctrl+C in that Terminal window.
It listens on 127.0.0.1 only, so only this Mac can reach it.

- **Search terms:** "Refresh from TpT" pulls live suggestions from TpT's public Algolia "Resource Suggestions" index (needs internet). Each pull is saved in `data/pulls/`; the newest is shown. Seeds are in `config.json`. TpT no longer returns popularity, so rank is only an estimate.
- **Verdicts:** from `data/seen_terms.json` (earlier research). Terms that hit a hard rule are shown as Blocked with the rule name.
- **Orders:** saved in `data/orders.json`. Every activity page gets its own answer key page.
- **Products:** `data/products.json`; change a stage from the dropdown.
- **Send to Rossini:** set the webhook URL and sender key under ⚙ Connection (copy them from Rossini's routine "TpT build orders from Control Center"). They are stored only in `data/webhook.json` (mode 600, git-ignored). The key is sent as both `Authorization: Bearer` and `X-Webhook-Key`. "Send test" wakes Rossini.
- **Build with Hermes:** starts Hermes Agent on this Mac for one order (asks first, because it uses Google image credits). The order is written to `../orders/<id>.json` and the prompt to `../orders/<id>.prompt.txt`; Hermes runs detached in the TPT folder with output in `../orders/logs/<id>.log`. The command is set in `config.json` → `hermes` (`bin`, `args`, `project_dir`, optional `prompt`; `{project}`, `{prompt_file}`, `{id}` are filled in). The default is `hermes chat --oneshot --yolo --accept-hooks --source tool --in <TPT> --query-file <prompt>`. Hermes's own model (DeepSeek via Command Code) comes from `~/.hermes/config.yaml`. While an order is building, the page checks every 15 s. It shows **Hermes done** when Hermes writes `orders/<id>.done.json`, and **Hermes failed** when it writes `failed.json` or exits without either file. **View log** shows the last 200 lines, and **Stop Hermes** ends only that build (its own process group).
- **Progress bar:** while building, the page refreshes every 5 s and shows %, "X of Y pages", the current step and item, elapsed time, and one chip per page (grey pending, yellow art, blue layout, purple key, green done). Hermes reports it with `tools/ow progress <id> …`, which writes `../orders/<id>.progress.json`. If that file is missing (a build started before this was added), the bar is *estimated from files* in `build/<slug>/`: art in `art/clean/` against `art_plan.json`, the packet PDF, `marketing/` images and `listing.md`. Done shows 100% in green; failed or stopped shows red.
