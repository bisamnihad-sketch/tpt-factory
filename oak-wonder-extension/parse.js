/* Pure parsing of the TpT browse page's inline state (the same blob TpT's own page uses).
   No network. Shared by content-tpt.js and the offline tests. */
(function (root) {
  function extractState(scriptTexts) {
    for (const txt of scriptTexts) {
      const i = txt.indexOf("var state = ");
      if (i < 0) continue;
      const start = i + "var state = ".length;
      // The blob ends at " || {};" — but that text can also appear inside strings, so try each one.
      for (let end = txt.indexOf(" || {};", start); end >= 0; end = txt.indexOf(" || {};", end + 1)) {
        try { return JSON.parse(txt.slice(start, end)); } catch (e) { /* not the real end yet */ }
      }
      try { return JSON.parse(txt.slice(start, txt.lastIndexOf("}") + 1)); } catch (e) { /* next script */ }
    }
    return null;
  }
  function median(a) {
    if (!a.length) return null;
    const s = [...a].sort((x, y) => x - y), m = s.length >> 1;
    return s.length % 2 ? s[m] : Math.round((s[m - 1] + s[m]) / 2);
  }
  function signalFromState(state) {
    const apollo = state && (state.apolloState || state);
    const rq = apollo && apollo.ROOT_QUERY;
    if (!rq) return { error: "no ROOT_QUERY in page state" };
    const key = Object.keys(rq).find(k => k.startsWith("searchResources(") && rq[k] && rq[k].totalCount != null);
    if (!key) return { error: "no searchResources block with totalCount" };
    const block = rq[key];
    const evals = [];
    let rated = 0;
    for (const ref of block.resources || []) {
      const p = ref && ref.__ref ? apollo[ref.__ref] : ref;
      if (!p) continue;
      const n = p.totalEvaluations;
      if (typeof n === "number") { evals.push(n); if (n > 0) rated++; }
    }
    if (!evals.length) return { error: "no products with review counts on page 1" };
    const nz = evals.filter(n => n > 0);
    return {
      totalCount: block.totalCount,
      median_evals: nz.length ? median(nz) : 0,
      max_evals: Math.max(...evals),
      sample_size: evals.length,
      rated_count: rated
    };
  }
  function looksLikeChallenge(doc) {
    const t = (doc.title || "").toLowerCase();
    if (t.includes("just a moment") || t.includes("attention required")) return true;
    if (doc.querySelector('#challenge-form, #cf-challenge-running, .cf-turnstile, [name="cf-turnstile-response"], #challenge-stage')) return true;
    const b = (doc.body && doc.body.innerText || "").slice(0, 3000).toLowerCase();
    return b.includes("verify you are human") || b.includes("checking your browser");
  }
  const api = { extractState, signalFromState, looksLikeChallenge, median };
  if (typeof module !== "undefined") module.exports = api; else root.OWParse = api;
})(this);
