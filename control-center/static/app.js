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
      const err = new Error(data.error || "HTTP " + res.status);
      err.status = res.status;
      err.data = data;
      throw err;
    }
    return data;
  }

  const fmt = s => (s ? new Date(s).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "—");
  const shortDate = s => (s ? new Date(s).toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" }) : "—");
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
    el.setAttribute("role", kind === "error" ? "alert" : "status");
    el.innerHTML = `<span class="toast-dot" aria-hidden="true"></span><span class="toast-msg">${esc(message)}</span>`;
    box.appendChild(el);
    requestAnimationFrame(() => el.classList.add("in"));
    const kill = () => { el.classList.remove("in"); setTimeout(() => el.remove(), 180); };
    const timer = setTimeout(kill, kind === "error" ? 5600 : 2800);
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
  // One writer for the order form's autocomplete list, so it does not depend on
  // which panel happened to load first.
  function fillTermList(rows) {
    const dl = document.getElementById("tlist");
    if (!dl) return;
    const list = (rows || []).filter(r => r && !r.blocked);
    dl.innerHTML = list.map(r => `<option value="${esc(r.term)}"></option>`).join("");
    termsCache.list = list.length;
  }
  const api_data = { loadTerms, invalidateTerms: () => { termsCache.at = 0; }, fillTermList };

  /* ------------------------------------------------------------ panels */
  const TABS = ["discover", "terms", "orders", "products"];

  /* Who is signed in: shows the account block, unlocks the Admin tab for the
     owner, and forces a password change when the account still has a temp one. */
  async function whoami() {
    let me = null;
    try { me = await api("/api/auth/me"); } catch (e) { return; }
    OW.me = me;

    if (me.role === "owner") {
      if (!TABS.includes("settings")) TABS.push("settings");
      if (!TABS.includes("admin")) TABS.push("admin");
    }
    const tab = $("#tabadmin");
    if (tab) tab.hidden = me.role !== "owner";
    const stab = $("#tabsettings");
    if (stab) stab.hidden = me.role !== "owner";
    const pull = $("#tspull");                 // owner-only research tools
    if (pull) pull.hidden = me.role !== "owner";

    const acct = $("#acct");
    if (acct) acct.hidden = false;
    const mail = $("#acctEmail");
    if (mail) { mail.textContent = me.email; mail.title = me.email; }
    if (me.store_name) { const n = $(".brand-name"); if (n) n.textContent = me.store_name; }

    if (me.must_change_password) changePassword(true);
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
    const pw = $("#acctPw");
    if (pw) pw.addEventListener("click", () => changePassword(false));
    const out = $("#acctOut");
    if (out) out.addEventListener("click", async () => {
      try { await api("/api/auth/logout", "POST", {}); } catch (e) { /* already gone */ }
      location.replace("/login");
    });
  }
  function showPanel(name) {
    if (!TABS.includes(name)) name = "terms";
    $$(".tab").forEach(b => {
      const on = b.dataset.t === name;
      b.classList.toggle("on", on);
      b.setAttribute("aria-selected", on ? "true" : "false");
      b.tabIndex = on ? 0 : -1;
    });
    $$(".panel").forEach(p => p.classList.toggle("on", p.id === name));
    document.body.dataset.panel = name;
    store.set("ow.panel", name);
    // overlays belong to the tab that opened them
    const detail = document.getElementById("pdet");
    if (detail && !detail.hidden) { detail.hidden = true; document.body.classList.remove("det-open"); }
    const lightbox = document.getElementById("plb");
    if (lightbox && !lightbox.hidden) lightbox.hidden = true;
    const drawer = document.getElementById("exdrawer");
    if (drawer && !drawer.hidden) { drawer.hidden = true; document.body.classList.remove("ex-open"); }
    const panel = document.getElementById(name);
    if (panel) panel.scrollIntoView({ block: "start" });
    document.dispatchEvent(new CustomEvent("ow:panel", { detail: name }));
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
    ["terms", OW.terms],
    ["orders", OW.orders],
    ["products", OW.products],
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
    fmt, shortDate, dur, gradeClass, debounce, store, showPanel, imgFail, data: api_data,
    state: OW.state || { terms: null, orders: [], products: null, webhook: null, queue: null },
    GRADES: ["PreK", "K", "1st", "2nd"],
  });
  OW.toast = toast;

  document.addEventListener("DOMContentLoaded", boot);
})();
