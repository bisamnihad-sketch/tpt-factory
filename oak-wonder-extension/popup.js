const s = document.getElementById("s");
document.getElementById("cap").onclick = async () => {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab || !/^https:\/\/www\.teacherspayteachers\.com\//.test(tab.url || "")) { s.textContent = "Open teacherspayteachers.com in this tab first."; return; }
  s.textContent = "Opening the search box…";
  try {
    const r = await chrome.tabs.sendMessage(tab.id, { type: "capture-top" });
    s.textContent = r && r.ok ? "✓ Saved. See Control Center → Search terms → TpT Top Searches." : "✗ " + ((r && r.error) || "No dropdown found — reported to Control Center.");
  } catch (e) { s.textContent = "✗ Reload the TpT tab and try again."; }
};
