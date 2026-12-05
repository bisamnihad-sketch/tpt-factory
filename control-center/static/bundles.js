"use strict";

/* Bundles: suggested bundle groups from the finished catalogue, custom bundles,
   and "Launch Bundle Order" (creates the order + starts the bundle build).
   Works against the live server only: /api/products + /api/orders — no new backend. */
(function () {
  const OW = window.OW;
  const { $, $$, esc, api, toast, gradeClass } = OW;

  const PRICE = 5.99;
  const SMALLABLE = /^(cover|thumb-[1-4])\.(png|jpe?g)$/;

  const SEASONS = [
    { id: "november-fall", name: "November & Thanksgiving", theme: "November / Fall",
      rx: /november|thanksgiving|\bfall\b|pumpkin|veterans|harvest|autumn/i },
    { id: "winter-christmas", name: "Winter & Christmas", theme: "Winter / Christmas",
      rx: /winter|christmas|gingerbread|december|snow|hanukkah/i },
    { id: "halloween", name: "Halloween", theme: "Halloween", rx: /halloween|october/i },
    { id: "spring", name: "Spring", theme: "Spring", rx: /spring|easter|april|plant|flower/i },
    { id: "summer", name: "Summer", theme: "Summer", rx: /summer|june|july|beach|ocean/i },
    { id: "back-to-school", name: "Back to School", theme: "Back to school", rx: /back to school|august|september|school rules|apple/i },
  ];
  const SUBJECTS = [
    { id: "ela", name: "ELA (Reading & Writing)", rx: /writing|reading|ela|phonics|comprehension|literacy|alphabet|letters|sight/i },
    { id: "math", name: "Math", rx: /math|counting|numbers|addition|subtraction|shapes/i },
  ];
  const GRADE_NAME = { "PreK": "PreK", "K": "Kindergarten", "1st": "1st Grade", "2nd": "2nd Grade" };
  const GRADE_SLUG = { "PreK": "prek", "K": "kindergarten", "1st": "1st", "2nd": "2nd" };

  let products = [];       // latest-version individual packets
  let bundles = [];        // products that are already bundles
  let suggestions = [];    // computed candidates
  let loaded = false;

  /* ------------------------------------------------------------ catalogue helpers */
  const isBundle = p => /bundle/i.test(p.id || "");
  const baseSlug = id => String(id || "").replace(/-v\d+$/i, "");
  const versionOf = id => { const m = /-v(\d+)$/i.exec(id || ""); return m ? +m[1] : 1; };

  function detectGrade(p) {
    const inList = (p.grades || []).find(g => GRADE_NAME[g] && !(g === "K" && /pre-?k|preschool/i.test(p.id)));
    if (inList && (p.grades || []).length === 1) return inList;
    const hay = (p.id || "") + " " + (p.title || "");
    if (/\bpre-?k\b|preschool/i.test(hay)) return "PreK";
    if (/kindergarten|kinder|(^|-)k(-|$)/i.test(hay)) return "K";
    if (/1st|first grade/i.test(hay)) return "1st";
    if (/2nd|second grade/i.test(hay)) return "2nd";
    return inList || "K";
  }

  function matches(p, rx) { return rx.test((p.id || "") + " " + (p.title || "")); }

  const purl = (p, f) => "/product/" + encodeURIComponent(p.id) + "/" + encodeURIComponent(f);
  const aurl = (p, name, size) => "/asset/" + encodeURIComponent(p.id) + "/" + name.split("/").map(encodeURIComponent).join("/") + (size ? "?s=" + size : "");
  const thumbUrl = p => p.thumb ? (SMALLABLE.test(p.thumb) ? aurl(p, p.thumb, 160) : purl(p, p.thumb)) : "";

  const money = n => "$" + (Math.round(n * 100) / 100).toFixed(2);
  const bundlePrice = n => Math.max(0.99, Math.round(n * PRICE * 0.75) - 0.01);
  const slugify = s => String(s || "").toLowerCase().replace(/[^a-z0-9-]+/g, "-").replace(/-{2,}/g, "-").replace(/^-|-$/g, "").slice(0, 120);

  /* ------------------------------------------------------------ grouping (mirrors tools/oakwonder/bundles.py) */
  function computeSuggestions() {
    suggestions = [];
    const gradeOf = p => detectGrade(p);

    for (const s of SEASONS) {
      for (const grade of Object.keys(GRADE_NAME)) {
        const group = products.filter(p => gradeOf(p) === grade && matches(p, s.rx));
        if (!group.length) continue;
        suggestions.push(candidate(group, {
          slug: `${s.id}-${GRADE_SLUG[grade]}-bundle`,
          title: `${s.name} ${GRADE_NAME[grade]} No Prep Bundle`,
          theme: s.theme, grades: [grade],
        }));
      }
    }
    for (const s of SUBJECTS) {
      for (const grade of Object.keys(GRADE_NAME)) {
        const group = products.filter(p => {
          if (gradeOf(p) !== grade) return false;
          const hay = ((p.id || "") + " " + (p.title || "")).toLowerCase();
          const hasMath = /\b(math|counting|numbers|addition|subtraction|shapes)\b/i.test(hay);
          const hasEla = /\b(writing|reading|ela|phonics|comprehension|literacy|alphabet|letters|sight)\b/i.test(hay);
          return s.id === "ela" ? (hasEla && !hasMath) : (hasMath && !hasEla);
        });
        if (!group.length) continue;
        suggestions.push(candidate(group, {
          slug: `${s.id}-${GRADE_SLUG[grade]}-bundle`,
          title: `${GRADE_NAME[grade]} ${s.name} No Prep Bundle`,
          theme: s.name, grades: [grade],
        }));
      }
    }
    for (const grade of Object.keys(GRADE_NAME)) {
      const group = products.filter(p => gradeOf(p) === grade);
      if (group.length < 3) continue;
      suggestions.push(candidate(group, {
        slug: `${GRADE_SLUG[grade]}-mega-bundle`,
        title: `${GRADE_NAME[grade]} Seasonal & Skill Mega Bundle`,
        theme: `${GRADE_NAME[grade]} complete`, grades: [grade],
      }));
    }
    suggestions.sort((a, b) => (b.ready - a.ready) || (b.group.length - a.group.length) || (b.totalPages - a.totalPages));
  }

  function candidate(group, meta) {
    const checked = new Set(group.map(p => p.id));
    const c = {
      ...meta, group, products: group, checked,
      metrics(group) {
        const n = group.length;
        const pages = group.reduce((t, p) => t + (p.pages || 0), 0);
        const acts = group.reduce((t, p) => t + (p.activities || p.pages || 0), 0);
        return { n, pages, acts, regular: Math.round(n * PRICE * 100) / 100, price: bundlePrice(n) };
      },
      selected() { return group.filter(p => c.checked.has(p.id)); },
    };
    const m = c.metrics(group);
    c.totalPages = m.pages;
    c.ready = m.n >= 2;
    if (m.n < 3) {
      const have = group.map(p => p.id).join(" ").toLowerCase();
      const word = meta.theme.split("/")[0].split("(")[0].trim().toLowerCase();
      const gSlug = GRADE_SLUG[meta.grades[0]];
      const miss = [];
      if (word.includes("ela")) {
        for (const sub of ["phonics", "sight words", "writing", "reading comprehension"]) {
          if (!have.includes(sub.split(" ")[0])) miss.push(`${sub} activities ${gSlug}`);
        }
      } else if (word.includes("math")) {
        for (const sub of ["counting", "addition", "number sense"]) {
          if (!have.includes(sub.split(" ")[0])) miss.push(`${sub} activities ${gSlug}`);
        }
      } else {
        if (!/math|counting|numbers/i.test(have)) miss.push(`${word} math activities ${gSlug}`);
        if (!/writing|reading|ela|literacy/i.test(have)) miss.push(`${word} writing activities ${gSlug}`);
      }
      c.missing = (miss.length ? miss : [`${word} centers ${gSlug}`]).slice(0, 2);
    }
    return c;
  }

  /* ------------------------------------------------------------ rendering */
  function prodRow(p, c) {
    const checked = c ? c.checked.has(p.id) : true;
    const qa = p.qa_passed === true ? `<span class="badge badge-ok">Passed</span>`
      : p.qa_passed === false ? `<span class="badge badge-danger">Failed</span>`
      : `<span class="badge badge-neutral">Not run</span>`;
    const tsrc = thumbUrl(p);
    return `<label class="bnd-prod">
      <input type="checkbox" data-bnd-prod="${esc(p.id)}" ${checked ? "checked" : ""}>
      ${tsrc ? `<img class="bnd-thumb" loading="lazy" alt="" src="${tsrc}" data-img>` : `<span class="bnd-thumb none"></span>`}
      <span class="bnd-prod-main">
        <span class="bnd-prod-title">${esc(p.title)}</span>
        <span class="bnd-prod-sub">${esc(p.id)} · ${p.pages ?? "?"} pages</span>
      </span>
      ${qa}
    </label>`;
  }

  function card(c, idx) {
    const m = c.metrics(c.group);
    const addable = products.filter(p => !c.group.some(x => x.id === p.id));
    const badge = c.ready && m.n >= 3
      ? `<span class="badge badge-ok">Ready to bundle</span>`
      : c.ready
        ? `<span class="badge badge-ok">Ready to bundle</span> <span class="badge badge-warn">${m.n} of 3 · add 1 more for depth</span>`
        : `<span class="badge badge-warn">Needs 1 more packet</span>`;
    const missing = c.ready ? "" : `
      <p class="bnd-hint">Only ${m.n} packet${m.n === 1 ? "" : "s"} in this group yet — build 1 more in Discover (e.g. <code>${esc((c.missing || []).join("</code>, <code>"))}</code>) or bundle the ${m.n} right now.</p>`;
    return `<article class="card bnd-card" data-ci="${idx}">
      <header class="bnd-head">
        <div class="bnd-badges">${badge}
          ${(c.grades || []).map(g => `<span class="gtag ${gradeClass(g)}">${esc(g)}</span>`).join(" ")}
          <span class="pill">${esc(c.theme)}</span>
        </div>
        <input class="field bnd-title" type="text" value="${esc(c.title)}" aria-label="Bundle title">
        <p class="bnd-slug mono">${esc(c.slug)}</p>
      </header>
      <div class="bnd-metrics">
        <span><b>${m.n}</b> packets</span><span>·</span>
        <span><b>${m.pages}</b> total pages</span><span>·</span>
        <span><b>${m.acts}</b> activities + keys</span>
        <span class="bnd-price"><s>${money(m.regular)}</s> <b class="bnd-now">${money(m.price)}</b> <em>Save 25%</em></span>
      </div>
      <div class="bnd-list">${c.group.map(p => prodRow(p, c)).join("")}</div>
      ${addable.length ? `<div class="bnd-add">
        <select class="field field-sm" data-bnd-add aria-label="Add another product from catalogue">
          <option value="">+ Add another product from catalogue…</option>
          ${addable.map(p => `<option value="${esc(p.id)}">${esc(p.title)}</option>`).join("")}
        </select>
      </div>` : ""}
      ${missing}
      <div class="bnd-actions">
        <button type="button" class="btn btn-primary" data-bnd-launch>Validate &amp; Launch Bundle Order</button>
      </div>
    </article>`;
  }

  function existingRow(p) {
    const tsrc = thumbUrl(p);
    return `<div class="prow bnd-existing" data-slug="${esc(p.id)}">
      <div class="pthumb-cell">${tsrc ? `<img class="pthumb" width="44" height="44" alt="" src="${tsrc}" data-img>` : `<div class="pthumb none">no image</div>`}</div>
      <div class="p-main">
        <div class="p-title">${esc(p.title)}</div>
        <div class="p-sub">products/${esc(p.id)} · ${p.pages ?? "?"} pages${(p.grades || []).length ? " · " + p.grades.join(", ") : ""}</div>
      </div>
      <div class="p-cell p-qa" data-label="QA">${p.qa_passed === true ? `<span class="badge badge-ok">Passed</span>` : `<span class="badge badge-neutral">Not run</span>`}</div>
      <div class="p-acts">
        <button type="button" class="btn btn-sm btn-secondary" data-bnd-pdf${p.pdf ? "" : " disabled"}>Open PDF</button>
        <button type="button" class="btn btn-sm btn-ghost" data-bnd-drive>Upload to Drive</button>
      </div>
    </div>`;
  }

  function render() {
    const grid = $("#bndSuggested");
    grid.innerHTML = suggestions.length
      ? suggestions.map((c, i) => card(c, i)).join("")
      : `<div class="empty"><strong>Nothing to bundle yet.</strong><span>Bundles appear here once at least one finished packet shares a grade and season or subject.</span></div>`;
    $("#bndCount").textContent = suggestions.length ? suggestions.length + " suggestion" + (suggestions.length === 1 ? "" : "s") : "";
    $("#bndExisting").innerHTML = bundles.length ? bundles.map(existingRow).join("")
      : `<div class="empty"><strong>No bundles in the catalogue yet.</strong><span>Launch a suggested or custom bundle above and it will appear here.</span></div>`;
    $("#bndExistingCount").textContent = bundles.length ? bundles.length + " bundle" + (bundles.length === 1 ? "" : "s") : "";
  }

  /* ------------------------------------------------------------ order launch */
  async function launch(slugs, title, grades) {
    if (!slugs || slugs.length < 2) { toast("Check at least 2 products for the bundle", "warn"); return; }
    const chosen = slugs.map(id => products.find(p => p.id === id) || bundles.find(p => p.id === id)).filter(Boolean);
    if (chosen.length < 2) { toast("Those products could not be found in the catalogue", "error"); return; }
    const base = baseSlug(title || "bundle").slice(0, 60);
    const grade0 = grades[0] || detectGrade(chosen[0]);
    const bundleSlug = slugify(`${base}-${GRADE_SLUG[grade0] || grade0}`) || slugify(`bundle-${Date.now()}`);
    const totalActivityPages = chosen.reduce((t, p) => t + (p.activities || p.pages || 0), 0);
    const price = bundlePrice(chosen.length);
    const bundle = {
      slug: bundleSlug,
      products: chosen.map(p => p.id),
      title,
      grade: grade0,
      price,
    };
    const notes = `Bundle of ${chosen.length} packets: ${chosen.map(p => p.id).join(", ")}`;
    let order;
    try {
      order = await api("/api/orders", "POST", { term: title, grades, pages: totalActivityPages, notes, bundle });
    } catch (x) { toast(x.message, "error"); return; }
    toast("Bundle order #" + order.id + " created", "ok");
    const go = await OW.confirm({
      title: "Start the bundle build now?",
      body: `The studio will assemble <b>${esc(title)}</b> from ${chosen.length} packets into <code>products/${esc(bundleSlug)}/</code> — no new art, done in about a minute.`,
      ok: "Start build",
    });
    if (go) {
      try {
        const r = await api("/api/orders/" + order.id + "/hermes", "POST", {});
        toast(r.ok ? "Bundle build started" : "Could not start: " + r.error, r.ok ? "ok" : "error");
      } catch (x) { toast(x.message, "error"); }
    }
    OW.showPanel("orders");
    if (OW.orders && OW.orders.load) OW.orders.load().catch(() => {});
  }

  function launchFromCard(cardEl) {
    const c = suggestions[+cardEl.dataset.ci];
    if (!c) return;
    const checked = $$(".bnd-prod input:checked", cardEl).map(i => i.dataset.bndProd);
    const title = $(".bnd-title", cardEl).value.trim() || c.title;
    if (checked.length < 2) { toast("Check at least 2 products for the bundle", "warn"); return; }
    launch(checked, title, c.grades);
  }

  /* ------------------------------------------------------------ custom bundle modal */
  async function customModal() {
    if (products.length < 2) { toast("You need at least 2 finished products to bundle", "warn"); return; }
    const value = await OW.modal({
      title: "Custom bundle",
      wide: true,
      body: `<div class="frm">
        <label class="label" for="cbTitle">Bundle title</label>
        <input id="cbTitle" class="field" type="text" placeholder="e.g. November Kindergarten Mega Bundle">
        <p class="hint">Pick 2 or more packets. Price is 25% off the sum of $${PRICE.toFixed(2)} packets, ending in .99.</p>
        <div class="bnd-list bnd-modal-list">${products.map(p => prodRow(p)).join("")}</div>
      </div>`,
      actions: [{ label: "Launch Bundle Order", value: "ok", variant: "primary" }, { label: "Cancel", value: "" }],
    });
    if (value !== "ok") return;
    const body = $("#modalbody");
    const title = ($("#cbTitle") || {}).value || "";
    const checked = $$(".bnd-prod input:checked", body).map(i => i.dataset.bndProd);
    if (checked.length < 2) { toast("Check at least 2 products for the bundle", "warn"); return; }
    launch(checked, title.trim(), []);
  }

  /* ------------------------------------------------------------ loading */
  async function load() {
    const data = await api("/api/products");
    OW.state.products = data;
    const all = (data.products || []).slice();
    // latest version per base slug, bundles separated
    const latest = new Map();
    for (const p of all) {
      if (isBundle(p)) continue;
      if (!p.pdf) continue; // empty/in-progress folders (e.g. products/missing-lst) cannot go into a bundle
      const base = baseSlug(p.id);
      const cur = latest.get(base);
      if (!cur || versionOf(p.id) >= versionOf(cur.id)) latest.set(base, p);
    }
    products = [...latest.values()].sort((a, b) => (a.title || "").localeCompare(b.title || ""));
    bundles = all.filter(isBundle);
    computeSuggestions();
    render();
  }

  /* ------------------------------------------------------------ init */
  function init() {
    $("#bndRefresh").addEventListener("click", () => load().then(() => toast("Bundles refreshed", "ok")).catch(x => toast(x.message, "error")));
    $("#bndCustomBtn").addEventListener("click", customModal);

    $("#bndSuggested").addEventListener("change", e => {
      const addSel = e.target.closest("[data-bnd-add]");
      if (addSel && addSel.value) {
        const cardEl = addSel.closest(".bnd-card");
        const c = suggestions[+cardEl.dataset.ci];
        const p = products.find(x => x.id === addSel.value);
        if (c && p && !c.checked.has(p.id)) {
          c.group.push(p); c.checked.add(p.id);
          const m = c.metrics(c.group);
          c.totalPages = m.pages;
          c.ready = m.n >= 2;
          render();
          toast(p.title + " added to " + c.title, "ok");
        }
        return;
      }
      const cb = e.target.closest("[data-bnd-prod]");
      if (cb) {
        const cardEl = cb.closest(".bnd-card");
        if (cardEl) {
          const c = suggestions[+cardEl.dataset.ci];
          if (c) { if (cb.checked) c.checked.add(cb.dataset.bndProd); else c.checked.delete(cb.dataset.bndProd); }
        }
      }
    });

    $("#bndSuggested").addEventListener("click", e => {
      const btn = e.target.closest("[data-bnd-launch]");
      if (btn) launchFromCard(btn.closest(".bnd-card"));
    });

    $("#bndExisting").addEventListener("click", async e => {
      const pdfBtn = e.target.closest("[data-bnd-pdf]");
      if (pdfBtn && !pdfBtn.disabled) {
        const p = bundles.find(x => x.id === pdfBtn.closest(".bnd-existing").dataset.slug);
        if (p && p.pdf) window.open(purl(p, p.pdf), "_blank", "noopener");
        return;
      }
      const driveBtn = e.target.closest("[data-bnd-drive]");
      if (driveBtn) {
        const slug = driveBtn.closest(".bnd-existing").dataset.slug;
        driveBtn.disabled = true;
        try {
          const r = await api("/api/products/" + slug + "/drive", "POST", {});
          toast(r.already ? "Already in Drive" : "Uploaded to Drive", "ok");
        } catch (x) { toast(x.message, "error"); }
        driveBtn.disabled = false;
      }
    });

    return load().then(() => { loaded = true; });
  }

  OW.bundles = {
    init, load,
    get loaded() { return loaded; },
    suggestions: () => suggestions,
  };
})();
