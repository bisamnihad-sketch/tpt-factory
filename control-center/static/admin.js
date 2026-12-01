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
          <button type="button" class="btn btn-sm" data-act="catalog">Catalogue</button>
          <button type="button" class="btn btn-sm" data-act="pw">Password</button>
          ${u.role === "owner" ? "" : '<button type="button" class="btn btn-sm" data-act="brand">Branding</button>'}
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
    modal("Edit " + u.email, formHTML(u),
      '<button type="button" class="btn" data-modal-close>Cancel</button>'
      + '<button type="button" class="btn" id="f-refund">Refund 1 product</button>'
      + (u.role === "owner" ? "" : '<button type="button" class="btn" id="f-brand">Branding…</button>')
      + '<button type="button" class="btn btn-primary" id="f-save">Save</button>');
    if ($("#f-brand")) $("#f-brand").addEventListener("click", () => brandUser(u));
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
  }
  // whoami resolves after DOMContentLoaded, so wait for the panel event too
  document.addEventListener("ow:me", bootAdmin);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", bootAdmin);
  else bootAdmin();
})();
