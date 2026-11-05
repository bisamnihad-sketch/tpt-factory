/* Check queue + explored drawer — the one part of the old Terms panel that was
   not duplicated in Discover. Owns /api/terms/queue and the read-side of
   /api/explore (history). Discover renders the rows and calls in here. */
(function () {
  const { $, $$, esc, api, toast, fmt } = OW;

  let CQ = OW.state.queue || null;
  let timer = null;
  const INTERVAL = 25;
  const EX = { data: null, trail: [], history: [] };

  /* ------------------------------------------------------------ queue */
  function needsCheck(r) {
    return !r.blocked && (!r.verdict || r.stale) && !(r.reason && /hard rule/.test(r.reason));
  }
  const queued = t => !!CQ && ["running", "paused", "challenge"].includes(CQ.status) && (CQ.current === t || (CQ.terms || []).includes(t));
  function checkLabel(r) {
    if (CQ && CQ.current === r.term) return "Checking…";
    if (queued(r.term)) return "Queued";
    return r.check_failed ? "Retry" : "Check";
  }

  async function start(terms) {
    const list = [...new Set((terms || []).filter(Boolean))];
    if (!list.length) return toast("Nothing to check", "info");
    try {
      CQ = await api("/api/terms/queue/start", "POST", { terms: list, interval: INTERVAL });
      paint();
      poll();
      toast("Checking " + list.length + (list.length === 1 ? " term" : " terms"), "ok");
    } catch (x) { toast("Could not start: " + x.message, "error"); }
  }

  async function cmd(command) {
    try {
      CQ = await api("/api/terms/queue/" + command, "POST", { interval: INTERVAL });
      paint();
      poll();
    } catch (x) { toast(x.message, "error"); }
  }

  function paint() {
    const bar = $("#checkbar");
    const all = $("#discCheck");
    if (!bar) return;
    if (!CQ || CQ.status === "idle") {
      bar.hidden = true;
      if (all) all.disabled = false;
      return;
    }
    bar.hidden = false;
    const done = (CQ.done || []).length, failed = (CQ.failed || []).length, total = CQ.total || 0;
    const pos = Math.min(total, CQ.idx || 0);
    bar.classList.toggle("warn", CQ.status === "challenge");
    $("#qmsg").textContent =
      CQ.status === "challenge" ? "TpT asked to verify — open the TpT tab, then Resume" :
      CQ.status === "running" ? (CQ.current ? `Checking “${CQ.current}”… ` : `Next check in ${CQ.next_in ?? "…"} s · `) + `${pos} of ${total} opened · ${done} recorded${failed ? ", " + failed + " without data" : ""}` :
      CQ.status === "paused" ? `Paused at ${pos} of ${total} · ${done} recorded` :
      (CQ.message || CQ.status) + (CQ.status === "stopped" ? ` ${done} recorded.` : "");
    $("#qpause").hidden = CQ.status !== "running";
    $("#qresume").hidden = !["paused", "challenge"].includes(CQ.status);
    $("#qstop").hidden = !["running", "paused", "challenge"].includes(CQ.status);
    const pct = total ? Math.round(100 * (done + failed) / total) : 0;
    $("#qfill").style.width = pct + "%";
    $("#qbar").setAttribute("aria-valuenow", String(pct));
    if (all) all.disabled = ["running", "paused", "challenge"].includes(CQ.status);
  }

  async function poll() {
    clearTimeout(timer);
    const before = CQ ? (CQ.done || []).length + (CQ.failed || []).length : 0;
    try { CQ = await api("/api/terms/queue"); } catch (e) { timer = setTimeout(poll, 5000); return; }
    OW.state.queue = CQ;
    paint();
    const now = (CQ.done || []).length + (CQ.failed || []).length;
    if (now !== before && OW.discover) OW.discover.load(true).catch(() => {});
    if (["running", "paused", "challenge"].includes(CQ.status)) timer = setTimeout(poll, 2000);
    else if (["finished", "stopped"].includes(CQ.status)) {
      if (OW.discover) OW.discover.load(true).catch(() => {});
      setTimeout(() => { if (["finished", "stopped"].includes(CQ.status)) $("#checkbar").hidden = true; }, 10000);
    }
  }

  /* ------------------------------------------------------------ explored */
  async function loadHistory() {
    try { EX.history = (await api("/api/explore/history")).history || []; } catch (e) { EX.history = EX.history || []; }
    paintHistory();
  }
  function paintHistory() {
    const box = $("#exhist");
    if (!box) return;
    box.innerHTML = EX.history.length
      ? EX.history.slice(0, 30).map(h => `<span class="hist-item"><button type="button" class="chip${EX.data && h.keyword === EX.data.keyword ? " on" : ""}" data-k="${esc(h.keyword)}">${esc(h.keyword)}<span class="chip-n">${h.count ?? 0}</span></button><button type="button" class="chip-x" data-forget="${esc(h.keyword)}" title="Forget “${esc(h.keyword)}”" aria-label="Forget ${esc(h.keyword)}">✕</button></span>`).join("")
      : `<span class="muted small">Nothing explored yet.</span>`;
  }

  function renderExplore() {
    const d = EX.data;
    $("#exdrawer").hidden = false;
    document.body.classList.add("ex-open");
    if (!d) {
      $("#extitle").textContent = "Explored";
      $("#excrumb").textContent = "";
      $("#exmeta").textContent = "Pick a keyword you pulled before.";
      $("#exlist").innerHTML = "";
      $("#exback").disabled = true;
      paintHistory();
      return;
    }
    $("#extitle").textContent = d.keyword;
    $("#excrumb").innerHTML = EX.trail.map((k, i) => i === EX.trail.length - 1
      ? `<b>${esc(k)}</b>` : `<a href="#" data-i="${i}">${esc(k)}</a>`).join(" › ");
    $$("#excrumb a").forEach(a => a.addEventListener("click", ev => {
      ev.preventDefault();
      EX.trail = EX.trail.slice(0, +a.dataset.i + 1);
      openExplore(EX.trail[EX.trail.length - 1], { fresh: null });
    }));
    $("#exback").disabled = EX.trail.length < 2;
    const rows = d.rows || [];
    $("#exmeta").textContent = rows.length + " TpT suggestions · pulled " + fmt(d.pulled_at);
    $("#exlist").innerHTML = rows.length
      ? rows.map(r => `<div class="trow">
          <div class="cell c-term"><span class="term-name">${esc(r.term)}</span></div>
          <div class="cell c-source">${r.blocked ? '<span class="badge badge-danger">banned</span>' : ""}</div>
          <div class="cell d-act">${r.blocked ? "" : `<button type="button" class="btn btn-sm btn-secondary" data-q="${esc(r.term)}">Queue</button>`}</div>
        </div>`).join("")
      : `<div class="empty">${rows.length ? "" : "TpT has no suggestions for this keyword."}</div>`;
    paintHistory();
  }

  async function openExplore(keyword, opts = {}) {
    if (OW.me && OW.me.role !== "owner") return toast("Explore is owner-only.", "warn");
    const kw = String(keyword || "").trim().toLowerCase();
    if (!kw) { EX.data = null; renderExplore(); return loadHistory(); }
    if (opts.fresh === true) EX.trail = [kw];
    else if (EX.trail[EX.trail.length - 1] !== kw) EX.trail.push(kw);
    $("#exdrawer").hidden = false;
    document.body.classList.add("ex-open");
    $("#extitle").textContent = kw;
    $("#exlist").innerHTML = `<div class="empty">Pulling TpT suggestions for “${esc(kw)}”…</div>`;
    loadHistory();
    try {
      EX.data = await api("/api/explore", "POST", { keyword: kw, refresh: Boolean(opts.refresh) });
      renderExplore();
      loadHistory();
    } catch (x) {
      $("#exlist").innerHTML = `<div class="empty">Couldn't explore: ${esc(x.message)}</div>`;
    }
  }

  function closeExplore() {
    $("#exdrawer").hidden = true;
    document.body.classList.remove("ex-open");
  }

  async function forget(kw) {
    try {
      await api("/api/explore/forget", "POST", { keyword: kw });
      toast("Forgot “" + kw + "”", "ok");
      if (EX.data && EX.data.keyword === kw) { closeExplore(); EX.data = null; }
      await loadHistory();
    } catch (x) { toast(x.message, "error"); }
  }

  /* ------------------------------------------------------------ wiring */
  function wire() {
    const all = $("#discCheck");
    if (all) all.addEventListener("click", () => {
      const rows = (OW.discover && OW.discover.rows ? OW.discover.rows() : []).filter(needsCheck);
      start(rows.map(r => r.term));
    });
    const bar = $("#checkbar");
    if (bar) bar.addEventListener("click", e => {
      const b = e.target.closest("button");
      if (!b) return;
      if (b.id === "qpause") cmd("pause");
      else if (b.id === "qresume") cmd("resume");
      else if (b.id === "qstop") cmd("stop");
    });
    const hist = $("#discHistory");
    if (hist) hist.addEventListener("click", () => openExplore(""));

    const drawer = $("#exdrawer");
    if (drawer) {
      drawer.addEventListener("click", e => {
        if (e.target.closest("#exclose")) return closeExplore();
        const back = e.target.closest("#exback");
        if (back && EX.trail.length > 1) { EX.trail.pop(); return openExplore(EX.trail[EX.trail.length - 1], { fresh: null }); }
        const rf = e.target.closest("#exrefresh");
        if (rf && EX.data) return openExplore(EX.data.keyword, { refresh: true, fresh: null });
        const chip = e.target.closest("[data-k]");
        if (chip) return openExplore(chip.dataset.k, { fresh: false });
        const forgetBtn = e.target.closest("[data-forget]");
        if (forgetBtn) return forget(forgetBtn.dataset.forget);
        const q = e.target.closest("[data-q]");
        if (q && OW.orders) { OW.orders.setTerm(q.dataset.q); closeExplore(); OW.showPanel("orders"); }
      });
    }
  }

  function init() {
    wire();
    poll();
  }

  OW.checks = { init, needsCheck, checkLabel, start, openExplore, closeExplore };
})();
