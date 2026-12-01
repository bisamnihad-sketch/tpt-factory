/* Catalogue (owner only): how many products each account has made and which
   ones. Every number comes from the seller's own workspace via
   /api/admin/catalog — the server re-checks the owner role on each call. */
(function () {
  const OW = window.OW;
  const $ = s => document.querySelector(s);
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  let D = null;              // the last /api/admin/catalog payload
  let EXPANDED = new Set();  // uids whose product list is open
  let FOCUS = "";            // seller filter set by the per-row button
  let booted = false;

  const toast = (m, k) => (OW.toast ? OW.toast(m, k || "ok") : console.log("[catalog]", m));

  function when(ts) {
    if (!ts) return "—";
    try { return new Date(ts).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" }); }
    catch (_) { return String(ts).slice(0, 10); }
  }
  const ago = ts => {
    if (!ts) return "—";
    const d = (Date.now() - new Date(ts).getTime()) / 86400000;
    if (!isFinite(d)) return when(ts);
    if (d < 1) return "today";
    if (d < 2) return "yesterday";
    return Math.round(d) + "d ago";
  };
  const limit = v => (v == null ? "—" : v < 0 ? "∞" : String(v));

  async function api(path) {
    const r = await fetch(path, { credentials: "same-origin" });
    let d = {};
    try { d = await r.json(); } catch (_) {}
    if (!r.ok) throw new Error(d.error || ("HTTP " + r.status));
    return d;
  }

  function sellerPill(u) {
    if (u.deleted) return '<span class="pill pill-off">deleted</span>';
    if (u.status !== "active") return '<span class="pill pill-off">disabled</span>';
    if (u.role === "owner") return '<span class="pill pill-owner">studio</span>';
    return '<span class="pill pill-on">active</span>';
  }

  /* ------------------------------------------------------------ product list */
  const thumbSrc = (uid, p) => p.thumb
    ? `/api/admin/catalog/${encodeURIComponent(uid)}/${encodeURIComponent(p.slug)}/${encodeURIComponent(p.thumb)}`
    : "";

  function productRow(uid, p) {
    const grade = (p.grades || []).join(", ") || "—";
    const flags = [];
    if (!p.pdf) flags.push('<span class="badge badge-danger">no PDF</span>');
    if (p.qa_passed === false) flags.push('<span class="badge badge-danger">QA failed</span>');
    if ((p.marketing_missing || []).length) flags.push('<span class="badge badge-warn">marketing −' + p.marketing_missing.length + "</span>");
    if (p.delivered) flags.push('<span class="badge badge-ok">sent</span>');
    const src = thumbSrc(uid, p);
    return `<tr class="cat-prow">
      <td class="cat-thumbcell">${src
        ? `<img class="cat-thumb" loading="lazy" alt="" src="${esc(src)}">`
        : '<div class="cat-thumb none"></div>'}</td>
      <td class="mono small">${esc(when(p.built))}</td>
      <td>${esc(p.title)}</td>
      <td class="mono small">${esc(grade)}</td>
      <td class="r mono">${p.pages == null ? "—" : p.pages}</td>
      <td class="mono small">${esc(p.slug)}</td>
      <td class="mono small r">${p.pdf_mb == null ? "—" : p.pdf_mb + " MB"}</td>
      <td>${flags.join(" ") || '<span class="muted small">ok</span>'}</td>
    </tr>`;
  }

  function productTable(uid, items, sort) {
    if (!items.length) return '<p class="hint" style="margin:8px 0 0">No products on disk yet.</p>';
    const sorted = items.slice().sort((a, b) => {
      if (sort === "title") return (a.title || a.slug || "").localeCompare(b.title || b.slug || "");
      if (sort === "pages") return (b.pages || 0) - (a.pages || 0);
      return (b.built || "").localeCompare(a.built || "");
    });
    return `<div class="tscroll cat-sub"><table class="adm">
      <thead><tr>
        <th scope="col" class="cat-thumbcell"></th>
        <th scope="col">Built</th><th scope="col">Title</th><th scope="col">Grade</th>
        <th scope="col" class="r">Pages</th><th scope="col">Folder</th>
        <th scope="col" class="r">PDF</th><th scope="col">State</th>
      </tr></thead>
      <tbody>${sorted.map(p => productRow(uid, p)).join("")}</tbody>
    </table></div>`;
  }

  /* ------------------------------------------------------------ main table */
  function render() {
    if (!D) return;
    const q = ($("#catQ") && $("#catQ").value || "").trim().toLowerCase();
    const seller = FOCUS || ($("#catSeller") && $("#catSeller").value) || "";
    const sort = ($("#catSort") && $("#catSort").value) || "built";

    const t = D.totals || {};
    $("#kAccounts").textContent = t.accounts ?? "—";
    $("#kSellers").textContent = t.sellers ?? "—";
    $("#kProducts").textContent = t.products ?? "—";
    $("#kPdf").textContent = t.with_pdf ?? "—";
    $("#kDelivered").textContent = t.delivered ?? "—";
    $("#kBilled").textContent = t.billed ?? "—";
    $("#catStamp").textContent = D.generated_at
      ? "scanned " + new Date(D.generated_at).toLocaleTimeString() : "";

    const sel = $("#catSeller");
    if (sel && sel.options.length <= 1) {
      sel.innerHTML = '<option value="">All sellers</option>' + (D.users || [])
        .map(u => `<option value="${esc(u.uid)}">${esc(u.email)}</option>`).join("");
    }
    if (sel) sel.value = seller;

    let rows = (D.users || []).slice();
    if (seller) rows = rows.filter(u => u.uid === seller);
    if (q) {
      rows = rows.filter(u => (u.email + " " + u.store_name).toLowerCase().includes(q)
        || (u.items || []).some(p => ((p.title || "") + " " + (p.grades || []).join(" ")
          + " " + (p.slug || "")).toLowerCase().includes(q)));
    }
    rows.sort((a, b) => {
      if (sort === "seller") return a.email.localeCompare(b.email);
      if (sort === "pages") return (b.items || []).reduce((n, p) => n + (p.pages || 0), 0)
        - (a.items || []).reduce((n, p) => n + (p.pages || 0), 0);
      if (sort === "title") return (a.store_name || a.email || "").localeCompare(b.store_name || b.email || "");
      return (b.last_built || "").localeCompare(a.last_built || "");
    });

    const shown = rows.reduce((n, u) => n + (u.items || []).length, 0);
    const filtering = !!(q || seller);
    const matched = filtering
      ? rows.reduce((n, u) => n + (u.items || []).filter(p => !q
          || ((p.title || "") + " " + (p.grades || []).join(" ") + " " + (p.slug || "")
              + " " + (u.email || "")).toLowerCase().includes(q)).length, 0)
      : shown;
    $("#catCount").textContent = filtering
      ? rows.length + " account" + (rows.length === 1 ? "" : "s") + " · "
        + matched + " product" + (matched === 1 ? "" : "s") + " match"
      : rows.length + " account" + (rows.length === 1 ? "" : "s")
        + " · " + shown + " product" + (shown === 1 ? "" : "s");

    if (!rows.length) {
      $("#catRows").innerHTML = '<tr><td colspan="9" class="muted">No accounts match.</td></tr>';
    } else {
      $("#catRows").innerHTML = rows.map((u, i) => {
        const open = EXPANDED.has(u.uid);
        const warn = u.builds_failed > 0 ? ` <span class="badge badge-warn">${u.builds_failed} failed</span>` : "";
        const live = u.building ? '<span class="badge badge-info">building</span>' : "";
        return `
          <tr data-uid="${esc(u.uid)}" class="cat-urow">
            <td class="r mono">${i + 1}</td>
            <td>
              <div><span class="mono">${esc(u.email)}</span> ${sellerPill(u)} ${live}</div>
              <div class="muted small">${esc(u.store_name || "—")}</div>
            </td>
            <td class="r mono"><b>${u.products}</b></td>
            <td class="r mono">${u.with_pdf}</td>
            <td class="r mono">${u.billed}${u.unbilled ? ` <span class="badge badge-warn" title="Products on disk with no counted build — the quota never charged for them">+${u.unbilled} unbilled</span>` : ""}${warn}</td>
            <td class="r mono">${u.builds_failed || "—"}</td>
            <td class="mono small">${ago(u.last_built)}</td>
            <td class="mono small">${limit(u.daily_limit)}</td>
            <td class="r">
              <button type="button" class="btn btn-sm" data-cact="toggle">${open ? "Hide" : "Products"}</button>
            </td>
          </tr>
          ${open ? `<tr class="cat-exp"><td colspan="9">${productTable(u.uid, u.items || [], sort)}</td></tr>` : ""}`;
      }).join("");
    }

    // overlap: same term + grade under more than one account
    const ov = D.overlap || [];
    $("#catOverlap").hidden = !ov.length;
    if (ov.length) {
      $("#catOverlapBody").innerHTML = ov.map(o => `
        <div class="ov-row">
          <div><b>${esc(o.term)}</b> <span class="muted small">${esc((o.grades || []).join(", "))}</span></div>
          <div class="muted small">${o.sellers.map(esc).join(" · ")}</div>
          <div class="small">${o.products.map(p => `${esc(p.title)} <span class="muted">(${esc(p.seller)})</span>`).join("<br>")}</div>
        </div>`).join("");
    }
  }

  async function load(force) {
    try {
      D = await api("/api/admin/catalog" + (force ? "?refresh=1" : ""));
      render();
    } catch (e) {
      $("#catRows").innerHTML = `<tr><td colspan="9" class="muted">${esc(e.message)}</td></tr>`;
    }
  }

  function wire() {
    if (!$("#catRows")) return;
    $("#catReload").addEventListener("click", () => load(true));
    $("#catQ").addEventListener("input", render);
    $("#catSeller").addEventListener("change", () => { FOCUS = ""; render(); });
    $("#catSort").addEventListener("change", render);
    $("#catRows").addEventListener("click", e => {
      const b = e.target.closest("button[data-cact]");
      if (!b) return;
      const uid = b.closest("tr").dataset.uid;
      if (EXPANDED.has(uid)) EXPANDED.delete(uid); else EXPANDED.add(uid);
      render();
    });
  }

  function init() {
    if (booted) return;
    booted = true;
    wire();
    return load(false);
  }

  /* From the Users table: jump to this seller's products. */
  function openFor(uid) {
    FOCUS = uid;
    EXPANDED.add(uid);
    const q = $("#catQ");
    if (q) q.value = "";
    if (OW.showPanel) OW.showPanel("catalog");
    if (!D) return load(false);
    render();
  }

  OW.catalog = { init, load, openFor };
})();
