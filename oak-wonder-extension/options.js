const $ = s => document.querySelector(s);
chrome.storage.local.get("token").then(({ token }) => { if (token) { $("#t").value = token; test(token); } });
async function test(t) {
  $("#s").textContent = "Testing…";
  const r = await chrome.runtime.sendMessage({ type: "ping", token: t });
  $("#s").textContent = r.ok ? "✓ Connected to Control Center" : r.status === 401 ? "✗ Token not accepted — copy it again from Control Center → Connection" : r.status ? "✗ HTTP " + r.status : "✗ Can't reach Control Center on 127.0.0.1:8766 (" + (r.error || "") + ")";
  $("#s").style.color = r.ok ? "#2F6B4F" : "#9A3B2E";
}
$("#save").onclick = async () => { const t = $("#t").value.replace(/\s+/g, ""); $("#t").value = t; await chrome.storage.local.set({ token: t }); test(t); };
