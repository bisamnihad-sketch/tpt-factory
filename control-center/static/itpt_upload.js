"use strict";

/* iTPT Upload (owner only): inventory of finished studio products
   (upload-ready, queued/running upload, saved drafts, and published items),
   with combined persisted Grades, Niches, and Themes filtering, search,
   niche grouping, and per-product Upload to Store private-draft action. */
(function () {
  const OW = (window.OW = window.OW || {});
  const { $, esc, api, toast, gradeClass } = OW;

  const UNTAGGED = "Untagged";
  const UNTAGGED_FILTER = "__untagged__";
  const GRADE_ORDER = { prek: 0, k: 1, "1st": 2, "2nd": 3, "3rd": 4 };
  const STATUS_TONE = {
    "Draft": "neutral",
    "Ready for review": "info",
    "Check": "warn",
    "Ready to upload": "info",
    "Uploaded (draft on TpT)": "warn",
    "Published": "ok",
    "Not approved": "danger",
  };

  let D = null;
  let booted = false;
  let selectedGrade = "";
  let selectedNiche = "";
  let selectedTheme = "";

  function normKey(s) {
    return String(s ?? "").trim().toLowerCase();
  }

  function gradeSort(a, b) {
    const ka = normKey(a.grade);
    const kb = normKey(b.grade);
    const oa = Object.prototype.hasOwnProperty.call(GRADE_ORDER, ka) ? GRADE_ORDER[ka] : 99;
    const ob = Object.prototype.hasOwnProperty.call(GRADE_ORDER, kb) ? GRADE_ORDER[kb] : 99;
    if (oa !== ob) return oa - ob;
    return a.grade.localeCompare(b.grade, undefined, { sensitivity: "base" });
  }

  function filterItems(items, niche, grade, theme, q) {
    const nWant = String(niche || "").trim();
    const gWant = String(grade || "").trim();
    const tWant = String(theme || "").trim();
    const qWant = normKey(q || "");
    const nCf = normKey(nWant);
    const gCf = normKey(gWant);
    const tCf = normKey(tWant);

    return (items || []).filter(item => {
      const niches = item.niches || [];
      const grades = item.grades || [];
      const themes = item.themes || [];

      if (nWant === UNTAGGED_FILTER) {
        if (niches.length) return false;
      } else if (nWant) {
        if (!niches.some(n => normKey(n) === nCf)) return false;
      }

      if (gWant === UNTAGGED_FILTER) {
        if (grades.length) return false;
      } else if (gWant) {
        if (!grades.some(g => normKey(g) === gCf)) return false;
      }

      if (tWant === UNTAGGED_FILTER) {
        if (themes.length) return false;
      } else if (tWant) {
        if (!themes.some(t => normKey(t) === tCf)) return false;
      }

      if (qWant) {
        const hay = [
          item.title || "",
          item.slug || "",
          item.status || "",
          niches.join(" "),
          themes.join(" "),
          grades.join(" "),
        ].join(" ").toLowerCase();
        if (!hay.includes(qWant)) return false;
      }

      return true;
    });
  }

  function groupByNiche(items, activeNiche) {
    const nWant = String(activeNiche || "").trim();
    const nCf = normKey(nWant);
    const buckets = new Map();
    const untagged = [];

    (items || []).forEach(item => {
      const niches = item.niches || [];
      if (!niches.length) {
        if (!nWant || nWant === UNTAGGED_FILTER) untagged.push(item);
        return;
      }
      if (nWant === UNTAGGED_FILTER) return;
      const seen = new Set();
      niches.forEach(n => {
        const key = normKey(n);
        if (!key || (nWant && key !== nCf) || seen.has(key)) return;
        seen.add(key);
        if (!buckets.has(key)) buckets.set(key, { niche: n, untagged: false, items: [] });
        buckets.get(key).items.push(item);
      });
    });

    const groups = Array.from(buckets.values()).sort((a, b) =>
      a.niche.localeCompare(b.niche, undefined, { sensitivity: "base" })
    );
    groups.forEach(g => { g.count = g.items.length; });
    if (untagged.length) {
      groups.push({ niche: UNTAGGED, untagged: true, count: untagged.length, items: untagged });
    }
    return groups;
  }

  function computeFacetCounts(allItems, { field, labelKey, niche, grade, theme, q, sortFn }) {
    const known = new Map();
    (allItems || []).forEach(item => {
      (item[field] || []).forEach(val => {
        const k = normKey(val);
        if (k && !known.has(k)) known.set(k, val);
      });
    });

    const matching = filterItems(allItems || [], niche, grade, theme, q);
    const counts = new Map();
    let untagged = 0;

    matching.forEach(item => {
      const vals = item[field] || [];
      if (!vals.length) {
        untagged += 1;
        return;
      }
      const seen = new Set();
      vals.forEach(val => {
        const k = normKey(val);
        if (!k || seen.has(k)) return;
        seen.add(k);
        if (!known.has(k)) known.set(k, val);
        counts.set(k, (counts.get(k) || 0) + 1);
      });
    });

    const entries = Array.from(known.entries())
      .map(([k, label]) => ({ [labelKey]: label, count: counts.get(k) || 0, untagged: false }))
      .sort(sortFn || ((a, b) => a[labelKey].localeCompare(b[labelKey], undefined, { sensitivity: "base" })));

    return {
      total: matching.length,
      entries,
      untagged,
      totalUntagged: (allItems || []).filter(i => !(i[field] || []).length).length,
    };
  }

  function computeGradeCounts(allItems, niche, theme, q) {
    const res = computeFacetCounts(allItems, {
      field: "grades",
      labelKey: "grade",
      niche,
      grade: "",
      theme,
      q,
      sortFn: gradeSort,
    });
    return { total: res.total, grades: res.entries, untagged: res.untagged, totalUntagged: res.totalUntagged };
  }

  function computeNicheCounts(allItems, grade, theme, q) {
    const res = computeFacetCounts(allItems, {
      field: "niches",
      labelKey: "niche",
      niche: "",
      grade,
      theme,
      q,
    });
    return { total: res.total, niches: res.entries, untagged: res.untagged, totalUntagged: res.totalUntagged };
  }

  function computeThemeCounts(allItems, grade, niche, q) {
    const res = computeFacetCounts(allItems, {
      field: "themes",
      labelKey: "theme",
      niche,
      grade,
      theme: "",
      q,
    });
    return { total: res.total, themes: res.entries, untagged: res.untagged, totalUntagged: res.totalUntagged };
  }

  function syncSelectedFilters() {
    const f = (D && D.filters) || {};
    if (selectedGrade && selectedGrade !== UNTAGGED_FILTER) {
      if (!(f.grades || []).some(g => normKey(g) === normKey(selectedGrade))) selectedGrade = "";
    }
    if (selectedNiche && selectedNiche !== UNTAGGED_FILTER) {
      if (!(f.niches || []).some(n => normKey(n) === normKey(selectedNiche))) selectedNiche = "";
    }
    if (selectedTheme && selectedTheme !== UNTAGGED_FILTER) {
      if (!(f.themes || []).some(t => normKey(t) === normKey(selectedTheme))) selectedTheme = "";
    }
  }

  function renderFacetColumn({ boxSel, metaSel, entries, labelKey, attr, allLabel, unitSingular, unitPlural, selected, total, untagged, totalUntagged, allTotal }) {
    const box = $(boxSel);
    const meta = $(metaSel);
    if (!box) return;

    const chips = [
      `<button type="button" class="chip${selected === "" ? " on" : ""}" ${attr}="" aria-pressed="${selected === ""}">${esc(allLabel)} <span class="chip-n">${total}</span></button>`,
    ];

    entries.forEach(entry => {
      const label = entry[labelKey];
      const on = normKey(selected) === normKey(label);
      chips.push(
        `<button type="button" class="chip${on ? " on" : ""}" ${attr}="${esc(label)}" aria-pressed="${on}">${esc(label)} <span class="chip-n">${entry.count}</span></button>`
      );
    });

    if (totalUntagged > 0 || untagged > 0 || selected === UNTAGGED_FILTER) {
      const on = selected === UNTAGGED_FILTER;
      chips.push(
        `<button type="button" class="chip${on ? " on" : ""}" ${attr}="${UNTAGGED_FILTER}" aria-pressed="${on}">Untagged <span class="chip-n">${untagged}</span></button>`
      );
    }

    box.innerHTML = chips.join("");
    if (meta) {
      const nVals = entries.length;
      meta.textContent = `${nVals} ${nVals === 1 ? unitSingular : unitPlural}${totalUntagged ? ` · ${totalUntagged} untagged` : ""} · ${allTotal} total`;
    }
  }

  function statusCell(p) {
    if (p.status_editable && p.slug) {
      const tone = STATUS_TONE[p.status] || "neutral";
      const statuses = (D && D.statuses) || [];
      const opts = statuses.map(s => `<option${s === p.status ? " selected" : ""}>${esc(s)}</option>`).join("");
      return `<select class="field field-sm status-select tone-${tone}" data-itpt-st="${esc(p.slug)}" aria-label="Status for ${esc(p.title)}">${opts}</select>`;
    }
    const label = OW.statusLabel ? OW.statusLabel(p.status) : (p.status || "—");
    return `<span class="badge badge-neutral">${esc(label)}</span>`;
  }

  function uploadCell(p) {
    const tpt = p.tpt || {};
    if (tpt.storefront_live) {
      const label = `TpT: live${tpt.item_id ? " #" + tpt.item_id : ""}`;
      return tpt.storefront_url
        ? `<a class="badge badge-ok badge-link" href="${esc(tpt.storefront_url)}" target="_blank" rel="noopener" title="Already live on TpT storefront">${esc(label)}</a>`
        : `<span class="badge badge-ok" title="Already live on TpT storefront">${esc(label)}</span>`;
    }
    if (tpt.state === "draft_verified_inactive" || tpt.state === "draft_saved_inactive") {
      const label = `TpT: draft${tpt.item_id ? " #" + tpt.item_id : ""}`;
      const tip = "Already saved on TpT as a private inactive draft";
      return tpt.url
        ? `<a class="badge badge-ok badge-link" href="${esc(tpt.url)}" target="_blank" rel="noopener" title="${tip}">${esc(label)}</a>`
        : `<span class="badge badge-ok" title="${tip}">${esc(label)}</span>`;
    }
    if (tpt.running) {
      return `<span class="badge badge-active" title="Private draft upload is running">TpT: uploading…</span>`;
    }
    if (tpt.queued) {
      const pos = tpt.queue_position ? " #" + tpt.queue_position : "";
      return `<span class="badge badge-info" title="Queued for private draft upload">TpT: queued${esc(pos)}</span>`;
    }
    if (p.upload_ready && p.slug) {
      const retryNote = (tpt.state === "submit_problem" || tpt.state === "form_filled_not_submitted" || tpt.state === "upload_failed")
        ? `<div class="muted small itpt-reason">${esc(tpt.error || "Last upload needs check")}</div>`
        : "";
      return `<div class="itpt-upload-cell"><button type="button" class="btn btn-sm btn-secondary" data-itpt-upload="${esc(p.slug)}">Upload to Store</button>${retryNote}</div>`;
    }
    const reason = p.not_ready_reason || (!p.in_products ? "Not in products/ yet" : "Not ready");
    return `<div class="itpt-upload-cell"><button type="button" class="btn btn-sm btn-secondary" disabled title="${esc(reason)}">Upload to Store</button><div class="muted small itpt-reason">${esc(reason)}</div></div>`;
  }

  function titleCell(p) {
    const titleHtml = p.detail_available && p.slug
      ? `<button type="button" class="link itpt-title-btn" data-itpt-detail="${esc(p.slug)}">${esc(p.title)}</button>`
      : `<span class="itpt-title-text">${esc(p.title)}</span>`;

    const flags = [];
    if (p.in_products && !p.has_pdf) flags.push('<span class="badge badge-neutral">no PDF</span>');
    if (p.qa_passed === false) flags.push('<span class="badge badge-danger">QA failed</span>');

    const loc = p.in_products ? `products/${p.slug}` : p.in_build ? `build/${p.slug}` : (p.order_id ? `order #${p.order_id}` : p.id);
    const extraNiches = (p.niches || []).length > 1 ? ` · niches: ${p.niches.join(", ")}` : "";
    return `<div class="itpt-title-wrap">
      <div class="itpt-title-row">${titleHtml}${flags.length ? " " + flags.join(" ") : ""}</div>
      <div class="muted small mono itpt-sub">${esc(loc)}${esc(extraNiches)}</div>
    </div>`;
  }

  function rowHtml(p) {
    const grades = (p.grades || []).length
      ? p.grades.map(g => `<span class="gtag ${gradeClass ? gradeClass(g) : ""}">${esc(g)}</span>`).join(" ")
      : '<span class="muted small">Untagged</span>';
    const themes = (p.themes || []).length
      ? p.themes.map(t => `<span class="gtag itpt-theme-tag">${esc(t)}</span>`).join(" ")
      : '<span class="muted small">Untagged</span>';
    const detailBtn = p.detail_available && p.slug
      ? `<button type="button" class="btn btn-sm btn-secondary" data-itpt-detail="${esc(p.slug)}">Details</button>`
      : '<span class="muted small">—</span>';

    return `<tr>
      <td data-label="Title">${titleCell(p)}</td>
      <td data-label="Grades"><div class="itpt-tags">${grades}</div></td>
      <td data-label="Themes"><div class="itpt-tags">${themes}</div></td>
      <td data-label="Status">${statusCell(p)}</td>
      <td data-label="Upload to Store">${uploadCell(p)}</td>
      <td data-label="Details" class="r">${detailBtn}</td>
    </tr>`;
  }

  function render() {
    if (!D) return;
    const qEl = $("#itptQ");
    const q = qEl ? String(qEl.value || "").trim() : "";
    const clearBtn = $("#itptClear");
    if (clearBtn) clearBtn.hidden = !(selectedGrade || selectedNiche || selectedTheme || q);

    const allItems = D.items || [];
    const allTotal = allItems.length;

    const gSummary = computeGradeCounts(allItems, selectedNiche, selectedTheme, q);
    renderFacetColumn({
      boxSel: "#itptGrades",
      metaSel: "#itptGradeMeta",
      entries: gSummary.grades,
      labelKey: "grade",
      attr: "data-itpt-grade",
      allLabel: "All grades",
      unitSingular: "grade",
      unitPlural: "grades",
      selected: selectedGrade,
      total: gSummary.total,
      untagged: gSummary.untagged,
      totalUntagged: gSummary.totalUntagged,
      allTotal,
    });

    const nSummary = computeNicheCounts(allItems, selectedGrade, selectedTheme, q);
    renderFacetColumn({
      boxSel: "#itptNiches",
      metaSel: "#itptNicheMeta",
      entries: nSummary.niches,
      labelKey: "niche",
      attr: "data-itpt-niche",
      allLabel: "All niches",
      unitSingular: "niche",
      unitPlural: "niches",
      selected: selectedNiche,
      total: nSummary.total,
      untagged: nSummary.untagged,
      totalUntagged: nSummary.totalUntagged,
      allTotal,
    });

    const tSummary = computeThemeCounts(allItems, selectedGrade, selectedNiche, q);
    renderFacetColumn({
      boxSel: "#itptThemes",
      metaSel: "#itptThemeMeta",
      entries: tSummary.themes,
      labelKey: "theme",
      attr: "data-itpt-theme",
      allLabel: "All themes",
      unitSingular: "theme",
      unitPlural: "themes",
      selected: selectedTheme,
      total: tSummary.total,
      untagged: tSummary.untagged,
      totalUntagged: tSummary.totalUntagged,
      allTotal,
    });

    const items = filterItems(allItems, selectedNiche, selectedGrade, selectedTheme, q);
    const groups = groupByNiche(items, selectedNiche);

    const cnt = $("#itptCount");
    if (cnt) {
      const base = `${items.length} of ${allTotal} product${allTotal === 1 ? "" : "s"}`;
      cnt.textContent = `${base} · ${groups.length} niche group${groups.length === 1 ? "" : "s"}`;
    }
    const stamp = $("#itptStamp");
    if (stamp && D.generated_at) {
      stamp.textContent = "scanned " + new Date(D.generated_at).toLocaleTimeString();
    }

    const tbody = $("#itptRows");
    if (!tbody) return;
    if (!groups.length) {
      tbody.innerHTML = `<tr><td colspan="6" class="muted">${allTotal ? "No products match the selected filters." : "No finished, upload-ready, or uploaded studio products found yet."}</td></tr>`;
      return;
    }

    tbody.innerHTML = groups.map(g => {
      const head = `<tr class="itpt-group-row${g.untagged ? " is-untagged" : ""}">
        <td colspan="6">
          <div class="itpt-group-head">
            <strong>${esc(g.niche)}</strong>
            ${g.untagged ? '<span class="badge badge-neutral">no niche metadata</span>' : ""}
            <span class="muted small mono">${g.count} product${g.count === 1 ? "" : "s"}</span>
          </div>
        </td>
      </tr>`;
      return head + g.items.map(rowHtml).join("");
    }).join("");
  }

  async function load() {
    if (!OW.me || OW.me.role !== "owner") return;
    const tbody = $("#itptRows");
    try {
      D = await api("/api/admin/itpt-upload");
      syncSelectedFilters();
      render();
    } catch (e) {
      if (tbody) tbody.innerHTML = `<tr><td colspan="6" class="muted">${esc(e.message || "Could not load inventory")}</td></tr>`;
    }
  }

  function wire() {
    const gradeBox = $("#itptGrades");
    const nicheBox = $("#itptNiches");
    const themeBox = $("#itptThemes");
    const qEl = $("#itptQ");
    const clearEl = $("#itptClear");
    const reloadEl = $("#itptReload");
    const rowsEl = $("#itptRows");

    if (gradeBox) {
      gradeBox.addEventListener("click", e => {
        const btn = e.target.closest("[data-itpt-grade]");
        if (!btn) return;
        selectedGrade = btn.dataset.itptGrade || "";
        render();
      });
    }
    if (nicheBox) {
      nicheBox.addEventListener("click", e => {
        const btn = e.target.closest("[data-itpt-niche]");
        if (!btn) return;
        selectedNiche = btn.dataset.itptNiche || "";
        render();
      });
    }
    if (themeBox) {
      themeBox.addEventListener("click", e => {
        const btn = e.target.closest("[data-itpt-theme]");
        if (!btn) return;
        selectedTheme = btn.dataset.itptTheme || "";
        render();
      });
    }
    if (qEl) qEl.addEventListener("input", render);
    if (clearEl) clearEl.addEventListener("click", () => {
      selectedGrade = "";
      selectedNiche = "";
      selectedTheme = "";
      if (qEl) qEl.value = "";
      render();
    });
    if (reloadEl) reloadEl.addEventListener("click", load);

    if (rowsEl) {
      rowsEl.addEventListener("click", e => {
        const upBtn = e.target.closest("[data-itpt-upload]");
        if (upBtn) {
          if (!OW.me || OW.me.role !== "owner") return;
          const slug = upBtn.dataset.itptUpload;
          const item = (D && D.items || []).find(x => x.slug === slug);
          if (!item || !item.upload_ready || !item.slug) return;
          if (OW.products && typeof OW.products.tptUpload === "function") {
            OW.products.tptUpload({ id: item.slug, title: item.title }, { onUpdate: () => load().catch(() => {}) });
          }
          return;
        }
        const btn = e.target.closest("[data-itpt-detail]");
        if (!btn) return;
        const slug = btn.dataset.itptDetail;
        if (slug && OW.products && typeof OW.products.openDetail === "function") {
          OW.products.openDetail(slug);
        }
      });

      rowsEl.addEventListener("change", e => {
        const sel = e.target.closest("select[data-itpt-st]");
        if (!sel) return;
        const slug = sel.dataset.itptSt;
        const nextStatus = sel.value;
        api("/api/products/" + encodeURIComponent(slug), "PUT", { status: nextStatus })
          .then(() => {
            if (toast) toast("Status saved", "ok");
            return load();
          })
          .catch(x => {
            if (toast) toast(x.message, "error");
            load().catch(() => {});
          });
      });
    }
  }

  function init() {
    if (!OW.me || OW.me.role !== "owner") return;
    if (!booted) {
      booted = true;
      wire();
    }
    return load();
  }

  OW.itptUpload = {
    init,
    load,
    filterItems,
    groupByNiche,
    computeGradeCounts,
    computeNicheCounts,
    computeThemeCounts,
  };
})();
