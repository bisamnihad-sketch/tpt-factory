"use strict";

/* Orders: order form + build queue (Hermes builds only). */
(function () {
  const OW = window.OW;
  const { $, $$, esc, api, toast, fmt, dur, gradeClass, GRADES } = OW;

  const STATUSES = ["New", "Queued for build", "Building (Hermes)", "Hermes done", "Needs review", "Hermes failed",
    "Hermes stopped", "In progress", "Done", "Cancelled"];
  const STATUS_TONE = {
    "New": "neutral", "Queued for build": "info", "Building (Hermes)": "active",
    "Hermes done": "ok", "Needs review": "warn", "Hermes failed": "danger", "Hermes stopped": "warn",
    "In progress": "info", "Done": "ok", "Cancelled": "danger",
  };
  const PAGE_COLORS = { pending: "#E7DCCB", art: "#E8A93C", layout: "#5B9BD5", key: "#9B6BD1", done: "#2F7D4F" };

  let editId = null;
  let selected = { K: true };
  let pollTimer = null;
  let polling = false;

  const orders = () => OW.state.orders || [];

  const nogoLabel = r => "NO-GO · " + (/recent[^;]*NO-GO/i.test(r.reason || "") && !/(median|max|total)[^;]*NO-GO/i.test(r.reason || "")
    ? "few recent sales" : "high competition");

  /* ------------------------------------------------------------ form */
  const orderText = (term, grades, pages) =>
    `Build order: term "${term}", grades ${grades.join(", ")}, ${pages} activity pages + ${pages} answer keys`;

  function cur() {
    const bpEl = $("#oblueprint");
    return {
      term: $("#oterm").value.trim(),
      grades: GRADES.filter(g => selected[g]),
      pages: Math.max(0, parseInt($("#opages").value, 10) || 0),
      notes: $("#onotes").value.trim(),
      blueprint_only: Boolean(bpEl && bpEl.checked),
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
    else if (hit && hit.competitor_gaps && hit.competitor_gaps.differentiation_hint) {
      text = (hit.verdict ? hit.verdict + " · " : "") + hit.competitor_gaps.differentiation_hint;
    } else if (!hit && o.term) text = "Custom term (not in the latest pull)";
    warn.textContent = text;
    warn.classList.toggle("warn", bad);

    checkDuplicates(o);

    $("#oadd").disabled = !ok;
    $("#ocopy").disabled = !ok;
    $("#oadd").textContent = editId ? "Save changes" : "Add to queue";
    $("#ocancel").hidden = !editId;
  }

  /* Products already made for this term + grade, in every account. Same term + same grade gives
     nearly the same packet, so the operator should add a twist in the notes or pick another term. */
  let dupKey = "", dupTimer = null;
  function checkDuplicates(o) {
    const el = $("#odup");
    if (!el) return;
    const key = o.term ? o.term.toLowerCase() + "|" + o.grades.join(",") : "";
    if (key === dupKey) return;
    dupKey = key;
    clearTimeout(dupTimer);
    if (!key) { el.hidden = true; el.textContent = ""; return; }
    dupTimer = setTimeout(async () => {
      try {
        const r = await api("/api/orders/similar?term=" + encodeURIComponent(o.term) +
                            "&grades=" + encodeURIComponent(o.grades.join(",")));
        if (key !== dupKey) return;
        if (!r || !r.count) { el.hidden = true; el.textContent = ""; return; }
        const names = (r.mine || []).concat(r.others_list || []);
        const others = r.others_list ? "" : (r.others ? ` (+${r.others} in other stores)` : "");
        el.textContent = `Already made ${r.count}× for this term and grade` +
          (names.length ? ": " + names.slice(0, 4).join(", ") + (names.length > 4 ? "…" : "") : "") + others +
          ". The same term gives a very similar packet: add a twist in the notes (theme, skill focus) or pick another term.";
        el.hidden = false;
      } catch (e) { el.hidden = true; }
    }, 350);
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
    if ($("#oblueprint")) $("#oblueprint").checked = false;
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

  const RESULT_STATES = ["Hermes done", "Needs review", "Hermes failed", "Hermes stopped"];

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
    if (o.status === "Needs review") {
      html += `<p class="note bad">Finished, but the build's own QA did not pass, so it was not sent to Drive. Check the product${r.summary ? " (" + esc(String(r.summary).slice(0, 160)) + ")" : ""} and deliver it from Products, or build again.</p>`;
    }
    if (o.status === "Hermes failed" || o.status === "Hermes stopped") {
      html += `<p class="note bad">${esc(o.status)}: ${esc(String(r.reason || "").slice(0, 240))}</p>`;
    }
    return html;
  }

  /* ------------------------------------------------------------ cards */
  function buildCta(o) {
    const building = o.status === "Building (Hermes)";
    if (building) {
      return `<button type="button" class="btn btn-danger btn-sm" data-hs="${esc(o.id)}">Stop Hermes</button>
        <span class="hint">Running on the studio server.</span>`;
    }
    const r = o.hermes_result || {};
    if (o.status === "Hermes done" && (r.blueprint_ready || o.blueprint_only)) {
      return `<button type="button" class="btn btn-primary btn-sm" data-approve-bp="${esc(o.id)}">Approve Blueprint &amp; Build Full Packet</button>
        <span class="hint">Blueprint + sample page ready. Click to finish all pages &amp; art.</span>`;
    }
    if (o.status === "Queued for build") {
      return `<span class="hint">Queued. Hermes starts when a build slot is free. Plan ${esc(o.chosen_blueprint || o.bp_preferred || "A")}.</span>`;
    }
    if (OW.blueprints && OW.blueprints.required(o)) {
      if (o.bp_auto !== false) {
        return `<button type="button" class="btn btn-primary btn-sm" disabled>Build with Hermes</button>
          <span class="hint">Auto-builds plan ${esc(o.bp_preferred || "A")} after 4 minutes. Turn auto-build off to pick one.</span>`;
      }
      return `<button type="button" class="btn btn-primary btn-sm" disabled>Build with Hermes</button>
        <span class="hint">Choose one of the three blueprints above first.</span>`;
    }
    const again = /^(Hermes (stopped|failed|done)|Needs review)$/.test(o.status || "");
    return `<button type="button" class="btn btn-primary btn-sm" data-h="${esc(o.id)}">${again ? "Build again" : (o.blueprint_only ? "Build Blueprint + 1 Page" : "Build with Hermes")}</button>
      <span class="hint">${o.blueprint_only ? "Stops after plan + sample p4." : "Runs the build on the studio server."}</span>`;
  }

  function orderCard(o) {
    const building = o.status === "Building (Hermes)";
    const tone = STATUS_TONE[o.status] || "neutral";
    const statuses = STATUSES.includes(o.status) ? STATUSES : [o.status, ...STATUSES];
    return `<article class="order-card${building ? " is-building" : ""}" data-id="${esc(o.id)}">
      <header class="order-head">
        <div class="order-title">
          <h3 class="order-term">${esc(o.term)}</h3>
          <div class="order-tags">
            ${(o.grades || []).map(g => `<span class="gtag ${gradeClass(g)}">${esc(g)}</span>`).join("")}
            <span class="order-pages">${esc(o.pages)} + ${esc(o.pages)} pages</span>
            ${o.batch_id ? `<span class="order-pages">batch ${Number(o.batch_seq) + 1}</span>` : ""}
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
      ${o.chosen_blueprint ? `<p class="order-notes"><b>Plan:</b> blueprint ${esc(o.chosen_blueprint)} · ${esc(o.chosen_blueprint_name || "")}</p>` : ""}
      <div class="order-meta">
        <span>Created ${esc(fmt(o.created))}</span>
      </div>
      ${hermesInfo(o)}
      <div class="bp-slot" data-bp="${esc(o.id)}">${OW.blueprints ? OW.blueprints.html(o) : ""}</div>
      <div class="build-row" data-build="${esc(o.id)}">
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
    if (OW.blueprints) OW.blueprints.fill(list);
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

  /* ------------------------------------------------------------ batch (up to 5) */
  let batchRows = [{ term: "", grade: "K", pages: 20, notes: "" }];
  let termOptions = [];

  function termList() {
    const rows = (OW.state.terms && OW.state.terms.rows) || [];
    const seen = new Set();
    const out = [];
    rows.forEach(r => {
      const t = (r.term || "").trim();
      if (!t || seen.has(t.toLowerCase())) return;
      seen.add(t.toLowerCase());
      out.push(t);
    });
    return out;
  }

  function renderBatch() {
    const host = $("#batchRows");
    if (!host) return;
    termOptions = termList();
    host.innerHTML = batchRows.map((row, i) => {
      const opts = termOptions.map(t =>
        `<option value="${esc(t)}"${t === row.term ? " selected" : ""}>${esc(t)}</option>`).join("");
      return `<div class="batch-row">
      <label class="field-wrap"><span class="label">Term ${i + 1}</span>
        <select class="field" data-batch="term" data-i="${i}">
          <option value="">Choose a term</option>${opts}
        </select></label>
      <label class="field-wrap"><span class="label">Grade</span>
        <select class="field" data-batch="grade" data-i="${i}">
          ${GRADES.map(g => `<option value="${esc(g)}"${g === row.grade ? " selected" : ""}>${esc(g)}</option>`).join("")}
        </select></label>
      <label class="field-wrap"><span class="label">Pages</span>
        <input class="field" type="number" min="1" max="30" data-batch="pages" data-i="${i}" value="${esc(row.pages)}"></label>
      <label class="field-wrap"><span class="label">Notes</span>
        <input class="field" type="text" data-batch="notes" data-i="${i}" value="${esc(row.notes)}" placeholder="optional"></label>
      <button type="button" class="btn btn-ghost btn-sm" data-batch-del="${i}" aria-label="Remove term ${i + 1}">Remove</button>
    </div>`;
    }).join("");
    const add = $("#batchAdd");
    if (add) add.disabled = batchRows.length >= 5;
  }

  function onBatchInput(e) {
    const el = e.target.closest("[data-batch]");
    if (!el) return;
    const row = batchRows[Number(el.dataset.i)];
    if (!row) return;
    if (el.dataset.batch === "pages") row.pages = Math.max(1, Math.min(30, parseInt(el.value, 10) || 1));
    else row[el.dataset.batch] = el.value;
  }

  async function submitBatch() {
    const items = batchRows.filter(r => r.term).map(r => ({
      term: r.term, grades: [r.grade], pages: r.pages, notes: r.notes,
    }));
    if (!items.length) return toast("Choose at least one term", "warn");
    if (items.length > 5) return toast("5 terms is the limit", "warn");
    const go = await OW.confirm({
      title: "Queue these builds?",
      body: `Queue ${items.length} order${items.length === 1 ? "" : "s"} on Plan A? Each plans its blueprint, then starts when a slot is free, 10 minutes after the previous one started.`,
      ok: "Queue builds",
    });
    if (!go) return;
    try {
      const r = await api("/api/orders/batch", "POST", { items });
      const n = (r.orders || []).length;
      const bad = (r.errors || []).length;
      toast(bad ? `Queued ${n}. ${bad} blueprint${bad === 1 ? "" : "s"} did not start.` : `Queued ${n}. Plan A will auto-build.`, bad ? "warn" : "ok");
      batchRows = [{ term: "", grade: "K", pages: 20, notes: "" }];
      renderBatch();
      await loadQueue();
    } catch (x) {
      toast(x.message, "error");
    }
  }

  /* ------------------------------------------------------------ init */
  function init() {
    $("#ogr").addEventListener("click", e => {
      const b = e.target.closest("[data-g]");
      if (!b) return;
      selected[b.dataset.g] = !selected[b.dataset.g];
      renderForm();
    });

    ["#oterm", "#opages", "#onotes", "#oblueprint"].forEach(sel => {
      const el = $(sel);
      if (el) el.addEventListener("input", renderForm);
      if (el) el.addEventListener("change", renderForm);
    });

    $("#oadd").addEventListener("click", submitForm);
    $("#ocopy").addEventListener("click", () => {
      if ($("#otext").classList.contains("empty")) return toast("Nothing to copy yet", "warn");
      OW.copy($("#otext").textContent);
    });
    $("#ocancel").addEventListener("click", () => { resetForm(); toast("Edit cancelled", "info"); });
    $("#otodisc").addEventListener("click", () => OW.showPanel("discover"));
    $("#batchAdd").addEventListener("click", () => {
      if (batchRows.length >= 5) return toast("5 terms is the limit", "warn");
      batchRows.push({ term: "", grade: "K", pages: 20, notes: "" });
      renderBatch();
    });
    $("#batchGo").addEventListener("click", submitBatch);
    $("#batchRows").addEventListener("input", onBatchInput);
    $("#batchRows").addEventListener("change", onBatchInput);
    $("#batchRows").addEventListener("click", e => {
      const b = e.target.closest("[data-batch-del]");
      if (!b) return;
      batchRows.splice(Number(b.dataset.batchDel), 1);
      if (!batchRows.length) batchRows.push({ term: "", grade: "K", pages: 20, notes: "" });
      renderBatch();
    });

    renderBatch();
    if (OW.data && OW.data.loadTerms) OW.data.loadTerms().then(() => renderBatch()).catch(() => {});

    $("#qb").addEventListener("click", async e => {
      const btn = e.target.closest("button");
      if (!btn) return;
      if (btn.hasAttribute("data-approve-bp")) {
        const oid = btn.dataset.approveBp;
        try {
          await api("/api/orders/" + oid, "PUT", { blueprint_only: false });
          const r = await api("/api/orders/" + oid + "/hermes", "POST", {});
          toast(r.ok ? "Blueprint approved — building full packet" : r.error, r.ok ? "ok" : "error");
          await loadQueue();
        } catch (err) { toast(err.message, "error"); }
        return;
      }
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
      if (OW.data && OW.data.loadTerms) OW.data.loadTerms().then(() => renderBatch()).catch(() => {});
      if (!orders().some(o => o.status === "Building (Hermes)")) loadQueue().catch(() => {});
    });

    renderForm();
    return loadQueue();
  }

  OW.orders = {
    init,
    load: loadQueue,
    refresh: renderOrders,
    setTerm,
    onTerms: () => { renderForm(); renderBatch(); },
    orderText,
  };
})();
