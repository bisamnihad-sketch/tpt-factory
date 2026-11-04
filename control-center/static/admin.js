/* Admin panel (owner only): create, edit, reset, disable, delete users.
   The server enforces the owner role on every call — this file is convenience. */
(function () {
  const OW = (window.OW = window.OW || {});
  const $ = s => document.querySelector(s);
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  let USERS = [];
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
    $("#modaltitle").textContent = title;
    $("#modalbody").innerHTML = bodyHTML;
    $("#modalfoot").innerHTML = footHTML || "";
    if (!d.open) d.showModal();
    return d;
  }
  function closeModal() {
    const d = $("#modal");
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
    try { return new Date(ts).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" }); }
    catch (_) { return ts.slice(0, 10); }
  }

  function render() {
    const q = ($("#admQ") && $("#admQ").value || "").trim().toLowerCase();
    const rows = USERS.filter(u => !q || (u.email + " " + (u.store_name || "")).toLowerCase().includes(q));
    $("#admCount").textContent = rows.length + " of " + USERS.length;
    if (!rows.length) {
      $("#admRows").innerHTML = '<tr><td colspan="9" class="muted">No accounts match.</td></tr>';
      return;
    }
    $("#admRows").innerHTML = rows.map(u => `
      <tr data-id="${esc(u.id)}">
        <td class="mono">${esc(u.email)}</td>
        <td>${esc(u.store_name || "—")}</td>
        <td>${pill(u)}</td>
        <td class="r mono">${u.daily_limit < 0 ? "∞" : u.daily_limit}</td>
        <td class="r mono">${u.products_today}</td>
        <td class="r mono">${u.products_total}</td>
        <td class="mono small">${when(u.last_login)}</td>
        <td class="mono small">${when(u.created_at)}</td>
        <td class="r">
          <button type="button" class="btn btn-sm" data-act="edit">Edit</button>
          <button type="button" class="btn btn-sm" data-act="pw">Password</button>
          ${u.role === "owner" ? "" : `<button type="button" class="btn btn-sm" data-act="toggle">${u.status === "active" ? "Disable" : "Enable"}</button>
          <button type="button" class="btn btn-sm btn-ghost" data-act="del">Delete</button>`}
        </td>
      </tr>`).join("");
  }

  async function load() {
    try {
      const d = await api("/api/admin/users");
      USERS = d.users || [];
      RESET = d.reset_at || "";
      if ($("#admReset")) {
        $("#admReset").textContent = RESET
          ? "Limits reset " + new Date(RESET).toLocaleString()
          : "";
      }
      render();
    } catch (e) {
      $("#admRows").innerHTML = `<tr><td colspan="9" class="muted">${esc(e.message)}</td></tr>`;
    }
  }

  const formHTML = u => {
    const isEdit = !!u;
    u = u || {};
    return `
      <label class="label" for="f-email">Email</label>
      <input id="f-email" class="field" type="email" value="${esc(u.email || "")}" ${isEdit ? "disabled" : ""} spellcheck="false" autocomplete="off">
      <label class="label" for="f-store">Store name</label>
      <input id="f-store" class="field" type="text" value="${esc(u.store_name || "")}" placeholder="Bright Sprouts Studio">
      <label class="label" for="f-url">TpT shop URL</label>
      <input id="f-url" class="field" type="url" value="${esc(u.tpt_url || "")}" placeholder="https://www.teacherspayteachers.com/store/...">
      <label class="label" for="f-limit">Daily product limit <span class="muted">(-1 = unlimited)</span></label>
      <input id="f-limit" class="field" type="number" min="-1" step="1" value="${u.daily_limit ?? 2}">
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

  const readForm = () => ({
    store_name: $("#f-store").value.trim(),
    tpt_url: $("#f-url").value.trim(),
    daily_limit: $("#f-limit").value,
    notes: $("#f-notes").value.trim(),
    drive_folder_name: ($("#f-drive") || {}).value ? $("#f-drive").value.trim() : "",
    drive_email: ($("#f-gmail") || {}).value ? $("#f-gmail").value.trim() : "",
    drive_permission: ($("#f-perm") || {}).value || "viewer",
  });

  function createUser() {
    modal("New user", formHTML(null),
      '<button type="button" class="btn" data-modal-close>Cancel</button>'
      + '<button type="button" class="btn btn-primary" id="f-save">Create account</button>');
    $("#f-save").addEventListener("click", async () => {
      const email = $("#f-email").value.trim();
      const password = $("#f-pw").value;
      if (!email || !password) { toast("Email and a temporary password are required.", "error"); return; }
      try {
        const r = await api("/api/admin/users", "POST", Object.assign({ email, password }, readForm()));
        closeModal(); toast("Account created for " + email + ".");
        if (r.drive && r.drive.ok) toast("Drive folder ready and shared.");
        else if (r.drive && r.drive.error) toast("Drive: " + r.drive.error, "error");
        load();
      } catch (e) { toast(e.message, "error"); }
    });
  }

  function editUser(u) {
    modal("Edit " + u.email, formHTML(u),
      '<button type="button" class="btn" data-modal-close>Cancel</button>'
      + '<button type="button" class="btn" id="f-refund">Refund 1 product</button>'
      + '<button type="button" class="btn btn-primary" id="f-save">Save</button>');
    $("#f-refund").addEventListener("click", async () => {
      try { await api("/api/admin/users/" + u.id, "POST", { refund: 1 }); toast("One product given back."); load(); }
      catch (e) { toast(e.message, "error"); }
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

  function wire() {
    if (!$("#admRows")) return;
    if ($("#admNew")) $("#admNew").addEventListener("click", createUser);
    if ($("#admReload")) $("#admReload").addEventListener("click", load);
    if ($("#admAuditBtn")) $("#admAuditBtn").addEventListener("click", audit);
    if ($("#admQ")) $("#admQ").addEventListener("input", render);
    const body = $("#admRows");
    body.addEventListener("click", e => {
      const b = e.target.closest("button[data-act]");
      if (!b) return;
      const tr = b.closest("tr");
      const u = USERS.find(x => x.id === tr.dataset.id);
      if (!u) return;
      ({ edit: editUser, pw: resetPassword, toggle: toggleUser, del: deleteUser }[b.dataset.act] || (() => {}))(u);
    });
    document.addEventListener("click", e => {
      if (e.target.closest("[data-modal-close]")) closeModal();
    });
    load();
  }

  OW.admin = { load, open: load };
  document.addEventListener("DOMContentLoaded", wire);
  document.addEventListener("ow:tab", e => { if (e.detail === "admin") load(); });
})();
