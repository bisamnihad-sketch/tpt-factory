"use strict";

/* Products: catalogue table, detail drawer, lightbox, rebuild/remove/restore,
   row actions. */
(function () {
  const OW = window.OW;

  // CSP blocks inline onerror attributes, so image fallbacks are wired here.
  document.addEventListener("error", e => {
    const img = e.target;
    if (img && img.tagName === "IMG" && img.hasAttribute("data-img")) OW.imgFail(img);
  }, true);
  const { $, $$, esc, api, toast, fmt, shortDate, gradeClass, GRADES, store } = OW;

  const PNUM = new Set(["pages", "activities"]);
  const STATUS_TONE = {
    "Draft": "neutral", "Ready for review": "info", "Check": "warn",
    "Ready to upload": "info", "Uploaded (draft on TpT)": "warn", "Published": "ok", "Not approved": "danger",
  };
  const SMALLABLE = /^(cover|thumb-[1-4])\.(png|jpe?g)$/;

  let psort = store.get("ow.prodSort", null) || { key: "built", dir: -1 };
  let loading = false;
  let lastFocus = null;
  const LB = { list: [], i: 0 };

  const data = () => OW.state.products || { products: [], removed: [], statuses: [] };
  const prod = id => (data().products || []).find(p => p.id === id);

  const purl = (p, f) => "/product/" + encodeURIComponent(p.id) + "/" + encodeURIComponent(f);
  const aurl = (p, name, size) => "/asset/" + encodeURIComponent(p.id) + "/" + name.split("/").map(encodeURIComponent).join("/") + (size ? "?s=" + size : "");

  /* ------------------------------------------------------------ small pieces */
  function qaBadge(v) {
    if (v === true) return `<span class="badge badge-ok">Passed</span>`;
    if (v === false) return `<span class="badge badge-danger">Failed</span>`;
    return `<span class="pill pill-off">Not run</span>`;
  }
  function qaPill(st) {
    if (st === "pass") return `<span class="badge badge-ok">Passed</span>`;
    if (st === "fail") return `<span class="badge badge-danger">Failed</span>`;
    if (st === "awaiting_vision") return `<span class="badge badge-warn">Waiting for check</span>`;
    return `<span class="badge badge-neutral">Not run</span>`;
  }
  function mkBadge(p) {
    const m = p.marketing_missing || [];
    if (!m.length) return "";
    const all = m.length === 5;
    return `<span class="badge badge-warn mbadge" title="Missing: ${esc(m.join(", "))}">${all ? "Marketing missing" : "Marketing missing: " + m.length + " of 5"}</span>`;
  }
  function prodRow(p) {
    const tsrc = p.thumb ? (SMALLABLE.test(p.thumb) ? aurl(p, p.thumb, 160) : purl(p, p.thumb)) : "";
    const img = p.thumb
      ? `<img class="pthumb" loading="lazy" alt="" src="${tsrc}" data-img> `
      : `<div class="pthumb none">no image</div>`;
    const ak = p.activities != null ? `${p.activities} / ${p.keys ?? "—"}` : "—";
    const tone = STATUS_TONE[p.status] || "neutral";
    const opts = (data().statuses || []).map(s => `<option${s === p.status ? " selected" : ""}>${esc(s)}</option>`).join("");

    return `<div class="prow" data-detail="${esc(p.id)}" tabindex="0" role="button" aria-label="Open details for ${esc(p.title)}">
      <div class="pthumb-cell">${img}</div>
      <div class="p-main">
        <div class="p-title">${esc(p.title)}${mkBadge(p)}</div>
        <div class="p-sub">products/${esc(p.id)}${p.rebuild_of ? " · rebuild of " + esc(p.rebuild_of) : ""}</div>
        ${p.review ? `<div class="p-links"><a href="${purl(p, p.review)}" target="_blank" rel="noopener">REVIEW.md</a>${p.notes ? " · " + esc(p.notes) : ""}</div>`
          : p.notes ? `<div class="p-links">${esc(p.notes)}</div>` : ""}
      </div>
      <div class="p-cell p-grades" data-label="Grades">${(p.grades || []).map(g => `<span class="gtag ${gradeClass(g)}">${esc(g)}</span>`).join(" ") || "—"}</div>
      <div class="p-cell num" data-label="Pages">${p.pages ?? "—"}</div>
      <div class="p-cell num" data-label="Act. / keys">${ak}</div>
      <div class="p-cell" data-label="Built by">${esc(p.built_by || "—")}</div>
      <div class="p-cell" data-label="Built">${shortDate(p.built)}</div>
      <div class="p-cell p-status" data-label="Status">
        <select class="field field-sm status-select tone-${tone}" data-st="${esc(p.id)}" aria-label="Status for ${esc(p.title)}">${opts}</select>
      </div>
      <div class="p-cell p-qa" data-label="QA">${qaBadge(p.qa_passed)}</div>
      <div class="p-acts">
        <div class="menu">
          <button type="button" class="btn btn-sm icon-btn" data-menu aria-haspopup="true" aria-expanded="false" aria-label="More actions for ${esc(p.title)}">⋯</button>
          <div class="menu-list" role="menu">
            <button type="button" role="menuitem" data-open="pdf" data-p="${esc(p.id)}"${p.pdf ? "" : " disabled"}>Open PDF</button>
            <div class="menu-sep" role="separator"></div>
            <button type="button" role="menuitem" data-rb="${esc(p.id)}">Rebuild…</button>
            <button type="button" role="menuitem" class="danger" data-rm="${esc(p.id)}">Remove…</button>
          </div>
        </div>
      </div>
    </div>`;
  }

  function psorted(rows) {
    const k = psort.key, d = psort.dir;
    const val = r => k === "grades" ? (r.grades || []).map(g => ({ PreK: 0, K: 1, "1st": 2, "2nd": 3 }[g] ?? 9)).sort()[0]
      : k === "status" ? (data().statuses || []).indexOf(r.status)
      : k === "qa_passed" ? (r.qa_passed === true ? 0 : r.qa_passed === false ? 1 : null)
      : k === "title" ? (r.title || "").toLowerCase() : r[k];
    return rows.map((r, i) => [r, i]).sort((A, B) => {
      const a = val(A[0]), b = val(B[0]);
      const ea = a == null || a === "", eb = b == null || b === "";
      if (ea || eb) return ea && eb ? A[1] - B[1] : ea ? 1 : -1;
      const c = typeof a === "number" && typeof b === "number" ? a - b : String(a).localeCompare(String(b), undefined, { numeric: true });
      return c ? c * d : A[1] - B[1];
    }).map(x => x[0]);
  }

  function paintProductHeaders() {
    $$("#thead-products .sh").forEach(b => {
      const on = b.dataset.ps === psort.key;
      b.classList.toggle("on", on);
      const i = b.querySelector("i");
      if (i) i.textContent = on ? (psort.dir > 0 ? "▲" : "▼") : "";
      b.setAttribute("aria-sort", on ? (psort.dir > 0 ? "ascending" : "descending") : "none");
    });
    const sel = $("#psortsel");
    if (sel) sel.value = psort.key + ":" + psort.dir;
  }

  function renderProducts() {
    const q = $("#pq").value.toLowerCase().trim();
    const st = $("#pstat").value;
    const all = data().products || [];
    const rows = psorted(all.filter(p => (!st || p.status === st)
      && (!q || [p.title, p.id, p.built_by, p.status, (p.grades || []).join(" ")].join(" ").toLowerCase().includes(q))));

    $("#pcnt").textContent = rows.length + " of " + all.length;
    $("#pb").innerHTML = rows.length
      ? rows.map(prodRow).join("")
      : `<div class="empty">
          <strong>${all.length ? "No products match." : "No product folders yet."}</strong>
          <span>${all.length ? "Clear the search or pick another status." : "Products appear here once TPT/products has a folder with a listing."}</span>
        </div>`;

    paintProductHeaders();

    const rm = data().removed || [];
    $("#premoved").hidden = !rm.length;
    $("#prl").innerHTML = rm.map(r => `<div class="removed-row">
      <div><strong>${esc(r.title)}</strong><span class="muted small">products/${esc(r.slug)} · removed ${esc(fmt(r.removed_at))}</span></div>
      <button type="button" class="btn btn-sm btn-secondary" data-restore="${esc(r.slug)}" data-path="${esc(r.path)}">Restore</button>
    </div>`).join("");
  }

  async function loadProducts() {
    if (loading) return;
    loading = true;
    try {
      const d = await api("/api/products");
      OW.state.products = d;
      const curStatus = $("#pstat").value;
      $("#pstat").innerHTML = '<option value="">All statuses</option>'
        + (d.statuses || []).map(s => `<option${s === curStatus ? " selected" : ""}>${esc(s)}</option>`).join("");
      renderProducts();
    } finally {
      loading = false;
    }
  }

  /* ------------------------------------------------------------ dialogs */
  function list(items, cls) {
    return items && items.length ? `<ul class="${cls}">${items.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : "";
  }

  function closeDetail() {
    $("#pdet").hidden = true;
    document.body.classList.remove("det-open");
    if (lastFocus && lastFocus.focus) { try { lastFocus.focus(); } catch (e) { /* noop */ } }
  }

  async function openDetail(id) {
    const pane = $("#pdet"), body = $("#pdetb");
    lastFocus = document.activeElement;
    body.innerHTML = `<div class="detail-loading"><div class="skeleton-list"><span></span><span></span><span></span></div></div>`;
    pane.hidden = false;
    document.body.classList.add("det-open");
    let r;
    try {
      r = await api("/api/products/" + encodeURIComponent(id) + "/detail");
    } catch (x) {
      body.innerHTML = `<div class="detail-head"><h2>Could not open</h2></div><p class="note bad">${esc(x.message)}</p>`;
      return;
    }

    const p = r.product || {};
    const A = r.assets || [];
    const cover = A.find(a => a.kind === "cover");
    const thumbs = A.filter(a => a.kind !== "cover");
    const mkList = A.filter(a => a.file).map(a => ({ src: purl(p, a.file), cap: a.kind }));
    const pg = (r.pages || []).map((x, i) => ({ src: aurl(p, x), cap: "Page " + (i + 1) }));
    const qp = r.qa_pages, qm = r.qa_marketing;

    const pstat = {};
    ((qp && qp.pages) || []).forEach(e => { pstat[e.n] = e; });
    const mstat = {};
    ((qm && qm.assets) || []).forEach(a => { mstat[a.asset] = a; });

    const tile = (a, big) => a.file
      ? `<button type="button" class="mtile${big ? " big" : ""}" data-lbm="${esc(a.kind)}" title="Open ${esc(a.kind)}">
          <img alt="${esc(a.kind)}" loading="lazy" src="${aurl(p, a.file, big ? 480 : 320)}" data-img>
          <span>${esc(a.kind)}${mstat[a.kind] ? (mstat[a.kind].ok ? " ✓" : " ✕") : ""}</span>
        </button>`
      : `<div class="mtile miss${big ? " big" : ""}"><b>${esc(a.kind)}</b><span>missing</span></div>`;

    const qaRows = qp
      ? qp.pages.filter(e => !e.ok || (e.failed || []).length)
        .map(e => `<li class="bad">p${e.n} ${esc(e.title || e.kind)}: ${esc([...(e.failed || []), e.vision === "fail" ? "look: " + e.note : !e.vision ? "no written check yet" : ""].filter(Boolean).join(" · "))}</li>`)
        .join("")
      : "";
    const mkRows = qm
      ? qm.assets.map(a => `<li class="${a.ok ? "" : "bad"}"><b>${esc(a.asset)}</b> ${a.ok ? "passed" : esc((a.failed || []).join(" · ") || (a.vision ? "look: " + a.note : "no written check yet"))}${a.ok && a.note ? ` <span class="muted">— ${esc(a.note)}</span>` : ""}</li>`).join("")
      : "";

    body.innerHTML = `
      <div class="detail-head">
        <div>
          <p class="kicker">Product</p>
          <h2>${esc(p.title || p.id)}</h2>
          <p class="muted small">products/${esc(p.id)}${p.rebuild_of ? " · rebuild of " + esc(p.rebuild_of) : ""} · ${p.pages ?? "—"} pages · built by ${esc(p.built_by || "—")} · ${shortDate(p.built)}</p>
          <div class="det-badges">
            ${qaPill(qp && qp.status)} <span class="muted small">page check</span>
            ${qaPill(qm && qm.status)} <span class="muted small">marketing check</span>
            ${mkBadge(p)}
          </div>
        </div>
        <button type="button" class="btn btn-sm btn-ghost" id="pdet-close" aria-label="Close details">Close ✕</button>
      </div>

      <section class="det-sec">
        <h3 class="label">Marketing</h3>
        ${(r.marketing_missing || []).length ? `<p class="note warn">Missing: ${esc(r.marketing_missing.join(", "))}</p>` : ""}
        <div class="mgrid">${tile(cover || { kind: "cover" }, true)}<div class="mthumbs">${thumbs.map(a => tile(a)).join("")}</div></div>
      </section>

      <section class="det-sec">
        <h3 class="label">Pages <span class="muted">(${pg.length}, click to enlarge)</span></h3>
        <div class="pstrip">
          ${pg.map((x, i) => {
            const e = pstat[i + 1];
            return `<button type="button" class="pg${e ? (e.ok ? " ok" : " bad") : ""}" data-lbp="${i}" title="Page ${i + 1}${e && e.note ? ": " + esc(e.note) : ""}">
              <img loading="lazy" alt="Page ${i + 1}" src="${aurl(p, r.pages[i], 160)}" data-img><span>${i + 1}</span></button>`;
          }).join("") || `<div class="muted small">No PDF in this folder.</div>`}
        </div>
      </section>

      <section class="det-sec">
        <h3 class="label">Google Drive</h3>
        ${(() => { const dv = r.drive;
          const st = !dv ? `<p class="small muted">Not uploaded yet.</p>`
            : dv.status === "done" ? `<p class="small">Uploaded${dv.delivered_at ? " " + esc(fmt(dv.delivered_at)) : ""} to ${esc(dv.store || "the store folder")}${dv.url ? ` · <a href="${esc(dv.url)}" target="_blank" rel="noopener">open folder</a>` : ""}</p>`
            : `<p class="note bad">Drive upload ${esc(dv.status || "failed")}: ${esc(dv.error || "interrupted")}${dv.attempts ? " (attempt " + esc(String(dv.attempts)) + ")" : ""}</p>`;
          return st + `<button type="button" class="btn btn-sm btn-secondary" id="pdet-drive" data-force="${dv && dv.status === "done" ? "1" : ""}">${dv && dv.status === "done" ? "Upload again (new copy)" : dv ? "Retry Drive upload" : "Upload to Drive"}</button>`; })()}
      </section>

      <section class="det-sec">
        <h3 class="label">QA results</h3>
        <div class="qa-cols">
          <div>
            <h4>Page check ${qaPill(qp && qp.status)}</h4>
            ${qp ? `<p class="small muted">${qp.pages.filter(e => e.ok).length} of ${qp.pages.length} pages passed${qp.checked_at ? " · " + fmt(qp.checked_at) : ""}</p>
              <ul class="qal">${qaRows || "<li>Every page passed the automatic checks and has a written look.</li>"}</ul>`
              : `<p class="small muted">No qa/pages.json. This product was built before the page check existed.</p>`}
          </div>
          <div>
            <h4>Marketing check ${qaPill(qm && qm.status)}</h4>
            ${qm ? `<ul class="qal">${mkRows}</ul>${((qm.title_rule || []).length) ? `<p class="note bad">${esc(qm.title_rule.join(" "))}</p>` : ""}`
              : `<p class="small muted">No qa/marketing.json. This product was built before the marketing check existed.</p>`}
          </div>
        </div>
      </section>`;

    const drvBtn = body.querySelector("#pdet-drive");
    if (drvBtn) drvBtn.addEventListener("click", async () => {
      drvBtn.disabled = true; drvBtn.textContent = "Uploading…";
      try {
        const out = await api("/api/products/" + encodeURIComponent(id) + "/drive", "POST", { force: drvBtn.dataset.force === "1" });
        toast(out.already ? "Already on Drive." : "Uploaded to Drive.");
      } catch (x) { toast("Drive: " + x.message, "error"); }
      openDetail(id);
    });

    // Page previews only exist when the build rendered them. If page 1 is missing,
    // replace the whole strip with a note instead of 44 blank tiles.
    const strip = body.querySelector(".pstrip");
    const pgImgs = strip ? $$("img", strip) : [];
    if (strip && pgImgs.length) {
      const prune = () => {
        if (strip.dataset.pruned) return;
        strip.dataset.pruned = "1";
        strip.innerHTML = `<div class="muted small">Page previews aren’t rendered for this product yet. The PDF still opens from the row menu.</div>`;
      };
      pgImgs.forEach(img => img.addEventListener("error", () => { if (img === pgImgs[0]) prune(); }));
      setTimeout(() => {
        if (pgImgs[0] && pgImgs[0].complete && pgImgs[0].naturalWidth === 0) prune();
      }, 900);
    }

    const closeBtn = $("#pdet-close") || $("#pdetx");
    if (closeBtn) { closeBtn.focus(); }
    $$("#pdet-close, #pdetx").forEach(b => b.addEventListener("click", closeDetail));
    $$("[data-lbm]", body).forEach(b => b.addEventListener("click", () => lightbox(mkList, Math.max(0, mkList.findIndex(m => m.cap === b.dataset.lbm)))));
    $$("[data-lbp]", body).forEach(b => b.addEventListener("click", () => lightbox(pg, +b.dataset.lbp)));
  }

  /* ------------------------------------------------------------ lightbox */
  function lbShow() {
    const it = LB.list[LB.i];
    if (!it) return;
    const img = $("#plbimg");
    img.src = it.src;
    img.onerror = () => OW.imgFail(img);
    $("#plbcap").textContent = it.cap + " · " + (LB.i + 1) + " / " + LB.list.length;
  }
  function lightbox(list, i) {
    if (!list.length) return;
    LB.list = list;
    LB.i = Math.max(0, Math.min(list.length - 1, i || 0));
    const el = $("#plb");
    lbShow();
    el.hidden = false;
    el.focus();
  }
  function lbClose() {
    $("#plb").hidden = true;
  }
  function lbStep(dir) {
    LB.i = (LB.i + dir + LB.list.length) % LB.list.length;
    lbShow();
  }

  /* ------------------------------------------------------------ row actions */
  async function rebuild(p) {
    const rb = p.rebuild || {};
    let req = null;
    const body = `<p class="muted small">Makes a new order and builds it into a new folder (the next free <code>${esc(p.id.replace(/-v\d+$/, ""))}-vN</code>). The current product is not changed.</p>
      <label class="label" for="rbt">Term</label>
      <input id="rbt" class="field" value="${esc(rb.term || p.title)}">
      <span class="label" id="rbg-label">Grades</span>
      <div class="chips" id="rbg" role="group" aria-labelledby="rbg-label">
        ${GRADES.map(g => `<button type="button" class="chip${(rb.grades || []).includes(g) ? " on" : ""}" data-g="${esc(g)}" aria-pressed="${(rb.grades || []).includes(g)}">${esc(g)}</button>`).join("")}
      </div>
      <label class="label" for="rbp">Activity pages</label>
      <input id="rbp" class="field field-narrow" type="number" min="1" max="60" value="${esc(rb.pages || 20)}">
      <label class="label" for="rbn">What should change? <span class="opt">optional</span></label>
      <textarea id="rbn" class="field" rows="3" placeholder="e.g. bigger pictures, swap the maze for a counting page…"></textarea>
      <p class="note bad" id="rberr" role="alert"></p>`;

    const v = await OW.modal({
      title: "Rebuild " + p.title,
      body,
      autofocus: "#rbt",
      actions: [{ label: "Create order", value: "ok", variant: "primary" }, { label: "Cancel", value: "" }],
      onMount(root) {
        $$("#rbg .chip", root).forEach(c => c.addEventListener("click", () => {
          const on = c.classList.toggle("on");
          c.setAttribute("aria-pressed", String(on));
        }));
      },
      onPick(val, root) {
        if (val !== "ok") return true;
        const term = root.querySelector("#rbt").value.trim();
        const grades = $$("#rbg .chip.on", root).map(c => c.dataset.g);
        if (!term || !grades.length) {
          root.querySelector("#rberr").textContent = "A term and at least one grade are required.";
          return false;
        }
        req = {
          term,
          grades,
          pages: parseInt(root.querySelector("#rbp").value, 10) || 20,
          notes: ("Rebuild of products/" + p.id + ". " + root.querySelector("#rbn").value.trim()).trim(),
        };
        return true;
      },
    });
    if (v !== "ok" || !req) return;

    let o;
    try {
      o = await api("/api/products/" + encodeURIComponent(p.id) + "/rebuild", "POST", req);
    } catch (x) {
      return toast("Could not create the order: " + x.message, "error");
    }
    toast("Order created for products/" + o.output_slug, "ok");
    const start = await OW.confirm({
      title: "Start the Hermes build now?",
      body: "The order is in the queue. Building it will use your Google image credits.",
      ok: "Start Hermes",
    });
    if (start) {
      try {
        const r = await api("/api/orders/" + o.id + "/hermes", "POST", {});
        toast(r.ok ? "Hermes started (PID " + r.pid + ")" : r.error, r.ok ? "ok" : "error");
      } catch (x) {
        toast(x.message, "error");
      }
    }
    await OW.orders.load().catch(() => {});
    OW.showPanel("orders");
  }

  /* ------------------------------------------------------------ init */
  function init() {
    $("#pq").addEventListener("input", OW.debounce(renderProducts, 120));
    $("#pstat").addEventListener("change", renderProducts);

    $("#psortsel").innerHTML = [["title", "Product"], ["status", "Status"], ["built", "Built"], ["pages", "Pages"],
      ["grades", "Grades"], ["built_by", "Built by"], ["qa_passed", "QA"]]
      .map(([k, l]) => `<option value="${k}:1">${l} ▲</option><option value="${k}:-1">${l} ▼</option>`).join("");
    $("#psortsel").addEventListener("change", e => {
      const [k, d] = e.target.value.split(":");
      psort = { key: k, dir: +d };
      store.set("ow.prodSort", psort);
      renderProducts();
    });

    $$("#thead-products .sh").forEach(b => b.addEventListener("click", () => {
      psort = psort.key === b.dataset.ps
        ? { key: psort.key, dir: -psort.dir }
        : { key: b.dataset.ps, dir: PNUM.has(b.dataset.ps) || b.dataset.ps === "built" ? -1 : 1 };
      store.set("ow.prodSort", psort);
      renderProducts();
    }));

    $("#pb").addEventListener("click", async e => {
      const menuBtn = e.target.closest("[data-menu]");
      if (menuBtn) {
        e.stopPropagation();
        const menu = menuBtn.closest(".menu");
        const was = menu.classList.contains("open");
        $$(".menu.open").forEach(m => { m.classList.remove("open"); const b = m.querySelector("[data-menu]"); if (b) b.setAttribute("aria-expanded", "false"); });
        if (!was) { menu.classList.add("open"); menuBtn.setAttribute("aria-expanded", "true"); }
        return;
      }
      const openBtn = e.target.closest("[data-open]");
      if (openBtn) {
        closeMenus();
        const p = prod(openBtn.dataset.p);
        if (!p) return;
        if (openBtn.dataset.open === "pdf") return window.open(purl(p, p.pdf), "_blank", "noopener");
        return;
      }
      const rbBtn = e.target.closest("[data-rb]");
      if (rbBtn) { closeMenus(); return rebuild(prod(rbBtn.dataset.rb)); }
      const rmBtn = e.target.closest("[data-rm]");
      if (rmBtn) {
        closeMenus();
        const p = prod(rmBtn.dataset.rm);
        if (!p) return;
        const go = await OW.confirm({
          title: "Remove this product?",
          body: `<b>${esc(p.title)}</b> moves to <code>_archive/removed-products/</code>. Nothing is deleted, and you can restore it from “Recently removed”.`,
          ok: "Remove",
          danger: true,
        });
        if (!go) return;
        try {
          await api("/api/products/" + encodeURIComponent(p.id) + "/remove", "POST", {});
          toast("Moved to the archive", "ok");
          await loadProducts();
        } catch (x) { toast(x.message, "error"); }
        return;
      }
      const row = e.target.closest("[data-detail]");
      if (row && !e.target.closest("button, select, a, input, .menu")) openDetail(row.dataset.detail);
    });

    $("#pb").addEventListener("keydown", e => {
      if (e.key !== "Enter" && e.key !== " ") return;
      const row = e.target.closest("[data-detail]");
      if (row && e.target === row) { e.preventDefault(); openDetail(row.dataset.detail); }
    });

    $("#pb").addEventListener("change", e => {
      const sel = e.target.closest("select[data-st]");
      if (!sel) return;
      api("/api/products/" + encodeURIComponent(sel.dataset.st), "PUT", { status: sel.value })
        .then(() => { toast("Status saved", "ok"); return loadProducts(); })
        .catch(x => toast(x.message, "error"));
    });

    $("#prl").addEventListener("click", async e => {
      const b = e.target.closest("[data-restore]");
      if (!b) return;
      try {
        await api("/api/products/" + encodeURIComponent(b.dataset.restore) + "/restore", "POST", { path: b.dataset.path });
        toast("Product restored", "ok");
        await loadProducts();
      } catch (x) { toast(x.message, "error"); }
    });

    const scrim = $("#pdet .scrim");
    if (scrim) scrim.addEventListener("click", closeDetail);

    document.addEventListener("keydown", e => {
      if (e.key === "Escape") {
        if (!$("#plb").hidden) { lbClose(); return; }
        if (!$("#pdet").hidden && !$("#modal").open) { closeDetail(); return; }
        closeMenus();
      }
    });

    $("#plb").addEventListener("click", e => {
      const nav = e.target.closest("[data-lb]");
      if (nav) {
        if (nav.dataset.lb === "prev") lbStep(-1);
        else if (nav.dataset.lb === "next") lbStep(1);
        else lbClose();
        return;
      }
      if (!e.target.closest("figure")) lbClose();
    });
    $("#plb").addEventListener("keydown", e => {
      if (e.key === "ArrowRight") { e.preventDefault(); lbStep(1); }
      if (e.key === "ArrowLeft") { e.preventDefault(); lbStep(-1); }
      if (e.key === "Escape") lbClose();
    });

    document.addEventListener("ow:panel", e => {
      if (e.detail === "products") loadProducts().catch(() => {});
    });

    setInterval(() => {
      if (!document.getElementById("products").classList.contains("on")) return;
      if ($("#modal").open || !$("#pdet").hidden || !$("#plb").hidden) return;
      if ($$(".menu.open").length) return;
      loadProducts().catch(() => {});
    }, 15000);

    return loadProducts();
  }

  function closeMenus() {
    $$(".menu.open").forEach(m => {
      m.classList.remove("open");
      const b = m.querySelector("[data-menu]");
      if (b) b.setAttribute("aria-expanded", "false");
    });
  }
  document.addEventListener("click", closeMenus);

  OW.products = { init, load: loadProducts };
})();
