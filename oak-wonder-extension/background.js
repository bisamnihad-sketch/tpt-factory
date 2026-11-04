/* Posts page summaries to the local Control Center and manages ONE visible tab for Check all. */
const BASE = "http://127.0.0.1:8766";
async function token() { return ((await chrome.storage.local.get("token")).token || "").trim(); }
async function post(path, body) {
  const t = await token();
  if (!t) return { ok: false, error: "no token — paste it in the extension Options" };
  try {
    const r = await fetch(BASE + path, { method: "POST", headers: { "Content-Type": "application/json", "X-OW-Token": t }, body: JSON.stringify(body) });
    const j = await r.json().catch(() => ({}));
    return r.ok ? Object.assign({ ok: true }, j) : { ok: false, error: j.error || ("HTTP " + r.status) };
  } catch (e) { return { ok: false, error: "Control Center not reachable on 127.0.0.1:8766" }; }
}
async function openInCheckTab(url) {
  const { checkTab } = await chrome.storage.session.get("checkTab");
  if (checkTab) {
    try { await chrome.tabs.update(checkTab, { url }); return; } catch (e) { /* tab was closed */ }
  }
  const w = await chrome.windows.create({ url, focused: false, width: 1100, height: 800 });
  await chrome.storage.session.set({ checkTab: w.tabs[0].id });
}
async function ping(t) {
  try {
    const r = await fetch(BASE + "/api/extension/ping", { headers: { "X-OW-Token": (t || "").trim() } });
    return { ok: r.ok, status: r.status };
  } catch (e) { return { ok: false, status: 0, error: String(e) }; }
}
chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (msg.type === "ping") { ping(msg.token).then(reply); return true; }
  if (msg.type === "signal") { post("/api/terms/signal", msg.body).then(reply); return true; }
  if (msg.type === "suggestions") { post("/api/terms/suggestions", msg.body).then(reply); return true; }
  if (msg.type === "report") { post("/api/terms/queue/report", msg.body).then(reply); return true; }
  if (msg.type === "open" && /^https:\/\/www\.teacherspayteachers\.com\/browse\?search=/.test(msg.url)) {
    openInCheckTab(msg.url).then(() => reply({ ok: true })); return true;
  }
});
