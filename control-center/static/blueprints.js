/* Three-blueprint picker for an order: competitor scan + three skill-distinct plans.
   orders.js renders a placeholder <div data-bp="<id>"> in each card and calls OW.blueprints.fill(). */
(() => {
  "use strict";
  const { $, api, esc, toast } = OW;
  const cache = {};            // order id -> last /blueprints payload
  let timer = null;

  // the same rule the server applies (bp_required): rebuilds and bundles keep their own plan,
  // and orders created before the flow shipped are not forced through it
  const REQUIRED_FROM = "2026-11-17T01:00";
  const exempt = o => Boolean(o.output_slug) || /BUNDLE ORDER:/.test(o.notes || "");
  const required = o => !exempt(o) && String(o.created || "") >= REQUIRED_FROM && !o.chosen_blueprint;

  function marketHtml(m) {
    const s = (m && m.summary) || null;
    if (!m || m.error || !s) {
      return `<p class="hint warn">Competitor scan unavailable${m && m.error ? ": " + esc(m.error) : ""}. Plans are based on the term only.</p>`;
    }
    const chip = list => (list || []).slice(0, 8).map(x => `<span class="chip on">${esc(x)}</span>`).join(" ");
    const top = (m.top || []).slice(0, 5).map(p =>
      `<li><a class="link" href="${esc(p.url || "#")}" target="_blank" rel="noopener">${esc(String(p.title || "").slice(0, 80))}</a>
         <span class="muted small">$${esc(p.price)} · ${esc(p.reviews)} reviews · ${esc((p.formats || []).slice(0, 3).join(", "))}</span></li>`).join("");
    return `<div class="bp-market">
      <p class="small"><b>What competitors sell</b> · ${esc(m.total || "?")} TpT results · median $${esc(s.median_price)} · ~${esc(s.median_pages || "?")} pages ·
        ${esc(s.not_no_prep)} of ${esc(s.sample)} top products are crafts, games, centers or digital</p>
      <p class="small">Crowded: ${chip(s.crowded) || "<span class='muted'>none</span>"}</p>
      <p class="small">Nobody sells: ${chip(s.gaps) || "<span class='muted'>none</span>"}</p>
      <details><summary class="small">Top products</summary><ul class="bp-top">${top}</ul></details>
    </div>`;
  }

  function renderHtml(b) {
    const r = b.render;
    if (!r) return "";
    const acts = b.activities || [];
    const thumbs = acts.some(a => a.thumb)
      ? `<div class="bp-thumbs">${acts.map((a, i) => a.thumb
          ? `<figure><img loading="lazy" src="${esc(a.thumb)}" alt="page ${i + 1}" title="${esc((i + 1) + ". " + (a.title || "") + " (" + (a.type || "") + ")")}"><figcaption>${i + 1}</figcaption></figure>` : "").join("")}</div>` : "";
    const sw = (r.swaps || []).filter(s => s.ok);
    const swaps = sw.length
      ? `<details><summary class="small">${esc(sw.length)} page(s) swapped by the test render</summary><ul class="small">${sw.map(s =>
          `<li>page ${esc(s.page)}: ${esc(s.from)} → ${esc(s.to)} <span class="muted">(${esc(String(s.why || "").slice(0, 140))})</span></li>`).join("")}</ul></details>` : "";
    if (r.state === "passed") {
      return `<p class="hint ok">Test render: all ${esc(r.pages)} pages and answer keys drawn and checked (layout, content, grade).</p>${thumbs}${swaps}`;
    }
    return `<p class="hint warn">Test render failed: ${esc((r.problems || []).slice(0, 2).join(" · "))}</p>${swaps}`;
  }

  function renderSummary(d) {
    const r = d.render;
    if (!r) return "";
    if (r.state === "off") return `<p class="hint muted">Test render is switched off (OW_TEST_RENDER=0); pages are checked during the build.</p>`;
    if (r.state === "error") return `<p class="hint warn">Test render could not run (${esc(r.error || "")}). These plans are not drawn yet; the build still checks every page.</p>`;
    const dropped = d.dropped || [];
    const none = !(d.blueprints || []).length
      ? `<p class="hint warn">No plan passed the test render, so there is nothing to approve. Click Plan again.</p>` : "";
    const list = dropped.length
      ? `<details class="bp-dropped"><summary class="small">${esc(dropped.length)} plan(s) dropped by the test render</summary><ul class="small">${dropped.map(b =>
          `<li><b>${esc(b.name || "")}</b>: ${esc(((b.render || {}).problems || []).slice(0, 3).join(" · "))}</li>`).join("")}</ul></details>` : "";
    const t = r.seconds ? ` in ${esc(Math.round(r.seconds))} s` : "";
    return `${none}<p class="small muted">Test render${t}: ${esc(r.passed || 0)} plan(s) passed, ${esc(r.dropped || 0)} dropped, ${esc(r.swaps || 0)} page swap(s).</p>${list}`;
  }

  function planHtml(o, b, chosen) {
    const rows = (b.activities || []).map((a, i) =>
      `<tr><td>${i + 1}</td><td>${esc(a.title)}</td><td class="muted">${esc(a.skill)}</td><td><code>${esc(a.type)}</code></td><td class="muted">${esc(a.art || "")}</td></tr>`).join("");
    const probs = (b.problems || []).length
      ? `<p class="hint warn">Checks: ${esc(b.problems.slice(0, 3).join(" · "))}</p>` : `<p class="hint ok">Passes the grade, variety and catalogue checks.</p>`;
    const retyped = (b.retyped || []).length ? `<p class="hint muted">${esc(b.retyped.length)} page type(s) corrected to ones the builder has.</p>` : "";
    const on = chosen === b.key;
    const blocked = b.ok !== true || (b.problems || []).length > 0 || Boolean(b.render) && b.render.state !== "passed";   // only plans that passed the test render can be approved
    return `<div class="bp-card${on ? " is-chosen" : ""}">
      <div class="bp-head"><b>${esc(b.key)} · ${esc(b.name)}</b>${on ? ` <span class="gtag">chosen</span>` : ""}${!blocked && b.smart ? ` <span class="gtag">Smart ${esc(b.smart.score)}/10</span>` : ""}</div>
      ${!blocked && b.smart ? `<p class="small muted">Intent ${esc(b.smart.intent)}/3 · Advantage ${esc(b.smart.advantage)}/2.5 · Education ${esc(b.smart.education)}/2 · Variety ${esc(b.smart.variety)}/1.5 · Appeal ${esc(b.smart.appeal)}/1</p>` : ""}
      <p class="small">${esc(b.focus || "")}</p>
      <p class="small muted">${esc(b.why_it_wins || "")}</p>
      <p class="small">${esc((b.types || []).length)} page types · pictures: ${esc((b.theme_art || []).join(", "))}</p>
      <details><summary class="small">The ${esc((b.activities || []).length)} pages</summary>
        <table class="bp-table"><tbody>${rows}</tbody></table></details>
      ${renderHtml(b)}${probs}${retyped}
      <button type="button" class="btn btn-sm ${on ? "btn-secondary" : "btn-primary"}" data-bp-choose="${esc(o.id)}" data-key="${esc(b.key)}"${on || blocked ? " disabled" : ""}>${on ? "Chosen" : "Choose " + esc(b.key)}</button>
    </div>`;
  }

  function controls(o, d) {
    const auto = o.bp_auto !== false && (d.auto !== false);
    const pref = o.bp_preferred || d.preferred || "smart";
    const building = /Building|Queued/.test(o.status || "");
    if (building && o.chosen_blueprint) return "";
    return `<div class="bp-auto">
      <label class="small"><input type="checkbox" data-bp-auto="${esc(o.id)}"${auto ? " checked" : ""}> Auto-build</label>
      <label class="small">Selection <select data-bp-pref="${esc(o.id)}">${["smart", "A", "B", "C"].map(k => `<option value="${k}"${k === pref ? " selected" : ""}>${k === "smart" ? "Smart · best ≥ 8/10" : k}</option>`).join("")}</select></label>
      <span class="hint">${auto
        ? (pref === "smart" ? "Builds the highest valid score ≥ 8/10. Retries once, then stops for review." : "Uses plan " + esc(pref) + " first, then a valid alternative. No Smart threshold.")
        : "Auto-build is off. Choose a plan, then click Build."}</span>
    </div>`;
  }

  function html(o) {
    if (exempt(o)) return "";
    const d = cache[o.id] || { state: o.blueprints_state || "none" };
    const busy = /Building|Queued/.test(o.status || "");
    if (d.state === "running") {
      return `<div class="bp-box">${controls(o, d)}<p class="small"><span class="spin"></span> Reading the top TpT products for “${esc(o.term)}” and planning three packets, then test-rendering every page and answer key…</p></div>`;
    }
    if (d.state === "ready") {
      const chosen = o.chosen_blueprint || d.chosen;
      const verdict = d.smart_error || (d.smart_winner ? `Top eligible plan: ${d.smart_winner}` : d.smart_retry ? "Second attempt below threshold. Manual review required." : "No eligible Smart score yet.");
      return `<div class="bp-box">${controls(o, d)}<p class="hint">${esc(verdict)}</p>${marketHtml(d.market)}${renderSummary(d)}
        <div class="bp-grid">${(d.blueprints || []).map(b => planHtml(o, b, chosen)).join("")}</div>
        ${busy ? "" : `<button type="button" class="btn btn-sm btn-ghost" data-bp-plan="${esc(o.id)}">Plan again</button>`}</div>`;
    }
    const failed = d.state === "failed" ? `<p class="hint warn">Planning failed: ${esc(d.error || "")}</p>` : "";
    if (busy) return failed ? `<div class="bp-box">${failed}</div>` : "";
    return `<div class="bp-box">${controls(o, d)}${failed}
      <button type="button" class="btn btn-sm btn-primary" data-bp-plan="${esc(o.id)}">Plan 3 blueprints</button>
      <span class="hint">${required(o) ? "Required before this order builds." : "Optional for this order."} Scans what competitors sell for this term, then offers three packets with different skill focuses. Does not use a daily build.</span></div>`;
  }

  async function load(o) {
    try { cache[o.id] = await api("/api/orders/" + o.id + "/blueprints"); }
    catch (e) { /* the card keeps its last view */ }
  }

  async function loadOne(o) {
    if (!o || exempt(o)) return;
    if (!cache[o.id] && (o.blueprints_state || o.chosen_blueprint)) await load(o);
    const el = document.querySelector(`[data-bp="${CSS.escape(o.id)}"]`);
    if (el) el.innerHTML = html(o);
  }

  async function fill(list, expandedIds) {
    const exp = expandedIds instanceof Set ? expandedIds : new Set();
    for (const o of list || []) {
      const d = cache[o.id];
      if (d && (d.started !== o.bp_started || d.auto !== (o.bp_auto !== false) ||
                d.preferred !== (o.bp_preferred || "smart") || d.state !== o.blueprints_state)) delete cache[o.id];
    }
    // Only eagerly fetch blueprints for active/required/expanded cards — avoids a 20+ request storm
    const need = (list || []).filter(o =>
      !exempt(o) && (o.blueprints_state || o.chosen_blueprint) && !cache[o.id]
      && (required(o) || o.blueprints_state === "running" || exp.has(o.id) || o.status === "Building (Hermes)" || o.status === "Queued for build")
    );
    await Promise.all(need.map(load));
    (list || []).forEach(o => {
      const el = document.querySelector(`[data-bp="${CSS.escape(o.id)}"]`);
      if (el) el.innerHTML = html(o);
    });
    clearTimeout(timer);
    const running = (list || []).filter(o => (cache[o.id] || {}).state === "running" || o.blueprints_state === "running");
    const waiting = (list || []).filter(o => {
      const d = cache[o.id] || {};
      return d.state === "ready" && o.bp_auto !== false && !o.chosen_blueprint && !/Building|Queued/.test(o.status || "");
    });
    if (running.length || waiting.length) {
      timer = setTimeout(async () => {
        await Promise.all(running.concat(waiting).map(load));
        if (OW.orders && OW.orders.load) OW.orders.load().catch(() => {});
      }, 6000);
    }
  }

  async function prefs(id) {
    const box = document.querySelector(`[data-bp="${CSS.escape(id)}"]`);
    if (!box) return;
    const autoEl = box.querySelector("[data-bp-auto]");
    const prefEl = box.querySelector("[data-bp-pref]");
    try {
      await api("/api/orders/" + id, "PUT", {
        bp_auto: Boolean(autoEl && autoEl.checked),
        bp_preferred: prefEl ? prefEl.value : "smart",
      });
      delete cache[id];
      if (OW.orders && OW.orders.load) await OW.orders.load();
    } catch (e) { toast(e.message, "error"); }
  }

  async function plan(id) {
    const box = document.querySelector(`[data-bp="${CSS.escape(id)}"]`);
    const autoEl = box && box.querySelector("[data-bp-auto]");
    const prefEl = box && box.querySelector("[data-bp-pref]");
    try {
      cache[id] = await api("/api/orders/" + id + "/blueprints", "POST", {
        auto: autoEl ? autoEl.checked : true,
        preferred: prefEl ? prefEl.value : "smart",
      });
      toast("Planning three blueprints…", "info");
      if (OW.orders && OW.orders.load) await OW.orders.load();
    } catch (e) { toast(e.message, "error"); }
  }

  async function choose(id, key) {
    try {
      await api("/api/orders/" + id + "/blueprints/choose", "POST", { key });
      if (cache[id]) cache[id].chosen = key;
      toast("Blueprint " + key + " chosen. Build when ready.", "ok");
      if (OW.orders && OW.orders.load) await OW.orders.load();
    } catch (e) { toast(e.message, "error"); }
  }

  document.addEventListener("click", e => {
    const p = e.target.closest("[data-bp-plan]");
    if (p) { delete cache[p.dataset.bpPlan]; return plan(p.dataset.bpPlan); }
    const c = e.target.closest("[data-bp-choose]");
    if (c) return choose(c.dataset.bpChoose, c.dataset.key);
  });

  document.addEventListener("change", e => {
    const a = e.target.closest("[data-bp-auto]");
    if (a) return prefs(a.dataset.bpAuto);
    const p = e.target.closest("[data-bp-pref]");
    if (p) return prefs(p.dataset.bpPref);
  });

  OW.blueprints = { fill, loadOne, required, html };
})();