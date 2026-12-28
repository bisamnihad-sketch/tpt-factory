"use strict";

/* Orders: order form + live 6-stage pipeline + compact searchable queue. */
(function () {
  const OW = window.OW;
  const { $, $$, esc, api, toast, fmt, shortDate, dur, gradeClass, debounce, GRADES } = OW;

  const STATUSES = ["New", "Queued for build", "Building (Hermes)", "Paused", "Hermes done", "Needs review", "Hermes failed",
    "Hermes stopped", "In progress", "Done", "Cancelled"];
  const STATUS_TONE = {
    "New": "neutral", "Queued for build": "info", "Building (Hermes)": "active", "Paused": "warn",
    "Hermes done": "ok", "Needs review": "warn", "Hermes failed": "danger", "Hermes stopped": "warn",
    "In progress": "info", "Done": "ok", "Cancelled": "danger",
  };
  const PAGE_COLORS = { pending: "#d5d9e0", art: "#e8a93c", layout: "#3b82f6", key: "#8b5cf6", done: "#168a5b" };
  const FALLBACK_STAGES = [
    { id: "plan", label: "Plan & content" },
    { id: "art", label: "Art" },
    { id: "layout", label: "Layout & draft" },
    { id: "pagecheck", label: "Page QA & PDF" },
    { id: "marketing", label: "Marketing" },
    { id: "finalize", label: "Listing & QA" },
  ];

  let editId = null;
  let selected = { K: true };
  let pollTimer = null;
  let elapsedTimer = null;
  let polling = false;
  let lastQueueReloadAt = 0;
  let curFilter = "all";
  let curSearch = "";
  const expandedIds = new Set();
  let slotCap = null;            // latest /api/queue-status aggregate (counts only)
  let slotTimer = null;
  let seenQueuedIds = null;      // null until the first orders load, so old queued orders never toast
  const busyToasted = new Set(); // orders already announced as queued behind full build spots

  const orders = () => OW.state.orders || [];
  const isActiveStatus = st => st === "Building (Hermes)" || st === "Queued for build" || st === "Paused";
  const isAttentionStatus = st => ["Needs review", "Hermes failed", "Hermes stopped", "New"].includes(st);
  const isDoneStatus = st => st === "Hermes done" || st === "Done";

  const nogoLabel = r => "NO-GO · " + (/recent[^;]*NO-GO/i.test(r.reason || "") && !/(median|max|total)[^;]*NO-GO/i.test(r.reason || "")
    ? "few recent sales" : "high competition");

  function durShort(s) {
    if (s == null || isNaN(s)) return "";
    s = Math.max(0, Math.round(s));
    if (s < 60) return s + "s";
    const m = Math.floor(s / 60), rem = s % 60;
    return m >= 60 ? `${Math.floor(m / 60)}h ${m % 60}m` : `${m}m ${rem}s`;
  }

  /* ------------------------------------------------------------ collapsible forms */
  function setOrderFormOpen(open) {
    const card = $("#orderFormCard");
    const btn = $("#toggleOrderForm");
    if (card) card.hidden = !open;
    if (btn) btn.setAttribute("aria-expanded", open ? "true" : "false");
    if (open) setBatchFormOpen(false);
  }

  function setBatchFormOpen(open) {
    const card = $("#batchCard");
    const btn = $("#toggleBatchForm");
    if (card) card.hidden = !open;
    if (btn) btn.setAttribute("aria-expanded", open ? "true" : "false");
    if (open) setOrderFormOpen(false);
  }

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

    const termEl = $("#otermv");
    termEl.textContent = o.term || "No term chosen yet";
    termEl.classList.toggle("none", !o.term);
    $("#otodisc").textContent = o.term ? "Change term" : "Choose in Discover";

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
    checkCapacity(o);

    $("#oadd").disabled = !ok;
    $("#ocopy").disabled = !ok;
    $("#oadd").textContent = editId ? "Save changes" : "Add to queue";
    $("#ocancel").hidden = !editId;
  }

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
          ". Add a twist in the notes (theme, skill focus) or pick another term.";
        el.hidden = false;
      } catch (e) { el.hidden = true; }
    }, 350);
  }

  let capKey = "", capTimer = null, lastCap = null;
  function checkCapacity(o) {
    const el = $("#ocap");
    if (!el) return;
    const key = (o.term && o.grades.length && o.pages > 0)
      ? o.term.toLowerCase() + "|" + o.grades.join(",") + "|" + o.pages
      : "";
    if (key === capKey) return;
    capKey = key;
    lastCap = null;
    clearTimeout(capTimer);
    if (!key) { el.hidden = true; el.innerHTML = ""; return; }
    capTimer = setTimeout(async () => {
      try {
        const r = await api("/api/orders/capacity?term=" + encodeURIComponent(o.term) +
                            "&grades=" + encodeURIComponent(o.grades.join(",")) +
                            "&pages=" + encodeURIComponent(o.pages));
        if (key !== capKey) return;
        lastCap = r;
        if (!r || r.ok) { el.hidden = true; el.innerHTML = ""; return; }
        el.innerHTML = `${esc(r.warning)} ` +
          `<button type="button" class="btn btn-secondary btn-sm" id="ocapFix" data-max="${Number(r.max_pages)}">Use ${Number(r.max_pages)} pages</button>`;
        el.hidden = false;
      } catch (e) { el.hidden = true; }
    }, 250);
  }

  function setTerm(term, grade) {
    editId = null;
    $("#oterm").value = term || "";
    if (grade && GRADES.includes(grade)) selected = { [grade]: true };
    renderForm();
    setOrderFormOpen(true);
    const card = $("#orderFormCard");
    if (card) card.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }

  function resetForm(closeAfter = false) {
    editId = null;
    $("#oterm").value = "";
    $("#onotes").value = "";
    $("#opages").value = 20;
    if ($("#oblueprint")) $("#oblueprint").checked = false;
    selected = { K: true };
    renderForm();
    if (closeAfter) setOrderFormOpen(false);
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
    if (lastCap && !lastCap.ok && Number(lastCap.pages) === Number(o.pages)) {
      const goCap = await OW.confirm({
        title: "Exceeds activity variety capacity",
        body: `${esc(lastCap.warning)} Reduce pages to ${Number(lastCap.max_pages)} or queue anyway?`,
        ok: "Queue anyway",
      });
      if (!goCap) return;
    }
    try {
      let created = null;
      if (editId) await api("/api/orders/" + editId, "PUT", o);
      else created = await api("/api/orders", "POST", o);
      if (editId) toast("Order saved", "ok");
      else if (created && created.blueprints_state === "running") toast("Added to queue — planning blueprints", "ok");
      else toast("Added to the queue", "ok");
      resetForm(true);
      await loadQueue();
    } catch (x) {
      toast(x.message, "error");
    }
  }

  /* ------------------------------------------------------------ live pipeline stepper */
  function stepperHtml(p, orderStatus) {
    const stages = (p && Array.isArray(p.stages) && p.stages.length)
      ? p.stages
      : FALLBACK_STAGES.map((s, idx) => ({
          ...s,
          status: orderStatus === "Hermes done" ? "done" : (idx === 0 ? "active" : "pending"),
          detail: "",
          elapsed_s: null,
        }));

    return `<ol class="stepper" aria-label="Build pipeline stages">${stages.map(s => {
      const icon = s.status === "done"
        ? `<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>`
        : s.status === "warn"
        ? "!"
        : `<span class="step-pulse"></span>`;
      const meta = [s.detail, s.elapsed_s != null ? durShort(s.elapsed_s) : ""].filter(Boolean).join(" · ");
      return `<li class="step-item is-${esc(s.status)}">
        <span class="step-dot" aria-hidden="true">${icon}</span>
        <span class="step-meta">
          <span class="step-lbl">${esc(s.label)}</span>
          ${meta ? `<span class="step-sub">${esc(meta)}</span>` : ""}
        </span>
      </li>`;
    }).join("")}</ol>`;
  }

  function pbar(o) {
    const p = o.hermes_progress;
    if (!p || p.mode === "error") return "";
    if (o.status === "Hermes stopped" || o.status === "Cancelled") return "";
    const state = p.state === "done" ? "is-done" : p.state === "failed" ? "is-failed" : "is-building";
    const pct = Math.max(0, Math.min(100, Number(p.percent) || 0));
    const unit = p.unit || "pages";
    const elapsedVal = o.status === "Building (Hermes)" && o.hermes_started
      ? Math.max(0, Math.floor((Date.now() - new Date(o.hermes_started).getTime()) / 1000))
      : p.elapsed_s;

    let html = `<div class="prog ${state}">
      ${stepperHtml(p, o.status)}
      <div class="prog-head">
        <span class="prog-pct">${pct}%</span>
        <span class="prog-count">${esc(p.done_pages)} of ${esc(p.total_pages)} ${esc(unit)}</span>
        ${elapsedVal != null ? `<span class="prog-elapsed" data-elapsed-id="${esc(o.id)}" data-started="${esc(o.status === "Building (Hermes)" ? (o.hermes_started || "") : "")}">${dur(elapsedVal)} elapsed</span>` : ""}
      </div>
      <div class="track" role="progressbar" aria-label="Build progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}"><span class="fill" style="width:${pct}%"></span></div>
      <div class="prog-step">${esc(p.current_step || "")}${p.current_item ? ` <span class="prog-item">— ${esc(p.current_item)}</span>` : ""}</div>`;

    if (p.pages && p.pages.length) {
      const chips = p.pages.map(x => {
        const colour = p.state === "done" ? PAGE_COLORS.done : (PAGE_COLORS[x.status] || PAGE_COLORS.pending);
        return `<span title="${esc(x.label)}: ${esc(x.status)}" style="background:${colour}"></span>`;
      }).join("");
      html += `<details class="pchips-details"><summary class="small muted">Page map (${p.pages.length} tracked units)</summary><div class="pchips-wrap"><div class="pchips">${chips}</div></div></details>`;
    }
    return html + `</div>`;
  }

  const RESULT_STATES = ["Hermes done", "Needs review", "Hermes failed", "Hermes stopped"];

  function hermesInfo(o) {
    const r = o.hermes_result || {};
    if (!o.hermes_pid && !RESULT_STATES.includes(o.status)) return "";
    const meta = o.hermes_pid
      ? `Build PID ${esc(o.hermes_pid)} · started ${esc(fmt(o.hermes_started))}`
      : esc(OW.statusLabel(o.status));
    let html = (o.hermes_pid ? `<div data-progress="${esc(o.id)}">${pbar(o)}</div>` : "") + `<div class="run-row">
      <span class="run-meta">${meta}</span>
      <a class="link" href="/api/orders/${esc(o.id)}/hermes/log" target="_blank" rel="noopener">View log</a>
    </div>`;
    if (o.status === "Hermes done") {
      html += `<p class="note ok">Done${r.output_folder ? ": " + esc(r.output_folder) : ""}${r.summary ? " — " + esc(OW.plain(String(r.summary).slice(0, 200))) : ""}</p>`;
    }
    if (o.status === "Needs review") {
      html += `<p class="note bad">Finished, but QA did not pass. Check the product${r.summary ? " (" + esc(OW.plain(String(r.summary).slice(0, 160))) + ")" : ""} in Products, or rebuild.</p>`;
    }
    if (o.status === "Hermes failed" || o.status === "Hermes stopped") {
      html += `<p class="note bad">${esc(OW.statusLabel(o.status))}: ${esc(OW.plain(String(r.reason || "").slice(0, 240)))}</p>`;
    }
    return html;
  }

  /* ------------------------------------------------------------ build-slot capacity */
  function spotWord(n) { return n === 1 ? "build spot" : "build spots"; }

  function queuePosOf(o) {
    const n = Number(o && o.queue_position);
    if (n > 0) return n;
    const mine = (slotCap && Array.isArray(slotCap.mine)) ? slotCap.mine.find(m => m.id === o.id) : null;
    return mine && Number(mine.position) > 0 ? Number(mine.position) : 0;
  }

  function queuedLine(o) {
    const pos = queuePosOf(o);
    const max = slotCap && Number(slotCap.max_concurrent) > 0 ? Number(slotCap.max_concurrent) : 0;
    const head = pos ? `Queued (#${pos} in line)` : "Queued";
    if (max) return `${head} — waiting for one of the ${max} ${spotWord(max)} to open`;
    return `${head} — starts automatically as soon as a build spot opens`;
  }

  function busyToastText(pos, cap) {
    const max = cap && Number(cap.max_concurrent) > 0 ? Number(cap.max_concurrent) : 2;
    const where = pos ? ` (#${pos} in line)` : "";
    return `All ${max} ${spotWord(max)} ${max === 1 ? "is" : "are"} busy right now — your build is queued${where} and will start automatically as soon as a spot opens.`;
  }

  function renderSlotBanner() {
    const el = $("#slotBanner");
    if (!el) return;
    const cap = slotCap;
    if (!cap || !cap.slots_full) {
      el.hidden = true;
      el.innerHTML = "";
      return;
    }
    const max = Number(cap.max_concurrent) || Number(cap.running_builds) || 2;
    const waiting = Number(cap.queued_builds) || 0;
    const waitTxt = waiting > 0
      ? ` ${waiting} build${waiting === 1 ? " is" : "s are"} waiting in line.`
      : "";
    el.hidden = false;
    el.innerHTML = `<span class="slot-banner-dot" aria-hidden="true"></span><div class="slot-banner-text">`
      + `<strong>All ${esc(max)} ${spotWord(max)} ${max === 1 ? "is" : "are"} currently busy</strong>`
      + `<span> — new builds will wait in line and start automatically as soon as a spot opens.${esc(waitTxt)}</span></div>`;
  }

  async function refreshSlotStatus() {
    try {
      slotCap = await api("/api/queue-status");
    } catch (e) {
      return;
    }
    renderSlotBanner();
  }

  function noteAutoQueued(list) {
    const queuedNow = new Set((list || []).filter(o => o.status === "Queued for build").map(o => o.id));
    if (seenQueuedIds === null) {
      seenQueuedIds = queuedNow;
      return;
    }
    for (const o of list || []) {
      if (o.status !== "Queued for build" || seenQueuedIds.has(o.id) || busyToasted.has(o.id)) continue;
      if (slotCap && slotCap.slots_full) {
        busyToasted.add(o.id);
        toast(busyToastText(queuePosOf(o), slotCap), "warn");
      }
    }
    seenQueuedIds = queuedNow;
  }

  function scheduleSlotPoll() {
    clearTimeout(slotTimer);
    if (document.hidden) { slotTimer = setTimeout(scheduleSlotPoll, 15000); return; }
    slotTimer = setTimeout(async () => {
      await refreshSlotStatus();
      // keep queued positions fresh even when this account has nothing building
      if (orders().some(o => o.status === "Queued for build")) await loadQueue().catch(() => {});
      scheduleSlotPoll();
    }, 8000);
  }

  /* ------------------------------------------------------------ cards & rows */
  function buildCta(o) {
    const building = o.status === "Building (Hermes)";
    if (building) {
      return `<button type="button" class="btn btn-danger btn-sm" data-hs="${esc(o.id)}">Stop build</button>
        <span class="hint">Running on studio server</span>`;
    }
    const r = o.hermes_result || {};
    if (o.status === "Hermes done" && (r.blueprint_ready || o.blueprint_only)) {
      return `<button type="button" class="btn btn-primary btn-sm" data-approve-bp="${esc(o.id)}">Approve Blueprint &amp; Build Full Packet</button>
        <span class="hint">Blueprint + sample page ready.</span>`;
    }
    if (o.status === "Queued for build") {
      return `<button type="button" class="btn btn-danger btn-sm" data-hs="${esc(o.id)}">Cancel queued build</button>
        <span class="hint">${esc(queuedLine(o))} · Plan ${esc(o.chosen_blueprint || o.bp_preferred || "A")}.</span>`;
    }
    if (OW.blueprints && OW.blueprints.required(o)) {
      if (o.bp_auto !== false) {
        return `<button type="button" class="btn btn-primary btn-sm" disabled>Build</button>
          <span class="hint">${!o.bp_preferred || o.bp_preferred === "smart" ? "Smart auto-build · minimum 8/10" : "Auto-build · preferred " + esc(o.bp_preferred)}</span>`;
      }
      return `<button type="button" class="btn btn-primary btn-sm" disabled>Build</button>
        <span class="hint">Choose a blueprint first.</span>`;
    }
    const again = /^(Hermes (stopped|failed|done)|Needs review)$/.test(o.status || "");
    return `<button type="button" class="btn btn-primary btn-sm" data-h="${esc(o.id)}">${again ? "Build again" : (o.blueprint_only ? "Build Blueprint + 1 Page" : "Build")}</button>`;
  }

  function activeCard(o) {
    const building = o.status === "Building (Hermes)";
    const tone = STATUS_TONE[o.status] || "info";
    return `<article class="order-card active-card${building ? " is-building" : " is-queued"}" data-id="${esc(o.id)}">
      <header class="order-head">
        <div class="order-title">
          <div class="order-title-top">
            <span class="badge badge-${tone === "active" ? "active" : "info"}">${esc(building ? "Building now" : (queuePosOf(o) ? "Queued #" + queuePosOf(o) : "Queued"))}</span>
            <h3 class="order-term">${esc(o.term)}</h3>
          </div>
          <div class="order-tags">
            ${(o.grades || []).map(g => `<span class="gtag ${gradeClass(g)}">${esc(g)}</span>`).join("")}
            <span class="order-pages">${esc(o.pages)} + ${esc(o.pages)} pp</span>
            ${o.chosen_blueprint ? `<span class="order-pages">Plan ${esc(o.chosen_blueprint)}${o.chosen_blueprint_name ? " · " + esc(o.chosen_blueprint_name) : ""}</span>` : ""}
            <span class="order-id">#${esc(o.id)}</span>
          </div>
        </div>
        <div class="active-head-actions">
          <a class="btn btn-sm btn-ghost" href="/api/orders/${esc(o.id)}/hermes/log" target="_blank" rel="noopener">Log</a>
          <button type="button" class="btn btn-danger btn-sm" data-hs="${esc(o.id)}">${building ? "Stop" : "Cancel"}</button>
        </div>
      </header>
      ${building
        ? (o.hermes_pid ? `<div data-progress="${esc(o.id)}">${pbar(o)}</div>` : `<p class="hint" style="margin-top:10px">Starting build worker…</p>`)
        : `<p class="hint queue-pos" style="margin-top:10px">${esc(queuedLine(o))}.</p>`}
    </article>`;
  }

  function orderCard(o) {
    const open = expandedIds.has(o.id);
    const tone = STATUS_TONE[o.status] || "neutral";
    const statuses = STATUSES.includes(o.status) ? STATUSES : [o.status, ...STATUSES];
    const quickBuild = (!isActiveStatus(o.status) && !(OW.blueprints && OW.blueprints.required(o)))
      ? `<button type="button" class="btn btn-sm btn-secondary" data-h="${esc(o.id)}">${/^(Hermes|Needs review)/.test(o.status || "") ? "Rebuild" : "Build"}</button>`
      : "";

    return `<article class="order-row${open ? " is-open" : ""}" data-id="${esc(o.id)}">
      <div class="order-row-head">
        <button type="button" class="order-row-toggle" data-toggle-order="${esc(o.id)}" aria-expanded="${open ? "true" : "false"}">
          <span class="status-dot tone-${tone}" aria-hidden="true"></span>
          <span class="order-row-main">
            <span class="order-row-title">${esc(o.term)}</span>
            <span class="order-row-sub">
              ${(o.grades || []).map(g => `<span class="gtag ${gradeClass(g)}">${esc(g)}</span>`).join("")}
              <span class="order-pages">${esc(o.pages)}+${esc(o.pages)}p</span>
              ${o.chosen_blueprint_name ? `<span class="order-bp-chip">${esc(o.chosen_blueprint_name)}</span>` : ""}
              <span class="order-id">#${esc(o.id)} · ${esc(shortDate(o.created))}</span>
            </span>
          </span>
        </button>
        <div class="order-row-right">
          <span class="badge badge-${tone === "ok" ? "ok" : tone === "danger" ? "danger" : tone === "warn" ? "warn" : tone === "info" ? "info" : "neutral"}">${esc(o.status === "Queued for build" && queuePosOf(o) ? "Queued (#" + queuePosOf(o) + " in line)" : OW.statusLabel(o.status))}</span>
          ${quickBuild}
          <button type="button" class="btn btn-sm btn-ghost row-chev" data-toggle-order="${esc(o.id)}" aria-label="${open ? "Collapse" : "Expand"} order">${open ? "Hide" : "Details"}</button>
        </div>
      </div>

      ${open ? `<div class="order-row-body">
        <div class="order-detail-top">
          <div class="order-meta">
            <span>Created ${esc(fmt(o.created))}</span>
            ${o.batch_id ? `<span>Batch #${Number(o.batch_seq) + 1}</span>` : ""}
            ${o.chosen_blueprint ? `<span>Plan ${esc(o.chosen_blueprint)}</span>` : ""}
          </div>
          <div class="order-status">
            <label class="label" for="st-${esc(o.id)}">Status</label>
            <select class="field field-sm status-select tone-${tone}" id="st-${esc(o.id)}" data-s="${esc(o.id)}">
              ${statuses.map(s => `<option value="${esc(s)}"${s === o.status ? " selected" : ""}>${esc(OW.statusLabel(s))}</option>`).join("")}
            </select>
          </div>
        </div>
        ${o.notes ? `<p class="order-notes">${esc(o.notes)}</p>` : ""}
        ${hermesInfo(o)}
        <div class="bp-slot" data-bp="${esc(o.id)}">${OW.blueprints ? OW.blueprints.html(o) : ""}</div>
        <div class="build-row" data-build="${esc(o.id)}">
          <div class="build-cta">${buildCta(o)}</div>
          <div class="order-actions">
            <button type="button" class="btn btn-sm btn-ghost" data-c="${esc(o.id)}">Copy</button>
            <button type="button" class="btn btn-sm btn-ghost" data-e="${esc(o.id)}">Edit</button>
            <button type="button" class="btn btn-sm btn-danger" data-d="${esc(o.id)}">Delete</button>
          </div>
        </div>
      </div>` : ""}
    </article>`;
  }

  function updateNavBadge() {
    const activeCount = orders().filter(o => isActiveStatus(o.status)).length;
    const navBadge = $("#navActiveBuilds");
    const mobBadge = $("#mobileActiveBadge");
    if (navBadge) {
      navBadge.textContent = activeCount ? String(activeCount) : "";
      navBadge.hidden = !activeCount;
    }
    if (mobBadge) {
      mobBadge.textContent = activeCount ? `${activeCount} building` : "";
      mobBadge.hidden = !activeCount;
    }
  }

  function updateFilterCounts(all) {
    const counts = {
      all: all.length,
      active: all.filter(o => isActiveStatus(o.status)).length,
      attention: all.filter(o => isAttentionStatus(o.status)).length,
      done: all.filter(o => isDoneStatus(o.status)).length,
    };
    const labels = { all: "All", active: "Active", attention: "Needs action", done: "Done" };
    const setKpi = (id, v) => { const el = $(id); if (el) el.textContent = String(v); };
    setKpi("#okActive", counts.active);
    setKpi("#okAttention", counts.attention);
    setKpi("#okDone", counts.done);
    setKpi("#okTotal", counts.all);
    $$("#ordFilters button").forEach(b => {
      const f = b.dataset.of;
      b.classList.toggle("on", f === curFilter);
      b.setAttribute("aria-pressed", f === curFilter ? "true" : "false");
      b.textContent = `${labels[f] || f} (${counts[f] ?? 0})`;
    });
  }

  function renderOrders() {
    const all = orders().slice().reverse();
    updateNavBadge();
    updateFilterCounts(all);

    const activeList = all.filter(o => isActiveStatus(o.status));
    const qActive = $("#qActive");
    if (qActive) {
      qActive.hidden = !activeList.length;
      qActive.innerHTML = activeList.length
        ? `<div class="active-head"><h2 class="subhead">Live pipeline</h2><span class="muted small mono">${activeList.length} active</span></div>`
          + activeList.map(activeCard).join("")
        : "";
    }

    const q = curSearch.trim().toLowerCase();
    const list = all.filter(o => {
      if (curFilter === "all" && isActiveStatus(o.status)) return false;
      if (curFilter === "active" && !isActiveStatus(o.status)) return false;
      if (curFilter === "attention" && !isAttentionStatus(o.status)) return false;
      if (curFilter === "done" && !isDoneStatus(o.status)) return false;
      if (q) {
        const hay = `${o.term || ""} ${(o.grades || []).join(" ")} ${o.id || ""} ${o.chosen_blueprint_name || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    const qb = $("#qb");
    if (qb) {
      qb.innerHTML = list.length
        ? list.map(orderCard).join("")
        : `<div class="empty">
            <strong>${all.length ? "No matching orders" : "The queue is empty."}</strong>
            <span>${all.length ? "Try clearing your filter or search query." : "Add an order above, or pick a term in Discover."}</span>
          </div>`;
    }
    const qcnt = $("#qcount");
    if (qcnt) qcnt.textContent = list.length ? `${list.length} shown` : "0 shown";
    if (OW.blueprints) OW.blueprints.fill(list.filter(o => expandedIds.has(o.id) || OW.blueprints.required(o) || o.blueprints_state === "running"), expandedIds);
    syncElapsedTimer();
  }

  /* ------------------------------------------------------------ zero-lag polling */
  function syncElapsedTimer() {
    const hasBuilding = orders().some(o => o.status === "Building (Hermes)" && o.hermes_started);
    if (hasBuilding && !elapsedTimer) {
      elapsedTimer = setInterval(() => {
        $$("[data-elapsed-id][data-started]").forEach(el => {
          const started = el.dataset.started;
          if (!started) return;
          const sec = Math.max(0, Math.floor((Date.now() - new Date(started).getTime()) / 1000));
          el.textContent = dur(sec) + " elapsed";
        });
      }, 1000);
    } else if (!hasBuilding && elapsedTimer) {
      clearInterval(elapsedTimer);
      elapsedTimer = null;
    }
  }

  async function loadQueue() {
    const [list] = await Promise.all([
      api("/api/orders"),
      refreshSlotStatus(),
    ]);
    OW.state.orders = list;
    lastQueueReloadAt = Date.now();
    noteAutoQueued(orders());
    renderOrders();
    renderSlotBanner();
    schedulePoll();
  }

  async function pollHermes() {
    if (polling) return;
    polling = true;
    let statusChanged = false;
    try {
      const building = orders().filter(o => o.status === "Building (Hermes)");
      const queued = orders().filter(o => o.status === "Queued for build");

      if (building.length) {
        const resList = await Promise.all(
          building.map(o => api("/api/orders/" + o.id + "/hermes/status").then(r => ({ id: o.id, r })).catch(() => null))
        );
        for (const item of resList) {
          if (!item || !item.r) continue;
          const idx = orders().findIndex(x => x.id === item.id);
          if (idx < 0) continue;
          const prev = orders()[idx];
          const updatedOrder = item.r.order ? { ...item.r.order, hermes_progress: item.r.progress || item.r.order.hermes_progress } : { ...prev, hermes_progress: item.r.progress };
          if (updatedOrder.status !== prev.status) {
            statusChanged = true;
          }
          orders()[idx] = updatedOrder;
          // Patch ONLY the progress block inside the active card — zero DOM thrashing
          $$(`[data-progress="${CSS.escape(item.id)}"]`).forEach(slot => {
            slot.innerHTML = pbar(updatedOrder);
          });
        }
      }

      if (statusChanged || (queued.length && Date.now() - lastQueueReloadAt > 6000)) {
        await loadQueue().catch(() => {});
      }
    } finally {
      polling = false;
      schedulePoll();
    }
  }

  function schedulePoll() {
    clearTimeout(pollTimer);
    const active = orders().filter(o => isActiveStatus(o.status));
    if (!active.length) return;
    const building = active.some(o => o.status === "Building (Hermes)");
    pollTimer = setTimeout(pollHermes, building ? 2500 : 6000);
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
    setOrderFormOpen(true);
    const form = $("#orderFormCard");
    if (form) form.scrollIntoView({ block: "nearest", behavior: "smooth" });
    toast("Editing “" + o.term + "”", "info");
  }

  async function buildWithHermes(id) {
    const o = orders().find(x => x.id === id);
    const go = await OW.confirm({
      title: "Start this build?",
      body: `Start the build for “${esc(o ? o.term : "this order")}”? It will use your Google image credits.`,
      ok: "Start build",
    });
    if (!go) return;
    try {
      const r = await api("/api/orders/" + id + "/hermes", "POST", {});
      if (r.ok && r.slots_full) {
        busyToasted.add(id);
        toast(busyToastText(r.position, r), "warn");
      } else {
        toast(r.ok ? (r.pid ? "Build started (PID " + r.pid + ")" : (r.position ? "Queued for build (#" + r.position + ")" : "Queued for build")) : "Could not start: " + r.error, r.ok ? "ok" : "error");
      }
    } catch (x) {
      toast(x.message, "error");
    }
    await loadQueue().catch(() => {});
  }

  async function stopHermes(id) {
    const go = await OW.confirm({
      title: "Stop this build?",
      body: "The build stops and the order is marked “Build stopped”. Partial files stay in the build folder.",
      ok: "Stop build",
      danger: true,
    });
    if (!go) return;
    try {
      const r = await api("/api/orders/" + id + "/hermes/stop", "POST", {});
      toast(r.ok ? "Build stopped" : r.error, r.ok ? "ok" : "error");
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
      expandedIds.delete(id);
      toast("Order deleted", "ok");
      await loadQueue();
    } catch (x) {
      toast(x.message, "error");
    }
  }

  /* ------------------------------------------------------------ batch (up to 5) */
  let batchRows = [];

  function renderBatch() {
    const host = $("#batchRows");
    if (!host) return;
    if (!batchRows.length) {
      host.innerHTML = '<p class="hint">No terms yet. Pick up to 5 in Discover, then press Set in Orders.</p>';
      return;
    }
    host.innerHTML = batchRows.map((row, i) => `<div class="batch-row">
      <div class="field-wrap"><span class="label">Term ${i + 1}</span>
        <span class="picked-term">${esc(row.term)}</span></div>
      <label class="field-wrap"><span class="label">Grade</span>
        <select class="field" data-batch="grade" data-i="${i}">
          ${GRADES.map(g => `<option value="${esc(g)}"${g === row.grade ? " selected" : ""}>${esc(g)}</option>`).join("")}
        </select></label>
      <label class="field-wrap"><span class="label">Pages</span>
        <input class="field" type="number" min="1" max="30" data-batch="pages" data-i="${i}" value="${esc(row.pages)}"></label>
      <label class="field-wrap"><span class="label">Notes</span>
        <input class="field" type="text" data-batch="notes" data-i="${i}" value="${esc(row.notes)}" placeholder="optional"></label>
      <button type="button" class="btn btn-ghost btn-sm" data-batch-del="${i}" aria-label="Remove term ${i + 1}">Remove</button>
    </div>`).join("");
  }

  function setBatch(items) {
    batchRows = (items || []).slice(0, 5).filter(it => it && it.term).map(it => ({
      term: String(it.term).trim(),
      grade: GRADES.includes(it.grade) ? it.grade : "K",
      pages: 20,
      notes: "",
    }));
    renderBatch();
    setBatchFormOpen(true);
    const card = $("#batchCard");
    if (card) card.scrollIntoView({ block: "nearest", behavior: "smooth" });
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
      body: `Queue ${items.length} order${items.length === 1 ? "" : "s"} with Smart auto-build? Minimum 8/10. One retry, then manual review. Starts are 10 minutes apart.`,
      ok: "Queue builds",
    });
    if (!go) return;
    try {
      const r = await api("/api/orders/batch", "POST", { items });
      const n = (r.orders || []).length;
      const bad = (r.errors || []).length;
      toast(bad ? `Queued ${n}. ${bad} blueprint${bad === 1 ? "" : "s"} did not start.` : `Queued ${n}. Smart auto-build enabled.`, bad ? "warn" : "ok");
      batchRows = [];
      renderBatch();
      setBatchFormOpen(false);
      await loadQueue();
    } catch (x) {
      toast(x.message, "error");
    }
  }

  async function handleOrderClick(e) {
    const toggleBtn = e.target.closest("[data-toggle-order]");
    if (toggleBtn && !e.target.closest("button:not([data-toggle-order])")) {
      const oid = toggleBtn.dataset.toggleOrder;
      if (expandedIds.has(oid)) expandedIds.delete(oid);
      else expandedIds.add(oid);
      renderOrders();
      if (expandedIds.has(oid) && OW.blueprints && OW.blueprints.loadOne) {
        const o = orders().find(x => x.id === oid);
        if (o) OW.blueprints.loadOne(o);
      }
      return;
    }
    const btn = e.target.closest("button");
    if (!btn) return;
    if (btn.hasAttribute("data-approve-bp")) {
      const oid = btn.dataset.approveBp;
      try {
        await api("/api/orders/" + oid, "PUT", { blueprint_only: false });
        const r = await api("/api/orders/" + oid + "/hermes", "POST", {});
        if (r.ok && r.slots_full) {
          busyToasted.add(oid);
          toast(busyToastText(r.position, r), "warn");
        } else {
          toast(r.ok ? "Blueprint approved — building full packet" : r.error, r.ok ? "ok" : "error");
        }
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

    if ($("#toggleOrderForm")) $("#toggleOrderForm").addEventListener("click", () => {
      const card = $("#orderFormCard");
      setOrderFormOpen(card ? card.hidden : true);
    });
    if ($("#closeOrderForm")) $("#closeOrderForm").addEventListener("click", () => resetForm(true));
    if ($("#toggleBatchForm")) $("#toggleBatchForm").addEventListener("click", () => {
      const card = $("#batchCard");
      setBatchFormOpen(card ? card.hidden : true);
    });
    if ($("#closeBatchForm")) $("#closeBatchForm").addEventListener("click", () => setBatchFormOpen(false));

    if ($("#ocap")) {
      $("#ocap").addEventListener("click", e => {
        const b = e.target.closest("#ocapFix");
        if (!b) return;
        $("#opages").value = Number(b.dataset.max) || 12;
        renderForm();
      });
    }

    $("#oadd").addEventListener("click", submitForm);
    $("#ocopy").addEventListener("click", () => {
      if ($("#otext").classList.contains("empty")) return toast("Nothing to copy yet", "warn");
      OW.copy($("#otext").textContent);
    });
    $("#ocancel").addEventListener("click", () => { resetForm(true); toast("Edit cancelled", "info"); });
    $("#otodisc").addEventListener("click", () => OW.showPanel("discover"));
    $("#batchAdd").addEventListener("click", () => OW.showPanel("discover"));
    $("#batchGo").addEventListener("click", submitBatch);
    $("#batchRows").addEventListener("input", onBatchInput);
    $("#batchRows").addEventListener("change", onBatchInput);
    $("#batchRows").addEventListener("click", e => {
      const b = e.target.closest("[data-batch-del]");
      if (!b) return;
      batchRows.splice(Number(b.dataset.batchDel), 1);
      renderBatch();
    });

    if ($("#ordFilters")) {
      $("#ordFilters").addEventListener("click", e => {
        const b = e.target.closest("button[data-of]");
        if (!b) return;
        curFilter = b.dataset.of;
        renderOrders();
      });
    }
    if ($("#ordSearch")) {
      $("#ordSearch").addEventListener("input", debounce(e => {
        curSearch = e.target.value || "";
        renderOrders();
      }, 120));
    }

    renderBatch();
    if (OW.data && OW.data.loadTerms) OW.data.loadTerms().then(() => renderBatch()).catch(() => {});

    $("#qb").addEventListener("click", handleOrderClick);
    if ($("#qActive")) $("#qActive").addEventListener("click", handleOrderClick);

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
    scheduleSlotPoll();
    return loadQueue();
  }

  OW.orders = {
    init,
    load: loadQueue,
    refresh: renderOrders,
    setTerm,
    setBatch,
    onTerms: () => { renderForm(); renderBatch(); },
    orderText,
  };
})();
