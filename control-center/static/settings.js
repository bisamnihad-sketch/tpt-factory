/* Settings → studio brand profile. Owner-only: the server refuses everyone else. */
(function () {
  const OW = window.OW || (window.OW = {});
  const $ = s => document.querySelector(s);

  function fillBrand(p) {
    if (!p) return;
    const set = (id, v) => { const el = $(id); if (el && v) el.value = v; };
    set("#brName", p.store_name);
    set("#brHeader", p.header_color);
    set("#brStrip", p.strip_color);
    set("#brCoral", p.coral_header);
    set("#brCream", p.coral_cream);
  }

  async function loadBrand() {
    if (!OW.me || !$("#brName")) return;
    try { fillBrand((await OW.api("/api/brand")).profile); }
    catch (e) { /* the panel still works without a prefill */ }
  }

  function wire() {
    const brSave = $("#brSave");
    if (brSave) brSave.addEventListener("click", async () => {
      brSave.disabled = true;
      const el = $("#brState");
      try {
        const saved = await OW.api("/api/brand", "POST", {
          store_name: ($("#brName").value || "").trim(),
          header_color: $("#brHeader").value,
          strip_color: $("#brStrip").value,
          coral_header: $("#brCoral").value,
          coral_cream: $("#brCream").value,
        });
        el.textContent = "Saved — your next build ships with this brand.";
        el.className = "muted small";
        if (saved && saved.profile) fillBrand(saved.profile);
      } catch (e) {
        el.textContent = e.message || "Save failed.";
        el.className = "muted small bad";
      } finally { brSave.disabled = false; }
    });

    document.addEventListener("ow:panel", e => { if (e.detail === "settings") loadBrand(); });
    loadBrand();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", wire);
  else wire();
})();
