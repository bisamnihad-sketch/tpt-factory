/* Admin panel (owner only): create, edit, reset, disable, delete users.
   The server enforces the owner role on every call — this file is convenience. */
(function () {
  const OW = (window.OW = window.OW || {});
  const $ = s => document.querySelector(s);
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  let USERS = [];
  let TEMPLATES = [];
  let BRAND_TEMPLATES = [];
  let PLANS = [];
  let SETTINGS = {};
  let BUILDS = [];
  let BUILD_FILTER = "active";
  let RESET = "";

  function toast(msg, kind) {
    if (OW.toast) OW.toast(msg, kind || "ok");
    else console.log("[admin]", msg);
  }

  async function api(path, method = "GET", body) {
    const r = await fetch(path, {
      method,
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
      credentials: "same-origin",
    });
    let data = {};
    try { data = await r.json(); } catch (_) {}
    if (!r.ok) throw new Error(data.error || ("HTTP " + r.status));
    return data;
  }

  function modal(title, bodyHTML, footHTML) {
    const d = $("#modal");
    d.classList.remove("modal-wide");
    $("#modaltitle").textContent = title;
    $("#modalbody").innerHTML = bodyHTML;
    $("#modalfoot").innerHTML = footHTML || "";
    if (!d.open) d.showModal();
    return d;
  }
  function closeModal() {
    const d = $("#modal");
    if (d) d.classList.remove("modal-wide");
    if (d && d.open) d.close();
  }

  const pill = u => {
    if (u.deleted_at) return '<span class="pill pill-off">deleted</span>';
    if (u.status !== "active") return '<span class="pill pill-off">disabled</span>';
    if (u.role === "owner") return '<span class="pill pill-owner">owner</span>';
    return '<span class="pill pill-on">active</span>';
  };

  function when(ts) {
    if (!ts) return "—";
    const d = new Date(ts);
    return isNaN(d.getTime()) ? "—" : d.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
  }

  function formatQuota(used, lim, extra) {
    const cap = lim < 0 ? "∞" : String(lim);
    return `${used} / ${cap}${extra || ""}`;
  }

  function renderHealth(h, settings) {
    if (!h) return;
    const set = (id, v, warn) => {
      const el = $(id);
      if (!el) return;
      el.textContent = v;
      el.classList.toggle("bad", Boolean(warn));
    };
    const conc = (settings && (settings.max_concurrent ?? settings.max_concurrent_builds)) || 2;
    set("#ahQueue", `${h.running_builds ?? 0}/${conc} · ${h.queued_builds ?? 0} q`);
    set("#ahUsers", String(h.active_users ?? "—"));
    set("#ahDisk", h.disk_free_gb != null ? `${h.disk_free_gb} GB (${h.disk_used_pct}%)` : "—", (h.disk_used_pct || 0) >= 85);
    set("#ahRam", h.mem_avail_mb != null ? `${Math.round(h.mem_avail_mb)} MB` : "—", (h.mem_avail_mb || 9999) < 700);
    set("#ahBackup", h.latest_backup ? h.latest_backup.replace("app-", "").replace(".db", "") : "none", !h.latest_backup);

    const subEl = $("#admSubsystems");
    if (subEl && h.checks) {
      const ch = h.checks;
      const tone = s => (s === "critical" ? "badge-danger" : s === "warn" ? "badge-warn" : "badge-ok");
      const pills = [];
      if (ch.drive) pills.push(`<span class="badge ${tone(ch.drive.status)}" title="${esc(ch.drive.latest_error || "")}">Drive: ${esc(ch.drive.status)}${ch.drive.failed_24h ? ` (${ch.drive.failed_24h} fail)` : ""}</span>`);
      if (ch.pinterest && ch.pinterest.configured) pills.push(`<span class="badge ${tone(ch.pinterest.status)}">Pinterest: ${esc(ch.pinterest.status)} (${ch.pinterest.pending ?? 0} pending)</span>`);
      if (ch.upload_browser) pills.push(`<span class="badge ${tone(ch.upload_browser.status)}">TpT Browser: ${ch.upload_browser.cdp_port || 9666} ${ch.upload_browser.cdp_ok ? "OK" : "DOWN"}${ch.upload_browser.queued ? ` · ${ch.upload_browser.queued} q` : ""}</span>`);
      if (ch.builds) pills.push(`<span class="badge ${tone(ch.builds.status)}">Builds: ${(ch.builds.stuck || []).length ? `${ch.builds.stuck.length} stuck` : "healthy"}</span>`);
      if (ch.backlog) pills.push(`<span class="badge badge-neutral">Backlog: ${ch.backlog.live ?? 0} live · ${ch.backlog.drafts ?? 0} draft · ${ch.backlog.ready_to_upload ?? 0} ready</span>`);
      subEl.innerHTML = pills.join("");
    }
    const alEl = $("#admAlerts");
    if (alEl) {
      const als = h.alerts || [];
      if (!als.length) {
        alEl.hidden = true;
        alEl.innerHTML = "";
      } else {
        alEl.hidden = false;
        const crit = als.some(a => a.severity === "critical");
        alEl.classList.toggle("error", crit);
        alEl.classList.toggle("warn", !crit);
        alEl.setAttribute("role", crit ? "alert" : "status");
        alEl.innerHTML = als.map(a => `<div class="alert-line is-${a.severity === "critical" ? "critical" : "warn"}"><strong>${esc(a.title)}</strong>: ${esc(a.detail)}</div>`).join("");
      }
    }
  }

  function render() {
    const q = ($("#admQ") && $("#admQ").value || "").trim().toLowerCase();
    const rows = USERS.filter(u => !q || (u.email + " " + (u.store_name || "") + " " + (u.plan_label || u.plan || "")).toLowerCase().includes(q));
    $("#admCount").textContent = rows.length + " of " + USERS.length;
    if (!rows.length) {
      $("#admRows").innerHTML = '<div class="empty"><strong>No accounts match.</strong><span>Try clearing the search filter or add a new seller account.</span></div>';
      return;
    }
    const pct = (used, lim) => (lim == null || lim <= 0) ? 0 : Math.min(100, Math.round((Math.max(0, used || 0) / lim) * 100));
    const initials = (store, email) => {
      const s = (store || email || "U").trim();
      const parts = s.split(/[\s@._-]+/).filter(Boolean);
      return (parts.length >= 2 ? parts[0][0] + parts[1][0] : s.slice(0, 2)).toUpperCase();
    };
    $("#admRows").innerHTML = rows.map(u => {
      const qu = u.quota || {};
      const m = u.metrics || {};
      const mUsed = qu.used_month ?? 0;
      const mLim = qu.monthly_limit ?? u.monthly_limit ?? -1;
      const dUsed = u.products_today ?? 0;
      const dLim = u.daily_limit ?? -1;
      const cr = qu.bonus_credits ?? u.bonus_credits ?? 0;
      const crTxt = cr > 0 ? ` (+${cr})` : "";
      const avgTxt = m.avg_duration_min ? ` · avg ${OW.minLabel(m.avg_duration_min)}` : "";
      const imgTxt = m.total_images == null ? "— img" : `${m.total_images} img`;
      const costTxt = `${m.done_builds || 0} ok · ${m.failed_builds || 0} fail · ${imgTxt}${avgTxt}`;
      const dPct = pct(dUsed, dLim);
      const mPct = pct(mUsed, mLim);
      return `
      <article class="adm-user-card" data-id="${esc(u.id)}">
        <div class="adm-uc-head">
          <div class="adm-uc-ident">
            <span class="adm-uc-avatar" aria-hidden="true">${esc(initials(u.store_name, u.email))}</span>
            <div class="adm-uc-titles">
              <div class="adm-uc-name-row">
                <strong class="adm-uc-store">${esc(u.store_name || "Unnamed Store")}</strong>
                ${pill(u)}
                <span class="pill pill-plan">${esc(qu.plan_label || u.plan || "Custom")}</span>
              </div>
              <div class="adm-uc-email mono">${esc(u.email)} <span class="adm-uc-dot">·</span> <span>Last login: ${when(u.last_login)}</span></div>
            </div>
          </div>
          <div class="adm-uc-actions">
            <button type="button" class="btn btn-sm btn-secondary" data-act="edit">Edit</button>
            <button type="button" class="btn btn-sm btn-secondary" data-act="catalog">Catalogue</button>
            <button type="button" class="btn btn-sm btn-secondary" data-act="pw">Password</button>
            ${u.role === "owner" ? "" : '<button type="button" class="btn btn-sm btn-secondary" data-act="brand">Branding</button>'}
            ${u.role === "owner" ? "" : `<button type="button" class="btn btn-sm btn-ghost" data-act="toggle">${u.status === "active" ? "Disable" : "Enable"}</button>
            <button type="button" class="btn btn-sm btn-ghost adm-del-btn" data-act="del">Delete</button>`}
          </div>
        </div>

        <div class="adm-uc-metrics">
          <div class="adm-metric">
            <div class="adm-metric-top"><span>Daily quota</span><strong class="mono">${formatQuota(dUsed, dLim)}</strong></div>
            <div class="adm-meter"><span style="width:${dLim < 0 ? 18 : dPct}%" class="${dPct >= 90 ? "is-warn" : ""}"></span></div>
          </div>
          <div class="adm-metric">
            <div class="adm-metric-top"><span>Monthly quota</span><strong class="mono">${formatQuota(mUsed, mLim, crTxt)}</strong></div>
            <div class="adm-meter"><span style="width:${mLim < 0 ? 18 : mPct}%" class="${mPct >= 90 ? "is-warn" : ""}"></span></div>
          </div>
          <div class="adm-metric adm-metric-wide">
            <div class="adm-metric-top"><span>Builds &amp; output</span><strong class="mono small">${esc(costTxt)}</strong></div>
          </div>
        </div>

        <div class="adm-uc-templates">
          <div class="adm-tpl-box">
            <span class="adm-tpl-label">Activity template</span>
            <div class="adm-tpl-controls">
              <select class="field adm-tpl-select" data-act="tpl" aria-label="Activity template for ${esc(u.email)}">
                ${(TEMPLATES.length ? TEMPLATES : [{ id: "classic-default", short_name: "Classic Default" }]).map(t => `<option value="${esc(t.id)}"${(u.activity_template || "classic-default") === t.id ? " selected" : ""}>${esc(t.short_name || t.name)}</option>`).join("")}
              </select>
              <button type="button" class="btn btn-sm btn-ghost adm-tpl-eye" data-act="tpl-preview" title="Preview and assign activity templates">Preview</button>
            </div>
          </div>
          <div class="adm-tpl-box">
            <div class="adm-tpl-label-row">
              <span class="adm-tpl-label">Brand template</span>
              ${u.brand_locked ? '<span class="pill pill-on bc-lock-pill" title="Custom brand template saved &amp; locked to this user">Locked &amp; Synced</span>' : ""}
            </div>
            <div class="adm-tpl-controls">
              <select class="field adm-tpl-select" data-act="btpl" aria-label="Brand template for ${esc(u.email)}">
                <option value=""${!(u.brand_template) ? " selected" : ""}>Custom / Unassigned</option>
                ${BRAND_TEMPLATES.map(t => `<option value="${esc(t.id)}"${(u.brand_template || "") === t.id ? " selected" : ""}>${esc(t.short_name || t.name)}</option>`).join("")}
              </select>
              <button type="button" class="btn btn-sm btn-ghost adm-tpl-eye" data-act="btpl-preview" title="Preview and assign brand templates">Preview</button>
              <button type="button" class="btn btn-sm btn-accent-soft adm-tpl-eye" data-act="btpl-custom" title="Customize colors, fonts, badges &amp; lock to user">Customize</button>
            </div>
          </div>
        </div>
      </article>`;
    }).join("");
  }

  function durFmt(sec) {
    if (sec == null || isNaN(sec)) return "—";
    const s = Math.max(0, Math.round(sec));
    const m = Math.floor(s / 60), r = s % 60;
    return m >= 60 ? `${Math.floor(m / 60)}h ${m % 60}m` : m > 0 ? `${m}m ${r}s` : `${r}s`;
  }

  function buildStatusPill(b) {
    const st = b.status || "";
    if (st === "building") return '<span class="pill pill-on">Building</span>';
    if (st === "paused") return '<span class="pill" style="background:var(--warn-soft,#fef3c7);color:var(--warn,#92400e)">Paused</span>';
    if (st === "queued") return `<span class="pill">Queued${b.position ? " #" + b.position : ""}</span>`;
    if (st === "done") return '<span class="pill pill-on">Done</span>';
    if (st === "stopped") return '<span class="pill pill-off">Stopped</span>';
    if (st === "failed") return '<span class="pill pill-off" style="color:var(--danger,#b91c1c)">Failed</span>';
    return `<span class="pill">${esc(st)}</span>`;
  }

  function renderBuilds() {
    const body = $("#admBuildRows");
    if (!body) return;
    const rows = BUILDS.filter(b => {
      if (BUILD_FILTER === "active") return b.status === "building" || b.status === "paused" || b.status === "queued";
      if (BUILD_FILTER === "owner") return !!b.is_owner;
      if (BUILD_FILTER === "saas") return !b.is_owner;
      return true;
    });
    const actN = BUILDS.filter(b => b.status === "building").length;
    const pauN = BUILDS.filter(b => b.status === "paused").length;
    const qN = BUILDS.filter(b => b.status === "queued").length;
    const sumEl = $("#admBuildSummary");
    if (sumEl) {
      const parts = [`${actN} building`, `${qN} queued`];
      if (pauN) parts.push(`${pauN} paused`);
      sumEl.textContent = parts.join(" · ");
    }
    if (!rows.length) {
      body.innerHTML = `<tr><td colspan="5" class="muted">${BUILD_FILTER === "active" ? "No active, paused, or queued builds right now." : "No matching builds."}</td></tr>`;
      return;
    }
    body.innerHTML = rows.map(b => {
      const acctPill = b.is_owner
        ? `<span class="pill pill-owner">Admin · Oak &amp; Wonder</span>`
        : `<span class="pill pill-on">SaaS · ${esc(b.store_name || b.email)}</span>`;
      const grades = (b.grades || []).join(", ");
      const stageTxt = b.current_step
        ? `<div class="small muted">${b.percent != null ? esc(String(b.percent)) + "% · " : ""}${esc(b.current_step)}${b.current_item ? " — " + esc(b.current_item.slice(0, 60)) : ""}</div>`
        : b.error
          ? `<div class="small" style="color:var(--danger,#b91c1c)">${esc(OW.plain(b.error.slice(0, 120)))}</div>`
          : "";
      const canPause = b.status === "building" || b.status === "queued";
      const canResume = b.status === "paused";
      const canStop = b.status === "building" || b.status === "queued" || b.status === "paused";
      return `<tr data-bid="${esc(b.id)}">
        <td>
          ${acctPill}
          <div class="mono small muted" style="margin-top:3px">${esc(b.email)}</div>
        </td>
        <td>
          <div><strong>${esc(b.term || b.id)}</strong></div>
          <div class="mono small muted">#${esc(b.id)}${grades ? " · " + esc(grades) : ""}${b.pages ? " · " + esc(String(b.pages)) + "p" : ""}</div>
        </td>
        <td>
          ${buildStatusPill(b)}
          ${stageTxt}
        </td>
        <td class="mono small">
          <div>${durFmt(b.elapsed_s)}</div>
          <div class="muted">${esc((b.started_at || b.created_at || "").slice(11, 19))}</div>
        </td>
        <td class="r">
          ${canPause ? '<button type="button" class="btn btn-sm" data-bact="pause">Pause</button> ' : ""}
          ${canResume ? '<button type="button" class="btn btn-sm btn-primary" data-bact="resume">Resume</button> ' : ""}
          ${canStop ? '<button type="button" class="btn btn-sm" data-bact="stop">Stop</button> ' : ""}
          <button type="button" class="btn btn-sm" data-bact="log">Log</button>
          <button type="button" class="btn btn-sm btn-danger" data-bact="delete">Delete</button>
        </td>
      </tr>`;
    }).join("");
  }

  async function loadBuilds() {
    if (!$("#admBuildRows")) return;
    try {
      const d = await api("/api/admin/builds");
      BUILDS = d.builds || [];
      renderBuilds();
    } catch (e) {
      $("#admBuildRows").innerHTML = `<tr><td colspan="5" class="muted">${esc(e.message)}</td></tr>`;
    }
  }

  async function runBuildAction(b, act) {
    if (act === "log") {
      try {
        const r = await fetch(`/api/admin/builds/${encodeURIComponent(b.id)}/log`, { credentials: "same-origin" });
        const txt = await r.text();
        modal(`Build log · #${b.id} (${b.term || ""})`,
          `<pre class="mono small" style="max-height:420px;overflow:auto;white-space:pre-wrap;background:var(--bg-soft,#f4f4f5);padding:10px;border-radius:8px">${esc(txt || "(empty log)")}</pre>`,
          '<button type="button" class="btn" data-modal-close>Close</button>');
      } catch (e) { toast(e.message, "error"); }
      return;
    }
    if (act === "delete") {
      modal(`Delete build #${b.id}?`,
        `<p>Remove <strong>${esc(b.term || b.id)}</strong> (${esc(b.is_owner ? "Admin · Oak & Wonder" : b.email)}) from the build queue and order list?${["building", "paused", "queued"].includes(b.status) ? " Active processes will be stopped first." : ""}</p>`,
        '<button type="button" class="btn" data-modal-close>Cancel</button>'
        + '<button type="button" class="btn btn-danger" id="fb-del">Delete build</button>');
      $("#fb-del").addEventListener("click", async () => {
        try {
          await api(`/api/admin/builds/${encodeURIComponent(b.id)}/delete`, "POST", {});
          closeModal();
          toast(`Deleted build #${b.id}`);
          await Promise.all([loadBuilds(), load()]);
        } catch (e) { toast(e.message, "error"); }
      });
      return;
    }
    try {
      await api(`/api/admin/builds/${encodeURIComponent(b.id)}/${act}`, "POST", {});
      toast(`Build #${b.id}: ${act}d`);
      await Promise.all([loadBuilds(), load()]);
    } catch (e) { toast(e.message, "error"); }
  }

  async function load() {
    try {
      const [d, p, h, b, t, bt] = await Promise.all([
        api("/api/admin/users"),
        api("/api/admin/plans").catch(() => ({ plans: [], settings: {} })),
        api("/api/admin/health").catch(() => null),
        api("/api/admin/builds").catch(() => ({ builds: [] })),
        api("/api/admin/activity-templates").catch(() => ({ templates: [] })),
        api("/api/admin/brand-templates").catch(() => ({ templates: [] })),
      ]);
      USERS = d.users || [];
      TEMPLATES = (t && t.templates) || [];
      BRAND_TEMPLATES = (bt && bt.templates) || [];
      PLANS = p.plans || [];
      SETTINGS = p.settings || {};
      BUILDS = (b && b.builds) || [];
      RESET = d.reset_at || "";
      if ($("#admReset")) {
        $("#admReset").textContent = RESET
          ? "Limits reset " + new Date(RESET).toLocaleString()
          : "";
      }
      renderHealth(h, SETTINGS);
      renderBuilds();
      render();
    } catch (e) {
      $("#admRows").innerHTML = `<div class="empty"><strong>Could not load accounts</strong><span>${esc(e.message)}</span></div>`;
    }
  }

  const formHTML = u => {
    const isEdit = !!u;
    u = u || {};
    const curPlan = u.plan || "custom";
    const planOpts = (PLANS.length ? PLANS : [
      { id: "starter", label: "Starter" },
      { id: "pro", label: "Pro" },
      { id: "studio", label: "Studio" },
      { id: "unlimited", label: "Unlimited" },
      { id: "custom", label: "Custom" },
    ]).map(p => `<option value="${esc(p.id)}"${curPlan === p.id ? " selected" : ""}>${esc(p.label)}</option>`).join("");
    return `
      <label class="label" for="f-email">Email</label>
      <input id="f-email" class="field" type="email" value="${esc(u.email || "")}" ${isEdit ? "disabled" : ""} spellcheck="false" autocomplete="off">
      <label class="label" for="f-store">Store name</label>
      <input id="f-store" class="field" type="text" value="${esc(u.store_name || "")}" placeholder="Bright Sprouts Studio">
      <label class="label" for="f-url">TpT shop URL</label>
      <input id="f-url" class="field" type="url" value="${esc(u.tpt_url || "")}" placeholder="https://www.teacherspayteachers.com/store/...">
      <label class="label" for="f-plan">Plan tier</label>
      <select id="f-plan" class="field">${planOpts}</select>
      <label class="label" for="f-limit">Daily product limit <span class="muted">(-1 = unlimited)</span></label>
      <input id="f-limit" class="field" type="number" min="-1" step="1" value="${u.daily_limit ?? 2}">
      <label class="label" for="f-mlimit">Monthly product limit <span class="muted">(-1 = unlimited)</span></label>
      <input id="f-mlimit" class="field" type="number" min="-1" step="1" value="${u.monthly_limit ?? -1}">
      <label class="label" for="f-pw">${isEdit ? "New password <span class=\"muted\">(leave empty to keep)</span>" : "Temporary password"}</label>
      <input id="f-pw" class="field" type="password" autocomplete="new-password" placeholder="${isEdit ? "unchanged" : "at least 10 characters"}">
      <label class="label" for="f-drive">Google Drive store folder</label>
      <input id="f-drive" class="field" type="text" value="${esc(u.drive_folder_name || "")}" placeholder="Defaults to the store name">
      <label class="label" for="f-gmail">Google email for Drive access</label>
      <input id="f-gmail" class="field" type="email" value="${esc(u.drive_email || "")}" placeholder="seller@gmail.com" spellcheck="false">
      <p class="hint">The folder is created under iTpt Workspace and shared with this address only.</p>
      <label class="label" for="f-perm">Access</label>
      <select id="f-perm" class="field">
        <option value="viewer"${u.drive_permission !== "writer" ? " selected" : ""}>Viewer (read only)</option>
        <option value="writer"${u.drive_permission === "writer" ? " selected" : ""}>Editor (can upload too)</option>
      </select>
      <label class="label" for="f-notes">Notes <span class="muted">(owner only)</span></label>
      <input id="f-notes" class="field" type="text" value="${esc(u.notes || "")}">`;
  };

  function wirePlanAutofill() {
    const sel = $("#f-plan");
    if (!sel) return;
    sel.addEventListener("change", () => {
      const p = PLANS.find(x => x.id === sel.value);
      if (!p || p.id === "custom") return;
      if ($("#f-limit")) $("#f-limit").value = p.daily_limit;
      if ($("#f-mlimit")) $("#f-mlimit").value = p.monthly_limit;
    });
  }

  const readForm = () => ({
    store_name: $("#f-store").value.trim(),
    tpt_url: $("#f-url").value.trim(),
    plan: ($("#f-plan") || {}).value || "custom",
    daily_limit: $("#f-limit").value,
    monthly_limit: ($("#f-mlimit") || {}).value ?? -1,
    notes: $("#f-notes").value.trim(),
    drive_folder_name: ($("#f-drive") || {}).value ? $("#f-drive").value.trim() : "",
    drive_email: ($("#f-gmail") || {}).value ? $("#f-gmail").value.trim() : "",
    drive_permission: ($("#f-perm") || {}).value || "viewer",
  });

  function createUser() {
    modal("New user", formHTML(null),
      '<button type="button" class="btn" data-modal-close>Cancel</button>'
      + '<button type="button" class="btn btn-primary" id="f-save">Create account</button>');
    wirePlanAutofill();
    $("#f-save").addEventListener("click", async () => {
      const email = $("#f-email").value.trim();
      const password = $("#f-pw").value;
      if (!email || !password) { toast("Email and a temporary password are required.", "error"); return; }
      try {
        const r = await api("/api/admin/users", "POST", Object.assign({ email, password }, readForm()));
        closeModal(); toast("Account created for " + email + ". Next: set the store's branding.");
        const nid = (r.user && r.user.id) || r.id;
        if (nid) setTimeout(() => brandUser({ id: nid, email }), 300);
        if (r.drive && r.drive.ok) toast("Drive folder ready and shared.");
        else if (r.drive && r.drive.error) toast("Drive: " + r.drive.error, "error");
        load();
      } catch (e) { toast(e.message, "error"); }
    });
  }

  function editUser(u) {
    modal("Edit " + u.email, formHTML(u)
      + `<p class="hint">Bonus credits available: <b class="mono">${u.bonus_credits || 0}</b></p>`,
      '<button type="button" class="btn" data-modal-close>Cancel</button>'
      + '<button type="button" class="btn" id="f-refund">Refund 1</button>'
      + '<button type="button" class="btn" id="f-credits">+5 credits</button>'
      + (u.role === "owner" ? "" : '<button type="button" class="btn" id="f-brand">Branding…</button>')
      + '<button type="button" class="btn btn-primary" id="f-save">Save</button>');
    wirePlanAutofill();
    if ($("#f-brand")) $("#f-brand").addEventListener("click", () => brandUser(u));
    $("#f-refund").addEventListener("click", async () => {
      try { await api("/api/admin/users/" + u.id, "POST", { refund: 1 }); toast("One product given back."); load(); }
      catch (e) { toast(e.message, "error"); }
    });
    $("#f-credits").addEventListener("click", async () => {
      const raw = prompt("Credits to add (use negative to deduct):", "5");
      if (raw == null || !raw.trim()) return;
      const n = parseInt(raw, 10);
      if (!n) { toast("Enter a non-zero integer.", "error"); return; }
      try {
        await api("/api/admin/users/" + u.id, "POST", { grant_credits: n, credit_reason: "admin console" });
        toast(`Updated bonus credits (${n > 0 ? "+" + n : n}).`);
        closeModal();
        load();
      } catch (e) { toast(e.message, "error"); }
    });
    $("#f-save").addEventListener("click", async () => {
      const body = readForm();
      const pw = $("#f-pw").value;
      if (pw) body.password = pw;
      try {
        const r = await api("/api/admin/users/" + u.id, "POST", body);
        closeModal(); toast("Saved.");
        if (r.drive && r.drive.ok) toast("Drive folder linked and shared.");
        else if (r.drive && r.drive.error) toast("Drive: " + r.drive.error, "error");
        load();
      } catch (e) { toast(e.message, "error"); }
    });
  }

  function openSettings() {
    const s = SETTINGS || {};
    modal("Queue settings",
      `<label class="label" for="s-conc">Max concurrent builds (1–4)</label>
       <input id="s-conc" class="field" type="number" min="1" max="4" value="${s.max_concurrent ?? s.max_concurrent_builds ?? 1}">
       <label class="label" for="s-cap">Global daily build cap (1–200)</label>
       <input id="s-cap" class="field" type="number" min="1" max="200" value="${s.daily_cap ?? s.max_daily_products ?? 20}">
       <label class="label" for="s-to">Build timeout minutes (30–300)</label>
       <input id="s-to" class="field" type="number" min="30" max="300" value="${s.timeout_min ?? s.build_timeout_min ?? 150}">`,
      '<button type="button" class="btn" data-modal-close>Cancel</button>'
      + '<button type="button" class="btn btn-primary" id="s-save">Save settings</button>');
    $("#s-save").addEventListener("click", async () => {
      try {
        await api("/api/admin/settings", "POST", {
          max_concurrent_builds: parseInt($("#s-conc").value, 10),
          max_daily_products: parseInt($("#s-cap").value, 10),
          build_timeout_min: parseInt($("#s-to").value, 10),
        });
        closeModal();
        toast("Queue settings saved.");
        load();
      } catch (e) { toast(e.message, "error"); }
    });
  }


  /* ---------- store signature (branding): refs, prefs, font, analyze, edit, preview, save ---------- */
  const SIG_COLORS = [["primary", "Main colour"], ["accent", "Badge / accent"], ["accent_text", "Badge text"],
    ["title_text", "Title on main"], ["background", "Background"], ["footer_bg", "Footer"], ["footer_text", "Footer text"], ["ink", "Ink / frame"]];
  const SIG_DEF = { template: "band-top", colors: { primary: "#2E5E8C", accent: "#F2C14E", accent_text: "#1F1F1F", title_text: "#FFFFFF",
    background: "#FFF8EE", footer_bg: "#1F1F1F", footer_text: "#FFFFFF", ink: "#1F1F1F" }, title_font: "Anton", body_font: "Poppins",
    title_case: "upper", title_weight: 700, badge: "pill", footer: "split", footer_pos: "bottom", frame: true, hand: false };
  const opt = (vals, cur) => vals.map(v => `<option value="${esc(v)}"${v === cur ? " selected" : ""}>${esc(v)}</option>`).join("");
  const b64 = f => new Promise((res, rej) => { const r = new FileReader();
    r.onload = () => res(String(r.result).split(",")[1]); r.onerror = rej; r.readAsDataURL(f); });

  async function brandUser(u) {
    let st;
    try { st = await api("/api/admin/users/" + u.id + "/style"); } catch (e) { toast(e.message, "error"); return; }
    let sig = Object.assign({}, SIG_DEF, st.signature || {});
    sig.colors = Object.assign({}, SIG_DEF.colors, (st.signature || {}).colors || {});
    const base = "/api/admin/users/" + u.id + "/style";
    modal("Branding — " + (st.store_name || u.email), `
      <p class="hint">Import a look: paste the seller's TpT store URL and up to 5 of its product thumbnails are read for <b>colours, font type and layout</b> — never logos, text or artwork.</p>
      <div style="display:flex;gap:6px;align-items:flex-end;margin-bottom:10px">
        <label class="small" style="flex:1">TpT store URL
          <input id="sg-url" class="field" type="url" placeholder="https://www.teacherspayteachers.com/store/…" value=""></label>
        <button type="button" class="btn btn-primary" id="sg-import">Import store</button>
      </div>
      <p class="hint">Or upload 1–5 thumbnails whose <b>style</b> you like (PNG/JPG/WebP, max 10 MB). Only colours, font type and layout are taken — never logos, text or artwork.</p>
      <div id="sg-refs" style="display:flex;gap:8px;flex-wrap:wrap;margin:6px 0"></div>
      <input id="sg-file" type="file" accept="image/png,image/jpeg,image/webp" multiple>
      <label class="label" for="sg-prefs">Preferences <span class="muted">(optional, e.g. "bold, playful, forest green and mustard")</span></label>
      <input id="sg-prefs" class="field" type="text" maxlength="400" value="${esc(sig.prefs || "")}">
      <label class="label">Own font <span class="muted">(optional .ttf/.otf)</span></label>
      <input id="sg-font" type="file" accept=".ttf,.otf">
      <div style="margin:10px 0"><button type="button" class="btn btn-primary" id="sg-an">Analyze style</button>
        <span class="muted small" id="sg-msg"></span></div>
      <div id="sg-form"></div>
      <div style="margin:10px 0"><button type="button" class="btn" id="sg-pv">Preview</button> <span class="muted small" id="sg-pmsg">No image credits are used.</span></div>
      <div id="sg-prev" style="display:flex;gap:10px;flex-wrap:wrap;align-items:flex-start"></div>`,
      '<button type="button" class="btn" data-modal-close>Close</button><button type="button" class="btn btn-primary" id="sg-save">Save branding</button>');

    const refs = list => { $("#sg-refs").innerHTML = (list || []).map(r => `<div style="position:relative">
        <img src="${base}/ref/${r.sha}" style="width:96px;height:96px;object-fit:cover;border-radius:6px;border:1px solid #ccc" alt="reference">
        <button type="button" class="btn btn-sm btn-ghost" data-del="${r.sha}" style="position:absolute;top:0;right:0">✕</button></div>`).join("")
        || '<span class="muted small">No references yet.</span>'; };
    const form = () => {
      $("#sg-form").innerHTML = `
        <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:6px">${SIG_COLORS.map(([k, l]) => `
          <label class="small">${l}<br><input type="color" data-col="${k}" value="${esc(sig.colors[k])}">
          <input class="field mono small" data-hex="${k}" value="${esc(sig.colors[k])}" style="width:84px"></label>`).join("")}</div>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px;margin-top:6px">
          <label class="small">Layout template<select class="field" data-k="template">${opt(st.templates, sig.template)}</select></label>
          <label class="small">Title font<select class="field" data-k="title_font">${opt(st.fonts, sig.title_font)}</select></label>
          <label class="small">Body / badge font<select class="field" data-k="body_font">${opt(st.fonts, sig.body_font)}</select></label>
          <label class="small">Title case<select class="field" data-k="title_case">${opt(["upper", "title", "as-is"], sig.title_case)}</select></label>
          <label class="small">Title weight<select class="field" data-k="title_weight">${opt(["400", "500", "600", "700", "800", "900"], String(sig.title_weight))}</select></label>
          <label class="small">Badge (NO PREP pill)<select class="field" data-k="badge">${opt(["pill", "box", "ribbon", "starburst", "none"], sig.badge)}</select></label>
          <label class="small">Footer<select class="field" data-k="footer">${opt(["split", "solid", "minimal", "corner-tag"], sig.footer)}</select></label>
          <label class="small">Footer position<select class="field" data-k="footer_pos">${opt(["bottom", "top"], sig.footer_pos || "bottom")}</select></label>
          <label class="small"><input type="checkbox" data-b="frame"${sig.frame ? " checked" : ""}> Thin frame</label>
          <label class="small"><input type="checkbox" data-b="hand"${sig.hand ? " checked" : ""}> Child's hand in photos</label>
        </div>`;
      $("#sg-form").querySelectorAll("[data-col]").forEach(i => i.addEventListener("input", () => {
        sig.colors[i.dataset.col] = i.value.toUpperCase(); $(`[data-hex="${i.dataset.col}"]`).value = i.value.toUpperCase(); }));
      $("#sg-form").querySelectorAll("[data-hex]").forEach(i => i.addEventListener("change", () => {
        if (/^#[0-9a-fA-F]{6}$/.test(i.value)) { sig.colors[i.dataset.hex] = i.value.toUpperCase(); $(`[data-col="${i.dataset.hex}"]`).value = i.value; } }));
      $("#sg-form").querySelectorAll("[data-k]").forEach(i => i.addEventListener("change", () => {
        sig[i.dataset.k] = i.dataset.k === "title_weight" ? parseInt(i.value, 10) : i.value; }));
      $("#sg-form").querySelectorAll("[data-b]").forEach(i => i.addEventListener("change", () => { sig[i.dataset.b] = i.checked; }));
    };
    refs(st.references); form();
    $("#sg-refs").addEventListener("click", async e => {
      const b = e.target.closest("[data-del]"); if (!b) return;
      try { const r = await api(base + "/ref/" + b.dataset.del, "DELETE"); refs(r.references); } catch (er) { toast(er.message, "error"); }
    });
    $("#sg-file").addEventListener("change", async e => {
      for (const f of e.target.files) {
        if (f.size > 10 * 1024 * 1024) { toast(f.name + ": over 10 MB", "error"); continue; }
        try { const r = await api(base + "/ref", "POST", { name: f.name, data: await b64(f) }); refs(r.references); }
        catch (er) { toast(f.name + ": " + er.message, "error"); }
      }
      e.target.value = "";
    });
    $("#sg-font").addEventListener("change", async e => {
      const f = e.target.files[0]; if (!f) return;
      try { const r = await api(base + "/font", "POST", { name: f.name, data: await b64(f) });
        st.fonts = r.fonts; sig.title_font = r.font; form(); toast("Font added: " + r.font); }
      catch (er) { toast(er.message, "error"); }
    });
    $("#sg-an").addEventListener("click", async () => {
      $("#sg-msg").textContent = "Analyzing…";
      try { const r = await api(base + "/analyze", "POST", { prefs: $("#sg-prefs").value.trim() });
        sig = Object.assign({}, SIG_DEF, r.signature); sig.colors = Object.assign({}, SIG_DEF.colors, r.signature.colors || {});
        form(); $("#sg-msg").textContent = "Done" + (r.gemini && r.gemini.ok ? "" : " (colours only — AI layout read unavailable)") + ". Adjust anything, then Preview.";
        $("#sg-pv").click(); }
      catch (e) { $("#sg-msg").textContent = e.message; }
    });
    $("#sg-import").addEventListener("click", async () => {
      const url = $("#sg-url").value.trim();
      if (!url) { $("#sg-msg").textContent = "Paste a TpT store URL first."; return; }
      const btn = $("#sg-import"); btn.disabled = true;
      $("#sg-msg").textContent = "Reading the store…";
      try {
        const r = await api(base + "/import", "POST", { url });
        sig = Object.assign({}, SIG_DEF, r.signature);
        sig.colors = Object.assign({}, SIG_DEF.colors, r.signature.colors || {});
        form(); refs(r.references);
        const lay = (r.layout && r.layout.recipe) ? r.layout.recipe : null;
        const layTxt = lay ? (" Layout cloned from the store: header " + Math.round(lay.header * 100) + "%"
          + (lay.strip ? " + " + Math.round(lay.strip * 100) + "% strip" : "")
          + ", " + lay.pages + " preview" + (lay.pages === 1 ? "" : "s") + ", footer " + Math.round(lay.footer * 100) + "%.") : "";
        $("#sg-msg").textContent = "Imported " + r.imported + " thumbnail" + (r.imported === 1 ? "" : "s")
          + " from " + r.slug + (r.skipped && r.skipped.length ? " (" + r.skipped.length + " skipped)" : "")
          + (r.gemini && r.gemini.ok ? "" : " — colours only, AI layout read unavailable")
          + "." + layTxt + " Preview, then Save.";
        $("#sg-pv").click();
      } catch (e) { $("#sg-msg").textContent = e.message; }
      finally { btn.disabled = false; }
    });
    $("#sg-pv").addEventListener("click", async () => {
      $("#sg-pmsg").textContent = "Rendering… (about 10 s)"; sig.prefs = $("#sg-prefs").value.trim();
      try { const r = await api(base + "/preview", "POST", { signature: sig });
        $("#sg-prev").innerHTML = `<figure><img src="${r.images.cover}" style="width:260px"><figcaption class="small muted">Cover</figcaption></figure>
          <figure><img src="${r.images.thumb1}" style="width:260px"><figcaption class="small muted">Thumbnail 1</figcaption></figure>
          <figure><img src="${r.images.portrait}" style="width:200px"><figcaption class="small muted">PDF cover page</figcaption></figure>`;
        const warn = (r.contrast || []).map(c => `${c.pair} is ${c.ratio}:1 (${c.fg} on ${c.bg})`).join("; ");
        $("#sg-pmsg").textContent = "Preview of the " + r.template + " template." + (warn ? "  ⚠ Low contrast: " + warn : ""); }
      catch (e) { $("#sg-pmsg").textContent = e.message; }
    });
    $("#sg-save").addEventListener("click", async () => {
      sig.prefs = $("#sg-prefs").value.trim();
      try { await api(base, "POST", { signature: sig }); toast("Branding saved — new products use it."); closeModal(); }
      catch (e) { toast(e.message, "error"); }
    });
  }

  function resetPassword(u) {
    modal("New password for " + u.email,
      '<label class="label" for="f-pw2">Temporary password</label>'
      + '<input id="f-pw2" class="field" type="password" autocomplete="new-password" placeholder="at least 10 characters">'
      + '<p class="hint">They will be asked to choose their own password at the next sign-in.</p>',
      '<button type="button" class="btn" data-modal-close>Cancel</button>'
      + '<button type="button" class="btn btn-primary" id="f-set">Set password</button>');
    $("#f-set").addEventListener("click", async () => {
      try {
        await api("/api/admin/users/" + u.id, "POST", { password: $("#f-pw2").value });
        closeModal(); toast("Password set. Tell them to sign in and change it.");
        load();
      } catch (e) { toast(e.message, "error"); }
    });
  }

  async function toggleUser(u) {
    try {
      await api("/api/admin/users/" + u.id, "POST",
        { status: u.status === "active" ? "disabled" : "active" });
      toast(u.status === "active" ? "Access disabled." : "Access restored.");
      load();
    } catch (e) { toast(e.message, "error"); }
  }

  function deleteUser(u) {
    modal("Delete " + u.email,
      '<p>This signs them out everywhere and blocks sign-in. Their files stay on disk for 30 days.</p>',
      '<button type="button" class="btn" data-modal-close>Keep</button>'
      + '<button type="button" class="btn btn-danger" id="f-del">Delete account</button>');
    $("#f-del").addEventListener("click", async () => {
      try { await api("/api/admin/users/" + u.id + "/delete", "POST", {}); closeModal(); toast("Account removed."); load(); }
      catch (e) { toast(e.message, "error"); }
    });
  }

  async function audit() {
    try {
      const d = await api("/api/admin/audit");
      const rows = (d.rows || d.events || []).slice(0, 80);
      modal("Audit log",
        '<div class="audit">' + rows.map(r => `
          <div class="audit-row">
            <span class="mono small">${esc((r.ts || "").slice(0, 19).replace("T", " "))}</span>
            <span class="audit-act">${esc(r.action || "")}</span>
            <span class="muted small">${esc(r.target || "")}</span>
            <span class="muted small">${esc(r.detail || "")}</span>
          </div>`).join("") + "</div>",
        '<button type="button" class="btn" data-modal-close>Close</button>');
    } catch (e) { toast(e.message, "error"); }
  }

  async function assignTemplate(u, tid) {
    try {
      const r = await api(`/api/admin/users/${encodeURIComponent(u.id)}/activity-template`, "POST", { activity_template: tid });
      const upd = (r && r.user) || null;
      if (upd) { const idx = USERS.findIndex(x => x.id === u.id); if (idx >= 0) USERS[idx] = upd; }
      else { u.activity_template = tid; }
      const tObj = TEMPLATES.find(x => x.id === tid);
      toast(`Activity template for ${u.store_name || u.email} set to ${(tObj && tObj.name) || tid}.`);
      render();
    } catch (e) { toast(e.message, "error"); render(); }
  }

  function openTemplateGallery(targetUser) {
    const list = TEMPLATES.length ? TEMPLATES : [];
    const curId = targetUser ? (targetUser.activity_template || "classic-default") : "";
    const heading = targetUser ? (`Activity Templates — ${targetUser.store_name || targetUser.email}`) : "Activity Template Packs (Live Previews)";
    const cards = list.map(t => {
      const active = targetUser && curId === t.id;
      const badge = t.layout_mode === "multisection" ? "Multi-Section Layout" : "Single-Activity Theme";
      const actionBtn = targetUser ? (active ? '<span class="pill pill-on">Assigned</span>' : `<button type="button" class="btn btn-sm btn-primary" data-pick-tpl="${esc(t.id)}">Assign</button>`) : "";
      return `<div class="tpl-card${active ? " is-active" : ""}"><a href="${esc(t.preview_url)}" target="_blank" rel="noopener" class="tpl-thumb-link" title="Open full size"><img class="tpl-thumb" src="${esc(t.preview_url)}" alt="${esc(t.name)} preview" loading="lazy"></a><div class="tpl-meta"><div class="tpl-head"><strong>${esc(t.short_name || t.name)}</strong><span class="pill">${esc(badge)}</span></div><p class="small muted">${esc(t.description || "")}</p>${actionBtn ? `<div class="tpl-act">${actionBtn}</div>` : ""}</div></div>`;
    }).join("");
    modal(heading, '<p class="hint">Assign any pack per SaaS user. Active builds keep their frozen template snapshot; unassigned users stay on Classic Default.</p><div class="tpl-gallery">' + (cards || '<p class="muted">No templates loaded.</p>') + '</div>', '<button type="button" class="btn" data-modal-close>Close</button>');
    if (targetUser) {
      const gal = $(".tpl-gallery");
      if (gal) gal.addEventListener("click", async e => {
        const btn = e.target.closest("button[data-pick-tpl]");
        if (!btn) return;
        btn.disabled = true;
        await assignTemplate(targetUser, btn.dataset.pickTpl);
        closeModal();
      });
    }
  }

  async function assignBrandTemplate(u, tid) {
    if (!tid) return;
    try {
      const r = await api(`/api/admin/users/${encodeURIComponent(u.id)}/brand-template`, "POST", { brand_template: tid });
      const upd = (r && r.user) || null;
      if (upd) { const idx = USERS.findIndex(x => x.id === u.id); if (idx >= 0) USERS[idx] = upd; }
      else { u.brand_template = tid; }
      const tObj = BRAND_TEMPLATES.find(x => x.id === tid);
      toast(`Brand template for ${u.store_name || u.email} set to ${(tObj && tObj.name) || tid}.`);
      render();
    } catch (e) { toast(e.message, "error"); render(); }
  }

  function openBrandTemplateGallery(targetUser) {
    const list = BRAND_TEMPLATES.length ? BRAND_TEMPLATES : [];
    const curId = targetUser ? (targetUser.brand_template || "") : "";
    const heading = targetUser ? (`Brand Templates — ${targetUser.store_name || targetUser.email}`) : "Brand Templates (Live Previews)";
    const cards = list.map(t => {
      const active = targetUser && curId === t.id;
      const pal = t.palette || {};
      const swatches = ["primary", "accent", "background", "footer_bg"]
        .map(k => pal[k])
        .filter(Boolean)
        .filter((v, i, a) => a.indexOf(v) === i)
        .map(col => `<span class="tpl-swatch" style="background:${esc(col)}" title="${esc(col)}"></span>`)
        .join("");
      const actionBtn = targetUser ? (active ? '<span class="pill pill-on">Assigned</span>' : `<button type="button" class="btn btn-sm btn-primary" data-pick-btpl="${esc(t.id)}">Assign</button>`) : "";
      return `<div class="tpl-card${active ? " is-active" : ""}"><a href="${esc(t.preview_url)}" target="_blank" rel="noopener" class="tpl-thumb-link" title="Open full size"><img class="tpl-thumb" src="${esc(t.preview_url)}" alt="${esc(t.name)} preview" loading="lazy"></a><div class="tpl-meta"><div class="tpl-head"><strong>${esc(t.short_name || t.name)}</strong><span class="tpl-swatches">${swatches}</span></div><p class="small muted">${esc(t.description || "")}</p>${actionBtn ? `<div class="tpl-act">${actionBtn}</div>` : ""}</div></div>`;
    }).join("");
    modal(heading, '<p class="hint">Assign any Brand Template preset per SaaS user. Applying a preset updates their cover &amp; thumbnail style while keeping their store name, copyright, logo, and references intact. You can still fine-tune any user via Branding.</p><div class="tpl-gallery">' + (cards || '<p class="muted">No brand templates loaded.</p>') + '</div>', '<button type="button" class="btn" data-modal-close>Close</button>');
    if (targetUser) {
      const gal = $(".tpl-gallery");
      if (gal) gal.addEventListener("click", async e => {
        const btn = e.target.closest("button[data-pick-btpl]");
        if (!btn) return;
        btn.disabled = true;
        await assignBrandTemplate(targetUser, btn.dataset.pickBtpl);
        closeModal();
      });
    }
  }


  async function openBrandCustomizer(u) {
    const label = u.store_name || u.email;
    const dlg = modal(
      `Brand Customizer — ${label}`,
      '<p class="muted">Loading brand customizer…</p>',
      '<button type="button" class="btn" data-modal-close>Close</button>'
    );
    dlg.classList.add("modal-wide");

    let opts, state;
    try {
      [opts, state] = await Promise.all([
        api(`/api/admin/brand-customizer/options?user_id=${encodeURIComponent(u.id)}`),
        api(`/api/admin/users/${encodeURIComponent(u.id)}/brand-customizer`),
      ]);
    } catch (e) {
      toast(e.message || "Could not load Brand Customizer", "error");
      closeModal();
      return;
    }

    const tpls = opts.templates || [];
    const palettes = opts.palettes || [];
    const fonts = state.fonts || opts.fonts || [];
    const gradeStyles = opts.grade_badge_styles || [];
    const pillShapes = opts.pill_shapes || [];
    const sig = state.signature || {};
    const cols = sig.colors || {};

    const bodyHTML = `
      <div class="bc-grid">
        <div class="bc-controls">
          <div class="bc-sec">
            <label class="bc-lbl" for="bcTpl">Brand Template (14 Curated Presets)</label>
            <select id="bcTpl" class="field">
              ${tpls.map(t => `<option value="${esc(t.id)}"${t.id === state.brand_template ? " selected" : ""}>${esc(t.short_name || t.name)}</option>`).join("")}
            </select>
          </div>

          <div class="bc-sec">
            <div class="bc-sec-head">
              <label class="bc-check"><input type="checkbox" id="bcPalOn"${sig.palette_override ? " checked" : ""}> <strong>Custom Color Palette</strong></label>
              <button type="button" class="btn btn-sm btn-ghost" id="bcPalReset">Reset to template default</button>
            </div>
            <div class="bc-swatches" id="bcSwatches">
              ${palettes.map(p => `<button type="button" class="bc-swatch-btn" data-pal="${esc(p.id)}" title="${esc(p.name)}"><span class="bc-sw-dots"><i style="background:${esc(p.primary)}"></i><i style="background:${esc(p.dark)}"></i><i style="background:${esc(p.accent)}"></i></span><span>${esc(p.name)}</span></button>`).join("")}
            </div>
            <div class="bc-colors-grid">
              <label class="bc-col-item"><span>Primary</span><input type="color" id="bcPrimary" value="${esc(cols.primary || "#0A5C70")}"></label>
              <label class="bc-col-item"><span>Dark / Footer</span><input type="color" id="bcDark" value="${esc(cols.dark || "#072F3B")}"></label>
              <label class="bc-col-item"><span>Accent</span><input type="color" id="bcAccent" value="${esc(cols.accent || "#FF9F1C")}"></label>
              <label class="bc-col-item"><span>Text</span><input type="color" id="bcText" value="${esc(cols.text || "#FFFFFF")}"></label>
            </div>
          </div>

          <div class="bc-sec bc-two">
            <div>
              <label class="bc-lbl" for="bcTitleFont">Title Font</label>
              <select id="bcTitleFont" class="field">
                <option value="default">Template Default</option>
                ${fonts.map(f => `<option value="${esc(f.id)}"${f.id === sig.title_font ? " selected" : ""}>${esc(f.label)}</option>`).join("")}
              </select>
            </div>
            <div>
              <label class="bc-lbl" for="bcBodyFont">Body / Callout Font</label>
              <select id="bcBodyFont" class="field">
                <option value="default">Template Default</option>
                ${fonts.map(f => `<option value="${esc(f.id)}"${f.id === sig.body_font ? " selected" : ""}>${esc(f.label)}</option>`).join("")}
              </select>
            </div>
          </div>

          <div class="bc-sec bc-two">
            <div>
              <label class="bc-lbl" for="bcGradeStyle">Grade Badge Style</label>
              <select id="bcGradeStyle" class="field">
                ${gradeStyles.map(g => `<option value="${esc(g.id)}"${g.id === (sig.grade_badge_style || "default") ? " selected" : ""}>${esc(g.label)}</option>`).join("")}
              </select>
            </div>
            <div>
              <label class="bc-lbl" for="bcPillShape">Pill Shape</label>
              <select id="bcPillShape" class="field">
                ${pillShapes.map(p => `<option value="${esc(p.id)}"${p.id === (sig.pill_shape || "pill") ? " selected" : ""}>${esc(p.label)}</option>`).join("")}
              </select>
            </div>
          </div>

          <div class="bc-sec">
            <label class="bc-check"><input type="checkbox" id="bcShowAK"${sig.show_answer_keys !== false ? " checked" : ""}> Show <strong>"ANSWER KEYS INCLUDED"</strong> callout</label>
            <div class="bc-two" style="margin-top:8px">
              <div>
                <label class="bc-lbl" for="bcMktTop">Top Marketing Strip (optional)</label>
                <input id="bcMktTop" class="field" type="text" maxlength="100" placeholder="NO PREP • JUST PRINT & GO!" value="${esc(sig.marketing_top || "")}">
              </div>
              <div>
                <label class="bc-lbl" for="bcMktSub">Use-Case Line (optional)</label>
                <input id="bcMktSub" class="field" type="text" maxlength="100" placeholder="CENTERS • MORNING WORK • EARLY FINISHERS" value="${esc(sig.marketing_sub || "")}">
              </div>
            </div>
          </div>
        </div>

        <div class="bc-preview-col">
          <div class="bc-prev-head">
            <div>
              <strong>Live Cover Preview</strong>
              <div class="small muted">Store: ${esc(state.store_name || label)}</div>
            </div>
            <div id="bcLockStatus">
              ${state.brand_locked ? '<span class="pill pill-on">Locked &amp; Synced</span>' : '<span class="pill">Not Locked Yet</span>'}
            </div>
          </div>
          <div class="bc-prev-frame">
            <img id="bcPrevImg" alt="Live custom brand cover preview">
            <div id="bcPrevSpin" class="bc-prev-spin">Rendering preview…</div>
          </div>
          <p class="small muted" style="margin-top:8px">Saving locks this customized template to <strong>${esc(u.email)}</strong> in both <code>brand.json</code> and SQLite so every product they build uses this exact look.</p>
        </div>
      </div>
    `;

    const footHTML = `
      <button type="button" class="btn" data-modal-close>Close</button>
      <button type="button" class="btn btn-secondary" id="bcRefreshBtn">Live Preview</button>
      <button type="button" class="btn btn-primary" id="bcSaveBtn">Save &amp; Lock to User</button>
    `;

    modal(`Brand Customizer — ${label}`, bodyHTML, footHTML);
    dlg.classList.add("modal-wide");

    let prevUrl = null;
    let prevTimer = null;

    function readForm() {
      return {
        brand_template: $("#bcTpl").value,
        palette_override: $("#bcPalOn").checked,
        palette: {
          primary: $("#bcPrimary").value,
          dark: $("#bcDark").value,
          accent: $("#bcAccent").value,
          text: $("#bcText").value,
        },
        title_font: $("#bcTitleFont").value,
        body_font: $("#bcBodyFont").value,
        grade_badge_style: $("#bcGradeStyle").value,
        pill_shape: $("#bcPillShape").value,
        show_answer_keys: $("#bcShowAK").checked,
        marketing_top: $("#bcMktTop").value.trim(),
        marketing_sub: $("#bcMktSub").value.trim(),
      };
    }

    function syncTplDefaults(tid) {
      const t = tpls.find(x => x.id === tid);
      if (!t) return;
      const dc = t.default_colors || {};
      if (!$("#bcPalOn").checked) {
        if (dc.primary) $("#bcPrimary").value = dc.primary;
        if (dc.footer_bg) $("#bcDark").value = dc.footer_bg;
        if (dc.accent) $("#bcAccent").value = dc.accent;
        if (dc.title_text) $("#bcText").value = dc.title_text;
      }
      if (t.default_title_font && $("#bcTitleFont").querySelector(`option[value="${t.default_title_font}"]`)) {
        $("#bcTitleFont").value = t.default_title_font;
      }
      if (t.default_body_font && $("#bcBodyFont").querySelector(`option[value="${t.default_body_font}"]`)) {
        $("#bcBodyFont").value = t.default_body_font;
      }
    }

    async function renderPreview() {
      const spin = $("#bcPrevSpin");
      const img = $("#bcPrevImg");
      if (!spin || !img) return;
      spin.style.display = "flex";
      try {
        const r = await fetch(`/api/admin/users/${encodeURIComponent(u.id)}/brand-customizer/preview`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(readForm()),
          credentials: "same-origin",
        });
        if (!r.ok) {
          let err = "Preview failed";
          try { const j = await r.json(); err = j.error || err; } catch (_) {}
          throw new Error(err);
        }
        const blob = await r.blob();
        if (prevUrl) URL.revokeObjectURL(prevUrl);
        prevUrl = URL.createObjectURL(blob);
        img.src = prevUrl;
      } catch (e) {
        toast(e.message || "Preview failed", "error");
      } finally {
        if (spin) spin.style.display = "none";
      }
    }

    function schedulePreview() {
      clearTimeout(prevTimer);
      prevTimer = setTimeout(renderPreview, 220);
    }

    $("#bcTpl").addEventListener("change", () => { syncTplDefaults($("#bcTpl").value); schedulePreview(); });
    $("#bcPalOn").addEventListener("change", schedulePreview);
    ["#bcPrimary", "#bcDark", "#bcAccent", "#bcText"].forEach(sel => {
      $(sel).addEventListener("input", () => { $("#bcPalOn").checked = true; schedulePreview(); });
    });
    ["#bcTitleFont", "#bcBodyFont", "#bcGradeStyle", "#bcPillShape", "#bcShowAK"].forEach(sel => {
      $(sel).addEventListener("change", schedulePreview);
    });
    $("#bcSwatches").addEventListener("click", e => {
      const btn = e.target.closest("button[data-pal]");
      if (!btn) return;
      const p = palettes.find(x => x.id === btn.dataset.pal);
      if (!p) return;
      $("#bcPalOn").checked = true;
      $("#bcPrimary").value = p.primary;
      $("#bcDark").value = p.dark;
      $("#bcAccent").value = p.accent;
      $("#bcText").value = p.text;
      schedulePreview();
    });
    $("#bcPalReset").addEventListener("click", () => {
      $("#bcPalOn").checked = false;
      syncTplDefaults($("#bcTpl").value);
      schedulePreview();
    });
    $("#bcRefreshBtn").addEventListener("click", renderPreview);

    $("#bcSaveBtn").addEventListener("click", async () => {
      const btn = $("#bcSaveBtn");
      btn.disabled = true;
      btn.textContent = "Saving & Locking…";
      try {
        const res = await api(`/api/admin/users/${encodeURIComponent(u.id)}/brand-customizer/save`, "POST", readForm());
        if (res && res.user) {
          const idx = USERS.findIndex(x => x.id === u.id);
          if (idx >= 0) USERS[idx] = res.user;
        }
        toast(`Saved & locked custom brand template for ${label}.`);
        render();
        closeModal();
      } catch (e) {
        toast(e.message || "Could not save custom brand", "error");
        btn.disabled = false;
        btn.textContent = "Save & Lock to User";
      }
    });

    renderPreview();
  }

  function wire() {
    if (!$("#admRows")) return;
    if ($("#admNew")) $("#admNew").addEventListener("click", createUser);
    if ($("#admReload")) $("#admReload").addEventListener("click", load);
    if ($("#admBuildsReload")) $("#admBuildsReload").addEventListener("click", loadBuilds);
    const bfWrap = $("#admBuildFilter");
    if (bfWrap) bfWrap.addEventListener("click", e => {
      const btn = e.target.closest("button[data-bf]");
      if (!btn) return;
      BUILD_FILTER = btn.dataset.bf || "active";
      bfWrap.querySelectorAll("button[data-bf]").forEach(x => {
        const on = x === btn;
        x.classList.toggle("on", on);
        x.setAttribute("aria-pressed", String(on));
      });
      renderBuilds();
    });
    const bRows = $("#admBuildRows");
    if (bRows) bRows.addEventListener("click", e => {
      const btn = e.target.closest("button[data-bact]");
      if (!btn) return;
      const tr = btn.closest("tr");
      const b = BUILDS.find(x => x.id === (tr && tr.dataset.bid));
      if (b) runBuildAction(b, btn.dataset.bact);
    });
    if ($("#admAuditBtn")) $("#admAuditBtn").addEventListener("click", audit);
    if ($("#admSettingsBtn")) $("#admSettingsBtn").addEventListener("click", openSettings);
    if ($("#admTplPreviewBtn")) $("#admTplPreviewBtn").addEventListener("click", () => openTemplateGallery(null));
    if ($("#admBrandTplPreviewBtn")) $("#admBrandTplPreviewBtn").addEventListener("click", () => openBrandTemplateGallery(null));
    if ($("#admQ")) $("#admQ").addEventListener("input", render);
    const body = $("#admRows");
    body.addEventListener("change", e => {
      const sel = e.target.closest("select[data-act=\"tpl\"], select[data-act=\"btpl\"]");
      if (!sel) return;
      const tr = sel.closest("[data-id]");
      const u = USERS.find(x => x.id === (tr && tr.dataset.id));
      if (!u) return;
      if (sel.dataset.act === "btpl") { if (sel.value) assignBrandTemplate(u, sel.value); } else { assignTemplate(u, sel.value); }
    });
    body.addEventListener("click", e => {
      const b = e.target.closest("button[data-act]");
      if (!b) return;
      const tr = b.closest("[data-id]");
      const u = USERS.find(x => x.id === (tr && tr.dataset.id));
      if (!u) return;
      if (b.dataset.act === "tpl-preview") { openTemplateGallery(u); return; }
      if (b.dataset.act === "btpl-preview") { openBrandTemplateGallery(u); return; }
      if (b.dataset.act === "btpl-custom") { openBrandCustomizer(u); return; }
      if (b.dataset.act === "catalog") {
        if (OW.catalog) OW.catalog.openFor(u.id);
        return;
      }
      ({ edit: editUser, brand: brandUser, pw: resetPassword, toggle: toggleUser, del: deleteUser }[b.dataset.act] || (() => {}))(u);
    });
    document.addEventListener("click", e => {
      if (e.target.closest("[data-modal-close]")) closeModal();
    });
    load();
  }

  OW.admin = { load, open: load };
  let booted = false;
  function bootAdmin() {
    // Every user payload is owner-only: a seller must not even ask.
    if (booted || !OW.me || OW.me.role !== "owner") return;
    booted = true;
    wire();      // wire() already re-loads when the admin panel is opened
    load();
    setInterval(() => {
      const adm = document.getElementById("admin");
      if (!adm || !adm.classList.contains("on")) return;
      if ($("#modal") && $("#modal").open) return;
      loadBuilds().catch(() => {});
    }, 5000);
  }
  // whoami resolves after DOMContentLoaded, so wait for the panel event too
  document.addEventListener("ow:me", bootAdmin);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", bootAdmin);
  else bootAdmin();
})();
