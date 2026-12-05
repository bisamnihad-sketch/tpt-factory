/* Runs on TpT browse pages that Chrome loaded normally. Reads the page's own inline state;
   makes no requests to TpT. Sends the summary to background.js, which posts it to 127.0.0.1:8766. */
(function () {
  const url = new URL(location.href);
  const term = (url.searchParams.get("search") || "").trim().toLowerCase();
  const page = +(url.searchParams.get("page") || 1);
  if (!term || page !== 1) return;

  function toast(msg, ok) {
    const d = document.createElement("div");
    d.textContent = msg;
    d.style.cssText = "position:fixed;right:18px;bottom:18px;z-index:2147483647;padding:10px 14px;border-radius:10px;" +
      "font:600 13px/1.3 -apple-system,Segoe UI,sans-serif;color:#fff;box-shadow:0 6px 20px rgba(0,0,0,.18);" +
      "background:" + (ok ? "#2F6B4F" : "#9A3B2E");
    document.documentElement.appendChild(d);
    setTimeout(() => d.remove(), 6000);
  }

  function run(attempt) {
    if (OWParse.looksLikeChallenge(document)) {
      chrome.runtime.sendMessage({ type: "report", body: { kind: "challenge", term } });
      return;
    }
    const scripts = [...document.scripts].filter(s => !s.src).map(s => s.textContent || "");
    const state = OWParse.extractState(scripts);
    const sig = state ? OWParse.signalFromState(state) : { error: "page had no state data" };
    if (sig.error) {
      if (attempt < 3) return setTimeout(() => run(attempt + 1), 2500);
      chrome.runtime.sendMessage({ type: "report", body: { kind: "nodata", term, reason: sig.error } });
      return toast("Oak & Wonder: no result data on this page (" + sig.error + ")", false);
    }
    const body = Object.assign({ term, url: location.href, fetched_at: new Date().toISOString() }, sig);
    chrome.runtime.sendMessage({ type: "signal", body }, res => {
      if (res && res.ok) toast(`Oak & Wonder ✓ recorded “${term}”: ${sig.totalCount.toLocaleString()} results · median ${sig.median_evals} reviews`, true);
      else toast("Oak & Wonder: not recorded — " + ((res && res.error) || "Control Center not reachable"), false);
    });
  }
  run(0);
})();
