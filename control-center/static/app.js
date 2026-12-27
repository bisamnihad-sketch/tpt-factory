"use strict";

/* Oak & Wonder Studio · Control Center
   Core: helpers, navigation, toasts, modal dialogs, boot. */
(function () {
  const OW = (window.OW = window.OW || {});

  /* ------------------------------------------------------------ helpers */
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  async function api(path, method = "GET", body) {
    const opts = { method, headers: {} };
    if (method !== "GET" || body) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body || {});
    }
    const res = await fetch(path, opts);
    const text = await res.text();
    let data;
    try { data = text ? JSON.parse(text) : {}; } catch (e) { data = { raw: text }; }
    if (!res.ok) {
      if (res.status === 401 && path !== "/api/auth/login" && !location.pathname.startsWith("/login")) {
        location.replace("/login?next=" + encodeURIComponent(location.pathname + location.search));
      }
      const err = new Error(plain(data.error) || "HTTP " + res.status);
      err.status = res.status;
      err.data = data;
      throw err;
    }
    return data;
  }

  const STATUS_LABELS = { "Building (Hermes)": "Building", "Hermes done": "Build done", "Hermes failed": "Build failed", "Hermes stopped": "Build stopped" };
  const statusLabel = s => STATUS_LABELS[s] || s || "—";
  const BUILDER_LABELS = { Hermes: "Studio build", other: "Manual" };
  const builderLabel = s => BUILDER_LABELS[s] || s || "—";
  // Older build records and a few server messages still name the internal build worker. Show plain wording.
  const plain = t => String(t ?? "").replace(/\b(the )?Hermes( agent)?\b/gi, (m, the, ag, off) => off === 0 ? "The studio build" : "the studio build");
  // Minutes from the server (e.g. 654.1) as "10h 54m"; start-to-finish clock time, so waiting and restarts count.
  const minLabel = m => {
    if (m == null || isNaN(m)) return "—";
    const t = Math.round(m);
    return t >= 60 ? Math.floor(t / 60) + "h " + (t % 60) + "m" : (m < 1 ? "<1m" : t + "m");
  };
  const parseDate = s => { if (!s) return null; const d = new Date(s); return isNaN(d.getTime()) ? null : d; };
  const fmt = s => { const d = parseDate(s); return d ? d.toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "—"; };
  const shortDate = s => { const d = parseDate(s); return d ? d.toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" }) : "—"; };
  function dur(s) {
    if (s == null) return "";
    s = Math.max(0, s | 0);
    const h = (s / 3600) | 0, m = ((s % 3600) / 60) | 0;
    return (h ? h + "h " : "") + m + "m " + (s % 60) + "s";
  }
  const gradeClass = g => "g-" + (String(g || "").toLowerCase().replace(/[^a-z0-9]+/g, "") || "none");
  const debounce = (fn, ms = 160) => {
    let t = null;
    return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
  };
  const store = {
    get(key, fallback) { try { const v = localStorage.getItem(key); return v == null ? fallback : JSON.parse(v); } catch (e) { return fallback; } },
    set(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* private mode */ } },
  };

  /* ------------------------------------------------------------ toasts */
  function toast(message, kind = "info") {
    const box = $("#toasts");
    if (!box) return;
    const el = document.createElement("div");
    el.className = "toast toast-" + kind;
    el.setAttribute("role", kind === "error" || kind === "warn" ? "alert" : "status");
    el.innerHTML = `<span class="toast-dot" aria-hidden="true"></span><span class="toast-msg">${esc(plain(message))}</span>`;
    box.appendChild(el);
    requestAnimationFrame(() => el.classList.add("in"));
    const kill = () => { el.classList.remove("in"); setTimeout(() => el.remove(), 180); };
    const timer = setTimeout(kill, kind === "error" || kind === "warn" ? 5600 : 2800);
    el.addEventListener("click", () => { clearTimeout(timer); kill(); });
    while (box.children.length > 4) box.firstElementChild.remove();
  }

  /* ------------------------------------------------------------ clipboard */
  function copy(text) {
    const done = () => toast("Copied to clipboard", "ok");
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(done).catch(() => legacyCopy(text, done));
    } else legacyCopy(text, done);
  }
  function legacyCopy(text, done) {
    const a = document.createElement("textarea");
    a.value = text;
    a.setAttribute("readonly", "");
    a.style.position = "fixed";
    a.style.opacity = "0";
    document.body.appendChild(a);
    a.select();
    let ok = false;
    try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
    a.remove();
    if (ok) done(); else toast("Could not copy — select the text manually", "error");
  }

  /* ------------------------------------------------------------ modal */
  let modalOpen = false;
  function modal(opts) {
    const dlg = $("#modal");
    const title = opts.title || "";
    const actions = (opts.actions && opts.actions.length) ? opts.actions : [{ label: "Close", value: "" }];
    const dismissable = opts.dismissable !== false;
    const onPick = opts.onPick || null;

    return new Promise(resolve => {
      if (!dlg) return resolve(null);
      if (modalOpen && dlg.open) dlg.close();

      $("#modaltitle").textContent = title;
      const body = $("#modalbody");
      body.innerHTML = opts.body || "";
      body.className = "modal-body" + (opts.wide ? " modal-wide" : "");
      const foot = $("#modalfoot");
      foot.innerHTML = actions.map((a, i) => {
        const variant = a.variant || "default";
        return `<button type="button" class="btn ${btnClass(variant)}" data-mval="${esc(a.value ?? a.label)}"${i === 0 ? " data-modal-default" : ""}>${esc(a.label)}</button>`;
      }).join("");

      let settled = false;
      const finish = value => {
        if (settled) return;
        settled = true;
        cleanup();
        if (dlg.open) dlg.close();
        modalOpen = false;
        resolve(value);
      };
      const onFoot = e => {
        const btn = e.target.closest("[data-mval]");
        if (!btn) return;
        const value = btn.dataset.mval;
        if (onPick && onPick(value, body) === false) return;
        finish(value);
      };
      const onCloseBtn = e => {
        if (!e.target.closest("[data-modal-close]")) return;
        if (!dismissable) return;
        finish(null);
      };
      const onCancel = e => {
        if (!dismissable) { e.preventDefault(); return; }
        finish(null);
      };
      const onBackdrop = e => {
        if (e.target !== dlg || !dismissable) return;
        finish(null);
      };
      function cleanup() {
        foot.removeEventListener("click", onFoot);
        dlg.removeEventListener("click", onCloseBtn);
        dlg.removeEventListener("cancel", onCancel);
        dlg.removeEventListener("click", onBackdrop);
      }
      foot.addEventListener("click", onFoot);
      dlg.addEventListener("click", onCloseBtn);
      dlg.addEventListener("cancel", onCancel);
      dlg.addEventListener("click", onBackdrop);

      modalOpen = true;
      dlg.showModal();
      if (typeof opts.onMount === "function") opts.onMount(body);
      const first = (opts.autofocus && $(opts.autofocus, body)) || $("[data-modal-default]", foot) || $(".modal-body input, .modal-body select, .modal-body textarea", dlg);
      if (first && first.focus) setTimeout(() => { try { first.focus(); } catch (e) { /* noop */ } }, 30);
    });
  }

  async function confirmOpts(opts) {
    const okVariant = opts.danger ? "danger" : "primary";
    const value = await modal({
      title: opts.title,
      body: opts.body ? `<p>${opts.body}</p>` : "",
      actions: [
        { label: opts.ok || "Continue", value: "ok", variant: okVariant },
        { label: opts.cancel || "Cancel", value: "" },
      ],
    });
    return value === "ok";
  }

  function btnClass(variant) {
    if (variant === "default" || !variant) return "";
    return "btn-" + variant;
  }

  /* ------------------------------------------------------------ data
     One in-flight /api/terms request shared by Discover and Search terms: the
     payload is ~335 KB, so a second copy on every load is pure waste. */
  const termsCache = { at: 0, promise: null, data: null };
  function loadTerms(force) {
    const fresh = termsCache.data && Date.now() - termsCache.at < 60000;
    if (fresh && !force) return Promise.resolve(termsCache.data);
    if (termsCache.promise && !force) return termsCache.promise;
    termsCache.promise = api("/api/terms").then(d => {
      termsCache.data = d; termsCache.at = Date.now(); termsCache.promise = null;
      OW.state.terms = d;
      return d;
    }).catch(e => { termsCache.promise = null; throw e; });
    return termsCache.promise;
  }
  const api_data = { loadTerms, invalidateTerms: () => { termsCache.at = 0; } };

  /* ------------------------------------------------------------ panels */
  const TABS = ["discover", "orders", "products"];

  /* Who is signed in: shows the account block, unlocks the Admin tab for the
     owner, and forces a password change when the account still has a temp one. */
  async function whoami() {
    let me = null;
    try { me = await api("/api/auth/me"); } catch (e) { return; }
    OW.me = me;

    if (me.role === "owner") {
      if (!TABS.includes("bundles")) TABS.push("bundles");
      if (!TABS.includes("admin")) TABS.push("admin");
      if (!TABS.includes("catalog")) TABS.push("catalog");
    }
    const btab = $("#tabbundles");
    if (btab) btab.hidden = me.role !== "owner";
    const tab = $("#tabadmin");
    if (tab) tab.hidden = me.role !== "owner";
    const ctab = $("#tabcatalog");
    if (ctab) ctab.hidden = me.role !== "owner";
    const stab = $("#tabsettings");
    if (stab) stab.hidden = true;
    const rsep = $("#railAdminSep");
    if (rsep) rsep.hidden = me.role !== "owner";
    const pull = $("#tspull");                 // owner-only research tools
    if (pull) pull.hidden = me.role !== "owner";

    const acct = $("#acct");
    if (acct) acct.hidden = false;
    const mail = $("#acctEmail");
    if (mail) { mail.textContent = me.email; mail.title = me.email; }
    if (me.store_name) { const n = $(".brand-name"); if (n) n.textContent = me.store_name; }
    renderQuota(me);

    if (me.must_change_password) changePassword(true);
  }

  function renderQuota(me) {
    const el = $("#useToday");
    if (!el || !me) return;
    const q = me.quota || {};
    if (me.role === "owner" && (q.daily_limit ?? -1) < 0) {
      el.textContent = `${q.plan_label || "Studio Owner"} · Unlimited`;
      el.title = "Owner account (unlimited builds)";
      el.hidden = false;
      return;
    }
    const dCap = (q.daily_limit ?? me.daily_limit ?? 2);
    const dStr = dCap < 0 ? "∞" : `${q.used_today ?? me.products_today ?? 0}/${dCap}`;
    const mLim = q.monthly_limit ?? me.monthly_limit ?? -1;
    const mStr = mLim >= 0 ? ` · ${q.used_month ?? 0}/${mLim} mo` : "";
    const cr = q.bonus_credits ?? me.bonus_credits ?? 0;
    const crStr = cr > 0 ? ` · +${cr} cr` : "";
    el.textContent = `${q.plan_label || "Custom"} · ${dStr} today${mStr}${crStr}`;
    el.title = q.reset_at ? ("Daily reset: " + new Date(q.reset_at).toLocaleString()) : "";
    el.hidden = false;
  }

  async function refreshQuota() {
    try {
      const me = await api("/api/auth/me");
      OW.me = me;
      renderQuota(me);
    } catch (e) { /* keep existing header */ }
  }

  async function openAccountModal() {
    let me = OW.me || {};
    let builds = [];
    try {
      const [m, b] = await Promise.all([
        api("/api/auth/me"),
        api("/api/account/builds").catch(() => ({ builds: [] })),
      ]);
      me = m; OW.me = m; renderQuota(m);
      builds = b.builds || [];
    } catch (e) {
      toast(e.message || "Could not load account details.", "error");
      return;
    }
    const q = me.quota || {};
    const dLim = q.daily_limit < 0 ? "Unlimited" : `${q.used_today || 0} / ${q.daily_limit}`;
    const mLim = q.monthly_limit < 0 ? "Unlimited" : `${q.used_month || 0} / ${q.monthly_limit}`;
    const rowsHtml = builds.length
      ? `<table class="adm acct-builds"><thead><tr><th>Term</th><th>Grade</th><th>Status</th><th class="r">Time</th><th class="r">Imgs</th></tr></thead><tbody>`
        + builds.slice(0, 15).map(b => `<tr>
            <td>${esc(b.term || b.id)}${b.error ? `<div class="muted small">${esc(b.error.slice(0, 90))}</div>` : ""}</td>
            <td class="mono small">${esc((b.grades || []).join(", ") || "—")}</td>
            <td><span class="pill">${esc(b.status || "—")}</span></td>
            <td class="r mono small"${b.duration_min != null ? ` title="Start to finish, including any time spent waiting or restarted (${esc(b.duration_min)} min)"` : ""}>${esc(minLabel(b.duration_min))}</td>
            <td class="r mono small">${b.images != null ? esc(b.images) : "—"}</td>
          </tr>`).join("")
        + `</tbody></table>`
      : '<p class="muted small">No builds yet.</p>';
    await modal({
      title: "Account & Usage",
      wide: true,
      body: `
        <div class="cat-kpis" style="margin-bottom:14px">
          <div class="cat-kpi"><span class="cat-kpi-n">${esc(q.plan_label || "Custom")}</span><span class="cat-kpi-l">Plan</span></div>
          <div class="cat-kpi"><span class="cat-kpi-n">${esc(dLim)}</span><span class="cat-kpi-l">Used today</span></div>
          <div class="cat-kpi"><span class="cat-kpi-n">${esc(mLim)}</span><span class="cat-kpi-l">Used this month</span></div>
          <div class="cat-kpi"><span class="cat-kpi-n">${esc(q.bonus_credits || 0)}</span><span class="cat-kpi-l">Bonus credits</span></div>
        </div>
        <p class="small muted" style="margin-bottom:10px">
          Store: <b>${esc(me.store_name || "—")}</b> · Drive folder: <b>${esc(me.drive_folder_name || me.store_name || "—")}</b>${me.drive_email ? ` · shared with ${esc(me.drive_email)}` : " · not shared with a Gmail address"}
          ${q.reset_at ? " · Daily reset " + esc(new Date(q.reset_at).toLocaleString()) : ""}
        </p>
        <h3 class="subhead" style="margin:10px 0 6px">Recent builds</h3>
        <div class="tscroll" style="max-height:42vh;overflow:auto">${rowsHtml}</div>`,
      actions: [{ label: "Close", value: "" }],
    });
  }

  function changePassword(forced) {
    return modal({
      title: forced ? "Choose your password" : "Change password",
      body: `<div class="frm">
        <p class="hint" style="margin-top:0">${forced
          ? "Your account still has the temporary password the owner set. Pick your own before continuing."
          : "At least 10 characters."}</p>
        <label class="label" for="mpw-cur">Current password</label>
        <input id="mpw-cur" class="field" type="password" autocomplete="current-password">
        <label class="label" for="mpw-new">New password</label>
        <input id="mpw-new" class="field" type="password" autocomplete="new-password">
        <label class="label" for="mpw-new2">New password again</label>
        <input id="mpw-new2" class="field" type="password" autocomplete="new-password">
      </div>`,
      actions: [{ label: "Save password", value: "ok", variant: "primary" }],
      dismissable: !forced,
    }).then(async v => {
      if (v !== "ok") return;
      const cur = ($("#mpw-cur") || {}).value || "";
      const a = ($("#mpw-new") || {}).value || "";
      const b = ($("#mpw-new2") || {}).value || "";
      if (a !== b) { toast("The two new passwords do not match.", "error"); return changePassword(forced); }
      try {
        await api("/api/auth/password", "POST", { current: cur, new: a });
        toast("Password saved.", "ok");
        if (OW.me) OW.me.must_change_password = false;
        // every request made before this point was refused with 403, so the
        // panels are still empty: boot again now that the account is unlocked
        if (forced) setTimeout(() => location.reload(), 500);
      } catch (e) {
        toast(e.message, "error");
        if (forced) return changePassword(true);
      }
    });
  }

  function wireAccount() {
    const info = $("#acctInfo");
    if (info) info.addEventListener("click", openAccountModal);
    const pw = $("#acctPw");
    if (pw) pw.addEventListener("click", () => changePassword(false));
    const out = $("#acctOut");
    if (out) out.addEventListener("click", async () => {
      try { await api("/api/auth/logout", "POST", {}); } catch (e) { /* already gone */ }
      location.replace("/login");
    });
  }
  function setRailOpen(open) {
    const rail = $("#rail");
    const scrim = $("#railScrim");
    const btn = $("#mobileMenuBtn");
    if (!rail) return;
    rail.classList.toggle("is-open", open);
    if (scrim) scrim.hidden = !open;
    if (btn) btn.setAttribute("aria-expanded", open ? "true" : "false");
    document.body.classList.toggle("rail-open", open);
    if (!open && btn && rail.contains(document.activeElement)) btn.focus();
  }

  function showPanel(name) {
    if (!TABS.includes(name)) name = "discover";
    setRailOpen(false);
    $$(".tab").forEach(b => {
      const on = b.dataset.t === name;
      b.classList.toggle("on", on);
      b.setAttribute("aria-selected", on ? "true" : "false");
      b.tabIndex = on ? 0 : -1;
    });
    $$(".panel").forEach(p => p.classList.toggle("on", p.id === name));
    document.body.dataset.panel = name;
    const TOPBAR_META = {
      discover: ["Workspace", "Discover"],
      orders: ["Workspace", "Orders & Live Builds"],
      products: ["Workspace", "Products"],
      bundles: ["Workspace", "Bundle Organizer"],
      settings: ["Admin & Brand", "Brand Studio"],
      admin: ["Admin & Brand", "Users & Operations"],
      catalog: ["Admin & Brand", "Catalogue"],
    };
    const tbMeta = TOPBAR_META[name] || ["Workspace", name];
    const tbK = $("#topbarKicker"), tbT = $("#topbarTitle");
    if (tbK) tbK.textContent = tbMeta[0];
    if (tbT) tbT.textContent = tbMeta[1];
    store.set("ow.panel", name);
    // overlays belong to the tab that opened them
    const detail = document.getElementById("pdet");
    if (detail && !detail.hidden) { detail.hidden = true; document.body.classList.remove("det-open"); }
    const lightbox = document.getElementById("plb");
    if (lightbox && !lightbox.hidden) lightbox.hidden = true;
    const drawer = document.getElementById("exdrawer");
    if (drawer && !drawer.hidden) { drawer.hidden = true; document.body.classList.remove("ex-open"); }
    // Tab switches start at the top of the page; no offset nudge on desktop.
    if (window.scrollY > 0) window.scrollTo({ top: 0 });
    if (name === "orders" || name === "products") refreshQuota();
    document.dispatchEvent(new CustomEvent("ow:panel", { detail: name }));
  }

  /* ------------------------------------------------------------ responsive tables */
  // Tables marked .reflow become stacked cards on narrow screens (CSS). The cell
  // labels come from the header row so every renderer gets them for free.
  function labelRows(table) {
    const heads = $$("thead th", table).map(th => th.textContent.trim());
    $$("tbody > tr", table).forEach(tr => {
      const cells = Array.from(tr.children);
      if (cells.length !== heads.length) { tr.classList.add("reflow-span"); return; }
      tr.classList.remove("reflow-span");
      cells.forEach((td, i) => { if (heads[i] && td.getAttribute("data-label") !== heads[i]) td.setAttribute("data-label", heads[i]); });
    });
  }
  function wireReflowTables() {
    $$("table.reflow").forEach(t => {
      const body = t.tBodies[0];
      if (!body) return;
      labelRows(t);
      new MutationObserver(() => labelRows(t)).observe(body, { childList: true });
    });
  }

  /* ------------------------------------------------------------ broken images */
  function imgFail(img) {
    img.style.visibility = "hidden";
    const holder = img.closest(".thumb, .mtile, .pg, .pthumb-cell");
    if (holder) holder.classList.add("noimg");
  }

  /* ------------------------------------------------------------ boot */
  async function boot() {
    $$(".tab").forEach(b => { b.addEventListener("click", () => showPanel(b.dataset.t)); });
    // WAI-ARIA tabs: arrow keys / Home / End move between visible sections.
    const tablist = $(".rail-nav");
    if (tablist) tablist.addEventListener("keydown", e => {
      const keys = ["ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight", "Home", "End"];
      if (!keys.includes(e.key)) return;
      const tabs = $$(".tab", tablist).filter(t => !t.hidden);
      const i = tabs.indexOf(document.activeElement);
      if (i < 0) return;
      e.preventDefault();
      let n = i;
      if (e.key === "Home") n = 0;
      else if (e.key === "End") n = tabs.length - 1;
      else n = (i + (e.key === "ArrowDown" || e.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
      tabs[n].focus();
      showPanel(tabs[n].dataset.t);
    });
    document.addEventListener("keydown", e => {
      if (e.key === "Escape" && document.body.classList.contains("rail-open")) setRailOpen(false);
    });
    const appShell = $("#appShell");
    const cbtn = $("#railCollapseBtn");
    if (appShell && store.get("ow.railCollapsed", false)) appShell.classList.add("rail-collapsed");
    if (cbtn && appShell) {
      cbtn.addEventListener("click", () => {
        const on = appShell.classList.toggle("rail-collapsed");
        store.set("ow.railCollapsed", on);
        cbtn.setAttribute("aria-pressed", on ? "true" : "false");
      });
    }
    const rNew = $("#railNewOrder");
    if (rNew) {
      rNew.addEventListener("click", () => {
        showPanel("orders");
        setTimeout(() => {
          const card = $("#orderFormCard");
          const tog = $("#toggleOrderForm");
          if (card && card.hidden && tog) tog.click();
        }, 40);
      });
    }
    const mbtn = $("#mobileMenuBtn");
    const mscrim = $("#railScrim");
    if (mbtn) mbtn.addEventListener("click", () => setRailOpen(!($("#rail") && $("#rail").classList.contains("is-open"))));
    if (mscrim) mscrim.addEventListener("click", () => setRailOpen(false));
    wireReflowTables();
    wireAccount();
    await whoami();
    document.dispatchEvent(new CustomEvent("ow:me", { detail: OW.me || null }));

    let start = store.get("ow.panel", "discover");
    const hash = (location.hash || "").replace("#", "");
    if (TABS.includes(hash)) start = hash;
    if (!TABS.includes(start)) start = "discover";
    showPanel(start);

    // Panels boot the first time they are opened: one screen of work per view
    // instead of six, and the DOM stays small.
    const missing = PANEL_MODULES().filter(([, m]) => !m || typeof m.init !== "function");
    if (missing.length) toast("A UI module failed to load: " + missing.map(([n]) => n).join(", "), "error");
    initPanel(start);
    document.addEventListener("ow:panel", e => initPanel(e.detail));
  }
  const PANEL_MODULES = () => [
    ["discover", OW.discover],
    ["orders", OW.orders],
    ["products", OW.products],
    ["bundles", OW.bundles],
    ["catalog", OW.catalog],
  ];
  const started = new Set();
  function initPanel(name) {
    if (started.has(name)) return;
    const entry = PANEL_MODULES().find(([n]) => n === name);
    const m = entry && entry[1];
    if (!m || typeof m.init !== "function") return;
    started.add(name);
    try {
      const out = m.init();
      if (out && typeof out.catch === "function") out.catch(x => toast(cap(name) + " failed to load: " + x.message, "error"));
    } catch (x) {
      toast(cap(name) + " failed to load: " + x.message, "error");
    }
  }
  const cap = s => s.charAt(0).toUpperCase() + s.slice(1);

  /* ------------------------------------------------------------ export */
  Object.assign(OW, {
    $, $$, esc, api, toast, copy, modal, confirm: confirmOpts, btnClass,
    fmt, shortDate, statusLabel, plain, minLabel, builderLabel, dur, gradeClass, debounce, store, showPanel, imgFail, data: api_data,
    refreshQuota, openAccountModal,
    state: OW.state || { terms: null, orders: [], products: null, webhook: null, queue: null },
    GRADES: ["PreK", "K", "1st", "2nd"],
  });
  OW.toast = toast;

  document.addEventListener("DOMContentLoaded", boot);
})();
