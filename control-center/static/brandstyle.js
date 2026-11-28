/* Settings → Look & layout. Owner-only style editor for the studio's own brand.
 *
 * Talks to /api/brand/style (GET saved look + real template/font lists, POST save),
 * /api/brand/style/preview (renders cover + thumb-1 on a real packet) and
 * /api/brand/style/reset (back to the coded studio default).
 *
 * Every option here is one the renderer actually accepts: templates come from
 * layouts.TEMPLATES, fonts from layouts.available_fonts(), footer styles from
 * brand_profile.clean_signature, so the panel cannot offer a value that silently
 * falls back to something else at build time.
 */
(function () {
  const OW = window.OW || (window.OW = {});
  const $ = s => document.querySelector(s);

  const COLORS = [
    ["primary", "Main / header", "Title band and brand blocks"],
    ["accent", "Accent / strip", "Subtitle strip, badge fill"],
    ["accent_text", "Accent text", "Text on the accent strip"],
    ["title_text", "Title text", "Title on the main colour"],
    ["background", "Background", "Page and panel base"],
    ["footer_bg", "Footer block", "Footer background"],
    ["footer_text", "Footer text", "Text in the footer"],
    ["ink", "Ink / frame", "Borders, rules, line art"]
  ];

  const HINTS = {
    "band-top": "Title band across the top, pages below. The current studio look.",
    "band-bottom": "Title band pinned to the bottom edge.",
    "split-side": "Title down one side, pages in the remaining column.",
    "full-photo-overlay": "Edge-to-edge desk photo with the title laid over it.",
    "frame-border": "A margin frame wraps the whole composition.",
    "minimal-clean": "No bands — typography and pages only.",
    "split-right": "Title on the right, pages on the left.",
    "diagonal-split": "A diagonal division between title and pages.",
    "center-band": "Title band through the middle of the cover.",
    "corner-tabs": "Corner tabs carry the title and store name.",
    "stacked-cards": "Pages as stacked cards with a title block.",
    "badge-hero": "One hero page with a large badge carrying the title.",
    "from-store": "Reuse the layout proportions measured from a store import.",
    "interior-3up": "One big page left, two stacked right — the 'look inside' grid. Holds 1-3 pages per asset."
  };

  let ST = null;          // GET /api/brand/style
  let SIG = null;         // working signature (copy of saved)
  let DIRTY = false;

  const say = (msg, bad) => {
    const el = $("#bsState");
    if (!el) return;
    el.textContent = msg || "";
    el.className = "muted small" + (bad ? " bad" : "");
  };

  const setDirty = v => {
    DIRTY = v;
    const b = $("#bsSaveStyle");
    if (b) b.classList.toggle("btn-attn", v);
  };

  function hexOk(v) { return /^#[0-9a-fA-F]{6}$/.test(String(v || "").trim()); }

  function fillColors() {
    const host = $("#bsColors");
    if (!host) return;
    host.innerHTML = COLORS.map(([k, label, hint]) => {
      const v = (SIG.colors && SIG.colors[k]) || "#000000";
      return `<div class="field-wrap">
        <label class="label" for="bsC-${k}">${OW.esc(label)}</label>
        <div style="display:flex;gap:8px;align-items:center">
          <input id="bsC-${k}" type="color" class="field" data-col="${k}" value="${OW.esc(v)}" style="width:56px;padding:2px">
          <input class="field mono small" data-hex="${k}" value="${OW.esc(v)}" style="max-width:104px" maxlength="7" aria-label="${OW.esc(label)} hex">
        </div>
        <p class="hint">${OW.esc(hint)}</p>
      </div>`;
    }).join("");

    host.querySelectorAll("[data-col]").forEach(inp => {
      inp.addEventListener("input", () => {
        SIG.colors[inp.dataset.col] = inp.value.toUpperCase();
        const h = host.querySelector(`[data-hex="${inp.dataset.col}"]`);
        if (h) h.value = inp.value.toUpperCase();
        setDirty(true);
      });
    });
    host.querySelectorAll("[data-hex]").forEach(inp => {
      inp.addEventListener("change", () => {
        const v = inp.value.trim().toUpperCase();
        if (!hexOk(v)) { inp.value = SIG.colors[inp.dataset.hex] || "#000000"; say("Colours need 6-digit hex, e.g. #14878C.", true); return; }
        SIG.colors[inp.dataset.hex] = v;
        const c = host.querySelector(`[data-col="${inp.dataset.hex}"]`);
        if (c) c.value = v;
        setDirty(true);
        say("");
      });
    });
  }

  function fillSelects() {
    const tpl = $("#bsTemplate");
    if (tpl) {
      tpl.innerHTML = (ST.templates || []).map(t =>
        `<option value="${OW.esc(t)}"${t === SIG.template ? " selected" : ""}>${OW.esc(t)}</option>`).join("");
    }
    const fonts = ST.fonts || [];
    ["#bsTitleFont", "#bsBodyFont"].forEach((sel, i) => {
      const el = $(sel);
      if (!el) return;
      const cur = i === 0 ? SIG.title_font : SIG.body_font;
      const list = fonts.includes(cur) || !cur ? fonts : [cur, ...fonts];
      el.innerHTML = list.map(f =>
        `<option value="${OW.esc(f)}"${f === cur ? " selected" : ""}>${OW.esc(f)}</option>`).join("");
    });
    // Bold face: "" is a real choice (reuse the body face), so it needs its own leading option
    const bfEl = $("#bsBoldFont");
    if (bfEl) {
      const cur = SIG.bold_font || "";
      const list = fonts.includes(cur) ? fonts : (cur ? [cur, ...fonts] : fonts);
      bfEl.innerHTML = `<option value=""${cur === "" ? " selected" : ""}>Same as body</option>` +
        list.map(f => `<option value="${OW.esc(f)}"${f === cur ? " selected" : ""}>${OW.esc(f)}</option>`).join("");
    }
    const setScale = (id, valId, v) => {
      const el = $(id), out = $(valId);
      const pct = Math.round((parseFloat(v) || 1) * 100);
      if (el) el.value = String(pct);
      if (out) out.textContent = pct + "%";
    };
    setScale("#bsTitleScale", "#bsTitleScaleVal", SIG.title_scale);
    setScale("#bsBodyScale", "#bsBodyScaleVal", SIG.body_scale);
    setScale("#bsFooterScale", "#bsFooterScaleVal", SIG.footer_scale);
    setScale("#bsHeaderH", "#bsHeaderHVal", SIG.header_h_scale);
    setScale("#bsFooterH", "#bsFooterHVal", SIG.footer_h_scale);
    const set = (sel, v) => { const el = $(sel); if (el && v != null) el.value = String(v); };
    set("#bsTitleCase", SIG.title_case || "upper");
    set("#bsTitleWeight", SIG.title_weight || 700);
    set("#bsFooter", SIG.footer || SIG.footer_style || "split");
    set("#bsFooterPos", SIG.footer_pos || "bottom");
    set("#bsBadge", SIG.badge || "pill");
    const fr = $("#bsFrame"), hd = $("#bsHand");
    if (fr) fr.checked = SIG.frame !== false;
    if (hd) hd.checked = SIG.hand !== false;
    const hint2 = $("#bsTemplateHint");
    if (hint2) hint2.textContent = HINTS[SIG.template] || "";
    fillPage();
  }

  const PAGE_DEFAULTS = { mode: "print", w_frac: 0.38, y_off: 0, shadow: 0.55, gap: 0.022, cover_scale: 1.56 };

  function pageCfg() {
    return Object.assign({}, PAGE_DEFAULTS, (SIG && SIG.page) || {});
  }

  function fillPage() {
    if (!$("#bsPageW")) return;
    const p = pageCfg();
    const w = Math.round(p.w_frac * 100);
    const y = Math.round(p.y_off * 100);
    const sh = Math.round(p.shadow * 100);
    $("#bsPageMode").value = p.mode === "overlay" ? "overlay" : "print";
    $("#bsPageW").value = String(w);
    $("#bsPageY").value = String(y);
    $("#bsPageShadow").value = String(sh);
    $("#bsPageWVal").textContent = w + "%";
    $("#bsPageYVal").textContent = (y > 0 ? "+" : "") + y + "%";
    $("#bsPageShadowVal").textContent = sh + "%";
  }

  function readPage() {
    if (!$("#bsPageW")) return;
    const prev = pageCfg();
    SIG.page = {
      mode: $("#bsPageMode").value,
      w_frac: Math.min(0.55, Math.max(0.20, parseInt($("#bsPageW").value, 10) / 100)),
      y_off: Math.min(0.15, Math.max(-0.15, parseInt($("#bsPageY").value, 10) / 100)),
      shadow: Math.min(1, Math.max(0, parseInt($("#bsPageShadow").value, 10) / 100)),
      gap: prev.gap,
      // the PDF page 1 shows the interior 30% larger — carried through so a save never drops it
      cover_scale: prev.cover_scale
    };
    $("#bsPageWVal").textContent = Math.round(SIG.page.w_frac * 100) + "%";
    $("#bsPageYVal").textContent = (SIG.page.y_off > 0 ? "+" : "") + Math.round(SIG.page.y_off * 100) + "%";
    $("#bsPageShadowVal").textContent = Math.round(SIG.page.shadow * 100) + "%";
  }

  function readForm() {
    const get = s => $(s) ? $(s).value : null;
    if (get("#bsTemplate")) SIG.template = get("#bsTemplate");
    if (get("#bsTitleFont")) SIG.title_font = get("#bsTitleFont");
    if (get("#bsBodyFont")) SIG.body_font = get("#bsBodyFont");
    if ($("#bsBoldFont")) SIG.bold_font = $("#bsBoldFont").value;
    // sliders are percent; the signature stores a multiplier and the renderer bounds it 0.5-2.0
    const pct = sel => {
      const el = $(sel);
      const v = el ? parseInt(el.value, 10) / 100 : 1;
      return Math.min(2, Math.max(0.5, isNaN(v) ? 1 : v));
    };
    if ($("#bsTitleScale")) SIG.title_scale = pct("#bsTitleScale");
    if ($("#bsBodyScale")) SIG.body_scale = pct("#bsBodyScale");
    if ($("#bsFooterScale")) SIG.footer_scale = pct("#bsFooterScale");
    if ($("#bsHeaderH")) SIG.header_h_scale = pct("#bsHeaderH");
    if ($("#bsFooterH")) SIG.footer_h_scale = pct("#bsFooterH");
    if (get("#bsTitleCase")) SIG.title_case = get("#bsTitleCase");
    if (get("#bsTitleWeight")) SIG.title_weight = parseInt(get("#bsTitleWeight"), 10) || 700;
    if (get("#bsFooter")) { SIG.footer = get("#bsFooter"); SIG.footer_style = get("#bsFooter"); }
    if (get("#bsFooterPos")) SIG.footer_pos = get("#bsFooterPos");
    if (get("#bsBadge")) SIG.badge = get("#bsBadge");
    if ($("#bsFrame")) SIG.frame = !!$("#bsFrame").checked;
    if ($("#bsHand")) SIG.hand = !!$("#bsHand").checked;
    readPage();
    return SIG;
  }

  function wireSelects() {
    ["#bsTemplate", "#bsTitleFont", "#bsBodyFont", "#bsTitleCase", "#bsTitleWeight",
     "#bsFooter", "#bsFooterPos", "#bsBadge"].forEach(sel => {
      const el = $(sel);
      if (!el) return;
      el.addEventListener("change", () => {
        readForm(); setDirty(true); say("");
        if (sel === "#bsTemplate") {
          const hint = $("#bsTemplateHint");
          if (hint) hint.textContent = HINTS[SIG.template] || "";
        }
      });
    });
    ["#bsFrame", "#bsHand"].forEach(sel => {
      const el = $(sel);
      if (el) el.addEventListener("change", () => { readForm(); setDirty(true); say(""); });
    });
    // bold face + the three size sliders
    const bf = $("#bsBoldFont");
    if (bf) bf.addEventListener("change", () => { readForm(); setDirty(true); say(""); });
    [["#bsTitleScale", "#bsTitleScaleVal"], ["#bsBodyScale", "#bsBodyScaleVal"],
     ["#bsFooterScale", "#bsFooterScaleVal"], ["#bsHeaderH", "#bsHeaderHVal"],
     ["#bsFooterH", "#bsFooterHVal"]].forEach(([sel, valId]) => {
      const el = $(sel);
      if (!el) return;
      el.addEventListener("input", () => {
        const out = $(valId);
        if (out) out.textContent = el.value + "%";
        readForm(); setDirty(true);
      });
    });
  }

  async function loadStyle() {
    if (!OW.me || OW.me.role !== "owner") return;
    if (!$("#bsTemplate")) return;
    say("Loading…");
    try {
      ST = await OW.api("/api/brand/style");
      const d = ST.defaults || {};
      // signature from the server is ALREADY the look that is live (it synthesises one from the
      // flat brand keys when nothing is saved), so merge defaults UNDER it, never over it
      SIG = Object.assign({}, d, ST.signature || {});
      SIG.colors = Object.assign({}, d.colors || {}, (ST.signature || {}).colors || {});
      if (!SIG.template) SIG.template = (ST.templates || [])[0] || "band-top";
      if (!SIG.colors.primary) SIG.colors.primary = "#14878C";
      fillSelects(); fillColors(); setDirty(false);
      // show the current look immediately: the tab should open on the real render, not on an
      // empty frame the operator has to click to fill
      const pvHost = $("#bsPrev");
      if (pvHost && !pvHost.dataset.loaded) { pvHost.dataset.loaded = "1"; preview(); }
      // an account that has never saved a look is rendering the coded studio default
      say(ST.signature_owner ? "Saved look is live on new builds." : "No saved look — new builds use the coded studio default.");
      const warn = $("#bs-warn");
      if (warn) warn.hidden = true;
    } catch (e) {
      say(e.message || "Could not load the style settings.", true);
    }
  }

  async function preview() {
    if (!SIG) return;
    const btn = $("#bsPreview");
    readForm();
    if (btn) btn.disabled = true;
    const host = $("#bsPrev");
    say("Rendering a preview — about 10 seconds…");
    try {
      const r = await OW.api("/api/brand/style/preview", "POST", { signature: SIG });
      if (host) {
        host.innerHTML = `
          <figure style="margin:0"><img src="${r.images.cover}" style="width:250px;border-radius:8px;display:block" alt="Cover preview">
            <figcaption class="small muted">Cover</figcaption></figure>
          <figure style="margin:0"><img src="${r.images.thumb1}" style="width:250px;border-radius:8px;display:block" alt="Thumbnail preview">
            <figcaption class="small muted">Thumbnail 1</figcaption></figure>
          <figure style="margin:0"><img src="${r.images.portrait}" style="width:190px;border-radius:8px;display:block" alt="Cover page preview">
            <figcaption class="small muted">Cover page</figcaption></figure>`;
      }
      const warn = (r.contrast || []).map(c => `${c.pair} is ${c.ratio}:1 (${c.fg} on ${c.bg})`).join("; ");
      say("Preview of " + r.template + "." + (warn ? "  ⚠ Low contrast: " + warn : ""), !!warn);
    } catch (e) {
      say(e.message || "Preview failed.", true);
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function save() {
    if (!SIG) return;
    const btn = $("#bsSaveStyle");
    readForm();
    if (btn) btn.disabled = true;
    say("Saving…");
    try {
      const r = await OW.api("/api/brand/style", "POST", { signature: SIG });
      SIG = Object.assign({}, SIG, r.signature || {});
      SIG.colors = Object.assign({}, SIG.colors, (r.signature || {}).colors || {});
      setDirty(false);
      say("Saved — new builds render this look.");
      if (r.profile) {
        const set = (id, v) => { const el = $(id); if (el && v) el.value = v; };
        set("#brHeader", r.profile.header_color);
        set("#brStrip", r.profile.strip_color);
      }
    } catch (e) {
      say(e.message || "Save failed.", true);
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  async function reset() {
    if (!SIG) return;
    if (!confirm("Reset the saved look and go back to the coded studio default? The panel's colours and fonts are replaced.")) return;
    const btn = $("#bsReset");
    if (btn) btn.disabled = true;
    say("Resetting…");
    try {
      await OW.api("/api/brand/style/reset", "POST", {});
      if ($("#bsPrev")) $("#bsPrev").innerHTML = "";
      await loadStyle();
      say("Reset — new builds use the coded studio default again.");
    } catch (e) {
      say(e.message || "Reset failed.", true);
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  function wire() {
    if (!$("#bsTemplate")) return;
    wireSelects();
    const pv = $("#bsPreview"), sv = $("#bsSaveStyle"), rs = $("#bsReset");
    if (pv) pv.addEventListener("click", preview);
    if (sv) sv.addEventListener("click", save);
    if (rs) rs.addEventListener("click", reset);
    // page placement: sliders adjust the working signature, the button keeps the result
    [["#bsPageW", "#bsPageWVal"], ["#bsPageY", "#bsPageYVal"], ["#bsPageShadow", "#bsPageShadowVal"]]
      .forEach(([sel]) => {
        const el = $(sel);
        if (el) el.addEventListener("input", () => { readForm(); setDirty(true); pageState("Customised — preview it, then make it the default."); });
      });
    const pm = $("#bsPageMode");
    if (pm) pm.addEventListener("change", () => { readForm(); setDirty(true); pageState(""); });
    const pd = $("#bsPageDefault");
    if (pd) pd.addEventListener("click", async () => {
      pageState("Saving…");
      await save();
      pageState(DIRTY === false ? "Saved as the default." : "Save failed.");
    });
    const pr = $("#bsPageReset");
    if (pr) pr.addEventListener("click", async () => {
      if (!confirm("Put the page back to the studio default (38%, centred, 55% shadow, printed on paper)?")) return;
      SIG.page = Object.assign({}, PAGE_DEFAULTS);
      fillPage(); readForm(); setDirty(true);
      await save();
      fillPage();
      pageState("Placement reset to the studio default.");
    });
    document.addEventListener("ow:panel", e => { if (e.detail === "settings") loadStyle(); });
    document.addEventListener("ow:me", () => loadStyle());
    loadStyle();
  }

  function pageState(msg) {
    const el = $("#bsPageState");
    if (el) el.textContent = msg || "";
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", wire);
  else wire();
})();
