"use strict";

/* Discover — live market research table imported from tpt.merchflow.cloud.
   Same columns, badges and controls as the studio console's Discover view:
   #, live search term, class, demand, competition, score, confidence,
   sales (est), actions — plus mode tabs, exact-phrase seed search, TPT-order
   preservation in live mode and 100-row paging.

   Data: GET /api/terms (shared research snapshot, already enriched by the
   term-check extension). Exact-phrase pulls use POST /api/explore, which is
   owner-only; every other signed-in user filters the shared snapshot. */
(function () {
  const OW = window.OW;
  const { $, $$, esc, api, toast, fmt, gradeClass, debounce } = OW;

  const PAGE = 100;
  const SAMPLE_DEPTH = 24;              // page-1 browse listings per sampled term
  const S = {
    mode: "live",         // "live" = TPT order preserved, "opportunities" = curated
    raw: [],              // /api/terms rows
    seed: "",             // exact phrase that produced seedRows
    seedRows: null,       // rows returned by /api/explore for that phrase
    q: "",                // local substring filter
    page: PAGE,
    sortKey: null,
    sortDir: -1,
    loadedAt: 0,
    pulled: null,
    loading: false,
    best: "",
    picked: [],       // up to 5 {term, grade} chosen for the Orders batch
  };

  /* ------------------------------------------------------------ mapping */
  const isSeasonal = r => r.grade === "Seasonal";
  const hasEvidence = r => r.total != null || r.med_reviews != null || !!r.verdict;

  function confidence(r) {
    if (!hasEvidence(r)) return null;
    const sample = Number(r.sample) || 0;
    let c = sample ? Math.min(1, sample / SAMPLE_DEPTH) : 0.4;   // unknown sample = thin
    if (r.stale) c *= 0.6;                                        // stale evidence counts for less
    return Math.round(c * 100);
  }

  function confTip(r) {
    const bits = [];
    bits.push("page-1 sample " + (r.sample != null ? r.sample : "?") + " of " + SAMPLE_DEPTH + " listings");
    bits.push(r.stale ? "stale" : r.check_failed ? "check failed" : "fresh");
    if (r.checked) bits.push("read " + r.checked);
    if (r.med_reviews != null) bits.push("median " + r.med_reviews + " reviews");
    if (r.max_reviews != null) bits.push("max " + r.max_reviews);
    if (r.med_price != null) bits.push("median $" + Number(r.med_price).toFixed(2));
    if (r.season_window) bits.push(r.season_window);
    if (r.competitor_gaps && r.competitor_gaps.differentiation_hint) bits.push(r.competitor_gaps.differentiation_hint);
    bits.push("formula: min(1, sample/" + SAMPLE_DEPTH + ") × " + (r.stale ? "0.6 stale" : "1 fresh"));
    return bits.join(" · ");
  }

  function healthBadge(r) {
    if (r.blocked) return '<span class="badge badge-danger" title="' + esc("Banned topic: " + r.blocked) + '">Protected brand</span>';
    if (r.verdict === "GO") return '<span class="badge badge-ok" title="' + esc("GO: " + (r.reason || "validated")) + '">GO</span>';
    if (r.verdict === "WATCH") return '<span class="badge badge-warn" title="' + esc("WATCH: " + (r.reason || "validated")) + '">WATCH</span>';
    if (r.verdict) return '<span class="badge badge-info" title="' + esc("Checked with a page-1 Top-10 read: " + (r.reason || "no detail")) + '">' + esc(r.verdict) + '</span>';
    if (r.stale) return '<span class="badge badge-warn" title="The last usable read is older than its freshness window — re-check before trusting it.">Stale</span>';
    if (r.total != null) return '<span class="badge badge-neutral" title="Listings count known, verdict not run yet.">Listings only</span>';
    return '<span class="badge badge-neutral" title="Not checked yet — click Check or Check top unchecked.">No signal</span>';
  }

  function scoreTone(n) { return n >= 70 ? "hi" : n >= 50 ? "mid" : "lo"; }

  function scoreCell(r) {
    if (r.blocked || r.score == null) return '<span class="muted">—</span>';
    const tip = Object.entries(r.score_parts || {}).map(([k, v]) => k.replace(/_/g, " ") + " " + v).join(" · ")
      + (r.season_window ? " · " + r.season_window : "")
      + (r.total == null ? " · listings/reviews unknown, scored neutral 50" : "");
    const n = Math.round(r.score);
    return '<span class="score-chip ' + scoreTone(n) + '" title="' + esc(tip) + '">'
      + '<i style="--w:' + Math.max(4, Math.min(100, n)) + '%" aria-hidden="true"></i><b>' + n + '</b></span>';
  }

  function salesCell(r) {
    return '<span class="muted" title="' + esc("No sales model in this workspace: it tracks listings, reviews and price, not unit sales. "
      + "Queue the term for evidence instead of guessing a number.") + '">&mdash;</span>';
  }

  /* ------------------------------------------------------------ rows */
  function liveRows() {
    const src = S.seedRows && S.seed ? S.seedRows : S.raw.filter(r => r.origin === "top");
    return src.slice().sort((a, b) => (a.rank || 0) - (b.rank || 0));
  }

  function oppRows() {
    return S.raw.filter(r => (S.q ? r.term.includes(S.q) : true));
  }

  function currentRows() {
    let rows = S.mode === "live" ? liveRows() : oppRows();
    if (S.q) rows = rows.filter(r => r.term.includes(S.q));
    if (S.mode === "opportunities" && S.sortKey) {
      const k = S.sortKey === "competition" ? "total" : S.sortKey === "confidence" ? "__conf" : S.sortKey;
      rows = rows.map(r => [r, k === "__conf" ? confidence(r) : r[k]])
        .sort((A, B) => {
          const a = A[1], b = B[1];
          const ea = a == null || a === "", eb = b == null || b === "";
          if (ea || eb) return ea && eb ? 0 : ea ? 1 : -1;
          const c = typeof a === "number" ? a - b : String(a).localeCompare(String(b));
          return c * S.sortDir;
        }).map(x => x[0]);
    }
    return rows;
  }

  /* ------------------------------------------------------------ render */
  function badgeCounts(rows) {
    let checked = 0;
    rows.forEach(r => { if (r.verdict) checked++; });
    return checked;
  }

  function paintMeta() {
    const top = S.raw.filter(r => r.origin === "top").length;
    const checked = badgeCounts(S.raw);
    const stale = S.raw.filter(r => r.stale).length;
    $("#discScan").textContent = S.raw.length + " terms · " + top + " in TPT top list · " + checked + " Top-10 checked"
      + (stale ? " · " + stale + " stale" : "");
  }

  function paintHead() {
    const live = S.mode === "live";
    $("#discTitle").textContent = live ? "TPT Live Suggestions" : "Curated Opportunities";
    $("#discCopyLive").hidden = !live;
    $("#discCopyOpp").hidden = live;
    $("#discSeedLabel").textContent = S.seed ? "seeded “" + S.seed + "”" : "TPT top suggestions";
    $$("#discModes button").forEach(b => {
      const on = b.dataset.m === S.mode;
      b.classList.toggle("on", on);
      b.setAttribute("aria-pressed", on ? "true" : "false");
    });

    const arrow = k => (S.sortKey === k ? '<i aria-hidden="true">' + (S.sortDir === -1 ? "▼" : "▲") + "</i>" : "");
    const sortable = (key, label, num) => {
      if (live) return '<span class="sh' + (num ? " num" : "") + '" aria-hidden="true">' + label + "</span>";
      return '<button type="button" class="sh' + (num ? " num" : "") + (S.sortKey === key ? " on" : "")
        + '" data-sort="' + key + '">' + label + arrow(key) + "</button>";
    };
    $("#discThead").innerHTML = [
      '<span class="sh num" aria-hidden="true">#</span>',
      '<span class="sh" aria-hidden="true">Live search term</span>',
      '<span class="sh" aria-hidden="true">Class</span>',
      sortable("demand", "Demand", true),
      sortable("competition", "Competition", true),
      sortable("score", "Score", false),
      sortable("confidence", "Confidence", true),
      '<span class="sh num" aria-hidden="true">Sales (est)</span>',
      '<span class="th-actions" aria-hidden="true">Actions</span>',
    ].join("");
  }

  // a row with no verdict (or a stale one) can be read from TpT right here
  function rowHtml(r, i) {
    const live = S.mode === "live";
    const rank = r.rank || i + 1;
    const demand = live ? "#" + rank : (r.score_parts && r.score_parts.demand != null ? Math.round(r.score_parts.demand) : "—");
    const conf = confidence(r);
    const picked = S.picked.some(p => p.term.toLowerCase() === String(r.term || "").toLowerCase());
    return '<div class="drow' + (r.blocked ? " is-blocked" : "") + (S.best === r.term ? " is-best" : "") + (picked ? " is-picked" : "") + '" id="disc-' + i + '" data-term="' + esc(r.term) + '">'
      + '<div class="cell c-rank d-rank">' + esc(String(live ? rank : i + 1)) + "</div>"
      + '<div class="cell c-term d-term"><a class="term-name" href="' + esc(r.browse_url || "https://www.teacherspayteachers.com/browse?search=" + encodeURIComponent(r.term)) + '" target="_blank" rel="noopener" title="' + esc(r.term) + '">' + esc(r.term) + "</a>"
      + '<span class="badges">' + healthBadge(r) + "</span></div>"
      + '<div class="cell c-cls d-cls"><span class="gtag ' + gradeClass(r.grade) + '">' + esc(r.grade || "—") + "</span>"
      + (isSeasonal(r) ? "" : "")
      + (r.is_seed ? '<span class="chip" title="Configured seed, not a discovered term">seed</span>' : "") + "</div>"
      + '<div class="cell c-demand d-num" data-label="Demand" title="' + esc(live ? "Position in TPT's own suggestion order — never re-sorted" : "Demand component of the opportunity score (0–100)") + '">' + esc(String(demand)) + "</div>"
      + '<div class="cell c-comp d-num" data-label="Competition" title="Live listing count for this exact phrase">' + (r.total != null ? r.total.toLocaleString() : "—") + "</div>"
      + '<div class="cell c-score d-score" data-label="Score">' + scoreCell(r) + "</div>"
      + '<div class="cell c-conf d-conf' + (conf != null && conf < 50 ? " low" : "") + '" data-label="Confidence" title="' + esc(confTip(r)) + '">' + (conf == null ? "—" : conf + "%") + "</div>"
      + '<div class="cell c-sales d-sales" data-label="Sales (est)">' + salesCell(r) + "</div>"
      + '<div class="cell c-act d-act">'
      + '<button type="button" class="btn btn-sm' + (picked ? " btn-primary" : " btn-secondary") + '"' + (r.blocked ? ' disabled title="Banned topic"' : ' data-pick="' + esc(r.term) + '" data-g="' + esc(r.grade || "") + '"') + ">" + (picked ? "Picked" : "Pick") + "</button>"
      + '<button type="button" class="btn btn-sm btn-secondary"' + (r.blocked ? ' disabled title="Banned topic"' : ' data-q="' + esc(r.term) + '" data-g="' + esc(r.grade || "") + '"') + ">Add to Queue</button>"
      + '<button type="button" class="btn btn-sm btn-ghost" data-check="' + esc(r.term) + '"' + (r.blocked ? " disabled" : "") + ' title="Verify live competition, reviews &amp; Top-3 gaps on TpT">Check</button>'
      + '<button type="button" class="btn btn-sm btn-ghost" data-grades="' + esc(r.term) + '"' + (r.blocked ? " disabled" : "") + ' title="Expand and score across PreK, K, 1st &amp; 2nd Grade">4-Grades</button>'
      + '<button type="button" class="btn btn-sm btn-ghost" data-seed="' + esc(r.term) + '"' + (r.blocked ? " disabled" : "") + ' title="Search TpT for what it suggests for this phrase">Seed</button>'
      + "</div></div>";
  }

  function render() {
    paintHead();
    const rows = currentRows();
    const shown = rows.slice(0, S.page);
    const list = $("#discRows");
    if (!rows.length) {
      const q = S.pendingNew || S.q || "";
      list.innerHTML = '<div class="empty"><strong>No rows match</strong><span>'
        + (q ? "“" + esc(q) + "” is not in the Discover data."
             + (S.pendingNew ? " You can still start an order with it." : " Press Search to start an order with it.")
             : "No TPT top searches captured yet.")
        + "</span>"
        + (S.pendingNew ? '<button type="button" class="btn btn-primary btn-sm" data-create="' + esc(S.pendingNew) + '">Create order for “' + esc(S.pendingNew) + '”</button>' : "")
        + "</div>";
    } else if (S.pendingNew) {
      list.innerHTML = '<div class="notice">No row matches “' + esc(S.pendingNew) + '”. '
        + '<button type="button" class="btn btn-primary btn-sm" data-create="' + esc(S.pendingNew) + '">Create order for “' + esc(S.pendingNew) + '”</button></div>'
        + shown.map(rowHtml).join("");
    } else {
      list.innerHTML = shown.map(rowHtml).join("");
    }
    paintPick();
    $("#discCount").textContent = rows.length ? (shown.length + " of " + rows.length + " shown") : "";
    $("#discMore").innerHTML = rows.length > S.page
      ? '<button type="button" class="btn btn-sm" id="discNext">Next ' + PAGE + " ›</button>"
        + '<button type="button" class="btn btn-sm btn-ghost" id="discAll">Show all ' + rows.length + "</button>"
      : "";
  }

  /* ------------------------------------------------------------ data */
  async function load(force) {
    if (S.loading) return;
    S.loading = true;
    $("#discRows").innerHTML = '<div class="empty"><span>Loading TPT suggestions…</span></div>';
    try {
      const d = await (OW.data ? OW.data.loadTerms(Boolean(force)) : api("/api/terms"));
      S.raw = d.rows || [];
      S.pulled = d.pulled || null;
      S.loadedAt = Date.now();
      if (OW.state) OW.state.terms = d;
      paintMeta();
      render();
    } catch (e) {
      $("#discRows").innerHTML = '<div class="notice error">' + esc(e.message) + "</div>";
      $("#discScan").textContent = "Unavailable";
    } finally {
      S.loading = false;
    }
  }

  function ensure() {
    if (!S.raw.length || Date.now() - S.loadedAt > 60000) load();
    else render();
  }

  // The search box filters the Discover data, and it is also where a phrase that
  // is not in the data enters the flow: it starts an order directly.
  function applySearch(phrase, explicit) {
    const p = (phrase || "").trim();
    S.q = p.toLowerCase();
    S.page = PAGE;
    S.best = "";
    // only an explicit Search/Enter offers to start an order for a missing phrase
    const known = (S.raw || []).some(r => r.term === p.toLowerCase());
    S.pendingNew = explicit && p && !known ? p : "";
    render();
  }

  // typing only narrows the table; the trailing debounce must not wipe an
  // explicit Search that ran a moment earlier
  function filterOnly() {
    const v = $("#discTerm").value.trim();
    S.q = v.toLowerCase();
    S.page = PAGE;
    if (S.pendingNew && S.pendingNew.toLowerCase() !== S.q) S.pendingNew = "";
    render();
  }

  // Seed = run this phrase through TpT's suggestion service and show what comes
  // back in the table. Every signed-in seller may seed (the server caps it per hour).
  async function runSeed(phrase) {
    const p = String(phrase || "").trim();
    if (!p) return;
    $("#discRows").innerHTML = '<div class="empty"><span>Asking TpT for “' + esc(p) + "”…</span></div>";
    try {
      const d = await api("/api/explore", "POST", { keyword: p });
      S.seed = p;
      S.seedRows = d.rows || [];
      S.mode = "live";
      S.page = PAGE;
      S.q = "";
      S.pendingNew = "";
      $("#discTerm").value = p;
      if (!S.seedRows.length) toast("TPT returned no suggestions for that phrase.", "info");
      else toast("Seeded “" + p + "”: " + S.seedRows.length + " suggestions", "ok");
      render();
    } catch (e) {
      toast(e.message, "error");
      S.seed = ""; S.seedRows = null;
      render();
    }
  }

  function paintPick() {
    const bar = $("#discPickBar");
    if (!bar) return;
    if (!S.picked.length) { bar.hidden = true; bar.innerHTML = ""; return; }
    bar.hidden = false;
    bar.innerHTML = "<strong>" + S.picked.length + " of 5 picked.</strong> "
      + S.picked.map(p => esc(p.term)).join(", ")
      + ' <button type="button" class="btn btn-sm btn-primary" id="discPickGo">Set in Orders</button>'
      + ' <button type="button" class="btn btn-sm btn-ghost" id="discPickClear">Clear</button>';
  }

  function togglePick(term, grade) {
    const key = String(term || "").trim().toLowerCase();
    if (!key) return;
    const i = S.picked.findIndex(p => p.term.toLowerCase() === key);
    if (i >= 0) { S.picked.splice(i, 1); render(); return; }
    if (S.picked.length >= 5) return toast("5 terms is the limit. Clear one first.", "warn");
    S.picked.push({ term: String(term).trim(), grade: grade || "" });
    render();
  }

  function sendPicked() {
    if (!S.picked.length) return toast("Pick a term first", "warn");
    if (!OW.orders || typeof OW.orders.setBatch !== "function") return toast("Orders is not ready", "error");
    OW.orders.setBatch(S.picked.slice());
    OW.showPanel("orders");
    toast(S.picked.length + " term" + (S.picked.length === 1 ? "" : "s") + " ready — set grade, pages and notes", "ok");
  }

  function createOrder(term) {
    const p = String(term || "").trim();
    if (!p) return;
    if (OW.orders && typeof OW.orders.setTerm === "function") OW.orders.setTerm(p);
    OW.showPanel("orders");
    toast("Term “" + p + "” set — pick grades and pages", "ok");
  }

  function findBest() {
    const pool = currentRows().filter(r => !r.blocked && r.score != null);
    if (!pool.length) { toast("No scored rows yet — check terms first.", "info"); return; }
    const best = pool.slice().sort((a, b) => b.score - a.score)[0];
    S.best = best.term;
    const idx = currentRows().findIndex(r => r.term === best.term);
    if (idx >= S.page - 1) S.page = Math.ceil((idx + 1) / PAGE) * PAGE;
    render();
    const el = $("#disc-" + idx);
    if (el) { el.scrollIntoView({ block: "center", behavior: "smooth" }); }
    toast("Best opportunity: “" + best.term + "” · score " + Math.round(best.score) + (best.verdict ? " · " + best.verdict : ""), "ok");
  }

  /* ------------------------------------------------------------ events */
  let qTimer = null;

  async function pollCheckQueue() {
    const bar = $("#discQueueBar");
    if (!bar) return;
    try {
      const q = await api("/api/terms/queue");
      if (!q || q.status === "idle") {
        bar.hidden = true;
        return;
      }
      bar.hidden = false;
      const running = q.status === "running";
      const paused = q.status === "paused";
      bar.innerHTML = `<strong>Term Check Queue (${esc(q.status)}):</strong> `
        + `${q.checked || 0} of ${q.total || 0} checked`
        + (q.current ? ` · checking “${esc(q.current)}”` : "")
        + (q.next_in != null && running ? ` · next in ${q.next_in}s` : "")
        + (q.message ? ` · ${esc(q.message)}` : "")
        + ` <span style="margin-left:12px">`
        + (running ? `<button type="button" class="btn btn-sm btn-secondary" data-qcmd="pause">Pause</button> ` : "")
        + (paused ? `<button type="button" class="btn btn-sm btn-primary" data-qcmd="resume">Resume</button> ` : "")
        + ((running || paused) ? `<button type="button" class="btn btn-sm btn-ghost" data-qcmd="stop">Stop</button>` : "")
        + `</span>`;
      if (running) {
        clearTimeout(qTimer);
        qTimer = setTimeout(async () => {
          await pollCheckQueue();
          if (OW.data) OW.data.invalidateTerms();
          await load(true);
        }, 5000);
      }
    } catch (e) {
      bar.hidden = true;
    }
  }

  async function checkSingleTerm(term, btn) {
    if (!term) return;
    const orig = btn ? btn.textContent : "Check";
    if (btn) { btn.disabled = true; btn.textContent = "…"; }
    try {
      const r = await api("/api/terms/check", "POST", { term });
      if (r.ok && r.record) {
        toast(`Checked “${term}”: ${r.record.verdict} (${r.record.total} listings, med ${r.record.med_reviews} rev)`, "ok");
      } else {
        toast(`Check “${term}”: ${r.reason || "no data"}`, "warn");
      }
      if (OW.data) OW.data.invalidateTerms();
      await load(true);
    } catch (e) {
      toast(e.message, "error");
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = orig; }
    }
  }

  async function runGradesMatrix(term, btn) {
    if (!term) return;
    const orig = btn ? btn.textContent : "4-Grades";
    if (btn) { btn.disabled = true; btn.textContent = "…"; }
    toast(`Expanding “${term}” across PreK, K, 1st & 2nd…`, "info");
    try {
      const d = await api("/api/explore/grades", "POST", { term });
      S.seed = d.base + " (4-Grade Matrix)";
      S.seedRows = d.rows || [];
      S.mode = "live";
      S.page = PAGE;
      S.q = "";
      S.pendingNew = "";
      if (OW.data) OW.data.invalidateTerms();
      toast(`Scored 4 grade variants for “${d.base}”`, "ok");
      render();
    } catch (e) {
      toast(e.message, "error");
    } finally {
      if (btn) { btn.disabled = false; btn.textContent = orig; }
    }
  }

  function isOwner() { return !!(OW.me && OW.me.role === "owner"); }

  /* The check queue and the per-row Check button drive one shared TpT scraper and write the
     studio-wide seen_terms.json, so those routes are owner-only. OW.me arrives after an async
     /api/auth/me, so this is applied on ow:me and re-checked at click time. */
  function applyRole() {
    const chk = $("#discCheckBatch");
    if (chk) chk.hidden = !isOwner();
  }
  function ownerOnly(what) {
    if (isOwner()) return true;
    toast("Only the studio owner can " + what + ".", "warn");
    return false;
  }

  function wire() {
    document.addEventListener("ow:panel", e => { if (e.detail === "discover") { ensure(); pollCheckQueue(); } });
    document.addEventListener("ow:me", applyRole);
    applyRole();

    const qBar = $("#discQueueBar");
    if (qBar) {
      qBar.addEventListener("click", async e => {
        const b = e.target.closest("[data-qcmd]");
        if (!b) return;
        if (!ownerOnly("control the check queue")) { await pollCheckQueue(); return; }
        try {
          await api("/api/terms/queue/" + b.dataset.qcmd, "POST", {});
          await pollCheckQueue();
        } catch (err) { toast(err.message, "error"); }
      });
    }

    const chkBtn = $("#discCheckBatch");
    if (chkBtn) {
      chkBtn.addEventListener("click", async () => {
        if (!ownerOnly("check terms live")) return;
        const unchecked = currentRows().filter(r => !r.blocked && (!r.verdict || r.stale)).map(r => r.term).slice(0, 25);
        if (!unchecked.length) { toast("All visible rows are already checked and fresh.", "ok"); return; }
        chkBtn.disabled = true;
        try {
          await api("/api/terms/queue/start", "POST", { terms: unchecked, interval: 20 });
          toast(`Queued ${unchecked.length} terms for background TpT verification`, "ok");
          await pollCheckQueue();
        } catch (e) {
          toast(e.message, "error");
        } finally {
          chkBtn.disabled = false;
        }
      });
    }

    $("#discModes").addEventListener("click", e => {
      const b = e.target.closest("[data-m]");
      if (!b || b.dataset.m === S.mode) return;
      S.mode = b.dataset.m;
      S.page = PAGE;
      S.best = "";
      // a leftover search would filter the other view down to nothing
      S.q = "";
      S.pendingNew = "";
      S.seed = "";
      S.seedRows = null;
      $("#discTerm").value = "";
      render();
    });

    $("#discRefresh").addEventListener("click", async () => {
      const btn = $("#discRefresh");
      btn.disabled = true;
      const orig = btn.textContent;
      btn.textContent = "Pulling TpT…";
      try {
        if (OW.me && OW.me.role === "owner") {
          await api("/api/terms/topsearches/pull", "POST", {}).catch(() => {});
          await api("/api/refresh", "POST", {}).catch(() => {});
        }
        if (OW.data) OW.data.invalidateTerms();
        await load(true);
        toast("Live TpT suggestions refreshed", "ok");
      } catch (e) {
        toast(e.message, "error");
      } finally {
        btn.disabled = false;
        btn.textContent = orig;
      }
    });


    $("#discBest").addEventListener("click", findBest);
    $("#discSearch").addEventListener("click", () => applySearch($("#discTerm").value, true));
    $("#discTopList").addEventListener("click", () => {
      S.mode = "live"; S.page = PAGE; S.seed = ""; S.seedRows = null;
      $("#discTerm").value = ""; applySearch("", false);
    });
    $("#discTerm").addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); applySearch($("#discTerm").value, true); } });
    $("#discTerm").addEventListener("input", debounce(filterOnly, 160));

    $("#discThead").addEventListener("click", e => {
      const b = e.target.closest("[data-sort]");
      if (!b) return;
      const k = b.dataset.sort;
      if (S.sortKey === k) S.sortDir = S.sortDir === -1 ? 1 : -1;
      else { S.sortKey = k; S.sortDir = k === "term" ? 1 : -1; }
      render();
    });

    // A seller has no live-check rights: swallow the per-row Check click before the row handler
    // sees it, rather than letting it round-trip to a 403. Checked at click time because the
    // role arrives after boot.
    document.addEventListener("click", e => {
      if (isOwner()) return;
      const ck = e.target.closest("[data-check]");
      if (!ck) return;
      e.preventDefault(); e.stopPropagation();
      toast("Only the studio owner can check terms live.", "warn");
    }, true);
    $("#discRows").addEventListener("click", e => {
      const pk = e.target.closest("[data-pick]");
      if (pk) { togglePick(pk.dataset.pick, pk.dataset.g); return; }
      const q = e.target.closest("[data-q]");
      if (q) {
        if (OW.orders && typeof OW.orders.setTerm === "function") OW.orders.setTerm(q.dataset.q, q.dataset.g);
        OW.showPanel("orders");
        return;
      }
      const ck = e.target.closest("[data-check]");
      if (ck) { checkSingleTerm(ck.dataset.check, ck); return; }
      const gr = e.target.closest("[data-grades]");
      if (gr) { runGradesMatrix(gr.dataset.grades, gr); return; }
      const mk = e.target.closest("[data-create]");
      if (mk) { createOrder(mk.dataset.create); return; }
      const sd = e.target.closest("[data-seed]");
      if (sd) { runSeed(sd.dataset.seed); return; }
    });

    const pickBar = $("#discPickBar");
    if (pickBar) pickBar.addEventListener("click", e => {
      if (e.target.closest("#discPickGo")) sendPicked();
      else if (e.target.closest("#discPickClear")) { S.picked = []; render(); }
    });

    $("#discMore").addEventListener("click", e => {
      if (e.target.closest("#discNext")) { S.page += PAGE; render(); }
      else if (e.target.closest("#discAll")) { S.page = currentRows().length; render(); }
    });


  }

  function init() {
    wire();
    return load();
  }

  OW.discover = {
    init,
    load: force => load(force),
    render,
    rows: () => currentRows(),
    rowFor: term => (S.raw || []).find(r => r.term === String(term || "").toLowerCase()),
  };
})();
