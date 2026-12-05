/* Runs only on the local Control Center (127.0.0.1:8766). Lets the dashboard know the
   extension is installed, and while "Check all" is running asks the server for the next
   term at the server-enforced pace. Stops polling when this tab is closed. */
(function () {
  document.documentElement.dataset.owExt = "1";
  window.dispatchEvent(new CustomEvent("ow-extension"));
  async function token() { return ((await chrome.storage.local.get("token")).token || "").trim(); }
  async function tick() {
    try {
      const t = await token();
      if (!t) { document.documentElement.dataset.owExtToken = "0"; return; }
      const pg = await fetch("/api/extension/ping", { headers: { "X-OW-Token": t } });
      document.documentElement.dataset.owExtToken = pg.ok ? "1" : "bad";
      if (!pg.ok) return;
      const q = await (await fetch("/api/terms/queue")).json();
      if (q.status !== "running") return;
      const r = await fetch("/api/terms/queue/next", { method: "POST", headers: { "Content-Type": "application/json", "X-OW-Token": t }, body: "{}" });
      if (r.status === 401) { document.documentElement.dataset.owExtToken = "bad"; return; }
      const n = await r.json();
      if (n.action === "open") chrome.runtime.sendMessage({ type: "open", url: n.url });
    } catch (e) { /* server restarting; try again next tick */ }
  }
  tick();
  setInterval(tick, 3000);
})();
