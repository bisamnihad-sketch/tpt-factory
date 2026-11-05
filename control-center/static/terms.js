"use strict";

/* Search terms: table, filters, sorting, server-side check queue, TpT top searches,
   and the Explore drawer. */
(function () {
  const OW = window.OW;
  const { $, $$, esc, api, toast, fmt, gradeClass, GRADES, store, debounce } = OW;

  const VERDICT_CLASS = { "GO": "ok", "WATCH": "warn", "NO-GO": "danger" };
  const GRADE_ORDER = { PreK: 0, K: 1, "1st": 2, "2nd": 3, Seasonal: 4 };
  const SORT_COLS = [
    ["grade", "Grade"], ["term", "Term"], ["verdict", "Verdict"], ["seed", "Source"], ["rank", "Rank"],
    ["total", "Results"], ["med_reviews", "Med. reviews"], ["med_price", "Med. price"], ["score", "Score"],
  ];
  const NUMERIC = new Set(["rank", "total", "med_reviews", "med_price", "score"]);

  let grade = "All";
  let pageN = 100;
  let firstLoad = true;
  let sort = loadSort();
  let lastRows = [];
  let CQ = null;
  let qTimer = null;
  let lastSig = "";
  const EX = { trail: [], data: null, history: [] };

  const T = () => OW.state.terms || { rows: [], top: {}, top_status: {} };

  function loadSort() {
    const s = store.get("ow.termSort", null);
    return s && typeof s.key === "string" ? { key: s.key, dir: s.dir === -1 ? -1 : 1 } : { key: "", dir: 1 };
  }
  const saveSort = () => store.set("ow.termSort", sort);

  /* ------------------------------------------------------------ labels */
  const nogoLabel = r => "NO-GO · " + (/recent[^;]*NO-GO/i.test(r.reason || "") && !/(median|max|total)[^;]*NO-GO/i.test(r.reason || "")
    ? "few recent sales" : "high competition");

  function scoreCell(r) {
    if (r.blocked || r.score == null) return `<span class="muted">—</span>`;
    const tip = Object.entries(r.score_parts || {}).map(([k, v]) => k.replace(/_/g, " ") + " " + v).join(" · ")
      + (r.total == null ? " · listings/reviews unknown, scored neutral 50" : "");
    const n = Math.round(r.score);
    const tone = n >= 70 ? "hi" : n >= 50 ? "mid" : "lo";
    return `<span class="score-chip ${tone}" title="${esc(tip)}"><i style="--w:${Math.max(4, Math.min(100, n))}%" aria-hidden="true"></i><b>${n}</b></span>`;
  }

  function sourceCell(r) {
    if (r.origin === "top") {
      const tip = ["TpT top searches", r.src_list, r.captured_at ? fmt(r.captured_at) : ""].filter(Boolean).join(" · ");
      return `<span class="badge badge-top" title="${esc(tip)}">TpT top #${esc(r.rank)}</span>`;
    }
    const label = r.origin === "mine" ? "Added · " + (r.src_label || "explore") : (r.seed || "—");
    return `<span class="badge badge-neutral" title="${esc(label)}">${esc(label)}</span>`;
  }

  function pill(r) {
    if (r.blocked) return `<span class="badge badge-danger" title="Banned topic — stays blocked">Blocked</span>`;
    if (!r.verdict) {
      return `<a class="badge badge-neutral badge-link" href="${esc(r.browse_url)}" target="_blank" rel="noopener"
        title="${esc(r.check_failed ? "Last try: " + r.check_failed : "No TpT data yet. Press Check to read this term from TpT.")}">Not checked</a>`;
    }
    const tip = [r.reason, r.checked ? "checked " + r.checked : "", r.sample ? "page-1 sample " + r.sample : "", r.source].filter(Boolean).join(" · ");
    const label = r.verdict === "NO-GO" ? nogoLabel(r) : r.verdict;
    const hard = r.reason && /hard rule/.test(r.reason) ? " (blocked)" : "";
    return `<span class="badge badge-${VERDICT_CLASS[r.verdict] || "neutral"}" title="${esc(tip)}">${esc(label)}${hard}</span>`
      + (r.stale ? `<span class="stale" title="Older than its cache window (3 days seasonal, 7 days otherwise)">stale</span>` : "");
  }

  function needsCheck(r) {
    return !r.blocked && (!r.verdict || r.stale) && !(r.reason && /hard rule/.test(r.reason));
  }
  const queued = t => !!CQ && ["running", "paused", "challenge"].includes(CQ.status) && (CQ.current === t || (CQ.terms || []).includes(t));

  function checkLabel(r) {
    if (CQ && CQ.current === r.term) return "Checking…";
    if (queued(r.term)) return "Queued";
    return r.check_failed ? "Retry" : "Check";
  }

  function rowActions(r) {
    const out = [];
    if (r.blocked) {
      out.push(`<button type="button" class="btn btn-sm btn-ghost icon-btn" disabled title="Banned topic" aria-label="Explore disabled for a banned topic">+</button>`);
    } else {
      out.push(`<button type="button" class="btn btn-sm btn-ghost icon-btn" data-seed="${esc(r.term)}" title="Explore TpT suggestions for “${esc(r.term)}”" aria-label="Explore ${esc(r.term)}">+</button>`);
    }
    if (r.origin === "explore") {
      if (r.mine || r.in_main) {
        out.push(r.mine
          ? `<button type="button" class="btn btn-sm btn-secondary icon-btn on" data-unmine="${esc(r.term)}" title="In my terms · click to take out" aria-label="Take ${esc(r.term)} out of my terms">✓</button>`
          : `<button type="button" class="btn btn-sm btn-secondary icon-btn on" disabled title="Already in the main table" aria-label="Already in the main table">✓</button>`);
      } else if (!r.blocked) {
        out.push(`<button type="button" class="btn btn-sm btn-secondary" data-mine="${esc(r.term)}" title="Add to my terms (main table)">Add</button>`);
      }
    }
    if (needsCheck(r)) {
      out.push(`<button type="button" class="btn btn-sm btn-ghost" data-c="${esc(r.term)}"${queued(r.term) ? " disabled" : ""}>${esc(checkLabel(r))}</button>`);
    }
    if (!r.blocked) out.push(`<button type="button" class="btn btn-sm" data-t="${esc(r.term)}">Order</button>`);
    return out.join("");
  }

  function termRow(r) {
    return `<div class="trow${r.blocked ? " is-blocked" : ""}">
      <div class="cell c-grade"><span class="gtag ${gradeClass(r.grade)}">${esc(r.grade)}</span></div>
      <div class="cell c-term" title="${esc(r.term)}"><span class="term-name">${esc(r.term)}</span></div>
      <div class="cell c-verdict">${pill(r)}</div>
      <div class="cell c-source" data-label="Source">${sourceCell(r)}</div>
      <div class="cell c-rank num" data-label="Rank">#${esc(r.rank)}</div>
      <div class="cell c-results num" data-label="Results">${r.total != null ? r.total.toLocaleString() : "—"}</div>
      <div class="cell c-reviews num" data-label="Med. reviews">${r.med_reviews != null ? esc(r.med_reviews) : "—"}</div>
      <div class="cell c-price num" data-label="Med. price">${r.med_price != null ? "$" + (+r.med_price).toFixed(2) : "—"}</div>
      <div class="cell c-score" data-label="Score">${scoreCell(r)}</div>
      <div class="cell c-act">${rowActions(r)}</div>
    </div>`;
  }

  /* ------------------------------------------------------------ load + render */
  async function loadTerms() {
    const data = await api("/api/terms");
    OW.state.terms = data;
    const rows = data.rows || [];

    $("#pulled").textContent = data.pulled ? "Latest pull: " + fmt(data.pulled) + " · " + rows.length + " terms" : "No pull yet";
    $("#sub").textContent = data.pulled ? "PreK–2nd printable packets · pulled " + fmt(data.pulled) : "PreK–2nd printable packets · no pull yet";

    const seeds = [...new Set(rows.map(r => r.seed))].filter(Boolean).sort((a, b) => a.localeCompare(b));
    const keepSeed = firstLoad ? "__top" : $("#seed").value;
    const hasTop = rows.some(r => r.origin === "top");
    $("#seed").innerHTML = '<option value="">All sources</option>'
      + (hasTop ? '<option value="__top">TpT top searches</option>' : "")
      + seeds.map(s => `<option>${esc(s)}</option>`).join("");
    $("#seed").value = [...$("#seed").options].some(o => o.value === keepSeed) ? keepSeed : "";
    if (firstLoad) {
      // opening view: TpT top searches
      if (hasTop) $("#seed").value = "__top";
      firstLoad = false;
    }

    $("#tlist").innerHTML = rows.filter(r => !r.blocked).map(r => `<option value="${esc(r.term)}"></option>`).join("");

    paintTopMeta();
    renderTerms();
    if (OW.orders && typeof OW.orders.onTerms === "function") OW.orders.onTerms(rows);
  }

  function paintTopMeta() {
    const t = T();
    const meta = t.top || {};
    const st = t.top_status || {};
    const n = (t.rows || []).filter(r => r.origin === "top").length;
    $("#tsmeta").textContent = n
      ? n + " TpT top searches first · " + (meta.seen_in_tpt ? "seen in TpT " + fmt(meta.seen_in_tpt) : meta.popular ? "popular pulled " + fmt(meta.popular) : "not dated")
      : "No TpT top searches yet";
    const el = $("#tsstatus");
    const bad = st.state === "selector_not_found";
    el.hidden = !bad;
    el.innerHTML = bad
      ? `<span>TpT's search dropdown could not be read (${esc(st.detail || "unknown reason")}) · ${esc(fmt(st.at))}. “Pull popular now” still works.</span>`
      : "";
  }

  function sortRows(rows) {
    const k = sort.key, d = sort.dir;
    if (!k) return rows;
    const val = r => k === "verdict" ? verdictKey(r) : k === "grade" ? (GRADE_ORDER[r.grade] ?? 9)
      : k === "seed" ? (r.origin === "top" ? "0 " + String(r.rank).padStart(3, "0") : "1 " + r.seed + " " + String(r.rank).padStart(3, "0")) : r[k];
    return rows.map((r, i) => [r, i]).sort((A, B) => {
      const a = val(A[0]), b = val(B[0]);
      const ea = a == null || a === "", eb = b == null || b === "";
      if (ea || eb) return ea && eb ? A[1] - B[1] : ea ? 1 : -1;   // blanks always last
      const c = NUMERIC.has(k) || typeof a === "number"
        ? (+a) - (+b)
        : String(a).localeCompare(String(b), undefined, { numeric: true });
      return c ? c * d : A[1] - B[1];
    }).map(x => x[0]);
  }
  const verdictKey = r => r.verdict === "GO" ? 0 : r.verdict === "WATCH" ? 1 : r.verdict === "NO-GO" ? 2 : r.blocked ? 2.5 : 3;

  function renderTerms() {
    const data = T();
    const hide = $("#hide").checked;
    const q = $("#q").value.toLowerCase().trim();
    const seed = $("#seed").value;

    $$("#viewseg button").forEach(b => b.classList.toggle("on", b.dataset.v === "__top" ? seed === "__top" : seed !== "__top"));

    const base = (data.rows || []).filter(r => (!hide || !r.blocked)
      && (!seed || (seed === "__top" ? r.origin === "top" : r.origin !== "top" && r.seed === seed))
      && (!q || r.term.includes(q)));

    $("#gchips").innerHTML = ["All", ...GRADES, "Seasonal"].map(g => {
      const n = base.filter(r => g === "All" || r.grade === g).length;
      return `<button type="button" class="chip${g === grade ? " on" : ""}" data-g="${esc(g)}" aria-pressed="${g === grade}">${esc(g)}<span class="chip-n">${n}</span></button>`;
    }).join("");

    const rows = sortRows(base.filter(r => grade === "All" || r.grade === grade));
    lastRows = rows;
    paintSort();

    $("#cnt").textContent = rows.length + " shown";
    const more = rows.length - pageN;
    $("#tb").innerHTML = rows.length
      ? rows.slice(0, pageN).map(termRow).join("")
        + (more > 0 ? `<div class="empty empty-inline"><button type="button" class="btn btn-sm" id="moreRows">Show ${Math.min(100, more)} more · ${more} hidden</button></div>` : "")
      : `<div class="empty">${(data.rows || []).length ? "No terms match these filters." : "No terms yet. Use “Refresh from TpT” to pull the latest suggestions."}</div>`;
  }

  function paintSort() {
    $$("#thead-terms .sh").forEach(b => {
      const on = b.dataset.sort === sort.key;
      b.classList.toggle("on", on);
      const icon = b.querySelector("i");
      if (icon) icon.textContent = on ? (sort.dir > 0 ? "▲" : "▼") : "";
      b.setAttribute("aria-sort", on ? (sort.dir > 0 ? "ascending" : "descending") : "none");
    });
    const sel = $("#sortsel");
    if (sel) sel.value = sort.key ? sort.key + ":" + sort.dir : "";
  }

  /* ------------------------------------------------------------ sort UI */
  function initSortUi() {
    $("#sortsel").innerHTML = '<option value="">Default (TpT order)</option>' + SORT_COLS.map(([k, l]) =>
      `<option value="${k}:1">${l} ${k === "verdict" ? "(GO first)" : NUMERIC.has(k) ? "(low to high)" : "(A to Z)"}</option>`
      + `<option value="${k}:-1">${l} ${k === "verdict" ? "(Not checked first)" : NUMERIC.has(k) ? "(high to low)" : "(Z to A)"}</option>`).join("");

    $("#sortsel").addEventListener("change", e => {
      const [k, d] = e.target.value.split(":");
      sort = k ? { key: k, dir: +d } : { key: "", dir: 1 };
      saveSort();
      renderTerms();
    });

    $$("#thead-terms .sh").forEach(b => {
      b.addEventListener("click", () => {
        sort = sort.key === b.dataset.sort ? { key: sort.key, dir: -sort.dir } : { key: b.dataset.sort, dir: 1 };
        saveSort();
        renderTerms();
      });
    });
  }

  /* ------------------------------------------------------------ term check queue */
  async function startQueue(terms) {
    try {
      CQ = await api("/api/terms/queue/start", "POST", { terms, interval: +$("#qint").value });
      paintQueue();
      pollQueue();
      toast("Checking " + terms.length + (terms.length === 1 ? " term" : " terms"), "ok");
    } catch (x) {
      toast("Could not start: " + x.message, "error");
    }
  }

  async function qcmd(command) {
    try {
      CQ = await api("/api/terms/queue/" + command, "POST", { interval: +$("#qint").value });
      paintQueue();
      pollQueue();
    } catch (x) { toast(x.message, "error"); }
  }

  function paintQueue() {
    const bar = $("#checkbar");
    if (!CQ || CQ.status === "idle") { bar.hidden = true; $("#checkall").disabled = false; return; }
    bar.hidden = false;
    const done = (CQ.done || []).length, failed = (CQ.failed || []).length, total = CQ.total || 0;
    const pos = Math.min(total, CQ.idx || 0);
    bar.classList.toggle("warn", CQ.status === "challenge");
    $("#qmsg").textContent =
      CQ.status === "challenge" ? "TpT asked to verify — click it in the tab, then Resume" :
      CQ.status === "running" ? (CQ.current ? `Checking “${CQ.current}”… ` : `Next check in ${CQ.next_in ?? "…"} s · `) + `${pos} of ${total} opened · ${done} recorded${failed ? ", " + failed + " without data" : ""}` :
      CQ.status === "paused" ? `Paused at ${pos} of ${total} · ${done} recorded` :
      (CQ.message || CQ.status) + (CQ.status === "stopped" ? ` ${done} recorded.` : "");
    $("#qpause").hidden = CQ.status !== "running";
    $("#qresume").hidden = !["paused", "challenge"].includes(CQ.status);
    $("#qstop").hidden = !["running", "paused", "challenge"].includes(CQ.status);
    const pct = total ? Math.round(100 * (done + failed) / total) : 0;
    $("#qfill").style.width = pct + "%";
    $("#qbar").setAttribute("aria-valuenow", String(pct));
    $("#checkall").disabled = ["running", "paused", "challenge"].includes(CQ.status);
  }

  async function pollQueue() {
    clearTimeout(qTimer);
    const prev = CQ ? (CQ.done || []).length + (CQ.failed || []).length : 0;
    try {
      CQ = await api("/api/terms/queue");
    } catch (x) {
      qTimer = setTimeout(pollQueue, 5000);
      return;
    }
    OW.state.queue = CQ;
    const now = (CQ.done || []).length + (CQ.failed || []).length;
    paintQueue();
    if (now !== prev) await loadTerms().catch(() => {});
    const active = ["running", "paused", "challenge"].includes(CQ.status);
    if (active) qTimer = setTimeout(pollQueue, 2000);
    else if (["finished", "stopped"].includes(CQ.status)) {
      await loadTerms().catch(() => {});
      setTimeout(() => { if (["finished", "stopped"].includes(CQ.status)) $("#checkbar").hidden = true; }, 10000);
    }
  }

  /* ------------------------------------------------------------ refresh + top pull */
  async function refreshTerms() {
    const btn = $("#refresh");
    btn.disabled = true;
    btn.textContent = "Refreshing…";
    try {
      const r = await api("/api/refresh", "POST");
      const total = Object.values(r.counts || {}).reduce((a, b) => a + b, 0);
      toast("Pulled " + total + " suggestions" + ((r.errors || []).length ? " (" + r.errors.length + " errors)" : ""), (r.errors || []).length ? "warn" : "ok");
      await loadTerms();
    } catch (x) {
      toast("Refresh failed: " + x.message, "error");
    }
    btn.disabled = false;
    btn.textContent = "Refresh from TpT";
  }

  /* ------------------------------------------------------------ explore drawer */
  async function loadExploreHistory() {
    try {
      const r = await api("/api/explore/history");
      EX.history = r.history || [];
    } catch (e) { EX.history = EX.history || []; }
    paintHistory();
  }

  function paintHistory() {
    const items = EX.history || [];
    $("#exhist").innerHTML = items.length
      ? items.slice(0, 30).map(h => `<span class="hist-item"><button type="button" class="chip${EX.data && h.keyword === EX.data.keyword ? " on" : ""}" data-k="${esc(h.keyword)}">${esc(h.keyword)}<span class="chip-n">${h.count ?? 0}</span></button><button type="button" class="chip-x" data-forget="${esc(h.keyword)}" title="Forget “${esc(h.keyword)}”" aria-label="Forget ${esc(h.keyword)}">✕</button></span>`).join("")
      : `<span class="muted small">Nothing explored yet.</span>`;
  }

  function renderExplore() {
    const d = EX.data;
    if (!d) return;
    const hide = $("#hide").checked;
    $("#exdrawer").hidden = false;
    document.body.classList.add("ex-open");
    $("#extitle").textContent = d.keyword;
    $("#excrumb").innerHTML = EX.trail.map((k, i) => i === EX.trail.length - 1
      ? `<b>${esc(k)}</b>`
      : `<a href="#" data-i="${i}">${esc(k)}</a>`).join(" › ");
    $$("#excrumb a").forEach(a => {
      a.addEventListener("click", ev => {
        ev.preventDefault();
        EX.trail = EX.trail.slice(0, +a.dataset.i + 1);
        openExplore(EX.trail[EX.trail.length - 1], { fresh: null });
      });
    });
    $("#exback").disabled = EX.trail.length < 2;

    const rows = (d.rows || []).filter(r => !hide || !r.blocked);
    $("#exmeta").textContent = rows.length + " TpT suggestions"
      + ((d.rows || []).length > rows.length ? ` (${(d.rows || []).length - rows.length} banned hidden)` : "")
      + " · pulled " + fmt(d.pulled_at);

    $("#exlist").innerHTML = rows.length
      ? rows.map(termRow).join("")
      : `<div class="empty">${(d.rows || []).length ? "Every suggestion here is a banned topic." : "TpT has no suggestions for this keyword."}</div>`;

    paintHistory();
  }

  async function openExplore(keyword, opts = {}) {
    if (OW.me && OW.me.role !== "owner") { OW.toast("Explore is owner-only.", "warn"); return; }
    const kw = String(keyword || "").trim().toLowerCase();
    if (!kw) return;
    if (opts.fresh === true) EX.trail = [kw];
    else if (opts.fresh === false && EX.trail[EX.trail.length - 1] !== kw) EX.trail.push(kw);

    $("#exdrawer").hidden = false;
    document.body.classList.add("ex-open");
    $("#extitle").textContent = kw;
    $("#exlist").innerHTML = `<div class="empty">Pulling TpT suggestions for “${esc(kw)}”…</div>`;
    loadExploreHistory();

    try {
      EX.data = await api("/api/explore", "POST", { keyword: kw, refresh: Boolean(opts.refresh) });
      renderExplore();
      loadExploreHistory();
    } catch (x) {
      $("#exlist").innerHTML = `<div class="empty">Couldn't explore: ${esc(x.message)}</div>`;
    }
  }

  function closeExplore() {
    $("#exdrawer").hidden = true;
    document.body.classList.remove("ex-open");
  }

  async function forgetKeyword(kw) {
    try {
      await api("/api/explore/forget", "POST", { keyword: kw });
      toast("Forgot “" + kw + "”", "ok");
      if (EX.data && EX.data.keyword === kw) { closeExplore(); EX.data = null; }
      await loadExploreHistory();
    } catch (x) { toast(x.message, "error"); }
  }

  /* ------------------------------------------------------------ clicks */
  function wireTermClicks() {
    document.addEventListener("click", async e => {
      const btn = e.target.closest("button");
      if (!btn) return;
      const inTable = btn.closest("#tb");
      const inDrawer = btn.closest("#exlist");
      const inHistory = btn.closest("#exhist");
      if (!inTable && !inDrawer && !inHistory) return;

      if (btn.id === "moreRows" && inTable) { pageN += 100; renderTerms(); return; }

      if (btn.hasAttribute("data-k") && inHistory) { openExplore(btn.dataset.k, { fresh: true }); return; }
      if (btn.hasAttribute("data-forget") && inHistory) { forgetKeyword(btn.dataset.forget); return; }

      if (btn.hasAttribute("data-seed")) {
        // from the main table: start a new trail; from inside the drawer: drill one level deeper
        openExplore(btn.dataset.seed, { fresh: Boolean(inTable) });
        return;
      }
      if (btn.hasAttribute("data-c")) { startQueue([btn.dataset.c]); return; }
      if (btn.hasAttribute("data-t")) {
        if (inDrawer) closeExplore();
        OW.orders.setTerm(btn.dataset.t);
        OW.showPanel("orders");
        return;
      }
      if (btn.hasAttribute("data-mine")) {
        try {
          await api("/api/explore/promote", "POST", { term: btn.dataset.mine, from: EX.data ? EX.data.keyword : "" });
          toast(`Added “${btn.dataset.mine}” to my terms`, "ok");
          await loadTerms();
          if (EX.data) await openExplore(EX.data.keyword, { fresh: null });
        } catch (x) { toast(x.message, "error"); }
        return;
      }
      if (btn.hasAttribute("data-unmine")) {
        try {
          await api("/api/explore/unpromote", "POST", { term: btn.dataset.unmine });
          toast(`Took “${btn.dataset.unmine}” out of my terms`, "ok");
          await loadTerms();
          if (EX.data) await openExplore(EX.data.keyword, { fresh: null });
        } catch (x) { toast(x.message, "error"); }
      }
    });
  }

  /* ------------------------------------------------------------ init */
  function init() {
    initSortUi();
    wireTermClicks();

    $("#gchips").addEventListener("click", e => {
      const b = e.target.closest("[data-g]");
      if (!b) return;
      grade = b.dataset.g;
      renderTerms();
    });

    const refilter = debounce(() => { pageN = 100; renderTerms(); }, 120);
    $("#q").addEventListener("input", refilter);
    $("#hide").addEventListener("change", () => { pageN = 100; renderTerms(); if (EX.data) renderExplore(); });
    $("#seed").addEventListener("change", () => { pageN = 100; renderTerms(); });

    $$("#viewseg button").forEach(b => {
      b.addEventListener("click", () => {
        $("#seed").value = b.dataset.v;
        pageN = 100;
        renderTerms();
      });
    });

    $("#refresh").addEventListener("click", refreshTerms);

    $("#tspull").addEventListener("click", async () => {
      const btn = $("#tspull");
      btn.disabled = true;
      btn.textContent = "Pulling…";
      try {
        const r = await api("/api/terms/topsearches/pull", "POST", {});
        toast(`TpT returned ${r.count} top searches (asked for ${r.depth})`, "ok");
        await loadTerms();
      } catch (x) {
        toast("Pull failed: " + x.message, "error");
      }
      btn.disabled = false;
      btn.textContent = "Pull popular now";
    });

    $("#checkall").addEventListener("click", () => {
      const next = (T().rows || []).filter(needsCheck).map(r => r.term);
      if (!next.length) return toast("Every term has fresh data", "ok");
      const iv = +$("#qint").value, mins = Math.ceil(next.length * iv / 60);
      OW.modal({
        title: "Check " + next.length + " term" + (next.length === 1 ? "" : "s") + " on TpT?",
        body: `<p>This opens ${next.length} TpT search page${next.length === 1 ? "" : "s"} one at a time in one Chrome tab, every ${iv} s (about ${mins} min).</p>
          <p class="muted small">Keep this dashboard open. You can Pause or Stop at any time.</p>`,
        actions: [{ label: "Start checking", value: "ok", variant: "primary" }, { label: "Cancel", value: "" }],
      }).then(v => { if (v === "ok") startQueue(next); });
    });

    $("#qint").addEventListener("change", () => {
      if (CQ && ["running", "paused"].includes(CQ.status)) qcmd("interval");
    });
    $("#qpause").addEventListener("click", () => qcmd("pause"));
    $("#qresume").addEventListener("click", () => qcmd("resume"));
    $("#qstop").addEventListener("click", () => qcmd("stop"));

    $("#exclose").addEventListener("click", closeExplore);
    $("#exback").addEventListener("click", () => {
      if (EX.trail.length > 1) {
        EX.trail.pop();
        openExplore(EX.trail[EX.trail.length - 1], { fresh: null });
      }
    });
    $("#exrefresh").addEventListener("click", () => {
      if (EX.data) openExplore(EX.data.keyword, { fresh: null, refresh: true });
    });

    document.addEventListener("keydown", e => {
      if (e.key === "Escape" && !$("#exdrawer").hidden && !document.body.classList.contains("det-open") && !$("#modal").open) closeExplore();
    });

    pollQueue();

    // refresh the top-searches capture list
    setInterval(async () => {
      if (!document.getElementById("terms").classList.contains("on")) return;
      try {
        const d = await api("/api/terms");
        const sig = JSON.stringify([d.top, d.top_status, d.rows.length, d.rows.map(r => r.verdict).join()]);
        if (lastSig && sig !== lastSig) {
          OW.state.terms = d;
          await loadTerms();
        }
        lastSig = sig;
      } catch (e) { /* offline tick */ }
    }, 15000);

    return loadTerms();
  }

  OW.terms = {
    init,
    load: loadTerms,
    openExplore,
    closeExplore,
    rows: () => (T().rows || []),
    rowFor: term => (T().rows || []).find(r => r.term === String(term || "").toLowerCase()),
  };
})();
