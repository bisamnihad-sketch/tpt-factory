"use strict";

/* Orders: order form + build queue with an explicit "Build with: Hermes | Rossini" choice. */
(function () {
  const OW = window.OW;
  const { $, $$, esc, api, toast, fmt, dur, gradeClass, GRADES, store } = OW;

  const STATUSES = ["New", "Sent to Rossini", "Queued for build", "Building (Hermes)", "Hermes done", "Hermes failed",
    "Hermes stopped", "In progress", "Done", "Cancelled"];
  const STATUS_TONE = {
    "New": "neutral", "Sent to Rossini": "info", "Building (Hermes)": "active",
    "Hermes done": "ok", "Hermes failed": "danger", "Hermes stopped": "warn",
    "In progress": "info", "Done": "ok", "Cancelled": "danger",
  };
  const PAGE_COLORS = { pending: "#E7DCCB", art: "#E8A93C", layout: "#5B9BD5", key: "#9B6BD1", done: "#2F7D4F" };

  let editId = null;
  let selected = { K: true };
  let pollTimer = null;
  let polling = false;
  const buildMode = store.get("ow.buildMode", {}) || {};

  const orders = () => OW.state.orders || [];
  const webhook = () => OW.state.webhook || { configured: false, url: "", key_saved: false };

  const nogoLabel = r => "NO-GO · " + (/recent[^;]*NO-GO/i.test(r.reason || "") && !/(median|max|total)[^;]*NO-GO/i.test(r.reason || "")
    ? "few recent sales" : "high competition");

  /* ------------------------------------------------------------ form */
  const orderText = (term, grades, pages) =>
    `Build order: term "${term}", grades ${grades.join(", ")}, ${pages} activity pages + ${pages} answer keys`;

  function cur() {
    return {
      term: $("#oterm").value.trim(),
      grades: GRADES.filter(g => selected[g]),
      pages: Math.max(0, parseInt($("#opages").value, 10) || 0),
      notes: $("#onotes").value.trim(),
    };
  }

  function hitFor(term) {
    return OW.discover && OW.discover.rowFor ? OW.discover.rowFor(term) : null;
  }

  function renderForm() {
    $("#ogr").innerHTML = GRADES.map(g =>
      `<button type="button" class="chip${selected[g] ? " on" : ""}" data-g="${esc(g)}" aria-pressed="${Boolean(selected[g])}">${esc(g)}</button>`).join("");

    const o = cur();
    const ok = Boolean(o.term && o.grades.length && o.pages > 0);

    // the term itself is picked in Discover; this row only displays it
    const termEl = $("#otermv");
    termEl.textContent = o.term || "No term chosen yet";
    termEl.classList.toggle("none", !o.term);
    $("#otodisc").textContent = o.term ? "Change term →" : "Choose in Discover →";

    const preview = $("#otext");
    preview.textContent = ok
      ? orderText(o.term, o.grades, o.pages) + (o.notes ? " · notes: " + o.notes : "")
      : (o.term ? "Choose at least one grade and a page count." : "Pick a term in Discover, then grades and pages.");
    preview.classList.toggle("empty", !ok);

    const hit = hitFor(o.term);
    const warn = $("#owarn");
    let text = "", bad = false;
    if (hit && hit.blocked) { text = "Blocked · banned topic: " + hit.blocked; bad = true; }
    else if (hit && hit.verdict === "NO-GO") { text = nogoLabel(hit) + " — you can still build it"; bad = true; }
    else if (!hit && o.term) text = "Custom term (not in the latest pull)";
    warn.textContent = text;
    warn.classList.toggle("warn", bad);

    $("#oadd").disabled = !ok;
    $("#ocopy").disabled = !ok;
    $("#oadd").textContent = editId ? "Save changes" : "Add to queue";
    $("#ocancel").hidden = !editId;
  }

  function setTerm(term, grade) {
    editId = null;
    $("#oterm").value = term || "";
    if (grade && GRADES.includes(grade)) selected = { [grade]: true };
    renderForm();
  }

  function resetForm() {
    editId = null;
    $("#oterm").value = "";
    $("#onotes").value = "";
    $("#opages").value = 20;
    selected = { K: true };
    renderForm();
  }

  async function submitForm() {
    const o = cur();
    if (!o.term) return toast("Choose a term in Discover first", "warn");
    if (!o.grades.length || !o.pages) return toast("Pick at least one grade and a page count", "warn");
    const hit = hitFor(o.term);
    if (hit && hit.verdict === "NO-GO") {
      const go = await OW.confirm({
        title: "Build a NO-GO term?",
        body: `“${esc(o.term)}” is ${esc(nogoLabel(hit))}. Build it anyway?`,
        ok: "Build anyway",
      });
      if (!go) return;
    }
    try {
      if (editId) await api("/api/orders/" + editId, "PUT", o);
      else await api("/api/orders", "POST", o);
      toast(editId ? "Order saved" : "Added to the queue", "ok");
      resetForm();
      await loadQueue();
    } catch (x) {
      toast(x.message, "error");
    }
  }

  /* ------------------------------------------------------------ progress */
  function pbar(o) {
    const p = o.hermes_progress;
    if (!p || p.mode === "error") return "";
    // a stopped build keeps its last progress numbers; showing them reads as live
    if (o.status === "Hermes stopped" || o.status === "Cancelled") return "";
    const state = p.state === "done" ? "is-done" : p.state === "failed" ? "is-failed" : "is-building";
    const pct = Math.max(0, Math.min(100, Number(p.percent) || 0));
    let html = `<div class="prog ${state}">
      <div class="prog-head">
        <span class="prog-pct">${pct}%</span>
        <span class="prog-count">${p.done_pages} of ${p.total_pages} pages</span>
        ${p.elapsed_s != null ? `<span class="prog-elapsed">${dur(p.elapsed_s)} elapsed</span>` : ""}
      </div>
      <div class="track" role="progressbar" aria-label="Build progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}"><span class="fill" style="width:${pct}%"></span></div>
      <div class="prog-step">${esc(p.current_step || "")}${p.current_item ? ` <span class="prog-item">— ${esc(p.current_item)}</span>` : ""}</div>`;

    if (p.mode === "estimated") html += `<div class="prog-note">estimated from files</div>`;
    if (p.pages) {
      const chips = p.pages.map(x => {
        const colour = p.state === "done" ? PAGE_COLORS.done : (PAGE_COLORS[x.status] || PAGE_COLORS.pending);
        return `<span title="${esc(x.label)}: ${esc(x.status)}" style="background:${colour}"></span>`;
      }).join("");
      const legend = p.state === "building"
        ? `<div class="plegend">${["pending", "art", "layout", "key", "done"].map(key => `<em><i style="background:${PAGE_COLORS[key]}"></i>${key}</em>`).join("")}</div>`
        : "";
      html += `<div class="pchips-wrap"><div class="pchips">${chips}</div>${legend}</div>`;
    }
    return html + `</div>`;
  }

  const RESULT_STATES = ["Hermes done", "Hermes failed", "Hermes stopped"];

  function hermesInfo(o) {
    const r = o.hermes_result || {};
    // a build can fail before it ever gets a pid: the reason and the log matter most then
    if (!o.hermes_pid && !RESULT_STATES.includes(o.status)) return "";
    const meta = o.hermes_pid
      ? `Hermes PID ${esc(o.hermes_pid)} · started ${esc(fmt(o.hermes_started))}`
      : esc(o.status);
    let html = (o.hermes_pid ? pbar(o) : "") + `<div class="run-row">
      <span class="run-meta">${meta}</span>
      <a class="link" href="/api/orders/${esc(o.id)}/hermes/log" target="_blank" rel="noopener">View log ↗</a>
    </div>`;
    if (o.status === "Hermes done") {
      html += `<p class="note ok">Done${r.output_folder ? ": " + esc(r.output_folder) : ""}${r.summary ? " — " + esc(String(r.summary).slice(0, 200)) : ""}</p>`;
    }
    if (o.status === "Hermes failed" || o.status === "Hermes stopped") {
      html += `<p class="note bad">${esc(o.status)}: ${esc(String(r.reason || "").slice(0, 240))}</p>`;
    }
    return html;
  }

  /* ------------------------------------------------------------ cards */
  const modeFor = o => buildMode[o.id] || (o.sent_at || o.status === "Sent to Rossini" ? "rossini" : "hermes");

  function buildCta(o) {
    const building = o.status === "Building (Hermes)";
    const mode = modeFor(o);
    if (building) {
      return `<button type="button" class="btn btn-danger btn-sm" data-hs="${esc(o.id)}">Stop Hermes</button>
        <span class="hint">Running on the studio server.</span>`;
    }
    if (mode === "hermes") {
      const again = /^Hermes (stopped|failed|done)$/.test(o.status || "");
      return `<button type="button" class="btn btn-primary btn-sm" data-h="${esc(o.id)}">${again ? "Build again" : "Build with Hermes"}</button>
        <span class="hint">Runs the build on the studio server.</span>`;
    }
    if (webhook().configured) {
      return `<button type="button" class="btn btn-primary btn-sm" data-x="${esc(o.id)}">Send to Rossini</button>
        <span class="hint">Sends the order to your webhook.</span>`;
    }
    if (!OW.me || OW.me.role !== "owner") {
      return `<div class="inline-alert">
        <span>Rossini isn’t connected yet — the studio owner manages the webhook.</span>
      </div>`;
    }
    return `<div class="inline-alert">
        <span>Rossini isn’t connected yet — no webhook URL and sender key saved.</span>
        <button type="button" class="btn btn-secondary btn-sm" data-gosettings>Set up webhook</button>
      </div>`;
  }

  function orderCard(o) {
    const building = o.status === "Building (Hermes)";
    const mode = modeFor(o);
    const tone = STATUS_TONE[o.status] || "neutral";
    const statuses = STATUSES.includes(o.status) ? STATUSES : [o.status, ...STATUSES];
    return `<article class="order-card${building ? " is-building" : ""}" data-id="${esc(o.id)}">
      <header class="order-head">
        <div class="order-title">
          <h3 class="order-term">${esc(o.term)}</h3>
          <div class="order-tags">
            ${(o.grades || []).map(g => `<span class="gtag ${gradeClass(g)}">${esc(g)}</span>`).join("")}
            <span class="order-pages">${esc(o.pages)} + ${esc(o.pages)} pages</span>
            <span class="order-id">#${esc(o.id)}</span>
          </div>
        </div>
        <div class="order-status">
          <label class="label" for="st-${esc(o.id)}">Status</label>
          <select class="field field-sm status-select tone-${tone}" id="st-${esc(o.id)}" data-s="${esc(o.id)}">
            ${statuses.map(s => `<option value="${esc(s)}"${s === o.status ? " selected" : ""}>${esc(s)}</option>`).join("")}
          </select>
        </div>
      </header>
      ${o.notes ? `<p class="order-notes">${esc(o.notes)}</p>` : ""}
      <div class="order-meta">
        <span>Created ${esc(fmt(o.created))}</span>
        ${o.sent_at ? `<span>Sent ${esc(fmt(o.sent_at))}</span>` : ""}
      </div>
      ${o.last_error ? `<p class="note bad">Send failed: ${esc(o.last_error)}</p>` : ""}
      ${hermesInfo(o)}
      <div class="build-row" data-build="${esc(o.id)}">
        <div class="build-pick">
          <span class="build-label">Build with</span>
          <div class="seg seg-sm" role="group" aria-label="Build with for ${esc(o.term)}">
            <button type="button" class="${mode === "hermes" ? "on" : ""}" data-pick="hermes" data-for="${esc(o.id)}" aria-pressed="${mode === "hermes"}">Hermes</button>
            <button type="button" class="${mode === "rossini" ? "on" : ""}" data-pick="rossini" data-for="${esc(o.id)}" aria-pressed="${mode === "rossini"}">Rossini</button>
          </div>
        </div>
        <div class="build-cta">${buildCta(o)}</div>
      </div>
      <footer class="order-actions">
        <button type="button" class="btn btn-sm btn-ghost" data-c="${esc(o.id)}">Copy</button>
        <button type="button" class="btn btn-sm btn-ghost" data-e="${esc(o.id)}">Edit</button>
        <button type="button" class="btn btn-sm btn-danger" data-d="${esc(o.id)}">Delete</button>
      </footer>
    </article>`;
  }

  function renderOrders() {
    const list = orders().slice().reverse();
    $("#qb").innerHTML = list.length
      ? list.map(orderCard).join("")
      : `<div class="empty">
          <strong>The queue is empty.</strong>
          <span>Add an order above, or pick a term in Search terms and press “Order”.</span>
        </div>`;
    $("#qcount").textContent = orders().length ? orders().length + (orders().length === 1 ? " order" : " orders") : "";
  }

  /* ------------------------------------------------------------ loading + polling */
  async function loadQueue() {
    OW.state.orders = await api("/api/orders");
    renderOrders();
    schedulePoll();
  }

  async function pollHermes() {
    if (polling) return;
    polling = true;
    try {
      const building = orders().filter(o => o.status === "Building (Hermes)");
      await Promise.all(building.map(o => api("/api/orders/" + o.id + "/hermes/status").catch(() => null)));
    } finally {
      polling = false;
    }
    await loadQueue().catch(() => {});
  }

  const ACTIVE = ["Building (Hermes)", "Queued for build"];

  function schedulePoll() {
    clearTimeout(pollTimer);
    const building = orders().filter(o => ACTIVE.includes(o.status));
    if (!building.length) return;
    pollTimer = setTimeout(pollHermes, building.some(o => !o.hermes_progress) ? 2000 : 5000);
  }

  /* ------------------------------------------------------------ actions */
  async function setStatus(id, status) {
    try {
      await api("/api/orders/" + id, "PUT", { status });
      const o = orders().find(x => x.id === id);
      if (o) o.status = status;
      renderOrders();
      schedulePoll();
      toast("Status saved", "ok");
    } catch (x) {
      toast(x.message, "error");
    }
  }

  function editOrder(id) {
    const o = orders().find(x => x.id === id);
    if (!o) return;
    editId = o.id;
    $("#oterm").value = o.term;
    $("#opages").value = o.pages;
    $("#onotes").value = o.notes || "";
    selected = {};
    (o.grades || []).forEach(g => { selected[g] = true; });
    renderForm();
    const form = $("#oterm");
    form.scrollIntoView({ block: "center", behavior: "smooth" });
    form.focus({ preventScroll: true });
    toast("Editing “" + o.term + "”", "info");
  }

  async function sendToRossini(id) {
    if (!webhook().configured) {
      OW.showPanel("settings");
      toast("Set up the Rossini webhook first", "error");
      return;
    }
    try {
      const r = await api("/api/orders/" + id + "/send", "POST", {});
      if (r.ok) toast("Sent to Rossini (HTTP " + r.status + ")", "ok");
      else if (r.error === "not configured") { await ensureWebhook(true); OW.showPanel("settings"); toast("Set up the Rossini webhook first", "error"); }
      else toast("Send failed: " + (r.status ? "HTTP " + r.status + " " + (r.response || "") : r.error), "error");
    } catch (x) {
      toast(x.message, "error");
    }
    await loadQueue().catch(() => {});
  }

  async function buildWithHermes(id) {
    const o = orders().find(x => x.id === id);
    const go = await OW.confirm({
      title: "Build with Hermes?",
      body: `Start the build for “${esc(o ? o.term : "this order")}”? It will use your Google image credits.`,
      ok: "Start build",
    });
    if (!go) return;
    try {
      const r = await api("/api/orders/" + id + "/hermes", "POST", {});
      toast(r.ok ? "Hermes started (PID " + r.pid + ")" : "Could not start: " + r.error, r.ok ? "ok" : "error");
    } catch (x) {
      toast(x.message, "error");
    }
    await loadQueue().catch(() => {});
  }

  async function stopHermes(id) {
    const go = await OW.confirm({
      title: "Stop this Hermes build?",
      body: "The build stops and the order is marked “Hermes stopped”. Partial files stay in the build folder.",
      ok: "Stop build",
      danger: true,
    });
    if (!go) return;
    try {
      const r = await api("/api/orders/" + id + "/hermes/stop", "POST", {});
      toast(r.ok ? "Hermes stopped" : r.error, r.ok ? "ok" : "error");
    } catch (x) {
      toast(x.message, "error");
    }
    await loadQueue().catch(() => {});
  }

  async function deleteOrder(id) {
    const o = orders().find(x => x.id === id);
    const go = await OW.confirm({
      title: "Delete this order?",
      body: `“${esc(o ? o.term : id)}” is removed from the queue. The order file is not kept.`,
      ok: "Delete",
      danger: true,
    });
    if (!go) return;
    try {
      await api("/api/orders/" + id, "DELETE");
      toast("Order deleted", "ok");
      await loadQueue();
    } catch (x) {
      toast(x.message, "error");
    }
  }

  async function ensureWebhook(force) {
    if (!force && OW.state.webhook) return OW.state.webhook;
    // The webhook belongs to the studio owner; asking as a seller only earns a 403.
    if (!OW.me || OW.me.role !== "owner") {
      OW.state.webhook = { configured: false, url: "", key_saved: false };
      renderOrders();
      return OW.state.webhook;
    }
    try { OW.state.webhook = await api("/api/webhook"); } catch (e) { /* keep previous */ }
    renderOrders();
    return OW.state.webhook;
  }

  /* ------------------------------------------------------------ init */
  function init() {
    $("#ogr").addEventListener("click", e => {
      const b = e.target.closest("[data-g]");
      if (!b) return;
      selected[b.dataset.g] = !selected[b.dataset.g];
      renderForm();
    });

    ["#oterm", "#opages", "#onotes"].forEach(sel => $(sel).addEventListener("input", renderForm));

    $("#oadd").addEventListener("click", submitForm);
    $("#ocopy").addEventListener("click", () => {
      if ($("#otext").classList.contains("empty")) return toast("Nothing to copy yet", "warn");
      OW.copy($("#otext").textContent);
    });
    $("#ocancel").addEventListener("click", () => { resetForm(); toast("Edit cancelled", "info"); });
    $("#otodisc").addEventListener("click", () => OW.showPanel("discover"));

    $("#qb").addEventListener("click", e => {
      const btn = e.target.closest("button");
      if (!btn) return;
      if (btn.hasAttribute("data-pick")) {
        const id = btn.dataset.for;
        buildMode[id] = btn.dataset.pick;
        store.set("ow.buildMode", buildMode);
        renderOrders();
        return;
      }
      if (btn.hasAttribute("data-gosettings")) { OW.showPanel("settings"); return; }
      if (btn.hasAttribute("data-x")) return sendToRossini(btn.dataset.x);
      if (btn.hasAttribute("data-h")) return buildWithHermes(btn.dataset.h);
      if (btn.hasAttribute("data-hs")) return stopHermes(btn.dataset.hs);
      if (btn.hasAttribute("data-c")) {
        const o = orders().find(x => x.id === btn.dataset.c);
        if (o) OW.copy(orderText(o.term, o.grades, o.pages) + (o.notes ? " · notes: " + o.notes : ""));
        return;
      }
      if (btn.hasAttribute("data-e")) return editOrder(btn.dataset.e);
      if (btn.hasAttribute("data-d")) return deleteOrder(btn.dataset.d);
    });

    $("#qb").addEventListener("change", e => {
      const sel = e.target.closest("select[data-s]");
      if (sel) setStatus(sel.dataset.s, sel.value);
    });

    document.addEventListener("ow:panel", e => {
      if (e.detail !== "orders") return;
      if (!orders().some(o => o.status === "Building (Hermes)")) loadQueue().catch(() => {});
    });

    renderForm();
    return (async () => {
      await ensureWebhook();
      await loadQueue();
    })();
  }

  OW.orders = {
    init,
    load: loadQueue,
    refresh: renderOrders,
    setTerm,
    onTerms: () => renderForm(),
    ensureWebhook,
    orderText,
  };
})();
