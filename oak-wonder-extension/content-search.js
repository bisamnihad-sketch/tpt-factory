/* On any TpT page: when you click the search box, read the suggestion dropdown TpT shows
   (empty box = TpT's default/top searches; while typing = typed suggestions) and record it. */
(function () {
  let lastSent = "", observer = null, stopTimer = null, reportedMissing = false;
  const send = body => new Promise(res => chrome.runtime.sendMessage({ type: "suggestions", body }, r => res(r || {})));
  function note(msg, ok) {
    const d = document.createElement("div");
    d.textContent = msg;
    d.style.cssText = "position:fixed;right:18px;bottom:18px;z-index:2147483647;padding:10px 14px;border-radius:10px;font:600 13px/1.3 -apple-system,Segoe UI,sans-serif;color:#fff;box-shadow:0 6px 20px rgba(0,0,0,.18);background:" + (ok ? "#2F6B4F" : "#9A3B2E");
    document.documentElement.appendChild(d); setTimeout(() => d.remove(), 5000);
  }
  async function capture(input, final) {
    const typed = OWSuggest.clean(input.value);
    const { items, selector } = OWSuggest.findSuggestions(document);
    if (!items.length) {
      if (final && !reportedMissing) {
        reportedMissing = true;
        await send({ status: "selector_not_found", detail: "search box found but no dropdown items matched", url: location.href, typed });
      }
      return false;
    }
    const key = typed + "|" + items.map(i => i.text).join(",");
    if (key === lastSent) return true;
    lastSent = key;
    const r = await send({ terms: items.map(i => i.text), groups: items.map(i => i.group), typed, source: typed ? "tpt-typed" : "tpt-default",
      captured_at: new Date().toISOString(), url: location.href, selector });
    if (!typed) note(r.ok ? `Oak & Wonder ✓ saved ${items.length} TpT top searches` : "Oak & Wonder: top searches not saved — " + (r.error || "Control Center not reachable"), !!r.ok);
    return true;
  }
  function watch(input) {
    if (observer) observer.disconnect();
    clearTimeout(stopTimer);
    let t = null;
    observer = new MutationObserver(() => { clearTimeout(t); t = setTimeout(() => capture(input, false), 600); });
    observer.observe(document.body, { childList: true, subtree: true, characterData: true });
    setTimeout(() => capture(input, false), 700);
    stopTimer = setTimeout(async () => { await capture(input, true); observer && observer.disconnect(); }, 4000);
  }
  function hook() {
    const { el } = OWSuggest.findSearchInput(document);
    if (!el || el.dataset.owHooked) return el;
    el.dataset.owHooked = "1";
    el.addEventListener("focus", () => watch(el));
    el.addEventListener("input", () => watch(el));
    return el;
  }
  hook();
  new MutationObserver(() => hook()).observe(document.documentElement, { childList: true, subtree: true });
  chrome.runtime.onMessage.addListener((msg, _s, reply) => {
    if (msg.type !== "capture-top") return;
    const el = hook();
    if (!el) {
      send({ status: "selector_not_found", detail: "search box not found on this page", url: location.href, typed: "" });
      reply({ ok: false, error: "Couldn't find the TpT search box on this page" }); return;
    }
    el.value = ""; el.dispatchEvent(new Event("input", { bubbles: true }));
    el.focus(); el.click();
    watch(el);
    setTimeout(async () => reply({ ok: await capture(el, true) }), 2500);
    return true;
  });
})();
